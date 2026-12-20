"""Report on every take of a song: words heard clearly, in key, rushed beat.  python takes_report.py "<song id>" ..."""
import json
import sys
from pathlib import Path

import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import keycheck  # noqa: E402

SONGS = Path(__file__).resolve().parents[2] / "My Songs"
for sid in sys.argv[1:]:
    folder = SONGS / sid
    m = json.loads((folder / "song.json").read_text(encoding="utf-8"))
    print(f"== {m['title']} ({m['genre']}, {m.get('style_variant')})")
    for t in m.get("take_list", []):
        n = t["n"]
        if n == m.get("take", 1):
            x, sr = sf.read(str(folder / "_original.flac"), always_2d=True)
            v, _ = sf.read(str(folder / "_vocals.flac"), always_2d=True)
        else:
            x, sr = sf.read(str(folder / "_takes" / f"take{n}.flac"), always_2d=True)
            v, _ = sf.read(str(folder / "_takes" / f"take{n}_vocals.flac"), always_2d=True)
        k = keycheck.check(x, v, sr)
        f = t.get("features", {})
        print(f"  take {n}{' *' if n == m.get('take', 1) else '  '} words {f.get('clarity')}  "
              f"rushed {f.get('double_time')}  key {k['key']:9} off-scale {k['off_scale']}  "
              f"tuning gap {k['tuning_gap']}c  in_key {k['in_key']}")
