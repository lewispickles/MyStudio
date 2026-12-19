"""Genre-aware song structures.

The songwriter model gives us lyric *material* (verses, pre-chorus, chorus, bridge).
This module arranges that material into the shape each genre is known for:

  club  - DJ-friendly: drum intro/outro for mixing, builds, drops and a breakdown
  song  - verse / pre-chorus / chorus / bridge pop form with a big final chorus
  rap   - rap verses and a sung hook
  chill - simple, spacious form
"""
from __future__ import annotations

import re

# Each template entry: (tag, source). source = part name, or None for an instrumental section.
TEMPLATES: dict[str, dict[str, list[tuple[str, str | None]]]] = {
    "club": {
        "short": [("Intro - drums only", None), ("Verse 1", "verse1"), ("Build", "pre"),
                  ("Chorus", "chorus"), ("Drop", None), ("Outro", None)],
        "normal": [("Intro - drums only", None), ("Verse 1", "verse1"), ("Pre-Chorus", "pre"),
                   ("Chorus", "chorus"), ("Drop", None), ("Verse 2", "verse2"), ("Build", "pre"),
                   ("Chorus - anthemic", "chorus"), ("Drop", None), ("Outro - drums only", None)],
        "long": [("Intro - drums only", None), ("Intro - building", None), ("Verse 1", "verse1"),
                 ("Pre-Chorus", "pre"), ("Chorus", "chorus"), ("Drop", None),
                 ("Breakdown - atmospheric", "bridge"), ("Verse 2", "verse2"), ("Build", "pre"),
                 ("Chorus - anthemic", "chorus"), ("Drop", None), ("Outro - drums only", None)],
        "extended": [("Intro - drums only", None), ("Intro - percussion and bass", None),
                     ("Intro - building", None), ("Verse 1", "verse1"), ("Pre-Chorus", "pre"),
                     ("Chorus", "chorus"), ("Drop", None), ("Instrumental - groove", None),
                     ("Breakdown - atmospheric", "bridge"), ("Verse 2", "verse2"), ("Build", "pre"),
                     ("Chorus - anthemic", "chorus"), ("Drop", None), ("Chorus", "hook"),
                     ("Instrumental - groove", None), ("Outro - drums only", None)],
    },
    "song": {
        "short": [("Intro", None), ("Verse 1", "verse1"), ("Chorus", "chorus"), ("Outro", None)],
        "normal": [("Intro", None), ("Verse 1", "verse1"), ("Pre-Chorus", "pre"), ("Chorus", "chorus"),
                   ("Verse 2", "verse2"), ("Pre-Chorus", "pre"), ("Chorus", "chorus"),
                   ("Bridge", "bridge"), ("Chorus - anthemic", "chorus"), ("Outro", None)],
        "long": [("Intro", None), ("Verse 1", "verse1"), ("Pre-Chorus", "pre"), ("Chorus", "chorus"),
                 ("Verse 2", "verse2"), ("Pre-Chorus", "pre"), ("Chorus", "chorus"),
                 ("Instrumental - solo", None), ("Bridge", "bridge"), ("Chorus - anthemic", "chorus"),
                 ("Chorus", "hook"), ("Outro", None)],
        "extended": [("Intro", None), ("Verse 1", "verse1"), ("Pre-Chorus", "pre"), ("Chorus", "chorus"),
                     ("Verse 2", "verse2"), ("Pre-Chorus", "pre"), ("Chorus", "chorus"),
                     ("Instrumental - solo", None), ("Bridge", "bridge"), ("Breakdown", None),
                     ("Chorus - anthemic", "chorus"), ("Chorus", "hook"), ("Outro", None)],
    },
    "rap": {
        "short": [("Intro", None), ("Verse 1 - rap", "verse1"), ("Hook", "chorus"), ("Outro", None)],
        "normal": [("Intro", None), ("Hook", "chorus"), ("Verse 1 - rap", "verse1"), ("Hook", "chorus"),
                   ("Verse 2 - rap", "verse2"), ("Hook", "chorus"), ("Bridge", "bridge"), ("Hook", "chorus"),
                   ("Outro", None)],
        "long": [("Intro", None), ("Hook", "chorus"), ("Verse 1 - rap", "verse1"), ("Hook", "chorus"),
                 ("Verse 2 - rap", "verse2"), ("Hook", "chorus"), ("Bridge", "bridge"),
                 ("Verse 3 - rap", "verse3"), ("Hook", "chorus"), ("Outro", None)],
        "extended": [("Intro", None), ("Hook", "chorus"), ("Verse 1 - rap", "verse1"), ("Hook", "chorus"),
                     ("Verse 2 - rap", "verse2"), ("Hook", "chorus"), ("Bridge", "bridge"),
                     ("Verse 3 - rap", "verse3"), ("Hook", "chorus"), ("Instrumental", None),
                     ("Hook", "chorus"), ("Outro", None)],
    },
    "chill": {
        "short": [("Intro", None), ("Verse", "verse1"), ("Outro", None)],
        "normal": [("Intro", None), ("Verse 1", "verse1"), ("Chorus", "chorus"), ("Instrumental", None),
                   ("Verse 2", "verse2"), ("Chorus", "chorus"), ("Outro", None)],
        "long": [("Intro", None), ("Verse 1", "verse1"), ("Chorus", "chorus"), ("Instrumental", None),
                 ("Verse 2", "verse2"), ("Chorus", "chorus"), ("Bridge", "bridge"), ("Instrumental", None),
                 ("Chorus", "chorus"), ("Outro", None)],
        "extended": [("Intro", None), ("Instrumental", None), ("Verse 1", "verse1"), ("Chorus", "chorus"),
                     ("Instrumental", None), ("Verse 2", "verse2"), ("Chorus", "chorus"), ("Bridge", "bridge"),
                     ("Instrumental", None), ("Chorus", "chorus"), ("Outro", None)],
    },
}

