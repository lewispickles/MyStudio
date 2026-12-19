"""Speed/memory test used to pick the best settings for this PC.

usage: python benchmark.py <dtype> <dit_model> <duration> [offload]
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import os

dtype = sys.argv[1]
os.environ["ACESTEP_ROCM_DTYPE"] = dtype
import engine_bridge as eb  # noqa: E402

settings = dict(eb.SETTINGS)
settings.update(dtype=dtype, dit_model=sys.argv[2],
                offload_to_cpu=len(sys.argv) > 4 and sys.argv[4] == "offload")
if len(sys.argv) > 5:
    settings["lm_model"] = sys.argv[5]
duration = float(sys.argv[3])

import torch  # noqa: E402

out = Path(eb.ROOT) / "runtime" / "bench"
out.mkdir(parents=True, exist_ok=True)
e = eb.Engine(settings)
t0 = time.time()
e.load()
load_s = time.time() - t0
torch.cuda.reset_peak_memory_stats()

t0 = time.time()
s = e.write_song("an uplifting piano house track about dancing all night with friends", False)
write_s = time.time() - t0
print("WRITE:", s.success, s.error, "| caption:", s.caption[:120], "| bpm", s.bpm, s.keyscale)
print(s.lyrics[:400])

times = []
for i in range(2):
    t0 = time.time()
    r = e.make_music(caption="piano house, uplifting, chopped piano chords, four-on-the-floor kick, "
                             "warm bassline, soulful female vocals, 124 bpm",
                     lyrics=s.lyrics, instrumental=False, duration=duration, bpm=124,
                     keyscale="", language="en", seed=1234 + i, save_dir=str(out))
    times.append(time.time() - t0)
    print("GEN", i, r.success, r.error, [a.get("path") for a in r.audios], f"{times[-1]:.1f}s")

res = dict(dtype=dtype, model=sys.argv[2], lm=settings["lm_model"], duration=duration, offload=settings["offload_to_cpu"],
           load_s=round(load_s, 1), write_s=round(write_s, 1), gen_s=[round(t, 1) for t in times],
           peak_vram_gb=round(torch.cuda.max_memory_allocated() / 2**30, 2))
print("RESULT", json.dumps(res))
with open(out / "results.jsonl", "a") as f:
    f.write(json.dumps(res) + "\n")
