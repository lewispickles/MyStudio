"""Quick check: split one song into stems and report timing / levels."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine_bridge  # noqa: F401,E402  (environment: caches, ROCm settings)
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import stems  # noqa: E402

songs = Path(__file__).resolve().parents[2] / "My Songs"
name = sys.argv[1] if len(sys.argv) > 1 else "jack your body"
folder = next(p for p in sorted(songs.iterdir()) if name in p.name.lower())
src = folder / "_original.flac"
data, sr = sf.read(str(src), always_2d=True)
out = Path(__file__).resolve().parents[2] / "runtime" / "work" / "stems_test"
t = time.time()
files = stems.separate(data, sr, out, "test")
print(f"{folder.name}: {len(data) / sr:.0f}s song split in {time.time() - t:.1f}s")
total = 0
for f in files:
    y, _ = sf.read(str(out / f["file"]), always_2d=True)
    total = total + y
    print(f"  {f['name']:7} rms {20 * np.log10(np.sqrt((y ** 2).mean()) + 1e-9):6.1f} dB  silent={f['silent']}")
err = 20 * np.log10(np.sqrt(((total - data) ** 2).mean()) / np.sqrt((data ** 2).mean()))
print(f"  stems re-summed vs original: {err:.1f} dB error (lower is better)")
