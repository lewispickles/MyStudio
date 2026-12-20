"""Mastering for finished songs — polished, punchy and release-loud.

Every control is adjustable (the in-browser mastering editor uses the same settings):
  bass     low-shelf at 110 Hz (dB)          sub       sub-bass punch at 55 Hz (dB)
  mud      low-mid cut at 280 Hz (dB, <= 0)  presence  vocal/lead presence at 3 kHz (dB)
  air      top-end sparkle shelf at 11 kHz   punch     glue compression amount (0-1)
  width    stereo width (1.0 = unchanged)    mono_bass keep deep bass centred (club standard)
  lufs     loudness target (-14 streaming … -7 very loud club)

Chain: rumble filter → EQ → stereo (mono bass + width) → glue compressor → loudness → limiter.
"""
from __future__ import annotations

import numpy as np
from scipy.signal import butter, sosfilt

# Extra lift added by the Bass choice, and words for the music engine.
BASS_CHOICE = {
    "normal": (0.0, 0.0, ""),
    "more": (2.5, 1.5, "deep powerful bassline, warm sub bass, bass-forward mix"),
    "heavy": (4.5, 3.0, "heavy booming sub bass, massive low end, thick deep bassline, bass-heavy mix"),
}

DEFAULTS = {"bass": 1.0, "sub": 1.0, "mud": -1.5, "presence": 1.0, "air": 1.5, "punch": 0.5,
            "width": 1.1, "mono_bass": True, "lufs": -9.5, "tame_bass": True, "bass_room": 4.0, "vocal_lift": 1.0}
LIMITS = {"bass": (-6, 12), "sub": (-6, 9), "mud": (-6, 3), "presence": (-6, 6), "air": (-6, 6),
          "punch": (0, 1), "width": (0.5, 1.6), "lufs": (-16, -7), "bass_room": (0, 12), "vocal_lift": (0, 1)}
CEILING = 0.89  # about -1 dB true peak, leaves room for MP3 conversion


def style_words(level: str) -> str:
    return BASS_CHOICE.get(level, BASS_CHOICE["normal"])[2]


def clean_settings(s: dict | None) -> dict:
    out = dict(DEFAULTS)
    for k, v in (s or {}).items():
        if k in ("mono_bass", "tame_bass"):
            out[k] = bool(v)
        elif k in LIMITS:
            try:
                lo, hi = LIMITS[k]
                out[k] = float(min(hi, max(lo, float(v))))
            except (TypeError, ValueError):
                pass
    return out


def auto_settings(genre: dict | None, bass_level: str = "normal", data=None, sr: int | None = None) -> dict:
    """The studio's recommended master for a genre and Bass choice (adapts to the song's own low end)."""
    s = clean_settings((genre or {}).get("master"))
    extra_shelf, extra_sub, _ = BASS_CHOICE.get(bass_level, BASS_CHOICE["normal"])
    amount = 1.0
    if data is not None and sr:
        share = low_share(np.asarray(data), sr)
        amount = float(np.clip((70.0 - share) / 30.0, 0.0, 1.0))  # bass-heavy songs get less (or no) lift
    s["bass"] = round((s["bass"] + extra_shelf) * amount, 1)
    s["sub"] = round((s["sub"] + extra_sub) * amount, 1)
    return clean_settings(s)


# ------------------------------------------------------------------ filters (RBJ cookbook biquads)

def _sos(b0, b1, b2, a0, a1, a2):
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]])


