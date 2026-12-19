"""Checks GitHub for a newer version of the studio and installs it on request.

Only asks GitHub's public releases page for the latest version number — nothing about you
or your songs is sent. Checks at start-up and then every 6 hours.
"""
from __future__ import annotations

import json
import re
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

REPO = "lewispickles/MyStudio"
ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "VERSION"
API = f"https://api.github.com/repos/{REPO}/releases/latest"

state = {"current": "", "latest": None, "available": False, "notes": "", "page": None,
         "installer": None, "checked": None, "installing": False, "error": None}


def current_version() -> str:
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip()
    except Exception:
        return "0.0.0"


def _ver(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", v or "0")[:3]) or (0,)


def check() -> dict:
    state["current"] = current_version()
    try:
        req = urllib.request.Request(API, headers={"Accept": "application/vnd.github+json",
                                                   "User-Agent": "MyStudio-update-check"})
        with urllib.request.urlopen(req, timeout=10) as r:
            rel = json.load(r)
        latest = (rel.get("tag_name") or "").lstrip("vV")
        asset = next((a for a in rel.get("assets", []) if a.get("name", "").lower().endswith(".exe")), None)
        state.update(latest=latest, available=_ver(latest) > _ver(state["current"]),
                     notes=(rel.get("body") or "")[:2000], page=rel.get("html_url"),
                     installer=asset and {"url": asset["browser_download_url"], "name": asset["name"],
                                          "size": asset.get("size", 0)},
                     checked=time.strftime("%Y-%m-%d %H:%M"), error=None)
    except Exception as e:  # offline, or no release yet - just try again later
        state.update(checked=time.strftime("%Y-%m-%d %H:%M"), error=str(e)[:200])
    return state


def start_background_checks(every_hours: float = 6) -> None:
    def loop():
        while True:
            check()
            time.sleep(every_hours * 3600)
    threading.Thread(target=loop, daemon=True).start()


def install(shutdown) -> None:
    """Download the new installer and run it quietly; it updates the files, keeps your songs,
    models and tuned settings, and reopens the studio when it's done."""
    if not state.get("installer"):
        raise RuntimeError("No installer is attached to the latest release.")
    state.update(installing=True, error=None)
    try:
        dest_dir = ROOT / "runtime" / "updates"
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / state["installer"]["name"]
        req = urllib.request.Request(state["installer"]["url"], headers={"User-Agent": "MyStudio-updater"})
        with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        subprocess.Popen([str(dest), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/DIR={ROOT}"],
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        threading.Timer(1.0, shutdown).start()
    except Exception as e:
        state.update(installing=False, error=str(e)[:200])
        raise
