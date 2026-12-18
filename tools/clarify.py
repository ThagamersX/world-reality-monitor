"""Makes each event understandable for a reader: a clean title, categories, a plain-English
status, a one-paragraph "what we know" summary, and an 'unclear' flag for items that
nobody could make sense of (those are hidden by default on the dashboard).

Rule-based on purpose: free, fast, and it never invents facts. Everything in the summary
comes straight from the scanner's data (sources, times, measured values).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# Categories (an event can have several). Order = display order of the filters.
# ---------------------------------------------------------------------------
CATEGORIES = {
    "war": ("War & conflict", r"war|wars|military|missiles?|drones?|air ?strikes?|strikes? on|troops|soldiers|army|armed forces|shelling|artillery|invasion|invade[sd]?|ceasefire|cease-fire|front ?line|offensive|rebels?|militias?|insurgents?|jihadist|hamas|hezbollah|houthis?|idf|bombard\w*|bombing|warplanes?|frontline|occupied|annex\w*|killed in (?:an? )?(?:strike|attack|raid)|clashes|fighting|combat|nuclear weapons?|ballistic"),
    # Only set by the flight watch (scanner/wrm_flights.py), never by words in a headline.
    "flights": ("Flight watch", r"(?!x)x"),
    "politics": ("Politics & elections", r"elections?|elect(?:ed|s)?|vot(?:e|es|ers|ing)|ballot|parliament\w*|president\w*|prime minister|premier|chancellor|minister|government|coalition|senate|congress|lawmakers|referendum|opposition|impeach\w*|cabinet|legislation|bill passes|supreme court|constitution\w*|coup|resign\w*|political|party leader|campaign|polls?"),
    "diplomacy": ("Diplomacy & world affairs", r"talks|summit|sanctions?|treaty|ambassadors?|diplomat\w*|united nations|\bun\b|security council|nato|european union|\beu\b|g7|g20|brics|peace (?:deal|plan|talks|agreement)|negotiat\w*|foreign minister|envoy|embassy|bilateral|accord"),
    "economy": ("Economy", r"econom\w*|inflation|central bank|interest rates?|federal reserve|\bfed\b|\becb\b|gdp|recession|tariffs?|trade (?:war|deal|deficit)|exports?|imports?|unemployment|jobs report|budget|debt|deficit|imf|world bank|wages|prices|cost of living|growth"),
    "markets": ("Markets & trading", r"stocks?|shares|stock market|markets?|wall street|dow|nasdaq|s&p|ftse|dax|nikkei|bitcoin|crypto\w*|ethereum|oil prices?|brent|wti|gold price|gold|currency|dollar|euro|yen|yuan|bonds?|yields?|ipo|earnings|investors?|trading|traders|rally|sell-?off|futures|commodit\w*"),
    "energy": ("Energy", r"oil|gas|lng|opec|pipelines?|energy|electricity|power grid|blackout|power outage|nuclear (?:plant|power|reactor)|refinery|fuel|coal|renewables?|solar|wind farm"),
    "disaster": ("Natural disasters", r"earthquakes?|quakes?|tremors?|seismic|magnitude|floods?|flooding|flash flood|wildfires?|bushfires?|forest fires?|hurricanes?|cyclones?|typhoons?|tropical storm|storms?|tornado\w*|volcan\w*|eruption|erupts?|tsunami|landslides?|mudslide|drought|heat ?wave|blizzard|avalanche|severe weather|extreme weather"),
    "accident": ("Accidents & incidents", r"crash\w*|collision|collided|derail\w*|explosions?|blast|(?:building|bridge|dam|roof|mine|tunnel|stadium|tower) collaps\w*|collapsed (?:building|bridge|dam)|capsiz\w*|sinks|sank|shipwreck|plane|aircraft|helicopter|train|ferry|accident|fire (?:at|in|breaks)|blaze|gas leak|stampede|mine (?:accident|collapse)"),
    "crime": ("Crime & security", r"shootings?|gunm[ae]n|shot dead|terror\w*|police|arrest\w*|murder\w*|kill(?:ed|ing|s) (?:\d+|several|dozens)|stabbing|hostages?|kidnap\w*|cyber ?attacks?|hack\w*|ransomware|smuggl\w*|cartel|gang|trial|sentenced|convicted|charged|fraud|corruption|espionage|spy"),
    "humanitarian": ("Humanitarian", r"refugees?|migrants?|asylum|humanitarian|aid|famine|hunger|starvation|displaced|evacuat\w*|shelters?|casualties|death toll|unicef|wfp|unhcr|red cross|relief"),
    "health": ("Health", r"virus|outbreak|pandemic|epidemic|disease|vaccin\w*|cholera|ebola|measles|mpox|bird flu|h5n1|covid|\bwho\b|world health|hospitals?|health|cancer|drugs? (?:approval|shortage)"),
    "climate": ("Climate & environment", r"climate|emissions|carbon|cop\d+|global warming|pollution|environment\w*|deforestation|biodiversity|wildlife|oil spill|glacier|sea level|record (?:heat|temperatures?)"),
    "science": ("Science, tech & space", r"\bai\b|artificial intelligence|space|nasa|esa|spacex|satellites?|rocket launch|launch(?:es|ed)? (?:a |an |the )?(?:rocket|satellite|mission|probe)|moon|mars|asteroid|research(?:ers)?|scientists?|discover\w*|study finds|technology|tech|chips?|semiconductor\w*|quantum|apple|google|microsoft|openai|meta|nvidia"),
}
CAT_RE = {k: re.compile(r"(?<![\w-])(?:" + rx + r")(?![\w-])", re.I) for k, (_, rx) in CATEGORIES.items()}
TOPIC_TO_CAT = {"conflict_security": "war", "disasters": "disaster", "politics": "politics",
                "geopolitics": "diplomacy", "economy": "economy", "humanitarian": "humanitarian",
                "international_institutions": "diplomacy"}

STATUS = {
    "VLUCHTDATA": ("flight", "Flight data", "Aircraft positions from transponders, picked up by volunteer receivers (adsb.lol). It shows where a plane flew, not why or what it carried."),
    "BETWIST": ("disputed", "Disputed", "Sources contradict each other or call it false. Treat with extra care."),
    "BEVESTIGD": ("confirmed", "Confirmed", "An official source and at least one independent source report this."),
    "OFFICI": ("official", "Official source", "Reported by an official or scientific source (for example USGS). Not yet confirmed by a second independent source."),
    "MEERDERE": ("multiple", "Multiple sources", "At least two established, independent newsrooms report this."),
    "DEELS": ("partial", "Partly corroborated", "Two or more sources, but weak ones (unknown sites or social media)."),
    "ONBEVESTIGD SOCIAAL": ("social", "Social media signal", "Only seen on social media so far. Not confirmed."),
    "ONBEVESTIGD": ("unconfirmed", "Unconfirmed", "Only one source so far. Not confirmed."),
}
TIER_NAME = {"A": "official", "B": "newsroom", "C": "other site", "D": "social media"}

_URL = re.compile(r"https?://\S+|www\.\S+")
_PREFIX = re.compile(r"^\W*(?:breaking(?: news)?|just in|update|urgent|developing|alert|live|watch|video)\s*[:\-–|!]+\s*", re.I)
_EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]+")
_TRAIL_TAGS = re.compile(r"(?:\s+[#@][\w.]+)+\s*$")
_QUAKE = re.compile(r"^M\s?(\d+(?:\.\d+)?)\s*[-–]\s*(.+)$")
_EONET_CAT = re.compile(r"\s*\((?:Wildfires|Severe Storms|Volcanoes|Floods|Sea and Lake Ice|Earthquakes|Landslides|Drought|Dust and Haze|Snow|Temperature Extremes|Water Color|Manmade)(?:,\s*[^)]*)?\)\s*$")


def clean_title(title: str, publishers: list[str] | tuple = ()) -> str:
    t = _URL.sub("", title or "")
    t = _EMOJI.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip()
    for _ in range(2):
        t = _PREFIX.sub("", t)
    t = _TRAIL_TAGS.sub("", t)
    t = t.lstrip("#@ ").strip(" -–|:")
    # Google News style "Headline - Publisher"
    for pub in publishers:
        if pub and len(pub) > 1:
            t = re.sub(r"\s+[-–|]\s+" + re.escape(pub) + r"\s*$", "", t, flags=re.I)
    m = _QUAKE.match(t)
    if m:
        t = f"Magnitude {m.group(1)} earthquake: {m.group(2)}"
    t = _EONET_CAT.sub("", t)
    if len(t) > 170:
        t = t[:167].rsplit(" ", 1)[0] + "…"
    return t[:1].upper() + t[1:]


def categorize(event: dict) -> list[str]:
    text = " ".join([event.get("headline", "")] + [l.get("title", "") for l in event.get("leads", [])[:10]])
    if any(l.get("flight") for l in event.get("leads", [])):
        fl = next(l["flight"] for l in event["leads"] if l.get("flight"))
        return ["flights"] + (["war"] if fl.get("military") else [])
    cats = [k for k, rx in CAT_RE.items() if rx.search(text)]
    if any(l.get("magnitude") is not None for l in event.get("leads", [])):
        cats = ["disaster"] + [c for c in cats if c != "disaster"]
    if not cats:
        # Only trust the feed's topic for official/curated sources; search-query topics are too broad.
        official_topics = {l.get("topic") for l in event.get("leads", []) if l.get("reliability_tier") in ("A", "B")}
        cats = [TOPIC_TO_CAT[t] for t in official_topics if t in TOPIC_TO_CAT]
    return list(dict.fromkeys(cats)) or ["other"]


def status_info(raw: str) -> tuple[str, str, str]:
    for prefix, info in STATUS.items():
        if (raw or "").startswith(prefix):
            return info
    return ("unconfirmed", "Unconfirmed", "Not confirmed.")


def _ago(iso: str, now: datetime) -> str:
    try:
        t = datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return ""
    m = int((now - t).total_seconds() // 60)
    if m < 60:
        return f"{max(m, 0)} min ago"
    if m < 48 * 60:
        return f"{m // 60} h ago"
    return f"{m // 1440} days ago"


def summarize_flight(fl: dict, now: datetime) -> str:
    """Only measured facts. The speculation is shown separately and clearly labelled."""
    ident = ", ".join(x for x in (fl.get("reg") and f"registration {fl['reg']}",
                                   fl.get("callsign") and f"callsign {fl['callsign']}",
                                   f"transponder {fl.get('hex', '').upper()}") if x)
    name = fl.get("type_name") or "aircraft"
    parts = [f"{'An' if name[:1].upper() in 'AEIOU' else 'A'} {name} ({ident}) {fl.get('phase_text', '')}."]
    if fl.get("operator"):
        parts.append(f"Operator in the aircraft database: {fl['operator']}.")
    if fl.get("first_inside"):
        parts.append(f"First seen inside {fl.get('zone')}: {_ago(fl['first_inside'], now)}; last signal: {_ago(fl.get('last_seen', ''), now)}.")
    if fl.get("reasons"):
        parts.append("Why it stands out: " + "; ".join(fl["reasons"]) + ".")
    parts.append("Registration country comes from the transponder address and says where the aircraft is registered, not who flies it.")
    return " ".join(parts)


def summarize(event: dict, title: str, cats: list[str], loc: dict | None, now: datetime) -> str:
    leads = event.get("leads", [])
    fl = next((l["flight"] for l in leads if l.get("flight")), None)
    if fl:
        return summarize_flight(fl, now)
    names = [o["name"] for o in event.get("origins", {}).values()]
    tiers = [o["tier"] for o in event.get("origins", {}).values()]
    parts = []
    quake = next((l for l in leads if l.get("magnitude") is not None), None)
    if quake:
        parts.append(f"A magnitude {quake['magnitude']} earthquake was measured"
                     + (f" {quake['place']}" if quake.get("place") and quake["place"][0].isdigit() else
                        f" near {quake['place']}" if quake.get("place") else "")
                     + (f" ({_ago(quake.get('event_time') or '', now)})." if quake.get("event_time") else "."))
        alert = next((l.get("alert_level") for l in leads if l.get("alert_level")), "")
        if alert:
            parts.append(f"USGS impact alert level: {alert}.")
        if any(l.get("tsunami_flag") for l in leads):
            parts.append("USGS flagged it for possible tsunami relevance; check official tsunami centres.")
    n = len(names)
    kinds = sorted({TIER_NAME.get(t, "other") for t in tiers})
    src_txt = ", ".join(names[:4]) + (f" and {n - 4} more" if n > 4 else "")
    parts.append(f"Reported by {n} independent source{'s' if n != 1 else ''} ({', '.join(kinds)}): {src_txt}.")
    if event.get("first_source"):
        first = f"{event['first_source']} had it first"
        if event.get("first_source_lead_minutes") and n > 1:
            first += f", {event['first_source_lead_minutes']} min before the others"
        parts.append(first + ".")
    if loc and not loc.get("exact"):
        parts.append(f"Location on the map is estimated from the headline ({loc['label']}).")
    if event.get("disputed_words"):
        parts.append("Some reports use words like " + ", ".join(f"“{w}”" for w in event["disputed_words"][:3]) + ", so the facts may be contested.")
    if event.get("official_data_is_automatic"):
        parts.append("The official data is automatic and may still be revised.")
    return " ".join(parts)


def is_unclear(event: dict, title: str, cats: list[str], loc: dict | None) -> bool:
    words = re.findall(r"[A-Za-zÀ-ÿ]{2,}", title)
    if len(words) < 4:
        return True
    tiers = {o["tier"] for o in event.get("origins", {}).values()}
    social_only = tiers <= {"D"}
    if social_only and (cats == ["other"] or not loc):
        return True
    if cats == ["other"] and not loc and event.get("independent_origins", 0) < 2:
        return True
    # Mostly non-Latin text (e.g. untranslated Telegram posts): readers can't follow it yet.
    latin = sum(c.isascii() for c in title)
    return latin < 0.6 * len(title)
