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
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError

import wrm_ai
import wrm_drafts
import wrm_events
import wrm_flights  # noqa: F401 - registers the "flight_watch" source type
import wrm_sources
import wrm_media

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LOCAL_SITE_DIR = ROOT / "_site_local"
OUT_DIR = HERE / "output"
DRAFTS_DIR = OUT_DIR / "drafts"
STATE_FILE = HERE / "state" / "seen.json"
SOURCES_FILE = HERE / "sources.json"
STATE_KEEP_DAYS = 7
MAX_PARALLEL_SOURCES = 8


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


def _read_one(source: dict, discovered_at: str) -> tuple[list[dict], str]:
    reader = wrm_sources.READERS.get(source.get("type", ""))
    if reader is None:
        return [], "overgeslagen (onbekend type)"
    try:
        return reader(source, discovered_at), "ok"
    except wrm_sources.SourceNotConfigured as exc:
        return [], f"niet ingesteld: {exc}"
    except wrm_sources.GdeltBlocked:
        return [], "mislukt: GDELT blokkeert (HTTP 429)"
    except HTTPError as exc:
        return [], f"mislukt: HTTP {exc.code}"
    except ET.ParseError:
        return [], "mislukt: feed onleesbaar"
    except (URLError, OSError, ValueError, KeyError) as exc:
        return [], f"mislukt: geen verbinding of foute data ({type(exc).__name__})"


def scan(sources: list[dict], discovered_at: str, state: dict | None = None) -> tuple[list[dict], list[dict]]:
    """Reads all sources AT THE SAME TIME (much faster than one by one).
    Slow or strict sources (with "min_interval_minutes" in sources.json, e.g. GDELT) are only
    read again after that interval; in between, their previous results are reused."""
    state = state if state is not None else {}
    cache = state.setdefault("source_cache", {})
    now = wrm_sources.parse_date(discovered_at)
    todo, reused = [], {}
    for source in sources:
        name = source.get("name", "?")
        interval = source.get("min_interval_minutes")
        prev = cache.get(name)
        if interval and prev and now - wrm_sources.parse_date(prev["at"]) < timedelta(minutes=interval):
            reused[name] = prev
        else:
            todo.append(source)

    results: dict[str, tuple[list[dict], str]] = {}
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL_SOURCES) as pool:
        futures = {pool.submit(_read_one, s, discovered_at): s for s in todo}
        for fut in as_completed(futures):
            results[futures[fut].get("name", "?")] = fut.result()

    leads, report = [], []
    for source in sources:  # report in the order of sources.json
        name = source.get("name", "?")
        if name in reused:
            found = reused[name]["leads"]
            result = (f"ok (hergebruikt, elke {source['min_interval_minutes']} min opnieuw)" if not reused[name].get("failed")
                      else f"overgeslagen na fout, opnieuw over max. {source['min_interval_minutes']} min")
        else:
            found, result = results[name]
            if source.get("min_interval_minutes"):
                # After a failure (e.g. GDELT rate limit), wait the full interval too, keeping older results.
                ok = result == "ok"
                cache[name] = {"at": discovered_at, "failed": not ok,
                               "leads": found if ok else (cache.get(name) or {}).get("leads", [])}
        tag = "[INFO]" if result.startswith("ok") else "[WARN]"
        print(f"{tag} {name}: {len(found)} berichten ({result})")
        report.append({"name": name, "result": result, "count": len(found)})
        leads.extend(found)
    return leads, report


def run_once() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    now = datetime.now(timezone.utc)
    discovered_at = wrm_sources.to_iso(now)
    state = load_state()

    leads, report = scan(load_sources(), discovered_at, state)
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
    wrm_flights.link_news(events)
    for e in events:
        e["is_new"] = any(l["is_new"] for l in e["leads"])
    events.sort(key=lambda e: wrm_events.priority(e, now), reverse=True)
    try:
        looked = wrm_media.add_media(events, state, now)
        with_photo = sum(1 for e in events if e.get("media"))
        print(f"[INFO] Foto's: {with_photo} van {len(events)} gebeurtenissen hebben een foto van de bron ({looked} artikels opgezocht).")
    except Exception as exc:  # noqa: BLE001 - photos are a bonus, never a reason to stop
        print(f"[WARN] Foto's zoeken mislukt: {type(exc).__name__}")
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

    ok = sum(1 for r in report if r["result"].startswith("ok"))
    multi = sum(1 for e in events if e["independent_origins"] >= 2)
    print()
    print(f"[KLAAR] {ok} van {len(report)} bronnen werkten. {len(unique)} berichten -> {len(events)} gebeurtenissen "
          f"({multi} met 2+ onafhankelijke bronnen, {sum(e['is_new'] for e in events)} nieuw).")
    print(f"[KLAAR] Controlewachtrij: {queue_path}")
    print(f"[KLAAR] Concepten: {len(drafts)} in {DRAFTS_DIR}")
    print("[VEILIG] Er is niets gepubliceerd.")


def build_local_site() -> None:
    """Rebuilds the dashboard for THIS PC only (folder _site_local, no password, not published)."""
    import os
    import subprocess
    import sys
    tool = ROOT / "tools" / "build_site.py"
    if not tool.exists():
        print("[WARN] tools/build_site.py niet gevonden: lokaal dashboard overgeslagen.")
        return
    env = dict(os.environ, WRM_LOCAL_SITE="1")
    subprocess.run([sys.executable, str(tool), str(OUT_DIR), str(ROOT / "site"), str(LOCAL_SITE_DIR)], env=env, check=False)


def main() -> int:
    parser = argparse.ArgumentParser(description="World Reality Monitor 0.3")
    parser.add_argument("--loop", type=int, metavar="MINUTEN", help="herhaal elke N minuten (min. 2)")
    parser.add_argument("--site", action="store_true", help="bouw na elke ronde het lokale dashboard (_site_local)")
    args = parser.parse_args()

    def one_round():
        run_once()
        if args.site:
            build_local_site()

    if not args.loop:
        one_round()
        return 0
    minutes = max(args.loop, 2)
    print(f"[INFO] Scant elke {minutes} minuten. Stoppen: Ctrl+C.")
    try:
        while True:
            one_round()
            print(f"[INFO] Volgende ronde om {(datetime.now() + timedelta(minutes=minutes)).strftime('%H:%M')}.\n")
            time.sleep(minutes * 60)
    except KeyboardInterrupt:
        print("\n[INFO] Gestopt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
