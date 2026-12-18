#!/usr/bin/env python3
"""Builds the PUBLIC news site from the articles the founder approved.

Usage:  python tools/build_news.py <articles_dir> <template_dir> <out_dir>
        python tools/build_news.py artikels news _site/news

Only files in <articles_dir> are published. Nothing from the scanner (which holds
unverified reports) is ever read here, so the public site can only show what a
person put in that folder. An article is a Markdown file with a small header:

    ---
    title: Magnitude 6.1 earthquake strikes off Japan's coast
    date: 2026-12-15 14:30
    category: Disasters
    summary: One sentence shown under the title and in Google.
    location: Japan                 (optional)
    author: Jane Doe                (optional, shown as "By Jane Doe"; default: the newsroom)
    updated: 2026-12-15 18:05       (optional, shown as "Updated ..." in the byline)
    image: https://...              (optional, a freely licensed photo)
    image_credit: Photo: Name, CC BY-SA 4.0, via Wikimedia Commons   (required with image)
    image_link: https://commons.wikimedia.org/wiki/File:...          (optional)
    image_caption: File photo of ...                                  (optional)
    video: https://www.youtube.com/watch?v=...  or a .webm/.mp4 file from Wikimedia Commons (optional)
    video_credit: Video: ...        (optional)
    embed: https://bsky.app/profile/did:plc:.../post/...  or  https://t.me/channel/123   (optional:
           a post with a photo or video from the scene, shown with the platform's own embed, not copied)
    embed_credit: Video posted by ... Not independently verified.   (optional)
    ---
    Article text in Markdown, in our own words...

    ## How we verified
    - Short note: primary sources and newsrooms we checked against.

A last section called "How we verified" (or "Sources") is shown folded at the bottom,
so the article itself reads as our own reporting.

The old Dutch keys (titel, datum, categorie, samenvatting, afbeelding, ...) still work.

Files whose name starts with "_", README.md and LEESMIJ.md are skipped (drafts / help).
A broken article is skipped with a warning; it never stops the rest of the site.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import markdown

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scanner"))
try:
    from wrm_style import find_tells
except ImportError:  # the scanner folder is optional for the news site
    find_tells = lambda text: []

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]
# Sentences site/publish.js puts in a new article: the article is not published while one is still there.
PLACEHOLDERS = ("Write the story here in your own words", "Then the details: who says what",
                "Write two or three sentences here in your own words", "Schrijf hier in je eigen woorden",
                "Write the confirmed facts here in your own words", "Early claims, numbers that do not match")
# A last section with one of these headings is the "how we verified" note: it is shown folded
# at the bottom of the article instead of as part of the story.
SOURCES_HEADING = re.compile(r"<h2>\s*(?:sources?(?: and verification)?|how we (?:verified|reported)(?: this story)?|bronnen)\s*:?\s*</h2>", re.I)
KEY_ALIASES = {"titel": "title", "datum": "date", "categorie": "category", "samenvatting": "summary",
               "afbeelding": "image", "afbeelding_bron": "image_credit", "locatie": "location"}
e = lambda s: html.escape(str(s or ""), quote=True)


# ---------- reading ----------

def slugify(text: str) -> str:
    s = text.lower()
    for a, b in (("à", "a"), ("á", "a"), ("â", "a"), ("ä", "a"), ("è", "e"), ("é", "e"), ("ê", "e"), ("ë", "e"),
                 ("ï", "i"), ("î", "i"), ("ô", "o"), ("ö", "o"), ("ü", "u"), ("û", "u"), ("ç", "c")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:80] or "artikel"


def parse_date(text: str) -> datetime | None:
    text = (text or "").strip().replace("T", " ").rstrip("Z")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d-%m-%Y %H:%M", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text[:19], fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return None


def read_article(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    meta, body = {}, raw
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", raw, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                k = k.strip().lower()
                meta[KEY_ALIASES.get(k, k)] = v.strip().strip('"').strip()
        body = m.group(2)
    if any(p in body for p in PLACEHOLDERS):
        raise ValueError("de zin 'Write two or three sentences here...' staat er nog in: eerst zelf invullen")
    if not meta.get("title"):
        raise ValueError("geen 'title:' bovenaan")
    when = parse_date(meta.get("date", "")) or parse_date(path.name[:10])
    if not when:
        raise ValueError("geen geldige 'date:' (gebruik bv. 2026-12-15 14:30)")
    # Raw HTML is not allowed in articles: escape "<" so a pasted tag shows as text.
    body_html = markdown.markdown(body.replace("<", "&lt;"), extensions=["extra", "sane_lists"])
    body_html = re.sub(r'<a href="(?!https?://|#|/)[^"]*"', '<a href="#"', body_html)  # only web links
    body_html = body_html.replace('<a href="http', '<a rel="noopener" target="_blank" href="http')
    sources_html = ""
    found = list(SOURCES_HEADING.finditer(body_html))
    if found:
        sources_html = body_html[found[-1].end():].strip()
        body_html = body_html[:found[-1].start()].rstrip()
    text = re.sub(r"<[^>]+>", " ", body_html)
    words = len(text.split())
    tells = find_tells(meta["title"] + " " + html.unescape(text))
    if tells:
        print(f"::warning file={path}::Klinkt als AI-tekst, herschrijf: {', '.join(tells)}")
    summary = meta.get("summary") or " ".join(html.unescape(text).split())[:180]
    img = meta.get("image", "")
    link = meta.get("image_link", "")
    if img and not meta.get("image_credit"):
        print(f"::warning file={path}::Foto weggelaten: 'image_credit:' (maker en licentie) ontbreekt")
        img = ""
    return {
        "slug": slugify(re.sub(r"^\d{4}-\d{2}-\d{2}-", "", path.stem)), "title": meta["title"], "date": when,
        "cat": meta.get("category", "World"), "summary": summary, "place": meta.get("location", ""),
        "author": meta.get("author", ""), "updated": parse_date(meta.get("updated", "")),
        "image": img if img.startswith("https://") else "", "image_credit": meta.get("image_credit", ""),
        "image_link": link if link.startswith("https://") else "", "image_caption": meta.get("image_caption", ""),
        "video": video_embed(meta.get("video", "")), "video_credit": meta.get("video_credit", ""),
        "embed": post_embed(meta.get("embed", "")), "embed_credit": meta.get("embed_credit", ""),
        "html": body_html, "sources_html": sources_html, "minutes": max(1, round(words / 220)),
    }


def video_embed(url: str) -> dict | None:
    """YouTube (embedding is allowed by YouTube's terms when the uploader allows it) or a free video file."""
    url = (url or "").strip()
    if not url.startswith("https://"):
        return None
    u = urlparse(url)
    host = u.netloc.lower().removeprefix("www.").removeprefix("m.")
    vid = None
    if host == "youtu.be":
        vid = u.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "youtube-nocookie.com"):
        if u.path == "/watch":
            vid = parse_qs(u.query).get("v", [""])[0]
        elif u.path.startswith(("/shorts/", "/embed/", "/live/")):
            vid = u.path.split("/")[2]
    if vid and re.fullmatch(r"[\w-]{6,20}", vid):
        return {"kind": "youtube", "id": vid}
    if host == "upload.wikimedia.org" and re.search(r"\.(webm|mp4|ogv)$", u.path, re.I):
        return {"kind": "file", "src": url}
    return None


