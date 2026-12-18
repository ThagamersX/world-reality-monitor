r"""Flight watch test with made-up aircraft (no internet). Use: python tests\flights_test.py ."""
import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

APP = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP.parent / "tools"))
import wrm_flights, wrm_events, wrm_sources  # noqa: E402
import build_site  # noqa: E402

wrm_flights.SECONDS_BETWEEN_REQUESTS = 0
SOURCE = next(s for s in json.loads((APP / "sources.json").read_text(encoding="utf-8"))["sources"]
              if s["type"] == "flight_watch")
start = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=40)

# Each scan: the aircraft the (fake) ADS-B service reports.
IL76 = {"hex": "154a2b", "flight": "RFF7721 ", "r": "RA-78830", "t": "IL76", "dbFlags": 1}
Y20 = {"hex": "781f00", "flight": "CHN201", "r": "", "t": "Y20", "dbFlags": 1}
AIRLINER = {"hex": "780a11", "flight": "CCA931", "r": "B-1234", "t": "B789"}
MAHAN = {"hex": "730123", "flight": "IRM081", "r": "EP-MMA", "t": "A343"}
RC135 = {"hex": "ae01ce", "flight": "JAKE11", "r": "62-4134", "t": "R135", "dbFlags": 1}
SCANS = [
    [dict(IL76, lat=39.5, lon=50.0, alt_baro=31000, gs=430, track=170),            # over the Caspian: outside Iran
     dict(AIRLINER, lat=36.5, lon=55.0, alt_baro=37000, gs=480, track=280),         # normal overflight
     dict(MAHAN, lat=35.0, lon=52.0, alt_baro=12000, gs=300, track=90),             # Iranian airline at home
     dict(RC135, lat=26.5, lon=52.0, alt_baro=30000, gs=400, track=90)],            # US jet over the Gulf, outside Iran
    [dict(IL76, lat=37.0, lon=50.5, alt_baro=24000, gs=410, track=160),             # now inside Iran
     dict(Y20, lat=36.0, lon=60.5, alt_baro=33000, gs=450, track=260)],
    [dict(IL76, lat=35.42, lon=51.16, alt_baro="ground", gs=12, track=120),         # landed at Imam Khomeini
     dict(Y20, lat=35.0, lon=56.0, alt_baro=33000, gs=450, track=260)],
]

fails = 0


def check(cond, msg):
    global fails
    print(("OK   " if cond else "FAIL ") + msg)
    fails += 0 if cond else 1


# The borders: Tehran is in Iran, Baghdad and the Caspian Sea are not.
rings = json.loads((APP / "flight_zones.json").read_text(encoding="utf-8"))["zones"]["IRN"]["rings"]
check(wrm_flights.in_zone(35.7, 51.4, rings), "Tehran lies inside the Iran border")
check(not wrm_flights.in_zone(33.3, 44.4, rings), "Baghdad lies outside")
check(not wrm_flights.in_zone(39.5, 50.0, rings), "the Caspian Sea point lies outside")
check(wrm_flights.registration_country("154a2b")[0] == "RU", "transponder 154A2B is Russian-registered")

# The query circles cover every watched country completely.
borders = json.loads((APP / "flight_zones.json").read_text(encoding="utf-8"))["zones"]
for zone in SOURCE["zones"]:
    outside = [(x, y) for ring in borders[zone["code"]]["rings"] for x, y in ring
               if not any(wrm_flights.km(y, x, q[0], q[1]) <= q[2] * 1.852 for q in zone["query_points"])]
    check(not outside, f"{zone['name']}: the whole border lies inside the query circles ({len(outside)} points outside)")

