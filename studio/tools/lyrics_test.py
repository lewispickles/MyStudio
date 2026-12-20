"""Experiment: how well do the written lyrics stick to the idea? Compares ways of asking the songwriter.

    python lyrics_test.py VARIANT [drafts_per_idea]
Loads only the songwriter model (stop the studio first). Appends a summary line to
runtime/work/lyrics_results.jsonl and writes every draft to runtime/work/lyrics/VARIANT.txt for reading.
"""
import json
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine_bridge as eb  # noqa: E402
import server  # noqa: E402  (imports only; the studio itself isn't started)
import structure  # noqa: E402

IDEAS = [
    ("dancing on the rooftop as the sun comes up", "house"),
    ("my grandad's old fishing boat on the lake", "pop"),
    ("missing the last train home after a night out in Manchester", "pop"),
    ("learning to skateboard at thirty and falling over", "pop"),
    ("my dog waiting at the window for me to come home", "pop"),
    ("a summer festival weekend with my best mates", "house"),
    ("getting dumped over a text message", "rnb"),
    ("driving to the coast with the windows down", "afro_house"),
]
CLICHES = {"neon", "electric", "symphony", "ignite", "fire", "flame", "stars", "starlight", "galaxy", "cosmic",
           "velvet", "static", "pulse", "pulses", "heartbeat", "heartbeats", "rhythm", "groove", "dreams",
           "destiny", "soul", "eternity", "infinite", "midnight", "shadows", "whispers", "mystery"}
STOP = server._STOP | {"at", "as", "over", "after", "out", "comes", "for", "me", "my", "come", "with", "down",
                       "old", "home", "night", "getting"}


def stem(w: str) -> str:
    w = w.lower().strip(".,!?'\"()-")
    w = re.sub(r"'s$", "", w)
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)][:5]
    return w[:5]


def idea_terms(idea: str) -> set[str]:
    return {stem(w) for w in idea.split() if w.lower().strip(".,'") not in STOP and len(w) > 2}


def measure(lyrics: str, idea: str) -> dict:
    sung = [l for l in lyrics.splitlines() if l.strip() and not l.strip().startswith("[")]
    words = [stem(w) for l in sung for w in l.split()]
    terms = idea_terms(idea)
    cover = sum(1 for t in terms if t in words) / max(1, len(terms))
    parts = structure.parse_parts(lyrics)
    chorus = " ".join(parts.get("chorus", []))
    chorus_hit = any(t in {stem(w) for w in chorus.split()} for t in terms)
    raw = [w.lower().strip(".,!?'\"()-") for l in sung for w in l.split()]
    cliche = sum(1 for w in raw if w in CLICHES) / max(1, len(raw))
    return {"cover": cover, "chorus": float(chorus_hit), "cliche": cliche,
            "singable": server.singable(lyrics), "lines": len(sung)}


def q_current(idea, genre, voice):
    form = genre.get("form", "song")
    return (f"A {genre['name']} song about {idea}. {voice['style']}, sung in English. "
            f"{structure.MATERIAL_REQUEST.get(form, structure.MATERIAL_REQUEST['song'])}. "
            f"{genre.get('lyric_style', '').capitalize()}.")


def q_focus(idea, genre, voice):
    form = genre.get("form", "song")
    return (f"A {genre['name']} song about {idea}. Every line tells this story with concrete everyday "
            f"details, plain conversational words, no cliches. {voice['style']}, sung in English. "
            f"{structure.MATERIAL_REQUEST.get(form, structure.MATERIAL_REQUEST['song'])}.")


def q_story(idea, genre, voice):
    return (f"{idea[0].upper() + idea[1:]}. A {genre['name']} song telling exactly this story, "
            f"the chorus names it. {voice['style']}, sung in English.")


VARIANTS = {"current": q_current, "focus": q_focus, "story": q_story, "qwen": None}

name = sys.argv[1]
drafts = int(sys.argv[2]) if len(sys.argv) > 2 else 2
build = VARIANTS[name.split("+")[0]]
temp = 0.85
if "+t07" in name:
    temp = 0.7

import songwriter  # noqa: E402
e = eb.Engine()
import torch  # noqa: E402
from acestep.llm_inference import LLMHandler  # noqa: E402
import os  # noqa: E402
os.chdir(eb.ENGINE)
if build:
    e.llm = LLMHandler()
    msg, ok = e.llm.initialize(checkpoint_dir=str(eb.ENGINE / "checkpoints"), lm_model_path=e.settings["lm_model"],
                               backend="pt", device="cuda", offload_to_cpu=False)
    assert ok, msg

out = eb.ROOT / "runtime" / "work" / "lyrics"
out.mkdir(parents=True, exist_ok=True)
log = open(out / f"{name}.txt", "w", encoding="utf-8")
rows = []
for idea, gid in IDEAS:
    genre = server.GENRES[gid]
    voice = server.VOICES["female"]
    q = build(idea, genre, voice) if build else songwriter.build_request(idea, genre, voice, None, "English")
    for d in range(drafts):
        t = time.time()
        if build:
            res = e.write_song(q, instrumental=False, language="en", temperature=temp)
            raw, title = res.lyrics or "", ""
        else:
            r = songwriter.write(idea, genre, voice, None, "English", temperature=temp)
            raw, title = r["lyrics"], r["title"]
        took = time.time() - t
        lyr = server.tidy_lyrics(raw)
        m = measure(lyr, idea)
        m["s"] = took
        rows.append(m)
        log.write(f"=== {idea} | draft {d + 1} | {json.dumps({k: round(v, 2) for k, v in m.items()})}\n"
                  f"QUERY: {q}\nTITLE: {title}\n{lyr}\n\n")
        print(json.dumps({"idea": idea[:30], **{k: round(v, 2) for k, v in m.items()}}), flush=True)
log.close()
summary = {"variant": name, "n": len(rows)}
for k in ("cover", "chorus", "cliche", "singable", "lines", "s"):
    summary[k] = round(statistics.mean(r[k] for r in rows), 3)
print("SUMMARY " + json.dumps(summary), flush=True)
with open(eb.ROOT / "runtime" / "work" / "lyrics_results.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(summary) + "\n")
