#!/usr/bin/env python3
"""
WRM video-maker: turns the newest draft articles into short vertical videos
(TikTok / YouTube Shorts) with a Flemish computer voice, subtitles and a map.

It NEVER uploads anything. Every video lands in output/te_keuren and waits for you.
Approve or reject them with KEUR_VIDEOS.bat; upload the approved ones yourself.

  python maak_videos.py                 newest AI drafts -> videos (max 3 per run)
  python maak_videos.py --max 5         more per run
  python maak_videos.py --ook-sjablonen also drafts WITHOUT AI (reads the original, often English, headline)
  python maak_videos.py --test          silent test voice (to check that everything works)
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import wrm_video_render as render
import wrm_video_tts as tts

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EVENTS_FILE = ROOT / "scanner" / "output" / "LAATSTE_events.json"
OUT = HERE / "output"
TODO_DIR = OUT / "te_keuren"
MADE_FILE = OUT / "gemaakt.json"
MAX_SECONDS = 58
TIER_ORDER = "ABCD"


def _load_locate():
    """Re-uses the dashboard's place finder (tools/build_site.py)."""
    try:
        spec = importlib.util.spec_from_file_location("wrm_build_site", ROOT / "tools" / "build_site.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.locate
    except Exception as exc:  # noqa: BLE001
        print(f"[WARN] Plaatszoeker niet geladen ({exc}); video's krijgen een wereldkaart.")
        return lambda event: None


def slugify(text: str) -> str:
    return (re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50]) or "video"


def event_key(ev: dict) -> str:
    raw = f"{ev.get('first_seen', '')}|{ev.get('first_source', '')}|{ev.get('headline', '')}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def sources_of(ev: dict, limit: int = 6) -> list[dict]:
    seen, out = set(), []
    for l in sorted(ev.get("leads", []), key=lambda l: TIER_ORDER.find(l.get("reliability_tier", "C"))):
        name = l.get("publisher") or l.get("source_name") or ""
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append({"name": name, "url": l.get("url", ""), "tier": l.get("reliability_tier", "C")})
    return out[:limit]


def build_script(ev: dict, allow_template: bool) -> dict | None:
    """What the voice says, and the texts to post. None = no video for this event."""
    art = (ev.get("ai") or {}).get("article")
    srcs = sources_of(ev)
    strong = [s["name"] for s in srcs if s["tier"] in ("A", "B")][:3]
    if art and art.get("videoscript"):
        lines = [s.get("tekst", "").strip() for s in art["videoscript"] if (s.get("tekst") or "").strip()]
        if not lines:
            return None
        return {
            "kind": "ai",
            "title": art.get("titel") or ev["headline"],
            "lines": lines,
            "youtube_title": art.get("youtube_titel") or art.get("titel") or ev["headline"],
            "description": art.get("youtube_beschrijving") or art.get("intro", ""),
            "tiktok": art.get("tiktok_tekst") or art.get("intro", ""),
            "hashtags": art.get("hashtags") or [],
            "sources": srcs,
            "source_names": ", ".join(strong or [s["name"] for s in srcs[:3]]),
        }
    if not allow_template:
        return None
    if ev.get("independent_origins", 0) < 2:
        return None
    status = render.status_kind(ev.get("verification_status", ""))
    caveat = ("Meerdere onafhankelijke bronnen bevestigen dit." if status == "ok"
              else "Dit is nog niet volledig bevestigd. We volgen het op.")
    names = ", ".join(strong) or "meerdere bronnen"
    return {
        "kind": "sjabloon",
        "title": ev["headline"],
        "lines": [ev["headline"] + ".", f"Dit melden {names}.", caveat,
                  "Volg World Reality Monitor voor nagekeken nieuws."],
        "youtube_title": ev["headline"],
        "description": ev["headline"],
        "tiktok": ev["headline"],
        "hashtags": ["#nieuws", "#wereldnieuws"],
        "sources": srcs,
        "source_names": names,
    }


def posting_text(ev: dict, sc: dict) -> str:
    tags = " ".join(h if h.startswith("#") else f"#{h}" for h in sc["hashtags"])
    src_lines = "\n".join(f"- {s['name']}: {s['url']}" for s in sc["sources"])
    yt_title = sc["youtube_title"][:90] + " #Shorts"
    level = ev.get("publication_level")
    warn = ("\n!!! NIVEAU 3 - GEVOELIG: alleen posten als je de bronnen zelf gelezen hebt en zeker bent. !!!\n"
            if level == 3 else "")
    return f"""WORLD REALITY MONITOR - TEKST OM TE POSTEN
{warn}
Status van het nieuws: {ev.get('verification_status', '?')} (score {ev.get('corroboration_score', '?')}/100)
Soort video: {"AI-script" if sc['kind'] == 'ai' else "sjabloon zonder AI (leest de originele kop)"}

===== YOUTUBE SHORTS =====
Titel:
{yt_title}

Beschrijving:
{sc['description']}

Bronnen:
{src_lines}

{tags}

===== TIKTOK =====
{sc['tiktok']}

Bronnen in de beschrijving van het profiel of in een reactie.
{tags}

===== VOOR JE UPLOADT (controlelijst) =====
[ ] Video helemaal bekeken en beluisterd (uitspraak van namen ok?)
[ ] Minstens 1 bron hierboven zelf geopend en gelezen
[ ] Niets in de video dat niet in de bronnen staat
[ ] YouTube: bij "Gewijzigde of synthetische content" eerlijk invullen (de stem is een computerstem)
[ ] TikTok: label "AI-gegenereerde content" aanzetten
"""


