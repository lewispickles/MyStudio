"""Thin wrapper around ACE-Step 1.5 for AMD Radeon (ROCm) and NVIDIA GeForce RTX (CUDA) on Windows.

Everything technical lives here so the rest of the studio can speak plain English.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "engine"
RUNTIME = ROOT / "runtime"
PROFILES = ROOT / "studio" / "profiles"
GPU_FILE = RUNTIME / "gpu.json"                 # written by the installer: which kind of card
TUNED_FILE = RUNTIME / "tuned_settings.json"    # written once by the self-tune, kept forever


def detect_mode() -> str:
    """'amd' or 'nvidia' — from the installer's record, else from the installed PyTorch build
    (checked without importing torch, so the right environment can be set up first)."""
    try:
        mode = json.loads(GPU_FILE.read_text(encoding="utf-8-sig")).get("mode")
        if mode in ("amd", "nvidia"):
            return mode
    except Exception:
        pass
    import importlib.util
    return "amd" if importlib.util.find_spec("_rocm_sdk_core") else "nvidia"


MODE = detect_mode()

# ---- Environment: keep every cache inside the studio folder ---------------------------
_ENV_DEFAULTS = {
    "ROCM_SDK_TARGET_FAMILY": "custom",        # skip a startup probe that chokes on spaces in the path
    "HF_HOME": str(RUNTIME / "hf-cache"),
    "TORCH_HOME": str(RUNTIME / "torch-cache"),
    "TRITON_CACHE_DIR": str(RUNTIME / "triton-cache"),
    "MIOPEN_USER_DB_PATH": str(RUNTIME / "miopen-cache"),
    "MIOPEN_CUSTOM_CACHE_DIR": str(RUNTIME / "miopen-cache"),
    "MIOPEN_FIND_MODE": "FAST",
    "TORCH_COMPILE_BACKEND": "eager",
    "TOKENIZERS_PARALLELISM": "false",
    "ACESTEP_LM_BACKEND": "pt",
    "PYTORCH_HIP_ALLOC_CONF": "expandable_segments:True",
}


def _load_settings() -> dict:
    defaults = {
        "dit_model": "acestep-v15-turbo",
        "lm_model": "acestep-5Hz-lm-1.7B",
        "dtype": "bfloat16",
        "offload_to_cpu": False,
        "offload_dit_to_cpu": False,
        "inference_steps": 8,
        "shift": 3.0,
    }
    # 1. the profile for this kind of card, 2. what the one-time self-tune found for this exact card
    for f in (PROFILES / f"{MODE}.json", TUNED_FILE):
        if f.exists():
            try:
                defaults.update({k: v for k, v in json.loads(f.read_text(encoding="utf-8-sig")).items()
                                 if not k.startswith("_")})
            except Exception:
                pass
    return defaults


def save_tuned(values: dict) -> None:
    """Remember learned values (e.g. speed) alongside the self-tune result."""
    try:
        cur = json.loads(TUNED_FILE.read_text(encoding="utf-8")) if TUNED_FILE.exists() else {}
        cur.update(values)
        RUNTIME.mkdir(exist_ok=True)
        TUNED_FILE.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    except Exception:
        pass


SETTINGS = _load_settings()


def vram_gb() -> float:
    """Graphics memory of this PC's card, in GB (0 if unknown)."""
    try:
        v = json.loads(TUNED_FILE.read_text(encoding="utf-8-sig")).get("_vram_gb")
        if v:
            return float(v)
    except Exception:
        pass
    try:
        import torch
        if torch.cuda.is_available():
            return round(torch.cuda.get_device_properties(0).total_memory / 1024**3, 1)
    except Exception:
        pass
    return 0.0
for _k, _v in _ENV_DEFAULTS.items():
    if MODE == "amd" or not _k.startswith(("ROCM", "MIOPEN", "PYTORCH_HIP")):
        os.environ.setdefault(_k, _v)
if MODE == "amd":
    os.environ.setdefault("ACESTEP_ROCM_DTYPE", SETTINGS["dtype"])

if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))


def _patch_torch_distributed() -> None:
    """AMD's Windows PyTorch ships without multi-GPU support (torch.distributed).

    A helper library imports `torch.distributed.nn` at load time even though it only
    uses it when several GPUs train together. Provide a harmless stand-in so the
    single-GPU music engine loads normally.
    """
    import types
    import torch
    import torch.distributed as dist

    if dist.is_available():
        return
    try:
        import torch.distributed.nn  # noqa: F401
        return
    except Exception:
        pass
    stub = types.ModuleType("torch.distributed.nn")
    stub.all_reduce = lambda t, *a, **k: t
    stub.functional = stub
    sys.modules["torch.distributed.nn"] = stub
    sys.modules["torch.distributed.nn.functional"] = stub
    dist.nn = stub
    for name, value in (("is_initialized", lambda: False), ("get_world_size", lambda *a, **k: 1),
                        ("get_rank", lambda *a, **k: 0)):
        if not hasattr(dist, name):
            setattr(dist, name, value)


_patch_torch_distributed()


