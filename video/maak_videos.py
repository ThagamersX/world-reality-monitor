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
import shutil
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
        "hashtags": ["#GlobeWatchNow", "#news", "#worldnews"],
    }


def build_script(ev: dict, translator=None, analyst=None) -> dict:
    """What the voice says (in English), and the texts to post."""
    srcs = sources_of(ev)
    strong = [s["name"] for s in srcs if s["tier"] in ("A", "B")][:3]
    art = (ev.get("ai") or {}).get("article")
    sc = None
    if art and art.get("videoscript"):
        en = english.english_package(art, translator)
        if en:
            en = english.rebrand(en)
            sc = {"kind": "ai", "title": tidy(en["title"]), "lines": [tidy(l) for l in en["voice_over"]],
                  "youtube_title": tidy(en.get("youtube_title") or en["title"]),
                  "description": tidy(en.get("youtube_description", "")), "tiktok": tidy(en.get("tiktok_text", "")),
                  "hashtags": tidy_hashtags(en.get("hashtags") or ["#news"])}
        else:
            print("[INFO] Engelse sjabloontekst gebruikt in plaats van de AI-tekst.")
    sc = sc or template_script(ev, srcs, strong)
    add_analysis(sc, analyst)
    sc["sources"] = srcs
    sc["source_names"] = ", ".join(strong or [s["name"] for s in srcs[:3]])
    return sc


def add_analysis(sc: dict, analyst=None) -> None:
    """Adds 1-2 clearly marked analysis sentences (what this could mean) just before the closing line.
    The voice says "Our analysis, not confirmed" and the captions get an ANALYSIS tag."""
    lines = sc["lines"]
    cta = 1 if lines and "follow globe watch now" in lines[-1].lower() else 0
    facts = lines[:len(lines) - cta]
    extra = english.clean_analysis((analyst or english.analysis_lines)(sc["title"], facts))
    sc["analysis"] = []
    if not extra:
        return
    extra = [tidy(x) for x in extra]
    extra[0] = english.ANALYSIS_LEAD + extra[0]
    at = len(facts)
    sc["lines"] = facts + extra + lines[len(facts):]
    sc["analysis"] = list(range(at, at + len(extra)))


EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
HYPE = re.compile(r"^\s*(breaking( news)?|urgent|just in|shocking|alert)\s*[:!\-–|]+\s*", re.I)


