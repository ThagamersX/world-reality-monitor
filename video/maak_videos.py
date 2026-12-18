#!/usr/bin/env python3
"""
Globe Watch Now video-maker (WRM project): turns the newest draft articles into short vertical videos
(TikTok / YouTube Shorts) in ENGLISH: computer voice, subtitles, a map and real
photos / clips with a free licence (Wikimedia Commons, with credits).

It NEVER uploads anything. Every video lands in output/te_keuren and waits for you.
Approve or reject them with KEUR_VIDEOS.bat; upload the approved ones yourself.

  python maak_videos.py                 newest AI drafts -> videos (max 3 per run)
  python maak_videos.py --max 5         more per run
  python maak_videos.py --ook-sjablonen also events WITHOUT an AI draft (English template from the headline)
  python maak_videos.py --geen-beelden  map only, no photos from the internet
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

import wrm_video_english as english
import wrm_video_media as media_mod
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


def eligible(ev: dict, allow_template: bool) -> bool:
    art = (ev.get("ai") or {}).get("article") or {}
    if art.get("videoscript"):
        return True
    return allow_template and ev.get("independent_origins", 0) >= 2


def template_script(ev: dict, srcs: list[dict], strong: list[str]) -> dict:
    """English script without AI. Uses only the (mostly English) source headline: no invented facts."""
    status = render.status_kind(ev.get("verification_status", ""))
    caveat = {"ok": "Several independent sources confirm this.",
              "official": "This comes from an official source. Other sources have not confirmed it yet.",
              "disputed": "Sources contradict each other. Treat this with caution."}.get(
        status, "This is not fully confirmed yet. We are following it.")
    names = ", ".join(strong) or "several sources"
    head = ev["headline"].rstrip(".")
    return {
        "kind": "sjabloon", "title": head,
        "lines": [head + ".", f"This is reported by {names}.", caveat,
                  "Follow Globe Watch Now for checked world news."],
        "youtube_title": head, "description": f"{head}. {caveat}", "tiktok": f"{head}. {caveat}",
        "hashtags": ["#GlobeWatchNow", "#news", "#worldnews", "#breakingnews"],
    }


def build_script(ev: dict, translator=None) -> dict:
    """What the voice says (in English), and the texts to post."""
    srcs = sources_of(ev)
    strong = [s["name"] for s in srcs if s["tier"] in ("A", "B")][:3]
    art = (ev.get("ai") or {}).get("article")
    sc = None
    if art and art.get("videoscript"):
        en = english.english_package(art, translator)
        if en:
            en = english.rebrand(en)
            sc = {"kind": "ai", "title": en["title"], "lines": en["voice_over"],
                  "youtube_title": en.get("youtube_title") or en["title"],
                  "description": en.get("youtube_description", ""), "tiktok": en.get("tiktok_text", ""),
                  "hashtags": en.get("hashtags") or ["#news"]}
            if not any(h.lstrip("#").lower() == "globewatchnow" for h in sc["hashtags"]):
                sc["hashtags"] = ["#GlobeWatchNow"] + sc["hashtags"]
        else:
            print("[INFO] Engelse sjabloontekst gebruikt in plaats van de AI-tekst.")
    sc = sc or template_script(ev, srcs, strong)
    sc["sources"] = srcs
    sc["source_names"] = ", ".join(strong or [s["name"] for s in srcs[:3]])
    return sc


def posting_text(ev: dict, sc: dict, media: list[dict]) -> str:
    tags = " ".join(h if h.startswith("#") else f"#{h}" for h in sc["hashtags"])
    src_lines = "\n".join(f"- {s['name']}: {s['url']}" for s in sc["sources"])
    img_lines = "\n".join(f"- {m['credit']}: {m['page']}" for m in media)
    images = f"\nImages (file photos, not of this exact event):\n{img_lines}\n" if media else ""
    yt_title = sc["youtube_title"][:90] + " #Shorts"
    warn = ("\n!!! NIVEAU 3 - GEVOELIG: alleen posten als je de bronnen zelf gelezen hebt en zeker bent. !!!\n"
            if ev.get("publication_level") == 3 else "")
    return f"""GLOBE WATCH NOW (@globewatchnow) - TEKST OM TE POSTEN (Engels)
{warn}
Status van het nieuws: {ev.get('verification_status', '?')} (score {ev.get('corroboration_score', '?')}/100)
Soort video: {"AI-script (vertaald naar Engels)" if sc['kind'] == 'ai' else "sjabloon zonder AI (leest de originele kop)"}

===== YOUTUBE SHORTS =====
Title:
{yt_title}

Description:
{sc['description']}

Follow @globewatchnow for checked world news.

Sources:
{src_lines}
{images}
{tags}

===== TIKTOK =====
{sc['tiktok']}

Sources and image credits: see the link in bio / first comment.
{tags}