def _shelf(fs, f0, gain_db, high=False, slope=0.8):
    a = 10 ** (gain_db / 40)
    w0 = 2 * np.pi * f0 / fs
    alpha = np.sin(w0) / 2 * np.sqrt((a + 1 / a) * (1 / slope - 1) + 2)
    cw, sa = np.cos(w0), 2 * np.sqrt(a) * alpha
    if not high:
        return _sos(a * ((a + 1) - (a - 1) * cw + sa), 2 * a * ((a - 1) - (a + 1) * cw),
                    a * ((a + 1) - (a - 1) * cw - sa), (a + 1) + (a - 1) * cw + sa,
                    -2 * ((a - 1) + (a + 1) * cw), (a + 1) + (a - 1) * cw - sa)
    return _sos(a * ((a + 1) + (a - 1) * cw + sa), -2 * a * ((a - 1) + (a + 1) * cw),
                a * ((a + 1) + (a - 1) * cw - sa), (a + 1) - (a - 1) * cw + sa,
                2 * ((a - 1) - (a + 1) * cw), (a + 1) - (a - 1) * cw - sa)


def _peak(fs, f0, gain_db, q=0.9):
    a = 10 ** (gain_db / 40)
    w0 = 2 * np.pi * f0 / fs
    alpha = np.sin(w0) / (2 * q)
    cw = np.cos(w0)
    return _sos(1 + alpha * a, -2 * cw, 1 - alpha * a, 1 + alpha / a, -2 * cw, 1 - alpha / a)


# ------------------------------------------------------------------ dynamics

def _blocks(x_abs: np.ndarray, block: int) -> np.ndarray:
    pad = (-len(x_abs)) % block
    return np.pad(x_abs, (0, pad)).reshape(-1, block)


def _smooth(target: np.ndarray, attack: float, release: float) -> np.ndarray:
    g = np.empty_like(target)
    cur = target[0] if len(target) else 1.0
    for i, t in enumerate(target):
        cur = t + (cur - t) * (attack if t < cur else release)
        g[i] = cur
    return g


def _to_samples(g: np.ndarray, n: int, block: int) -> np.ndarray:
    return np.interp(np.arange(n), np.arange(len(g)) * block + block / 2, g)


def _glue(x: np.ndarray, sr: int, punch: float) -> np.ndarray:
    """RMS bus compressor. punch 0 = off, 1 = firm (about 5 dB on loud passages)."""
    if punch <= 0.01:
        return x
    max_gr = 1.0 + 4.0 * punch
    ratio = 1.5 + 2.0 * punch
    block = 512
    b = _blocks(np.sqrt((x ** 2).mean(axis=1)), block)
    rms_db = 20 * np.log10(np.sqrt((b ** 2).mean(axis=1)) + 1e-9)
    live = rms_db[rms_db > -60]
    thr = np.percentile(live, 70 - 30 * punch) if len(live) else -20
    gr_db = np.minimum(max_gr, np.maximum(0.0, rms_db - thr) * (1 - 1 / ratio))
    g = _smooth(10 ** (-gr_db / 20), np.exp(-block / (0.02 * sr)), np.exp(-block / (0.25 * sr)))
    makeup = 10 ** (np.median(gr_db) / 20)
    return x * (_to_samples(g, len(x), block) * makeup)[:, None]


def bass_balance(x: np.ndarray, sr: int, max_over_db: float = 4.0, max_cut_db: float = 9.0) -> np.ndarray:
    """Keep the low end (below ~150 Hz) in proportion to everything above it, moment by moment.

    When a drop's bassline swamps the mix, the vocal gets buried and the limiter ducks the whole
    track on every bass hit (the vocal "pumps" and distorts). This pulls just the low band back to
    at most `max_over_db` above the rest, only where it goes over; quieter parts such as verses
    are left exactly as they were. The low and high bands always add back up to the original.
    """
    lp = butter(2, 150, "lowpass", fs=sr, output="sos")
    low = sosfilt(lp, sosfilt(lp, x, axis=0), axis=0)          # 4th-order Linkwitz-Riley low band
    high = x - low                                             # everything else (sums back exactly)
    block = 1024
    lo = _blocks(np.sqrt((low ** 2).mean(axis=1)), block)
    hi = _blocks(np.sqrt((high ** 2).mean(axis=1)), block)
    lo_db = 20 * np.log10(np.sqrt((lo ** 2).mean(axis=1)) + 1e-9)
    hi_db = 20 * np.log10(np.sqrt((hi ** 2).mean(axis=1)) + 1e-9)
    over = np.clip(lo_db - hi_db - max_over_db, 0.0, max_cut_db)
    over[lo_db < -50] = 0.0                                    # silence: nothing to do
    # smooth in dB: cut quickly (40 ms), recover slowly (500 ms) so it never wobbles
    a, r = np.exp(-block / (0.04 * sr)), np.exp(-block / (0.5 * sr))
    sm = np.empty_like(over)
    cur = 0.0
    for i, v in enumerate(over):
        cur = a * cur + (1 - a) * v if v > cur else r * cur + (1 - r) * v
        sm[i] = cur
    g = _to_samples(10 ** (-sm / 20), len(x), block)
    return high + low * g[:, None]