def post_embed(url: str) -> dict | None:
    """A public Bluesky or Telegram post, shown with the platform's official embed (the post is not copied)."""
    u = urlparse((url or "").strip())
    if u.scheme != "https":
        return None
    host = u.netloc.lower().removeprefix("www.")
    m = re.fullmatch(r"/profile/([\w.:-]+)/post/([\w-]+)/?", u.path)
    if host == "bsky.app" and m:
        return {"kind": "bluesky", "actor": m.group(1), "rkey": m.group(2), "url": f"https://bsky.app{u.path}"}
    m = re.fullmatch(r"/(?:s/)?([A-Za-z][\w]{3,31})/(\d{1,12})/?", u.path)
    if host in ("t.me", "telegram.me") and m:
        return {"kind": "telegram", "post": f"{m.group(1)}/{m.group(2)}", "url": f"https://t.me/{m.group(1)}/{m.group(2)}"}
    return None


def embed_html(a: dict) -> str:
    p = a.get("embed")
    if not p:
        return ""
    cap = f"<figcaption>{e(a['embed_credit'])}</figcaption>" if a.get("embed_credit") else ""
    if p["kind"] == "telegram":
        inner = (f'<script async src="https://telegram.org/js/telegram-widget.js?22" data-telegram-post="{e(p["post"])}" '
                 f'data-width="100%" data-dark="0"></script><noscript><a href="{e(p["url"])}">{e(p["url"])}</a></noscript>')
    elif p["actor"].startswith("did:"):
        inner = (f'<blockquote class="bluesky-embed" data-bluesky-uri="at://{e(p["actor"])}/app.bsky.feed.post/{e(p["rkey"])}">'
                 f'<p><a href="{e(p["url"])}" target="_blank" rel="noopener">View the post on Bluesky</a></p></blockquote>'
                 f'<script async src="https://embed.bsky.app/static/embed.js" charset="utf-8"></script>')
    else:  # the official embed needs the account's id (did:...): show a plain link instead
        inner = f'<p><a href="{e(p["url"])}" target="_blank" rel="noopener">View the post on Bluesky</a></p>'
    return f'<figure class="post-embed">{inner}{cap}</figure>'


