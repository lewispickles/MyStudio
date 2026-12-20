"""Side-by-side: the same song (same lyrics, style and seed) made with Fast and with Best quality.

Run with the studio open:  python quality_test.py [genre ...]
Prints how long each took, how clearly the words came through and how steady the beat is.
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import learning  # noqa: E402
import listen  # noqa: E402

API = "http://127.0.0.1:7865"
BPM = {g["id"]: g["bpm"] for g in json.loads((Path(__file__).resolve().parents[1] / "presets.json").read_text(encoding="utf-8"))["genres"]}
SONGS = Path(__file__).resolve().parents[2] / "My Songs"
IDEAS = {
    "reggae": "sitting on the porch with my grandad listening to old records",
    "house": "the first warm night of summer when the whole city comes out",
    "afrobeats": "dancing with my best friend at her wedding",
}


def call(path, body=None):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"}, method="POST" if body is not None else "GET")
    return json.loads(urllib.request.urlopen(req, timeout=900).read())


def make(body):
    job = call("/api/make", body)["job"]
    while True:
        st = call(f"/api/job/{job}")
        if st["state"] in ("done", "error"):
            return st
        time.sleep(3)


genres = [a for a in sys.argv[1:] if not a.startswith("--")][:sys.argv.index("--steps") - 1] if "--steps" in sys.argv else (sys.argv[1:] or ["reggae", "house"])
plans = []
for g in genres:
    w = call("/api/write", {"idea": IDEAS.get(g, "a summer night drive"), "genre": g, "voice": "female",
                            "mood": None, "length": "normal"})
    plans.append((g, w))
    print(f"[{g}] lyrics written: {w['title']}", flush=True)

results = []
VARIANTS = [("fast", None), ("best", None)]
if "--steps" in sys.argv:  # e.g. --steps 50 30 : Best at each step count
    i = sys.argv.index("--steps")
    VARIANTS = [("best", int(s)) for s in sys.argv[i + 1:]]
for quality, steps in VARIANTS:  # grouped by quality so the model only swaps once
    for g, w in plans:
        st = make({"idea": IDEAS.get(g, ""), "genre": g, "voice": "female", "length": "normal",
                   "lyrics": w["lyrics"], "style": w["style"], "title": f"{w['title']} ({quality}{' ' + str(steps) if steps else ''})",
                   "takes": 1, "bass": "more", "seed": 4242, "quality": quality, "steps": steps})
        if st["state"] == "error":
            print(json.dumps({"genre": g, "quality": quality, "error": st.get("error")}), flush=True)
            continue
        song = st["song"]
        folder = SONGS / song["id"]
        x, sr = sf.read(str(folder / "_original.flac"), always_2d=True)
        v, _ = sf.read(str(folder / "_vocals.flac"), always_2d=True)
        acc, _ = listen.clarity(x, sr, w["lyrics"], vocals=v)
        f = learning.measure(x, sr, BPM.get(g, 110), v, acc)
        import keycheck
        k = keycheck.check(x, v, sr)
        row = {"genre": g, "quality": quality, "steps": steps, "in_key": k["in_key"], "took_s": st.get("took"), "words_clear": round(acc, 2),
               "double_time": f.get("double_time"), "vocal_vs_music_db": f.get("vocal_vs_music"),
               "mp3": str(folder / song["mp3"])}
        results.append(row)
        print(json.dumps(row), flush=True)
