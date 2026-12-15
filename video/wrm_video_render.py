"""
WRM video - picture: vertical 1080x1920 video with a moving map, title, status and subtitles.

Every frame is drawn with Pillow and sent to ffmpeg, which glues it to the voice-over.
No paid service, no internet: the world map (Natural Earth, public domain) and the font
(Inter, SIL Open Font License) are in the assets folder.
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
W, H = 1080, 1920
FPS = int(os.environ.get("WRM_VIDEO_FPS", "30"))
OVERSCAN = 1.30            # map is drawn bigger than the screen so it can slowly zoom in
ZOOM_END = 1.14            # how far the map zooms in by the end of the video
MARK_Y = 0.43              # the place sits at 43% of the screen height
SAFE_X = 70                # keep text away from the edges (TikTok/YouTube buttons)

BG = (9, 16, 30)
LAND = (30, 44, 66)
LAND_HI = (52, 86, 134)
BORDER = (64, 88, 122)
GRID = (20, 31, 50)
RED = (255, 59, 59)
WHITE = (255, 255, 255)

STATUS_STYLE = {           # (text on the video, colour)
    "ok": ("BEVESTIGD DOOR MEERDERE BRONNEN", (22, 163, 74)),
    "official": ("OFFICIËLE BRON", (37, 99, 235)),
    "partial": ("DEELS BEVESTIGD", (217, 119, 6)),
    "unconfirmed": ("NOG NIET BEVESTIGD", (217, 119, 6)),
    "disputed": ("BETWIST", (220, 38, 38)),
}


def status_kind(status: str) -> str:
    s = (status or "").upper()
    if s.startswith("BETWIST"):
        return "disputed"
    if s.startswith(("BEVESTIGD", "MEERDERE")):
        return "ok"
    if s.startswith("OFFICI"):
        return "official"
    if s.startswith("DEELS"):
        return "partial"
    return "unconfirmed"


# ---------------------------------------------------------------------------
# Fonts and text
# ---------------------------------------------------------------------------
@lru_cache(maxsize=None)
def font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    name = "Inter-ExtraBold.otf" if bold else "Inter-SemiBold.otf"
    return ImageFont.truetype(str(ASSETS / "fonts" / name), size)


def wrap(text: str, fnt: ImageFont.FreeTypeFont, max_w: int, max_lines: int = 99) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if fnt.getlength(test) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and fnt.getlength(lines[-1] + "…") > max_w:
            lines[-1] = lines[-1].rsplit(" ", 1)[0] if " " in lines[-1] else lines[-1][:-1]
        lines[-1] += "…"
    return lines


def split_subtitles(text: str, max_chars: int = 26) -> list[str]:
    """Cuts a sentence into short pieces (a few words each) for big, readable subtitles."""
    out, cur = [], ""
    for w in text.split():
        test = f"{cur} {w}".strip()
        if len(test) > max_chars and cur:
            out.append(cur)
            cur = w
        else:
            cur = test
        if cur.endswith((",", ".", "?", "!", ":", ";")) and len(cur) > max_chars * 0.55:
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return out


# ---------------------------------------------------------------------------
# Map
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def world() -> list[dict]:
    return json.loads((ASSETS / "world_110m.json").read_text(encoding="utf-8"))["landen"]


def _merc_y(lat: float) -> float:
    lat = max(-85.0, min(85.0, lat))
    return math.degrees(math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)))


def _point_in_ring(x: float, y: float, ring: list) -> bool:
    inside, j = False, len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


def country_at(lat: float, lon: float) -> str | None:
    for c in world():
        if any(_point_in_ring(lon, lat, r) for r in c["r"]):
            return c["n"]
    return None


def span_for(loc: dict | None) -> float:
    """How many degrees of longitude fit across the screen."""
    if not loc:
        return 300.0
    if loc.get("exact"):
        return 20.0
    return 22.0 if loc.get("kind") == "city" else 30.0


def draw_map(loc: dict | None) -> tuple[Image.Image, tuple[float, float]]:
    """Returns the big map picture and where the place is on it (pixels)."""
    bw, bh = int(W * OVERSCAN), int(H * OVERSCAN)
    lat0, lon0 = (loc["lat"], loc["lon"]) if loc else (20.0, 10.0)
    span = span_for(loc)
    scale = bw / span                       # pixels per degree
    cx, cy = bw / 2, bh * MARK_Y            # the place goes here
    my0 = _merc_y(lat0)

    def to_px(lon: float, lat: float, shift: float = 0.0) -> tuple[float, float]:
        return cx + (lon + shift - lon0) * scale, cy - (_merc_y(lat) - my0) * scale

    img = Image.new("RGB", (bw, bh), BG)
    d = ImageDraw.Draw(img)
    step = 5 if span <= 40 else 30          # faint lat/lon grid
    for g in range(-180, 181, step):
        x, _ = to_px(g, 0)
        d.line([(x, 0), (x, bh)], fill=GRID, width=1)
    for g in range(-80, 81, step):
        _, y = to_px(lon0, g)
        d.line([(0, y), (bw, y)], fill=GRID, width=1)

    hi = country_at(lat0, lon0) if loc else None
    shifts = (-360.0, 0.0, 360.0)
    for c in world():
        fill = LAND_HI if c["n"] == hi else LAND
        for ring in c["r"]:
            for sh in shifts:
                pts = [to_px(x, y, sh) for x, y in ring]
                xs = [p[0] for p in pts]
                if max(xs) < -50 or min(xs) > bw + 50:
                    continue
                d.polygon(pts, fill=fill, outline=BORDER, width=2 if span < 60 else 1)
    return img, (cx, cy)


# ---------------------------------------------------------------------------
# Layers
# ---------------------------------------------------------------------------
def _pill(d: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, colour, size: int = 34) -> int:
    f = font(size)
    tw = f.getlength(text)
    x, y = xy
    d.rounded_rectangle([x, y, x + tw + 44, y + size + 30], radius=(size + 30) // 2, fill=colour)
    d.text((x + 22, y + 13), text, font=f, fill=WHITE)
    return int(x + tw + 44)


def static_layer(spec: dict) -> Image.Image:
    """Everything that does not move: top bar, status, title, place label, sources."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    # dark fades at top and bottom so text is readable on any map
    for y in range(560):
        a = int(235 * (1 - y / 560) ** 1.4)
        d.line([(0, y), (W, y)], fill=(5, 9, 18, a))
    for y in range(H - 900, H):
        a = int(240 * ((y - (H - 900)) / 900) ** 1.3)
        d.line([(0, y), (W, y)], fill=(5, 9, 18, a))

    d.text((SAFE_X, 70), "WORLD REALITY MONITOR", font=font(34), fill=WHITE)
    d.rectangle([SAFE_X, 118, SAFE_X + 120, 124], fill=RED)
    label, colour = STATUS_STYLE[status_kind(spec.get("status", ""))]
    x = _pill(d, (SAFE_X, 150), label, colour)
    if spec.get("level") == 3:
        _pill(d, (x + 14, 150), "GEVOELIG", (127, 29, 29))

    tf = font(62)
    y = 248
    for line in wrap(spec["title"], tf, W - 2 * SAFE_X, max_lines=3):
        d.text((SAFE_X, y), line, font=tf, fill=WHITE, stroke_width=3, stroke_fill=(0, 0, 0))
        y += 76

    place = spec.get("place_label")
    if place:
        pf = font(34, bold=False)
        tw = pf.getlength(place)
        px, py = W / 2 - tw / 2, H * MARK_Y + 46
        d.rounded_rectangle([px - 18, py - 8, px + tw + 18, py + 46], radius=12, fill=(0, 0, 0, 170))
        d.text((px, py), place, font=pf, fill=WHITE)

    sf = font(30, bold=False)
    y = H - 400
    for line in wrap("Bronnen: " + (spec.get("sources") or "zie beschrijving"), sf, W - 2 * SAFE_X - 120, 2):
        d.text((SAFE_X, y), line, font=sf, fill=(210, 220, 235))
        y += 40
    d.text((SAFE_X, y + 6), "Computerstem · nagekeken door een mens vóór publicatie", font=font(24, bold=False),
           fill=(150, 165, 190))
    return lay


