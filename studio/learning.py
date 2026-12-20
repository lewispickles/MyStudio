"""The studio learns what you like from your 👍 / 👎.

Two things are learned, both stored in runtime/learning.json:

1. Which takes you prefer. Every take is measured (how clearly the words come through, how loud the
   vocal sits against the music, how rushed the drums feel, how busy the hi-hats are, how much bass
   there is). Once there are a few ratings, a small model learns which of those you like and the
   studio uses it to pick between takes - at first alongside vocal clarity, then more and more on
   its own as ratings come in.

2. How to describe each style to the music engine. Every genre has two descriptions (a short
   paragraph like the engine's own training captions, and the older list of tags). Each song uses
   one; your ratings of the songs decide which gets used more, per genre (Thompson sampling: the
   better-rated one is picked more often, the other is still tried now and then while unsure).
"""
from __future__ import annotations

import json
import random
import threading
import time

import numpy as np

import engine_bridge as eb

FILE = eb.RUNTIME / "learning.json"
FEATURES = ("clarity", "vocal_vs_music", "double_time", "hats_per_beat", "low_share", "in_key")
NAMES = {"clarity": "clear vocals", "vocal_vs_music": "the vocal sitting on top of the music",
         "double_time": "a busier, faster-feeling beat", "hats_per_beat": "busy hi-hats",
         "low_share": "more bass", "in_key": "the singer staying in key with the music"}
# Before any ratings: the paragraph description tested better, so it starts favoured (about 9 in 10 songs).
PRIOR = {"caption": (3.0, 1.0), "tags": (1.0, 2.0)}
_lock = threading.Lock()


# ------------------------------------------------------------------ storage

def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"ratings": [], "variants": {}}


