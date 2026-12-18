"""
WRM - flight watch: notable aircraft flying into, over or out of sanctioned countries.

What it does
- Every scan it asks a free, public ADS-B service (adsb.lol, fallback airplanes.live) which
  aircraft are around the watched countries (Iran, Venezuela, Cuba, North Korea, ...).
- It keeps the aircraft that stand out: registered in a watched country (Russia, Belarus,
  China, North Korea, Iran), flagged as military, or a heavy cargo / military transport type.
  Ordinary foreign passenger jets only count when they descend or land in the country,
  so normal overflights do not flood the dashboard.
- It remembers each aircraft's track between scans (state/flights.json) and turns every
  visit into one "lead": landed at an airport, flew in, flew out, or lost from tracking.

What it does NOT do
- It does not know what is on board, who chartered the flight or why it flew.
  The "possible explanation" on the dashboard is clearly marked as SPECULATION.
- It cannot see aircraft that switch off their transponder or fly where no volunteer
  receiver listens. Iran has few receivers, so absence of data is not absence of flights.

Data: adsb.lol (Open Database License, attribution required), airplanes.live (non-commercial).
Borders: Natural Earth (public domain), see flight_zones.json and tools/make_flight_zones.py.
"""
from __future__ import annotations

import json
import math
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError

import wrm_sources
from wrm_sources import make_lead, parse_date, to_iso

HERE = Path(__file__).resolve().parent
ZONES_FILE = HERE / "flight_zones.json"
STATE_FILE = HERE / "state" / "flights.json"

DEFAULT_PROVIDERS = [
    "https://api.adsb.lol/v2/point/{lat}/{lon}/{nm}",
    "https://api.airplanes.live/v2/point/{lat}/{lon}/{nm}",
]
TRACK_URL = "https://globe.adsb.lol/?icao={hex}&showTrace={day}"
SECONDS_BETWEEN_REQUESTS = 1.2
MAX_RADIUS_NM = 250
NEW_VISIT_AFTER_HOURS = 3       # a gap this long starts a new visit
KEEP_VISIT_HOURS = 36           # how long a visit stays on the dashboard
KEEP_HISTORY_DAYS = 30          # for "seen N times in 30 days"
LOST_AFTER_MINUTES = 30
MAX_POINTS = 120
STALE_POSITION_SECONDS = 120    # ignore positions older than this in a reply

# ICAO 24-bit address blocks (ICAO Annex 10, Vol III). The block says where an aircraft is
# REGISTERED, not who operates it or where it flies from.
ADDRESS_BLOCKS = [
    (0x100000, 0x1FFFFF, "RU", "Russia", "Russian"),
    (0x510000, 0x5103FF, "BY", "Belarus", "Belarusian"),
    (0x780000, 0x7BFFFF, "CN", "China", "Chinese"),
    (0x720000, 0x727FFF, "KP", "North Korea", "North Korean"),
    (0x730000, 0x737FFF, "IR", "Iran", "Iranian"),
    (0x778000, 0x77FFFF, "SY", "Syria", "Syrian"),
    (0x0D8000, 0x0DFFFF, "VE", "Venezuela", "Venezuelan"),
    (0x0B0000, 0x0B0FFF, "CU", "Cuba", "Cuban"),
    (0xA00000, 0xAFFFFF, "US", "United States", "US"),
]

