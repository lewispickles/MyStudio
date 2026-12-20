"""Experiment: average lyric clarity (word accuracy) of a settings variant over several takes.

    python tune_test.py NAME TAKES '{"settings": {...}, "extra": {...}}'
Alternates two test songs (female vocal house / male pop). Appends results to
runtime/work/tune_results.jsonl.
"""
import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine_bridge as eb  # noqa: E402
import listen  # noqa: E402
import soundfile as sf  # noqa: E402

NAME, TAKES = sys.argv[1], int(sys.argv[2])
CFG = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
SONGS = [
    {"caption": "modern vocal house club anthem, punchy four-on-the-floor kick, tight claps, rolling bassline, "
                "lush chord stabs, big catchy vocal hook, euphoric build-up and drop, soulful powerful female lead vocal",
     "bpm": 124, "lyrics": """[Intro - drums only]

[Verse 1]
City lights are calling out my name
Every heartbeat burning like a flame
Hands up high, we never feel the same
Tonight we're gonna play a different game

[Chorus]
Take me higher, take me to the sky
Feel the fire, never say goodbye
Take me higher, you and I
We're alive, we're alive tonight

[Drop]

[Outro - drums only]"""},
    {"caption": "modern chart pop, catchy hook, punchy drums, deep bass, bright synths and guitars, polished "
                "radio-ready production, clear male lead vocal",
     "bpm": 112, "lyrics": """[Intro]

[Verse 1]
I found your letter in the pocket of my coat
Three little words in the handwriting I know
Summer was ending but I never let it go
Now I'm standing at your door in the snow

[Chorus]
So tell me now, are you still the one
Dancing with me underneath the sun
Tell me now before the night is done
I'm still running, still running

[Outro]"""},
]

settings = dict(eb.SETTINGS)
settings.update(CFG.get("settings", {}))
e = eb.Engine(settings)
e.load()
out = eb.ROOT / "runtime" / "work" / "tune"
out.mkdir(parents=True, exist_ok=True)
accs, times = [], []
for i in range(TAKES):
    song = SONGS[i % 2]
    seed = 2000 + i
    t = time.time()
    res = e.make_music(caption=song["caption"] + CFG.get("caption_add", ""), lyrics=song["lyrics"], instrumental=False, duration=60,
                       bpm=song["bpm"], keyscale="", language="en", seed=seed, save_dir=str(out),
                       extra=CFG.get("extra"))
    took = time.time() - t
    path = Path(res.audios[0]["path"])
    data, sr = sf.read(str(path), always_2d=True)
    t2 = time.time()
    acc, heard = listen.clarity(data, sr, song["lyrics"])
    listen_s = time.time() - t2
    path.unlink(missing_ok=True)
    accs.append(acc)
    times.append(took)
    print(json.dumps({"cfg": NAME, "take": i, "song": i % 2, "acc": round(acc, 3), "gen_s": round(took, 1),
                      "listen_s": round(listen_s, 1)}), flush=True)
summary = {"cfg": NAME, "n": TAKES, "mean_acc": round(statistics.mean(accs), 3),
           "sd": round(statistics.stdev(accs), 3) if len(accs) > 1 else 0,
           "mean_gen_s": round(statistics.mean(times), 1), "config": CFG}
print("SUMMARY " + json.dumps(summary), flush=True)
with open(eb.ROOT / "runtime" / "work" / "tune_results.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(summary) + "\n")