def tidy(text: str) -> str:
    """Makes AI texts read like a person wrote them: no emoji, no 'BREAKING:' shouting, no title in all caps,
    no double spaces."""
    t = EMOJI.sub("", text or "")
    t = HYPE.sub("", t)
    if len(t) > 20 and t.isupper():                                       # WHOLE TITLE IN CAPS
        t = t.capitalize()
    t = re.sub(r"!{2,}", "!", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    return t.strip()


def tidy_hashtags(tags: list[str], limit: int = 4) -> list[str]:
    out, seen = ["#GlobeWatchNow"], {"globewatchnow"}
    for h in tags:
        h = "#" + re.sub(r"[^\w]", "", h.lstrip("#"))
        if len(h) > 1 and h[1:].lower() not in seen:
            seen.add(h[1:].lower())
            out.append(h)
    return out[:limit]


def description_text(sc: dict, media: list[dict]) -> str:
    src = "\n".join(f"{s['name']}: {s['url']}" for s in sc["sources"])
    pics = "\n".join(f"{m['credit']}: {m['page']}" for m in media)
    out = sc["description"].strip()
    if sc.get("analysis"):
        out += "\n\nPart of this video is our own analysis (marked ANALYSIS on screen). It is not confirmed fact."
    out += f"\n\nSources:\n{src}"
    if pics:
        out += f"\n\nImages:\n{pics}"
    return out + "\n\n" + " ".join(sc["hashtags"] + ["#Shorts"])


def posting_text(ev: dict, sc: dict, media: list[dict]) -> str:
    warn = ("\n!!! NIVEAU 3 - GEVOELIG: alleen posten als je de bronnen zelf gelezen hebt en zeker bent. !!!\n"
            if ev.get("publication_level") == 3 else "")
    return f"""GLOBE WATCH NOW (@globewatchnow) - TEKST OM TE POSTEN
{warn}
Status van het nieuws: {ev.get('verification_status', '?')} (score {ev.get('corroboration_score', '?')}/100)

===== YOUTUBE SHORTS =====
Title:
{sc['youtube_title'][:95]}

Description:
{description_text(sc, media)}

===== TIKTOK =====
{sc['tiktok']} {' '.join(sc['hashtags'])}

(Zet de bronnen en fotocredits in de eerste reactie: plak daarvoor het stuk "Sources" en "Images" hierboven.)

===== VOOR JE UPLOADT (controlelijst) =====
[ ] Video helemaal bekeken en beluisterd (uitspraak van namen ok?)
[ ] Minstens 1 bron hierboven zelf geopend en gelezen
[ ] Niets in de video dat niet in de bronnen staat
[ ] Beelden passen bij het nieuws en tonen niets kwetsends ("File photo" = archiefbeeld)
[ ] Beelden uit de bronnen (Telegram, Bluesky, nieuwssites): zijn ze echt van DIT nieuws, niet oud of van
    elders? Geen doden of gewonden in beeld? De naam van de maker staat in beeld en in de beschrijving.
[ ] Analyse-zinnen (geel ANALYSIS-label): klinkt het als een mogelijkheid en niet als een feit? Niemand
    beschuldigd? Twijfel je, maak de video dan opnieuw zonder analyse (zet WRM_ANALYSE=0).
[ ] Beelden van X: past de post echt bij dit nieuws (X-video's worden vaak hergebruikt van oudere gebeurtenissen)?
[ ] Fotocredits staan in de beschrijving (verplicht bij CC BY)
[ ] Computerstem gebruikt? Vul dan eerlijk het AI-label in (YouTube: "Altered or synthetic content",
    TikTok: "AI-generated content"). Met je eigen stem is dat meestal niet nodig.
"""


def load_made() -> dict:
    try:
        return json.loads(MADE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


TOPIC_KICKER = {"conflict_security": "CONFLICT", "geopolitics": "WORLD", "disasters": "DISASTER", "politics": "POLITICS",
                "economy": "ECONOMY", "international_institutions": "WORLD", "humanitarian": "HUMANITARIAN",
                "general_news": "WORLD"}
MUSIC_DIR = HERE / "muziek"


def kicker_for(ev: dict, loc: dict | None) -> str:
    """Small label above the headline, e.g. 'EARTHQUAKE · TURKEY'."""
    what, _ = media_mod.what_and_place(ev, loc)
    what = what.upper() if what else TOPIC_KICKER.get(ev.get("topic", ""), "WORLD")
    where = ""
    if loc and loc.get("label"):
        where = loc["label"].split(",")[-1].strip().upper()
    return f"{what}  ·  {where}" if where else what


def pick_music() -> Path | None:
    """Optional: put royalty-free music (e.g. from the YouTube Audio Library) in the map 'muziek'."""
    if not MUSIC_DIR.is_dir():
        return None
    tracks = sorted(p for p in MUSIC_DIR.iterdir() if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg"))
    if not tracks:
        return None
    import random
    return random.choice(tracks)


def captions_for(lines: list[str], spans: list[tuple[float, float]], analysis=()) -> list[tuple]:
    """(start, end, text, is_last_sentence, is_analysis) per caption."""
    caps = []
    analysis = set(analysis or ())
    for idx, ((start, end), line) in enumerate(zip(spans, lines)):
        if idx in analysis and line.startswith(english.ANALYSIS_LEAD):
            line = line[len(english.ANALYSIS_LEAD):]          # the on-screen tag already says it
        pieces = render.split_caption(tts.clean_for_speech(line))
        total = sum(len(x) for x in pieces) or 1
        t = start
        for piece in pieces:
            dur = (end - start) * len(piece) / total
            caps.append((t, t + dur + (0.25 if piece is pieces[-1] else 0), piece, idx == len(lines) - 1, idx in analysis))
            t += dur
    return caps


def render_job(job: dict, audio: Path, spans: list[tuple[float, float]], folder: Path) -> float:
    """Draws the video for a prepared job with a finished voice track."""
    duration = tts.wav_seconds(audio)
    media = [m for m in job["media"] if Path(m["path"]).exists()]
    spec = dict(job["spec"], duration=duration, scenes=render.plan_scenes(spans, media, duration))
    music = Path(job["music"]) if job.get("music") else None
    tmp_out = folder / "video_nieuw.mp4"
    render.render(spec, audio, captions_for(job["lines"], spans, job.get("analysis")), tmp_out, thumb=folder / "voorbeeld.jpg", music=music)
    tmp_out.replace(folder / "video.mp4")
    return duration


def save_voice(folder: Path, job: dict, audio: Path, spans) -> None:
    """Keeps the voice track and its timing, so the video can be redrawn later (e.g. with an extra clip)."""
    if audio.resolve() != (folder / audio.name).resolve():
        shutil.copyfile(audio, folder / "stem.wav")
        audio = folder / "stem.wav"
    job["audio"] = audio.name
    job["spans"] = [list(s) for s in spans]
    (folder / "render.json").write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")


def rerender_with_link(folder: Path, url: str) -> list[dict]:
    """Puts footage from a pasted link (X, Telegram, Bluesky) first in the video and redraws it.
    Returns the new media items (empty = nothing usable found, the video stays as it was)."""
    job = json.loads((folder / "render.json").read_text(encoding="utf-8"))
    if not job.get("spans") or not (folder / job.get("audio", "stem.wav")).exists():
        raise RuntimeError("Deze video is gemaakt met een oudere versie; maak hem opnieuw (MAAK_VIDEOS.bat --opnieuw).")
    new = media_mod.media_from_url(url)
    if not new:
        return []
    known = {m.get("page") for m in job["media"]}
    new = [m for m in new if m.get("page") not in known]
    if not new:
        return []
    job["media"] = new + job["media"]
    (folder / "render.json").write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    render_job(job, folder / job["audio"], [tuple(s) for s in job["spans"]], folder)
    info = json.loads((folder / "info.json").read_text(encoding="utf-8"))
    info["media"] = [{k: m.get(k, "") for k in ("kind", "label", "title", "page", "credit", "license")}
                     for m in job["media"]]
    (folder / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return new


def rerender_with_recording(folder: Path, recording: Path) -> float:
    """Your own voice instead of the computer voice: same pictures and captions, new audio."""
    job = json.loads((folder / "render.json").read_text(encoding="utf-8"))
    ff = render.ffmpeg_exe()
    wav = folder / "eigen_stem.wav"
    lead, tail = 0.35, 2.0
    total = tts.prepare_recording(recording, wav, ff, lead_in_s=lead, tail_s=tail)
    speech_end = total - tail
    spans = tts.align_lines(job["lines"], tts.speech_pauses(wav, ff), lead, speech_end)
    duration = render_job(job, wav, spans, folder)
    save_voice(folder, job, wav, spans)
    info = json.loads((folder / "info.json").read_text(encoding="utf-8"))
    info.update(voice="eigen stem", seconds=round(duration, 1))
    (folder / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return duration


def make_one(ev: dict, sc: dict, speaker: tts.Speaker, locate, folder: Path, with_media: bool = True,
             allow_sa: bool = False) -> float:
    folder.mkdir(parents=True, exist_ok=True)
    loc = locate(ev)
    media = media_mod.find_media(ev, loc, allow_sa=allow_sa) if with_media else []
    if with_media:
        n_ev = sum(1 for m in media if m.get("label") == "event")
        print(f"       {n_ev} beeld(en) van de gebeurtenis zelf, {len(media) - n_ev} archiefbeeld(en) gevonden")
    place = None
    if loc:
        place = loc.get("label") or ""
        if not loc.get("exact"):
            place = f"{place} (approx.)"
    job = {
        "lines": sc["lines"],
        "analysis": sc.get("analysis", []),
        "spec": {"title": sc["title"], "kicker": kicker_for(ev, loc), "status": ev.get("verification_status", ""),
                 "level": ev.get("publication_level"), "sources": "Sources: " + sc["source_names"],
                 "place_label": place, "loc": loc},
        "media": media,
        "music": str(pick_music() or ""),
    }
    (folder / "render.json").write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        parts = []
        for i, line in enumerate(sc["lines"]):
            p = tmp / f"line_{i}.wav"
            speaker.speak(line, p)
            parts.append(p)
        audio = tmp / "voice.wav"
        spans = tts.join_wavs(parts, audio, sc["lines"])
        duration = render_job(job, audio, spans, folder)
        save_voice(folder, job, audio, spans)
    (folder / "TE_POSTEN.txt").write_text(posting_text(ev, sc, media), encoding="utf-8")
    info = {
        "key": event_key(ev), "status": "te_keuren", "made_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "title": sc["title"], "kind": sc["kind"], "seconds": round(duration, 1), "voice": speaker.voice_name,
        "verification_status": ev.get("verification_status"), "level": ev.get("publication_level"),
        "score": ev.get("corroboration_score"), "lines": sc["lines"], "sources": sc["sources"],
        "youtube_title": sc["youtube_title"], "description": description_text(sc, media), "tiktok": sc["tiktok"],
        "hashtags": sc["hashtags"],
        "media": [{k: m.get(k, "") for k in ("kind", "label", "title", "page", "credit", "license")} for m in media],
        "not_used_photos": media_mod.copyrighted_source_photos(ev),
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