# How many lines each part may have (keeps lines singable and sections the right size).
MAX_LINES = {"verse": 8, "pre": 4, "chorus": 8, "bridge": 4, "hook": 4}

# What to ask the songwriter for, per form, so there's enough material to arrange.
MATERIAL_REQUEST = {
    "club": "Two verses, a pre-chorus, a big catchy chorus and a bridge",
    "song": "Two verses, a pre-chorus, a big catchy chorus and a bridge",
    "rap": "Three rap verses, a catchy sung hook and a bridge",
    "chill": "Two short verses, a gentle chorus and a bridge",
}


def _kind(tag: str) -> str | None:
    t = tag.lower()
    if "pre" in t and "chorus" in t:
        return "pre"
    if t.startswith(("build",)):
        return "pre"
    if "chorus" in t or t.startswith(("hook", "refrain")):
        return "chorus"
    if t.startswith("verse") or t.startswith("rap"):
        return "verse"
    if t.startswith(("bridge", "breakdown")):
        return "bridge"
    return None


def parse_parts(lyrics: str) -> dict[str, list[str]]:
    """Pull verses / pre-chorus / chorus / bridge material out of free-form lyrics."""
    parts: dict[str, list[str]] = {}
    verses: list[list[str]] = []
    current_kind, current = None, []

    def flush():
        if current_kind and current:
            if current_kind == "verse":
                verses.append(list(current))
            elif current_kind not in parts:  # first occurrence wins (later choruses are repeats)
                parts[current_kind] = list(current)

    for raw in (lyrics or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^\[(.+?)\]$", line)
        if m:
            flush()
            current_kind, current = _kind(m.group(1)), []
            continue
        if current_kind:
            current.append(line)
    flush()

    for i, v in enumerate(verses[:3]):
        parts[f"verse{i + 1}"] = v
    return parts


def lines_for(kind: str, phrase: int, form: str) -> int:
    """A sung line covers about 2 bars (8 beats), so a section of `phrase` beats holds
    phrase/8 lines. Verses run two phrases (the classic 16-bar verse at 32 beats)."""
    per = max(2, phrase // 8)
    if kind == "verse":
        return min(12 if form == "rap" else 8, per * 2)
    return min(MAX_LINES.get(kind, 8), per)


def _take(lines: list[str], kind: str, phrase: int, form: str) -> list[str]:
    n = lines_for(kind, phrase, form)
    if len(lines) >= n or not lines:
        return lines[:n]
    # not enough lines to fill the phrase: repeat the hook so the section keeps its length
    return (lines * ((n // len(lines)) + 1))[:n] if kind in ("chorus", "hook") else lines


def phrase_count(form: str, length: str) -> int:
    """How many sections (phrases) the song is built from."""
    tmpl = TEMPLATES.get(form, TEMPLATES["song"]).get(length) or TEMPLATES["song"]["normal"]
    return sum(2 if (src or "").startswith("verse") else 1 for _, src in tmpl)


def arrange(lyrics: str, form: str, length: str, phrase: int = 32) -> str:
    """Return lyrics arranged into the genre's structure. Falls back to the original if the
    songwriter didn't give us enough material."""
    tmpl = TEMPLATES.get(form, TEMPLATES["song"]).get(length) or TEMPLATES["song"]["normal"]
    parts = parse_parts(lyrics)
    if "chorus" not in parts and "verse1" not in parts:
        return lyrics
    chorus = parts.get("chorus") or parts.get("verse1", [])[:4]
    material = {
        "verse1": parts.get("verse1") or [],
        "verse2": parts.get("verse2") or parts.get("verse3") or [],
        "verse3": parts.get("verse3") or [],
        "pre": parts.get("pre") or [],
        "chorus": chorus,
        "bridge": parts.get("bridge") or [],
        "hook": chorus[: max(2, phrase // 8)],
    }
    out: list[str] = []
    for tag, src in tmpl:
        if src is None:
            out.append(f"[{tag}]")
            continue
        kind = "verse" if src.startswith("verse") else src
        lines = _take(material.get(src) or [], kind, phrase, form)
        if not lines:
            # missing material: keep builds/breakdowns as instrumental moments, skip the rest
            if tag.lower().startswith(("build", "breakdown")):
                out.append(f"[{tag}]")
            continue
        out.append(f"[{tag}]\n" + "\n".join(lines))
    return "\n\n".join(out).strip()
