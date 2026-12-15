#!/usr/bin/env python3
"""
World Reality Monitor - Prototype 0.3

1. Scans all sources in sources.json (news sites, official data, Bluesky, Telegram, ...)
2. Groups headlines about the same event together
3. Scores each event by how many INDEPENDENT sources report it (not a truth score)
4. Writes a review queue + draft article / video script for the strongest events

It NEVER publishes anything. A human approves every item.

Run once:            python main.py
Run every 10 min:    python main.py --loop 10      (stop with Ctrl+C)
"""
from __future__ import annotations

import argparse
import json
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError

import wrm_ai
import wrm_drafts
import wrm_events
import wrm_sources

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "output"
DRAFTS_DIR = OUT_DIR / "drafts"
STATE_FILE = HERE / "state" / "seen.json"
SOURCES_FILE = HERE / "sources.json"
STATE_KEEP_DAYS = 7


def load_sources() -> list[dict]:
    try:
        data = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"[FOUT] {SOURCES_FILE} niet gevonden. Zet sources.json naast main.py.")
        raise SystemExit(1)
    except json.JSONDecodeError as exc:
        print(f"[FOUT] Typfout in sources.json (regel {exc.lineno}): {exc.msg}")
        raise SystemExit(1)
    global KNOWN_NEWSROOMS
    KNOWN_NEWSROOMS = {wrm_events.origin_key({"publisher": n}) for n in data.get("known_newsrooms", [])}
    return [s for s in data.get("sources", []) if s.get("enabled", True)]


KNOWN_NEWSROOMS: set[str] = set()


def upgrade_known_newsrooms(leads: list[dict]) -> None:
    """Articles found via an aggregator (GDELT, Google News) from a known newsroom count as tier B."""
    for l in leads:
        if l.get("reliability_tier") == "C" and wrm_events.origin_key(l) in KNOWN_NEWSROOMS:
            l["reliability_tier"] = "B"


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {"seen_urls": {}}


def save_state(state: dict) -> None:
    cutoff = wrm_sources.to_iso(datetime.now(timezone.utc) - timedelta(days=STATE_KEEP_DAYS))
    state["seen_urls"] = {u: t for u, t in state["seen_urls"].items() if t >= cutoff}
    STATE_FILE.parent.mkdir(exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=1), encoding="utf-8")


def scan(sources: list[dict], discovered_at: str) -> tuple[list[dict], list[dict]]:
    leads, report = [], []
    for source in sources:
        name = source.get("name", "?")
        reader = wrm_sources.READERS.get(source.get("type", ""))
        print(f"[INFO] {name}")
        if reader is None:
            report.append({"name": name, "result": "overgeslagen (onbekend type)", "count": 0})
            continue
        try:
            found, result = reader(source, discovered_at), "ok"
        except wrm_sources.SourceNotConfigured as exc:
            found, result = [], f"niet ingesteld: {exc}"
        except wrm_sources.GdeltBlocked:
            found, result = [], "mislukt: GDELT blokkeert (HTTP 429)"
        except HTTPError as exc:
            found, result = [], f"mislukt: HTTP {exc.code}"
        except ET.ParseError:
            found, result = [], "mislukt: feed onleesbaar"
        except (URLError, OSError, ValueError, KeyError) as exc:
            found, result = [], f"mislukt: geen verbinding of foute data ({type(exc).__name__})"
        if result != "ok":
            print(f"[WARN]   {result}")
        print(f"[INFO]   {len(found)} berichten")
        report.append({"name": name, "result": result, "count": len(found)})
        leads.extend(found)
    return leads, report


def run_once() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    now = datetime.now(timezone.utc)
    discovered_at = wrm_sources.to_iso(now)
    state = load_state()

    leads, report = scan(load_sources(), discovered_at)
    upgrade_known_newsrooms(leads)
    unique, seen_now = [], set()
    for l in leads:
        if l["url"] in seen_now:
            continue
        seen_now.add(l["url"])
        l["first_seen_by_wrm"] = state["seen_urls"].get(l["url"], discovered_at)
        l["is_new"] = l["url"] not in state["seen_urls"]
        unique.append(l)

    events = wrm_events.group_events(unique)
    for e in events:
        e["is_new"] = any(l["is_new"] for l in e["leads"])
    events.sort(key=lambda e: wrm_events.priority(e, now), reverse=True)
    report.append(wrm_ai.run_ai(events, STATE_FILE.parent, now))

    stamp = now.strftime("%Y%m%d_%H%M%S")
    drafts = wrm_drafts.write_drafts(events, DRAFTS_DIR, stamp)
    queue_path = OUT_DIR / f"controlewachtrij_{stamp}.md"
    json_path = OUT_DIR / f"events_{stamp}.json"
    queue_path.write_text(wrm_drafts.review_queue(events, report, now.strftime("%Y-%m-%d %H:%M UTC")), encoding="utf-8")
    json_path.write_text(json.dumps(events, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT_DIR / "LAATSTE_controlewachtrij.md").write_text(queue_path.read_text(encoding="utf-8"), encoding="utf-8")
    (OUT_DIR / "LAATSTE_events.json").write_text(json_path.read_text(encoding="utf-8"), encoding="utf-8")
    (OUT_DIR / "LAATSTE_bronnen.json").write_text(json.dumps(
        {"scanned_at": discovered_at, "sources": report}, ensure_ascii=False, indent=1), encoding="utf-8")

    for l in unique:
        state["seen_urls"].setdefault(l["url"], discovered_at)
    save_state(state)

    ok = sum(1 for r in report if r["result"] == "ok")
    multi = sum(1 for e in events if e["independent_origins"] >= 2)
    print()
    print(f"[KLAAR] {ok} van {len(report)} bronnen werkten. {len(unique)} berichten -> {len(events)} gebeurtenissen "
          f"({multi} met 2+ onafhankelijke bronnen, {sum(e['is_new'] for e in events)} nieuw).")
    print(f"[KLAAR] Controlewachtrij: {queue_path}")
    print(f"[KLAAR] Concepten: {len(drafts)} in {DRAFTS_DIR}")
    print("[VEILIG] Er is niets gepubliceerd.")


def main() -> int:
    parser = argparse.ArgumentParser(description="World Reality Monitor 0.3")
    parser.add_argument("--loop", type=int, metavar="MINUTEN", help="herhaal elke N minuten (min. 5)")
    args = parser.parse_args()
    if not args.loop:
        run_once()
        return 0
    minutes = max(args.loop, 5)
    print(f"[INFO] Scant elke {minutes} minuten. Stoppen: Ctrl+C.")
    try:
        while True:
            run_once()
            print(f"[INFO] Volgende ronde om {(datetime.now() + timedelta(minutes=minutes)).strftime('%H:%M')}.\n")
            time.sleep(minutes * 60)
    except KeyboardInterrupt:
        print("\n[INFO] Gestopt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
