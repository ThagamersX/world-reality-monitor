"""
Globe Watch Now video - picture.

Vertical 1080x1920 video in a calm, edited newsroom style:
- full-screen real pictures (event photos, satellite, ShakeMap, archive photos) with a slow push-in,
  short crossfades between shots;
- a clean locator map (full screen when there is no picture, or as a small inset on the first shot);
- the headline with a small kicker ("EARTHQUAKE · TURKEY") on the first shot;
- sentence captions in a quiet box at the lower third (no word-by-word "karaoke" subtitles);
- a small brand mark top left, the photo credit under it, the sources at the end, a short end card.

Every frame is drawn with Pillow and sent to ffmpeg, which adds the voice (and optional music).
Map: Natural Earth (public domain). Font: Inter (SIL Open Font License).
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
W, H = 1080, 1920
FPS = int(os.environ.get("WRM_VIDEO_FPS", "30"))
SAFE_X = 60                # keep text away from the edges
CAPTION_BOTTOM = 1470      # TikTok / Shorts buttons cover the bottom ~400 px and the right ~140 px
TEXT_W = W - SAFE_X - 150
XFADE = 0.18               # crossfade between shots (seconds)
OUTRO_S = 1.6
MARK_Y = 0.40

# Globe Watch Now colours (branding/kleuren.md)
BG = (5, 8, 12)               # #05080c
SEA = (9, 15, 20)
LAND = (30, 40, 46)
LAND_HI = (36, 74, 68)        # the country where it happens: a quiet mint tint
BORDER = (58, 72, 78)
MINT = (62, 230, 196)         # #3ee6c4
CORAL = (255, 93, 77)         # #ff5d4d
AMBER = (255, 194, 75)        # #ffc24b
TEXT = (232, 240, 242)        # #e8f0f2
MUTED = (141, 156, 165)       # #8d9ca5
WHITE = (255, 255, 255)
BRAND = "Globe Watch Now"
HANDLE = "@globewatchnow"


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


# Only shown when the news is NOT (yet) solid; confirmed news needs no badge.
STATUS_KICKER = {"unconfirmed": ("UNCONFIRMED", AMBER), "partial": ("DEVELOPING", AMBER),
                 "disputed": ("DISPUTED", CORAL)}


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
    return lines or [""]


def split_caption(text: str, max_chars: int = 78) -> list[str]:
    """A sentence becomes one caption, or two halves at a natural break if it is long."""
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return [text]
    words = text.split()
    best, best_score = len(words) // 2, 1e9
    for i in range(2, len(words) - 1):
        left = " ".join(words[:i])
        score = abs(len(left) - len(text) / 2)
        if left.endswith((",", ";", ":")):
            score -= 18
        if words[i].lower() in ("and", "but", "while", "after", "as", "which", "who", "because"):
            score -= 10
        if score < best_score:
            best, best_score = i, score
    return [" ".join(words[:best]), " ".join(words[best:])]


def _tracked(d: ImageDraw.ImageDraw, xy, text: str, fnt, fill, spacing: float) -> float:
    """Text with letter spacing (for small capitals labels). Returns the width."""
    x, y = xy
    for ch in text:
        d.text((x, y), ch, font=fnt, fill=fill)
        x += fnt.getlength(ch) + spacing
    return x - xy[0]


def _shadow_text(lay: Image.Image, xy, text: str, fnt, fill, spacing: float = 0.0, blur: int = 6, alpha: int = 170):
    sh = Image.new("RGBA", lay.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    if spacing:
        _tracked(sd, (xy[0] + 2, xy[1] + 3), text, fnt, (0, 0, 0, alpha), spacing)
    else:
        sd.text((xy[0] + 2, xy[1] + 3), text, font=fnt, fill=(0, 0, 0, alpha))
    lay.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)))
    d = ImageDraw.Draw(lay)
    if spacing:
        return _tracked(d, xy, text, fnt, fill, spacing)
    d.text(xy, text, font=fnt, fill=fill)
    return fnt.getlength(text)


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
        return 18.0
    return 22.0 if loc.get("kind") == "city" else 30.0


def draw_map(loc: dict | None, size: tuple[int, int], span: float, mark_y: float = MARK_Y,
             ) -> tuple[Image.Image, tuple[float, float]]:
    """Flat, quiet map. Returns the picture and where the place is on it (pixels)."""
    bw, bh = size
    lat0, lon0 = (loc["lat"], loc["lon"]) if loc else (20.0, 10.0)
    scale = bw / span
    cx, cy = bw / 2, bh * mark_y
    my0 = _merc_y(lat0)

    def to_px(lon: float, lat: float, shift: float = 0.0) -> tuple[float, float]:
        return cx + (lon + shift - lon0) * scale, cy - (_merc_y(lat) - my0) * scale

    img = Image.new("RGB", (bw, bh), SEA)
    d = ImageDraw.Draw(img)
    hi = country_at(lat0, lon0) if loc else None
    width = 2 if span < 60 else 1
    for c in world():
        fill = LAND_HI if c["n"] == hi else LAND
        for ring in c["r"]:
            for sh in (-360.0, 0.0, 360.0):
                pts = [to_px(x, y, sh) for x, y in ring]
                xs = [p[0] for p in pts]
                if max(xs) < -50 or min(xs) > bw + 50:
                    continue
                d.polygon(pts, fill=fill, outline=BORDER, width=width)
    return img, (cx, cy)


def pin(d: ImageDraw.ImageDraw, x: float, y: float, r: float = 16, halo: float = 0.0):
    """A plain map pin: coral dot, white ring, soft halo."""
    if halo > 0:
        hr = r + 34 * halo
        d.ellipse([x - hr, y - hr, x + hr, y + hr], fill=CORAL + (int(70 * (1 - halo)),))
    d.ellipse([x - r - 5, y - r - 5, x + r + 5, y + r + 5], fill=WHITE + (255,))
    d.ellipse([x - r, y - r, x + r, y + r], fill=CORAL + (255,))


def locator_inset(loc: dict, place: str | None) -> Image.Image:
    """Small rounded map card (for the first shot when it is a photo)."""
    s = 300
    big, _ = draw_map(loc, (s * 2, s * 2), span_for(loc) * 2.2, mark_y=0.5)
    card = big.resize((s, s), Image.Resampling.LANCZOS).convert("RGBA")
    pin(ImageDraw.Draw(card), s / 2, s / 2, r=9)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, s - 1, s - 1], radius=22, fill=255)
    out = Image.new("RGBA", (s, s + (52 if place else 0)), (0, 0, 0, 0))
    out.paste(card, (0, 0), mask)
    ImageDraw.Draw(out).rounded_rectangle([0, 0, s - 1, s - 1], radius=22, outline=(255, 255, 255, 90), width=2)
    if place:
        f = font(24, bold=False)
        _shadow_text(out, (4, s + 14), wrap(place, f, s, 1)[0], f, TEXT, blur=4)
    return out


# ---------------------------------------------------------------------------
# Layers
# ---------------------------------------------------------------------------
@lru_cache(maxsize=None)
def logo(size: int) -> Image.Image:
    with Image.open(ASSETS / "logo_600.png") as im:
        return im.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)


def brand_layer() -> Image.Image:
    """Small brand mark top left, like a TV channel bug."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for y in range(260):                         # soft top shade so the mark is readable
        d.line([(0, y), (W, y)], fill=(0, 0, 0, int(120 * (1 - y / 260) ** 2)))
    lay.alpha_composite(logo(58), (SAFE_X - 6, 58))
    _shadow_text(lay, (SAFE_X + 62, 74), "GLOBE WATCH NOW", font(25), TEXT, spacing=2.2, blur=5)
    return lay


