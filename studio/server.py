"""My Music Studio — local web server.

Serves the custom interface and talks to the music engine. One song is made at a
time; extra requests wait in a queue.
"""
from __future__ import annotations

import json
import os
import queue
import random
import re
import shutil
import sys
import threading
import time
import traceback
import uuid
import webbrowser
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine_bridge as eb  # noqa: E402  (sets up environment before torch loads)
import learning  # noqa: E402
import listen  # noqa: E402
import songwriter  # noqa: E402
import stems  # noqa: E402
import master  # noqa: E402
import structure  # noqa: E402
import updates  # noqa: E402

from fastapi import FastAPI, HTTPException, UploadFile, File, Request  # noqa: E402
from fastapi.responses import FileResponse, JSONResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from pydantic import BaseModel  # noqa: E402
import uvicorn  # noqa: E402

ROOT = eb.ROOT
STUDIO = ROOT / "studio"
SONGS = ROOT / "My Songs"
UPLOADS = ROOT / "runtime" / "uploads"
WORK = ROOT / "runtime" / "work"
for d in (SONGS, UPLOADS, WORK):
    d.mkdir(parents=True, exist_ok=True)

PRESETS = json.loads((STUDIO / "presets.json").read_text(encoding="utf-8"))
GENRES = {g["id"]: g for g in PRESETS["genres"]}
VOICES = {v["id"]: v for v in PRESETS["voices"]}
MOODS = {m["id"]: m for m in PRESETS["moods"]}
LENGTHS = {l["id"]: l for l in PRESETS["lengths"]}
PORT = 7865
# Share on the home network unless tuned_settings.json says "share_on_network": false
NETWORK_FILE = eb.RUNTIME / "network.json"


def _sharing_choice() -> bool:
    """Whether phones and other computers on the home network may use the studio.
    Chosen in the installer (or later in the studio). Installs from before the choice existed
    keep working the way they did."""
    try:
        return bool(json.loads(NETWORK_FILE.read_text(encoding="utf-8-sig"))["share"])
    except Exception:
        return bool(eb.SETTINGS.get("share_on_network", True))


LAN_MODE = _sharing_choice()

engine = eb.Engine()
app = FastAPI(title="My Music Studio")

# ------------------------------------------------------------------ helpers


def friendly_error(exc: BaseException | str) -> str:
    text = str(exc).lower()
    if "out of memory" in text or "hip out of memory" in text or "oom" in text:
        return "Your graphics card ran out of room. Try a shorter length, then try again."
    if "not initialized" in text or "not loaded" in text:
        return "The studio is still warming up. Give it a few seconds and try again."
    if "no such file" in text or "not found" in text:
        return "A file the studio needed was missing. Run fix-it.bat to repair it."
    return "Something went wrong making that song. Please try again — if it keeps happening, restart the studio."


