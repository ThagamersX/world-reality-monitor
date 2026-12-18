#!/usr/bin/env python3
"""Turns the scanner output into the data file the dashboard reads.

Usage:  python tools/build_site.py <scanner_output_dir> <site_dir> <out_dir>

Modes (environment variable WRM_SITE_PASSWORD):
  set      -> all events, encrypted with that password (data.enc.json).
              Visitors need the password to see anything.
  not set  -> refuses, unless WRM_PUBLIC_SAFE=1: then only "safe" events in plain text (data.json): not sensitive,
              not disputed, and confirmed by an official source or 2+
              independent origins. Unconfirmed signals are left out.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import clarify  # noqa: E402

HERE = Path(__file__).resolve().parent
GAZ = json.loads((HERE / "gazetteer.json").read_text(encoding="utf-8"))
# Longest names first so "Papua New Guinea" wins over "Guinea".
GAZ_NAMES = sorted(GAZ, key=len, reverse=True)
GAZ_RE = re.compile(r"(?<![\w-])(" + "|".join(re.escape(n) for n in GAZ_NAMES) + r")(?![\w-])", re.I)

LEAD_FIELDS = ("title", "url", "publisher", "reliability_tier", "source_name", "published_date",
               "first_seen_by_wrm", "magnitude", "place")


def locate(event: dict) -> dict | None:
    """Exact coordinates from measured data (earthquakes, NASA), else a rough guess from the headline."""
    for l in event["leads"]:
        if l.get("lat") is not None and l.get("lon") is not None:
            try:
                return {"lat": float(l["lat"]), "lon": float(l["lon"]), "exact": True,
                        "label": l.get("place") or f"{float(l['lat']):.2f}, {float(l['lon']):.2f}"}
            except (TypeError, ValueError):
                pass
    # Prefer a city over a country ("Russian strike hits Kharkiv" -> Kharkiv), headline first.
    for text in [event["headline"]] + [l.get("title", "") for l in event["leads"]]:
        hits = [GAZ[m.group(1).lower()] for m in GAZ_RE.finditer(text or "")]
        if hits:
            lat, lon, label, kind = next((h for h in hits if h[3] == "city"), hits[0])
            return {"lat": lat, "lon": lon, "exact": False, "label": label, "kind": kind}
    return None


def slim(event: dict, idx: int, now: datetime) -> dict:
    leads = [{k: l.get(k) for k in LEAD_FIELDS if l.get(k) not in (None, "")} for l in event["leads"]]
    pubs = sorted({l.get("publisher") or "" for l in event["leads"]} | {o["name"] for o in event.get("origins", {}).values()}, key=len, reverse=True)
    title = clarify.clean_title(event["headline"], pubs)
    for l in leads:
        l["title"] = clarify.clean_title(l.get("title", ""), pubs) or l.get("title", "")
    loc = locate(event)
    cats = clarify.categorize(event)
    skey, slabel, sexpl = clarify.status_info(event.get("verification_status", ""))
    return {
        "id": f"e{idx}",
        "title": title,
        "flash": event.get("flash_text") or "",
        "original_headline": event["headline"],
        "categories": cats,
        "status": skey,
        "status_label": slabel,
        "status_explain": sexpl,
        "summary": clarify.summarize(event, title, cats, loc, now),
        "unclear": clarify.is_unclear(event, title, cats, loc),
        "score": event.get("corroboration_score"),
        "level": event.get("publication_level"),
        "origins": event.get("independent_origins"),
        "origin_names": [o["name"] for o in event.get("origins", {}).values()],
        "first_seen": event.get("first_seen"),
        "last_seen": event.get("last_seen"),
        "first_source": event.get("first_source"),
        "lead_minutes": event.get("first_source_lead_minutes"),
        "sensitive": event.get("sensitive_words") or [],
        "disputed": event.get("disputed_words") or [],
        "auto_official": event.get("official_data_is_automatic"),
        "is_new": event.get("is_new", False),
        "loc": loc,
        "leads": leads[:25],
        "ai": slim_ai(event.get("ai")),
        # Photo and video LINKS from the sources (never copied). See scanner/wrm_media.py.
        "media": _https(event.get("media"), "image", "link"),
        "videos": [v for v in (_https(v, "url") for v in event.get("videos") or []) if v][:4],
        "scene_post": _https(event.get("scene_post"), "url"),
        "flight": slim_flight(event),
    }


FLIGHT_FIELDS = ("hex", "callsign", "reg", "type", "type_name", "kind", "operator", "reg_country", "military",
                 "zone", "phase", "phase_text", "airport", "first_seen", "first_inside", "last_seen", "min_alt",
                 "last_position", "path", "reasons", "interest", "visits_30d", "context", "coverage_note",
                 "speculation", "track_url", "data_credit", "recon", "hours_in_area", "days_7d", "related_news")


def slim_flight(event: dict) -> dict | None:
    """Flight watch details (scanner/wrm_flights.py). None for ordinary news events."""
    fl = next((l["flight"] for l in event["leads"] if l.get("flight")), None)
    if not fl:
        return None
    out = {k: fl.get(k) for k in FLIGHT_FIELDS if fl.get(k) not in (None, "", [])}
    if not str(out.get("track_url", "")).startswith("https://"):
        out.pop("track_url", None)
    out["related_news"] = [n for n in out.get("related_news", []) if str(n.get("url", "")).startswith("http")]
    return out


def _https(d: dict | None, *keys: str) -> dict | None:
    """Keep a media entry only when its links are plain https web links."""
    if not d or not all(str(d.get(k, "")).startswith("https://") for k in keys[:1]):
        return None
    out = {k: v for k, v in d.items() if v not in (None, "")}
    for k in keys[1:]:
        if not str(out.get(k, "")).startswith("https://"):
            out.pop(k, None)
    return out


AI_FIELDS = ("checked_at", "model", "oordeel", "zekerheid", "samenvatting", "claims", "kopie_van_persbureau",
             "gevoelig", "gevoelig_reden", "nog_te_controleren", "waarschuwingen", "bronnen")
ARTICLE_FIELDS = ("model", "titel", "intro", "artikel", "nog_niet_bekend", "videoscript", "youtube_titel",
                  "youtube_beschrijving", "tiktok_tekst", "hashtags")


def slim_ai(ai: dict | None) -> dict | None:
    """AI verification + AI draft (see scanner/wrm_ai.py). None when the event was not checked."""
    if not ai:
        return None
    out = {k: ai.get(k) for k in AI_FIELDS if ai.get(k) not in (None, "", [])}
    art = ai.get("article")
    if art:
        out["article"] = {k: art.get(k) for k in ARTICLE_FIELDS if art.get(k) not in (None, "", [])}
    return out


def bust_cache(dest: Path) -> None:
    """Adds ?v=<content hash> to the scripts and styles in index.html, so a browser always loads
    the new version after an update instead of an old copy from its cache."""
    import hashlib
    index = dest / "index.html"
    page = index.read_text(encoding="utf-8")

    def stamp(m: re.Match) -> str:
        f = dest / m.group(2)
        if not f.is_file():
            return m.group(0)
        return f'{m.group(1)}{m.group(2)}?v={hashlib.sha256(f.read_bytes()).hexdigest()[:10]}"'
    index.write_text(re.sub(r'((?:src|href)=")((?!https?:|//)[\w./-]+\.(?:js|css))"', stamp, page), encoding="utf-8")


def is_public_safe(e: dict) -> bool:
    if e["level"] == 3 or e["sensitive"] or e["disputed"] or e["unclear"]:
        return False
    return e["status"] in ("confirmed", "official", "multiple")


def encrypt(payload: bytes, password: str) -> dict:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt, iv, iters = os.urandom(16), os.urandom(12), 250_000
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iters).derive(password.encode())
    ct = AESGCM(key).encrypt(iv, payload, None)
    b64 = lambda b: base64.b64encode(b).decode()
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": iters, "salt": b64(salt), "iv": b64(iv), "ct": b64(ct)}


def main() -> int:
    out_dir, site_dir, dest = (Path(a) for a in sys.argv[1:4])
    events = json.loads((out_dir / "LAATSTE_events.json").read_text(encoding="utf-8"))
    report = json.loads((out_dir / "LAATSTE_bronnen.json").read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    slimmed = [slim(e, i, now) for i, e in enumerate(events)]

    if os.environ.get("WRM_LOCAL_SITE") == "1":
        # Dashboard for the founder's own PC (served on 127.0.0.1 only): everything, no password.
        data = {"scanned_at": report["scanned_at"], "mode": "local", "hidden": 0,
                "categories": {k: v[0] for k, v in clarify.CATEGORIES.items()} | {"other": "Other"},
                "sources": report["sources"], "events": slimmed}
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(site_dir, dest)
        bust_cache(dest)
        (dest / "data.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"[SITE] lokaal dashboard: {len(slimmed)} gebeurtenissen -> {dest}")
        return 0

    password = os.environ.get("WRM_SITE_PASSWORD", "").strip()
    if not password and os.environ.get("WRM_PUBLIC_SAFE") != "1":
        print("[SITE] No WRM_SITE_PASSWORD and WRM_PUBLIC_SAFE is not 1: refusing to build a public site.")
        return 1
    mode = "password" if password else "public-safe"
    if mode == "public-safe":
        hidden = len(slimmed)
        slimmed = [e for e in slimmed if is_public_safe(e)]
        for e in slimmed:  # AI drafts are internal: never on a public site
            if e.get("ai"):
                e["ai"].pop("article", None)
        hidden -= len(slimmed)
    else:
        hidden = 0
    data = {"scanned_at": report["scanned_at"], "mode": mode, "hidden": hidden,
            "categories": {k: v[0] for k, v in clarify.CATEGORIES.items()} | {"other": "Other"},
            "sources": report["sources"], "events": slimmed}

    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(site_dir, dest)
    bust_cache(dest)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    if mode == "password":
        (dest / "data.enc.json").write_text(json.dumps(encrypt(payload, password)), encoding="utf-8")
    else:
        (dest / "data.json").write_bytes(payload)
    located = sum(1 for e in slimmed if e["loc"])
    unclear = sum(1 for e in slimmed if e["unclear"])
    print(f"[SITE] mode={mode}: {len(slimmed)} events ({located} on the map, {unclear} unclear), {hidden} hidden")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