def lower_shade() -> Image.Image:
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    top = 900
    for y in range(top, H):
        d.line([(0, y), (W, y)], fill=(0, 0, 0, int(200 * ((y - top) / (H - top)) ** 1.6)))
    return lay


def credit_layer(text: str, boxed: bool = False) -> Image.Image:
    """Where the picture comes from. Footage from the sources gets a small, clearly readable box."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if boxed:
        f = font(24, bold=False)
        line = wrap(text, f, W - 2 * SAFE_X - 140, 1)[0]
        d = ImageDraw.Draw(lay)
        d.rounded_rectangle([SAFE_X - 4, 138, SAFE_X + 22 + f.getlength(line), 184], radius=10, fill=(0, 0, 0, 175))
        d.text((SAFE_X + 10, 146), line, font=f, fill=TEXT)
        return lay
    f = font(21, bold=False)
    _shadow_text(lay, (SAFE_X, 142), wrap(text, f, W - 2 * SAFE_X - 120, 1)[0], f, (215, 222, 226), blur=4, alpha=200)
    return lay


def title_layer(kicker: str, kicker_colour, headline: str) -> Image.Image:
    """Opening headline block, lower third, left aligned."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hf = font(70)
    lines = wrap(headline, hf, TEXT_W, 4)
    y = CAPTION_BOTTOM - len(lines) * 82
    if kicker:
        _shadow_text(lay, (SAFE_X, y - 56), kicker, font(28), kicker_colour, spacing=2.4, blur=5)
    for line in lines:
        _shadow_text(lay, (SAFE_X, y), line, hf, WHITE, blur=8, alpha=200)
        y += 82
    return lay