# ---------- rendering ----------

def nl_date(d: datetime, with_time: bool = False) -> str:
    s = f"{MONTHS[d.month - 1]} {d.day}, {d.year}"
    return s + (f", {d:%H:%M} GMT" if with_time and (d.hour or d.minute) else "")


DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def masthead(cfg: dict, root: str, cur: str | None, big: bool) -> str:
    """Newspaper masthead: dateline, name, slogan and a row of sections (one per category)."""
    now = datetime.now(timezone.utc)
    date = f"{DAYS[now.weekday()]}, {MONTHS[now.month - 1]} {now.day}, {now.year}"
    secs = [("Top stories", root, cur is None and big)] + [
        (c, f"{root}category/{slugify(c)}/", c == cur) for c in cfg.get("_cats", [])]
    secs.append(("About us", f"{root}about/", False))
    links = "".join(f'<a href="{h}"{" aria-current=page" if on else ""}>{e(t)}</a>' for t, h, on in secs)
    name = (f'<a class="mname" href="{root}"><img src="{root}logo.svg" alt="" width="56" height="56">'
            f'<span>{e(cfg["name"])}</span></a>')
    if not big:
        return f"""<header class="mast compact"><div class="wrap mrow">{name}<nav class="secs" aria-label="Sections">{links}</nav></div></header>"""
    return f"""<header class="mast"><div class="wrap">
  <div class="dateline"><span>{date}</span><span>Last updated {now:%H:%M} GMT</span></div>
  {name}
  <p class="motto">{e(cfg['headline'])}</p>
  <nav class="secs" aria-label="Sections">{links}</nav>
</div></header>"""


def page(cfg: dict, *, root: str, title: str, desc: str, path: str, body: str, og_type: str = "website",
         image: str = "", extra_head: str = "", cur: str | None = None, big: bool = False) -> str:
    full_title = title if title == cfg["name"] else f"{title} · {cfg['name']}"
    url = cfg["base_url"] + path
    image = image or cfg["base_url"] + "share.png"
    ads = ""
    if re.fullmatch(r"ca-pub-\d{10,20}", cfg.get("adsense_client", "")):
        ads = (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client='
               f'{cfg["adsense_client"]}" crossorigin="anonymous"></script>')
    return f"""<!DOCTYPE html>
<html lang="{e(cfg.get('language', 'en'))}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(full_title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{e(url)}">
<meta property="og:site_name" content="{e(cfg['name'])}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:type" content="{og_type}">
<meta property="og:url" content="{e(url)}">
{f'<meta property="og:image" content="{e(image)}">' if image else ''}
<meta name="twitter:card" content="{'summary_large_image' if image else 'summary'}">
<meta name="theme-color" content="#ffffff">
<link rel="alternate" type="application/rss+xml" title="{e(cfg['name'])}" href="{root}feed.xml">
<link rel="icon" href="{root}icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{root}apple-touch-icon.png">
<link rel="stylesheet" href="{root}style.css">
{extra_head}{ads}
</head>
<body>
{masthead(cfg, root, cur, big)}
{body}
<footer class="wrap">
  <div class="fgrid">
    <div><b class="fbrand">{e(cfg['name'])}</b><p>{e(cfg['tagline'])}</p></div>
    <div><a href="{root}about/">About us</a><a href="{root}about/#corrections">Corrections</a><a href="{root}privacy/">Privacy</a><a href="{root}feed.xml">RSS</a></div>
  </div>
  <p class="fine">© {datetime.now(timezone.utc).year} {e(cfg['name'])}</p>
</footer>
</body>
</html>
"""