def vocal_rescue(x: np.ndarray, vocals: np.ndarray, sr: int, amount: float = 1.0,
                 want_db: float = -6.0, max_lift_db: float = 6.0) -> tuple[np.ndarray, float]:
    """Lift the lead vocal only where the music buries it (e.g. a chorus over a heavy drop).

    `vocals` is the separated lead vocal; the rest of the mix is what's left. Wherever someone is
    singing and the vocal sits more than `want_db` under the music, it's raised (up to
    `max_lift_db`, scaled by `amount`). Where the vocal is already clear, nothing changes.
    Returns the new mix and the most lift used (dB)."""
    if amount <= 0.01:
        return x, 0.0
    v = np.asarray(vocals, dtype=np.float64)[: len(x)]
    if len(v) < len(x):
        v = np.pad(v, ((0, len(x) - len(v)), (0, 0)))
    rest = x - v
    block = 2048
    vb = _blocks(np.sqrt((v ** 2).mean(axis=1)), block)
    rb = _blocks(np.sqrt((rest ** 2).mean(axis=1)), block)
    v_db = 20 * np.log10(np.sqrt((vb ** 2).mean(axis=1)) + 1e-9)
    r_db = 20 * np.log10(np.sqrt((rb ** 2).mean(axis=1)) + 1e-9)
    peak_v = np.percentile(v_db, 95)
    singing = (v_db > peak_v - 18) & (v_db - r_db > -22)   # real singing, not separation leftovers
    lift = np.where(singing, np.clip(want_db - (v_db - r_db), 0.0, max_lift_db) * amount, 0.0)
    # smooth (300 ms both ways) so the vocal level glides rather than jumps
    c = np.exp(-block / (0.3 * sr))
    sm = np.empty_like(lift)
    cur = 0.0
    for i, val in enumerate(lift):
        cur = c * cur + (1 - c) * val
        sm[i] = cur
    g = _to_samples(10 ** (sm / 20), len(x), block)
    return rest + v * g[:, None], float(sm.max(initial=0.0))


def _soft_clip(x: np.ndarray, knee: float = 0.72, top: float = 1.12) -> np.ndarray:
    """Analog-style soft clipper (2x oversampled): rounds off the sharpest kick/snare peaks
    so the limiter doesn't have to pump — the standard trick for loud, clean club masters."""
    from scipy.signal import resample_poly
    if np.abs(x).max() <= knee:
        return x
    up = resample_poly(x, 2, 1, axis=0)
    a = np.abs(up)
    over = a > knee
    span = top - knee
    up[over] = np.sign(up[over]) * (knee + span * np.tanh((a[over] - knee) / span))
    return resample_poly(up, 1, 2, axis=0)[: len(x)]


