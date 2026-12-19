"""Make new songs at different bass settings and compare their low end."""
import json
import time
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

BASE = "http://127.0.0.1:7865"
SONGS = Path(__file__).resolve().parent.parent.parent / "My Songs"


def call(path, body=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json"},
                                 method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def low_share(path):
    x, sr = sf.read(str(path), always_2d=True)
    spec = np.abs(np.fft.rfft(x.mean(axis=1))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / sr)
    return spec[(f > 30) & (f < 150)].sum() / spec[f > 30].sum(), np.abs(x).max()


while not call("/api/status")["ready"]:
    time.sleep(3)

for genre, lvl in (("house", "heavy"), ("reggae", "more")):
    j = call("/api/make", dict(idea="feeling the sunshine with my people", genre=genre, voice="female",
                               mood="happy", length="short", bass=lvl))["job"]
    while (s := call(f"/api/job/{j}"))["state"] not in ("done", "error"):
        time.sleep(2)
    if s["state"] == "error":
        print("FAIL", genre, s["error"])
        continue
    song = s["song"]
    share, peak = low_share(SONGS / song["id"] / song["wav"])
    print(f'{genre:7} bass={lvl:6} "{song["title"]}" low-end {share * 100:.1f}% peak {peak:.3f} took {s["took"]}s')
    print("   style:", song["style"][:200])
