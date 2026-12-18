"""
WRM 0.3 - source readers.

Every reader takes (source, discovered_at) and returns a list of "leads" (dicts).
A lead is one headline / post / alert from one source. Nothing here is verified.
"""
from __future__ import annotations

import html
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

MAX_AGE_HOURS = 48
REQUEST_TIMEOUT_SECONDS = 30
USER_AGENT = "WorldRealityMonitorPrototype/0.3 (news discovery research prototype)"

GDELT_MAX_RECORDS = 75
GDELT_TIME_SPAN = "24h"
GDELT_SECONDS_BETWEEN_REQUESTS = 6
GDELT_MAX_RETRIES = 1   # GDELT is re-tried at the next interval anyway
GDELT_RETRY_WAIT_SECONDS = 20

GDELT_TOPICS = {
    "conflict_security": '(war OR conflict OR airstrike OR missile OR drone OR "front line" OR ceasefire)',
    "geopolitics": '(NATO OR "European Union" OR sanctions OR diplomacy OR summit OR "foreign minister")',
    "disasters": '(earthquake OR flood OR wildfire OR cyclone OR explosion OR collapse)',
    "politics": '(election OR parliament OR government OR referendum OR coup)',
    "economy": '(inflation OR "central bank" OR oil OR gas OR trade OR recession OR tariff)',
}


class GdeltBlocked(Exception):
    """GDELT keeps refusing our requests (HTTP 429)."""