def load_made() -> dict:
    try:
        return json.loads(MADE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def make_one(ev: dict, sc: dict, speaker: tts.Speaker, locate, folder: Path) -> float:
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        parts, subs = [], []
        for i, line in enumerate(sc["lines"]):
            p = tmp / f"zin_{i}.wav"
            speaker.speak(line, p)
            parts.append(p)
        audio = tmp / "stem.wav"
        spans = tts.join_wavs(parts, audio)
        for (start, end), line in zip(spans, sc["lines"]):
            pieces = render.split_subtitles(tts.clean_for_speech(line))
            total = sum(len(x) for x in pieces) or 1
            t = start
            for piece in pieces:
                dur = (end - start) * len(piece) / total
                subs.append((t, t + dur, piece))
                t += dur
        duration = tts.wav_seconds(audio)
        loc = locate(ev)
        place = None
        if loc:
            place = loc.get("label") or ""
            if not loc.get("exact"):
                place = f"{place} (plaats geschat)"
        spec = {
            "title": sc["title"], "status": ev.get("verification_status", ""),
            "level": ev.get("publication_level"), "sources": sc["source_names"],
            "place_label": place, "loc": loc, "duration": duration,
        }
        render.render(spec, audio, subs, folder / "video.mp4", thumb=folder / "voorbeeld.jpg")
    (folder / "TE_POSTEN.txt").write_text(posting_text(ev, sc), encoding="utf-8")
    info = {
        "key": event_key(ev), "status": "te_keuren", "made_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "title": sc["title"], "kind": sc["kind"], "seconds": round(duration, 1), "voice": speaker.voice_name,
        "verification_status": ev.get("verification_status"), "level": ev.get("publication_level"),
        "score": ev.get("corroboration_score"), "lines": sc["lines"], "sources": sc["sources"],
        "youtube_title": sc["youtube_title"], "description": sc["description"], "tiktok": sc["tiktok"],
        "hashtags": sc["hashtags"],
    }
    (folder / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return duration


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Maakt korte nieuwsvideo's. Publiceert nooit.")
    ap.add_argument("--max", type=int, default=3, help="hoeveel video's per keer (standaard 3)")
    ap.add_argument("--ook-sjablonen", action="store_true", help="ook concepten zonder AI-script")
    ap.add_argument("--test", action="store_true", help="stille teststem in plaats van Piper")
    ap.add_argument("--opnieuw", action="store_true", help="ook video's maken die al eens gemaakt zijn")
    ap.add_argument("--events", default=str(EVENTS_FILE), help="pad naar LAATSTE_events.json")
    args = ap.parse_args(argv)

    try:
        events = json.loads(Path(args.events).read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"[FOUT] {args.events} bestaat nog niet. Laat eerst de scanner draaien (START_LOKAAL.bat).")
        return 1

    made = {} if args.opnieuw else load_made()
    todo = []
    for ev in events:
        sc = build_script(ev, args.ook_sjablonen)
        if sc and event_key(ev) not in made:
            todo.append((ev, sc))
    if not todo:
        n_ai = sum(1 for e in events if (e.get("ai") or {}).get("article"))
        print(f"[INFO] Niets nieuws om te maken ({n_ai} AI-concepten, allemaal al gedaan of geen videoscript).")
        if n_ai == 0 and not args.ook_sjablonen:
            print("[TIP] Staat de AI aan in START_LOKAAL.bat? Of probeer: python maak_videos.py --ook-sjablonen")
        return 0

    try:
        speaker = tts.Speaker(test=args.test)
    except tts.VoiceMissing as exc:
        print(f"[FOUT] {exc}")
        return 1
    locate = _load_locate()
    TODO_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    done = 0
    for ev, sc in todo[:args.max]:
        folder = TODO_DIR / f"{stamp}_{slugify(sc['title'])}"
        print(f"[BEZIG] {sc['title']}")
        t0 = time.time()
        try:
            secs = make_one(ev, sc, speaker, locate, folder)
        except Exception as exc:  # noqa: BLE001 - one bad video must not stop the rest
            print(f"[FOUT] Video mislukt: {exc}")
            continue
        made[event_key(ev)] = folder.name
        MADE_FILE.write_text(json.dumps(made, indent=1), encoding="utf-8")
        note = "  LET OP: langer dan 58 s, kort het script in." if secs > MAX_SECONDS else ""
        print(f"[OK] {secs:.0f} s video in {time.time() - t0:.0f} s gemaakt: {folder}{note}")
        done += 1
    print()
    print(f"[KLAAR] {done} video('s) wachten op jou in {TODO_DIR}")
    print("[VEILIG] Er is niets geupload. Dubbelklik KEUR_VIDEOS.bat om ze te bekijken en goed te keuren.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
