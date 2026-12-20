"""Experiment: does a style text leave room for the vocal? Makes short songs through a running studio
and measures, in the sung sections, how loud the vocal is against the music (and words heard clearly).

    python style_test.py STYLES.json [takes]
STYLES.json: {"name": "style text", ...}
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine_bridge  # noqa: E402,F401
import listen  # noqa: E402
import stems  # noqa: E402

API = "http://127.0.0.1:7865"
LYRICS = """[Intro - drums only]

[Verse 1]
Lights cut bright, bodies move fast
Sweat on skin, no time to talk
She's in the corner, eyes locked tight
I don't need words, I see the light

[Build]
Move! Move!
Feel it! Feel it!

[Chorus]
Flash in the crowd!
Flash in the crowd!
Beat down the wall!
We're alive, flash in the crowd!

[Drop]

[Outro]"""


def call(path, body=None):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"}, method="POST" if body is not None else "GET")
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


def rhythm(x, sr, bpm):
    """How busy the drums are: kick/bass pulse at double the set tempo (feels rushed), and hi-hat hits per beat."""
    from scipy.signal import stft, find_peaks
    m = x.mean(1)[int(10 * sr):]
    f, _, z = stft(m, sr, nperseg=2048, noverlap=2048 - 512)
    s = np.abs(z)
    hop = 512 / sr

    def env(lo, hi):
        sel = (f >= lo) & (f < hi)
        fl = np.maximum(0, np.diff(np.log1p(s[sel]), axis=1)).sum(0)
        return fl - fl.mean()

    def ac_at(e, period_s):
        ac = np.correlate(e, e, "full")[len(e) - 1:]
        lag = int(round(period_s / hop))
        return ac[max(1, lag - 1):lag + 2].max() / ac[0]

    beat = 60.0 / bpm
    kick = env(30, 150)
    double = ac_at(kick, beat / 2) / max(1e-6, ac_at(kick, beat))
    hh = env(6000, 16000)
    pk, _ = find_peaks(hh, height=np.percentile(hh, 90), distance=2)
    per_beat = len(pk) / (len(hh) * hop) * beat
    return float(double), float(per_beat)


def vocal_vs_music(x, sr):
    v = stems.vocals(x, sr)
    rest = x - v
    block = int(0.5 * sr)
    n = len(x) // block
    vb = np.array([np.sqrt(np.mean(v[i * block:(i + 1) * block] ** 2)) for i in range(n)])
    rb = np.array([np.sqrt(np.mean(rest[i * block:(i + 1) * block] ** 2)) for i in range(n)])
    vdb, rdb = 20 * np.log10(vb + 1e-9), 20 * np.log10(rb + 1e-9)
    sing = vdb > np.percentile(vdb, 95) - 15
    rel = (vdb - rdb)[sing]
    return float(np.median(rel)), float(np.percentile(rel, 10))  # typical, and the most buried moments


styles = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
takes = int(sys.argv[2]) if len(sys.argv) > 2 else 3
GENRE = sys.argv[3] if len(sys.argv) > 3 else "bass_house"
BPM = int(sys.argv[4]) if len(sys.argv) > 4 else 126
songs_dir = None
for name, style in styles.items():
    for k in range(takes):
        job = call("/api/make", {"idea": "test", "genre": GENRE, "bpm": BPM, "voice": "female", "length": "short",
                                 "lyrics": LYRICS, "style": style, "title": f"style test {name} {k + 1}",
                                 "takes": 1, "bass": "normal", "seed": 500 + k})["job"]
        while True:
            st = call(f"/api/job/{job}")
            if st["state"] in ("done", "error"):
                break
            time.sleep(2)
        if st["state"] == "error":
            print(json.dumps({"style": name, "take": k + 1, "error": st.get("error")}), flush=True)
            continue
        song = st["song"]
        folder = Path(__file__).resolve().parents[2] / "My Songs" / song["id"]
        x, sr = sf.read(str(folder / "_original.flac"), always_2d=True)
        med, worst = vocal_vs_music(x, sr)
        acc, _ = listen.clarity(x, sr, LYRICS)
        dbl, hats = rhythm(x, sr, BPM)
        print(json.dumps({"style": name, "take": k + 1, "double_time": round(dbl, 2), "hats_per_beat": round(hats, 1),
                          "vocal_vs_music_db": round(med, 1),
                          "most_buried_db": round(worst, 1), "words_clear": round(acc, 2), "id": song["id"]}),
              flush=True)
