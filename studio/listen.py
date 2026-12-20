"""The studio's 'ears': how clearly does a take sing its lyrics?

1. Pull out the lead vocal (Demucs - just its vocals specialist, so it's quick).
2. Transcribe it (Whisper, on the CPU, in a separate process so its libraries can't clash
   with the music engine's).
3. Compare the words heard with the real lyrics -> word accuracy, 0..1.

Used to pick the best of several takes. In tests the same song's takes ranged from 43% to 91%
of words sung clearly, while the engine's own alignment score didn't predict it at all.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
WHISPER_MODEL = "small.en"


def _norm(s: str) -> str:
    s = s.lower().replace("’", "'")
    s = re.sub(r"\([^)]*\)", " ", s)              # backing-vocal echoes are optional
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]", " ", s)).strip()


def sung_words(lyrics: str) -> str:
    return " ".join(l for l in (lyrics or "").splitlines() if l.strip() and not l.strip().startswith("["))


def vocals_16k(data: np.ndarray, sr: int) -> np.ndarray:
    """Lead vocal as 16 kHz mono, using only the vocals model of the stem separator."""
    import julius
    import torch
    from demucs.apply import apply_model
    import stems

    bag = stems._load()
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
    voc = (out[list(model.sources).index("vocals")] * s + m).mean(0)
    return julius.resample_frac(voc, bag.samplerate, 16000).cpu().numpy().astype(np.float32)


def transcribe(voc16k: np.ndarray, timeout: float = 300) -> str:
    """Words heard in the vocal (runs Whisper in a separate process)."""
    import soundfile as sf
    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "vocal.wav"
        sf.write(str(wav), voc16k, 16000, subtype="PCM_16")
        p = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--transcribe", str(wav)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    line = next((l for l in p.stdout.splitlines()[::-1] if l.startswith("HEARD ")), None)
    if line is None:
        raise RuntimeError((p.stderr or "transcription failed")[-300:])
    return json.loads(line[6:])


def word_accuracy(heard: str, lyrics: str) -> float:
    import jiwer
    ref = _norm(sung_words(lyrics))
    if not ref:
        return 1.0
    return max(0.0, 1.0 - jiwer.wer(ref, _norm(heard) or "x"))


def clarity(data: np.ndarray, sr: int, lyrics: str) -> tuple[float, str]:
    heard = transcribe(vocals_16k(data, sr))
    return word_accuracy(heard, lyrics), heard


def _transcribe_main(path: str) -> None:
    import os
    os.environ.setdefault("HF_HOME", str(HERE.parent / "runtime" / "hf-cache"))
    from faster_whisper import WhisperModel
    import soundfile as sf
    audio, _ = sf.read(path, dtype="float32")
    model = WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8",
                         download_root=str(HERE.parent / "runtime" / "hf-cache" / "whisper"))
    segs, _ = model.transcribe(audio, language="en", beam_size=5, vad_filter=True,
                               condition_on_previous_text=False)
    print("HEARD " + json.dumps(" ".join(s.text.strip() for s in segs)), flush=True)


def _prepare() -> None:
    """Download the listening model during install so the first song doesn't wait for it."""
    from faster_whisper import WhisperModel
    WhisperModel(WHISPER_MODEL, device="cpu", compute_type="int8",
                 download_root=str(HERE.parent / "runtime" / "hf-cache" / "whisper"))
    print("Vocal checker ready.")


if __name__ == "__main__" and len(sys.argv) > 2 and sys.argv[1] == "--transcribe":
    _transcribe_main(sys.argv[2])
elif __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--prepare":
    _prepare()