def _limit(x: np.ndarray, sr: int, ceiling: float = CEILING, release_s: float = 0.12) -> np.ndarray:
    """Smooth look-ahead peak limiter."""
    block = 64
    b = _blocks(np.abs(x).max(axis=1), block)
    target = np.minimum(1.0, ceiling / np.maximum(b.max(axis=1), 1e-9))
    la = target.copy()
    for s in (1, 2):  # look ahead so the gain is already down when a peak arrives
        la = np.minimum(la, np.roll(target, -s))
        la = np.minimum(la, np.roll(target, s))
    g = _smooth(la, 0.0, np.exp(-block / (release_s * sr)))
    y = x * _to_samples(g, len(x), block)[:, None]
    over = np.abs(y) > ceiling
    if over.any():  # final safety soft-clip
        y[over] = np.sign(y[over]) * (ceiling + (1 - ceiling) * np.tanh((np.abs(y[over]) - ceiling) / (1 - ceiling)))
    return y


# ------------------------------------------------------------------ analysis

def low_share(x: np.ndarray, sr: int) -> float:
    """Percent of the song's energy between 30 and 150 Hz."""
    x = np.asarray(x)
    mono = x.mean(axis=1) if x.ndim == 2 else x
    spec = np.abs(np.fft.rfft(mono)) ** 2
    f = np.fft.rfftfreq(len(mono), 1 / sr)
    total = spec[f > 30].sum()
    return float(spec[(f > 30) & (f < 150)].sum() / total * 100) if total > 0 else 50.0


def loudness(x: np.ndarray, sr: int) -> float:
    import pyloudnorm as pyln
    return float(pyln.Meter(sr).integrated_loudness(np.asarray(x, dtype=np.float64)))


# ------------------------------------------------------------------ main entry

def master(data: np.ndarray, sr: int, settings: dict, vocals: np.ndarray | None = None) -> tuple[np.ndarray, dict]:
    s = clean_settings(settings)
    x = np.asarray(data, dtype=np.float64)
    if x.ndim == 1:
        x = x[:, None]
    if x.shape[1] == 1:
        x = np.repeat(x, 2, axis=1)
    before = loudness(x, sr)
    lifted = 0.0
    if vocals is not None:
        x, lifted = vocal_rescue(x, vocals, sr, amount=s["vocal_lift"])

    sos = np.vstack([
        butter(2, 28, "highpass", fs=sr, output="sos"),
        _shelf(sr, 110, s["bass"]),
        _peak(sr, 55, s["sub"], q=0.9),
        _peak(sr, 280, s["mud"], q=1.1),
        _peak(sr, 3000, s["presence"], q=0.8),
        _shelf(sr, 11000, s["air"], high=True),
    ])
    x = sosfilt(sos, x, axis=0)

    mid, side = (x[:, 0] + x[:, 1]) / 2, (x[:, 0] - x[:, 1]) / 2
    if s["mono_bass"]:
        side = sosfilt(butter(4, 120, "highpass", fs=sr, output="sos"), side)
    side = side * s["width"]
    x = np.stack([mid + side, mid - side], axis=1)

    if s["tame_bass"]:
        x = bass_balance(x, sr, max_over_db=s["bass_room"])
    x = _glue(x, sr, s["punch"])

    target = s["lufs"]
    cur = loudness(x, sr)
    if not np.isfinite(cur):
        return x.astype(np.float32), {"lufs_before": round(before, 1), "lufs_after": round(before, 1),
                                      "target": target, "peak": round(float(np.abs(x).max()), 3), "settings": s}
    gain_db = target - cur
    y = x
    for _ in range(6):  # clipping/limiting shave loudness, so converge in a few passes
        y = _limit(_soft_clip(x * 10 ** (gain_db / 20)), sr)
        got = loudness(y, sr)
        if not np.isfinite(got) or abs(got - target) < 0.25:
            break
        gain_db += (target - got) * 1.3
        gain_db = min(gain_db, target - cur + 12)  # never push more than 12 dB past the plain lift
    return y.astype(np.float32), {"lufs_before": round(before, 1), "lufs_after": round(loudness(y, sr), 1),
                                  "target": target, "peak": round(float(np.abs(y).max()), 3),
                                  "vocal_lift_db": round(lifted, 1), "settings": s}
