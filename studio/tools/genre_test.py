"""End-to-end test: queue several songs through the studio API and check the results."""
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


TESTS = [
    dict(idea="sunshine on the beach, forgetting all my worries", genre="reggae", voice="male", mood="chilled", length="normal"),
    dict(idea="two people who keep missing each other at the wrong time", genre="pop", voice="duet", mood="emotional", length="normal"),
    dict(idea="late night city lights from a rooftop", genre="deep_house", voice="none", mood="chilled", length="normal"),
    dict(idea="jack your body on the warehouse floor", genre="chicago_house", voice="female", mood="energetic", length="short"),
]

import sys  # noqa: E402

if len(sys.argv) > 1:
    TESTS = [
        dict(idea="jack your body on the warehouse floor", genre="chicago_house", voice="female", mood="energetic", length="short"),
        dict(idea="I'm in love with the summer and I can't stop dancing", genre="piano_house", voice="male", mood="happy", length="short"),
    ]

jobs = []
for t in TESTS:
    j = call("/api/make", t)
    jobs.append((t, j["job"], time.time()))
    print("queued", t["genre"], j)

for t, jid, t0 in jobs:
    while True:
        s = call(f"/api/job/{jid}")
        if s["state"] in ("done", "error"):
            break
        time.sleep(2)
    if s["state"] == "error":
        print("FAIL", t["genre"], s.get("error"))
        continue
    song = s["song"]
    wav = SONGS / song["id"] / song["wav"]
    data, sr = sf.read(str(wav))
    rms = float(np.sqrt((data ** 2).mean()))
    mp3_ok = (SONGS / song["id"] / (song["mp3"] or "x")).exists()
    print(f'OK {t["genre"]:14} "{song["title"]}" {song["seconds"]}s rms={rms:.3f} mp3={mp3_ok} '
          f'took={s.get("took")}s lyrics_lines={len(song["lyrics"].splitlines())}')