def subtitle_image(text: str) -> Image.Image:
    f = font(74)
    lines = wrap(text, f, W - 2 * SAFE_X - 40, 3)
    img = Image.new("RGBA", (W, 100 * len(lines) + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        tw = f.getlength(line)
        d.text(((W - tw) / 2, 20 + i * 100), line, font=f, fill=WHITE,
               stroke_width=7, stroke_fill=(0, 0, 0))
    return img


def marker_patch(phase: float) -> Image.Image:
    size = 220
    p = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(p)
    c = size / 2
    for k in (0.0, 0.5):                     # two expanding rings
        ph = (phase + k) % 1.0
        r = 20 + 85 * ph
        a = int(220 * (1 - ph))
        d.ellipse([c - r, c - r, c + r, c + r], outline=RED + (a,), width=6)
    d.ellipse([c - 20, c - 20, c + 20, c + 20], fill=RED + (255,), outline=WHITE + (255,), width=5)
    return p


# ---------------------------------------------------------------------------
# Video
# ---------------------------------------------------------------------------
def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001 - fall back to an ffmpeg on the PATH
        exe = shutil.which("ffmpeg")
        if not exe:
            raise RuntimeError("ffmpeg niet gevonden. Dubbelklik eerst INSTALLEER.bat.")
        return exe


def _ease(t: float) -> float:
    return t * t * (3 - 2 * t)


def render(spec: dict, audio: Path, subs: list[tuple[float, float, str]], out: Path,
           thumb: Path | None = None, fps: int = FPS) -> None:
    """spec: title, status, level, sources, place_label, loc, duration (seconds)."""
    base, (mx, my) = draw_map(spec.get("loc"))
    overlay = static_layer(spec)
    show_marker = spec.get("loc") is not None
    sub_imgs = {}
    duration = spec["duration"]
    n = max(1, int(round(duration * fps)))

    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-i", str(audio),
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
           "-shortest", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    bar_bg = (40, 50, 70)
    try:
        for i in range(n):
            t = i / fps
            z = OVERSCAN + (OVERSCAN * ZOOM_END - OVERSCAN) * _ease(min(1.0, t / max(duration, 0.1)))
            cw, ch = W * OVERSCAN / z, H * OVERSCAN / z
            box = (mx - cw / 2, my - ch * MARK_Y, mx + cw / 2, my + ch * (1 - MARK_Y))
            frame = base.transform((W, H), Image.Transform.EXTENT, box, Image.Resampling.BILINEAR).convert("RGBA")
            if show_marker:
                mp = marker_patch((t * 0.8) % 1.0)
                frame.alpha_composite(mp, (int(W / 2 - mp.width / 2), int(H * MARK_Y - mp.height / 2)))
            frame.alpha_composite(overlay)
            for start, end, text in subs:
                if start <= t < end:
                    if text not in sub_imgs:
                        sub_imgs[text] = subtitle_image(text)
                    si = sub_imgs[text]
                    pop = min(1.0, (t - start) / 0.12)     # quick pop-in
                    y = int(1080 + 18 * (1 - pop))
                    frame.alpha_composite(si, (0, y))
                    break
            d = ImageDraw.Draw(frame)
            d.rectangle([0, H - 14, W, H], fill=bar_bg)
            d.rectangle([0, H - 14, int(W * (i + 1) / n), H], fill=RED)
            rgb = frame.convert("RGB")
            if thumb is not None and i == min(n - 1, int(1.5 * fps)):
                rgb.save(thumb, quality=88)
            proc.stdin.write(rgb.tobytes())
    finally:
        proc.stdin.close()
        code = proc.wait()
    if code != 0:
        raise RuntimeError(f"ffmpeg stopte met foutcode {code}")
