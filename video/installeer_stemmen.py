#!/usr/bin/env python3
"""Downloads the voices once (into the folder 'stemmen'):
- Kokoro v1.0 (natural voice, Apache-2.0), from the kokoro-onnx project on GitHub, about 340 MB
- Piper en_GB-cori-high (fallback, public domain dataset), about 110 MB
"""
import subprocess
import sys
from pathlib import Path
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
DIR = HERE / "stemmen"
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = ["kokoro-v1.0.onnx", "voices-v1.0.bin"]


def download(url: str, dest: Path) -> None:
    if dest.exists() and dest.stat().st_size > 1_000_000:
        print(f"[OK] {dest.name} staat er al.")
        return
    tmp = dest.with_suffix(dest.suffix + ".deel")
    req = Request(url, headers={"User-Agent": "news-video-maker"})
    with urlopen(req, timeout=60) as r, tmp.open("wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            block = r.read(1 << 20)
            if not block:
                break
            f.write(block)
            done += len(block)
            if total:
                print(f"\r     {dest.name}: {done * 100 // total}% ", end="", flush=True)
    print()
    tmp.replace(dest)
    print(f"[OK] {dest.name} gedownload.")


def main() -> int:
    DIR.mkdir(exist_ok=True)
    ok = True
    for name in FILES:
        try:
            download(KOKORO + name, DIR / name)
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] {name} niet gedownload ({exc}). De reservestem wordt gebruikt.")
            ok = False
    r = subprocess.run([sys.executable, "-m", "piper_tts.download_voices", "--download-dir", str(DIR),
                        "en_GB-cori-high"])
    if r.returncode != 0 and not ok:
        print("[FOUT] Geen enkele stem gedownload. Controleer je internet en probeer opnieuw.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