with tempfile.TemporaryDirectory() as tmp:
    state_path = Path(tmp) / "flights.json"
    leads = []
    for n, scan in enumerate(SCANS):
        now = wrm_sources.to_iso(start + timedelta(minutes=10 * n))
        fetch = lambda lat, lon, nm, scan=scan: [dict(a) for a in scan]
        leads = wrm_flights.read_flight_watch(SOURCE, now, fetch=fetch, state_path=state_path)
    by_hex = {l["flight"]["hex"]: l for l in leads}
    for l in leads:
        print("     lead:", l["title"])
    check("154a2b" in by_hex, "the Russian Il-76 is reported")
    il = by_hex.get("154a2b", {}).get("flight", {})
    check(il.get("phase") == "landed" and il.get("airport") == "Tehran Imam Khomeini", f"it landed at Imam Khomeini ({il.get('phase_text')})")
    check(il.get("entered") is True, "it is seen flying in from outside")
    check("SPECULATION" in il.get("speculation", {}).get("label", ""), "the explanation is labelled as speculation")
    check("blockade" in il.get("speculation", {}).get("text", ""), "the speculation mentions the blockade context")
    check("781f00" in by_hex, "the Chinese military Y-20 is reported")
    check(by_hex.get("781f00", {}).get("flight", {}).get("min_alt", 0) >= 25000
          and "cruising" in by_hex.get("781f00", {}).get("flight", {}).get("speculation", {}).get("text", ""),
          "the Y-20 at cruising height is described as probably passing through")
    check("780a11" not in by_hex, "an ordinary Chinese airliner at cruise height is ignored")
    check("730123" not in by_hex, "an Iranian airline inside Iran is ignored")
    check("ae01ce" not in by_hex, "a US jet outside Iranian airspace is ignored")

    # One event per flight, never merged with a news headline about the same thing.
    news = wrm_sources.make_lead({"name": "BBC", "publisher": "BBC", "reliability_tier": "B"},
                                 "Russian Il-76 cargo plane lands in Tehran amid blockade", "https://bbc.example/1",
                                 start, wrm_sources.to_iso(start))
    events = wrm_events.group_events(leads + [news])
    check(len(events) == len(leads) + 1, "each flight is its own event, separate from the news headline")
    ev = next(e for e in events if e.get("flight", {}).get("hex") == "154a2b")
    check(ev["verification_status"].startswith("VLUCHTDATA") and ev["publication_level"] == 3,
          "flight events get status 'flight data' and level 3 (needs approval)")
    slim = build_site.slim(ev, 0, datetime.now(timezone.utc))
    check(slim["categories"][0] == "flights" and slim["status"] == "flight", "dashboard: category Flight watch, status Flight data")
    check(slim["loc"] and slim["loc"]["exact"], "dashboard: the plane is on the map at its last position")
    check(len(slim["flight"]["path"]) == 3, "dashboard: the track has 3 points")
    check("SPECULATION" not in slim["summary"], "the 'What we know' summary holds only facts")
    print("     summary:", slim["summary"])
    check(not build_site.is_public_safe(slim), "flight events never appear on a public version")

    # Stays on the dashboard after the plane has gone quiet.
    later = wrm_sources.to_iso(start + timedelta(hours=3))
    leads = wrm_flights.read_flight_watch(SOURCE, later, fetch=lambda *a: [], state_path=state_path)
    check(any(l["flight"]["hex"] == "154a2b" for l in leads), "the visit is still listed 3 hours later")

    # All ADS-B services down: the scan reports a failure instead of silently showing nothing.
    def down(*a):
        raise OSError("down")
    try:
        wrm_flights.read_flight_watch(SOURCE, later, fetch=down, state_path=state_path)
        check(False, "a total outage raises an error")
    except OSError:
        check(True, "a total outage raises an error")

# --- Kaliningrad: a NATO spy plane circling nearby for days, next to news about Russian troop moves ---
RJ = {"hex": "ae01ce", "flight": "JAKE11", "r": "62-4134", "t": "R135", "dbFlags": 1, "ownOp": "United States Air Force"}
RU_IL76 = {"hex": "151d2e", "flight": "RFF3401", "r": "RA-78817", "t": "IL76", "dbFlags": 1}
RYANAIR = {"hex": "4ca123", "flight": "RYR12", "r": "EI-ABC", "t": "B738"}
route = [(55.40, 18.60, 90), (55.55, 19.10, 0), (55.70, 18.90, 270), (55.50, 18.50, 180), (55.40, 18.70, 90),
         (55.60, 19.10, 0), (55.70, 18.80, 270), (55.45, 18.55, 180)]