SOURCES_H = 56


ANALYSIS_TAG = "ANALYSIS  ·  NOT CONFIRMED"
TAG_H = 52


def caption_image(text: str, sources: str | None = None, analysis: bool = False) -> Image.Image:
    """Sentence caption in a quiet dark box (lower third). Analysis lines get an amber bar and tag on top,
    so nobody mistakes a guess for a fact."""
    f = font(50, bold=False)
    lines = wrap(text, f, TEXT_W - 52, 4)
    lh = 64
    box_h = 36 + lh * len(lines)
    top = TAG_H if analysis else 0
    width = int(max(f.getlength(l) for l in lines)) + 52
    img = Image.new("RGBA", (W, top + box_h + (SOURCES_H if sources else 0)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if analysis:
        tf = font(24)
        tw = int(tf.getlength(ANALYSIS_TAG) + 2.0 * len(ANALYSIS_TAG)) + 28
        d.rounded_rectangle([SAFE_X - 4, 0, SAFE_X - 4 + tw, TAG_H - 10], radius=8, fill=AMBER + (235,))
        _tracked(d, (SAFE_X + 10, 8), ANALYSIS_TAG, tf, (12, 14, 18), 2.0)
    d.rounded_rectangle([SAFE_X - 4, top, SAFE_X - 4 + width, top + box_h], radius=14, fill=(5, 8, 12, 205))
    if analysis:
        d.rectangle([SAFE_X - 4, top + 10, SAFE_X + 3, top + box_h - 10], fill=AMBER + (255,))
    for i, line in enumerate(lines):
        d.text((SAFE_X + 22, top + 16 + i * lh), line, font=f, fill=(255, 236, 200) if analysis else TEXT)
    if sources:
        sf = font(25, bold=False)
        _shadow_text(img, (SAFE_X, top + box_h + 18), wrap(sources, sf, TEXT_W, 1)[0], sf, MUTED, blur=4)
    return img


POST_IN, POST_OUT = 0.25, 3.2


def post_card(post: dict) -> Image.Image:
    """The post the footage comes from, as a small card (name, @handle · platform, first words of the text).
    This is how news channels show "this is what is circulating online"."""
    nf, hf, bf = font(34), font(26, bold=False), font(32, bold=False)
    text = " ".join((post.get("text") or "").split())
    text = re.sub(r"https?://\S+", "", text).strip()
    body = wrap(text, bf, W - 2 * SAFE_X - 64, 3) if text else []
    if body and len(" ".join(body)) < len(text):
        body[-1] = body[-1].rstrip(" .,") + "…"
    h = 128 + 44 * len(body) + (14 if body else 0)
    card = Image.new("RGBA", (W - 2 * SAFE_X, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(card)
    d.rounded_rectangle([0, 0, card.width - 1, h - 1], radius=22, fill=(16, 20, 26, 232), outline=(60, 70, 80, 255))
    initials = "".join(w[0] for w in (post.get("name") or "?").split()[:2]).upper() or "?"
    d.ellipse([28, 26, 100, 98], fill=(52, 62, 74, 255))
    d.text((64, 62), initials, font=font(30), fill=TEXT, anchor="mm")
    d.text((120, 26), wrap(post.get("name") or "", nf, card.width - 160, 1)[0], font=nf, fill=WHITE)
    handle = f"{post.get('handle', '')}  ·  {post.get('platform', '')}".strip(" ·")
    d.text((120, 68), wrap(handle, hf, card.width - 160, 1)[0], font=hf, fill=MUTED)
    for i, line in enumerate(body):
        d.text((32, 124 + i * 44), line, font=bf, fill=TEXT)
    return card


def outro_card() -> Image.Image:
    card = Image.new("RGBA", (W, H), BG + (255,))
    d = ImageDraw.Draw(card)
    lg = logo(300)
    card.alpha_composite(lg, ((W - lg.width) // 2, 600))
    f = font(76)
    w1, w2 = f.getlength("Globe Watch "), f.getlength("Now")
    x = (W - (w1 + w2)) / 2
    d.text((x, 950), "Globe Watch ", font=f, fill=TEXT)
    d.text((x + w1, 950), "Now", font=f, fill=MINT)
    hf = font(40, bold=False)
    d.text(((W - hf.getlength(HANDLE)) / 2, 1060), HANDLE, font=hf, fill=MUTED)
    return card


def cover(img: Image.Image, w: int, h: int) -> Image.Image:
    """Scales and crops a picture so it fills w x h."""
    img = img.convert("RGB")
    s = max(w / img.width, h / img.height)
    nw, nh = max(w, int(img.width * s + 0.5)), max(h, int(img.height * s + 0.5))
    img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    left, top = (nw - w) // 2, (nh - h) // 2
    return img.crop((left, top, left + w, top + h))


def contain_on_blur(img: Image.Image, w: int, h: int) -> Image.Image:
    """Whole picture visible (e.g. a ShakeMap), on a blurred, darkened copy of itself."""
    img = img.convert("RGB")
    bg = Image.eval(cover(img, w, h).filter(ImageFilter.GaussianBlur(40)), lambda v: int(v * 0.45))
    s = min((w - 40) / img.width, (h * 0.62) / img.height)
    fg = img.resize((int(img.width * s), int(img.height * s)), Image.Resampling.LANCZOS)
    bg.paste(fg, ((w - fg.width) // 2, int(h * 0.40 - fg.height / 2)))
    return bg


def _grade(img: Image.Image) -> Image.Image:
    """Very light darkening so white text stays readable on bright photos."""
    return Image.eval(img, lambda v: int(v * 0.9))


def video_size(path: str) -> tuple[int, int]:
    import re
    r = subprocess.run([ffmpeg_exe(), "-i", path], capture_output=True, text=True)
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", r.stderr)
    return (int(m.group(1)), int(m.group(2))) if m else (W, H)


class Clip:
    """Reads a video clip frame by frame (via ffmpeg), as 1080x1920 frames, without its sound.
    Vertical clips fill the screen; landscape clips are shown whole, on a blurred copy of themselves
    (the usual way news channels show horizontal footage in a vertical video).
    When the clip ends, its last frame stays on screen."""

    def __init__(self, path: str, fps: int, start: float = 0.0):
        self.path, self.fps, self.start = path, fps, start
        self.proc = None
        self.last = None
        self.done = False

    def _open(self):
        vw, vh = video_size(self.path)
        if vw / max(vh, 1) < 0.8:          # vertical footage: fill the screen
            filt = ["-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={self.fps}"]
        else:                              # landscape: whole picture, blurred background
            filt = ["-filter_complex",
                    f"[0:v]split=2[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                    f"boxblur=28:2,eq=brightness=-0.22[bg];[b]scale={W}:-2[fg];"
                    f"[bg][fg]overlay=(W-w)/2:{int(H * 0.40)}-h/2,fps={self.fps}"]
        self.proc = subprocess.Popen([ffmpeg_exe(), "-loglevel", "error", "-ss", str(self.start), "-i", self.path,
                                      "-an", *filt, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                     stdout=subprocess.PIPE, stdin=subprocess.DEVNULL)

    def next(self) -> Image.Image:
        if not self.done:
            if self.proc is None:
                self._open()
            buf = self.proc.stdout.read(W * H * 3)
            if len(buf) == W * H * 3:
                self.last = _grade(Image.frombytes("RGB", (W, H), buf))
                return self.last
            self.done = True
            self.close()
        if self.last is None:
            raise RuntimeError("clip onleesbaar")
        return self.last

    def close(self):
        if self.proc:
            self.proc.stdout.close()
            self.proc.kill()
            self.proc.wait()
            self.proc = None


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
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def plan_scenes(spans: list[tuple[float, float]], media: list[dict], duration: float) -> list[dict]:
    """One shot per sentence. Pictures of the event first (then the map, then archive pictures).
    Without pictures of the event the map opens. Without any picture the map alternates close / wide."""
    event = [m for m in media if m.get("label") in ("source", "event")]
    archive = [m for m in media if m.get("label") not in ("source", "event")]
    seq = (event + [None] + archive) if event else ([None] + archive)
    content_end = max(0.0, duration - OUTRO_S)
    scenes, n_maps = [], 0
    for i, (a, _b) in enumerate(spans):
        if i < len(seq):
            item = seq[i]
        elif media:
            item = media[(i - len(seq)) % len(media)] if (i - len(seq)) % 2 == 0 else None
        else:
            item = None
        zoom = "close"
        if item is None:
            zoom = "close" if n_maps % 2 == 0 else "wide"
            n_maps += 1
        start = 0.0 if i == 0 else max(0.0, a - 0.15)          # cut just before the sentence starts
        end = content_end if i == len(spans) - 1 else max(start + 0.5, spans[i + 1][0] - 0.15)
        scenes.append({"start": start, "end": end, "media": item, "map_zoom": zoom})
    return scenes


def mix_audio_args(voice: Path, music: Path | None) -> tuple[list[str], list[str]]:
    """ffmpeg inputs + filters: voice levelled to -14 LUFS (what TikTok/YouTube expect); optional music
    quietly underneath, ducking under the voice."""
    if music and music.exists():
        inputs = ["-i", str(voice), "-stream_loop", "-1", "-i", str(music)]
        filt = ("[1:a]aresample=44100,asplit=2[v1][v2];"
                "[2:a]aresample=44100,volume=0.22,afade=t=in:d=1.2[m];"
                "[m][v2]sidechaincompress=threshold=0.03:ratio=8:attack=15:release=450[md];"
                "[v1][md]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
        return inputs, ["-filter_complex", filt, "-map", "0:v", "-map", "[a]"]
    return ["-i", str(voice)], ["-filter_complex", "[1:a]aresample=44100,loudnorm=I=-14:TP=-1.5:LRA=11[a]",
                                "-map", "0:v", "-map", "[a]"]


def render(spec: dict, audio: Path, captions: list[tuple[float, float, str, bool]], out: Path,
           thumb: Path | None = None, fps: int = FPS, music: Path | None = None) -> None:
    """spec: title, kicker, status, sources, place_label, loc, duration, scenes (plan_scenes).
    captions: (start, end, text, is_last_sentence)."""
    duration = spec["duration"]
    loc = spec.get("loc")
    scenes = spec.get("scenes") or [{"start": 0.0, "end": duration, "media": None, "map_zoom": "close"}]
    n = max(1, int(round(duration * fps)))
    content_end = max(0.0, duration - OUTRO_S)

    span = span_for(loc)
    maps: dict[str, tuple] = {}

    def map_base(zoom: str):
        if zoom not in maps:
            maps[zoom] = draw_map(loc, (int(W * 1.12), int(H * 1.12)), span if zoom == "close" else span * 3.2)
        return maps[zoom]

    brand = brand_layer()
    shade = lower_shade()
    kick_text, kick_col = spec.get("kicker", ""), MINT
    sk = STATUS_KICKER.get(status_kind(spec.get("status", "")))
    if sk:
        kick_text = f"{sk[0]}  ·  {kick_text}" if kick_text else sk[0]
        kick_col = sk[1]
    title = title_layer(kick_text, kick_col, spec["title"])
    empty = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    inset = locator_inset(loc, spec.get("place_label")) if loc else None
    outro = outro_card()
    caption_imgs: dict[tuple, Image.Image] = {}
    post_cards: dict[int, Image.Image | None] = {}

    def post_layer(k: int):
        if k not in post_cards:
            item = scenes[k].get("media") or {}
            try:
                post_cards[k] = post_card(item["post"]) if item.get("post") else None
            except Exception:  # noqa: BLE001 - a card is a nice extra, never a reason to fail
                post_cards[k] = None
        return post_cards[k]
    prepared: dict[int, tuple] = {}

    def prepare(k: int):
        if k in prepared:
            return prepared[k]
        item = scenes[k]["media"]
        res = ("map", None, None)
        try:
            if item and item["kind"] == "photo":
                with Image.open(item["path"]) as im:
                    fit = item.get("fit") or ("contain" if im.width / im.height > 1.2 else "cover")
                    big = (contain_on_blur(im, int(W * 1.08), int(H * 1.08)) if fit == "contain"
                           else _grade(cover(im, int(W * 1.08), int(H * 1.08))))
                res = ("photo", big, credit_layer(item.get("credit", ""), boxed=item.get("label") == "source"))
            elif item and item["kind"] == "video":
                res = ("video", Clip(item["path"], fps, start=float(item.get("start", 0.0))),
                       credit_layer(item.get("credit", ""), boxed=item.get("label") == "source"))
        except Exception as exc:  # noqa: BLE001 - a broken file falls back to the map
            print(f"[WARN] Beeld overgeslagen ({type(exc).__name__}): {item.get('title') if item else ''}")
        prepared[k] = res
        return res

    def shot(k: int, t: float) -> tuple[Image.Image, str]:
        sc = scenes[k]
        local, length = t - sc["start"], max(0.1, sc["end"] - sc["start"])
        kind, data, layer = prepare(k)
        frame = None
        if kind == "video":
            try:
                frame = data.next().convert("RGBA")
            except Exception:  # noqa: BLE001
                prepared[k] = ("map", None, None)
                kind = "map"
        if kind == "photo":
            p = _ease(local / length)
            z = 1.0 + 0.06 * p
            cw, ch = data.width / (1.08 * z), data.height / (1.08 * z)
            dx = (data.width - cw) / 2 * (0.35 if k % 2 else -0.35) * p
            box = (data.width / 2 - cw / 2 + dx, data.height / 2 - ch / 2,
                   data.width / 2 + cw / 2 + dx, data.height / 2 + ch / 2)
            frame = data.transform((W, H), Image.Transform.EXTENT, box, Image.Resampling.BILINEAR).convert("RGBA")
        if kind == "map":
            base, (mx, my) = map_base(sc.get("map_zoom", "close"))
            z = 1.12 * (1.0 + 0.05 * _ease(local / length))
            cw, ch = W * 1.12 / z, H * 1.12 / z
            box = (mx - cw / 2, my - ch * MARK_Y, mx + cw / 2, my + ch * (1 - MARK_Y))
            frame = base.transform((W, H), Image.Transform.EXTENT, box, Image.Resampling.BILINEAR).convert("RGBA")
            if loc:
                halo = (local % 1.6) / 1.6 if local < 3.2 else 0.0
                pin(ImageDraw.Draw(frame), W / 2, H * MARK_Y, r=15, halo=halo)
                place = spec.get("place_label")
                if place and k != 0:
                    f = font(30, bold=False)
                    _shadow_text(frame, (W / 2 + 34, H * MARK_Y - 18), wrap(place, f, W / 2 - 100, 1)[0], f, TEXT)
        elif layer is not None:
            frame.alpha_composite(layer)
        return frame, kind

    cmd_in, cmd_map = mix_audio_args(audio, music)
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           *cmd_in, *cmd_map,
           "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-shortest", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(n):
            t = i / fps
            if t >= content_end + 0.3:
                frame = outro.copy()
            else:
                k = next((j for j, sc in enumerate(scenes) if sc["start"] <= t < sc["end"]), len(scenes) - 1)
                frame, kind = shot(k, t)
                if k > 0 and t - scenes[k]["start"] < XFADE:      # crossfade from the previous shot
                    prev, _ = shot(k - 1, t)
                    frame = Image.blend(prev, frame, (t - scenes[k]["start"]) / XFADE)
                frame.alpha_composite(shade)
                frame.alpha_composite(brand)
                if k == 0:
                    a = _ease((t - 0.2) / 0.35)
                    if a > 0:
                        frame.alpha_composite(title if a >= 1 else Image.blend(empty, title, a))
                    if inset is not None and kind != "map":
                        frame.alpha_composite(inset, (W - SAFE_X - inset.width, 140))
                else:
                    for start, end, text, last, *rest in captions:
                        if start <= t < end:
                            src = spec.get("sources") if last else None
                            ana = bool(rest and rest[0])
                            key = (text, bool(src), ana)
                            if key not in caption_imgs:
                                caption_imgs[key] = caption_image(text, src, ana)
                            ci = caption_imgs[key]
                            a = _ease((t - start) / 0.14)
                            if a < 1:
                                ci = ci.copy()
                                ci.putalpha(ci.getchannel("A").point(lambda v, a=a: int(v * a)))
                            top = CAPTION_BOTTOM - (ci.height - (SOURCES_H if src else 0))
                            frame.alpha_composite(ci, (0, top))
                            break
                pc = post_layer(k) if kind in ("video", "photo") else None
                local = t - scenes[k]["start"]
                if pc is not None and POST_IN <= local < POST_OUT:
                    a = min(_ease((local - POST_IN) / 0.3), _ease((POST_OUT - local) / 0.3))
                    if a < 1:
                        pc = pc.copy()
                        pc.putalpha(pc.getchannel("A").point(lambda v, a=a: int(v * a)))
                    frame.alpha_composite(pc, (SAFE_X, 220 + (inset.height + 20 if k == 0 and inset is not None else 0)))
                if t >= content_end:                       # fade to the end card
                    frame = Image.blend(frame, outro, _ease((t - content_end) / 0.3))
            rgb = frame.convert("RGB")
            if thumb is not None and i == min(n - 1, int(0.9 * fps)):
                rgb.save(thumb, quality=90)
            proc.stdin.write(rgb.tobytes())
    finally:
        proc.stdin.close()
        code = proc.wait()
        for kind, data, _ in prepared.values():
            if kind == "video":
                data.close()
    if code != 0:
        raise RuntimeError(f"ffmpeg stopte met foutcode {code}")
