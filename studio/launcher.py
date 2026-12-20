"""Double-click entry point: start the studio quietly (or just reopen it if it's already running)."""
import socket
import subprocess
import sys
import webbrowser
from pathlib import Path

PORT = 7865
ROOT = Path(__file__).resolve().parent.parent
URL = f"http://127.0.0.1:{PORT}"


def running() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


if "--after" in sys.argv:  # restarting: wait for the previous copy to let go of the port
    import time
    for _ in range(40):
        if not running():
            break
        time.sleep(0.25)

if running():
    if "--no-browser" not in sys.argv:
        webbrowser.open(URL)
    sys.exit(0)

venv = ROOT / "runtime" / "venv" / "Scripts"
pyw = venv / "pythonw.exe"
log = open(ROOT / "runtime" / "studio.log", "w", encoding="utf-8", errors="replace")
subprocess.Popen(
    [str(pyw if pyw.exists() else venv / "python.exe"), "-u", str(ROOT / "studio" / "server.py"),
     *[a for a in sys.argv[1:] if a in ("--no-browser", "--stay-on")]],
    cwd=str(ROOT / "studio"), stdout=log, stderr=subprocess.STDOUT,
    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0),
)
