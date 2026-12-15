"""
WRM video - picture: vertical 1080x1920 video with a moving map, real photos / clips,
title, status and subtitles.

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

# Globe Watch Now colours (branding/kleuren.md)
BG = (5, 8, 12)               # #05080c
LAND = (22, 34, 40)
LAND_HI = (24, 92, 80)        # dark mint: the country where it happens
BORDER = (52, 78, 84)
GRID = (13, 20, 26)
MINT = (62, 230, 196)         # #3ee6c4 brand colour
CORAL = (255, 93, 77)         # #ff5d4d breaking / live dot
AMBER = (255, 194, 75)        # #ffc24b
BLUE = (124, 184, 255)        # #7cb8ff
TEXT = (232, 240, 242)        # #e8f0f2
MUTED = (141, 156, 165)       # #8d9ca5
DARK = (5, 8, 12)
RED = CORAL
WHITE = TEXT
BRAND = "Globe Watch Now"
HANDLE = "@globewatchnow"
SLOGAN = "WORLD NEWS AS IT HAPPENS"
OUTRO_S = 1.8                 # brand end card at the end of every video

STATUS_STYLE = {           # (text on the video, background, text colour)
    "ok": ("CONFIRMED BY MULTIPLE SOURCES", MINT, DARK),
    "official": ("OFFICIAL SOURCE", BLUE, DARK),
    "partial": ("PARTLY CONFIRMED", AMBER, DARK),
    "unconfirmed": ("NOT YET CONFIRMED", AMBER, DARK),
    "disputed": ("DISPUTED", CORAL, DARK),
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
@lru_cache(maxsize=None)
def logo(size: int) -> Image.Image:
    with Image.open(ASSETS / "logo_600.png") as im:
        return im.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)


def _brand(d: ImageDraw.ImageDraw, lay: Image.Image, x: int, y: int, size: int) -> int:
    """Orbit logo + 'Globe Watch Now' (Now in mint). Returns the right edge."""
    lg = logo(int(size * 1.9))
    lay.alpha_composite(lg, (x, int(y - size * 0.45)))
    f = font(size)
    tx = x + lg.width + int(size * 0.2)
    d.text((tx, y), "Globe Watch ", font=f, fill=TEXT)
    tx += int(f.getlength("Globe Watch "))
    d.text((tx, y), "Now", font=f, fill=MINT)
    return tx + int(f.getlength("Now"))


def _pill(d: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, colour, size: int = 34, fg=WHITE) -> int:
    f = font(size)
    tw = f.getlength(text)
    x, y = xy
    d.rounded_rectangle([x, y, x + tw + 44, y + size + 30], radius=(size + 30) // 2, fill=colour)
    d.text((x + 22, y + 13), text, font=f, fill=fg)
    return int(x + tw + 44)


def static_layer(spec: dict) -> Image.Image:
    """Everything that is always on screen: top bar, status, title, sources."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    # dark fades at top and bottom so text is readable on any map or photo
    for y in range(620):
        a = int(235 * (1 - y / 620) ** 1.3)
        d.line([(0, y), (W, y)], fill=(5, 9, 18, a))
    for y in range(H - 900, H):
        a = int(240 * ((y - (H - 900)) / 900) ** 1.3)
        d.line([(0, y), (W, y)], fill=(5, 9, 18, a))

    _brand(d, lay, SAFE_X - 8, 72, 40)
    label, colour, fg = STATUS_STYLE[status_kind(spec.get("status", ""))]
    x = _pill(d, (SAFE_X, 150), label, colour, fg=fg)
    if spec.get("level") == 3:
        _pill(d, (x + 14, 150), "SENSITIVE", CORAL, fg=DARK)

    tf = font(62)
    y = 248
    for line in wrap(spec["title"], tf, W - 2 * SAFE_X, max_lines=3):
        d.text((SAFE_X, y), line, font=tf, fill=WHITE, stroke_width=3, stroke_fill=(0, 0, 0))
        y += 76

    sf = font(30, bold=False)
    y = H - 400
    for line in wrap("Sources: " + (spec.get("sources") or "see description"), sf, W - 2 * SAFE_X - 120, 2):
        d.text((SAFE_X, y), line, font=sf, fill=TEXT)
        y += 40
    d.text((SAFE_X, y + 6), "AI voice · checked by a human before publishing", font=font(24, bold=False),
           fill=MUTED)
    return lay


def place_layer(place: str | None) -> Image.Image | None:
    """Label under the red dot (map scenes only)."""
    if not place:
        return None
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    pf = font(34, bold=False)
    tw = pf.getlength(place)
    px, py = W / 2 - tw / 2, H * MARK_Y + 46
    d.rounded_rectangle([px - 18, py - 8, px + tw + 18, py + 46], radius=12, fill=(0, 0, 0, 170))
    d.text((px, py), place, font=pf, fill=WHITE)
    return lay


