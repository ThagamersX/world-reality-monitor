"""
WRM 0.3 - group leads into events and give each event a corroboration score.

IMPORTANT: the score measures how many INDEPENDENT sources report something.
It is not a truth score. Ten outlets copying one wire story are still one origin,
and an official alert can be automatic and wrong. A human always decides.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from datetime import datetime, timezone

from wrm_sources import domain_of, parse_date

# --- grouping settings ------------------------------------------------------
TEXT_SIMILARITY_THRESHOLD = 0.35   # 0..1, higher = stricter grouping (fewer false merges)
MIN_SHARED_WORDS = 2
GROUP_WINDOW_HOURS = 36
QUAKE_MAX_KM = 150
QUAKE_MAX_MINUTES = 15
QUAKE_MAX_MAG_DIFF = 0.7

# --- scoring settings -------------------------------------------------------
TIER_POINTS = {"A": 40, "B": 20, "C": 10, "D": 5}
TIER_LABEL = {
    "A": "officiële / primaire bron",
    "B": "gevestigde nieuwsredactie",
    "C": "onbekende of niet-geclassificeerde bron",
    "D": "sociale media / partijdige bron",
}

STOPWORDS = set("""
a an the and or but of in on at to for from by with as is are was were be been has have had
it its this that these those after before over under into about amid says said say new news
live update updates latest breaking video watch report reports more than up out not no will
can could would should may might also how what why who when where which while just
de het een en of maar van in op aan te voor door met als is zijn was waren heeft hebben
der die das und oder mit von zu ist sind le la les des et du un une pour par sur dans
""".split())

DISPUTE_WORDS = ("deny", "denies", "denied", "false", "fake", "hoax", "debunk", "misleading",
                 "unverified", "ontkent", "nep", "dementi")
SENSITIVE_WORDS = (
    "kill", "killed", "dead", "death", "deaths", "attack", "airstrike", "air strike", "bomb", "explosion", "shooting",
    "terror", "hostage", "massacre", "war", "missile", "drone", "invasion", "coup", "assassin",
    "child", "children", "rape", "genocide", "election fraud", "nuclear", "casualt",
    "doden", "gedood", "aanslag", "oorlog", "schietpartij", "kinderen",
)


def _words(text: str) -> list[str]:
    out = []
    for w in re.findall(r"[^\W\d_][\w'-]+", (text or "").lower()):
        w = w.strip("'-")
        if w.endswith("'s"):
            w = w[:-2]
        if len(w) < 3 or w in STOPWORDS:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def _haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _time(lead: dict) -> datetime | None:
    return parse_date(lead.get("event_time") or lead.get("published_date") or lead.get("discovery_date"))


def origin_key(lead: dict) -> str:
    """Who originally reports this? Used to count INDEPENDENT sources.
    - A social post that links to an article counts as that article's website.
    - Names are normalised, so 'Reuters', 'reuters.com' and the Bluesky account reuters.com match."""
    if lead.get("linked_url"):
        base = domain_of(lead["linked_url"])
    else:
        base = lead.get("publisher") or domain_of(lead.get("url", ""))
    base = base.lower().strip()
    base = re.sub(r"^(www\.|telegram:)", "", base)
    base = re.sub(r"\.bsky\.social$", "", base)
    base = re.sub(r"\.(com|co\.uk|org|net|int|gov|de|fr|nl|be|qa)$", "", base)
    base = re.sub(r"[^a-z0-9]+", "", base)
    for suffix in ("news", "world", "english", "online"):
        if base.endswith(suffix) and len(base) > len(suffix) + 2:
            base = base[: -len(suffix)]
    return ALIASES.get(base, base) or "unknown"


# Different names for the same newsroom
ALIASES = {
    "associatedpress": "ap", "apnew": "ap", "newyorktimes": "nytimes", "thenewyorktimes": "nytimes",
    "guardian": "theguardian", "deutschewelle": "dw", "france24english": "france24",
    "bbcnew": "bbc", "bbccouk": "bbc", "reutersagency": "reuters", "kyivindependentofficial": "kyivindependent",
    "bnonew": "bno", "aljazeeraenglish": "aljazeera", "agencefrancepresse": "afp",
}


def _is_quake(lead: dict) -> bool:
    return lead.get("magnitude") is not None and lead.get("lat") is not None and lead.get("lon") is not None


def _quake_match(a: dict, b: dict) -> bool:
    if not (_is_quake(a) and _is_quake(b)):
        return False
    ta, tb = _time(a), _time(b)
    if ta is None or tb is None or abs((ta - tb).total_seconds()) > QUAKE_MAX_MINUTES * 60:
        return False
    try:
        if abs(float(a["magnitude"]) - float(b["magnitude"])) > QUAKE_MAX_MAG_DIFF:
            return False
        return _haversine_km(float(a["lat"]), float(a["lon"]), float(b["lat"]), float(b["lon"])) <= QUAKE_MAX_KM
    except (TypeError, ValueError):
        return False


QUAKE_WORDS = ("earthquake", "quake", "magnitude", "tremor", "seismic", "aardbeving", "erdbeben", "séisme", "seisme", "sismo", "tsunami")
QUAKE_NEWS_MAX_HOURS = 6


def _quake_news_match(quake: dict, news: dict, quake_toks: set, news_toks: set) -> bool:
    """A news headline belongs to a measured earthquake if it talks about an earthquake,
    names the same place, and appears within a few hours."""
    text = news["title"].lower()
    if not any(w in text for w in QUAKE_WORDS):
        return False
    tq, tn = _time(quake), _time(news)
    if tq and tn and abs((tn - tq).total_seconds()) > QUAKE_NEWS_MAX_HOURS * 3600:
        return False
    place = quake_toks - {"earthquake", "quake", "magnitude", "city", "region", "near", "coast", "island", "sea"}
    return bool(place & news_toks)


def group_events(leads: list[dict]) -> list[dict]:
    """Greedy grouping. Each lead is compared with the first few members of each event
    (not with every member) so that a chain of loosely similar headlines cannot glue
    unrelated stories together."""
    # Rare words count more than common words (IDF), computed over this run's headlines.
    token_sets = [set(_words(l["title"] + " " + l.get("place", ""))) for l in leads]
    df = Counter(t for ts in token_sets for t in ts)
    n = max(len(leads), 1)
    idf = {t: math.log((n + 1) / (c + 0.5)) for t, c in df.items()}

    order = sorted(range(len(leads)), key=lambda i: (_time(leads[i]) or datetime.max.replace(tzinfo=timezone.utc)))
    clusters: list[dict] = []
    for i in order:
        lead, toks, t = leads[i], token_sets[i], _time(leads[i])
        best, best_sim = None, 0.0
        for c in clusters:
            if t and c["_t0"] and abs((t - c["_t0"]).total_seconds()) > GROUP_WINDOW_HOURS * 3600:
                continue
            for j in c["_seeds"]:
                if lead.get("flight_key") or leads[j].get("flight_key"):
                    # Flight watch: one event per aircraft visit, never mixed with headlines.
                    sim = 1.0 if lead.get("flight_key") == leads[j].get("flight_key") else 0.0
                elif _quake_match(lead, leads[j]):
                    sim = 1.0
                elif _is_quake(lead) and _is_quake(leads[j]):
                    sim = 0.0   # two different quakes: never merge on words alone
                elif _is_quake(leads[j]) and _quake_news_match(leads[j], lead, token_sets[j], toks):
                    sim = 0.9
                elif _is_quake(lead) and _quake_news_match(lead, leads[j], toks, token_sets[j]):
                    sim = 0.9
                else:
                    other = token_sets[j]
                    shared = toks & other
                    if len(shared) < MIN_SHARED_WORDS:
                        continue
                    w_shared = sum(idf[w] for w in shared)
                    jaccard = w_shared / max(sum(idf[w] for w in toks | other), 1e-9)
                    overlap = w_shared / max(min(sum(idf[w] for w in toks), sum(idf[w] for w in other)), 1e-9)
                    sim = (jaccard + overlap) / 2
                if sim > best_sim:
                    best, best_sim = c, sim
        if best is not None and best_sim >= TEXT_SIMILARITY_THRESHOLD:
            best["_members"].append(i)
            if len(best["_seeds"]) < 3:
                best["_seeds"].append(i)
        else:
            clusters.append({"_members": [i], "_seeds": [i], "_t0": t})

    return [build_event([leads[i] for i in c["_members"]]) for c in clusters]


def _has_word(text: str, words) -> list[str]:
    low = " " + text.lower() + " "
    return sorted({w for w in words if re.search(r"\b" + re.escape(w), low)})


def build_event(members: list[dict]) -> dict:
    members = sorted(members, key=lambda l: _time(l) or datetime.max.replace(tzinfo=timezone.utc))
    origins: dict[str, dict] = {}
    for l in members:
        k = origin_key(l)
        tier = l.get("reliability_tier", "C")
        if k not in origins or TIER_POINTS[tier] > TIER_POINTS[origins[k]["tier"]]:
            origins[k] = {"tier": tier, "name": l.get("publisher") or k, "first": l}

    # Score: best origin counts fully, each extra independent origin a bit less.
    pts = sorted((TIER_POINTS[o["tier"]] for o in origins.values()), reverse=True)
    score = sum(p * (0.85 ** n) for n, p in enumerate(pts))
    score = int(min(100, round(score)))

    tiers = Counter(o["tier"] for o in origins.values())
    all_text = " ".join(l["title"] for l in members)
    disputes = _has_word(all_text, DISPUTE_WORDS)
    sensitive = _has_word(all_text, SENSITIVE_WORDS)
    official = [l for l in members if l.get("reliability_tier") == "A"]
    machine_only = bool(official) and all(
        l.get("data_status") == "automatic" or "automat" in l.get("source_type", "").lower() for l in official)

    n_orig = len(origins)
    if disputes:
        status = "BETWIST"
    elif tiers["A"] and (tiers["B"] or n_orig >= 2):
        status = "BEVESTIGD (officieel + onafhankelijk)"
    elif tiers["A"]:
        status = "OFFICIËLE BRON (nog geen tweede bron)"
    elif tiers["B"] >= 2 or (tiers["B"] >= 1 and n_orig >= 3):
        status = "MEERDERE ONAFHANKELIJKE BRONNEN"
    elif n_orig >= 2:
        status = "DEELS BEVESTIGD (2+ bronnen, zwak)"
    elif tiers["D"]:
        status = "ONBEVESTIGD SOCIAAL-MEDIASIGNAAL"
    else:
        status = "ONBEVESTIGD (1 bron)"

    first = members[0]
    times = [t for t in (_time(l) for l in members) if t]
    # Which origin reported first, and how much earlier than the next one?
    origin_first: dict[str, datetime] = {}
    for l in members:
        t = _time(l)
        k = origin_key(l)
        if t and (k not in origin_first or t < origin_first[k]):
            origin_first[k] = t
    race = sorted(origin_first.items(), key=lambda kv: kv[1])
    lead_minutes = int((race[1][1] - race[0][1]).total_seconds() // 60) if len(race) >= 2 else None

    # Pick a headline: prefer a tier A/B headline over social posts
    headline_lead = min(members, key=lambda l: ("ABCD".index(l.get("reliability_tier", "C")), _time(l) or datetime.max.replace(tzinfo=timezone.utc)))

    # A ready-to-post one-liner with attribution, the fastest (and free) way to be first.
    flash = ""
    if headline_lead.get("reliability_tier") in ("A", "B"):
        flash = f"⚡ {headline_lead.get('publisher') or headline_lead.get('source_name')} reports: {headline_lead['title']}"
        if n_orig < 2:
            flash += " (not yet independently confirmed)"

    event = {
        "flash_text": flash,
        "flash_url": headline_lead["url"] if flash else "",
        "headline": headline_lead["title"],
        "topic": (Counter(l["topic"] for l in members if l["topic"] != "general_news").most_common(1)
                  or [("general_news", 0)])[0][0],
        "first_seen": min(times).strftime("%Y-%m-%dT%H:%M:%SZ") if times else "",
        "last_seen": max(times).strftime("%Y-%m-%dT%H:%M:%SZ") if times else "",
        "first_source": origins[race[0][0]]["name"] if race else (first.get("publisher") or ""),
        "first_source_lead_minutes": lead_minutes,
        "independent_origins": n_orig,
        "origins": {k: {"tier": v["tier"], "name": v["name"]} for k, v in origins.items()},
        "corroboration_score": score,
        "verification_status": status,
        "official_data_is_automatic": machine_only,
        "disputed_words": disputes,
        "sensitive_words": sensitive,
        "publication_level": 3 if sensitive or disputes else (2 if n_orig < 3 else 1),
        "needs_human_approval": True,   # 0.3 never publishes on its own
        "leads": members,
    }
    flights = [l["flight"] for l in members if l.get("flight")]
    if flights:
        # Measured positions, not a news report: own status, and a score that says how notable
        # the flight is (not how well corroborated). Level 3: it comes with speculation.
        event.update({"verification_status": "VLUCHTDATA (ADS-B, automatisch)", "flash_text": "", "flash_url": "",
                      "corroboration_score": max(f.get("interest", 0) for f in flights),
                      "publication_level": 3, "flight": flights[-1]})
    return event


def priority(event: dict, now: datetime | None = None) -> float:
    """Ranking for the review queue: well-corroborated, fresh, and NEW events first."""
    now = now or datetime.now(timezone.utc)
    last = parse_date(event.get("last_seen", "")) or now
    age_h = max((now - last).total_seconds() / 3600, 0)
    freshness = 30 * math.exp(-age_h / 6)
    return event["corroboration_score"] + freshness + (20 if event.get("is_new") else 0)