# Aircraft types worth a look: heavy cargo, military transport, government VIP.
TYPE_INFO = {
    "IL76": ("Ilyushin Il-76", "heavy cargo / military transport"),
    "IL78": ("Ilyushin Il-78", "military tanker / transport"),
    "A124": ("Antonov An-124", "heavy cargo"),
    "A225": ("Antonov An-225", "heavy cargo"),
    "AN12": ("Antonov An-12", "cargo / military transport"),
    "AN22": ("Antonov An-22", "heavy military transport"),
    "AN26": ("Antonov An-26", "military transport"),
    "AN72": ("Antonov An-72", "military transport"),
    "AN74": ("Antonov An-74", "cargo"),
    "Y20": ("Xian Y-20", "heavy military transport"),
    "Y9": ("Shaanxi Y-9", "military transport"),
    "Y8": ("Shaanxi Y-8", "military transport"),
    "IL62": ("Ilyushin Il-62", "government / VIP"),
    "IL96": ("Ilyushin Il-96", "government / VIP"),
    "T154": ("Tupolev Tu-154", "government / VIP"),
    "T204": ("Tupolev Tu-204/214", "government / cargo"),
    "C17": ("Boeing C-17", "heavy military transport"),
    "C130": ("Lockheed C-130", "military transport"),
    "C30J": ("Lockheed C-130J", "military transport"),
    "A400": ("Airbus A400M", "military transport"),
    "B74F": ("Boeing 747 Freighter", "heavy cargo"),
    "B748": ("Boeing 747-8", "heavy cargo (often)"),
    "B744": ("Boeing 747-400", "heavy cargo (often)"),
    "B77L": ("Boeing 777F / 777-200LR", "heavy cargo (often)"),
    "MD11": ("McDonnell Douglas MD-11", "heavy cargo (often)"),
}
# Reconnaissance and surveillance aircraft ("spy planes"). Watched AROUND a zone such as Kaliningrad.
RECON_TYPES = {
    "R135": ("Boeing RC-135", "signals intelligence: listens to radar and radio"),
    "P8": ("Boeing P-8 Poseidon", "maritime patrol: watches ships and submarines"),
    "Q4": ("Northrop Grumman RQ-4 Global Hawk", "high-altitude surveillance drone"),
    "E3TF": ("Boeing E-3 Sentry (AWACS)", "airborne radar"),
    "E3CF": ("Boeing E-3 Sentry (AWACS)", "airborne radar"),
    "E737": ("Boeing E-7 Wedgetail", "airborne radar"),
    "E6": ("Boeing E-6 Mercury", "airborne command and communications"),
    "U2": ("Lockheed U-2", "high-altitude reconnaissance"),
    "Q9": ("General Atomics MQ-9 Reaper", "surveillance drone"),
    "GLEX": ("Bombardier Global (military version)", "airborne radar or signals intelligence"),  # only when military
}

# Callsign prefixes (first 3 letters) with a known meaning.
CALLSIGN_INFO = {
    "RFF": ("Russian Air Force", "military"),
    "RSD": ("Russian government flight squadron", "government / VIP"),
    "VDA": ("Volga-Dnepr (sanctioned Russian cargo airline)", "cargo"),
    "ABW": ("AirBridgeCargo (Russian)", "cargo"),
    "CAO": ("Air China Cargo", "cargo"),
    "CKK": ("China Cargo Airlines", "cargo"),
    "CSS": ("SF Airlines (Chinese cargo)", "cargo"),
    "CYZ": ("China Postal Airlines", "cargo"),
    "IRM": ("Mahan Air (sanctioned Iranian airline)", "airline"),
    "IRA": ("Iran Air", "airline"),
    "IRC": ("Iran Aseman", "airline"),
}


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------
def _in_ring(lon: float, lat: float, ring: list) -> bool:
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def in_zone(lat: float, lon: float, rings: list) -> bool:
    return any(_in_ring(lon, lat, r) for r in rings)


def in_area(lat: float, lon: float, zone: dict) -> tuple[bool, bool]:
    """(in the watched area, inside the border). For mode "around" the area also covers
    everything within near_km of the border, where spy planes fly in international airspace."""
    inside = in_zone(lat, lon, zone["rings"])
    if inside or zone.get("mode") != "around":
        return inside, inside
    near = zone.get("near_km", 150)
    return any(km(lat, lon, y, x) <= near for ring in zone["rings"] for x, y in ring), False


