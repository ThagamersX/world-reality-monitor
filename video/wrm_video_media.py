"""
Globe Watch Now video - real pictures we are ALLOWED to use, best first.

1. Pictures OF THE EVENT itself
   - Earthquakes: the USGS ShakeMap of that quake (US government work, public domain).
   - Fires, storms, floods, volcanoes, ice, dust (NASA EONET and other events with a measured
     location): the satellite picture of that place on that day (NASA GIBS / Worldview, public domain).
   - Photos attached by a source that publishes in the public domain (US government sites such
     as nasa.gov, noaa.gov, usgs.gov, fema.gov, dvidshub.net).
   - Photos uploaded to Wikimedia Commons AFTER the event started, matching the place and the kind of
     event, with a free licence (public domain, CC0, CC BY).
2. ARCHIVE pictures of the place or the kind of event (Wikimedia Commons, same licences), marked
   "File photo" in the video so viewers are not misled.

0. FOOTAGE AND PHOTOS FROM THE SOURCES THEMSELVES (on by default, the founder's choice, 18 Dec 2026):
   videos and photos in the Telegram and Bluesky posts the scanner found, and the photo of the news
   articles. Each one gets a clear on-screen credit ("Video: @channel / Telegram"), plus
   "unverified" when it comes from a channel we do not trust as a source (tier C/D).
   LEGAL NOTE: a credit is not permission. This relies on the news-reporting / quotation exceptions
   in copyright law, and owners (especially photo agencies such as Getty, AP, Reuters, AFP) can still
   claim or block a video. Switch off with WRM_BRONBEELDEN=0 (all) or WRM_NIEUWSFOTOS=0 (only the
   photos of news sites, the most claimed ones).
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
CACHE = HERE / "cache" / "media"
API = "https://commons.wikimedia.org/w/api.php"
GIBS_WMS = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"
USGS_DETAIL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/detail/{id}.geojson"
USER_AGENT = "news-video-maker/0.4 (python urllib)"
TIMEOUT = 25
MIN_WIDTH = 800
MAX_BYTES = 60 * 1024 * 1024

# US federal government works are in the public domain (17 U.S.C. 105).
PD_DOMAINS = ("nasa.gov", "usgs.gov", "noaa.gov", "weather.gov", "fema.gov", "dvidshub.net", "defense.gov",
              "army.mil", "navy.mil", "af.mil", "marines.mil", "uscg.mil", "state.gov", "nps.gov", "fws.gov",
              "usda.gov", "nih.gov", "cdc.gov")

# Words in a file name that mean "not a useful photo" or "not suitable".
SKIP_WORDS = re.compile(
    r"\b(map|maps|locator|location|flag|logo|coat of arms|emblem|seal|diagram|chart|graph|plot|icon|"
    r"poster|stamp|banknote|coin|signature|scan|page|document|svg|screenshot|"
    r"dead|death|corpse|body|bodies|victim|victims|blood|injured|wounded|funeral)\b", re.I)

EVENT_WORDS = [  # English words in headlines -> what to search for
    ("earthquake", "earthquake"), ("quake", "earthquake"), ("tsunami", "tsunami"), ("flood", "flood"),
    ("wildfire", "wildfire"), ("bushfire", "wildfire"), ("fire", "fire"), ("volcano", "volcano"),
    ("eruption", "volcano"), ("hurricane", "hurricane"), ("typhoon", "typhoon"), ("cyclone", "cyclone"),
    ("storm", "storm"), ("landslide", "landslide"), ("drought", "drought"), ("heatwave", "heat wave"),
    ("snow", "snow"), ("sea and lake ice", "ice"), ("dust", "dust storm"),
    ("protest", "protest"), ("election", "election"), ("parliament", "parliament"), ("summit", "summit"),
    ("refugee", "refugees"), ("migrants", "migrants"), ("strike", "strike"),
]
SATELLITE_WORDS = {"wildfire", "fire", "volcano", "hurricane", "typhoon", "cyclone", "storm", "flood",
                   "drought", "snow", "ice", "dust storm"}


USE_SOURCE_MEDIA = os.environ.get("WRM_BRONBEELDEN", "1") != "0"
USE_NEWS_PHOTOS = os.environ.get("WRM_NIEUWSFOTOS", "1") != "0"
CLIP_SECONDS = 15                     # never take more than this from someone else's video
TIER_ORDER = "ABCD"

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _get(url: str, fetch=None) -> bytes:
    if fetch:
        return fetch(url)
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=TIMEOUT) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("too big")
    return data


def _get_json(url: str, fetch=None) -> dict:
    return json.loads(_get(url, fetch).decode("utf-8"))


def _parse_time(s: str) -> datetime | None:
    """Accepts '2026-12-15T10:02:00Z', '2026-12-15 10:02:00', EXIF '2026:12:15 10:02:00' or '2026-12-15'."""
    s = (s or "").strip().replace("Z", "+00:00")
    if not s:
        return None
    if re.match(r"\d{4}:\d{2}:\d{2}", s):
        s = s[:10].replace(":", "-") + s[10:]
    for candidate in (s, s[:19], s[:10]):
        try:
            t = datetime.fromisoformat(candidate)
            return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def event_time(ev: dict) -> datetime:
    for l in ev.get("leads", []):
        t = _parse_time(l.get("event_time") or "")
        if t:
            return t
    return _parse_time(ev.get("first_seen", "")) or datetime.now(timezone.utc)


def _cache_path(url: str, ext: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    return CACHE / (hashlib.sha1(url.encode()).hexdigest()[:16] + ext)


def _save(url: str, data: bytes, ext: str) -> Path:
    p = _cache_path(url, ext)
    p.write_bytes(data)
    return p


def picture_ok(data: bytes, min_w: int = 600) -> bool:
    """Not empty, not all black / all white / all one colour (e.g. satellite image without data)."""
    try:
        from PIL import Image, ImageStat
        with Image.open(io.BytesIO(data)) as im:
            if im.width < min_w:
                return False
            st = ImageStat.Stat(im.convert("L").resize((200, 200)))
            return 18 < st.mean[0] < 235 and st.stddev[0] > 12
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------------------
# Licences (Wikimedia Commons)
# ---------------------------------------------------------------------------
def _val(meta: dict, key: str) -> str:
    return str((meta.get(key) or {}).get("value") or "")


def _plain(htmltext: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", htmltext))).strip()


def license_ok(meta: dict, allow_sa: bool = False) -> bool:
    lic = (_val(meta, "License") or "").lower()
    short = (_val(meta, "LicenseShortName") or "").lower()
    if _val(meta, "NonFree") or _val(meta, "Restrictions"):
        return False   # e.g. trademarks, personality rights
    parts = re.split(r"[-\s]", lic)
    if "nc" in parts or "nd" in parts:
        return False
    if lic.startswith(("pd", "cc0")) or "public domain" in short or short.startswith("cc0"):
        return True
    if lic.startswith("cc-by-sa") or short.startswith("cc by-sa"):
        return allow_sa
    return lic.startswith("cc-by") or short.startswith("cc by")


def commons_credit(meta: dict) -> str:
    artist = _plain(_val(meta, "Artist"))[:50] or "unknown author"
    lic = _val(meta, "LicenseShortName") or "Public domain"
    return f"{artist} / {lic} / Wikimedia Commons"


# ---------------------------------------------------------------------------
# 1. Pictures of the event
# ---------------------------------------------------------------------------
def usgs_shakemap(ev: dict, fetch=None) -> list[dict]:
    for l in ev.get("leads", []):
        m = re.search(r"earthquake\.usgs\.gov/earthquakes/eventpage/([a-z0-9]+)", l.get("url", ""))
        if not m:
            continue
        try:
            detail = _get_json(USGS_DETAIL.format(id=m.group(1)), fetch)
            sm = (((detail.get("properties") or {}).get("products") or {}).get("shakemap") or [{}])[0]
            url = ((sm.get("contents") or {}).get("download/intensity.jpg") or {}).get("url")
            if not url:
                return []
            data = _get(url, fetch)
            if not picture_ok(data, 400):
                return []
            return [{"kind": "photo", "fit": "contain", "label": "event", "title": "USGS ShakeMap",
                     "path": str(_save(url, data, ".jpg")), "page": l["url"],
                     "credit": "Graphic: USGS ShakeMap (public domain)", "license": "Public domain"}]
        except Exception:  # noqa: BLE001
            return []
    return []


def satellite(ev: dict, loc: dict | None, what: str, fetch=None, when: datetime | None = None) -> list[dict]:
    """True-colour satellite picture of the place on the day (NASA GIBS, public domain)."""
    if not loc or not loc.get("exact") or what not in SATELLITE_WORDS:
        return []
    import math
    when = when or event_time(ev)
    # Today's picture is often not ready yet: try the event day, then the day before.
    days = [when.date(), (when - timedelta(days=1)).date()]
    lat, lon = float(loc["lat"]), float(loc["lon"])
    d_lon = 2.6
    d_lat = d_lon * (1920 / 1080) * max(0.3, math.cos(math.radians(lat)))
    bbox = f"{lat - d_lat / 2:.4f},{lon - d_lon / 2:.4f},{lat + d_lat / 2:.4f},{lon + d_lon / 2:.4f}"
    layers = "VIIRS_NOAA20_CorrectedReflectance_TrueColor"
    if what in ("wildfire", "fire"):
        layers += ",VIIRS_NOAA20_Thermal_Anomalies_375m_All"
    for day in days:
        params = {"SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.3.0", "LAYERS": layers,
                  "CRS": "EPSG:4326", "BBOX": bbox, "WIDTH": 1080, "HEIGHT": 1920, "FORMAT": "image/jpeg",
                  "TIME": day.isoformat()}
        url = f"{GIBS_WMS}?{urlencode(params)}"
        try:
            data = _get(url, fetch)
        except Exception:  # noqa: BLE001
            continue
        if picture_ok(data):
            return [{"kind": "photo", "fit": "cover", "label": "event", "title": f"Satellite {day}",
                     "path": str(_save(url, data, ".jpg")), "page": "https://worldview.earthdata.nasa.gov",
                     "credit": f"Satellite image: NASA Worldview, {day:%d %b %Y}", "license": "Public domain"}]
    return []


def _pd_host(host: str) -> bool:
    return any(host == d or host.endswith("." + d) for d in PD_DOMAINS)


def public_domain_source_photos(ev: dict, fetch=None) -> list[dict]:
    out = []
    for l in ev.get("leads", []):
        img = l.get("image") or ""
        if not img.startswith("https://") or not _pd_host(urlparse(img).hostname or ""):
            continue
        try:
            data = _get(img, fetch)
        except Exception:  # noqa: BLE001
            continue
        if picture_ok(data):
            pub = l.get("publisher") or urlparse(img).hostname
            out.append({"kind": "photo", "fit": "cover", "label": "event", "title": l.get("title", "")[:80],
                        "path": str(_save(img, data, ".jpg")), "page": l.get("url", ""),
                        "credit": f"Photo: {pub} (US government, public domain)", "license": "Public domain"})
    return out[:2]


def copyrighted_source_photos(ev: dict) -> list[dict]:
    """Photos in the sources that are NOT in the video (source media switched off). Listed in the review screen."""
    if USE_SOURCE_MEDIA and USE_NEWS_PHOTOS:
        return []
    out, seen = [], set()
    for l in ev.get("leads", []):
        img = l.get("image") or ""
        if not img or img in seen or _pd_host(urlparse(img).hostname or ""):
            continue
        seen.add(img)
        out.append({"image": img, "page": l.get("url", ""), "publisher": l.get("publisher") or ""})
    return out[:6]


# ---------------------------------------------------------------------------
# Wikimedia Commons (recent = event photos, older = archive)
# ---------------------------------------------------------------------------
def commons_search(query: str, kind: str = "photo", limit: int = 20, allow_sa: bool = False, fetch=None,
                   newest_first: bool = False) -> list[dict]:
    filetype = "bitmap" if kind == "photo" else "video"
    params = {
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"{query} filetype:{filetype}", "gsrlimit": limit,
    }
    if newest_first:
        params["gsrsort"] = "create_timestamp_desc"
    if kind == "photo":
        params.update({"prop": "imageinfo", "iiprop": "url|size|mime|extmetadata|timestamp", "iiurlwidth": 1600})
    else:
        params.update({"prop": "videoinfo", "viprop": "url|size|mime|extmetadata|derivatives|timestamp"})
    data = _get_json(f"{API}?{urlencode(params)}", fetch)
    pages = sorted((data.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 999))
    out = []
    for p in pages:
        info = (p.get("imageinfo") or p.get("videoinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        title = p.get("title", "")
        if SKIP_WORDS.search(title.replace("_", " ")) or not license_ok(meta, allow_sa):
            continue
        if kind == "photo":
            if (info.get("width") or 0) < MIN_WIDTH or not info.get("mime", "").startswith("image/"):
                continue
            url = info.get("thumburl") or info.get("url")
        else:
            url = _pick_derivative(info)
        if not url:
            continue
        taken = _parse_time(_plain(_val(meta, "DateTimeOriginal")))
        out.append({"kind": kind, "title": title, "url": url, "page": info.get("descriptionurl", ""),
                    "credit": commons_credit(meta), "license": _val(meta, "LicenseShortName"),
                    "uploaded": info.get("timestamp", ""), "taken": taken.isoformat() if taken else ""})
    return out


def _pick_derivative(info: dict) -> str:
    """A small web version (about 480-720p) of a Commons video."""
    best, best_h = "", 0
    for d in info.get("derivatives") or []:
        h = int(d.get("height") or 0)
        if 360 <= h <= 720 and h > best_h and ("webm" in d.get("type", "") or "mp4" in d.get("type", "")):
            best, best_h = d.get("src", ""), h
    return best


def is_recent(item: dict, start: datetime) -> bool:
    """Uploaded after the event started, and (if known) taken after it started: likely a photo OF the event."""
    up = _parse_time(item.get("uploaded", ""))
    taken = _parse_time(item.get("taken", ""))
    if not up or up < start - timedelta(hours=12):
        return False
    return taken is None or taken >= start - timedelta(days=1)


def what_and_place(ev: dict, loc: dict | None) -> tuple[str, str]:
    text = " ".join([ev.get("headline", "")] + [l.get("title", "") for l in ev.get("leads", [])[:5]]).lower()
    what = next((w for k, w in EVENT_WORDS if re.search(rf"\b{k}", text)), "")
    place = ""
    if loc:
        place = loc.get("label") or ""
        m = re.search(r"\bof ([^,]+),\s*(.+)$", place)          # "12 km NE of Malatya, Turkey"
        place = f"{m.group(1)} {m.group(2)}" if m else place
    return what, place


def queries_for(ev: dict, loc: dict | None) -> list[str]:
    what, place = what_and_place(ev, loc)
    qs = []
    if place and what:
        qs.append(f"{place} {what}")
    if place:
        qs.append(place)
    if what and not place:
        qs.append(what)
    return qs


def download(item: dict, fetch_bytes=None) -> Path | None:
    ext = ".jpg" if item["kind"] == "photo" else (".webm" if "webm" in item["url"] else ".mp4")
    path = _cache_path(item["url"], ext)
    if path.exists() and path.stat().st_size > 0:
        return path
    try:
        data = _get(item["url"], fetch_bytes)
        if item["kind"] == "photo" and not picture_ok(data, 500):
            return None
        path.write_bytes(data)
        return path
    except Exception:  # noqa: BLE001
        return None


def commons_media(ev: dict, loc: dict | None, max_photos: int = 3, want_video: bool = True,
                  allow_sa: bool = False, fetch=None, fetch_bytes=None) -> list[dict]:
    """Commons photos/clips: recent ones count as event photos, the rest as archive ('File photo')."""
    start = event_time(ev)
    found: list[dict] = []
    seen = set()
    for q in queries_for(ev, loc):
        for kind in (["video"] if want_video else []) + ["photo"]:
            if kind == "video" and any(m["kind"] == "video" for m in found):
                continue
            for newest in (True, False):          # first look for NEW uploads (the event itself)
                try:
                    results = commons_search(q, kind, allow_sa=allow_sa, fetch=fetch, newest_first=newest)
                except Exception as exc:  # noqa: BLE001 - no internet, API change, ...
                    print(f"[WARN] Wikimedia Commons zoeken mislukt ({type(exc).__name__}).")
                    return found
                for item in results:
                    if item["title"] in seen:
                        continue
                    recent = is_recent(item, start)
                    if newest and not recent:
                        continue   # the newest-first pass is only for event photos
                    n_kind = sum(1 for m in found if m["kind"] == kind)
                    if (kind == "video" and n_kind >= 1) or (kind == "photo" and n_kind >= max_photos):
                        break
                    path = download(item, fetch_bytes)
                    if not path:
                        continue
                    seen.add(item["title"])
                    label = "event" if recent else "archive"
                    prefix = ("Photo: " if kind == "photo" else "Video: ") if recent else \
                        ("File photo: " if kind == "photo" else "File footage: ")
                    found.append(dict(item, path=str(path), query=q, label=label, fit="cover",
                                      credit=prefix + item["credit"]))
        if sum(1 for m in found if m["kind"] == "photo") >= max_photos:
            break
    return found


# ---------------------------------------------------------------------------
# 0. Footage and photos from the sources (Telegram, Bluesky, news articles)
# ---------------------------------------------------------------------------
_TG_VIDEO = re.compile(r'<video[^>]+src="([^"]+)"')
_TG_TEXT = re.compile(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>', re.S)
_TG_OWNER = re.compile(r'class="tgme_widget_message_owner_name"[^>]*>(?:<span[^>]*>)?(.*?)<', re.S)
X_STATUS = re.compile(r"https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/(\w+)/status/(\d+)")
FXTWITTER = "https://api.fxtwitter.com/status/{id}"
_TG_PHOTO = re.compile(r"tgme_widget_message_photo_wrap[^>]+background-image:url\('([^']+)'\)")
BSKY_THREAD = "https://public.api.bsky.app/xrpc/app.bsky.feed.getPostThread?"


def _credit_for(lead: dict, kind: str, where: str) -> str:
    who = lead.get("account") or lead.get("publisher") or ""
    if who.startswith("telegram:"):
        who = who.split(":", 1)[1]
    if where in ("Telegram", "Bluesky") and lead.get("account"):
        who = "@" + lead["account"].lstrip("@")
    who = who or (urlparse(lead.get("url", "")).hostname or "")
    unverified = lead.get("reliability_tier", "C") in ("C", "D") and where in ("Telegram", "Bluesky")
    label = "Video" if kind == "video" else "Photo"
    return f"{label}: {who} / {where}" + (" · unverified" if unverified else "")


def _save_clip(url: str, fetch=None) -> Path | None:
    """Stores the first seconds of a video (mp4 file or HLS playlist) in the cache, without re-encoding."""
    path = _cache_path(url, ".mp4")
    if path.exists() and path.stat().st_size > 0:
        return path
    if fetch:                                   # tests
        data = fetch(url)
        path.write_bytes(data)
        return path
    import subprocess
    from wrm_video_render import ffmpeg_exe
    ua = ["-user_agent", USER_AGENT] if url.startswith("http") else []
    r = subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", *ua, "-t", str(CLIP_SECONDS),
                        "-i", url, "-c", "copy", "-movflags", "+faststart", str(path)],
                       capture_output=True, timeout=180)
    if r.returncode != 0 or not path.exists() or path.stat().st_size < 10_000:
        path.unlink(missing_ok=True)
        return None
    return path


def telegram_media(lead: dict, fetch=None) -> list[dict]:
    m = re.match(r"https://t\.me/([\w]+)/(\d+)", lead.get("url", ""))
    if not m:
        return []
    page = _get(f"https://t.me/{m.group(1)}/{m.group(2)}?embed=1&mode=tme", fetch).decode("utf-8", "replace")
    out = []
    v = _TG_VIDEO.search(page)
    if v:
        clip = _save_clip(html.unescape(v.group(1)), fetch)
        if clip:
            out.append({"kind": "video", "path": str(clip), "start": 0.0})
    if not out:
        p = _TG_PHOTO.search(page)
        img = html.unescape(p.group(1)) if p else lead.get("image", "")
        if img:
            data = _get(img, fetch)
            if picture_ok(data, 400):
                out.append({"kind": "photo", "path": str(_save(img, data, ".jpg"))})
    t = _TG_TEXT.search(page)
    owner = _TG_OWNER.search(page)
    post = {"name": _plain(owner.group(1)) if owner else m.group(1), "handle": "@" + m.group(1), "platform": "Telegram",
            "text": _plain(t.group(1).replace("<br/>", " ").replace("<br>", " ")) if t else lead.get("title", "")}
    for o in out:
        o.update(label="source", title=lead.get("title", "")[:80], page=lead.get("url", ""), license="bron",
                 credit=_credit_for(lead, o["kind"], "Telegram"), post=post)
    return out


def bluesky_media(lead: dict, fetch=None) -> list[dict]:
    m = re.match(r"https://bsky\.app/profile/([^/]+)/post/([\w]+)", lead.get("url", ""))
    if not m:
        return []
    uri = f"at://{m.group(1)}/app.bsky.feed.post/{m.group(2)}"
    data = _get_json(BSKY_THREAD + urlencode({"uri": uri, "depth": 0, "parentHeight": 0}), fetch)
    bpost = ((data.get("thread") or {}).get("post") or {})
    embed = bpost.get("embed") or {}
    author = bpost.get("author") or {}
    if "recordWithMedia" in embed.get("$type", ""):
        embed = embed.get("media") or {}
    out = []
    if embed.get("playlist"):
        clip = _save_clip(embed["playlist"], fetch)
        if clip:
            out.append({"kind": "video", "path": str(clip), "start": 0.0})
    for im in (embed.get("images") or [])[:2]:
        url = im.get("fullsize") or im.get("thumb")
        if url:
            b = _get(url, fetch)
            if picture_ok(b, 400):
                out.append({"kind": "photo", "path": str(_save(url, b, ".jpg"))})
    post = {"name": author.get("displayName") or m.group(1), "handle": "@" + (author.get("handle") or m.group(1)),
            "platform": "Bluesky", "text": ((bpost.get("record") or {}).get("text") or lead.get("title", ""))}
    for o in out:
        o.update(label="source", title=lead.get("title", "")[:80], page=lead.get("url", ""), license="bron",
                 credit=_credit_for(lead, o["kind"], "Bluesky"), post=post)
    return out


def x_media(url: str, fetch=None, tier: str = "C") -> list[dict]:
    """Video or photos of a post on X (Twitter), through the public FxTwitter API (no X account needed)."""
    m = X_STATUS.search(url)
    if not m:
        return []
    tw = (_get_json(FXTWITTER.format(id=m.group(2)), fetch).get("tweet") or {})
    au = tw.get("author") or {}
    handle = au.get("screen_name") or m.group(1)
    med = tw.get("media") or {}
    out = []
    for v in (med.get("videos") or [])[:1]:
        clip = _save_clip(v.get("url", ""), fetch) if v.get("url") else None
        if clip:
            out.append({"kind": "video", "path": str(clip), "start": 0.0})
    if not out:
        for ph in (med.get("photos") or [])[:2]:
            b = _get(ph["url"], fetch)
            if picture_ok(b, 400):
                out.append({"kind": "photo", "path": str(_save(ph["url"], b, ".jpg"))})
    post = {"name": au.get("name") or handle, "handle": "@" + handle, "platform": "X", "text": tw.get("text", ""),
            "when": tw.get("created_at", "")}
    page = f"https://x.com/{handle}/status/{m.group(2)}"
    for o in out:
        label = "Video" if o["kind"] == "video" else "Photo"
        o.update(label="source", title=(tw.get("text") or "")[:80], page=page, license="bron", post=post,
                 credit=f"{label}: @{handle} / X" + (" · unverified" if tier in ("C", "D") else ""))
    return out


def media_from_url(url: str, fetch=None) -> list[dict]:
    """Footage from a link you paste yourself (X, Telegram, Bluesky). Shown as unverified until you check it."""
    url = url.strip()
    if X_STATUS.search(url):
        return x_media(url, fetch)
    lead = {"url": url, "has_media": True, "reliability_tier": "C"}
    m = re.match(r"https://t\.me/(\w+)/\d+", url)
    if m:
        lead["account"] = m.group(1)
        return telegram_media(lead, fetch)
    m = re.match(r"https://bsky\.app/profile/([^/]+)/post/", url)
    if m:
        lead["account"] = m.group(1)
        return bluesky_media(lead, fetch)
    return []


def x_links(ev: dict) -> list[tuple[str, str]]:
    """Links to X posts mentioned in the leads (e.g. a Telegram post quoting a tweet)."""
    out, seen = [], set()
    for l in ev.get("leads", []):
        for field in ("url", "linked_url", "title", "text"):
            for m in X_STATUS.finditer(str(l.get(field) or "")):
                if m.group(2) not in seen:
                    seen.add(m.group(2))
                    out.append((m.group(0), l.get("reliability_tier", "C")))
    return out


def news_photo(lead: dict, fetch=None) -> list[dict]:
    img = lead.get("image") or ""
    if not img.startswith("https://") or _pd_host(urlparse(img).hostname or ""):
        return []
    data = _get(img, fetch)
    if not picture_ok(data, 600):
        return []
    pub = lead.get("publisher") or urlparse(lead.get("url", "")).hostname or ""
    return [{"kind": "photo", "path": str(_save(img, data, ".jpg")), "label": "source", "title": lead.get("title", "")[:80],
             "page": lead.get("url", ""), "license": "bron", "credit": f"Photo: {pub}"}]


def source_media(ev: dict, max_items: int = 3, fetch=None) -> list[dict]:
    """Footage and photos from the posts and articles of this event: videos first, trusted sources first."""
    if not USE_SOURCE_MEDIA:
        return []
    leads = sorted(ev.get("leads", []), key=lambda l: (not l.get("has_video"), not l.get("has_media"),
                                                       TIER_ORDER.find(l.get("reliability_tier", "C"))))
    out, seen = [], set()
    for l in leads:
        if len(out) >= max_items:
            break
        url = l.get("url", "")
        try:
            if "t.me/" in url:
                found = telegram_media(l, fetch) if l.get("has_media") or l.get("image") else []
            elif "bsky.app/" in url:
                found = bluesky_media(l, fetch) if l.get("has_media") or l.get("image") else []
            elif USE_NEWS_PHOTOS and l.get("image"):
                found = news_photo(l, fetch)
            else:
                found = []
        except Exception as exc:  # noqa: BLE001 - one bad post must not stop the rest
            print(f"[WARN] Beeld uit {l.get('publisher') or url} niet opgehaald ({type(exc).__name__}).")
            continue
        for f in found:
            if f["path"] not in seen:
                seen.add(f["path"])
                out.append(f)
    for url, tier in x_links(ev):                         # posts on X that the sources point to
        if len(out) >= max_items:
            break
        try:
            for f in x_media(url, fetch, tier):
                if f["path"] not in seen:
                    seen.add(f["path"])
                    out.append(f)
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] Beeld van X niet opgehaald ({type(exc).__name__}).")
    out.sort(key=lambda m: m["kind"] != "video")            # stable: videos first
    return out[:max_items]


def find_media(ev: dict, loc: dict | None, max_items: int = 6, allow_sa: bool = False, fetch=None,
               fetch_bytes=None) -> list[dict]:
    """All usable pictures for this event, pictures OF the event first. Never raises."""
    what, _ = what_and_place(ev, loc)
    media: list[dict] = []
    for step in (lambda: source_media(ev, fetch=fetch),
                 lambda: usgs_shakemap(ev, fetch),
                 lambda: satellite(ev, loc, what, fetch),
                 lambda: public_domain_source_photos(ev, fetch),
                 lambda: commons_media(ev, loc, allow_sa=allow_sa, fetch=fetch, fetch_bytes=fetch_bytes)):
        try:
            media += step()
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] Beelden zoeken: stap overgeslagen ({type(exc).__name__}).")
    rank = {"source": 0, "event": 1}
    media.sort(key=lambda m: rank.get(m.get("label"), 2))   # stable: keeps the order within a group
    return media[:max_items]
