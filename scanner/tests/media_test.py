r"""Photo test with fake feeds (no internet). Use: python tests/media_test.py ."""
import json, sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(sys.argv[1] if len(sys.argv) > 1 else ".")))
import wrm_sources, wrm_media

now = datetime.now(timezone.utc)
src = {"name": "t", "publisher": "BBC", "reliability_tier": "B"}
RSS = b'''<?xml version="1.0"?><rss xmlns:media="http://search.yahoo.com/mrss/"><channel>
<item><title>Quake hits Taiwan</title><link>https://bbc.co.uk/1</link>
  <media:thumbnail width="240" height="135" url="https://ichef.bbci.co.uk/ace/standard/240/cpsprodpb/abc.jpg"/></item>
<item><title>UN story</title><link>https://un.org/1</link><enclosure url="https://global.un.org/a.jpg" type="image/jpeg" length="1"/></item>
<item><title>Masto</title><link>https://m/1</link><media:content url="https://files.m/x.png" type="image/png" medium="image"/></item>
<item><title>Video only</title><link>https://m/2</link><media:content url="https://files.m/x.mp4" type="video/mp4" medium="video"/></item>
<item><title>Img in text</title><link>https://r/1</link><description>&lt;p&gt;&lt;img src="https://r.int/p.jpg"&gt;&lt;/p&gt;</description></item>
<item><title>No photo</title><link>https://x/1</link></item>
</channel></rss>'''
leads = wrm_sources.parse_feed(RSS, src, wrm_sources.to_iso(now))
imgs = [l.get("image", "") for l in leads]
assert imgs == ["https://ichef.bbci.co.uk/ace/standard/976/cpsprodpb/abc.jpg", "https://global.un.org/a.jpg",
                "https://files.m/x.png", "", "https://r.int/p.jpg", ""], imgs

bsky = {"uri": "at://did:plc:abc/app.bsky.feed.post/3k", "author": {"handle": "reuters.com"},
        "record": {"text": "Footage shows flooding in Valencia", "createdAt": wrm_sources.to_iso(now)},
        "embed": {"$type": "app.bsky.embed.video#view", "thumbnail": "https://video.bsky.app/t.jpg", "playlist": "x"}}
bl = wrm_sources._bsky_post_to_lead(dict(src, reliability_tier="B"), bsky, wrm_sources.to_iso(now))
assert bl["image"] == "https://video.bsky.app/t.jpg" and bl["has_video"] and bl["post_uri"].startswith("at://"), bl

tg = ('<div class="tgme_widget_message js-widget_message" data-post="chan/77"><a class="tgme_widget_message_photo_wrap 1 blured" '
      'style="width:800px;background-image:url(\'https://cdn4.telesco.pe/file/p.jpg\')"></a>'
      '<div class="tgme_widget_message_text js-message_text">Explosion in port of Odesa</div>'
      f'<time datetime="{wrm_sources.to_iso(now)}">x</time></div>')
tl = wrm_sources.parse_telegram_page(tg, dict(src, reliability_tier="D"), "chan", wrm_sources.to_iso(now))[0]
assert tl["image"] == "https://cdn4.telesco.pe/file/p.jpg" and tl["has_media"], tl

# Event with a newsroom photo and a scene photo: the scene photo wins, credit names the channel.
ev = {"leads": [leads[0], tl]}
wrm_media.pick(ev)
assert ev["media"]["image"] == tl["image"] and ev["media"]["scene"] and ev["media"]["credit"] == "Telegram @chan", ev["media"]
assert ev["scene_post"]["url"] == "https://t.me/chan/77"

# Event without photo: og:image of the article is looked up once and remembered.
calls = []
def fake(url, headers=None, data=None):
    calls.append(url)
    return b'<html><head><meta property="og:image" content="https://cdn.ap.org/photo.jpg"></head></html>'
wrm_sources.download = fake
e2 = {"leads": [dict(leads[5], url="https://apnews.com/article/x")]}
e3 = {"leads": [{"url": "https://news.google.com/rss/articles/abc", "reliability_tier": "B"}]}
state = {}
wrm_media.add_media([e2, e3], state, now)
assert e2["media"]["image"] == "https://cdn.ap.org/photo.jpg" and "media" not in e3, (e2, e3)
e2 = {"leads": [dict(leads[5], url="https://apnews.com/article/x")]}
wrm_media.add_media([e2], state, now)
assert len(calls) == 1 and e2["media"]["image"] == "https://cdn.ap.org/photo.jpg", calls

# Logos are not photos.
wrm_sources.download = lambda *a, **k: b'<meta content="https://site.com/img/logo-share.png" property="og:image">'
assert wrm_media.og_image("https://site.com/a") == ""
print("media_test: all ok")