def km(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


# ---------------------------------------------------------------------------
# Who is this aircraft?
# ---------------------------------------------------------------------------
def registration_country(hex_code: str) -> tuple[str, str, str] | None:
    try:
        n = int(hex_code, 16)
    except (TypeError, ValueError):
        return None
    for lo, hi, cc, name, adj in ADDRESS_BLOCKS:
        if lo <= n <= hi:
            return cc, name, adj
    return None


def _alt(ac: dict):
    a = ac.get("alt_baro")
    if a == "ground":
        return "ground"
    try:
        return int(a)
    except (TypeError, ValueError):
        try:
            return int(ac.get("alt_geom"))
        except (TypeError, ValueError):
            return None


def describe(ac: dict) -> dict:
    hex_code = (ac.get("hex") or "").lower()
    callsign = (ac.get("flight") or "").strip()
    type_code = (ac.get("t") or "").upper()
    reg = registration_country(hex_code)
    tinfo = TYPE_INFO.get(type_code)
    cinfo = CALLSIGN_INFO.get(callsign[:3].upper()) if len(callsign) >= 3 and callsign[:3].isalpha() else None
    military = bool(int(ac.get("dbFlags") or 0) & 1) or (cinfo is not None and cinfo[1] == "military")
    rinfo = RECON_TYPES.get(type_code) if (type_code != "GLEX" or military) else None
    if rinfo:
        tinfo = rinfo
    return {
        "hex": hex_code,
        "callsign": callsign,
        "reg": (ac.get("r") or "").strip(),
        "type": type_code,
        "type_name": (tinfo[0] if tinfo else "") or (ac.get("desc") or "").title() or type_code,
        "kind": tinfo[1] if tinfo else (cinfo[1] if cinfo else ""),
        "operator": (ac.get("ownOp") or "").strip() or (cinfo[0] if cinfo else ""),
        "reg_cc": reg[0] if reg else "",
        "reg_country": reg[1] if reg else "",
        "reg_adj": reg[2] if reg else "",
        "military": military,
        "special_type": tinfo is not None,
        "recon": rinfo is not None,
    }


def is_candidate(info: dict, zone: dict, watch_cc: set) -> bool:
    """Worth tracking near this zone? (Being in the zone's area is checked later.)
    mode "around" (e.g. Kaliningrad): spy planes nearby, and the country's own military aircraft."""
    if zone.get("mode") == "around":
        return info["recon"] or (info["military"] and info["reg_cc"] == zone["own_cc"])
    foreign_watched = info["reg_cc"] in watch_cc and info["reg_cc"] != zone["own_cc"]
    return info["military"] or foreign_watched or (info["special_type"] and info["reg_cc"] != zone["own_cc"])


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
def load_state(path: Path = STATE_FILE) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {"visits": {}, "history": {}}


def save_state(state: dict, now: datetime, path: Path = STATE_FILE) -> None:
    keep = to_iso(now - timedelta(hours=KEEP_VISIT_HOURS))
    state["visits"] = {k: v for k, v in state["visits"].items() if v["last"] >= keep}
    hist_keep = to_iso(now - timedelta(days=KEEP_HISTORY_DAYS))
    state["history"] = {h: [t for t in ts if t >= hist_keep] for h, ts in state.get("history", {}).items()}
    state["history"] = {h: ts for h, ts in state["history"].items() if ts}
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(state, separators=(",", ":")), encoding="utf-8")


def _visit_for(state: dict, hex_code: str, zone_code: str, now: datetime) -> dict | None:
    gap = to_iso(now - timedelta(hours=NEW_VISIT_AFTER_HOURS))
    best = None
    for v in state["visits"].values():
        if v["hex"] == hex_code and v["zone"] == zone_code and v["last"] >= gap:
            if best is None or v["last"] > best["last"]:
                best = v
    return best


# ---------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------
def _fetch_point(providers: list[str], lat: float, lon: float, nm: int) -> list[dict]:
    last_exc: Exception | None = None
    for tpl in providers:
        try:
            raw = wrm_sources.download(tpl.format(lat=lat, lon=lon, nm=min(int(nm), MAX_RADIUS_NM)), {"Accept": "application/json"})
            data = json.loads(raw.decode("utf-8"))
            return data.get("ac") or data.get("aircraft") or []
        except (HTTPError, URLError, OSError, ValueError) as exc:
            last_exc = exc
    raise last_exc or OSError("no provider")


def zones_from_source(source: dict) -> list[dict]:
    borders = json.loads(ZONES_FILE.read_text(encoding="utf-8"))["zones"]
    zones = []
    for z in source.get("zones", []):
        if not z.get("enabled", True) or z.get("code") not in borders:
            continue
        zones.append({**z, "name": z.get("name") or borders[z["code"]]["name"], "rings": borders[z["code"]]["rings"]})
    return zones


