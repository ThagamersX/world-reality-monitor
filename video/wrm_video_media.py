"""
WRM video - real photos and video clips that we are ALLOWED to use.

Searches Wikimedia Commons (free media library behind Wikipedia). Only files with a licence
that allows commercial use and editing are kept:
  - public domain (incl. most US government / NASA / NOAA / USGS works)
  - CC0
  - CC BY (attribution required: the credit goes on screen and in the description)
CC BY-SA is skipped by default (its share-alike rule is unclear for a video), and
NC (non-commercial) / ND (no derivatives) files are never used.

These are usually ARCHIVE images of the place or the type of event, not footage of this
exact event. The video labels them "FILE PHOTO" / "FILE FOOTAGE" so viewers are not misled.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
CACHE = HERE / "cache" / "media"
API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "news-video-maker/0.3 (news video tool; python urllib)"
TIMEOUT = 25
MIN_WIDTH = 800
MAX_BYTES = 60 * 1024 * 1024

# Words in a file name that mean "not a useful background photo" or "not suitable".
SKIP_WORDS = re.compile(
    r"\b(map|maps|locator|location|flag|logo|coat of arms|emblem|seal|diagram|chart|graph|plot|icon|"
    r"poster|stamp|banknote|coin|signature|scan|page|document|svg|"
    r"dead|death|corpse|body|bodies|victim|victims|blood|injured|wounded|funeral)\b", re.I)

EVENT_WORDS = [  # English words in headlines -> what to search for
    ("earthquake", "earthquake"), ("quake", "earthquake"), ("tsunami", "tsunami"), ("flood", "flood"),
    ("wildfire", "wildfire"), ("bushfire", "wildfire"), ("fire", "fire"), ("volcano", "volcano"),
    ("eruption", "volcano"), ("hurricane", "hurricane"), ("typhoon", "typhoon"), ("cyclone", "cyclone"),
    ("storm", "storm"), ("landslide", "landslide"), ("drought", "drought"), ("heatwave", "heat wave"),
    ("protest", "protest"), ("election", "election"), ("parliament", "parliament"), ("summit", "summit"),
    ("refugee", "refugees"), ("migrants", "migrants"), ("strike", "strike"),
]


def license_ok(meta: dict, allow_sa: bool = False) -> bool:
    lic = (_val(meta, "License") or "").lower()
    short = (_val(meta, "LicenseShortName") or "").lower()
    if _val(meta, "NonFree") or _val(meta, "Restrictions"):
        return False   # e.g. trademarks, personality rights
    if "nc" in re.split(r"[-\s]", lic) or "nd" in re.split(r"[-\s]", lic):
        return False
    if lic.startswith(("pd", "cc0")) or "public domain" in short or short.startswith("cc0"):
        return True
    if lic.startswith("cc-by-sa") or short.startswith("cc by-sa"):
        return allow_sa
    return lic.startswith("cc-by") or short.startswith("cc by")


def _val(meta: dict, key: str) -> str:
    return str((meta.get(key) or {}).get("value") or "")


def _plain(htmltext: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", htmltext))).strip()


def credit_line(meta: dict) -> str:
    artist = _plain(_val(meta, "Artist"))[:60] or "Unknown author"
    lic = _val(meta, "LicenseShortName") or "Public domain"
    return f"{artist} / {lic} / Wikimedia Commons"


def _get_json(params: dict, fetch=None) -> dict:
    url = f"{API}?{urlencode(params)}"
    if fetch:
        return fetch(url)
    req = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


def search(query: str, kind: str = "photo", limit: int = 20, allow_sa: bool = False, fetch=None) -> list[dict]:
    """Returns usable files: {kind, title, url, page, credit, license}."""
    filetype = "bitmap" if kind == "photo" else "video"
    params = {
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"{query} filetype:{filetype}", "gsrlimit": limit,
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1600,
    }
    if kind == "video":
        params["prop"] = "videoinfo"
        params["viprop"] = "url|size|mime|extmetadata|derivatives"
        params.pop("iiprop")
        params.pop("iiurlwidth")
    data = _get_json(params, fetch)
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
        out.append({"kind": kind, "title": title, "url": url, "page": info.get("descriptionurl", ""),
                    "credit": credit_line(meta), "license": _val(meta, "LicenseShortName")})
    return out


def _pick_derivative(info: dict) -> str:
    """A small web version (about 480-720p) of a Commons video."""
    best, best_h = "", 0
    for d in info.get("derivatives") or []:
        h = int(d.get("height") or 0)
        if 360 <= h <= 720 and h > best_h and ("webm" in d.get("type", "") or "mp4" in d.get("type", "")):
            best, best_h = d.get("src", ""), h
    return best


def queries_for(ev: dict, loc: dict | None) -> list[str]:
    text = " ".join([ev.get("headline", "")] + [l.get("title", "") for l in ev.get("leads", [])[:5]]).lower()
    what = next((w for k, w in EVENT_WORDS if re.search(rf"\b{k}", text)), "")
    place = ""
    if loc:
        place = loc.get("label") or ""
        m = re.search(r"\bof ([^,]+),\s*(.+)$", place)          # "12 km NE of Malatya, Turkey"
        place = f"{m.group(1)} {m.group(2)}" if m else place
    qs = []
    if place and what:
        qs.append(f"{place} {what}")
    if place:
        qs.append(place)
    if what and not place:
        qs.append(what)
    return qs


def download(item: dict, fetch_bytes=None) -> Path | None:
    CACHE.mkdir(parents=True, exist_ok=True)
    ext = ".jpg" if item["kind"] == "photo" else (".webm" if "webm" in item["url"] else ".mp4")
    path = CACHE / (hashlib.sha1(item["url"].encode()).hexdigest()[:16] + ext)
    if path.exists() and path.stat().st_size > 0:
        return path
    try:
        if fetch_bytes:
            data = fetch_bytes(item["url"])
        else:
            req = Request(item["url"], headers={"User-Agent": USER_AGENT})
            with urlopen(req, timeout=60) as r:
                data = r.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            return None
        path.write_bytes(data)
        return path
    except OSError:
        return None


def find_media(ev: dict, loc: dict | None, max_photos: int = 3, want_video: bool = True,
               allow_sa: bool = False, fetch=None, fetch_bytes=None) -> list[dict]:
    """Up to 1 video clip + a few photos for this event. Never raises: no media = map only."""
    found: list[dict] = []
    seen = set()
    for q in queries_for(ev, loc):
        kinds = (["video"] if want_video and not any(m["kind"] == "video" for m in found) else []) + ["photo"]
        for kind in kinds:
            try:
                results = search(q, kind, allow_sa=allow_sa, fetch=fetch)
            except Exception as exc:  # noqa: BLE001 - no internet, API change, ...
                print(f"[WARN] Wikimedia Commons zoeken mislukt ({type(exc).__name__}).")
                return found
            for item in results:
                if item["title"] in seen:
                    continue
                n_kind = sum(1 for m in found if m["kind"] == kind)
                if (kind == "video" and n_kind >= 1) or (kind == "photo" and n_kind >= max_photos):
                    break
                path = download(item, fetch_bytes)
                if path:
                    seen.add(item["title"])
                    found.append(dict(item, path=str(path), query=q))
        if sum(1 for m in found if m["kind"] == "photo") >= max_photos:
            break
    return found
