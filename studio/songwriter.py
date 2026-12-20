"""The studio's lyricist: a general-purpose writing model (Qwen3-4B-Instruct, Apache-2.0) that runs
locally next to the music engine.

The music engine's own songwriter is trained to expand music descriptions, not to write about a
topic, and in tests it drifted off the idea almost every time ("my dog waiting at the window"
became a song about a zombie). This model follows the idea and the songwriting rules below.

It lives in normal memory and borrows the graphics card only while it writes (a few seconds),
so it doesn't take room from the music engine.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

import engine_bridge as eb

MODEL_DIR = eb.ENGINE / "checkpoints" / "songwriter-qwen3-4b"
REPO = "Qwen/Qwen3-4B-Instruct-2507"

NEED_BYTES = int(9.5 * 1024**3)  # weights (~8 GB) plus room to write
_lock = threading.Lock()
_model = None
_tok = None

CLICHES = ("neon", "electric", "ignite", "symphony", "velvet", "galaxy", "cosmic", "destiny",
           "eternity", "infinite", "starlight", "heartbeat", "set the night on fire")

RULES = """You are a hit songwriter. Write lyrics for ONE song.

Rules:
- The song is about exactly what the person asked for. Use the concrete details they gave
  (people, places, objects, actions) and add a few more true-to-life details of your own.
- Tell it like a real person talking: plain, everyday, conversational words. One central image or
  feeling, explored from different angles. No abstract imagery, no word salad.
- Never use these overused words: {cliches}.
- {syl_lo} to {syl_hi} syllables per line - count them. ("we walk down to the sea" is 6 syllables.)
  Lines in the same section have about the same length.
  {pace}
- Rhymes should feel natural (AABB or ABAB); never twist a line just to rhyme.
- The chorus is short, catchy and easy to sing along to. It says what the song is about,
  and the title is in it.
- Verse 2 moves the story forward; it doesn't repeat verse 1.
- Line counts: {counts}. Write each section once (the chorus will be repeated for you).
- Only the section labels listed below, in square brackets, each on its own line. No other
  labels, no stage directions, no notes, no emojis. Parentheses only for a short backing-vocal echo.

Reply in exactly this format and nothing else:
Title: <song title>

{sections}"""

SECTIONS = {
    "club": [("Verse 1", 8), ("Pre-Chorus", 4), ("Chorus", 4), ("Verse 2", 8), ("Bridge", 4)],
    "song": [("Verse 1", 8), ("Pre-Chorus", 4), ("Chorus", 4), ("Verse 2", 8), ("Bridge", 4)],
    "rap": [("Verse 1", 12), ("Chorus", 4), ("Verse 2", 12), ("Verse 3", 12), ("Bridge", 4)],
    "chill": [("Verse 1", 6), ("Chorus", 4), ("Verse 2", 6), ("Bridge", 4)],
}


def syllable_range(genre: dict, bpm: float | None = None) -> tuple[int, int]:
    """Comfortable syllables per sung line for this style and tempo. Slow, laid-back grooves
    need short lines with room to breathe, or the singer crams words in and drifts off the beat."""
    if genre.get("syllables"):
        lo, hi = genre["syllables"]
        return int(lo), int(hi)
    bpm = float(bpm or genre.get("bpm") or 110)
    if genre.get("form") == "rap":
        return 8, 13
    if bpm <= 85 or bpm >= 150:  # slow grooves, and half-time vocals over drum & bass
        return 5, 8
    if bpm <= 100:
        return 6, 9
    return 6, 10


def pace_note(genre: dict, bpm: float | None = None) -> str:
    bpm = float(bpm or genre.get("bpm") or 110)
    if genre.get("form") == "rap":
        return "Rap verses can be denser, but every line must ride the beat."
    if bpm <= 85:
        return (f"The groove is slow and laid-back ({bpm:.0f} BPM): keep lines short and simple, "
                "with space between phrases, so the singer can sit right on the beat.")
    if bpm >= 150:
        return "The drums are fast but the vocal floats at half speed: short, open lines."
    return "Short, simple lines sing best and stay in time."


def available() -> bool:
    return (MODEL_DIR / "config.json").exists() and any(MODEL_DIR.glob("*.safetensors"))


def download(progress=print) -> None:
    from huggingface_hub import snapshot_download
    progress("Downloading the lyricist model (about 8 GB)...")
    snapshot_download(REPO, local_dir=str(MODEL_DIR),
                      allow_patterns=["*.json", "*.safetensors", "*.txt", "tokenizer*", "LICENSE"])


def _load():
    global _model, _tok
    if _model is None:
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        _tok = AutoTokenizer.from_pretrained(str(MODEL_DIR))
        _model = AutoModelForCausalLM.from_pretrained(str(MODEL_DIR), dtype=torch.bfloat16,
                                                      low_cpu_mem_usage=True)
        _model.eval()
    return _model, _tok


def release() -> None:
    """Let go of the lyricist's memory (it reloads from disk in a few seconds when next needed)."""
    global _model, _tok
    with _lock:
        _model, _tok = None, None
    import gc
    gc.collect()


