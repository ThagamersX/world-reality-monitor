"""
WRM - a photo (and video links) for every event.

What it does:
1. Picks the best photo that a source itself attached to one of its reports (feed photo,
   GDELT preview photo, Bluesky or Telegram photo). Photos from the scene (a social post
   with a photo or video) come first, then official sources and newsrooms.
2. For events without any photo, it reads the preview photo (og:image) of the source
   article, at most MAX_LOOKUPS_PER_RUN articles per run, and remembers the answer.
3. Lists posts with video from the scene (Telegram, Bluesky), so the dashboard can link
   to them and the publish button can suggest the official embed.

Only LINKS are stored. Nothing is downloaded or re-hosted: these photos belong to the
publisher. The dashboard shows them with the publisher's name and a link to the report.
The public news site does not use them (it uses free-licensed photos, see site/publish.js).
"""
from __future__ import annotations

import html
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

import wrm_sources

MAX_LOOKUPS_PER_RUN = 25
MAX_PAGE_BYTES = 400_000
CACHE_KEEP_DAYS = 3
# Links we cannot read without a browser, or that never have a useful photo.
NO_LOOKUP_HOSTS = ("news.google.com", "t.me", "bsky.app", "mastodon.social", "seismicportal.eu",
                   "earthquake.usgs.gov", "eonet.gsfc.nasa.gov", "tsunami.gov", "gdacs.org", "adsb.lol")
# Logos and placeholders that sites use as og:image when an article has no photo.
GENERIC = re.compile(r"(logo|placeholder|default|fallback|social[-_]?share|og[-_]?default|brand|favicon|sprite)", re.I)

_OG = re.compile(r"<meta\s+[^>]*(?:property|name)\s*=\s*[\"'](?:og:image(?::secure_url|:url)?|twitter:image(?::src)?)[\"'][^>]*>", re.I)
_CONTENT = re.compile(r"content\s*=\s*[\"']([^\"']+)[\"']", re.I)
TIER_RANK = {"A": 0, "B": 1, "C": 2, "D": 3}


def _good(url: str) -> bool:
    return bool(url) and url.startswith("https://") and not GENERIC.search(urlparse(url).path)


def _credit(lead: dict) -> str:
    who = lead.get("publisher") or lead.get("source_name") or wrm_sources.domain_of(lead.get("url", ""))
    if who.startswith("telegram:"):
        who = "Telegram @" + who.split(":", 1)[1]
    elif lead.get("account") and "bsky" in (lead.get("url") or ""):
        who = f"Bluesky @{lead['account']}"
    return who


def _scene_first(lead: dict) -> tuple:
    """Sort key: a photo or video from the scene first, then the most reliable source, then the newest."""
    return (0 if lead.get("has_media") else 1, TIER_RANK.get(lead.get("reliability_tier", "C"), 2),
            -(wrm_sources.parse_date(lead.get("published_date") or lead.get("discovery_date") or "")
              or datetime.min.replace(tzinfo=timezone.utc)).timestamp())


def pick(event: dict) -> None:
    """Sets event["media"] = {"image", "credit", "link", "scene", "alt"} and event["videos"]."""
    leads = sorted(event.get("leads", []), key=_scene_first)
    for l in leads:
        if _good(l.get("image", "")):
            event["media"] = {"image": l["image"], "credit": _credit(l), "link": l.get("url", ""),
                              "scene": bool(l.get("has_media")), "alt": l.get("image_alt", "")}
            break
    videos, seen = [], set()
    for l in leads:
        if l.get("has_video") and l.get("url") and l["url"] not in seen:
            seen.add(l["url"])
            videos.append({"url": l["url"], "credit": _credit(l), "tier": l.get("reliability_tier", "C"),
                           "post_uri": l.get("post_uri", "")})
    event["videos"] = videos[:4]
    # A post with a photo or video from the scene that the news site can embed (official embed, not a copy).
    posts = [l for l in leads if l.get("has_media") and (l.get("post_uri") or "t.me/" in (l.get("url") or ""))]
    if posts:
        p = posts[0]
        event["scene_post"] = {"url": p["url"], "credit": _credit(p), "tier": p.get("reliability_tier", "C"),
                               "post_uri": p.get("post_uri", ""), "video": bool(p.get("has_video"))}


def og_image(url: str) -> str:
    """The preview photo (og:image / twitter:image) of an article. Empty when there is none."""
    page = wrm_sources.download(url, {"Accept": "text/html"})[:MAX_PAGE_BYTES].decode("utf-8", errors="replace")
    final = url
    for tag in _OG.findall(page):
        m = _CONTENT.search(tag)
        if m:
            img = urljoin(final, html.unescape(m.group(1).strip()))
            if _good(img):
                return img
    return ""


def _lookup(url: str) -> str:
    try:
        return og_image(url)
    except Exception:  # noqa: BLE001 - a missing photo must never stop the scan
        return ""


def add_media(events: list[dict], state: dict, now: datetime, lookups: int = MAX_LOOKUPS_PER_RUN) -> int:
    """Gives events a photo. `events` must be sorted most important first. Returns the number of lookups."""
    cache: dict = state.setdefault("og_images", {})
    cutoff = wrm_sources.to_iso(now - timedelta(days=CACHE_KEEP_DAYS))
    for k in [k for k, v in cache.items() if v.get("at", "") < cutoff]:
        del cache[k]

    for e in events:
        pick(e)
    todo: dict[str, dict] = {}
    for e in events:
        if e.get("media"):
            continue
        cands = sorted((l for l in e.get("leads", []) if (l.get("url") or "").startswith("http")
                        and not any(h in wrm_sources.domain_of(l["url"]) for h in NO_LOOKUP_HOSTS)),
                       key=lambda l: TIER_RANK.get(l.get("reliability_tier", "C"), 2))
        for l in cands[:2]:
            hit = cache.get(l["url"])
            if hit is not None:
                if hit.get("img"):
                    l["image"] = hit["img"]
            elif len(todo) < lookups:
                todo[l["url"]] = l
    if todo:
        with ThreadPoolExecutor(max_workers=8) as pool:
            for url, img in zip(todo, pool.map(_lookup, list(todo))):
                cache[url] = {"img": img, "at": wrm_sources.to_iso(now)}
                if img:
                    todo[url]["image"] = img
    for e in events:
        if not e.get("media"):
            pick(e)
    return len(todo)
