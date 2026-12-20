"""Is the singer in key with the music?

Two measures, from the separated vocal and the rest of the mix:
  off_scale  - share of the sung notes' energy that falls outside the music's key (major or minor
               scale). In-key songs sit low; a singer in a different key sits much higher.
  tuning_gap - how far apart (in cents, 0-50) the singer's tuning and the music's tuning are.
               A singer a quarter-tone off sounds "out of tune" even when the notes are "right".
"""
from __future__ import annotations

import numpy as np

MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
SCALE_MAJOR = [0, 2, 4, 5, 7, 9, 11]
SCALE_MINOR = [0, 2, 3, 5, 7, 8, 10, 11]  # natural minor + the raised 7th of harmonic minor


def _mono(x):
    x = np.asarray(x, dtype=np.float32)
    return x.mean(axis=1) if x.ndim == 2 else x


def _peaks(x, sr, lo=80.0, hi=1500.0, max_seconds=120):
    """Spectral peaks per frame: (midi pitch as float, weight)."""
    from scipy.signal import stft
    m = _mono(x)
    if len(m) > max_seconds * sr:  # the middle of the song is plenty
        start = (len(m) - max_seconds * sr) // 2
        m = m[start:start + max_seconds * sr]
    step = max(1, sr // 16000)
    m, sr = m[::step], sr // step
    f, _, z = stft(m, sr, nperseg=4096, noverlap=4096 - 1024)
    s = np.abs(z)
    band = (f >= lo) & (f <= hi)
    f, s = f[band], s[band]
    # local maxima along frequency, above a per-frame floor
    left, right = s[1:-1] > s[:-2], s[1:-1] > s[2:]
    is_peak = np.zeros_like(s, dtype=bool)
    is_peak[1:-1] = left & right
    floor = np.percentile(s, 90, axis=0, keepdims=True)
    is_peak &= s > floor
    fi, ti = np.nonzero(is_peak)
    if len(fi) == 0:
        return np.array([]), np.array([])
    # refine the peak frequency (parabolic interpolation)
    a, b, c = np.log(s[fi - 1, ti] + 1e-9), np.log(s[fi, ti] + 1e-9), np.log(s[np.minimum(fi + 1, len(f) - 1), ti] + 1e-9)
    p = 0.5 * (a - c) / np.where(np.abs(a - 2 * b + c) < 1e-9, 1e-9, a - 2 * b + c)
    freq = f[fi] + np.clip(p, -0.5, 0.5) * (f[1] - f[0])
    midi = 69 + 12 * np.log2(np.maximum(freq, 1.0) / 440.0)
    return midi, np.log1p(s[fi, ti])


def _tuning(midi, w):
    """Circular mean of the fractional part, in cents (-50..50)."""
    ang = 2 * np.pi * (midi - np.round(midi))
    return float(np.angle(np.sum(w * np.exp(1j * ang))) / (2 * np.pi) * 100)


def _chroma(midi, w, tuning_cents):
    pc = np.mod(np.round(midi - tuning_cents / 100.0), 12).astype(int)
    return np.bincount(pc, weights=w, minlength=12)


def key_of(chroma):
    best = (-2.0, 0, "major")
    for k in range(12):
        for name, prof in (("major", MAJOR), ("minor", MINOR)):
            r = np.corrcoef(chroma, np.roll(prof, k))[0, 1]
            if r > best[0]:
                best = (r, k, name)
    return best[1], best[2]


def check(x, vocals, sr) -> dict:
    """{'key', 'off_scale', 'tuning_gap', 'in_key'} - in_key is 0..1 (1 = fits well)."""
    music = np.asarray(x)[: len(vocals)] - np.asarray(vocals)[: len(x)]
    mm, mw = _peaks(music, sr, 60.0, 2000.0)
    vm, vw = _peaks(vocals, sr, 100.0, 1200.0)
    if len(mm) < 50 or len(vm) < 50:
        return {"key": "", "off_scale": None, "tuning_gap": None, "in_key": None}
    mt, vt = _tuning(mm, mw), _tuning(vm, vw)
    gap = abs((vt - mt + 50) % 100 - 50)
    root, mode = key_of(_chroma(mm, mw, mt))
    scale = {(root + i) % 12 for i in (SCALE_MAJOR if mode == "major" else SCALE_MINOR)}
    vc = _chroma(vm, vw, mt)  # the singer's notes, heard against the music's tuning
    off = float(sum(vc[i] for i in range(12) if i not in scale) / max(1e-9, vc.sum()))
    # 0..1 score: off-scale share 0.15 or less is fine, 0.40 is clearly wrong; tuning gap 15c fine, 40c wrong
    s_off = float(np.clip((0.40 - off) / 0.25, 0, 1))
    s_tune = float(np.clip((40 - gap) / 25, 0, 1))
    return {"key": f"{NAMES[root]} {mode}", "off_scale": round(off, 3), "tuning_gap": round(float(gap), 1),
            "in_key": round(min(s_off, s_tune), 3)}
