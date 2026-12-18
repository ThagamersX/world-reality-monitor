"""Test without voice, AI or internet: fake internet (Commons, USGS, NASA), silent test voice,
a fake microphone recording.

Run:  python video/tests/video_test.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlparse

os.environ["WRM_VIDEO_FPS"] = "10"   # faster for the test
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from PIL import Image  # noqa: E402

import keuren  # noqa: E402
import maak_videos  # noqa: E402
import wrm_video_english as english  # noqa: E402
import wrm_video_media as media  # noqa: E402
import wrm_video_render as render  # noqa: E402
import wrm_video_tts as tts  # noqa: E402


def jpg(colour, size=(1600, 1000), noise=True) -> bytes:
    im = Image.new("RGB", size, colour)
    if noise:   # a little structure so the "is this a real picture" check passes
        from PIL import ImageDraw
        d = ImageDraw.Draw(im)
        for i in range(0, size[0], 40):
            d.line([(i, 0), (i, size[1])], fill=(10, 10, 10), width=8)
    b = BytesIO()
    im.save(b, "JPEG")
    return b.getvalue()


def meta(lic, short, artist="<a href='x'>Jane Doe</a>", taken=""):
    m = {"License": {"value": lic}, "LicenseShortName": {"value": short}, "Artist": {"value": artist}}
    if taken:
        m["DateTimeOriginal"] = {"value": taken}
    return m


def page(i, title, m, url, uploaded, width=1600, video=False):
    info = {"url": url, "thumburl": url, "width": width, "mime": "image/jpeg", "descriptionurl": f"https://commons/{i}",
            "extmetadata": m, "timestamp": uploaded}
    if video:
        info["derivatives"] = [{"src": url, "type": "video/webm", "height": 480}]
        return {"index": i, "title": title, "videoinfo": [info]}
    return {"index": i, "title": title, "imageinfo": [info]}


class FakeInternet:
    """Answers like Commons, USGS and NASA GIBS would. Records every URL asked."""

    def __init__(self, tmp: Path):
        clip = tmp / "c.mp4"
        subprocess.run([render.ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc=size=640x360:rate=10", "-t", "2", "-pix_fmt", "yuv420p", str(clip)], check=True)
        self.files = {
            "https://up/event.jpg": jpg((150, 90, 40)), "https://up/old.jpg": jpg((40, 110, 160)),
            "https://up/c.480p.webm": clip.read_bytes(),
            "https://usgs/intensity.jpg": jpg((200, 180, 120), (800, 900)),
            "https://www.nasa.gov/photo.jpg": jpg((90, 120, 60)),
            "https://cdn.tg/clip.mp4": clip.read_bytes(),
            "https://cdn.tg/photo.jpg": jpg((120, 60, 60)),
            "https://cdn.bsky.app/img/full.jpg": jpg((60, 60, 120)),
            "https://ichef.bbci.co.uk/x.jpg": jpg((100, 100, 100)),
            "https://video.twimg.com/clip.mp4": clip.read_bytes(),
            "https://pbs.twimg.com/media/p.jpg": jpg((130, 120, 90)),
        }
        self.asked = []

    def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        if url in self.files:
            return self.files[url]
        if url.startswith("https://t.me/kyivindependent_official/77?embed=1"):
            return b'<div class="tgme_widget_message_video_wrap"><video src="https://cdn.tg/clip.mp4" class="tgme_widget_message_video"></video></div>'
        if url.startswith("https://t.me/nexta_live/5?embed=1"):
            return b"<a class=\"tgme_widget_message_photo_wrap\" style=\"width:800px;background-image:url('https://cdn.tg/photo.jpg')\"></a>"
        if url.startswith("https://api.fxtwitter.com/status/1870000000000000001"):
            return json.dumps({"tweet": {"text": "Footage of the strike on the bridge this morning https://t.co/x",
                                         "author": {"screen_name": "osint_watcher", "name": "OSINT Watcher"},
                                         "media": {"videos": [{"url": "https://video.twimg.com/clip.mp4"}]}}}).encode()
        if url.startswith("https://api.fxtwitter.com/status/1870000000000000002"):
            return json.dumps({"tweet": {"text": "Smoke over Malatya", "author": {"screen_name": "local_reporter"},
                                         "media": {"photos": [{"url": "https://pbs.twimg.com/media/p.jpg"}]}}}).encode()
        if url.startswith("https://public.api.bsky.app/xrpc/app.bsky.feed.getPostThread"):
            return json.dumps({"thread": {"post": {"embed": {"$type": "app.bsky.embed.images#view", "images": [
                {"fullsize": "https://cdn.bsky.app/img/full.jpg"}]}}}}).encode()
        if "earthquake.usgs.gov/earthquakes/feed" in url:
            return json.dumps({"properties": {"products": {"shakemap": [{"contents": {
                "download/intensity.jpg": {"url": "https://usgs/intensity.jpg"}}}]}}}).encode()
        if "gibs.earthdata.nasa.gov" in url:
            day = parse_qs(urlparse(url).query)["TIME"][0]
            # event day: no data yet (black) -> the day before has a picture
            return jpg((0, 0, 0), (1080, 1920), noise=False) if day == "2026-12-15" else jpg((60, 90, 130), (1080, 1920))
        if "commons.wikimedia.org" in url:
            q = parse_qs(urlparse(url).query)
            newest = q.get("gsrsort") == ["create_timestamp_desc"]
            if q.get("prop") == ["videoinfo"]:
                return json.dumps({"query": {"pages": {"9": page(
                    9, "File:Malatya street.webm", meta("pd", "Public domain"), "https://up/c.480p.webm",
                    "2019-05-01T10:00:00Z", video=True)}}}).encode()
            pages = {
                "1": page(1, "File:Malatya after the quake.jpg", meta("cc-by-4.0", "CC BY 4.0", taken="2026:12:15 12:00:00"),
                          "https://up/event.jpg", "2026-12-15T15:00:00Z"),
                "2": page(2, "File:Malatya NC.jpg", meta("cc-by-nc-4.0", "CC BY-NC 4.0"), "https://up/x.jpg",
                          "2026-12-15T15:00:00Z"),
                "3": page(3, "File:Malatya location map.jpg", meta("pd", "Public domain"), "https://up/x.jpg",
                          "2026-12-15T15:00:00Z"),
                "4": page(4, "File:Malatya SA.jpg", meta("cc-by-sa-4.0", "CC BY-SA 4.0"), "https://up/x.jpg",
                          "2026-12-15T15:00:00Z"),
                "5": page(5, "File:Malatya mosque.jpg", meta("cc0", "CC0", taken="2015:06:01 09:00:00"),
                          "https://up/old.jpg", "2015-06-02T10:00:00Z"),
            }
            if newest:
                pages = {k: v for k, v in pages.items() if k != "5"}
            return json.dumps({"query": {"pages": pages}}).encode()
        raise OSError(f"unexpected URL {url}")


def fake_ollama(article):
    assert article["videoscript"], "translator got no script"
    return {"title": "🚨 BREAKING: Strong 6.1 earthquake hits eastern Turkey",
            "voice_over": ["A strong earthquake struck eastern Turkey this morning.",
                           "According to the US Geological Survey, it had a magnitude of 6.1, near the city of "
                           "Malatya, and it was felt across the wider region.",
                           "The BBC and Reuters also report the quake.",
                           "There is no confirmed information yet about casualties or damage.",
                           "Follow World Reality Monitor for checked updates."],
            "youtube_title": "6.1 earthquake in eastern Turkey", "youtube_description": "A 6.1 quake hit Malatya.",
            "tiktok_text": "Strong quake in Turkey: what we know.",
            "hashtags": ["#Turkey", "#earthquake", "#breaking news", "#a", "#b"]}


def probe_seconds(mp4: Path) -> float:
    out = subprocess.run([render.ffmpeg_exe(), "-i", str(mp4)], capture_output=True, text=True).stderr
    h, m, s = out.split("Duration: ")[1].split(",")[0].split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def frame_at(mp4: Path, t: float) -> Image.Image:
    raw = subprocess.run([render.ffmpeg_exe(), "-loglevel", "error", "-ss", str(t), "-i", str(mp4), "-frames:v", "1",
                          "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    return Image.open(BytesIO(raw)).convert("RGB")


def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        net = FakeInternet(tmp)
        media._get = lambda url, fetch=None: net(url)
        real_save_clip = media._save_clip
        media._save_clip = lambda url, fetch=None: media._save(url, net(url), ".mp4")
        media.CACHE = tmp / "cache"
        english.translate = fake_ollama
        english.analysis_lines = lambda title, facts: [
            "This could slow down rescue work in the region if roads stay closed",
            "Officials say 12 people were killed, which may rise",          # numbers of dead: dropped
            "It is a disaster."]                                             # no hedge: dropped
        out = tmp / "output"
        maak_videos.OUT, maak_videos.TODO_DIR, maak_videos.MADE_FILE = out, out / "te_keuren", out / "gemaakt.json"
        maak_videos.MUSIC_DIR = tmp / "geen_muziek"
        keuren.OUT = out
        ev = str(HERE / "voorbeeld_events.json")

        # --- licences and helpers -------------------------------------------------------------------
        assert media.license_ok(meta("cc-by-4.0", "CC BY 4.0"))
        assert media.license_ok(meta("pd", "Public domain"))
        assert not media.license_ok(meta("cc-by-nc-sa-4.0", "CC BY-NC-SA 4.0"))
        assert not media.license_ok(meta("cc-by-nd-4.0", "CC BY-ND 4.0"))
        assert not media.license_ok(meta("cc-by-sa-4.0", "CC BY-SA 4.0"))
        assert media.license_ok(meta("cc-by-sa-4.0", "CC BY-SA 4.0"), allow_sa=True)
        assert media.queries_for({"headline": "Strong earthquake hits eastern Turkey"},
                                 {"label": "12 km NE of Malatya, Turkey"})[0] == "Malatya Turkey earthquake"
        assert not media.picture_ok(jpg((0, 0, 0), noise=False))          # empty satellite tile
        assert render.split_caption("Short one.") == ["Short one."]
        assert len(render.split_caption("According to the US Geological Survey, it had a magnitude of 6.1, "
                                        "near the city of Malatya, and it was felt across the region.")) == 2

        # satellite: event day is black -> the day before is used
        sat = media.satellite({"first_seen": "2026-12-15T10:00:00Z", "leads": []},
                              {"lat": -3.0, "lon": 120.0, "exact": True}, "wildfire")
        assert sat and "14 Dec 2026" in sat[0]["credit"], sat
        assert "Thermal_Anomalies" in [u for u in net.asked if "gibs" in u][-1]
        # public-domain photo from a US government source
        pd_ev = {"leads": [{"image": "https://www.nasa.gov/photo.jpg", "publisher": "NASA", "url": "https://nasa.gov/a"}]}
        assert [m["credit"] for m in media.public_domain_source_photos(pd_ev)] == ["Photo: NASA (US government, public domain)"]

        # footage and photos from the sources, with a credit; videos and trusted sources first
        war = {"headline": "Strike on bridge", "leads": [
            {"url": "https://bbc.com/b", "publisher": "BBC", "reliability_tier": "B", "image": "https://ichef.bbci.co.uk/x.jpg"},
            {"url": "https://t.me/nexta_live/5", "account": "nexta_live", "publisher": "telegram:nexta_live",
             "reliability_tier": "D", "has_media": True},
            {"url": "https://bsky.app/profile/reuters.com/post/3abc", "account": "reuters.com", "publisher": "Reuters",
             "reliability_tier": "B", "has_media": True},
            {"url": "https://t.me/kyivindependent_official/77", "account": "kyivindependent_official",
             "publisher": "Kyiv Independent", "reliability_tier": "B", "has_media": True, "has_video": True}]}
        sm = media.source_media(war, max_items=4)
        assert [m["credit"] for m in sm] == [
            "Video: @kyivindependent_official / Telegram", "Photo: @reuters.com / Bluesky",
            "Photo: @nexta_live / Telegram · unverified", "Photo: BBC"], [m["credit"] for m in sm]
        assert all(m["label"] == "source" for m in sm)
        media.USE_SOURCE_MEDIA = False
        assert media.source_media(war) == [] and [x["publisher"] for x in media.copyrighted_source_photos(war)] == ["BBC"]
        media.USE_SOURCE_MEDIA = True
        media.USE_NEWS_PHOTOS = False
        assert "Photo: BBC" not in [m["credit"] for m in media.source_media(war, max_items=4)]
        media.USE_NEWS_PHOTOS = True
        # X (Twitter): footage through FxTwitter, also when a lead only mentions the X link
        xm = media.media_from_url("https://x.com/osint_watcher/status/1870000000000000001?s=20")
        assert xm and xm[0]["kind"] == "video" and xm[0]["credit"] == "Video: @osint_watcher / X · unverified", xm
        assert xm[0]["post"]["name"] == "OSINT Watcher" and xm[0]["post"]["platform"] == "X"
        x_ev = {"leads": [{"url": "https://t.me/someone/1", "reliability_tier": "B",
                           "text": "Look: https://twitter.com/local_reporter/status/1870000000000000002"}]}
        assert [m["credit"] for m in media.source_media(x_ev)] == ["Photo: @local_reporter / X"]
        assert sm[0].get("post", {}).get("platform") == "Telegram", sm[0].get("post")
        card = render.post_card(xm[0]["post"])
        assert card.width == render.W - 2 * render.SAFE_X and 120 < card.height < 300
        # analysis captions get a tag on top; only hedged, harmless sentences pass
        assert render.caption_image("x", analysis=True).height == render.caption_image("x").height + render.TAG_H
        assert english.clean_analysis(["Iran could face more pressure", "They are guilty", "Prices will rise"]) == \
            ["Iran could face more pressure."]
        # the real clip saver keeps at most CLIP_SECONDS of someone else's video
        long_src = tmp / "long.mp4"
        subprocess.run([render.ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=25",
                        "-t", "25", "-pix_fmt", "yuv420p", str(long_src)], check=True)
        kept = real_save_clip(str(long_src))
        assert kept and abs(probe_seconds(kept) - media.CLIP_SECONDS) < 1.0, kept
        # a short video with the (landscape) clip as first shot, with its credit box
        plan = render.plan_scenes([(0.35, 1.6), (1.9, 3.2)], sm[:1], 5.0)
        assert plan[0]["media"]["kind"] == "video"
        silent = tmp / "s.wav"
        tts._write_wav(silent, b"\x00\x00" * 24000 * 5, 24000)
        spec = {"title": "Strike on bridge", "kicker": "CONFLICT  ·  UKRAINE", "status": "BEVESTIGD", "sources": "Sources: BBC",
                "place_label": None, "loc": None, "duration": 5.0, "scenes": plan}
        render.render(spec, silent, [(1.9, 3.2, "Second sentence.", True)], tmp / "war.mp4")
        assert abs(probe_seconds(tmp / "war.mp4") - 5.0) < 0.5

        # --- 1. AI draft -> English video with event pictures first --------------------------------
        assert maak_videos.main(["--test", "--events", ev]) == 0
        made = list((out / "te_keuren").iterdir())
        assert len(made) == 1, made
        v = made[0]
        for f in ("video.mp4", "voorbeeld.jpg", "TE_POSTEN.txt", "info.json", "render.json"):
            assert (v / f).exists(), f
        info = json.loads((v / "info.json").read_text(encoding="utf-8"))
        assert info["kind"] == "ai" and info["status"] == "te_keuren"
        assert info["title"] == "Strong 6.1 earthquake hits eastern Turkey", info["title"]   # no emoji / BREAKING
        assert info["lines"][-1] == "Follow Globe Watch Now for checked updates.", info["lines"][-1]
        assert info["lines"][-2] == ("Our analysis, not confirmed: This could slow down rescue work in the region if "
                                     "roads stay closed."), info["lines"][-2]
        job = json.loads((v / "render.json").read_text(encoding="utf-8"))
        assert job["analysis"] == [4] and len(job["spans"]) == 6 and (v / "stem.wav").exists()
        caps = maak_videos.captions_for(job["lines"], [tuple(x) for x in job["spans"]], job["analysis"])
        assert [c[2] for c in caps if c[4]] == [job["lines"][4][len(english.ANALYSIS_LEAD):]], caps
        assert "own analysis" in info["description"]
        assert info["hashtags"] == ["#GlobeWatchNow", "#Turkey", "#earthquake", "#breakingnews"], info["hashtags"]
        labels = [(m["label"], m["title"]) for m in info["media"]]
        assert labels[0] == ("event", "USGS ShakeMap"), labels                  # the quake's own ShakeMap first
        assert ("event", "File:Malatya after the quake.jpg") in labels, labels    # recent Commons upload = event
        assert ("archive", "File:Malatya mosque.jpg") in labels, labels           # old Commons photo = archive
        credits = {m["title"]: m["credit"] for m in info["media"]}
        assert credits["File:Malatya mosque.jpg"].startswith("File photo: ")
        assert credits["File:Malatya after the quake.jpg"].startswith("Photo: Jane Doe / CC BY 4.0")
        assert all("NC" not in m["license"] and "SA" not in m["license"] for m in info["media"])
        assert "Images:" in info["description"] and "#Shorts" in info["description"]
        secs = probe_seconds(v / "video.mp4")
        assert abs(secs - info["seconds"]) < 1.0, (secs, info["seconds"])
        post = (v / "TE_POSTEN.txt").read_text(encoding="utf-8")
        assert "World Reality Monitor" not in json.dumps(info) + post
        # the first second shows the ShakeMap (contain on blur), the last second the dark end card
        end = frame_at(v / "video.mp4", secs - 0.3).resize((54, 96))
        assert sum(end.convert("L").getdata()) / (54 * 96) < 60, "end card should be dark"

        # --- 2. a second run makes nothing new ------------------------------------------------------
        assert maak_videos.main(["--test", "--events", ev]) == 0
        assert len(list((out / "te_keuren").iterdir())) == 1

        # --- 3. templates (no AI), without pictures: English, map only ------------------------------
        assert maak_videos.main(["--test", "--ook-sjablonen", "--geen-beelden", "--events", ev]) == 0
        infos = [json.loads((p / "info.json").read_text(encoding="utf-8")) for p in (out / "te_keuren").iterdir()]
        tpl = next(i for i in infos if i["kind"] == "sjabloon")
        assert tpl["level"] == 3 and tpl["media"] == []
        assert tpl["lines"][1].startswith("This is reported by")
        assert tpl["lines"][-1] == "Follow Globe Watch Now for checked world news."

        # --- 4. language handling -------------------------------------------------------------------
        english.translate = lambda article: None
        events = json.loads(Path(ev).read_text(encoding="utf-8"))
        sc = maak_videos.build_script(events[0])
        assert sc["kind"] == "sjabloon" and sc["lines"][0].startswith("Strong earthquake")
        en_art = {"titel": "Flooding hits the city", "videoscript": [
            {"tekst": "Heavy rain caused flooding in the city on Monday."}, {"tekst": "Officials say roads are closed."}],
            "hashtags": ["#flood"]}
        pkg = english.english_package(en_art, translate_fn=lambda a: 1 / 0)
        assert pkg["voice_over"][0].startswith("Heavy rain") and pkg["title"] == "Flooding hits the city"
        assert english.looks_dutch("Een zware aardbeving heeft het oosten van Turkije getroffen.")
        assert maak_videos.tidy("🚨 BREAKING: UNICEF warns on Gaza!!! 😱") == "UNICEF warns on Gaza!"

        # --- 5. scene plan --------------------------------------------------------------------------
        ev_pic, arch = {"label": "event", "kind": "photo"}, {"label": "archive", "kind": "photo"}
        spans = [(0.4, 2), (2.3, 4), (4.3, 6), (6.3, 8), (8.3, 10)]
        plan = render.plan_scenes(spans, [ev_pic, arch], 13.0)
        assert [s["media"] for s in plan[:3]] == [ev_pic, None, arch]          # event photo, map, archive
        plan = render.plan_scenes(spans, [arch], 13.0)
        assert plan[0]["media"] is None and plan[1]["media"] is arch             # without event pictures: map opens
        plan = render.plan_scenes(spans, [], 13.0)
        assert [s["map_zoom"] for s in plan[:3]] == ["close", "wide", "close"]
        assert plan[-1]["end"] == 13.0 - render.OUTRO_S

        # --- 6. own voice: a recording with pauses replaces the computer voice ----------------------
        rec = tmp / "opname.wav"
        parts = []
        for i, d in enumerate([1.4, 2.6, 1.2, 1.6, 1.4, 1.0]):      # 6 sentences with 0.6 s pauses
            parts += [f"sine=frequency={300 + 40 * i}:duration={d}", "anullsrc=r=44100:cl=mono"]
        inputs = []
        for j, p in enumerate(parts):
            inputs += ["-f", "lavfi", "-t", "0.6" if j % 2 else "9", "-i", p]
        n = len(parts)
        subprocess.run([render.ffmpeg_exe(), "-loglevel", "error", "-y", *inputs, "-filter_complex",
                        "".join(f"[{k}:a]aresample=44100,aformat=channel_layouts=mono[a{k}];" for k in range(n))
                        + "".join(f"[a{k}]" for k in range(n)) + f"concat=n={n}:v=0:a=1[o]", "-map", "[o]", str(rec)],
                       check=True)
        dur = maak_videos.rerender_with_recording(v, rec)
        assert abs(dur - (0.35 + 9.2 + 5 * 0.6 + 2.0)) < 1.0, dur
        info2 = json.loads((v / "info.json").read_text(encoding="utf-8"))
        assert info2["voice"] == "eigen stem"
        pauses = tts.speech_pauses(v / "eigen_stem.wav", render.ffmpeg_exe())
        spans = tts.align_lines(info2["lines"], pauses, 0.35, dur - 2.0)
        expected = [0.35] + [0.35 + e + 0.3 for e in (1.4, 4.6, 6.4, 8.6, 10.6)]
        assert len(spans) == 6
        assert all(abs(s[0] - e) < 0.45 for s, e in zip(spans, expected)), (spans, expected)

        # pasted link: the X clip goes first, the voice (own recording) stays
        added = maak_videos.rerender_with_link(v, "https://x.com/osint_watcher/status/1870000000000000001")
        assert added and json.loads((v / "render.json").read_text(encoding="utf-8"))["media"][0]["page"].endswith("1870000000000000001")
        assert json.loads((v / "info.json").read_text(encoding="utf-8"))["media"][0]["credit"].startswith("Video: @osint_watcher")
        assert abs(probe_seconds(v / "video.mp4") - dur) < 0.6
        assert maak_videos.rerender_with_link(v, "https://x.com/osint_watcher/status/1870000000000000001") == []
        assert keuren.LINK_OK.match("https://x.com/a_b/status/123?s=20") and keuren.LINK_OK.match("https://t.me/abc/5")
        assert not keuren.LINK_OK.match("http://127.0.0.1:8090/x") and not keuren.LINK_OK.match("https://evil.com/x.com/a/status/1")

        # --- 7. review screen -----------------------------------------------------------------------
        assert keuren.move("te_keuren", "../../etc", "goedkeuren") == "Niet gevonden."
        (v / ".bezig").write_text("1")
        assert keuren.move("te_keuren", v.name, "goedkeuren").startswith("Even wachten")
        (v / ".bezig").unlink()
        html = keuren.page("te_keuren")
        assert "Zelf inspreken" in html and "van de gebeurtenis" in html and "Beeld toevoegen" in html
        assert keuren.move("te_keuren", v.name, "goedkeuren").startswith("Goedgekeurd")
        moved = out / "goedgekeurd" / v.name
        assert moved.exists() and json.loads((moved / "info.json").read_text(encoding="utf-8"))["status"] == "goedgekeurd"
        html = keuren.page("goedgekeurd")
        assert "Goedgekeurd" in html and "Wikimedia Commons" in html and "Zelf inspreken" not in html

        assert tts.clean_for_speech("See https://x.y/z **now** #news 50%") == "See now news 50 percent"
        print(f"[OK] Alle videotests geslaagd ({secs:.1f} s video).")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
