"""One-time self-tune: find the best music-engine setup this exact graphics card can handle.

Run by the installer (and by fix-it.bat only if the graphics card changed, or with -Retune).
Tries setups from best quality down; each one must make a full 6-minute song without running
out of graphics memory. The winner is saved to runtime/tuned_settings.json and used forever
after — the studio never re-tunes on its own.

    python autotune.py            tune (skips if already tuned for this card)
    python autotune.py --force    tune again
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

TEST_SECONDS = 360  # the longest length the studio offers (Extended mix)
TEST_LYRICS = """[Intro - drums only]

[Verse 1]
Golden light across the floor
Hands up high we want some more
Every heartbeat finds the sound
Feel the rhythm all around

[Chorus]
We are alive tonight
Dancing in the light
We are alive tonight
Hold on, hold on tight

[Drop]

[Verse 2]
City sleeping, we are free
Lost inside the melody
Every heartbeat finds the sound
Feel the rhythm all around

[Chorus - anthemic]
We are alive tonight
Dancing in the light
We are alive tonight
Hold on, hold on tight

[Drop]

[Outro - drums only]"""


def candidates(mode: str, vram_gb: float) -> list[dict]:
    xl, std = "acestep-v15-xl-turbo", "acestep-v15-turbo"
    if vram_gb >= 15:
        return [
            {"name": "Best quality", "dit_model": xl, "offload_to_cpu": True, "offload_dit_to_cpu": False},
            {"name": "Standard", "dit_model": std, "offload_to_cpu": False, "offload_dit_to_cpu": False},
            {"name": "Standard, memory-saving", "dit_model": std, "offload_to_cpu": True, "offload_dit_to_cpu": False},
        ]
    if vram_gb >= 11:  # e.g. RTX 5070 / 4070 (12 GB)
        return [
            {"name": "Best quality, memory-saving", "dit_model": xl, "offload_to_cpu": True, "offload_dit_to_cpu": True},
            {"name": "Standard, memory-saving", "dit_model": std, "offload_to_cpu": True, "offload_dit_to_cpu": False},
            {"name": "Standard, extra memory-saving", "dit_model": std, "offload_to_cpu": True, "offload_dit_to_cpu": True},
        ]
    return [{"name": "Standard, extra memory-saving", "dit_model": std, "offload_to_cpu": True, "offload_dit_to_cpu": True}]


def try_one(cfg: dict) -> dict:
    """Runs in its own process so a failed attempt can't leave memory behind."""
    import engine_bridge as eb
    import torch
    settings = dict(eb.SETTINGS)
    settings.update({k: v for k, v in cfg.items() if k != "name"})
    settings["fallback_dit_model"] = None
    e = eb.Engine(settings)
    t0 = time.time()
    e.load()
    if e.settings["dit_model"] != cfg["dit_model"]:
        return {"ok": False, "why": "model didn't load"}
    torch.cuda.reset_peak_memory_stats()
    out = HERE.parent.parent / "runtime" / "work" / "autotune"
    out.mkdir(parents=True, exist_ok=True)
    t1 = time.time()
    res = e.make_music(caption="vocal house club anthem, punchy kick, rolling bassline, female lead vocal",
                       lyrics=TEST_LYRICS, instrumental=False, duration=TEST_SECONDS, bpm=124, keyscale="",
                       language="en", seed=1234, save_dir=str(out))
    took = time.time() - t1
    if not getattr(res, "success", False):
        return {"ok": False, "why": str(getattr(res, "error", "failed"))[:300]}
    for a in getattr(res, "audios", []) or []:
        try:
            Path(a.get("path", "")).unlink(missing_ok=True)
        except Exception:
            pass
    total = torch.cuda.get_device_properties(0).total_memory
    peak = torch.cuda.max_memory_reserved()
    return {"ok": True, "took": round(took, 1), "load": round(t1 - t0, 1),
            "peak_gb": round(peak / 2**30, 2), "total_gb": round(total / 2**30, 2)}


def main() -> int:
    if "--try" in sys.argv:
        cfg = json.loads(sys.argv[sys.argv.index("--try") + 1])
        try:
            r = try_one(cfg)
        except Exception as ex:  # out of memory etc.
            r = {"ok": False, "why": f"{type(ex).__name__}: {str(ex)[:300]}"}
        print("AUTOTUNE_RESULT " + json.dumps(r), flush=True)
        return 0

    import engine_bridge as eb
    import torch
    if not torch.cuda.is_available():
        print("  Your graphics card couldn't be reached - skipping the tune-up.")
        return 1
    gpu = torch.cuda.get_device_name(0)
    vram = torch.cuda.get_device_properties(0).total_memory / 2**30
    tuned = {}
    if eb.TUNED_FILE.exists():
        try:
            tuned = json.loads(eb.TUNED_FILE.read_text(encoding="utf-8"))
        except Exception:
            tuned = {}
    if tuned.get("_tuned_for") == gpu and "--force" not in sys.argv:
        print(f"  Already tuned for your {gpu} - keeping those settings.")
        return 0

    print(f"  Tuning for your {gpu} ({vram:.0f} GB). This happens once and takes a few minutes...")
    chosen, report = None, []
    for cfg in candidates(eb.MODE, vram):
        print(f"   - trying '{cfg['name']}' with a full 6-minute test song...", flush=True)
        p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--try", json.dumps(cfg)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        line = next((l for l in p.stdout.splitlines()[::-1] if l.startswith("AUTOTUNE_RESULT ")), None)
        r = json.loads(line.split(" ", 1)[1]) if line else {"ok": False, "why": (p.stderr or "crashed")[-300:]}
        report.append({**cfg, **r})
        if r.get("ok") and r["peak_gb"] < r["total_gb"] * 0.97 and r["took"] < 900:
            print(f"     works: 6-minute song in {r['took']:.0f}s, using {r['peak_gb']:.1f} of {r['total_gb']:.0f} GB")
            chosen = (cfg, r)
            break
        print(f"     doesn't fit this card ({r.get('why') or 'too slow or too close to the memory limit'})")

    if not chosen:
        print("  Couldn't find a setup that fits - the studio will use its safest settings.")
        cfg, r = candidates(eb.MODE, 0)[0], {"took": 400.0}
    else:
        cfg, r = chosen
    overhead = 15.0
    result = {k: v for k, v in cfg.items() if k != "name"}
    result.update({
        "_tuned_for": gpu, "_vram_gb": round(vram, 1), "_mode": eb.MODE, "_setup": cfg["name"],
        "_tuned_on": time.strftime("%Y-%m-%d %H:%M"), "_report": report,
        "fallback_dit_model": "acestep-v15-turbo",
        "seconds_per_minute": round(max(5.0, (r["took"] - overhead) / (TEST_SECONDS / 60)), 1),
        "overhead_seconds": overhead,
    })
    eb.RUNTIME.mkdir(exist_ok=True)
    eb.TUNED_FILE.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"  Saved: '{cfg['name']}' - the studio will always use this on this PC.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
