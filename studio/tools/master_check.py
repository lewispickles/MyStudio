"""Run the mastering chain on existing songs and report loudness, peak, low-end share and timing."""
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import master  # noqa: E402

songs = Path(__file__).resolve().parent.parent.parent / "My Songs"
out = Path(__file__).resolve().parent.parent.parent / "runtime" / "master-check"
out.mkdir(parents=True, exist_ok=True)


def low(x, sr):
    spec = np.abs(np.fft.rfft(x.mean(axis=1))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / sr)
    return spec[(f > 30) & (f < 150)].sum() / spec[f > 30].sum() * 100


def side_low(x, sr):
    s = (x[:, 0] - x[:, 1]) / 2
    spec = np.abs(np.fft.rfft(s)) ** 2
    f = np.fft.rfftfreq(len(s), 1 / sr)
    return spec[(f > 30) & (f < 100)].sum()


import json  # noqa: E402
PRESETS = {g["id"]: g for g in json.loads((Path(__file__).resolve().parents[1] / "presets.json")
                                          .read_text(encoding="utf-8"))["genres"]}

for name, group in (("tide let", "reggae"), ("dancing in the light", "house"), ("late night", "deep_house")):
    wav = next(p for p in songs.glob("*/*.wav") if name in p.parent.name.lower() and "bass" not in p.parent.name.lower())
    x, sr = sf.read(str(wav), always_2d=True)
    print(wav.parent.name[:60], f"| original: {master.loudness(x, sr):.1f} LUFS, peak {np.abs(x).max():.2f}, low {low(x, sr):.0f}%")
    for lvl in ("normal", "more", "heavy"):
        t = time.time()
        y, rep = master.master(x, sr, master.auto_settings(PRESETS[group], lvl, x, sr))
        sf.write(str(out / f"{name[:10]}-{lvl}.wav"), y, sr)
        print(f"   {lvl:6} -> {rep['lufs_after']:.1f} LUFS (target {rep['target']}), peak {rep['peak']}, "
              f"low {low(y, sr):.0f}%, side-bass {side_low(y, sr) / (side_low(x, sr) + 1e-9):.2f}x, {time.time() - t:.1f}s")