# ---------------------------------------------------------------------------
# Interpretation: what happened during a visit (facts) and what it might mean (speculation)
# ---------------------------------------------------------------------------
def nearest_airport(zone: dict, lat: float, lon: float, max_km: float = 30) -> str:
    best, best_d = "", max_km
    for name, alat, alon in zone.get("airports", []):
        d = km(lat, lon, alat, alon)
        if d < best_d:
            best, best_d = name, d
    return best


def _low(p) -> bool:
    return p[3] == "ground" or (isinstance(p[3], int) and p[3] < 2500 and (p[4] or 999) < 200)


def _turning(pts: list) -> float:
    """Total change of heading in degrees: a plane flying circles or racetracks turns a lot."""
    tracks = [p[5] for p in pts if isinstance(p[5], (int, float))]
    return sum(abs((b - a + 180) % 360 - 180) for a, b in zip(tracks, tracks[1:]))


def analyse(visit: dict, zone: dict, now: datetime, recon: bool = False) -> dict:
    pts = visit["points"]          # [iso, lat, lon, alt, gs, track, in area, inside border]
    inside = [p for p in pts if p[6]]
    first_in = next(i for i, p in enumerate(pts) if p[6])
    last_in = max(i for i, p in enumerate(pts) if p[6])
    landed_at = ""
    landed = False
    for p in inside:
        if _low(p):
            landed = True
            landed_at = nearest_airport(zone, p[1], p[2]) or landed_at
    alts = [p[3] for p in inside if isinstance(p[3], int)]
    min_alt = 0 if any(p[3] == "ground" for p in inside) else (min(alts) if alts else None)
    descending = min_alt is not None and min_alt < 10000
    entered = first_in > 0
    left = last_in < len(pts) - 1
    last = pts[-1]
    lost = (not left) and (now - parse_date(last[0])).total_seconds() > LOST_AFTER_MINUTES * 60
    zn = zone["name"]
    if landed and landed_at:
        phase, text = "landed", f"landed at {landed_at}, {zn}"
    elif landed:
        phase, text = "landed", f"landed or flew very low in {zn}"
    elif left and entered:
        phase, text = "crossed", f"flew through {zn} airspace"
    elif left:
        phase, text = "left", f"flew out of {zn}"
    elif lost:
        phase, text = "lost", f"lost from tracking over {zn}"
    elif entered:
        phase, text = "entered", f"flew into {zn} airspace"
    else:
        phase, text = "over", f"seen flying over {zn}"
    if landed and left:
        text += ", then left again"

    hours = (parse_date(inside[-1][0]) - parse_date(inside[0][0])).total_seconds() / 3600
    circling = hours >= 1.5 or _turning(inside) >= 360
    in_border = any(p[7] if len(p) > 7 else p[6] for p in pts)
    if zone.get("mode") == "around":
        if recon:
            phase, text = ("patrol", f"circled near {zn} for about {max(1, round(hours))} h") if circling \
                else ("passed", f"flew past {zn}")
            if in_border:
                text += " and entered its airspace"
        elif not in_border:
            phase, text = "near", f"flew near {zn}"
    return {"phase": phase, "phase_text": text, "airport": landed_at, "landed": landed,
            "descending": descending, "min_alt": min_alt, "entered": entered, "left": left, "lost": lost,
            "hours_in_area": round(hours, 1), "circling": circling}


def interest(info: dict, facts: dict, zone: dict, watch_cc: set, visits_30d: int,
             days_7d: int = 1) -> tuple[int, list[str]]:
    score, why = 0, []
    if info["recon"]:
        score += 40
        why.append(f"reconnaissance aircraft: {info['type_name']} ({info['kind']})")
        if facts.get("circling"):
            score += 10
            why.append(f"it stayed in the area for about {max(1, round(facts['hours_in_area']))} h")
    if days_7d >= 2:
        score += 15
        why.append(f"seen near {zone['name']} on {days_7d} of the last 7 days")
    if info["reg_cc"] in watch_cc and info["reg_cc"] != zone["own_cc"]:
        score += 35
        why.append(f"registered in {info['reg_country']} (from its transponder address)")
    if info["military"]:
        score += 35
        why.append("listed as a military aircraft")
    if info["special_type"] and not info["recon"]:
        score += 20
        why.append(f"aircraft type: {info['type_name']} ({info['kind']})")
    elif info["kind"] and not info["recon"] and info["operator"]:
        why.append(f"callsign belongs to: {info['operator']} ({info['kind']})")
    if facts["landed"]:
        score += 15
        why.append("it landed (or flew very low) inside the country")
    elif facts["descending"]:
        score += 8
        why.append("it descended below 10,000 ft inside the country")
    if visits_30d >= 2 and days_7d < 2:
        score += 10
        why.append(f"same aircraft seen here {visits_30d} times in 30 days")
    return min(score, 95), why


