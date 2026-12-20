"""Split a finished song into separate instrument WAVs (stems) with Demucs.

Uses the fine-tuned Hybrid Transformer Demucs model (htdemucs_ft): vocals, drums, bass and
"music" (everything else: synths, chords, piano, guitars). Runs on the graphics card.
Stems are cut from the song's untouched original recording, so they sum back to the
pre-master mix and are ready to mix or master in a DJ app or DAW.
"""
from __future__ import annotations

import gc
from pathlib import Path

import numpy as np

MODEL = "htdemucs_ft"
NAMES = {"vocals": "Vocals", "drums": "Drums", "bass": "Bass", "other": "Music"}
_model = None


def _load():
    global _model
    if _model is None:
        from demucs.pretrained import get_model
        _model = get_model(MODEL)
        _model.eval()
    return _model


def vocals(data: np.ndarray, sr: int) -> np.ndarray:
    """Just the lead vocal, stereo, at the song's own sample rate (uses only the vocals
    specialist of the separator, so it's about four times quicker than full stems)."""
    import julius
    import torch
    from demucs.apply import apply_model

    bag = _load()
    model = bag.models[bag.sources.index("vocals")] if hasattr(bag, "models") else bag
    x = torch.from_numpy(np.asarray(data, dtype=np.float32).T.copy())
    if x.shape[0] == 1:
        x = x.repeat(2, 1)
    x = julius.resample_frac(x, sr, bag.samplerate)
    ref = x.mean(0)
    m, s = ref.mean(), ref.std() + 1e-8
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    try:
        model.to(dev)
        with torch.no_grad():
            out = apply_model(model, ((x - m) / s)[None], device=dev, split=True, overlap=0.1,
                              progress=False)[0]
    finally:
        model.to("cpu")
        if dev == "cuda":
            torch.cuda.empty_cache()
    voc = out[list(model.sources).index("vocals")] * s + m
    voc = julius.resample_frac(voc, bag.samplerate, sr).cpu().numpy().T.astype(np.float32)
    n = len(data)
    return voc[:n] if len(voc) >= n else np.pad(voc, ((0, n - len(voc)), (0, 0)))


def separate(data: np.ndarray, sr: int, out_dir: Path, base: str, progress=None) -> list[dict]:
    import soundfile as sf
    import torch
    from demucs.apply import apply_model
    import julius

    model = _load()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    x = torch.from_numpy(np.asarray(data, dtype=np.float32).T.copy())
    if x.shape[0] == 1:
        x = x.repeat(2, 1)
    if sr != model.samplerate:
        x = julius.resample_frac(x, sr, model.samplerate)
    ref = x.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    x = (x - mean) / std
    if progress:
        progress(0.1)
    try:
        model.to(dev)
        with torch.no_grad():
            out = apply_model(model, x[None], device=dev, shifts=1, split=True, overlap=0.25,
                              segment=7.8 if hasattr(model, "segment") else None, progress=False)[0]
    finally:
        model.to("cpu")
        if dev == "cuda":
            torch.cuda.empty_cache()
        gc.collect()
    out = out * std + mean
    if sr != model.samplerate:
        out = julius.resample_frac(out, model.samplerate, sr)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    for i, src in enumerate(model.sources):
        y = out[i].cpu().numpy().T
        peak = float(np.abs(y).max())
        if peak > 0.99:  # stems from the original never clip, but be safe
            y = y * (0.99 / peak)
        name = f"{base} - {NAMES.get(src, src.title())}.wav"
        sf.write(str(out_dir / name), y, sr, subtype="PCM_24")
        rms = float(np.sqrt((y ** 2).mean()))
        files.append({"stem": src, "name": NAMES.get(src, src.title()), "file": name,
                      "silent": rms < 1e-4})
    if progress:
        progress(1.0)
    return files