with tempfile.TemporaryDirectory() as tmp:
    state_path = Path(tmp) / "flights.json"
    day0 = start - timedelta(days=2)
    # It was here two days ago as well.
    state_path.write_text(json.dumps({"visits": {}, "history": {"ae01ce-KGD": [wrm_sources.to_iso(day0)]}}))
    leads = []
    for n, (lat, lon, trk) in enumerate(route):
        scan = [dict(RJ, lat=lat, lon=lon, alt_baro=29000, gs=320, track=trk),
                dict(RYANAIR, lat=55.0, lon=21.0, alt_baro=37000, gs=450, track=60)]
        if n == 1:
            scan.append(dict(RU_IL76, lat=55.3, lon=21.5, alt_baro=9000, gs=330, track=230))
        if n == 2:
            scan.append(dict(RU_IL76, lat=54.77, lon=20.40, alt_baro="ground", gs=8, track=230))
        now = wrm_sources.to_iso(start + timedelta(minutes=20 * n))
        leads = wrm_flights.read_flight_watch(SOURCE, now, fetch=lambda lat, lon, nm, scan=scan: [dict(a) for a in scan],
                                              state_path=state_path)
    kgd = {l["flight"]["hex"]: l for l in leads if l["flight"]["zone_code"] == "KGD"}
    for l in kgd.values():
        print("     lead:", l["title"])
    rj = kgd.get("ae01ce", {}).get("flight", {})
    check(rj.get("phase") == "patrol" and "circled near Kaliningrad" in rj.get("phase_text", ""),
          f"the RC-135 is seen circling near Kaliningrad ({rj.get('phase_text')})")
    check(rj.get("days_7d") == 2, "it counts 2 days near Kaliningrad in the last 7 days")
    check("keep an eye on Russian military activity" in rj.get("speculation", {}).get("text", ""),
          "the speculation says it probably watches Russian military activity")
    check("routine" in " ".join(rj.get("speculation", {}).get("other_explanations", [])), "and that it may be a routine patrol")
    ru = kgd.get("151d2e", {}).get("flight", {})
    check(ru.get("airport") == "Chkalovsk air base", f"the Russian military Il-76 landed at Chkalovsk ({ru.get('phase_text')})")
    check("4ca123" not in kgd, "an airliner near Kaliningrad is ignored")
    news = wrm_sources.make_lead({"name": "Reuters", "publisher": "Reuters", "reliability_tier": "B"},
                                 "Russia moves troops and military equipment to Kaliningrad", "https://reuters.example/k",
                                 start, wrm_sources.to_iso(start))
    other = wrm_sources.make_lead({"name": "BBC", "publisher": "BBC", "reliability_tier": "B"},
                                  "Floods hit northern Italy", "https://bbc.example/f", start, wrm_sources.to_iso(start))
    events = wrm_events.group_events(list(kgd.values()) + [news, other])
    wrm_flights.link_news(events)
    ev = next(e for e in events if e.get("flight", {}).get("hex") == "ae01ce")
    rel = ev["flight"].get("related_news", [])
    check(len(rel) == 1 and "Kaliningrad" in rel[0]["title"], "the troop-move news is linked to the spy plane, the flood news is not")
    slim = build_site.slim(ev, 0, datetime.now(timezone.utc))
    check(slim["flight"]["related_news"] and slim["flight"]["days_7d"] == 2, "dashboard gets the news link and the day count")

print()
print("ALLES OK" if not fails else f"{fails} TEST(S) MISLUKT")
sys.exit(1 if fails else 0)