def worth_showing(info: dict, facts: dict, zone: dict, watch_cc: set) -> bool:
    """Ordinary foreign passenger jets at cruise height are normal overflights: skip them."""
    if info["recon"] or info["military"] or info["special_type"] or info["kind"] in ("military", "cargo", "government / VIP"):
        return True
    return facts["landed"] or facts["descending"]


def recon_speculation(info: dict, facts: dict, zone: dict, days_7d: int) -> dict:
    zn = zone["name"]
    when = f" on {days_7d} of the last 7 days" if days_7d >= 2 else ""
    text = (f"A {info['type_name']} ({info['kind']}) flew near {zn}{when}. Aircraft like this collect information: "
            "radar pictures, radio and radar signals, or the positions of ships and submarines. "
            f"The most likely reason is to keep an eye on Russian military activity in and around {zn}. ")
    if zone.get("context"):
        text += f"Context: {zone['context'].rstrip('.')}. "
    text += ("But such patrols over the Baltic Sea have been flown regularly for years, mostly in international "
             "airspace, so one patrol on its own does not prove that something unusual is going on.")
    other = ["a routine patrol flown every week", "watching a Russian exercise", "tracking ships or submarines",
             "training", "showing presence on purpose (the transponder was left on)"]
    checks = ["Compare with the news: are there reports of Russian exercises or troops and equipment moving?",
              "See whether the aircraft comes back on the next days (the dashboard counts the days).",
              "Open the track on adsb.lol to see where it took off and the shape of its route.",
              "Look for statements from NATO or the country that flies it."]
    return {"label": "SPECULATION, not verified", "text": text, "other_explanations": other, "checks": checks}


def speculation(info: dict, facts: dict, zone: dict, days_7d: int = 1) -> dict:
    if info["recon"]:
        return recon_speculation(info, facts, zone, days_7d)
    who = " ".join(x for x in (info["reg_adj"] + "-registered" if info["reg_adj"] else "", info["type_name"] or "aircraft") if x)
    context = zone.get("context", "")
    other = ["regular commercial cargo", "passengers, officials or a diplomatic visit",
             "a technical or refuelling stop", "crew or aircraft positioning (empty flight)"]
    if info["military"] or "military" in info["kind"]:
        other.insert(0, "military cooperation, training or a delegation")
    if facts["landed"] or facts["descending"]:
        text = (f"A {who} came down in {zone['name']}. One possible explanation is that it brought in supplies, "
                "equipment or personnel. ")
        if context:
            text += f"Context: {context.rstrip('.')}. "
        text += "But the position data cannot show what is on board, and there are many ordinary explanations."
    elif facts["min_alt"] is not None and facts["min_alt"] >= 25000:
        text = (f"The {who} stayed at cruising height, so it was most likely only crossing {zone['name']} "
                "on the way somewhere else. Where it came from and where it landed may matter more.")
    else:
        text = (f"A {who} was seen in {zone['name']} airspace. It may be a supply or cargo flight, "
                "but the data only shows where it flew, not why.")
    checks = ["Look for news reports or official statements about this flight.",
              "Check whether the airline or aircraft is on a sanctions list (US OFAC SDN list, EU sanctions map).",
              "Watch whether the same aircraft keeps repeating this route.",
              "Open the full track on adsb.lol to see where it came from and went to."]
    return {"label": "SPECULATION, not verified", "text": text, "other_explanations": other, "checks": checks}