def build_request(idea: str, genre: dict, voice: dict, mood: dict | None, language: str) -> str:
    who = {"female": "a female singer", "male": "a male singer",
           "duet": "a male and female duet (they can trade lines)"}.get(voice.get("id"), "a singer")
    parts = [f"Write a {genre['name']} song about: {idea.strip()}",
             f"Sung by {who}, in {language}."]
    if mood:
        parts.append(f"Mood: {mood['name'].lower()}.")
    if genre.get("lyric_style"):
        parts.append(f"Style of the lyrics: {genre['lyric_style']}.")
    if genre.get("form") == "rap":
        parts.append("The verses are rapped with tight internal rhymes; the chorus is a sung hook.")
    elif genre.get("form") == "club":
        parts.append("It's a club track: keep lines short and punchy, with a chorus the crowd can chant.")
    return " ".join(parts)


def write(idea: str, genre: dict, voice: dict, mood: dict | None, language: str = "English",
          temperature: float = 0.8, gpu_lock=None, make_room=None, bpm: float | None = None) -> dict:
    """Returns {"title": str, "lyrics": str}."""
    import torch
    form = genre.get("form", "song")
    plan = SECTIONS.get(form, SECTIONS["song"])
    def body(n):  # long sections as 4-line stanzas - the model keeps the count far better that way
        return "\n\n".join("\n".join(f"<line {j + 1}>" for j in range(i, min(n, i + 4))) for i in range(0, n, 4))
    sections = "\n\n".join(f"[{name}]\n{body(n)}" for name, n in plan)
    counts = ", ".join(f"{name} exactly {n} lines" + (f" ({n // 4} stanzas of 4)" if n > 4 else "") for name, n in plan)
    messages = [
        {"role": "system", "content": RULES.format(cliches=", ".join(CLICHES), sections=sections, counts=counts,
                                                   syl_lo=syllable_range(genre, bpm)[0],
                                                   syl_hi=syllable_range(genre, bpm)[1],
                                                   pace=pace_note(genre, bpm))},
        {"role": "user", "content": build_request(idea, genre, voice, mood, language)},
    ]
    with _lock:
        model, tok = _load()
        prompt = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        ids = tok(prompt, return_tensors="pt")
        lock = gpu_lock or threading.Lock()
        with lock:
            dev = "cuda" if torch.cuda.is_available() else "cpu"
            if dev == "cuda" and make_room and torch.cuda.mem_get_info()[0] < NEED_BYTES:
                make_room()
            try:
                model.to(dev)
                with torch.inference_mode():
                    out = model.generate(**{k: v.to(dev) for k, v in ids.items()}, max_new_tokens=700,
                                         do_sample=True, temperature=temperature, top_p=0.9, top_k=40,
                                         repetition_penalty=1.05, pad_token_id=tok.eos_token_id)
            finally:
                model.to("cpu")
                if dev == "cuda":
                    torch.cuda.empty_cache()
        text = tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)
    return parse(text)


def parse(text: str) -> dict:
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    title = ""
    m = re.search(r"^\s*\**title\**\s*:\s*(.+)$", text, flags=re.I | re.M)
    if m:
        title = m.group(1).strip().strip('*"“”').strip()
        text = text[m.end():]
    lines = []
    for raw in text.splitlines():
        line = raw.strip().strip("*").strip()
        if not line:
            lines.append("")
            continue
        if re.match(r"^<.*>$", line):
            continue
        line = re.sub(r"\*+", "", line).replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
        line = line.replace(" — ", ", ").replace("—", ", ").replace(" – ", ", ")
        m = re.match(r"^\[?(verse\s*\d*|pre-?\s?chorus|chorus|hook|bridge)\]?:?$", line, flags=re.I)
        if m:
            name = m.group(1).strip()
            name = re.sub(r"(?i)^pre-?\s?chorus$", "Pre-Chorus", name)
            lines.append(f"[{name.title() if not name.startswith('Pre') else name}]")
            continue
        lines.append(line)
    lyrics = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return {"title": title[:60], "lyrics": lyrics}


if __name__ == "__main__":
    import json
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    presets = json.loads((Path(__file__).parent / "presets.json").read_text(encoding="utf-8"))
    g = {x["id"]: x for x in presets["genres"]}[sys.argv[2] if len(sys.argv) > 2 else "pop"]
    v = {x["id"]: x for x in presets["voices"]}["female"]
    r = write(sys.argv[1], g, v, None)
    print("TITLE:", r["title"]); print(r["lyrics"])