def media_layer(item: dict) -> Image.Image:
    """'FILE PHOTO' label + credit, shown on top of a photo or clip."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    tag = "FILE FOOTAGE" if item.get("kind") == "video" else "FILE PHOTO"
    f = font(26)
    tw = f.getlength(tag)
    x, y = W - SAFE_X - tw - 30, 540
    d.rounded_rectangle([x, y, x + tw + 30, y + 48], radius=10, fill=(0, 0, 0, 190))
    d.text((x + 15, y + 9), tag, font=f, fill=WHITE)
    cf = font(22, bold=False)
    lines = wrap(item.get("credit", ""), cf, W - 2 * SAFE_X, 2)
    y = H - 470
    for line in lines:
        d.text((SAFE_X, y), line, font=cf, fill=MUTED, stroke_width=2, stroke_fill=(0, 0, 0))
        y += 30
    return lay


def outro_card() -> Image.Image:
    """Brand end card: big Orbit logo, name, handle and slogan."""
    card = Image.new("RGBA", (W, H), BG + (255,))
    d = ImageDraw.Draw(card)
    lg = logo(460)
    card.alpha_composite(lg, ((W - lg.width) // 2, 470))
    f = font(92)
    w1, w2 = f.getlength("Globe Watch "), f.getlength("Now")
    x = (W - (w1 + w2)) / 2
    d.text((x, 1010), "Globe Watch ", font=f, fill=TEXT)
    d.text((x + w1, 1010), "Now", font=f, fill=MINT)
    sf = font(34, bold=False)
    d.text(((W - sf.getlength(" ".join(SLOGAN))) / 2, 1140), " ".join(SLOGAN), font=sf, fill=MUTED)
    hf = font(56)
    d.text(((W - hf.getlength(HANDLE)) / 2, 1290), HANDLE, font=hf, fill=MINT)
    ff = font(36, bold=False)
    d.text(((W - ff.getlength("Follow for checked world news")) / 2, 1380), "Follow for checked world news",
           font=ff, fill=TEXT)
    return card


def cover(img: Image.Image, w: int, h: int) -> Image.Image:
    """Scales and crops a picture so it fills w x h (like a phone wallpaper)."""
    img = img.convert("RGB")
    s = max(w / img.width, h / img.height)
    nw, nh = max(w, int(img.width * s + 0.5)), max(h, int(img.height * s + 0.5))
    img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    left, top = (nw - w) // 2, (nh - h) // 2
    return img.crop((left, top, left + w, top + h))


def _darken(img: Image.Image, amount: float = 0.82) -> Image.Image:
    return Image.eval(img, lambda v: int(v * amount))


class Clip:
    """Reads a video clip frame by frame (via ffmpeg), already cropped to 1080x1920. Loops if too short."""

    def __init__(self, path: str, fps: int):
        self.path, self.fps = path, fps
        self.proc = None
        self.last = None

    def _open(self):
        vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={self.fps}"
        self.proc = subprocess.Popen([ffmpeg_exe(), "-loglevel", "error", "-i", self.path, "-an", "-vf", vf,
                                      "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                     stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)

    def next(self) -> Image.Image:
        size = W * H * 3
        for _ in range(2):
            if self.proc is None:
                self._open()
            buf = self.proc.stdout.read(size)
            if len(buf) == size:
                self.last = _darken(Image.frombytes("RGB", (W, H), buf))
                return self.last
            self.close()                     # end of clip: start again
            if self.last is None:
                break
        if self.last is None:
            raise RuntimeError("clip onleesbaar")
        return self.last

    def close(self):
        if self.proc:
            self.proc.stdout.close()
            self.proc.kill()
            self.proc.wait()
            self.proc = None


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
        d.ellipse([c - r, c - r, c + r, c + r], outline=CORAL + (a,), width=6)
    d.ellipse([c - 20, c - 20, c + 20, c + 20], fill=CORAL + (255,), outline=TEXT + (255,), width=5)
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


def _map_frame(base: Image.Image, mx: float, my: float, t: float, duration: float) -> Image.Image:
    z = OVERSCAN + (OVERSCAN * ZOOM_END - OVERSCAN) * _ease(min(1.0, t / max(duration, 0.1)))
    cw, ch = W * OVERSCAN / z, H * OVERSCAN / z
    box = (mx - cw / 2, my - ch * MARK_Y, mx + cw / 2, my + ch * (1 - MARK_Y))
    return base.transform((W, H), Image.Transform.EXTENT, box, Image.Resampling.BILINEAR)


def _photo_frame(big: Image.Image, local: float, length: float, flip: bool) -> Image.Image:
    """Slow zoom + pan over a photo (the 'Ken Burns' effect)."""
    p = _ease(min(1.0, local / max(length, 0.1)))
    z = 1.0 + 0.10 * p
    cw, ch = big.width / (PHOTO_OVERSCAN * z), big.height / (PHOTO_OVERSCAN * z)
    cx = big.width / 2 + (big.width - cw) / 2 * (0.5 - p) * (1 if flip else -1)
    cy = big.height / 2
    box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
    return big.transform((W, H), Image.Transform.EXTENT, box, Image.Resampling.BILINEAR)


PHOTO_OVERSCAN = 1.15


def plan_scenes(spans: list[tuple[float, float]], media: list[dict], duration: float) -> list[dict]:
    """First and last sentence on the map; the sentences in between show the photos / clip."""
    scenes = []
    n = len(spans)
    mid = list(range(1, n - 1)) if n > 2 else ([1] if n == 2 else [])
    for i, (a, b) in enumerate(spans):
        start = 0.0 if i == 0 else a
        end = duration if i == n - 1 else spans[i + 1][0]
        item = media[mid.index(i) % len(media)] if media and i in mid else None
        scenes.append({"start": start, "end": end, "media": item})
    return scenes


def render(spec: dict, audio: Path, subs: list[tuple[float, float, str]], out: Path,
           thumb: Path | None = None, fps: int = FPS) -> None:
    """spec: title, status, level, sources, place_label, loc, duration (seconds), scenes (see plan_scenes)."""
    base, (mx, my) = draw_map(spec.get("loc"))
    overlay = static_layer(spec)
    places = place_layer(spec.get("place_label"))
    show_marker = spec.get("loc") is not None
    duration = spec["duration"]
    scenes = spec.get("scenes") or [{"start": 0.0, "end": duration, "media": None}]
    n = max(1, int(round(duration * fps)))

    prepared = {}                        # scene index -> (kind, data, layer)

    def prepare(k: int):
        if k in prepared:
            return prepared[k]
        item = scenes[k]["media"]
        res = ("map", None, None)
        try:
            if item and item["kind"] == "photo":
                with Image.open(item["path"]) as im:
                    big = _darken(cover(im, int(W * PHOTO_OVERSCAN), int(H * PHOTO_OVERSCAN)))
                res = ("photo", big, media_layer(item))
            elif item and item["kind"] == "video":
                res = ("video", Clip(item["path"], fps), media_layer(item))
        except Exception as exc:  # noqa: BLE001 - a broken file falls back to the map
            print(f"[WARN] Beeld overgeslagen ({type(exc).__name__}): {item.get('title') if item else ''}")
        prepared[k] = res
        return res

    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-i", str(audio),
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
           "-shortest", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    sub_imgs = {}
    bar_bg = (24, 34, 40)
    outro = outro_card()
    outro_from = max(0.0, duration - OUTRO_S)
    try:
        for i in range(n):
            t = i / fps
            k = next((j for j, sc in enumerate(scenes) if sc["start"] <= t < sc["end"]), len(scenes) - 1)
            kind, data, layer = prepare(k)
            if kind == "photo":
                frame = _photo_frame(data, t - scenes[k]["start"], scenes[k]["end"] - scenes[k]["start"], k % 2 == 0)
            elif kind == "video":
                try:
                    frame = data.next()
                except Exception:  # noqa: BLE001
                    prepared[k] = ("map", None, None)
                    kind, frame = "map", _map_frame(base, mx, my, t, duration)
            else:
                frame = _map_frame(base, mx, my, t, duration)
            frame = frame.convert("RGBA")
            if kind == "map":
                if show_marker:
                    mp = marker_patch((t * 0.8) % 1.0)
                    frame.alpha_composite(mp, (int(W / 2 - mp.width / 2), int(H * MARK_Y - mp.height / 2)))
                if places:
                    frame.alpha_composite(places)
            frame.alpha_composite(overlay)
            if kind != "map" and layer is not None:
                frame.alpha_composite(layer)
            for start, end, text in subs:
                if start <= t < end:
                    if text not in sub_imgs:
                        sub_imgs[text] = subtitle_image(text)
                    pop = min(1.0, (t - start) / 0.12)     # quick pop-in
                    frame.alpha_composite(sub_imgs[text], (0, int(1080 + 18 * (1 - pop))))
                    break
            if t >= outro_from:              # fade to the brand end card
                a = min(1.0, (t - outro_from) / 0.35)
                frame = Image.blend(frame, outro, a) if a < 1 else outro.copy()
            d = ImageDraw.Draw(frame)
            d.rectangle([0, H - 14, W, H], fill=bar_bg)
            d.rectangle([0, H - 14, int(W * (i + 1) / n), H], fill=MINT)
            rgb = frame.convert("RGB")
            if thumb is not None and i == min(n - 1, int(1.5 * fps)):
                rgb.save(thumb, quality=88)
            proc.stdin.write(rgb.tobytes())
    finally:
        proc.stdin.close()
        code = proc.wait()
        for kind, data, _ in prepared.values():
            if kind == "video":
                data.close()
    if code != 0:
        raise RuntimeError(f"ffmpeg stopte met foutcode {code}")