def _title(info: dict, facts: dict) -> str:
    who = []
    if info["military"]:
        who.append("Military")
    if info["reg_adj"]:
        who.append(f"{info['reg_adj']}-registered")
    name = info["type_name"] or "aircraft"
    ident = info["reg"] or info["callsign"] or info["hex"].upper()
    t = f"{' '.join(who)} {name} ({ident}) {facts['phase_text']}".strip()
    return t[:1].upper() + t[1:]


# ---------------------------------------------------------------------------
# Reader (registered in wrm_sources.READERS as "flight_watch")
# ---------------------------------------------------------------------------
def read_flight_watch(source: dict, discovered_at: str, fetch=None, state_path: Path = STATE_FILE) -> list[dict]:
    now = parse_date(discovered_at) or datetime.now(timezone.utc)
    zones = zones_from_source(source)
    providers = source.get("providers") or DEFAULT_PROVIDERS
    watch_cc = set(source.get("watch_registrations", ["RU", "BY", "CN", "KP", "IR"]))
    fetch = fetch or (lambda lat, lon, nm: _fetch_point(providers, lat, lon, nm))
    state = load_state(state_path)

    ok_requests, last_exc = 0, None
    seen: dict[str, dict] = {}
    first = True
    for zone in zones:
        for q in zone.get("query_points", []):
            if not first:
                time.sleep(SECONDS_BETWEEN_REQUESTS)
            first = False
            try:
                for ac in fetch(q[0], q[1], q[2] if len(q) > 2 else MAX_RADIUS_NM):
                    h = (ac.get("hex") or "").lower()
                    if not h or h.startswith("~") or ac.get("lat") is None or ac.get("lon") is None:
                        continue
                    if (ac.get("seen_pos") or 0) > STALE_POSITION_SECONDS:
                        continue
                    if h not in seen or (ac.get("seen_pos") or 0) < (seen[h].get("seen_pos") or 0):
                        seen[h] = ac
                ok_requests += 1
            except (HTTPError, URLError, OSError, ValueError) as exc:
                last_exc = exc
    if ok_requests == 0 and last_exc is not None:
        raise last_exc

    for h, ac in seen.items():
        info = describe(ac)
        lat, lon = float(ac["lat"]), float(ac["lon"])
        for zone in zones:
            if not is_candidate(info, zone, watch_cc):
                continue
            inside, in_border = in_area(lat, lon, zone)
            visit = _visit_for(state, h, zone["code"], now)
            near = any(km(lat, lon, q[0], q[1]) <= (q[2] if len(q) > 2 else MAX_RADIUS_NM) * 1.852 for q in zone.get("query_points", []))
            if visit is None and not inside:
                # Not yet in the country: remember the approach so we can tell "flew in" later.
                if not near:
                    continue
                key = f"{h}-{zone['code']}-pending"
                pend = state.setdefault("pending", {})
                pend[key] = {"t": discovered_at, "p": [discovered_at, round(lat, 4), round(lon, 4), _alt(ac),
                                                    ac.get("gs"), ac.get("track"), False]}
                continue
            if visit is None:
                vid = f"{h}-{zone['code']}-{int(now.timestamp())}"
                visit = {"id": vid, "hex": h, "zone": zone["code"], "start": discovered_at, "last": discovered_at, "points": []}
                pend = state.get("pending", {}).pop(f"{h}-{zone['code']}-pending", None)
                if pend and (now - parse_date(pend["t"])) < timedelta(hours=NEW_VISIT_AFTER_HOURS):
                    visit["points"].append(pend["p"])
                state["visits"][vid] = visit
                state.setdefault("history", {}).setdefault(f"{h}-{zone['code']}", []).append(discovered_at)
            visit["info"] = info
            visit["last"] = discovered_at
            pt = [discovered_at, round(lat, 4), round(lon, 4), _alt(ac), ac.get("gs"), ac.get("track"), inside, in_border]
            if not visit["points"] or visit["points"][-1][0] != discovered_at:
                visit["points"].append(pt)
            visit["points"] = visit["points"][-MAX_POINTS:]

    # Drop approach points that never became a visit.
    pend_keep = to_iso(now - timedelta(hours=NEW_VISIT_AFTER_HOURS))
    state["pending"] = {k: v for k, v in state.get("pending", {}).items() if v["t"] >= pend_keep}
    save_state(state, now, state_path)
    return visits_to_leads(state, zones, source, discovered_at, now, watch_cc)


