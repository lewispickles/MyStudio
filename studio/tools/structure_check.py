"""Offline check: arrange sample lyrics for each form/length/phrase, and master a song with each look."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import structure  # noqa: E402

SAMPLE = """[Verse 1]
a1
a2
a3
a4
a5
a6
a7
a8
[Pre-Chorus]
p1
p2
p3
p4
[Chorus]
c1
c2
c3
c4
c5
c6
[Verse 2]
b1
b2
b3
b4
b5
b6
b7
b8
[Bridge]
r1
r2
r3
r4
"""

for form in ("club", "song", "rap", "chill"):
    for length in ("short", "normal", "extended"):
        for phrase in (16, 32, 64):
            out = structure.arrange(SAMPLE, form, length, phrase)
            tags = [l for l in out.splitlines() if l.startswith("[")]
            sung = sum(1 for l in out.splitlines() if l and not l.startswith("["))
            if length == "normal" or (form == "club" and phrase == 32):
                print(f"{form:5} {length:8} {phrase:2} beats: {len(tags):2} sections, {sung:2} lines | "
                      + " ".join(t[1:-1].split(" - ")[0] for t in tags))

print()
print(structure.arrange(SAMPLE, "club", "normal", 32))

if len(sys.argv) > 1:  # also master one song with every control at extremes
    import numpy as np
    import soundfile as sf
    import master
    songs = Path(__file__).resolve().parents[2] / "My Songs"
    folder = next(p for p in sorted(songs.iterdir()) if sys.argv[1] in p.name.lower() and (p / "_original.flac").exists())
    x, sr = sf.read(str(folder / "_original.flac"), always_2d=True)
    presets = {g["id"]: g for g in json.loads((Path(__file__).resolve().parents[1] / "presets.json").read_text("utf-8"))["genres"]}
    for name, s in (("auto house", master.auto_settings(presets["house"], "normal", x, sr)),
                    ("auto afro", master.auto_settings(presets["afro_house"], "more", x, sr)),
                    ("stream", {"lufs": -14, "punch": 0.3}),
                    ("extreme", {"bass": 12, "sub": 9, "mud": -6, "presence": 6, "air": 6, "punch": 1, "width": 1.6, "lufs": -6})):
        t = time.time()
        y, rep = master.master(x, sr, s)
        print(f"{name:10} -> {rep['lufs_after']:6.1f} LUFS (target {rep['target']}), peak {rep['peak']}, "
              f"finite={np.isfinite(y).all()}, {time.time() - t:.1f}s")
