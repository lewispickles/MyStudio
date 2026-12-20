"""Download a model from Hugging Face with a clear progress bar, resuming and retrying if the
internet connection drops.

    python fetch.py <repo> <folder> --label "music models" [--allow "*.json" "*.safetensors" ...]

Files already there (and complete) are skipped, so re-running is quick and safe.
Also used from inside the studio (fetch(..., on_progress=...)) for the Best-quality model.
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")  # we draw our own
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")

import logging
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)  # no "install hf_xet" chatter

RETRIES = 8
SMALL = 10 * 1024 * 1024  # small files (configs, code) only need to exist; the engine may update them


def _human(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{n / 1e6:.0f} MB"


def _eta(sec: float) -> str:
    if sec != sec or sec <= 0 or sec > 360000:
        return ""
    m = int(sec // 60)
    return f"about {m // 60} h {m % 60} min left" if m >= 60 else (f"about {m + 1} min left" if m else "under a minute left")


def _files(repo: str, allow: list[str] | None):
    from huggingface_hub import HfApi
    last = None
    for attempt in range(RETRIES):
        try:
            info = HfApi().model_info(repo, files_metadata=True)
            out = [(s.rfilename, s.size or 0) for s in info.siblings]
            if allow:
                out = [f for f in out if any(fnmatch.fnmatch(f[0], p) or fnmatch.fnmatch(Path(f[0]).name, p) for p in allow)]
            return out
        except Exception as e:  # noqa: BLE001
            last = e
            wait = min(60, 5 * 2 ** attempt)
            _say(f"Couldn't reach the download server ({_short(e)}) - trying again in {wait} s...")
            time.sleep(wait)
    raise RuntimeError(f"couldn't reach the download server: {_short(last)}")


def _short(e) -> str:
    s = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
    return s[:120]


def _say(msg: str) -> None:
    sys.stdout.write("\r" + " " * 100 + "\r     " + msg + "\n")
    sys.stdout.flush()


def _done(folder: Path, name: str, size: int) -> bool:
    p = folder / name
    if not p.is_file():
        return False
    return size < SMALL or p.stat().st_size == size


def _partial_bytes(folder: Path) -> int:
    cache = folder / ".cache" / "huggingface" / "download"
    if not cache.exists():
        return 0
    return sum(f.stat().st_size for f in cache.rglob("*.incomplete") if f.is_file())


def fetch(repo: str, folder: str | Path, allow: list[str] | None = None, on_progress=None,
          label: str = "") -> None:
    """Download what's missing. on_progress(done_bytes, total_bytes, bytes_per_sec) is called
    about twice a second; without it a progress bar is printed."""
    from huggingface_hub import hf_hub_download
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    files = _files(repo, allow)
    total = sum(s for _, s in files) or 1
    todo = [(n, s) for n, s in files if not _done(folder, n, s)]
    have = total - sum(s for _, s in todo)
    if not todo:
        if on_progress:
            on_progress(total, total, 0)
        else:
            _say(f"{label or repo}: already downloaded ({_human(total)}).")
        return

    state = {"finished": have, "error": None, "busy": True}

    def work():
        try:
            for name, size in todo:
                for attempt in range(RETRIES):
                    try:
                        hf_hub_download(repo, name, local_dir=str(folder))
                        break
                    except Exception as e:  # noqa: BLE001  (resumes from where it stopped next time)
                        if attempt == RETRIES - 1:
                            raise
                        wait = min(60, 5 * 2 ** attempt)
                        _say(f"The connection dropped ({_short(e)}). Resuming in {wait} s "
                             f"(try {attempt + 2} of {RETRIES})...")
                        time.sleep(wait)
                state["finished"] += size
        except Exception as e:  # noqa: BLE001
            state["error"] = e
        finally:
            state["busy"] = False

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t0, b0 = time.time(), None
    samples: list[tuple[float, int]] = []
    while state["busy"]:
        done = min(total, state["finished"] + _partial_bytes(folder))
        now = time.time()
        samples = [x for x in samples if now - x[0] < 20] + [(now, done)]
        speed = (done - samples[0][1]) / max(1e-6, now - samples[0][0]) if len(samples) > 1 else 0
        if on_progress:
            on_progress(done, total, speed)
        else:
            frac = done / total
            bar = "█" * int(frac * 28) + "░" * (28 - int(frac * 28))
            rate = f"{speed / 1e6:.1f} MB/s" if speed > 0 else "starting..."
            line = f"     [{bar}] {frac:4.0%}  {_human(done)} of {_human(total)}  {rate}  {_eta((total - done) / speed) if speed > 0 else ''}"
            sys.stdout.write("\r" + line.ljust(110)[:110])
            sys.stdout.flush()
        time.sleep(0.5)
    t.join()
    if state["error"] is not None:
        if not on_progress:
            sys.stdout.write("\n")
        raise RuntimeError(f"the download of {label or repo} didn't finish: {_short(state['error'])}")
    if on_progress:
        on_progress(total, total, 0)
    else:
        sys.stdout.write("\r" + f"     [{'█' * 28}] 100%  {_human(total)} - done".ljust(110) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("folder")
    ap.add_argument("--label", default="")
    ap.add_argument("--allow", nargs="*")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    try:
        fetch(a.repo, a.folder, a.allow, label=a.label)
    except Exception as e:  # noqa: BLE001
        print(f"\n     Download stopped: {e}")
        print("     Check the internet connection, then run the installer (or fix-it.bat) again -")
        print("     it carries on from where it stopped.")
        sys.exit(1)