class SourceNotConfigured(Exception):
    """The source needs a setting (for example a free login) that is missing."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def download(url: str, headers: dict | None = None, data: bytes | None = None) -> bytes:
    h = {"User-Agent": USER_AGENT}
    if headers:
        h.update(headers)
    req = Request(url, headers=h, data=data)
    with urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as response:
        return response.read()


def to_iso(dt: datetime | None) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_date(text: str) -> datetime | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        dt = parsedate_to_datetime(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        return datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def strip_html(text: str) -> str:
    text = re.sub(r"<br\s*/?>", " ", text or "", flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def short_title(text: str, limit: int = 160) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut + " …"


def domain_of(url: str) -> str:
    host = urlparse(url or "").netloc.lower()
    return host[4:] if host.startswith("www.") else host


def too_old(published: datetime | None) -> bool:
    if published is None:
        return False
    return published < datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)


def make_lead(source: dict, title: str, url: str, published: datetime | None,
              discovered_at: str, extra: dict | None = None) -> dict:
    lead = {
        "topic": source.get("topic", "general_news"),
        "title": short_title(title),
        "url": (url or "").strip(),
        "publisher": source.get("publisher", ""),
        "source_name": source.get("name", ""),
        "source_type": source.get("source_type", ""),
        "reliability_tier": source.get("reliability_tier", "C"),
        "source_country": source.get("country", ""),
        "language": source.get("language", ""),
        "published_date": to_iso(published),
        "discovery_date": discovered_at,
        "discovery_source": source.get("name", ""),
        "linked_url": "",
    }
    if extra:
        lead.update(extra)
    return lead


# ---------------------------------------------------------------------------
# GDELT
# ---------------------------------------------------------------------------
def _gdelt_topic(source: dict, topic: str, query: str, discovered_at: str) -> list[dict]:
    params = {"query": query, "mode": "ArtList", "format": "json",
              "maxrecords": str(GDELT_MAX_RECORDS), "timespan": GDELT_TIME_SPAN, "sort": "DateDesc"}
    url = source["url"] + "?" + urlencode(params)
    body = ""
    for attempt in range(GDELT_MAX_RETRIES + 1):
        try:
            body = download(url).decode("utf-8", errors="replace")
            break
        except HTTPError as exc:
            if exc.code != 429:
                raise
            if attempt == GDELT_MAX_RETRIES:
                raise GdeltBlocked()
            wait = GDELT_RETRY_WAIT_SECONDS * (attempt + 1)
            print(f"[WAIT]   GDELT: te veel verzoeken; nieuwe poging {attempt + 1}/{GDELT_MAX_RETRIES} over {wait}s")
            time.sleep(wait)
    if "limit requests" in body.lower():
        raise GdeltBlocked()
    payload = json.loads(body) if body.strip() else {}
    if not isinstance(payload, dict) or "articles" not in payload:
        return []
    leads = []
    for art in payload["articles"]:
        title, link = art.get("title") or "", art.get("url") or ""
        if not title.strip() or not link.strip():
            continue
        lead = make_lead(source, title, link, parse_date(art.get("seendate", "")), discovered_at)
        lead.update({
            "topic": topic,
            "publisher": art.get("domain") or domain_of(link),
            "source_country": art.get("sourcecountry") or "",
            "language": art.get("language") or "",
            "reliability_tier": "C",   # unknown publisher until we classify it
            "via_aggregator": True,
        })
        if str(art.get("socialimage", "")).startswith("https://"):
            lead["image"] = art["socialimage"]   # the article's own preview photo (og:image)
        leads.append(lead)
    return leads


def read_gdelt(source: dict, discovered_at: str) -> list[dict]:
    leads: list[dict] = []
    for i, (topic, query) in enumerate(GDELT_TOPICS.items()):
        if i:
            time.sleep(GDELT_SECONDS_BETWEEN_REQUESTS)
        try:
            leads.extend(_gdelt_topic(source, topic, query, discovered_at))
        except GdeltBlocked:
            if not leads:
                raise
            break
    return leads


# ---------------------------------------------------------------------------
# RSS / Atom (news sites, UN, ReliefWeb, GDACS, tsunami.gov, Mastodon, Google News)
# ---------------------------------------------------------------------------
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _child(el: ET.Element, *names: str) -> ET.Element | None:
    for c in el:
        if _local(c.tag) in names:
            return c
    return None


def _child_text(el: ET.Element, *names: str) -> str:
    for c in el:
        if _local(c.tag) in names and c.text and c.text.strip():
            return c.text.strip()
    return ""


def _item_link(el: ET.Element) -> str:
    for c in el:
        if _local(c.tag) == "link":
            if c.text and c.text.strip():
                return c.text.strip()
            href = c.attrib.get("href", "")
            if href and c.attrib.get("rel", "alternate") == "alternate":
                return href
    return _child_text(el, "guid", "id")


_IMG_EXT = re.compile(r"\.(jpe?g|png|webp|gif)(\?|$)", re.I)
_IMG_TAG = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']", re.I)


def _item_image(item: ET.Element) -> str:
    """Photo that the publisher attached to a feed item (media:content, media:thumbnail,
    enclosure or an <img> in the description). Only a link: never copied or stored."""
    best, best_w = "", -1
    for el in item.iter():
        tag = _local(el.tag)
        url = el.attrib.get("url", "")
        if tag in ("content", "thumbnail") and url:
            kind = (el.attrib.get("medium", "") + " " + el.attrib.get("type", "")).lower()
            if tag == "content" and kind.strip() and "image" not in kind:
                continue
            if tag == "content" and not kind.strip() and not _IMG_EXT.search(url):
                continue
        elif tag == "enclosure" and url and (el.attrib.get("type", "").lower().startswith("image")
                                             or _IMG_EXT.search(url)):
            pass
        else:
            continue
        try:
            w = int(el.attrib.get("width") or 0)
        except ValueError:
            w = 0
        if url.startswith("https://") and w > best_w:
            best, best_w = url, w
    if not best:
        m = _IMG_TAG.search(_child_text(item, "description", "summary", "content", "encoded"))
        if m and m.group(1).startswith("https://"):
            best = html.unescape(m.group(1))
    # BBC sends 240px thumbnails; the same picture exists in a bigger size.
    return re.sub(r"(ichef\.bbci\.co\.uk/(?:ace/standard|news))/\d{2,4}/", r"\1/976/", best)


def parse_feed(raw: bytes, source: dict, discovered_at: str) -> list[dict]:
    root = ET.fromstring(raw)
    leads = []
    for item in (el for el in root.iter() if _local(el.tag) in ("item", "entry")):
        title = strip_html(_child_text(item, "title"))
        if not title:  # Mastodon and some alert feeds have no title, only a description
            title = strip_html(_child_text(item, "description", "summary", "content"))
        link = _item_link(item)
        if not title or not link:
            continue
        published = parse_date(_child_text(item, "pubdate", "published", "updated", "date"))
        if too_old(published):
            continue
        lead = make_lead(source, title, link, published, discovered_at)
        image = _item_image(item)
        if image:
            lead["image"] = image
        # Aggregators (Google News) name the real publisher in <source>. Use it, so we do
        # not count "Google News" as one source when it relays ten different outlets.
        src = _child(item, "source")
        if source.get("aggregator") and src is not None and (src.text or "").strip():
            lead["publisher"] = src.text.strip()
            lead["via_aggregator"] = True
            lead["reliability_tier"] = source.get("reliability_tier", "C")
            suffix = " - " + src.text.strip()
            if lead["title"].endswith(suffix):
                lead["title"] = lead["title"][: -len(suffix)]
        leads.append(lead)
    return leads


def read_rss(source: dict, discovered_at: str) -> list[dict]:
    return parse_feed(download(source["url"]), source, discovered_at)


def read_google_news(source: dict, discovered_at: str) -> list[dict]:
    """One Google News RSS search per query in source['queries']."""
    leads = []
    for q in source.get("queries", []):
        url = ("https://news.google.com/rss/search?q=" + quote(q + " when:1d")
               + "&hl=" + source.get("hl", "en-US") + "&gl=" + source.get("gl", "US")
               + "&ceid=" + source.get("ceid", "US:en"))
        topic_source = dict(source, topic=source.get("topic_by_query", {}).get(q, source.get("topic", "general_news")))
        leads.extend(parse_feed(download(url), topic_source, discovered_at))
        time.sleep(1)
    return leads


# ---------------------------------------------------------------------------
# Official scientific data
# ---------------------------------------------------------------------------
def read_usgs_geojson(source: dict, discovered_at: str) -> list[dict]:
    data = json.loads(download(source["url"]).decode("utf-8"))
    leads = []
    for f in data.get("features", []):
        p = f.get("properties", {})
        coords = (f.get("geometry") or {}).get("coordinates") or [None, None]
        if not p.get("title") or not p.get("url"):
            continue
        when = datetime.fromtimestamp(p["time"] / 1000, tz=timezone.utc) if p.get("time") else None
        leads.append(make_lead(source, p["title"], p["url"], when, discovered_at, {
            "magnitude": p.get("mag"), "place": p.get("place") or "",
            "lon": coords[0], "lat": coords[1],
            "event_time": to_iso(when),
            "alert_level": p.get("alert") or "", "tsunami_flag": p.get("tsunami"),
            "data_status": p.get("status") or "",
        }))
    return leads


def read_emsc(source: dict, discovered_at: str) -> list[dict]:
    """EMSC (European-Mediterranean Seismological Centre), FDSN GeoJSON. Often faster than USGS for Europe."""
    data = json.loads(download(source["url"]).decode("utf-8"))
    leads = []
    for f in data.get("features", []):
        p = f.get("properties", {})
        when = parse_date(p.get("time", ""))
        if too_old(when):
            continue
        region = (p.get("flynn_region") or "").title()
        mag = p.get("mag")
        unid = p.get("unid") or f.get("id") or ""
        title = f"M {mag} - {region}" if mag is not None else region
        url = f"https://www.seismicportal.eu/eventdetails.html?unid={unid}"
        leads.append(make_lead(source, title, url, when, discovered_at, {
            "magnitude": mag, "place": region, "lat": p.get("lat"), "lon": p.get("lon"),
            "event_time": to_iso(when), "data_status": p.get("evtype") or "",
        }))
    return leads


def read_eonet(source: dict, discovered_at: str) -> list[dict]:
    """NASA EONET: wildfires, storms, volcanoes, floods, from satellite-based sources."""
    data = json.loads(download(source["url"]).decode("utf-8"))
    leads = []
    for ev in data.get("events", []):
        geoms = ev.get("geometry") or []
        last = geoms[-1] if geoms else {}
        when = parse_date(last.get("date", ""))
        if too_old(when):
            continue
        srcs = ev.get("sources") or []
        url = (srcs[0].get("url") if srcs else "") or ev.get("link", "")
        coords = last.get("coordinates") if last.get("type") == "Point" else None
        cats = ", ".join(c.get("title", "") for c in ev.get("categories", []))
        leads.append(make_lead(source, f"{ev.get('title', '')} ({cats})", url, when, discovered_at, {
            "lon": coords[0] if coords else None, "lat": coords[1] if coords else None,
        }))
    return leads


# ---------------------------------------------------------------------------
# Social media: Bluesky, Telegram (public channels)
# ---------------------------------------------------------------------------
def _bsky_post_to_lead(source: dict, post: dict, discovered_at: str) -> dict | None:
    record = post.get("record") or {}
    text = record.get("text") or ""
    handle = (post.get("author") or {}).get("handle", "")
    rkey = (post.get("uri") or "").rsplit("/", 1)[-1]
    if not text and not post.get("embed"):
        return None
    external = ((post.get("embed") or {}).get("external") or {})
    title = text or external.get("title", "")
    when = parse_date(record.get("createdAt", ""))
    if too_old(when):
        return None
    lead = make_lead(source, title, f"https://bsky.app/profile/{handle}/post/{rkey}", when, discovered_at)
    lead["publisher"] = source.get("publisher") or handle
    lead["account"] = handle
    lead["linked_url"] = external.get("uri", "")
    if external.get("title") and len(text) < 40:
        lead["title"] = short_title(f"{text} {external['title']}".strip())
    lead["post_uri"] = post.get("uri", "")   # at://did/app.bsky.feed.post/rkey, for the official embed
    lead.update(_bsky_media(post.get("embed") or {}))
    return lead


def _bsky_media(embed: dict) -> dict:
    """Photo or video in a Bluesky post (or the preview photo of the link it shares)."""
    kind = embed.get("$type", "")
    if kind.startswith("app.bsky.embed.recordWithMedia"):
        return _bsky_media(embed.get("media") or {})
    if kind.startswith("app.bsky.embed.images"):
        imgs = embed.get("images") or []
        if imgs:
            return {"image": imgs[0].get("fullsize") or imgs[0].get("thumb", ""), "has_media": True,
                    "image_alt": (imgs[0].get("alt") or "")[:200]}
    if kind.startswith("app.bsky.embed.video"):
        return {"image": embed.get("thumbnail", ""), "has_media": True, "has_video": True}
    if kind.startswith("app.bsky.embed.external"):
        thumb = (embed.get("external") or {}).get("thumb", "")
        if thumb:
            return {"image": thumb}
    return {}


def read_bluesky_accounts(source: dict, discovered_at: str) -> list[dict]:
    """Latest posts of chosen Bluesky accounts. Public endpoint, no login needed."""
    leads = []
    for acc in source.get("accounts", []):
        handle = acc["handle"] if isinstance(acc, dict) else acc
        url = ("https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?"
               + urlencode({"actor": handle, "limit": "30", "filter": "posts_no_replies"}))
        try:
            data = json.loads(download(url).decode("utf-8"))
        except HTTPError as exc:
            print(f"[WARN]   Bluesky {handle}: HTTP {exc.code}")
            continue
        acc_source = dict(source)
        if isinstance(acc, dict):
            acc_source.update({k: v for k, v in acc.items() if k != "handle"})
        for item in data.get("feed", []):
            if item.get("reason"):  # a repost: skip, it is not this account's own report
                continue
            lead = _bsky_post_to_lead(acc_source, item.get("post") or {}, discovered_at)
            if lead:
                leads.append(lead)
    return leads


def read_bluesky_search(source: dict, discovered_at: str) -> list[dict]:
    """Keyword search over all of Bluesky. Needs a FREE Bluesky account + app password,
    set as environment variables BSKY_HANDLE and BSKY_APP_PASSWORD (see LEESMIJ)."""
    handle, password = os.environ.get("BSKY_HANDLE"), os.environ.get("BSKY_APP_PASSWORD")
    if not handle or not password:
        raise SourceNotConfigured("BSKY_HANDLE / BSKY_APP_PASSWORD niet ingesteld")
    login = json.dumps({"identifier": handle, "password": password}).encode()
    session = json.loads(download("https://bsky.social/xrpc/com.atproto.server.createSession",
                                  {"Content-Type": "application/json"}, login))
    auth = {"Authorization": "Bearer " + session["accessJwt"]}
    leads = []
    for q in source.get("queries", []):
        url = "https://bsky.social/xrpc/app.bsky.feed.searchPosts?" + urlencode(
            {"q": q, "sort": "latest", "limit": "50"})
        data = json.loads(download(url, auth).decode("utf-8"))
        for post in data.get("posts", []):
            lead = _bsky_post_to_lead(source, post, discovered_at)
            if lead:
                lead["publisher"] = lead["account"]   # random accounts: each is its own origin
                leads.append(lead)
        time.sleep(1)
    return leads


_TG_BLOCK = re.compile(r'<div class="tgme_widget_message [^"]*"[^>]*data-post="([^"]+)"(.*?)(?=<div class="tgme_widget_message [^"]*"[^>]*data-post=|\Z)', re.S)
_TG_TEXT = re.compile(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', re.S)
_TG_TIME = re.compile(r'<time[^>]*datetime="([^"]+)"')
_TG_PHOTO = re.compile(r'class="tgme_widget_message_(?:photo_wrap|video_thumb)[^"]*"[^>]*background-image:url\([\'"]?(https://[^\'")]+)')


def parse_telegram_page(page: str, source: dict, channel: str, discovered_at: str) -> list[dict]:
    leads = []
    for post_id, body in _TG_BLOCK.findall(page):
        m = _TG_TEXT.search(body)
        text = strip_html(m.group(1)) if m else ""
        if not text:
            continue  # photo/video without caption: nothing to group on
        t = _TG_TIME.search(body)
        when = parse_date(t.group(1)) if t else None
        if too_old(when):
            continue
        lead = make_lead(source, text, f"https://t.me/{post_id}", when, discovered_at)
        lead["publisher"] = "telegram:" + channel
        lead["account"] = channel
        lead["has_media"] = "tgme_widget_message_photo" in body or "<video" in body or "message_video" in body
        lead["has_video"] = "<video" in body or "message_video" in body
        p = _TG_PHOTO.search(body)
        if p:
            lead["image"] = html.unescape(p.group(1))
        leads.append(lead)
    return leads


def read_telegram(source: dict, discovered_at: str) -> list[dict]:
    """Public Telegram channels through the public web preview (t.me/s/<channel>). No login."""
    leads = []
    for ch in source.get("channels", []):
        name = ch["channel"] if isinstance(ch, dict) else ch
        ch_source = dict(source)
        if isinstance(ch, dict):
            ch_source.update({k: v for k, v in ch.items() if k != "channel"})
        try:
            page = download(f"https://t.me/s/{name}").decode("utf-8", errors="replace")
        except HTTPError as exc:
            print(f"[WARN]   Telegram {name}: HTTP {exc.code}")
            continue
        found = parse_telegram_page(page, ch_source, name, discovered_at)
        if not found:
            print(f"[WARN]   Telegram {name}: geen berichten gevonden (bestaat het kanaal? openbaar?)")
        leads.extend(found)
        time.sleep(2)
    return leads


READERS = {
    "gdelt_doc": read_gdelt,
    "rss": read_rss,
    "google_news": read_google_news,
    "usgs_geojson": read_usgs_geojson,
    "emsc": read_emsc,
    "eonet": read_eonet,
    "bluesky_accounts": read_bluesky_accounts,
    "bluesky_search": read_bluesky_search,
    "telegram": read_telegram,
}