def thumb(a: dict, root: str) -> str:
    if a["image"]:
        return f'<div class="thumb"><img src="{e(a["image"])}" alt="" loading="lazy"></div>'
    return ""


def card(a: dict, root: str, big: bool = False, img: bool = True, text: bool = True) -> str:
    h = "h2" if big else "h3"
    return f"""<a class="card{' big' if big else ''}" href="{root}{a['slug']}/">
  {thumb(a, root) if img else ''}
  <div class="cbody">{kicker(a)}<{h}>{e(a['title'])}</{h}>{f'<p>{e(a["summary"])}</p>' if text else ''}{byline_short(a)}</div>
</a>"""


def kicker(a: dict) -> str:
    return f'<span class="kicker">{e(a["cat"])}</span>'


def byline_short(a: dict) -> str:
    place = f'{e(a["place"])} · ' if a["place"] else ""
    return f'<span class="meta">{place}<time datetime="{a["date"].isoformat()}">{nl_date(a["date"])}</time></span>'


def author_line(a: dict, cfg: dict) -> str:
    who = a["author"] or f'{cfg["name"]} staff'
    upd = ""
    if a["updated"] and a["updated"] > a["date"]:
        upd = f' · Updated <time datetime="{a["updated"].isoformat()}">{nl_date(a["updated"], True)}</time>'
    return (f'<div class="byline"><span class="by">By {e(who)}</span>'
            f'<span>{e(a["place"]) + " · " if a["place"] else ""}<time datetime="{a["date"].isoformat()}">{nl_date(a["date"], True)}</time>{upd}</span></div>')


def latest(arts: list[dict], root: str) -> str:
    today = datetime.now(timezone.utc).date()
    when = lambda d: f"{d:%H:%M}" if d.date() == today else f"{MONTHS[d.month - 1][:3]} {d.day}"
    items = "".join(f'<li><time datetime="{a["date"].isoformat()}">{when(a["date"])}</time>'
                    f'<a href="{root}{a["slug"]}/">{e(a["title"])}</a></li>' for a in arts[:6])
    return f'<aside class="latest"><h2>Latest</h2><ol>{items}</ol></aside>'


def section(title: str, href: str, arts: list[dict], root: str) -> str:
    return (f'<section class="sect"><h2 class="shead"><a href="{href}">{e(title)}</a></h2>'
            f'<div class="cols">{"".join(card(a, root) for a in arts)}</div></section>')


def render_index(cfg: dict, arts: list[dict], cats: list[str], cur: str | None, root: str) -> str:
    if not arts:
        main = """<div class="empty"><p>No stories have been published yet.</p></div>"""
    else:
        # Front page like a newspaper: lead story, two more, the latest headlines, then one section per topic.
        side = arts[1:3]
        side_html = "".join(card(a, root, img=(i == 0), text=(i == 0)) for i, a in enumerate(side))
        main = f"""<div class="front{' solo' if not side else ''}">
  <div class="lead">{card(arts[0], root, big=True)}</div>
  {f'<div class="second">{side_html}</div>' if side else ''}
  {latest(arts, root)}
</div>"""
        rest = arts[3:]
        if cur is None:
            groups: dict[str, list[dict]] = {}
            for a in rest:
                groups.setdefault(a["cat"], []).append(a)
            # A topic gets its own section from two stories on; single stories share "More news".
            singles = [a for g in groups.values() if len(g) < 2 for a in g]
            main += "".join(section(c, f"{root}category/{slugify(c)}/", g[:4], root) for c, g in groups.items() if len(g) >= 2)
            if singles:
                main += (f'<section class="sect"><h2 class="shead">More news</h2>'
                         f'<div class="cols">{"".join(card(a, root) for a in singles[:8])}</div></section>')
        elif rest:
            main += f'<section class="sect"><div class="cols">{"".join(card(a, root) for a in rest)}</div></section>'
    title = cfg["name"] if cur is None else f"{cur}"
    hero = "" if cur is None else f"""<header class="wrap sechero"><h1>{e(cur)}</h1></header>"""
    body = f'{hero}<main class="wrap">{main}</main>'
    path = "" if cur is None else f"category/{slugify(cur)}/"
    return page(cfg, root=root, title=title, desc=cfg["tagline"], path=path, body=body, cur=cur, big=cur is None)


