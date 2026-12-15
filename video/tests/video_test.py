"""Test without voice or internet: makes 2 videos with the silent test voice and checks the keurscherm.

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

import keuren  # noqa: E402
import maak_videos  # noqa: E402
import wrm_video_render as render  # noqa: E402


def probe_seconds(mp4: Path) -> float:
    out = subprocess.run([render.ffmpeg_exe(), "-i", str(mp4)], capture_output=True, text=True).stderr
    h, m, s = out.split("Duration: ")[1].split(",")[0].split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    try:
        out = tmp / "output"
        maak_videos.OUT, maak_videos.TODO_DIR, maak_videos.MADE_FILE = out, out / "te_keuren", out / "gemaakt.json"
        keuren.OUT = out
        ev = str(HERE / "voorbeeld_events.json")

        # 1. Without --ook-sjablonen only the AI draft becomes a video.
        assert maak_videos.main(["--test", "--events", ev]) == 0
        made = list((out / "te_keuren").iterdir())
        assert len(made) == 1, made
        v = made[0]
        for f in ("video.mp4", "voorbeeld.jpg", "TE_POSTEN.txt", "info.json"):
            assert (v / f).exists(), f
        info = json.loads((v / "info.json").read_text(encoding="utf-8"))
        assert info["kind"] == "ai" and info["status"] == "te_keuren"
        secs = probe_seconds(v / "video.mp4")
        assert abs(secs - info["seconds"]) < 1.0, (secs, info["seconds"])
        assert "#Shorts" in (v / "TE_POSTEN.txt").read_text(encoding="utf-8")

        # 2. A second run makes nothing new (already made).
        assert maak_videos.main(["--test", "--events", ev]) == 0
        assert len(list((out / "te_keuren").iterdir())) == 1

        # 3. With templates, the second event follows and is flagged as level 3.
        assert maak_videos.main(["--test", "--ook-sjablonen", "--events", ev]) == 0
        infos = [json.loads((p / "info.json").read_text(encoding="utf-8")) for p in (out / "te_keuren").iterdir()]
        assert sorted(i["kind"] for i in infos) == ["ai", "sjabloon"]
        assert any(i["level"] == 3 for i in infos)

        # 4. Keurscherm: approve moves the folder; tricks with the name do nothing.
        assert keuren.move("te_keuren", "../../etc", "goedkeuren") == "Niet gevonden."
        assert keuren.move("te_keuren", v.name, "goedkeuren").startswith("Goedgekeurd")
        moved = out / "goedgekeurd" / v.name
        assert moved.exists() and json.loads((moved / "info.json").read_text(encoding="utf-8"))["status"] == "goedgekeurd"
        assert "Goedgekeurd" in keuren.page("goedgekeurd")

        # 5. Text cleaning for the voice.
        from wrm_video_tts import clean_for_speech
        assert clean_for_speech("Zie https://x.y/z **nu** #nieuws 50%") == "Zie nu nieuws 50 procent"
        print(f"[OK] Alle videotests geslaagd ({secs:.1f} s video).")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