def phrase_words(phrase: int) -> str:
    bars = max(1, phrase // 4)
    return f"DJ-friendly {bars}-bar phrases"


STYLE_LIMIT = 510  # the engine reads at most ~512 characters of description


BASS_SENTENCE = {
    "more": "The bassline is deep and warm, with a strong low end.",
    "heavy": "The low end is heavy, with a booming deep sub bass.",
}


def _sentence(s: str) -> str:
    s = s.strip().rstrip(".")
    return (s[:1].upper() + s[1:] + ".") if s else ""


def _fit(parts: list[tuple[int, str]]) -> str:
    """Join (priority, text) parts in order; drop the least important (highest number) until it fits."""
    parts = [p for p in parts if p[1]]
    while True:
        text = " ".join(p[1] for p in parts) if parts else ""
        if len(text) <= STYLE_LIMIT or len(parts) <= 2:
            break
        parts.remove(max(parts, key=lambda p: p[0]))
    if len(text) > STYLE_LIMIT:
        text = text[:STYLE_LIMIT].rsplit(" ", 1)[0]
    return text


def build_style(genre: dict, voice: dict, mood: dict | None, extra: str = "",
                bass_level: str = "normal", phrase: int | None = None, variant: str = "caption") -> str:
    """The description the music engine follows.

    "caption": a short paragraph in the same style as the engine's own training captions
    (tested better: steadier tempo feel and clearer vocals than a list of tags).
    "tags": the older comma-separated list, kept as an alternative the studio can learn from.
    """
    if variant == "tags":
        return _build_tags(genre, voice, mood, extra, bass_level, phrase)
    if voice["id"] == "none":
        vocal = "Instrumental, with no vocals."
    elif voice["id"] == "duet":
        vocal = "Male and female lead vocals trade lines and harmonise, clear and upfront in the mix."
    else:
        hint = genre.get("vocal_hint", "").strip()
        who = voice["style"].replace("lead vocal", "").strip()
        vocal = f"A {hint + ' ' if hint else ''}{who} lead vocal sings clearly on the beat, upfront in the mix."
    mood_txt = ""
    if mood:
        words = [w.strip() for w in mood["style"].split(",") if w.strip()]
        mood_txt = "The mood is " + (", ".join(words[:-1]) + " and " + words[-1] if len(words) > 1 else words[0]) + "."
    bass = BASS_SENTENCE.get(bass_level, "") if genre.get("bass_words", True) else ""
    club = (f"Sections change every {max(1, int(phrase or genre.get('phrase', 32)) // 4)} bars, DJ-friendly."
            if genre.get("form") == "club" else "")
    return _fit([(0, _sentence(genre["style"])), (0, vocal), (1, _sentence(extra) if extra else ""),
                 (2, mood_txt), (3, bass), (4, club), (5, "Professionally mixed and mastered.")])


def _build_tags(genre: dict, voice: dict, mood: dict | None, extra: str = "",
                bass_level: str = "normal", phrase: int | None = None) -> str:
    """Most important first; if it's too long, the least important extras are dropped."""
    vocal = ("instrumental, no vocals" if voice["id"] == "none"
             else f'{genre.get("vocal_hint", "")} {voice["style"]}'.strip())
    must = [genre.get("style_tags") or genre["style"], vocal]
    optional = [  # (priority, text) - lower number survives longer
        (1, extra.strip() if extra else ""),
        (2, master.style_words(bass_level) if genre.get("bass_words", True) else ""),
        (3, mood["style"] if mood else ""),
        (4, "professionally mixed and mastered"),
        (5, phrase_words(phrase or genre.get("phrase", 32)) if genre.get("form") == "club" else ""),
        (6, "clear upfront lead vocal" if voice["id"] != "none" else ""),
    ]
    optional = [o for o in optional if o[1]]
    while True:
        order = {"must": must, "opt": [o[1] for o in sorted(optional)]}
        style = ", ".join([order["must"][0], *(x for x in order["opt"][:2] if x), order["must"][1],
                           *order["opt"][2:]])
        if len(style) <= STYLE_LIMIT or not optional:
            break
        optional.remove(max(optional))  # drop the least important extra
    if len(style) > STYLE_LIMIT:
        style = style[:STYLE_LIMIT].rsplit(",", 1)[0]
    return style


def slug(text: str) -> str:
    s = re.sub(r"[^\w\s-]", "", text).strip()
    s = re.sub(r"\s+", " ", s)
    return (s[:60] or "Untitled").strip()


_SMALL = {"a", "an", "the", "and", "but", "or", "for", "nor", "on", "at", "to", "by", "of", "in",
          "with", "from", "into", "up", "as"}


def smart_title(text: str) -> str:
    words = text.split()
    out = []
    for i, w in enumerate(words):
        lw = w.lower()
        if 0 < i < len(words) - 1 and lw in _SMALL:
            out.append(lw)
        else:
            out.append(w[:1].upper() + w[1:].lower() if not w[1:].isupper() or len(w) > 3 else w)
    return " ".join(out)


def guess_title(idea: str, lyrics: str) -> str:
    # Prefer the first chorus line, else the idea.
    m = re.search(r"\[chorus[^\]]*\]\s*\n\s*([^\n\[]+)", lyrics or "", re.I)
    if m:
        line = m.group(1).strip().strip(",.!?;:")
        if 2 <= len(line.split()) <= 7:
            return smart_title(line)
    words = re.sub(r"[^\w\s']", "", idea).split()[:7]
    while len(words) > 2 and words[-1].lower() in _SMALL:
        words.pop()
    return smart_title(" ".join(words)) or "Untitled"


# A few hundred of the most common English words — enough to tell real lyrics from gibberish.
_COMMON_EN = set("""
a about after again all alone always am an and any are around as at away baby back be because been before
believe better between big body both bring but by call came can can't care change chance close come comes cold
could dance dancing day days did do does don't done down dream dreams each end enough even ever every eyes face
fall feel feeling feels find fire first floor fly for forever free friend friends from get girl give go goes going
gone good got hands happy hard have he head hear heart heat here high hold home how i i'll i'm i've if in inside
into is it it's just keep kiss know last late leave left let life light like little live long look looking lose
lost love made make me mind more morning move much music my never new night no not nothing now of oh on once one
only open or our out over people play rain ready right road run said same say see shine should show side sky
so some something song soul stay still stop summer sun take talk tell than that that's the their them then there
these they thing things think this through time to together tonight too touch true try turn under until up us
wait walk want was way we we're were what when where while who why wild will wind with without world you you're
your yeah feel beat rhythm groove fire city alive tonight free sunshine sea beach water fly higher heart
""".split())


_STOP = {"the", "a", "an", "and", "of", "to", "in", "on", "at", "my", "me", "i", "it", "is", "with", "for",
         "about", "song", "that", "this", "we", "our", "your", "you", "from", "by", "up", "into"}


def _syllables(word: str) -> int:
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    n = len(re.findall(r"[aeiouy]+", w))
    if w.endswith("e") and not w.endswith(("le", "ee", "ye")) and n > 1:
        n -= 1
    return max(1, n)


def singable(lyrics: str, lo: int = 6, hi: int = 10) -> float:
    """Share of sung lines near the style's comfortable length (ACE-Step's guide: 6-10 per line
    sings best; long lines get rushed and slurred, and slow grooves want shorter ones)."""
    lo, hi = lo - 1, hi + 1
    lines = [l for l in lyrics.splitlines() if l.strip() and not l.strip().startswith("[")]
    if not lines:
        return 1.0
    counts = [sum(_syllables(w) for w in re.sub(r"\([^)]*\)", " ", l).split()) for l in lines]
    return sum(1 for c in counts if lo <= c <= hi) / len(counts)


def score_lyrics(lyrics: str, idea: str, language: str,
                 syllables: tuple[int, int] = (6, 10)) -> tuple[float, str]:
    """0..1+: real words, sticks to the idea, has the parts we need to build the structure."""
    words = [w.strip(".,!?'\"()-").lower() for line in lyrics.splitlines()
             if not line.strip().startswith("[") for w in line.split()]
    words = [w for w in words if w]
    if not words:
        return 0.0, "empty"
    real = (sum(1 for w in words if w in _COMMON_EN) / len(words)) if language == "en" else 0.5
    real_score = min(1.0, real / 0.45)
    idea_words = {w.strip(".,!?'\"").lower() for w in idea.split()} - _STOP
    idea_words = {w for w in idea_words if len(w) > 2}
    text = " ".join(words)
    topic = (sum(1 for w in idea_words if w[:5] in text) / len(idea_words)) if idea_words else 1.0
    parts = structure.parse_parts(lyrics)
    shape = (("chorus" in parts) + ("verse1" in parts) + ("verse2" in parts) + ("pre" in parts or "bridge" in parts)) / 4
    sing = singable(lyrics, *syllables) if language == "en" else 1.0
    score = 0.3 * real_score + 0.25 * min(1.0, topic / 0.5) + 0.25 * shape + 0.2 * sing
    return score, f"real {real:.0%}, on-topic {topic:.0%}, shape {shape:.0%}, singable {sing:.0%}"


def lyrics_look_real(lyrics: str, language: str) -> bool:
    if language != "en":
        return True  # only checked for English
    words = [w.strip(".,!?'\"()-").lower() for line in lyrics.splitlines()
             if not line.strip().startswith("[") for w in line.split()]
    words = [w for w in words if w]
    if len(words) < 12:
        return True
    hits = sum(1 for w in words if w in _COMMON_EN)
    return hits / len(words) >= 0.25


_SECTIONS = ("intro", "verse", "pre-chorus", "pre chorus", "chorus", "post-chorus", "hook", "bridge",
             "outro", "build", "drop", "breakdown", "instrumental", "interlude", "solo", "refrain",
             "break", "rap", "spoken", "final chorus", "ending", "inst")


_STAGE_WORDS = re.compile(r"\b(starts?|begins?|enters?|fades? (in|out)|kicks? in|comes? in|plays?|"
                          r"continues?|stops?|drops? out|builds? up)\b", re.I)


def _clean_tag(line: str) -> str | None:
    """Keep section labels tidy: one optional descriptor. Short labels such as
    [Drum Break] or [Guitar Solo] are kept; stage directions like
    "[Drum machine beat starts]" are dropped so the singer doesn't sing them."""
    inner = line.strip()[1:-1].strip()
    low = inner.lower()
    head, _, desc = inner.partition(" - ")
    if not low.startswith(_SECTIONS) and (len(head.split()) > 3 or _STAGE_WORDS.search(inner)):
        return None
    desc = desc.split(",")[0].strip()
    return f"[{head.strip()} - {desc}]" if desc else f"[{head.strip()}]"


def tidy_lyrics(lyrics: str) -> str:
    lines = []
    for l in (lyrics or "").replace("\r", "").split("\n"):
        s = l.strip()
        if s.startswith("[") and s.endswith("]"):
            t = _clean_tag(s)
            if t is None:
                continue
            l = t
        lines.append(l.rstrip())
    out, blank = [], False
    for l in lines:
        if not l.strip():
            if not blank and out:
                out.append("")
            blank = True
            continue
        blank = False
        out.append(l)
    return "\n".join(out).strip()


LANG_NAMES = {"en": "English", "es": "Spanish", "fr": "French", "de": "German", "it": "Italian",
              "pt": "Portuguese", "ja": "Japanese", "ko": "Korean", "zh": "Chinese"}


def _fullness(lyrics: str, form: str, phrase: int) -> float:
    """How much of the section sizes the structure needs did the draft deliver (0..1)."""
    parts = structure.parse_parts(lyrics)
    need = {"verse1": "verse", "verse2": "verse", "chorus": "chorus"}
    got = [min(1.0, len(parts.get(k, [])) / structure.lines_for(kind, phrase, form)) for k, kind in need.items()]
    return sum(got) / len(got)


def write_song_text(idea: str, genre: dict, voice: dict, mood: dict | None, language: str,
                    creativity: float = 0.5, length: str = "normal",
                    bass_level: str = "normal", phrase: int | None = None, bpm: float | None = None) -> dict:
    phrase = int(phrase or genre.get("phrase", 32))
    syl = songwriter.syllable_range(genre, bpm)
    instrumental = voice["id"] == "none"
    lang = LANG_NAMES.get(language, "English")
    form = genre.get("form", "song")
    style = build_style(genre, voice, mood, bass_level=bass_level, phrase=phrase,
                        variant=learning.choose_variant(genre["id"]))
    if instrumental:
        return {"lyrics": "", "style": style, "title": guess_title(idea, ""), "key": ""}

    lyrics, title, key = None, "", ""
    if songwriter.available():
        # The lyricist: follows the idea. Write up to 3 drafts and keep the best.
        temperature = 0.65 + 0.35 * creativity
        best_score = -1.0
        for attempt in range(3):
            try:
                draft = songwriter.write(idea, genre, voice, mood, lang, temperature=temperature,
                                         gpu_lock=engine.lock, make_room=engine.make_room, bpm=bpm)
            except Exception as e:  # noqa: BLE001
                print(f"[studio] lyricist failed: {e}")
                break
            text = tidy_lyrics(draft["lyrics"])
            score, why = score_lyrics(text, idea, language, syl)
            full = _fullness(text, form, phrase)
            score = 0.8 * score + 0.2 * full - 0.15 * (1 - singable(text, *syl))  # lines that fit the tempo
            print(f"[studio] lyric draft {attempt + 1}: score {score:.2f} ({why}, full {full:.0%})")
            if score > best_score:
                best_score, lyrics, title = score, text, draft["title"]
            if score >= 0.8 and full >= 0.99 and singable(text, *syl) >= 0.8:
                break
        songwriter.release()  # hand the memory back to the music engine
    if not lyrics:
        # Fallback: the music engine's own songwriter (used if the lyricist model is missing).
        mood_txt = f'{mood["name"].lower()} ' if mood else ""
        query = (f"A {mood_txt}{genre['name']} song about {idea.strip()}. "
                 f"{voice['style']}, sung in {lang}. "
                 f"{structure.MATERIAL_REQUEST.get(form, structure.MATERIAL_REQUEST['song'])}. "
                 f"{genre.get('lyric_style', '').capitalize()}.")
        best, best_score = None, -1e9
        for attempt in range(3):
            res = engine.write_song(query, instrumental=False, language=language,
                                    temperature=max(0.55, 0.7 + 0.3 * creativity - 0.1 * attempt))
            if not res.success:
                continue
            score, why = score_lyrics(res.lyrics, idea, language)
            print(f"[studio] lyric draft {attempt + 1} (engine songwriter): score {score:.2f} ({why})")
            if score > best_score:
                best, best_score = res, score
            if score >= 0.75:
                break
        if not best:
            raise RuntimeError("writing failed")
        lyrics, key = tidy_lyrics(best.lyrics), best.keyscale or ""
    lyrics = structure.arrange(lyrics, form, length, phrase)
    title = smart_title(title) if title else guess_title(idea, lyrics)
    return {"lyrics": lyrics, "style": style, "title": title, "key": key}


# ------------------------------------------------------------------ job queue

JOBS: dict[str, dict] = {}
JOB_QUEUE: "queue.Queue[str]" = queue.Queue()


def _estimate_seconds(duration: float, quality: str = "fast") -> float:
    # Measured on this PC; tuned_settings.json can refine it.
    per_min = eb.SETTINGS.get("seconds_per_minute", 6.0)
    if quality in ("better", "best"):
        per_min = eb.SETTINGS.get(f"seconds_per_minute_{quality}", per_min * 2)
    base = eb.SETTINGS.get("overhead_seconds", 12.0)
    return base + per_min * duration / 60.0


def _run_job(job_id: str) -> None:
    job = JOBS[job_id]
    req = job["request"]
    job.update(state="working", started=time.time(), progress=0.02, stage="Getting ready…")
    try:
        genre = GENRES.get(req["genre"], GENRES["house"])
        voice = VOICES.get(req["voice"], VOICES["female"])
        mood = MOODS.get(req.get("mood") or "")
        length = LENGTHS.get(req.get("length") or "normal", LENGTHS["normal"])
        instrumental = voice["id"] == "none"
        language = req.get("language") or "en"
        creativity = float(req.get("creativity", 0.5))

        lyrics = req.get("lyrics")
        style = req.get("style")
        title = req.get("title")
        if lyrics is None or style is None:
            job.update(stage="Writing your lyrics…", progress=0.05)
            written = write_song_text(req.get("idea", ""), genre, voice, mood, language, creativity,
                                      length["id"], req.get("bass") or "normal", req.get("phrase"), bpm=req.get("bpm"))
            lyrics = lyrics if lyrics is not None else written["lyrics"]
            style = style or written["style"]
            title = title or written["title"]
        title = title or guess_title(req.get("idea", ""), lyrics or "")
        if not instrumental and not (lyrics or "").strip():
            instrumental = True

        seed = int(req.get("seed", -1))
        if seed < 0:
            seed = random.randint(0, 2**31 - 1)

        cur = {"n": 0, "takes": 1}  # which take is recording, for the progress bar

        def progress(value=None, desc=None, **_):
            try:
                v = max(job["progress"], min(0.98, 0.1 + 0.88 * (cur["n"] + float(value)) / cur["takes"]))
            except (TypeError, ValueError):
                v = job["progress"]
            stage = job["stage"]
            d = (desc or "").lower()
            if "phase 1" in d or "metadata" in d:
                stage = "Planning the arrangement…"
            elif "phase 2" in d or "audio code" in d:
                stage = "Composing the melody…"
            elif "decod" in d:
                stage = "Mixing and mastering…"
            elif "prepar" in d or "diffus" in d or "generat" in d:
                stage = "Recording the music…"
            if cur["takes"] > 1 and "take" not in stage:
                stage = f"{stage.rstrip('…')} (take {cur['n'] + 1} of {cur['takes']})…"
            job.update(progress=v, stage=stage)

        # snap the length to whole phrases so sections land on the DJ grid
        bpm = float(req.get("bpm") or genre.get("bpm") or 120)
        phrase_sec = int(req.get("phrase") or genre.get("phrase", 32)) * 60.0 / bpm

        def snap(sec: float) -> float:
            return round(max(1, round(sec / phrase_sec)) * phrase_sec, 2)

        duration = min(snap(float(length["seconds"])), 600.0)

        # Several takes, keep the one whose vocals sing the lyrics most clearly.
        # (Takes of the same song measured anywhere from ~40% to ~90% of words clear.)
        can_listen = bool(not instrumental and language == "en" and (lyrics or "").strip()
                          and not req.get("remix_file"))
        takes = max(1, min(3, int(req.get("takes") or 1))) if can_listen else 1
        done_takes: list[str] = []

        quality = req.get("quality") if engine.quality_available(req.get("quality") or "") else "fast"
        extra = {}
        if req.get("reference_file"):
            ref = UPLOADS / Path(req["reference_file"]).name
            if ref.exists():
                extra["reference_audio"] = str(ref)
        if req.get("steps"):
            extra["inference_steps"] = max(4, min(100, int(req["steps"])))
        engine.use_quality(quality, status=lambda s: job.update(stage=s))

        def record(take_seed: int) -> str:
            """One recording; lighter automatic retries if the card runs out of room."""
            nonlocal duration
            attempts = [duration] + [snap(d) for d in (270.0, 180.0, 120.0) if d < duration][:2]
            last_err = None
            for attempt_dur in attempts:
                try:
                    job.update(eta=_estimate_seconds(attempt_dur, quality) * max(1, takes - len(done_takes)))
                    task_type, src = "text2music", None
                    if req.get("remix_file"):
                        task_type, src = "cover", str(UPLOADS / Path(req["remix_file"]).name)
                    result = engine.make_music(
                        caption=style, lyrics=lyrics or "", instrumental=instrumental,
                        duration=attempt_dur, bpm=req.get("bpm") or genre.get("bpm"),
                        keyscale=req.get("key") or "", language=language, seed=take_seed,
                        save_dir=str(WORK), creativity=creativity, progress=progress,
                        task_type=task_type, src_audio=src,
                        cover_strength=float(req.get("remix_strength", 0.6)),
                        extra=extra or None,
                    )
                    if result.success and result.audios:
                        duration = attempt_dur
                        return result.audios[0]["path"]
                    last_err = result.error or result.status_message
                except Exception as e:  # noqa: BLE001
                    last_err = e
                    engine.free_memory()
                    if "memory" not in str(e).lower():
                        break
                    if engine.loaded_dit != eb.SETTINGS["dit_model"]:
                        # The full-quality model didn't fit on this card. Cutting the song shorter
                        # would cram the lyrics and break the structure, so switch to the fast model
                        # at the same length instead.
                        job.update(stage="Not enough graphics memory for this quality - switching to Fast…",
                                   note="This graphics card didn't have room for that quality, so this song was made on Fast.")
                        engine.use_quality("fast", status=lambda s: job.update(stage=s))
                        return record(take_seed)
                    job.update(stage="Not enough graphics memory - trying a shorter song…")
            raise RuntimeError(str(last_err))

        bpm = float(req.get("bpm") or genre.get("bpm") or 120)
        all_takes: list[dict] = []  # every take is kept, so you can listen to (and rate) them all
        cur["takes"] = takes
        for n in range(takes):
            cur["n"] = n
            take_seed = seed if n == 0 else random.randint(0, 2**31 - 1)
            job.update(stage="Recording the music…" if takes == 1 else f"Recording take {n + 1} of {takes}…")
            path = record(take_seed)
            done_takes.append(path)
            info = {"n": n + 1, "path": path, "seed": take_seed, "clarity": None, "vocals": None,
                    "features": {}, "score": 0.5}
            all_takes.append(info)
            if takes == 1:
                break
            job.update(stage=f"Listening to take {n + 1}…")
            try:
                import soundfile as sf
                data, sr = sf.read(path, always_2d=True)
                info["vocals"] = stems.vocals(data, sr)
                info["clarity"], _heard = listen.clarity(data, sr, lyrics, vocals=info["vocals"])
                info["features"] = learning.measure(data, sr, bpm, info["vocals"], info["clarity"])
                info["score"] = learning.take_score(info["features"])
                print(f"[studio] take {n + 1}: vocals {info['clarity']:.0%} clear, "
                      f"your-taste score {info['score']:.2f}")
            except Exception as e:  # noqa: BLE001  (listening is a bonus; never lose a song over it)
                print(f"[studio] couldn't listen to take {n + 1}: {e}")
                break
        best = max(all_takes, key=lambda t: t["score"])

        job.update(stage="Saving your song…", progress=0.99)
        song = _save_song(best["path"], title=title, genre=genre, voice=voice, mood=mood,
                          length=length, idea=req.get("idea", ""), style=style, lyrics=lyrics or "",
                          seed=best["seed"], request=req, bass_level=req.get("bass") or "normal",
                          clarity=best["clarity"], takes=len(done_takes), all_takes=all_takes,
                          chosen=best["n"], variant=_style_variant(style, genre, voice, mood, req))
        job.update(state="done", progress=1.0, stage="Done!", song=song,
                   took=round(time.time() - job["started"], 1))
        _learn_speed(float(length["seconds"]), (time.time() - job["started"]) / len(done_takes), quality)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        job.update(state="error", error=friendly_error(e))
    finally:
        engine.free_memory()


def _learn_speed(duration: float, took: float, quality: str = "fast") -> None:
    # Keep the progress-bar estimate honest for this PC (fast and best quality are timed separately).
    try:
        key = f"seconds_per_minute_{quality}" if quality in ("better", "best") else "seconds_per_minute"
        spm = max(1.0, (took - eb.SETTINGS.get("overhead_seconds", 15.0)) / (duration / 60.0))
        old = eb.SETTINGS.get(key, spm)
        eb.SETTINGS[key] = round(0.7 * old + 0.3 * spm, 2)
        eb.save_tuned({key: eb.SETTINGS[key]})
    except Exception:
        pass


def _worker() -> None:
    while True:
        job_id = JOB_QUEUE.get()
        if JOBS.get(job_id, {}).get("state") == "cancelled":
            continue
        while not engine.ready and engine.state != "error":
            JOBS[job_id]["stage"] = "Warming up the studio…"
            time.sleep(1)
        _run_job(job_id)


# ------------------------------------------------------------------ library

def _song_dir(song_id: str) -> Path:
    p = (SONGS / song_id).resolve()
    if SONGS.resolve() not in p.parents or not p.is_dir():
        raise HTTPException(404, "Song not found")
    return p


def _save_song(wav_path: str | None, *, title, genre, voice, mood, length, idea, style, lyrics, seed,
               request, bass_level: str = "normal", audio=None, clarity: float | None = None,
               takes: int = 1, all_takes: list[dict] | None = None, chosen: int = 1,
               variant: str | None = None) -> dict:
    """Save a finished song. Either moves the engine's file (wav_path) or writes `audio` (data, sr)."""
    import soundfile as sf
    stamp = datetime.now().strftime("%Y-%m-%d %H%M%S")
    song_id = f"{stamp} - {slug(title)}"
    folder = SONGS / song_id
    n = 2
    while folder.exists():
        folder = SONGS / f"{song_id} ({n})"
        n += 1
    song_id = folder.name
    folder.mkdir(parents=True)
    wav = folder / f"{slug(title)}.wav"
    if audio is None:
        data, sr = sf.read(wav_path, always_2d=True)
        Path(wav_path).unlink(missing_ok=True)
    else:
        data, sr = audio
    try:  # keep the untouched recording so re-mastering always starts fresh
        sf.write(str(folder / "_original.flac"), data, sr, subtype="PCM_24")
    except Exception:
        traceback.print_exc()
    settings = master.auto_settings(genre, bass_level, data, sr)
    sung = bool((lyrics or "").strip()) and voice.get("id") != "none"
    mine = next((t for t in all_takes or [] if t["n"] == chosen), None)
    if mine is not None and mine.get("vocals") is not None:
        try:
            sf.write(str(folder / "_vocals.flac"), mine["vocals"], sr, subtype="PCM_16")
        except Exception:
            traceback.print_exc()
    vocals = _vocals_for(folder, data, sr, sung)
    wav_name, mp3_name, peaks, report, seconds = _render(folder, slug(title), data, sr, settings, vocals)
    bpm = float(request.get("bpm") or genre.get("bpm") or 120)
    take_list = []
    if mine is not None and mine.get("features"):
        features = mine["features"]
    else:
        try:
            features = learning.measure(data, sr, bpm, vocals, clarity)
        except Exception:
            features = {}
    take_list.append({"n": chosen, "seed": seed, "clarity": clarity, "features": features, "rating": 0,
                      "peaks": peaks})
    for t in all_takes or []:
        if t["n"] == chosen:
            continue
        try:
            take_list.append(_keep_take(folder, t, genre, bass_level))
        except Exception:  # noqa: BLE001  (a spare take is never worth losing the song over)
            traceback.print_exc()
        finally:
            Path(t["path"]).unlink(missing_ok=True)
    take_list.sort(key=lambda t: t["n"])
    meta = {
        "id": song_id, "title": title, "genre": genre["name"], "genre_id": genre["id"],
        "voice": voice["name"], "voice_id": voice["id"], "mood": mood["name"] if mood else "",
        "mood_id": mood["id"] if mood else "", "length_id": length["id"],
        "idea": idea, "style": style, "lyrics": lyrics, "seed": seed,
        "seconds": seconds, "created": datetime.now().isoformat(timespec="seconds"),
        "favourite": False, "wav": wav_name, "mp3": mp3_name,
        "colors": genre.get("colors"), "icon": genre.get("icon"), "peaks": peaks, "bass": bass_level,
        "mastered": True, "master": report.get("settings", settings), "master_mode": "auto",
        "lufs": report.get("lufs_after"), "lufs_original": report.get("lufs_before"),
        "request": {k: v for k, v in request.items() if k not in ("remix_file",)},
        "clarity": round(clarity, 3) if clarity is not None else None, "takes": takes,
        "take": chosen, "take_list": take_list, "style_variant": variant,
    }
    (folder / "song.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    if lyrics:
        (folder / "lyrics.txt").write_text(f"{title}\n\n{lyrics}\n", encoding="utf-8")
    return meta


def _keep_take(folder: Path, t: dict, genre: dict, bass_level: str) -> dict:
    """Store a take that wasn't picked: its raw recording, its vocal, and a mastered MP3 to listen to."""
    import soundfile as sf
    d = folder / "_takes"
    d.mkdir(exist_ok=True)
    data, sr = sf.read(t["path"], always_2d=True)
    sf.write(str(d / f"take{t['n']}.flac"), data, sr, subtype="PCM_24")
    if t.get("vocals") is not None:
        sf.write(str(d / f"take{t['n']}_vocals.flac"), t["vocals"], sr, subtype="PCM_16")
    out, _ = master.master(data, sr, master.auto_settings(genre, bass_level, data, sr), vocals=t.get("vocals"))
    sf.write(str(d / f"take{t['n']}.mp3"), out, sr, format="MP3")
    return {"n": t["n"], "seed": t["seed"], "clarity": t["clarity"], "features": t["features"], "rating": 0,
            "peaks": _peaks(out)}


def _style_variant(style: str, genre: dict, voice: dict, mood: dict | None, req: dict) -> str:
    """Which way the style was described ("caption" or "tags"), or "custom" if you wrote your own."""
    phrase = int(req.get("phrase") or genre.get("phrase", 32))
    for v in ("caption", "tags"):
        try:
            if style == build_style(genre, voice, mood, bass_level=req.get("bass") or "normal",
                                    phrase=phrase, variant=v):
                return v
        except Exception:
            pass
    return "custom"


def _vocals_for(folder: Path, data, sr: int, sung: bool):
    """The song's lead vocal on its own (for the mastering's vocal rescue), cached next to the song."""
    if not sung:
        return None
    import soundfile as sf
    cache = folder / "_vocals.flac"
    try:
        if cache.exists():
            v, vsr = sf.read(str(cache), always_2d=True)
            if vsr == sr and abs(len(v) - len(data)) < sr:
                return v
        with engine.lock:  # the separator uses the graphics card too
            v = stems.vocals(data, sr)
        sf.write(str(cache), v, sr, subtype="PCM_16")
        return v
    except Exception as e:  # noqa: BLE001  (a song is never lost over this)
        print(f"[studio] vocal rescue skipped: {e}")
        return None


def _render(folder: Path, base: str, data, sr: int, settings: dict, vocals=None):
    """Master the raw recording with `settings` and write the WAV + MP3 the user downloads."""
    import soundfile as sf
    report = {}
    try:
        data, report = master.master(data, sr, settings, vocals=vocals)
        print(f"[studio] mastered '{base}': { {k: v for k, v in report.items() if k != 'settings'} }")
    except Exception:  # never lose a song because of mastering
        traceback.print_exc()
    wav = folder / f"{base}.wav"
    sf.write(str(wav), data, sr, subtype="PCM_24")
    mp3 = folder / f"{base}.mp3"
    try:
        sf.write(str(mp3), data, sr, format="MP3", bitrate_mode="CONSTANT", compression_level=0.1)
    except Exception:
        try:
            sf.write(str(mp3), data, sr, format="MP3")
        except Exception:
            mp3 = None
    return wav.name, (mp3.name if mp3 else None), _peaks(data), report, round(len(data) / sr, 1)


def _original_audio(folder: Path, meta: dict):
    """The untouched recording (older songs: their current WAV becomes the starting point)."""
    import soundfile as sf
    src = folder / "_original.flac"
    if not src.exists():
        data, sr = sf.read(str(folder / meta["wav"]), always_2d=True)
        sf.write(str(src), data, sr, subtype="PCM_24")
        return data, sr
    return sf.read(str(src), always_2d=True)


def _peaks(data, n: int = 160) -> list[float]:
    import numpy as np
    mono = np.abs(data).mean(axis=1)
    if len(mono) == 0:
        return [0.0] * n
    chunks = np.array_split(mono, n)
    vals = np.array([float(c.max()) if len(c) else 0.0 for c in chunks])
    top = vals.max() or 1.0
    return [round(float(v / top), 3) for v in vals]


def _load_meta(folder: Path) -> dict | None:
    f = folder / "song.json"
    if not f.exists():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return None


# ------------------------------------------------------------------ API


class WriteReq(BaseModel):
    idea: str
    genre: str
    voice: str = "female"
    mood: str | None = None
    language: str = "en"
    creativity: float = 0.5
    length: str = "normal"
    bass: str = "more"
    phrase: int | None = None
    bpm: int | None = None


class MakeReq(BaseModel):
    idea: str = ""
    genre: str = "house"
    voice: str = "female"
    mood: str | None = None
    length: str = "normal"
    language: str = "en"
    creativity: float = 0.5
    lyrics: str | None = None
    style: str | None = None
    title: str | None = None
    seed: int = -1
    bpm: int | None = None
    key: str | None = None
    remix_file: str | None = None
    remix_strength: float = 0.6
    bass: str = "more"
    phrase: int | None = None
    takes: int = 2
    quality: str = "fast"            # "fast", "better" or "best" (slower, full-quality models)
    reference_file: str | None = None  # a song to borrow the sound from
    steps: int | None = None           # testing only: override the number of steps


@app.get("/api/status")
def status():
    waiting = sum(1 for j in JOBS.values() if j["state"] == "waiting")
    return {"state": engine.state, "message": engine.message, "ready": engine.ready,
            "gpu": engine.gpu_name, "waiting": waiting, "mode": eb.MODE,
            "version": updates.current_version(), "update": updates.state.get("available", False)}


@app.get("/api/update")
def update_info(request: Request):
    s = dict(updates.state)
    s["current"] = updates.current_version()
    s["can_install"] = _is_this_pc(request) and bool(s.get("installer"))
    return s


@app.post("/api/update/check")
def update_check():
    return updates.check()


@app.post("/api/update/install")
def update_install(request: Request):
    if not _is_this_pc(request):
        raise HTTPException(403, "Updates can only be installed on the PC itself.")
    if any(j["state"] in ("waiting", "working") for j in JOBS.values()):
        raise HTTPException(409, "Wait for the song that's being made to finish, then update.")
    try:
        updates.install(lambda: os._exit(0))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"The update couldn't be downloaded: {e}")
    return {"ok": True}


@app.get("/api/presets")
def presets():
    return PRESETS


@app.post("/api/write")
def write(req: WriteReq):
    if not engine.ready:
        raise HTTPException(503, "The studio is still warming up — one moment.")
    genre = GENRES.get(req.genre)
    voice = VOICES.get(req.voice)
    if not genre or not voice:
        raise HTTPException(400, "Please pick a style and a voice.")
    if not req.idea.strip():
        raise HTTPException(400, "Tell me what your song is about first.")
    try:
        return write_song_text(req.idea, genre, voice, MOODS.get(req.mood or ""), req.language,
                               req.creativity, req.length, req.bass, req.phrase, req.bpm)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        raise HTTPException(500, friendly_error(e))


@app.post("/api/make")
def make(req: MakeReq):
    if req.genre not in GENRES or req.voice not in VOICES:
        raise HTTPException(400, "Please pick a style and a voice.")
    if not req.idea.strip() and req.lyrics is None and not req.remix_file:
        raise HTTPException(400, "Tell me what your song is about first.")
    job_id = uuid.uuid4().hex[:12]
    ahead = sum(1 for j in JOBS.values() if j["state"] in ("waiting", "working"))
    JOBS[job_id] = {"id": job_id, "state": "waiting", "progress": 0.0,
                    "stage": "Waiting for the song before to finish…" if ahead else "Getting ready…",
                    "request": req.model_dump(), "created": time.time(),
                    "eta": _estimate_seconds(LENGTHS.get(req.length, LENGTHS["normal"])["seconds"],
                                             req.quality)}
    JOB_QUEUE.put(job_id)
    return {"job": job_id, "ahead": ahead}


@app.get("/api/job/{job_id}")
def job(job_id: str):
    j = JOBS.get(job_id)
    if not j:
        raise HTTPException(404, "Unknown job")
    out = {k: v for k, v in j.items() if k != "request"}
    if j["state"] == "working":
        out["elapsed"] = round(time.time() - j["started"], 1)
    return out


@app.post("/api/job/{job_id}/cancel")
def cancel(job_id: str):
    j = JOBS.get(job_id)
    if j and j["state"] == "waiting":
        j["state"] = "cancelled"
    return {"ok": True}


@app.get("/api/songs")
def songs():
    items = []
    for folder in SONGS.iterdir():
        if folder.is_dir():
            m = _load_meta(folder)
            if m:
                items.append(m)
    items.sort(key=lambda m: m.get("created", ""), reverse=True)
    return items


@app.post("/api/songs/{song_id}/favourite")
def favourite(song_id: str):
    folder = _song_dir(song_id)
    m = _load_meta(folder)
    m["favourite"] = not m.get("favourite")
    (folder / "song.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    return m


@app.post("/api/songs/{song_id}/rename")
def rename(song_id: str, body: dict):
    folder = _song_dir(song_id)
    m = _load_meta(folder)
    m["title"] = (body.get("title") or m["title"]).strip()[:80]
    (folder / "song.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    return m


@app.post("/api/songs/{song_id}/bass")
def bass_boost_song(song_id: str, body: dict):
    """Make a bass-boosted copy of an existing song (the original is kept)."""
    import soundfile as sf
    level = body.get("level", "more")
    if level not in ("normal", "more", "heavy"):
        raise HTTPException(400, "Pick Natural, More bass or Heavy bass.")
    folder = _song_dir(song_id)
    m = _load_meta(folder)
    src = folder / "_original.flac"
    data, sr = sf.read(str(src if src.exists() else folder / m["wav"]), always_2d=True)
    genre = GENRES.get(m.get("genre_id"), {"name": m.get("genre", ""), "id": m.get("genre_id", ""),
                                            "colors": m.get("colors"), "icon": m.get("icon")})
    voice = VOICES.get(m.get("voice_id"), {"name": m.get("voice", ""), "id": m.get("voice_id", "")})
    mood = MOODS.get(m.get("mood_id") or "")
    length = LENGTHS.get(m.get("length_id") or "normal", LENGTHS["normal"])
    suffix = {"normal": " (Remastered)", "more": " (Bass Boost)", "heavy": " (Heavy Bass)"}[level]
    base_title = re.sub(r" \((Bass Boost|Heavy Bass|Remastered)\)$", "", m["title"])
    return _save_song(None, title=base_title + suffix, genre=genre, voice=voice, mood=mood,
                      length=length, idea=m.get("idea", ""), style=m.get("style", ""),
                      lyrics=m.get("lyrics", ""), seed=m.get("seed", -1),
                      request={**m.get("request", {}), "bass": level}, bass_level=level,
                      audio=(data, sr))


def _genre_for(m: dict) -> dict:
    return GENRES.get(m.get("genre_id"), {"name": m.get("genre", ""), "id": m.get("genre_id", ""),
                                          "colors": m.get("colors"), "icon": m.get("icon")})


@app.get("/api/songs/{song_id}/master")
def get_master(song_id: str):
    """Current master settings, the studio's recommendation, and the original's loudness."""
    folder = _song_dir(song_id)
    m = _load_meta(folder)
    data, sr = _original_audio(folder, m)
    auto = master.auto_settings(_genre_for(m), m.get("bass", "normal"), data, sr)
    lufs_orig = m.get("lufs_original")
    if lufs_orig is None:
        lufs_orig = round(master.loudness(data, sr), 1)
    return {"settings": master.clean_settings(m.get("master") or auto), "auto": auto,
            "mode": m.get("master_mode", "auto" if m.get("mastered") else "none"),
            "lufs_original": lufs_orig, "limits": master.LIMITS}


@app.post("/api/songs/{song_id}/master")
def save_master(song_id: str, body: dict):
    """Re-master the song from its original recording with the user's settings and save it."""
    folder = _song_dir(song_id)
    m = _load_meta(folder)
    data, sr = _original_audio(folder, m)
    if body.get("reset"):
        settings, mode = master.auto_settings(_genre_for(m), m.get("bass", "normal"), data, sr), "auto"
    else:
        settings, mode = master.clean_settings(body.get("settings")), "custom"
    base = Path(m["wav"]).stem
    with _master_lock:
        vocals = _vocals_for(folder, data, sr, bool((m.get("lyrics") or "").strip()) and m.get("voice_id") != "none")
        wav_name, mp3_name, peaks, report, seconds = _render(folder, base, data, sr, settings, vocals)
    m.update(wav=wav_name, mp3=mp3_name, peaks=peaks, mastered=True, master=report.get("settings", settings),
             master_mode=mode, lufs=report.get("lufs_after"), lufs_original=report.get("lufs_before"),
             updated=datetime.now().isoformat(timespec="seconds"))
    (folder / "song.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    return m


_master_lock = threading.Lock()
_stem_jobs: dict[str, dict] = {}


def _stems_dir(folder: Path) -> Path:
    return folder / "Stems"


@app.get("/api/songs/{song_id}/stems")
def stems_status(song_id: str):
    folder = _song_dir(song_id)
    m = _load_meta(folder)
    job = _stem_jobs.get(song_id)
    if job and job["state"] in ("waiting", "working"):
        return job
    if m.get("stems") and all((_stems_dir(folder) / f["file"]).exists() for f in m["stems"]):
        return {"state": "done", "files": m["stems"]}
    return job or {"state": "none"}


@app.post("/api/songs/{song_id}/stems")
def stems_start(song_id: str):
    """Split the song into Vocals / Drums / Bass / Music WAVs (runs in the background)."""
    folder = _song_dir(song_id)
    m = _load_meta(folder)
    cur = stems_status(song_id)
    if cur["state"] in ("waiting", "working", "done"):
        return cur
    job = _stem_jobs[song_id] = {"state": "waiting", "progress": 0.0}

    def run():
        try:
            import stems
            data, sr = _original_audio(folder, m)
            with engine.lock:  # share the graphics card politely with song making
                job["state"] = "working"
                files = stems.separate(data, sr, _stems_dir(folder), Path(m["wav"]).stem,
                                       progress=lambda p: job.update(progress=p))
            meta = _load_meta(folder)
            meta["stems"] = files
            (folder / "song.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
            job.update(state="done", files=files, progress=1.0)
            print(f"[studio] stems ready for '{m['title']}'")
        except Exception as e:
            traceback.print_exc()
            job.update(state="error", error=friendly_error(e))

    threading.Thread(target=run, daemon=True).start()
    return job


@app.get("/api/songs/{song_id}/stems/{stem}")
def stem_file(song_id: str, stem: str, download: int = 0):
    folder = _song_dir(song_id)
    m = _load_meta(folder)
    if stem == "zip":
        import zipfile
        z = _stems_dir(folder) / f"{Path(m['wav']).stem} - Stems.zip"
        if not z.exists():
            with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:
                for f in m.get("stems", []):
                    zf.write(_stems_dir(folder) / f["file"], f["file"])
        return FileResponse(z, media_type="application/zip", filename=f"{m['title']} - Stems.zip")
    f = next((f for f in m.get("stems", []) if f["stem"] == stem), None)
    if not f or not (_stems_dir(folder) / f["file"]).exists():
        raise HTTPException(404, "Stem not made yet")
    path = _stems_dir(folder) / f["file"]
    if download:
        return FileResponse(path, media_type="audio/wav", filename=f'{m["title"]} - {f["name"]}.wav')
    return FileResponse(path, media_type="audio/wav")


@app.delete("/api/songs/{song_id}")
def delete(song_id: str):
    folder = _song_dir(song_id)
    # Move to a recycle folder rather than deleting outright.
    bin_dir = ROOT / "My Songs" / ".deleted"
    bin_dir.mkdir(exist_ok=True)
    shutil.move(str(folder), str(bin_dir / folder.name))
    return {"ok": True}


@app.get("/api/songs/{song_id}/take/{n}")
def take_audio(song_id: str, n: int):
    """Listen to one take of a song."""
    folder = _song_dir(song_id)
    m = _load_meta(folder)
    if n == m.get("take", 1):
        return song_file(song_id, "mp3")
    path = folder / "_takes" / f"take{int(n)}.mp3"
    if not path.exists():
        raise HTTPException(404, "That take wasn't kept.")
    return FileResponse(path, media_type="audio/mpeg")


@app.post("/api/songs/{song_id}/rate")
def rate_take(song_id: str, body: dict):
    """👍 (1), 👎 (-1) or neither (0) for one take. The studio learns from these."""
    folder = _song_dir(song_id)
    m = _load_meta(folder)
    rating = int(body.get("rating") or 0)
    if rating not in (-1, 0, 1):
        raise HTTPException(400, "Rating must be up, down or none.")
    n = int(body.get("take") or m.get("take", 1))
    tl = m.get("take_list") or [{"n": m.get("take", 1), "seed": m.get("seed"), "clarity": m.get("clarity"),
                                  "features": {}, "rating": 0, "peaks": m.get("peaks")}]
    t = next((x for x in tl if x["n"] == n), None)
    if t is None:
        raise HTTPException(404, "Take not found")
    if not t.get("features") and n == m.get("take", 1):  # older songs: measure on first rating
        try:
            data, sr = _original_audio(folder, m)
            sung = bool((m.get("lyrics") or "").strip()) and m.get("voice_id") != "none"
            vocals = _vocals_for(folder, data, sr, sung)
            bpm = float((m.get("request") or {}).get("bpm") or _genre_for(m).get("bpm") or 120)
            t["features"] = learning.measure(data, sr, bpm, vocals, m.get("clarity"))
        except Exception:
            traceback.print_exc()
    t["rating"] = rating
    m["take_list"] = tl
    m.setdefault("take", n)
    learning.record(m["id"], n, m.get("genre_id", ""), m.get("style_variant"), t.get("features"), rating)
    (folder / "song.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    return m


@app.post("/api/songs/{song_id}/take/{n}/use")
def use_take(song_id: str, n: int):
    """Make another take the song: it gets mastered and becomes the MP3/WAV you download."""
    import shutil
    import soundfile as sf
    folder = _song_dir(song_id)
    m = _load_meta(folder)
    cur = m.get("take", 1)
    if n == cur:
        return m
    d = folder / "_takes"
    raw = d / f"take{n}.flac"
    if not raw.exists():
        raise HTTPException(404, "That take wasn't kept.")
    with _master_lock:
        # the current song becomes a spare take
        orig = folder / "_original.flac"
        if orig.exists():
            orig.replace(d / f"take{cur}.flac")
        if (folder / "_vocals.flac").exists():
            (folder / "_vocals.flac").replace(d / f"take{cur}_vocals.flac")
        if m.get("mp3") and (folder / m["mp3"]).exists():
            shutil.copyfile(folder / m["mp3"], d / f"take{cur}.mp3")
        # ...and the chosen take becomes the song
        raw.replace(orig)
        if (d / f"take{n}_vocals.flac").exists():
            (d / f"take{n}_vocals.flac").replace(folder / "_vocals.flac")
        (d / f"take{n}.mp3").unlink(missing_ok=True)
        for stale in (folder / "_original_preview.mp3",):
            stale.unlink(missing_ok=True)
        shutil.rmtree(_stems_dir(folder), ignore_errors=True)  # stems were of the old take
        data, sr = sf.read(str(orig), always_2d=True)
        settings = master.auto_settings(_genre_for(m), m.get("bass", "normal"), data, sr)
        sung = bool((m.get("lyrics") or "").strip()) and m.get("voice_id") != "none"
        vocals = _vocals_for(folder, data, sr, sung)
        base = Path(m["wav"]).stem
        wav_name, mp3_name, peaks, report, seconds = _render(folder, base, data, sr, settings, vocals)
    t = next((x for x in m.get("take_list", []) if x["n"] == n), {})
    m.update(wav=wav_name, mp3=mp3_name, peaks=peaks, mastered=True, master=report.get("settings", settings),
             master_mode="auto", lufs=report.get("lufs_after"), lufs_original=report.get("lufs_before"),
             take=n, seed=t.get("seed", m.get("seed")), clarity=t.get("clarity"), seconds=seconds,
             updated=datetime.now().isoformat(timespec="seconds"))
    (folder / "song.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    return m


@app.get("/api/learning")
def learning_summary():
    return learning.summary()


@app.get("/api/songs/{song_id}/file/{kind}")
def song_file(song_id: str, kind: str, download: int = 0):
    folder = _song_dir(song_id)
    m = _load_meta(folder)
    if kind == "original":  # small preview copy of the untouched recording, for the mastering editor
        prev = folder / "_original_preview.mp3"
        if not prev.exists():
            import soundfile as sf
            data, sr = _original_audio(folder, m)
            sf.write(str(prev), data, sr, format="MP3")
        return FileResponse(prev, media_type="audio/mpeg")
    name = m.get("mp3") if kind == "mp3" else m.get("wav")
    if not name:
        name = m.get("wav")
    path = folder / name
    if not path.exists():
        raise HTTPException(404, "File missing")
    media = "audio/mpeg" if path.suffix == ".mp3" else "audio/wav"
    if download:
        return FileResponse(path, media_type=media, filename=f'{m["title"]}{path.suffix}')
    return FileResponse(path, media_type=media)


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".mp3", ".wav", ".flac", ".ogg", ".m4a"):
        raise HTTPException(400, "Please choose an MP3, WAV or FLAC file.")
    name = f"{uuid.uuid4().hex[:10]}{ext}"
    with open(UPLOADS / name, "wb") as f:
        shutil.copyfileobj(file.file, f)
    return {"file": name, "name": file.filename}


def _is_this_pc(request: Request) -> bool:
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1", "localhost") or host in _local_addresses()


def _local_addresses() -> set[str]:
    import socket
    addrs = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addrs.add(info[4][0])
    except Exception:
        pass
    return addrs


def _lan_address() -> str | None:
    """The PC's address on the home network (no data is sent anywhere)."""
    import socket
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.168.1.1", 1))  # UDP 'connect' only picks a route; nothing is transmitted
            ip = s.getsockname()[0]
        if not ip.startswith("127."):
            return ip
    except Exception:
        pass
    for ip in _local_addresses():
        if ip.startswith(("192.168.", "10.", "172.")):
            return ip
    return None


@app.get("/api/quality")
def quality_status():
    out = {}
    for q, (name, size) in engine.QUALITY_MODELS.items():
        out[q] = {"available": engine.quality_available(q), "size_gb": size, "slow": engine.quality_slow(q),
                  **engine.downloads.get(q, {"state": "idle", "progress": 0.0, "error": ""})}
    return {"options": out, "vram_gb": eb.vram_gb()}


@app.post("/api/quality/download")
def quality_download(request: Request, body: dict):
    if not _is_this_pc(request):
        raise HTTPException(403, "Start the download on the PC running the studio.")
    engine.download_quality(body.get("quality", "better"))
    return quality_status()


@app.get("/api/network")
def network(request: Request):
    ip = _lan_address()
    url = f"http://{ip}:{PORT}" if ip else None
    qr = None
    if url:
        try:
            import io
            import qrcode
            import qrcode.image.svg
            buf = io.BytesIO()
            qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, border=1).save(buf)
            qr = buf.getvalue().decode("utf-8")
        except Exception:
            qr = None
    return {"url": url, "qr": qr, "this_pc": _is_this_pc(request), "shared": LAN_MODE}


@app.post("/api/network")
def set_network(body: dict, request: Request):
    """Turn home-network sharing on or off (only from the PC itself). The studio restarts to apply it."""
    if not _is_this_pc(request):
        raise HTTPException(403, "This can only be changed on the PC the studio runs on.")
    if any(j["state"] in ("waiting", "working") for j in JOBS.values()):
        raise HTTPException(409, "Wait for the song that's being made to finish first.")
    share = bool(body.get("share"))
    eb.RUNTIME.mkdir(exist_ok=True)
    NETWORK_FILE.write_text(json.dumps({"share": share}), encoding="utf-8")
    if share != LAN_MODE:
        threading.Timer(0.8, _restart).start()
    return {"ok": True, "share": share, "restarting": share != LAN_MODE}


def _restart() -> None:
    """Hand over to a fresh copy of the studio (started by the launcher once this one has exited)."""
    import subprocess
    flags = [a for a in sys.argv[1:] if a == "--stay-on"] + ["--no-browser", "--after"]
    subprocess.Popen([sys.executable, str(Path(__file__).resolve().parent / "launcher.py"), *flags],
                     cwd=str(Path(__file__).resolve().parent),
                     creationflags=0x00000008 | 0x00000200)  # detached, own process group
    os._exit(0)


@app.post("/api/open-folder")
def open_folder(request: Request):
    import os
    if not _is_this_pc(request):
        raise HTTPException(403, "The songs folder can only be opened on the PC itself.")
    os.startfile(str(SONGS))  # noqa: S606 — opens the user's own songs folder
    return {"ok": True}


_last_ping = {"t": time.time()}
_CLIENTS: dict[str, float] = {}   # open studio pages (on any device) -> when each last checked in
_clients_lock = threading.Lock()


@app.post("/api/ping")
def ping(client: str = ""):
    now = time.time()
    _last_ping["t"] = now
    if client:
        with _clients_lock:
            _CLIENTS[client[:40]] = now
    return {"ok": True}


@app.post("/api/bye")
def bye(client: str = ""):
    """A studio page was closed. When none are left open, the studio shuts down shortly after."""
    with _clients_lock:
        _CLIENTS.pop(client[:40], None)
        if not _CLIENTS:
            _last_ping["t"] = min(_last_ping["t"], time.time() - (IDLE_SECONDS - 15))
    return {"ok": True}


@app.post("/api/quit")
def quit_app(request: Request):
    if not _is_this_pc(request):
        raise HTTPException(403, "The studio can only be closed on the PC itself.")
    threading.Timer(0.5, lambda: __import__("os")._exit(0)).start()
    return {"ok": True}


class _FreshStatic(StaticFiles):
    """The page's own files: browsers must check for a newer copy (so updates show up straight away)."""

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


app.mount("/", _FreshStatic(directory=str(STUDIO / "web"), html=True), name="web")


def _load_engine():
    try:
        engine.load()
    except Exception:  # noqa: BLE001
        traceback.print_exc()


IDLE_SECONDS = 90  # no studio page has checked in for this long -> shut down (frees the memory)


def _idle_watchdog():
    """Shut down when every studio page has been closed (straight after a song that's still being made)."""
    import os
    while True:
        time.sleep(5)
        try:
            busy = any(j.get("state") in ("waiting", "working") for j in list(JOBS.values()))
            if not busy and time.time() - _last_ping["t"] > IDLE_SECONDS:
                print("Studio window closed - shutting down.")
                os._exit(0)
        except Exception:  # noqa: BLE001 - never let the watchdog die, or the studio stays on forever
            traceback.print_exc()


def main():
    updates.start_background_checks()
    for stream in (sys.stdout, sys.stderr):  # write the log line by line (useful when troubleshooting)
        try:
            stream.reconfigure(line_buffering=True)
        except Exception:
            pass
    threading.Thread(target=_load_engine, daemon=True).start()
    threading.Thread(target=_worker, daemon=True).start()
    if "--no-browser" not in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    if "--stay-on" not in sys.argv:
        _last_ping["t"] = time.time() + 120  # give the browser time to open/reconnect
        threading.Thread(target=_idle_watchdog, daemon=True).start()
    # Listen on the home network too, so phones/tablets/laptops can use the studio.
    uvicorn.run(app, host="0.0.0.0" if LAN_MODE else "127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