def render_article(cfg: dict, a: dict, others: list[dict], root: str) -> str:
    url = cfg["base_url"] + a["slug"] + "/"
    ld = {"@context": "https://schema.org", "@type": "NewsArticle", "headline": a["title"][:110],
          "datePublished": a["date"].isoformat(), "description": a["summary"], "mainEntityOfPage": url,
          "author": {"@type": "Person" if a["author"] else "Organization", "name": a["author"] or cfg["name"]},
          "publisher": {"@type": "Organization", "name": cfg["name"]}, "inLanguage": cfg.get("language", "en")}
    if a["image"]:
        ld["image"] = [a["image"]]
    extra = f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c")}</script>\n'
    fig = ""
    if a["image"]:
        credit = e(a["image_credit"])
        if a["image_link"]:
            credit = f'<a href="{e(a["image_link"])}" target="_blank" rel="noopener">{credit}</a>'
        cap = f'{e(a["image_caption"])} · ' if a["image_caption"] else ""
        fig = f'<figure class="hero-img"><img src="{e(a["image"])}" alt="{e(a["image_caption"])}"><figcaption>{cap}{credit}</figcaption></figure>'
    vid = ""
    v = a["video"]
    if v and v["kind"] == "youtube":
        vid = (f'<figure class="video"><div class="frame"><iframe src="https://www.youtube-nocookie.com/embed/{e(v["id"])}" '
               f'title="Video" loading="lazy" allow="encrypted-media; picture-in-picture; fullscreen" '
               f'referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe></div>'
               f'{f"<figcaption>{e(a['video_credit'])}</figcaption>" if a["video_credit"] else ""}</figure>')
    elif v:
        vid = (f'<figure class="video"><div class="frame"><video src="{e(v["src"])}" controls preload="metadata"></video></div>'
               f'{f"<figcaption>{e(a['video_credit'])}</figcaption>" if a["video_credit"] else ""}</figure>')
    sources = ""
    if a["sources_html"]:
        sources = (f'<details class="sources"><summary>Sources</summary>'
                   f'<div class="prose">{a["sources_html"]}</div></details>')
    more = ""
    if others:
        more = f'<section class="more"><h2>More from {e(cfg["name"])}</h2><div class="grid">{"".join(card(o, root) for o in others[:3])}</div></section>'
    share = (f'<div class="share"><span>Share this story</span>'
             f'<a href="https://wa.me/?text={e(_q(a["title"] + " " + url))}" target="_blank" rel="noopener">WhatsApp</a>'
             f'<a href="https://www.facebook.com/sharer/sharer.php?u={e(_q(url))}" target="_blank" rel="noopener">Facebook</a>'
             f'<a href="https://x.com/intent/post?url={e(_q(url))}&amp;text={e(_q(a["title"]))}" target="_blank" rel="noopener">X</a>'
             f'<a href="https://bsky.app/intent/compose?text={e(_q(a["title"] + " " + url))}" target="_blank" rel="noopener">Bluesky</a></div>')
    body = f"""<main class="wrap">
<article class="story">
  {kicker(a)}
  <h1>{e(a['title'])}</h1>
  <p class="dek">{e(a['summary'])}</p>
  {author_line(a, cfg)}
  {fig}
  <div class="prose">{a['html']}</div>
  {vid}
  {embed_html(a)}
  {sources}
  {share}
</article>
{more}
</main>"""
    return page(cfg, root=root, title=a["title"], desc=a["summary"], path=f"{a['slug']}/", body=body,
                og_type="article", image=a["image"], extra_head=extra, cur=a["cat"])