class Engine:
    """Loads the models once and runs one job at a time."""

    def __init__(self, settings: dict | None = None):
        self.settings = dict(settings or SETTINGS)
        self.dit = None
        self.llm = None
        self.ready = False
        self.state = "starting"      # starting | loading | ready | error
        self.message = "Warming up the studio…"
        self.gpu_name = ""
        self.lock = threading.Lock()
        self.loaded_dit = ""         # which music model is on the graphics card right now
        self.downloads: dict[str, dict] = {}  # better/best model downloads in progress

    # ------------------------------------------------------------------ loading
    def load(self) -> None:
        import torch
        from acestep.handler import AceStepHandler
        from acestep.llm_inference import LLMHandler

        self.state = "loading"
        if not torch.cuda.is_available():
            self.state = "error"
            self.message = ("Your graphics card couldn't be reached. Try restarting the PC, "
                            "then run fix-it.bat if it still happens.")
            raise RuntimeError("GPU not available")
        self.gpu_name = torch.cuda.get_device_name(0)

        self.message = "Loading the music engine…"
        os.chdir(ENGINE)  # the engine resolves ./checkpoints relative to its project root
        self.dit = AceStepHandler()
        msg, ok = self.dit.initialize_service(
            project_root=str(ENGINE),
            config_path=self.settings["dit_model"],
            device="cuda",
            offload_to_cpu=self.settings["offload_to_cpu"],
            offload_dit_to_cpu=self.settings["offload_dit_to_cpu"],
        )
        fallback = self.settings.get("fallback_dit_model")
        if not ok and fallback and fallback != self.settings["dit_model"]:
            # Best-quality model unavailable — use the standard one instead.
            print(f"[studio] main model failed ({msg}); falling back to {fallback}")
            self.settings.update(dit_model=fallback)
            self.free_memory()
            self.dit = AceStepHandler()
            msg, ok = self.dit.initialize_service(
                project_root=str(ENGINE), config_path=fallback, device="cuda",
                offload_to_cpu=self.settings["offload_to_cpu"],
                offload_dit_to_cpu=self.settings["offload_dit_to_cpu"],
            )
        if not ok:
            self.state = "error"
            self.message = "The music engine didn't load. Run fix-it.bat to repair it."
            raise RuntimeError(msg)
        self.loaded_dit = self.settings["dit_model"]

        self.message = "Loading the songwriter…"
        self.llm = LLMHandler()
        msg, ok = self.llm.initialize(
            checkpoint_dir=str(ENGINE / "checkpoints"),
            lm_model_path=self.settings["lm_model"],
            backend="pt",
            device="cuda",
            offload_to_cpu=self.settings["offload_to_cpu"],
        )
        if not ok:
            self.state = "error"
            self.message = "The songwriter didn't load. Run fix-it.bat to repair it."
            raise RuntimeError(msg)

        self.ready = True
        self.state = "ready"
        self.message = "Ready"

    # ------------------------------------------------------------------ writing
    def write_song(self, query: str, instrumental: bool, language: str = "en",
                   temperature: float = 0.85):
        from acestep.inference import create_sample
        with self.lock:
            return create_sample(self.llm, query=query, instrumental=instrumental,
                                 vocal_language=None if instrumental else language,
                                 temperature=temperature)

    # ------------------------------------------------------------------ music
    def make_music(self, *, caption: str, lyrics: str, instrumental: bool, duration: float,
                   bpm: int | None, keyscale: str, language: str, seed: int, save_dir: str,
                   creativity: float = 0.5, progress=None, audio_format: str = "wav",
                   task_type: str = "text2music", src_audio: str | None = None,
                   cover_strength: float = 1.0, extra: dict | None = None):
        from acestep.inference import GenerationParams, GenerationConfig, generate_music

        kw = dict(
            task_type=task_type,
            caption=caption[:512],
            lyrics="[Instrumental]" if instrumental else lyrics[:4096],
            instrumental=instrumental,
            vocal_language="unknown" if instrumental else language,
            bpm=bpm,
            keyscale=keyscale or "",
            duration=float(duration),
            inference_steps=int(self.settings["inference_steps"]),
            shift=float(self.settings["shift"]),
            seed=int(seed),
            thinking=True,
            lm_temperature=0.7 + 0.4 * creativity,       # 0.7 (faithful) … 1.1 (adventurous)
            use_cot_caption=False,                         # keep our expertly written style text
            use_cot_language=False,
            src_audio=src_audio,
            audio_cover_strength=cover_strength,
            fade_out_duration=1.5,
            # Detail-sharpening (DCW) values the ACE-Step authors found best when the
            # songwriter model guides the music (docs/en/DCW.md).
            dcw_enabled=True,
            dcw_mode="double",
            dcw_scaler=float(self.settings.get("dcw_scaler", 0.02)),
            dcw_high_scaler=float(self.settings.get("dcw_high_scaler", 0.06)),
            enable_normalization=False,  # the studio's own mastering handles levels
        )
        kw.update(self.settings.get("extra_params", {}))
        if "sft" in self.loaded_dit:
            # The full-quality model: the ACE-Step authors' own settings for it (50 steps, prompt
            # guidance on, no detail-sharpening - that's for the 8-step models).
            kw.update(inference_steps=int(self.settings.get("best_steps", 50)), shift=3.0,
                      guidance_scale=float(self.settings.get("best_guidance", 7.0)), dcw_enabled=False)
        kw.update(extra or {})
        params = GenerationParams(**kw)
        config = GenerationConfig(
            batch_size=1,
            use_random_seed=seed < 0,
            seeds=None if seed < 0 else [int(seed)],
            audio_format=audio_format,
        )
        with self.lock:
            return generate_music(self.dit, self.llm, params, config, save_dir=save_dir,
                                  progress=progress)

    # ------------------------------------------------------------------ better / best quality
    # The full (non-distilled) ACE-Step models: 50 steps with prompt guidance, for richer detail.
    #   better - standard size (about 5 GB), fits 12 GB graphics cards comfortably
    #   best   - the big XL one (about 19 GB). Needs ~14 GB of graphics memory; on smaller cards it
    #            spills into normal memory and a song takes 10+ minutes.
    QUALITY_MODELS = {"better": ("acestep-v15-sft", 5), "best": ("acestep-v15-xl-sft", 19)}

    def quality_model(self, quality: str) -> str | None:
        m = self.QUALITY_MODELS.get(quality)
        return m[0] if m else None

    def quality_available(self, quality: str) -> bool:
        name = self.quality_model(quality)
        return bool(name) and (ENGINE / "checkpoints" / name / ".studio_complete").exists()

    def quality_slow(self, quality: str) -> bool:
        """True if this card is too small for the model to run at a sensible speed."""
        gb = vram_gb()
        return quality == "best" and 0 < gb < 14

    def download_quality(self, quality: str) -> None:
        """Download a full-quality model once (in the background; see self.downloads)."""
        name = self.quality_model(quality)
        state = self.downloads.setdefault(quality, {"state": "idle", "progress": 0.0, "error": ""})
        if not name or state["state"] == "working" or self.quality_available(quality):
            return
        target = ENGINE / "checkpoints" / name
        state.update(state="working", progress=0.0, error="")

        def run():
            try:
                sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
                import fetch  # progress + resumes by itself if the connection drops
                fetch.fetch(f"ACE-Step/{name}", target,
                            on_progress=lambda done, total, _speed: state.update(progress=min(0.99, done / total)))
                (target / ".studio_complete").write_text("ok", encoding="utf-8")
                state.update(state="done", progress=1.0)
            except Exception as e:  # noqa: BLE001
                state.update(state="error", error=str(e))
        threading.Thread(target=run, daemon=True).start()

    def use_quality(self, quality: str, status=None) -> str:
        """Put the right music model on the graphics card ("fast", "better" or "best")."""
        want = (self.quality_model(quality) if self.quality_available(quality) else None) or self.settings["dit_model"]
        if want == self.loaded_dit:
            return want
        from acestep.handler import AceStepHandler
        with self.lock:
            if status:
                status(f"Loading the {quality} quality model…" if want != self.settings["dit_model"]
                       else "Loading the fast model…")
            old, self.dit = self.dit, None
            del old
            self.free_memory()
            self.dit = AceStepHandler()
            msg, ok = self.dit.initialize_service(
                project_root=str(ENGINE), config_path=want, device="cuda",
                offload_to_cpu=self.settings["offload_to_cpu"],
                offload_dit_to_cpu=self.settings["offload_dit_to_cpu"],
            )
            if ok:
                self.loaded_dit = want
                return want
            print(f"[studio] couldn't load {want}: {msg}")
            self.dit = None
            self.free_memory()
            self.dit = AceStepHandler()
            back = self.settings["dit_model"]
            msg2, ok2 = self.dit.initialize_service(
                project_root=str(ENGINE), config_path=back, device="cuda",
                offload_to_cpu=self.settings["offload_to_cpu"],
                offload_dit_to_cpu=self.settings["offload_dit_to_cpu"],
            )
            self.loaded_dit = back if ok2 else ""
            if not ok2:
                self.ready, self.state = False, "error"
                self.message = "The music engine didn't load. Run fix-it.bat to repair it."
            raise RuntimeError(f"The {quality} quality model didn't load ({msg})")

    def make_room(self) -> None:
        """Move the music model off the graphics card so the lyricist can use it for a moment.
        The engine moves it back by itself the next time it makes music."""
        try:
            import torch
            dit = self.dit
            if not (dit and getattr(dit, "offload_to_cpu", False) and getattr(dit, "model", None) is not None):
                return
            if next(dit.model.parameters()).device.type == "cpu":
                return
            dit._recursive_to_device(dit.model, "cpu", dit.dtype)
            torch.cuda.empty_cache()
            print("[studio] music model parked in memory while the lyricist writes")
        except Exception as e:  # noqa: BLE001
            print(f"[studio] couldn't make room on the graphics card: {e}")

    def free_memory(self):
        try:
            import torch, gc
            gc.collect()
            torch.cuda.empty_cache()
        except Exception:
            pass