===== VOOR JE UPLOADT (controlelijst) =====
[ ] Video helemaal bekeken en beluisterd (uitspraak van namen ok?)
[ ] Minstens 1 bron hierboven zelf geopend en gelezen
[ ] Niets in de video dat niet in de bronnen staat
[ ] Foto's passen bij het nieuws en tonen niets kwetsends (het zijn archiefbeelden)
[ ] Fotocredits staan in de beschrijving (verplicht bij CC BY)
[ ] YouTube: bij "Altered or synthetic content" eerlijk invullen (de stem is een computerstem)
[ ] TikTok: label "AI-generated content" aanzetten
"""


def load_made() -> dict:
    try:
        return json.loads(MADE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def make_one(ev: dict, sc: dict, speaker: tts.Speaker, locate, folder: Path, with_media: bool = True,
             allow_sa: bool = False) -> float:
    folder.mkdir(parents=True, exist_ok=True)
    loc = locate(ev)
    media = media_mod.find_media(ev, loc, allow_sa=allow_sa) if with_media else []
    if with_media:
        print(f"       {sum(m['kind'] == 'photo' for m in media)} foto('s), "
              f"{sum(m['kind'] == 'video' for m in media)} videoclip(s) met vrije licentie gevonden")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        parts, subs = [], []
        for i, line in enumerate(sc["lines"]):
            p = tmp / f"line_{i}.wav"
            speaker.speak(line, p)
            parts.append(p)
        audio = tmp / "voice.wav"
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
        place = None
        if loc:
            place = loc.get("label") or ""
            if not loc.get("exact"):
                place = f"{place} (approx. location)"
        spec = {
            "title": sc["title"], "status": ev.get("verification_status", ""),
            "level": ev.get("publication_level"), "sources": sc["source_names"],
            "place_label": place, "loc": loc, "duration": duration,
            "scenes": render.plan_scenes(spans, media, duration),
        }
        render.render(spec, audio, subs, folder / "video.mp4", thumb=folder / "voorbeeld.jpg")
    (folder / "TE_POSTEN.txt").write_text(posting_text(ev, sc, media), encoding="utf-8")
    credits = "\n".join(f"{m['credit']}: {m['page']}" for m in media)
    description = sc["description"] + (f"\n\nImages (file photos):\n{credits}" if media else "")
    info = {
        "key": event_key(ev), "status": "te_keuren", "made_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "title": sc["title"], "kind": sc["kind"], "seconds": round(duration, 1), "voice": speaker.voice_name,
        "verification_status": ev.get("verification_status"), "level": ev.get("publication_level"),
        "score": ev.get("corroboration_score"), "lines": sc["lines"], "sources": sc["sources"],
        "youtube_title": sc["youtube_title"], "description": description, "tiktok": sc["tiktok"],
        "hashtags": sc["hashtags"],
        "media": [{k: m[k] for k in ("kind", "title", "page", "credit", "license")} for m in media],
    }
    (folder / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return duration


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Maakt korte nieuwsvideo's. Publiceert nooit.")
    ap.add_argument("--max", type=int, default=3, help="hoeveel video's per keer (standaard 3)")
    ap.add_argument("--ook-sjablonen", action="store_true", help="ook concepten zonder AI-script")
    ap.add_argument("--test", action="store_true", help="stille teststem in plaats van Piper")
    ap.add_argument("--geen-beelden", action="store_true", help="alleen kaart, geen foto's/clips zoeken")
    ap.add_argument("--ook-cc-by-sa", action="store_true", help="ook beelden met CC BY-SA-licentie")
    ap.add_argument("--opnieuw", action="store_true", help="ook video's maken die al eens gemaakt zijn")
    ap.add_argument("--events", default=str(EVENTS_FILE), help="pad naar LAATSTE_events.json")
    ap.add_argument("--loop", type=float, default=0, metavar="MIN", help="elke MIN minuten opnieuw kijken (stop met Ctrl+C)")
    args = ap.parse_args(argv)
    if args.loop > 0:
        print(f"[INFO] Video-maker kijkt elke {args.loop:g} minuten naar nieuwe concepten. Stoppen: sluit dit venster.")
        while True:
            try:
                run(args)
            except Exception as exc:  # noqa: BLE001 - keep looping
                print(f"[FOUT] {exc}")
            print(f"[WACHT] Volgende ronde om {datetime.fromtimestamp(time.time() + args.loop * 60):%H:%M}.")
            try:
                time.sleep(args.loop * 60)
            except KeyboardInterrupt:
                return 0
    return run(args)


def run(args) -> int:
    try:
        events = json.loads(Path(args.events).read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"[FOUT] {args.events} bestaat nog niet. Laat eerst de scanner draaien (START_LOKAAL.bat).")
        return 1

    made = {} if args.opnieuw else load_made()
    todo = []
    for ev in events:
        if eligible(ev, args.ook_sjablonen) and event_key(ev) not in made:
            todo.append(ev)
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
    for ev in todo[:args.max]:
        print(f"[BEZIG] {ev['headline']}")
        t0 = time.time()
        try:
            sc = build_script(ev)
            folder = TODO_DIR / f"{stamp}_{slugify(sc['title'])}"
            secs = make_one(ev, sc, speaker, locate, folder, with_media=not args.geen_beelden,
                            allow_sa=args.ook_cc_by_sa)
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