def _q(s: str) -> str:
    return quote(s, safe="")


def render_static(cfg: dict, root: str, slug: str, title: str, md_text: str) -> str:
    body = f'<main class="wrap"><article class="story"><h1>{e(title)}</h1><div class="prose">{markdown.markdown(md_text, extensions=["extra"])}</div></article></main>'
    return page(cfg, root=root, title=title, desc=title, path=f"{slug}/", body=body)


def feed(cfg: dict, arts: list[dict]) -> str:
    items = "".join(
        f"<item><title>{e(a['title'])}</title><link>{e(cfg['base_url'] + a['slug'] + '/')}</link>"
        f"<guid>{e(cfg['base_url'] + a['slug'] + '/')}</guid><pubDate>{format_datetime(a['date'])}</pubDate>"
        f"<category>{e(a['cat'])}</category><description>{e(a['summary'])}</description></item>" for a in arts[:30])
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel><title>{e(cfg["name"])}</title>'
            f'<link>{e(cfg["base_url"])}</link><description>{e(cfg["tagline"])}</description>'
            f'<language>{e(cfg.get("language", "en"))}</language>{items}</channel></rss>\n')


def sitemap(cfg: dict, arts: list[dict], cats: list[str]) -> str:
    urls = [cfg["base_url"], cfg["base_url"] + "about/"] + [cfg["base_url"] + f"category/{slugify(c)}/" for c in cats]
    rows = [f"<url><loc>{e(u)}</loc></url>" for u in urls]
    rows += [f"<url><loc>{e(cfg['base_url'] + a['slug'] + '/')}</loc><lastmod>{a['date']:%Y-%m-%d}</lastmod></url>" for a in arts]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(rows) + "</urlset>\n")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main() -> int:
    art_dir, tpl_dir, dest = (Path(a) for a in sys.argv[1:4])
    cfg = json.loads((tpl_dir / "settings.json").read_text(encoding="utf-8"))
    cfg["base_url"] = cfg["base_url"].rstrip("/") + "/"

    arts, seen = [], set()
    for f in sorted(art_dir.glob("*.md")) if art_dir.exists() else []:
        if f.name.startswith("_") or f.name.upper() in ("LEESMIJ.MD", "README.MD"):
            continue
        try:
            a = read_article(f)
        except Exception as err:  # one bad file must not take the site down
            print(f"::warning file={f}::Artikel overgeslagen: {err}")
            continue
        if a["slug"] in seen or a["slug"] in ("about", "privacy", "category"):
            a["slug"] += "-2"
        seen.add(a["slug"])
        arts.append(a)
    arts.sort(key=lambda a: a["date"], reverse=True)
    cats = sorted({a["cat"] for a in arts})
    cfg["_cats"] = cats

    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for asset in ("style.css", "icon.svg", "logo.svg", "apple-touch-icon.png", "share.png"):
        shutil.copy(tpl_dir / asset, dest / asset)

    write(dest / "index.html", render_index(cfg, arts, cats, None, ""))
    for c in cats:
        write(dest / "category" / slugify(c) / "index.html",
              render_index(cfg, [a for a in arts if a["cat"] == c], cats, c, "../../"))
    for a in arts:
        others = [o for o in arts if o is not a]
        write(dest / a["slug"] / "index.html", render_article(cfg, a, others, "../"))
    for slug, title in (("about", "About us"), ("privacy", "Privacy")):
        write(dest / slug / "index.html",
              render_static(cfg, "../", slug, title, (tpl_dir / f"{slug}.md").read_text(encoding="utf-8")))
    write(dest / "feed.xml", feed(cfg, arts))
    write(dest / "sitemap.xml", sitemap(cfg, arts, cats))
    print(f"[NIEUWS] {len(arts)} artikel(s) gepubliceerd in {len(cats)} categorie(ën) -> {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
