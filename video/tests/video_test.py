"""Test without voice, AI or internet: fake Ollama + fake Wikimedia Commons, silent test voice.

Run:  python video/tests/video_test.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["WRM_VIDEO_FPS"] = "10"   # faster for the test
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from PIL import Image  # noqa: E402

import keuren  # noqa: E402
import maak_videos  # noqa: E402
import wrm_video_english as english  # noqa: E402
import wrm_video_media as media  # noqa: E402
import wrm_video_render as render  # noqa: E402


def probe_seconds(mp4: Path) -> float:
    out = subprocess.run([render.ffmpeg_exe(), "-i", str(mp4)], capture_output=True, text=True).stderr
    h, m, s = out.split("Duration: ")[1].split(",")[0].split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def meta(lic, short, artist="<a href='x'>Jane Doe</a>"):
    return {"License": {"value": lic}, "LicenseShortName": {"value": short}, "Artist": {"value": artist}}


def fake_commons(tmp: Path):
    """Commons-like answers: 2 usable photos, 3 that must be refused, 1 usable clip."""
    photo1, photo2 = tmp / "p1.jpg", tmp / "p2.jpg"
    Image.new("RGB", (1600, 1000), (150, 90, 40)).save(photo1)
    Image.new("RGB", (1200, 1600), (40, 110, 160)).save(photo2)
    clip = tmp / "c.mp4"
    subprocess.run([render.ffmpeg_exe(), "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=10",
                    "-t", "2", "-pix_fmt", "yuv420p", str(clip)], check=True)
    files = {"https://up/p1.jpg": photo1, "https://up/p2.jpg": photo2, "https://up/c.480p.webm": clip}

    def page(i, title, m, url, width=1600, mime="image/jpeg", video=False):
        info = {"url": url, "thumburl": url, "width": width, "mime": mime, "descriptionurl": f"https://commons/{i}",
                "extmetadata": m}
        if video:
            info["derivatives"] = [{"src": url, "type": "video/webm", "height": 480}]
            return {"index": i, "title": title, "videoinfo": [info]}
        return {"index": i, "title": title, "imageinfo": [info]}

    def get_json(params, fetch=None):
        if params.get("prop") == "videoinfo":
            return {"query": {"pages": {"9": page(9, "File:Malatya street.webm", meta("pd", "Public domain"),
                                                  "https://up/c.480p.webm", video=True)}}}
        return {"query": {"pages": {
            "1": page(1, "File:Malatya city view.jpg", meta("cc-by-4.0", "CC BY 4.0"), "https://up/p1.jpg"),
            "2": page(2, "File:Malatya NC.jpg", meta("cc-by-nc-4.0", "CC BY-NC 4.0"), "https://up/x.jpg"),
            "3": page(3, "File:Malatya location map.jpg", meta("pd", "Public domain"), "https://up/x.jpg"),
            "4": page(4, "File:Malatya SA.jpg", meta("cc-by-sa-4.0", "CC BY-SA 4.0"), "https://up/x.jpg"),
            "5": page(5, "File:Malatya mosque.jpg", meta("cc0", "CC0"), "https://up/p2.jpg"),
        }}}

    def download(item, fetch_bytes=None):
        src = files.get(item["url"])
        assert src, f"refused file was downloaded: {item['url']}"
        return src

    media._get_json, media.download = get_json, download


def fake_ollama(article):
    assert article["videoscript"], "translator got no script"
    return {"title": "Strong 6.1 earthquake hits eastern Turkey",
            "voice_over": ["A strong earthquake struck eastern Turkey this morning.",
                           "According to the US Geological Survey, it had a magnitude of 6.1, near Malatya.",
                           "The BBC and Reuters also report the quake.",
                           "There is no confirmed information yet about casualties or damage.",
                           "Follow World Reality Monitor for checked updates."],
            "youtube_title": "6.1 earthquake in eastern Turkey", "youtube_description": "A 6.1 quake hit Malatya.",
            "tiktok_text": "Strong quake in Turkey: what we know.", "hashtags": ["#Turkey", "#earthquake"]}


def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        fake_commons(tmp)
        english.translate = fake_ollama
        out = tmp / "output"
        maak_videos.OUT, maak_videos.TODO_DIR, maak_videos.MADE_FILE = out, out / "te_keuren", out / "gemaakt.json"
        keuren.OUT = out
        ev = str(HERE / "voorbeeld_events.json")

        # Licence filter on its own
        assert media.license_ok(meta("cc-by-4.0", "CC BY 4.0"))
        assert media.license_ok(meta("pd", "Public domain"))
        assert not media.license_ok(meta("cc-by-nc-sa-4.0", "CC BY-NC-SA 4.0"))
        assert not media.license_ok(meta("cc-by-nd-4.0", "CC BY-ND 4.0"))
        assert not media.license_ok(meta("cc-by-sa-4.0", "CC BY-SA 4.0"))
        assert media.license_ok(meta("cc-by-sa-4.0", "CC BY-SA 4.0"), allow_sa=True)
        assert media.queries_for({"headline": "Strong earthquake hits eastern Turkey"},
                                 {"label": "12 km NE of Malatya, Turkey"})[0] == "Malatya Turkey earthquake"

        # 1. Without --ook-sjablonen only the AI draft becomes a video, in English, with photos + clip.
        assert maak_videos.main(["--test", "--events", ev]) == 0
        made = list((out / "te_keuren").iterdir())
        assert len(made) == 1, made
        v = made[0]
        for f in ("video.mp4", "voorbeeld.jpg", "TE_POSTEN.txt", "info.json"):
            assert (v / f).exists(), f
        info = json.loads((v / "info.json").read_text(encoding="utf-8"))
        assert info["kind"] == "ai" and info["status"] == "te_keuren"
        assert info["title"].startswith("Strong 6.1"), info["title"]
        assert info["lines"][-1] == "Follow Globe Watch Now for checked updates.", info["lines"][-1]
        assert info["hashtags"][0] == "#GlobeWatchNow"
        kinds = sorted(m["kind"] for m in info["media"])
        assert kinds == ["photo", "photo", "video"], kinds
        assert all("NC" not in m["license"] and "SA" not in m["license"] for m in info["media"])
        assert "Jane Doe / CC BY 4.0 / Wikimedia Commons" in info["description"]
        secs = probe_seconds(v / "video.mp4")
        assert abs(secs - info["seconds"]) < 1.0, (secs, info["seconds"])
        post = (v / "TE_POSTEN.txt").read_text(encoding="utf-8")
        assert "#Shorts" in post and "Images (file photos" in post and "@globewatchnow" in post
        assert "World Reality Monitor" not in json.dumps(info) + post

        # 2. A second run makes nothing new (already made).
        assert maak_videos.main(["--test", "--events", ev]) == 0
        assert len(list((out / "te_keuren").iterdir())) == 1

        # 3. Templates (no AI), without images: English, flagged level 3.
        assert maak_videos.main(["--test", "--ook-sjablonen", "--geen-beelden", "--events", ev]) == 0
        infos = [json.loads((p / "info.json").read_text(encoding="utf-8")) for p in (out / "te_keuren").iterdir()]
        tpl = next(i for i in infos if i["kind"] == "sjabloon")
        assert tpl["level"] == 3 and tpl["media"] == []
        assert tpl["lines"][1].startswith("This is reported by")
        assert tpl["lines"][-1] == "Follow Globe Watch Now for checked world news."

        # 4. If Ollama is off, an AI draft falls back to the English template (never Dutch).
        english.translate = lambda article: None
        events = json.loads(Path(ev).read_text(encoding="utf-8"))
        sc = maak_videos.build_script(events[0])
        assert sc["kind"] == "sjabloon" and sc["lines"][0].startswith("Strong earthquake")

        # 4b. An English AI draft (current scanner) is used as is, without Ollama.
        en_art = {"titel": "Flooding hits the city", "videoscript": [
            {"tekst": "Heavy rain caused flooding in the city on Monday."}, {"tekst": "Officials say roads are closed."}],
            "hashtags": ["#flood"]}
        pkg = english.english_package(en_art, translate_fn=lambda a: 1 / 0)
        assert pkg["voice_over"][0].startswith("Heavy rain") and pkg["title"] == "Flooding hits the city"
        assert english.looks_dutch("Een zware aardbeving heeft het oosten van Turkije getroffen.")

        # 5. Keurscherm: approve moves the folder; tricks with the name do nothing.
        assert keuren.move("te_keuren", "../../etc", "goedkeuren") == "Niet gevonden."
        assert keuren.move("te_keuren", v.name, "goedkeuren").startswith("Goedgekeurd")
        moved = out / "goedgekeurd" / v.name
        assert moved.exists() and json.loads((moved / "info.json").read_text(encoding="utf-8"))["status"] == "goedgekeurd"
        html = keuren.page("goedgekeurd")
        assert "Goedgekeurd" in html and "Wikimedia Commons" in html

        # 6. Text cleaning for the voice.
        from wrm_video_tts import clean_for_speech
        assert clean_for_speech("See https://x.y/z **now** #news 50%") == "See now news 50 percent"
        print(f"[OK] Alle videotests geslaagd ({secs:.1f} s video).")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
