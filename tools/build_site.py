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
from pathlib import Path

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
    for text in [event["headline"]] + [l.get("title", "") for l in event["leads"]]:
        m = GAZ_RE.search(text or "")
        if m:
            lat, lon, label, kind = GAZ[m.group(1).lower()]
            return {"lat": lat, "lon": lon, "exact": False, "label": label, "kind": kind}
    return None


def slim(event: dict, idx: int) -> dict:
    leads = [{k: l.get(k) for k in LEAD_FIELDS if l.get(k) not in (None, "")} for l in event["leads"]]
    return {
        "id": f"e{idx}",
        "headline": event["headline"],
        "flash": event.get("flash_text") or "",
        "topic": event.get("topic"),
        "status": event.get("verification_status"),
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
        "loc": locate(event),
        "leads": leads[:25],
        "ai": slim_ai(event.get("ai")),
    }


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


def is_public_safe(e: dict) -> bool:
    if e["level"] == 3 or e["sensitive"] or e["disputed"]:
        return False
    s = e["status"] or ""
    return s.startswith(("BEVESTIGD", "OFFICI", "MEERDERE"))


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
    slimmed = [slim(e, i) for i, e in enumerate(events)]

    if os.environ.get("WRM_LOCAL_SITE") == "1":
        # Dashboard for the founder's own PC (served on 127.0.0.1 only): everything, no password.
        data = {"scanned_at": report["scanned_at"], "mode": "local", "hidden": 0,
                "sources": report["sources"], "events": slimmed}
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(site_dir, dest)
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
            "sources": report["sources"], "events": slimmed}

    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(site_dir, dest)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    if mode == "password":
        (dest / "data.enc.json").write_text(json.dumps(encrypt(payload, password)), encoding="utf-8")
    else:
        (dest / "data.json").write_bytes(payload)
    located = sum(1 for e in slimmed if e["loc"])
    print(f"[SITE] mode={mode}: {len(slimmed)} events ({located} on the map), {hidden} hidden")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
