r"""Simulated end-to-end run with fake feeds (no internet). Use: python tests\sim_test.py .  (WARNING: clears output\ and state\)"""
import json, sys, shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
APP = Path(sys.argv[1]); sys.path.insert(0, str(APP))
import wrm_sources, main as wrm_main

now = datetime.now(timezone.utc)
def iso(m): return (now - timedelta(minutes=m)).strftime("%Y-%m-%dT%H:%M:%SZ")
def rfc(m): return (now - timedelta(minutes=m)).strftime("%a, %d %b %Y %H:%M:%S +0000")

def rss(items, extra=""):
    body = "".join(f"<item><title>{t}</title><link>{l}</link><pubDate>{rfc(m)}</pubDate>{s}</item>" for t,l,m,s in items)
    return f'<?xml version="1.0"?><rss><channel>{body}</channel></rss>'.encode()

FAKE = {
 "feeds.bbci.co.uk": rss([("Strong earthquake hits Taiwan's Hualien, buildings damaged","https://bbc.co.uk/1",25,""),
                          ("Germany coalition talks collapse over budget","https://bbc.co.uk/2",90,"")]),
 "aljazeera.com": rss([("Magnitude 6.4 earthquake strikes Hualien in eastern Taiwan","https://aj.com/1",30,""),
                       ("Sudan: RSF drone attack kills 12 in El Fasher market","https://aj.com/2",60,"")]),
 "rss.dw.com": rss([("German coalition talks collapse in budget dispute","https://dw.com/1",80,"")]),
 "france24.com": rss([("Old 2019 news that is too old","https://f24/1",60*72,"")]),
 "news.un.org": rss([("Sudan: UN condemns deadly drone attack on El Fasher market","https://un.org/1",40,"")]),
 "reliefweb.int": rss([]), "gdacs.org": rss([("Green earthquake alert (Magnitude 6.3M) in Taiwan","https://gdacs/1",28,"")]),
 "tsunami.gov": b'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>',
 "earthquake.usgs.gov": json.dumps({"features":[{"properties":{"title":"M 6.3 - 22 km SE of Hualien City, Taiwan","url":"https://usgs/1","mag":6.3,"place":"22 km SE of Hualien City, Taiwan","time":int((now-timedelta(minutes=34)).timestamp()*1000),"status":"automatic"},"geometry":{"coordinates":[121.75,23.85,10]}},
                                                 {"properties":{"title":"M 4.8 - Kermadec Islands","url":"https://usgs/2","mag":4.8,"place":"Kermadec Islands","time":int((now-timedelta(minutes=200)).timestamp()*1000),"status":"reviewed"},"geometry":{"coordinates":[-177,-30,30]}}]}).encode(),
 "seismicportal.eu": json.dumps({"features":[{"id":"x","properties":{"time":iso(34),"mag":6.2,"flynn_region":"TAIWAN","lat":23.9,"lon":121.7,"unid":"20261214_0001"}}]}).encode(),
 "eonet.gsfc.nasa.gov": json.dumps({"events":[{"title":"Wildfire near Perth, Australia","link":"x","categories":[{"title":"Wildfires"}],"sources":[{"url":"https://eonet/1"}],"geometry":[{"date":iso(300),"type":"Point","coordinates":[115.9,-31.9]}]}]}).encode(),
 "news.google.com": rss([("Taiwan earthquake: magnitude 6.3 quake strikes near Hualien - Reuters","https://gn/1",31,"<source url='https://reuters.com'>Reuters</source>"),
                         ("Huge explosion reported at chemical plant in Ludwigshafen - Bild","https://gn/2",12,"<source url='https://bild.de'>Bild</source>"),
                         ("Russia moves troops and military equipment to Kaliningrad - Reuters","https://gn/3",50,"<source url='https://reuters.com'>Reuters</source>")]),
 "public.api.bsky.app": json.dumps({"feed":[{"post":{"uri":"at://did/app.bsky.feed.post/abc","author":{"handle":"bnonews.com"},"record":{"text":"BREAKING: Magnitude 6.3 earthquake strikes Hualien, Taiwan","createdAt":iso(33)}}}]}).encode(),
 "t.me": ('<div class="tgme_widget_message text_not_supported_wrap js-widget_message" data-post="nexta_live/9001"><div class="tgme_widget_message_text js-message_text" dir="auto">⚡️Explosion at <b>BASF</b> plant in Ludwigshafen, Germany, huge smoke cloud</div><time datetime="%s" class="time">x</time></div>' % iso(18)).encode(),
 "mastodon.social": rss([]),
 # Flight watch: a Russian military Il-76 on the ground at Tehran Imam Khomeini.
 "api.adsb.lol": json.dumps({"ac":[{"hex":"154a2b","flight":"RFF7721","r":"RA-78830","t":"IL76","dbFlags":1,
                                     "lat":35.42,"lon":51.16,"alt_baro":"ground","gs":10,"track":120,"seen_pos":3},
                                    # and a NATO RC-135 spy plane over the Baltic Sea near Kaliningrad
                                    {"hex":"ae01ce","flight":"JAKE11","r":"62-4134","t":"R135","dbFlags":1,
                                     "lat":55.5,"lon":18.9,"alt_baro":29000,"gs":320,"track":90,"seen_pos":2}]}).encode(),
}
calls = []
def fake_download(url, headers=None, data=None):
    calls.append(url)
    if "api.gdeltproject.org" in url:
        raise HTTPError(url, 429, "Too Many Requests", None, None)
    if "getAuthorFeed" in url and "bnonews" not in url: return b'{"feed":[]}'
    if "t.me/s/kyivindependent" in url: return b"<html></html>"
    for k, v in FAKE.items():
        if k in url: return v
    raise OSError("no fake for " + url)
wrm_sources.download = fake_download
wrm_sources.GDELT_RETRY_WAIT_SECONDS = 0
wrm_sources.time.sleep = lambda s: None

for d in ("output", "state"):
    shutil.rmtree(APP / d, ignore_errors=True)
wrm_main.run_once()
import sys as _s; _s.exit(0)
wrm_main.run_once()