def visits_to_leads(state: dict, zones: list[dict], source: dict, discovered_at: str, now: datetime,
                    watch_cc: set) -> list[dict]:
    by_code = {z["code"]: z for z in zones}
    leads = []
    for v in state["visits"].values():
        zone = by_code.get(v["zone"])
        if zone is None or not any(p[6] for p in v["points"]):
            continue
        info = {"recon": False, **v["info"]}
        facts = analyse(v, zone, now, recon=info.get("recon", False))
        if not worth_showing(info, facts, zone, watch_cc):
            continue
        hist = state.get("history", {}).get(f"{v['hex']}-{v['zone']}", [])
        visits_30d = len(hist)
        week = to_iso(now - timedelta(days=7))
        days_7d = len({t[:10] for t in hist if t >= week} | {v["last"][:10]})
        score, why = interest(info, facts, zone, watch_cc, visits_30d, days_7d)
        last = v["points"][-1]
        first_in = next(p for p in v["points"] if p[6])
        start = parse_date(v["start"])
        url = TRACK_URL.format(hex=v["hex"], day=start.strftime("%Y-%m-%d")) + f"#visit-{int(start.timestamp())}"
        place = (f"near {facts['airport']}, {zone['name']}" if facts["airport"] else zone["name"])
        flight = {
            **{k: info[k] for k in ("hex", "callsign", "reg", "type", "type_name", "kind", "operator",
                                   "reg_country", "military", "recon")},
            "zone": zone["name"], "zone_code": zone["code"], **facts,
            "first_seen": v["start"], "first_inside": first_in[0], "last_seen": v["last"],
            "last_position": {"lat": last[1], "lon": last[2], "alt": last[3], "speed_kt": last[4], "track": last[5]},
            "path": [[p[2], p[1]] for p in v["points"]],
            "reasons": why, "interest": score, "visits_30d": visits_30d, "days_7d": days_7d,
            "news_keywords": zone.get("news_keywords", []),
            "context": zone.get("context", ""),
            "coverage_note": zone.get("coverage_note", "") or (
                "Tracking depends on volunteer receivers. Aircraft can switch off their transponder, "
                "and some areas have no coverage, so many flights are never seen."),
            "speculation": speculation(info, facts, zone, days_7d),
            "track_url": url.split("#")[0],
            "data_credit": "adsb.lol (ODbL)",
        }
        leads.append(make_lead(source, _title(info, facts), url, parse_date(first_in[0]), discovered_at, {
            "flight_key": v["id"], "flight": flight,
            "lat": last[1], "lon": last[2], "place": place,
            "event_time": v["last"], "data_status": "automatic",
        }))
    return leads


def _mentions(text: str, keyword: str) -> bool:
    """keyword "Iran+blockade" means: both words appear."""
    low = " " + text.lower() + " "
    return all(re.search(r"(?<![\w-])" + re.escape(k.strip().lower()), low) for k in keyword.split("+"))


def link_news(events: list[dict], limit: int = 3) -> int:
    """Puts news headlines about the same place next to each flight (by the zone's news_keywords),
    for example reports of Russian troops moving to Kaliningrad next to a spy plane circling there.
    Being in the news at the same time does NOT mean the flight has to do with it."""
    news = [e for e in events if not e.get("flight")]
    linked = 0
    for e in events:
        fl = e.get("flight")
        if not fl or not fl.get("news_keywords"):
            continue
        hits = [n for n in news if any(_mentions(" ".join([n["headline"]] + [l["title"] for l in n["leads"][:5]]), k)
                                       for k in fl["news_keywords"])]
        hits.sort(key=lambda n: (n.get("independent_origins", 0), n.get("last_seen", "")), reverse=True)
        fl["related_news"] = [{"title": n["headline"], "url": n["leads"][0]["url"],
                               "publisher": n["leads"][0].get("publisher") or n["leads"][0].get("source_name", ""),
                               "sources": n.get("independent_origins", 1)} for n in hits[:limit]]
        linked += bool(hits)
    return linked


wrm_sources.READERS["flight_watch"] = read_flight_watch