def _save(d: dict) -> None:
    eb.RUNTIME.mkdir(exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
    tmp.replace(FILE)


# ------------------------------------------------------------------ measuring a take

def rhythm(x: np.ndarray, sr: int, bpm: float) -> tuple[float, float]:
    """(double_time, hats_per_beat): how strongly the kick/bass pulses at twice the tempo compared
    with the tempo itself (high = rushed), and hi-hat hits per beat (high = busy)."""
    from scipy.signal import find_peaks, stft
    m = np.asarray(x).mean(axis=1) if np.ndim(x) == 2 else np.asarray(x)
    m = m[int(min(10 * sr, len(m) // 4)):]
    f, _, z = stft(m, sr, nperseg=2048, noverlap=2048 - 512)
    s = np.abs(z)
    hop = 512 / sr

    def env(lo, hi):
        sel = (f >= lo) & (f < hi)
        fl = np.maximum(0, np.diff(np.log1p(s[sel]), axis=1)).sum(0)
        return fl - fl.mean()

    def ac_at(e, period_s):
        ac = np.correlate(e, e, "full")[len(e) - 1:] if len(e) < 20000 else _fast_ac(e)
        lag = int(round(period_s / hop))
        return float(ac[max(1, lag - 1):lag + 2].max() / (ac[0] + 1e-9))

    beat = 60.0 / max(40.0, float(bpm or 120))
    kick = env(30, 150)
    double = ac_at(kick, beat / 2) / max(1e-6, ac_at(kick, beat))
    hh = env(6000, 16000)
    pk, _ = find_peaks(hh, height=np.percentile(hh, 90), distance=2)
    return float(np.clip(double, -1, 4)), float(len(pk) / (len(hh) * hop) * beat)


def _fast_ac(e: np.ndarray) -> np.ndarray:
    n = 1 << (2 * len(e) - 1).bit_length()
    spec = np.fft.rfft(e, n)
    return np.fft.irfft(spec * np.conj(spec), n)[: len(e)]


def vocal_vs_music(x: np.ndarray, vocals: np.ndarray, sr: int) -> float:
    """Typical level of the vocal against the rest of the mix while someone is singing (dB)."""
    v = np.asarray(vocals)[: len(x)]
    rest = np.asarray(x)[: len(v)] - v
    block = int(0.5 * sr)
    n = len(v) // block
    if n < 4:
        return 0.0
    vb = np.sqrt((v[: n * block] ** 2).reshape(n, block, -1).mean(axis=(1, 2)))
    rb = np.sqrt((rest[: n * block] ** 2).reshape(n, block, -1).mean(axis=(1, 2)))
    vdb, rdb = 20 * np.log10(vb + 1e-9), 20 * np.log10(rb + 1e-9)
    sing = vdb > np.percentile(vdb, 95) - 15
    return float(np.median((vdb - rdb)[sing])) if sing.any() else 0.0


def measure(x: np.ndarray, sr: int, bpm: float, vocals: np.ndarray | None = None,
            clarity: float | None = None) -> dict:
    import master
    out = {"clarity": clarity, "vocal_vs_music": None}
    try:
        out["double_time"], out["hats_per_beat"] = rhythm(x, sr, bpm)
    except Exception:
        out["double_time"] = out["hats_per_beat"] = None
    try:
        out["low_share"] = master.low_share(x, sr) / 100.0
    except Exception:
        out["low_share"] = None
    if vocals is not None:
        try:
            out["vocal_vs_music"] = vocal_vs_music(x, vocals, sr)
        except Exception:
            pass
        try:
            import keycheck
            k = keycheck.check(x, vocals, sr)
            out.update(in_key=k["in_key"], off_scale=k["off_scale"], tuning_gap=k["tuning_gap"], key=k["key"])
        except Exception:
            pass
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in out.items()}


def _base(features: dict) -> float:
    """Before your ratings take over: clear words, and a singer in key with the music
    (a clearly out-of-key take scores half)."""
    base = features.get("clarity")
    base = 0.5 if base is None else float(base)
    k = features.get("in_key")
    return base * (0.5 + 0.5 * float(k)) if k is not None else base


# ------------------------------------------------------------------ ratings

def record(song_id: str, take: int, genre: str, variant: str | None, features: dict | None,
           rating: int) -> None:
    """rating: 1 (👍), -1 (👎) or 0 (take back). One rating per song+take; the latest wins."""
    with _lock:
        d = _load()
        d["ratings"] = [r for r in d["ratings"] if not (r["song"] == song_id and r["take"] == take)]
        if rating:
            d["ratings"].append({"song": song_id, "take": take, "genre": genre, "variant": variant,
                                 "features": features or {}, "rating": int(rating), "time": time.time()})
        _save(d)
        global _model_cache
        _model_cache = None


def _variant_counts(d: dict, genre: str) -> dict:
    counts = {v: [0, 0] for v in PRIOR}
    best_per_song: dict[str, dict] = {}
    for r in d["ratings"]:
        if r.get("genre") == genre and r.get("variant") in counts:
            best_per_song.setdefault(r["song"], r)
            if r["rating"] > best_per_song[r["song"]]["rating"]:
                best_per_song[r["song"]] = r  # a song counts once: its best-rated take
    for r in best_per_song.values():
        counts[r["variant"]][0 if r["rating"] > 0 else 1] += 1
    return counts


def choose_variant(genre: str) -> str:
    with _lock:
        counts = _variant_counts(_load(), genre)
    draws = {v: random.betavariate(PRIOR[v][0] + c[0], PRIOR[v][1] + c[1]) for v, c in counts.items()}
    return max(draws, key=draws.get)


# ------------------------------------------------------------------ the take picker

_model_cache = None


def _model():
    """Logistic regression on the rated takes. None until there are enough of both kinds."""
    global _model_cache
    if _model_cache is not None:
        return _model_cache or None
    d = _load()
    rows = [r for r in d["ratings"] if r.get("features")]
    ups = sum(1 for r in rows if r["rating"] > 0)
    if len(rows) < 6 or ups < 2 or len(rows) - ups < 2:
        _model_cache = False
        return None
    X = np.array([[r["features"].get(f) if r["features"].get(f) is not None else np.nan for f in FEATURES]
                  for r in rows], dtype=float)
    y = np.array([1.0 if r["rating"] > 0 else 0.0 for r in rows])
    mean = np.nanmean(X, axis=0)
    mean = np.where(np.isnan(mean), 0.0, mean)
    X = np.where(np.isnan(X), mean, X)
    std = X.std(axis=0)
    std = np.where(std < 1e-6, 1.0, std)
    Z = (X - mean) / std
    w, b = np.zeros(len(FEATURES)), 0.0
    for _ in range(600):  # plain gradient descent with a gentle pull towards "no opinion"
        p = 1 / (1 + np.exp(-(Z @ w + b)))
        w -= 0.1 * (Z.T @ (p - y) / len(y) + 0.3 * w / len(y))
        b -= 0.1 * float(np.mean(p - y))
    _model_cache = {"w": w, "b": b, "mean": mean, "std": std, "n": len(rows)}
    return _model_cache


def take_score(features: dict) -> float:
    """0..1: how much you'd probably like this take. Starts as clarity and key; your ratings take over."""
    base = _base(features)
    m = _model()
    if not m:
        return base
    x = np.array([features.get(f) if features.get(f) is not None else m["mean"][i]
                  for i, f in enumerate(FEATURES)], dtype=float)
    p = float(1 / (1 + np.exp(-(((x - m["mean"]) / m["std"]) @ m["w"] + m["b"]))))
    trust = m["n"] / (m["n"] + 12.0)
    return (1 - trust) * base + trust * p


def summary() -> dict:
    """What the studio has learned so far, in plain words."""
    d = _load()
    n = len(d["ratings"])
    out = {"ratings": n, "likes": sum(1 for r in d["ratings"] if r["rating"] > 0), "notes": []}
    m = _model()
    if m:
        order = np.argsort(-np.abs(m["w"]))
        strongest = float(np.abs(m["w"]).max())
        for i in order[:2]:
            w = m["w"][i]
            if abs(w) < 0.5 or abs(w) < 0.6 * strongest or (FEATURES[i] == "clarity" and w < 0):
                continue  # only say something when it's a clear pattern
                out["notes"].append(("You tend to like " if w > 0 else "You tend not to like ")
                                    + NAMES[FEATURES[i]] + ".")
    else:
        out["notes"].append("Rate a few more takes and the studio starts picking takes your way."
                            if n else "Rate takes with 👍 or 👎 and the studio learns what you like.")
    genres = sorted({r["genre"] for r in d["ratings"] if r.get("genre")})
    prefs = {}
    for g in genres:
        c = _variant_counts(d, g)
        if sum(sum(v) for v in c.values()) >= 3:
            score = {v: (PRIOR[v][0] + a) / (sum(PRIOR[v]) + a + b) for v, (a, b) in c.items()}
            prefs[g] = max(score, key=score.get)
    out["styles"] = prefs
    return out
