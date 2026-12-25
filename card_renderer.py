from __future__ import annotations

import hashlib
import io
import math
import os
import random
import threading
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import emoji
import httpx
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent


def _resolve_data_dir() -> Path:
    env_dir = os.getenv("DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    data_mount = Path("/data")
    if data_mount.is_dir() and os.access(data_mount, os.W_OK):
        return data_mount
    return BASE_DIR


DATA_DIR = _resolve_data_dir()
FONT_PATH = BASE_DIR / "Rubik.ttf"


def _load_font(size: int, weight: str = "Medium") -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(FONT_PATH), size)
    try:
        font.set_variation_by_name(weight)
    except (OSError, ValueError):
        pass
    return font


EMOJI_CACHE_DIR = DATA_DIR / ".emoji_cache"
APPLE_EMOJI_FONT_PATH = Path("/System/Library/Fonts/Apple Color Emoji.ttc")

DEFAULT_THEME = "light"

THEMES: Dict[str, Dict] = {
    "light": {
        "label": "☀️ Светлая",
        "is_dark": False,
        "bg": (255, 255, 255),
        "bg_bottom": None,
        "border": (226, 232, 240),
        "border_alpha": 220,
        "border_width": 2,
        "badge_bg": (226, 232, 240, 175),
        "badge_fg": (71, 85, 105, 225),
        "text": (24, 26, 32),
        "avatar_ring": (226, 232, 240, 220),
        "pad_top": 34,
        "pad_bottom": 34,
        "decor": None,
        "palettes": [
            # (circle_bg, skin, skin_shade, shirt, shirt_shade, hair_hat, accent)
            ((237, 233, 254), (247, 214, 192), (232, 192, 168), (109, 93, 211), (86, 70, 184), (62, 52, 92), (255, 255, 255)),
            ((219, 242, 237), (243, 206, 182), (225, 184, 158), (42, 157, 143), (31, 126, 114), (45, 58, 66), (255, 248, 235)),
            ((254, 232, 224), (249, 218, 198), (233, 196, 173), (231, 111, 81), (199, 86, 58), (74, 52, 46), (255, 245, 238)),
            ((224, 238, 252), (240, 200, 176), (220, 176, 150), (59, 130, 246), (37, 99, 235), (48, 56, 72), (248, 250, 252)),
            ((254, 243, 215), (246, 212, 189), (228, 190, 164), (217, 119, 6), (180, 95, 5), (82, 58, 42), (255, 251, 235)),
        ],
    },
    "dark": {
        "label": "🌙 Тёмная",
        "is_dark": True,
        "bg": (24, 32, 42),
        "bg_bottom": None,
        "border": (46, 59, 77),
        "border_alpha": 220,
        "border_width": 1,
        "badge_bg": (51, 65, 85, 175),
        "badge_fg": (203, 213, 225, 225),
        "text": (241, 245, 249),
        "avatar_ring": (62, 78, 100, 220),
        "pad_top": 34,
        "pad_bottom": 34,
        "decor": None,
        "palettes": [
            ((49, 46, 86), (238, 202, 178), (215, 176, 150), (139, 122, 246), (110, 92, 218), (44, 40, 68), (226, 232, 240)),
            ((28, 61, 66), (234, 196, 170), (212, 170, 144), (56, 189, 172), (38, 150, 136), (34, 48, 56), (224, 242, 241)),
            ((74, 43, 46), (242, 208, 184), (218, 182, 156), (244, 114, 94), (212, 86, 68), (56, 40, 38), (254, 226, 226)),
            ((30, 52, 82), (236, 198, 174), (214, 174, 148), (96, 165, 250), (62, 132, 222), (36, 46, 64), (224, 242, 254)),
            ((66, 56, 34), (240, 204, 180), (218, 180, 154), (245, 178, 66), (210, 146, 38), (58, 46, 34), (254, 243, 199)),
        ],
    },
    "newyear": {
        "label": "🎄 Новогодняя",
        "is_dark": True,
        "bg": (15, 33, 56),
        "bg_bottom": (26, 53, 84),
        "border": (110, 155, 200),
        "border_alpha": 85,
        "border_width": 1,
        "badge_bg": (148, 190, 232, 62),
        "badge_fg": (226, 240, 255, 220),
        "text": (248, 251, 255),
        "avatar_ring": (165, 202, 236, 150),
        "pad_top": 52,
        "pad_bottom": 34,
        "header_inset": 24,
        "min_height": 156,
        "decor": "newyear",
        "palettes": [
            # Santa palette
            ((34, 72, 62), (246, 212, 188), (224, 186, 160), (196, 52, 56), (158, 38, 42), (196, 52, 56), (248, 248, 250)),
            # Elf palette
            ((112, 42, 46), (247, 216, 194), (226, 190, 166), (48, 138, 86), (36, 108, 66), (48, 138, 86), (248, 248, 250)),
            # Winter cozy palette
            ((42, 66, 98), (244, 208, 184), (222, 184, 158), (212, 92, 62), (176, 68, 44), (56, 148, 142), (248, 214, 118)),
        ],
    },
    "valentine": {
        "label": "💘 14 февраля",
        "is_dark": False,
        "bg": (255, 243, 246),
        "bg_bottom": (255, 228, 236),
        "border": (244, 184, 200),
        "border_alpha": 200,
        "border_width": 2,
        "badge_bg": (244, 184, 200, 110),
        "badge_fg": (136, 42, 74, 225),
        "text": (56, 23, 38),
        "avatar_ring": (240, 170, 192, 210),
        "pad_top": 36,
        "pad_bottom": 34,
        "decor": "valentine",
        "palettes": [
            # Beret palette
            ((252, 222, 232), (248, 216, 196), (232, 192, 170), (214, 68, 106), (178, 50, 84), (168, 38, 72), (255, 236, 242)),
            # Glasses palette
            ((246, 226, 242), (245, 210, 188), (228, 188, 166), (232, 112, 142), (198, 86, 116), (78, 42, 58), (255, 244, 247)),
            # Headband palette
            ((255, 232, 226), (248, 214, 194), (230, 192, 170), (196, 56, 86), (160, 42, 68), (88, 48, 48), (244, 114, 146)),
        ],
    },
    "easter": {
        "label": "🐣 Пасха",
        "is_dark": False,
        "bg": (255, 253, 242),
        "bg_bottom": (243, 250, 236),
        "border": (201, 226, 179),
        "border_alpha": 205,
        "border_width": 2,
        "badge_bg": (201, 226, 179, 130),
        "badge_fg": (62, 88, 52, 225),
        "text": (36, 49, 30),
        "avatar_ring": (192, 218, 170, 215),
        "pad_top": 36,
        "pad_bottom": 34,
        "decor": "easter",
        "palettes": [
            # Bunny ears palette
            ((232, 242, 252), (248, 218, 198), (230, 194, 172), (146, 196, 134), (118, 168, 108), (250, 248, 244), (246, 174, 192)),
            # Chick palette
            ((254, 244, 210), (246, 214, 192), (228, 192, 168), (114, 192, 176), (86, 160, 146), (246, 200, 74), (238, 136, 62)),
            # Floral crown palette
            ((244, 234, 250), (249, 220, 200), (232, 196, 174), (224, 144, 172), (192, 114, 142), (98, 72, 54), (252, 214, 98)),
        ],
    },
    "september": {
        "label": "🍂 1 сентября",
        "is_dark": False,
        "bg": (255, 251, 242),
        "bg_bottom": (253, 242, 220),
        "border": (223, 193, 149),
        "border_alpha": 205,
        "border_width": 2,
        "badge_bg": (223, 193, 149, 118),
        "badge_fg": (98, 68, 38, 225),
        "text": (43, 33, 24),
        "avatar_ring": (214, 180, 134, 215),
        "pad_top": 36,
        "pad_bottom": 34,
        "decor": "september",
        "palettes": [
            # Academic cap palette
            ((232, 240, 238), (246, 214, 190), (228, 192, 166), (48, 64, 88), (34, 48, 68), (44, 48, 58), (232, 178, 64)),
            # School bow palette
            ((252, 234, 218), (248, 218, 198), (230, 194, 172), (76, 54, 44), (58, 40, 32), (82, 54, 40), (252, 250, 246)),
            # Cardigan glasses palette
            ((248, 238, 220), (244, 208, 184), (226, 188, 162), (146, 48, 56), (114, 34, 42), (66, 48, 38), (248, 246, 240)),
        ],
    },
    "halloween": {
        "label": "🎃 Хэллоуин",
        "is_dark": True,
        "bg": (26, 19, 40),
        "bg_bottom": (39, 26, 58),
        "border": (107, 76, 138),
        "border_alpha": 165,
        "border_width": 1,
        "badge_bg": (245, 138, 42, 62),
        "badge_fg": (254, 215, 170, 235),
        "text": (250, 245, 255),
        "avatar_ring": (245, 138, 42, 165),
        "pad_top": 38,
        "pad_bottom": 34,
        "decor": "halloween",
        "palettes": [
            # Witch palette
            ((58, 36, 82), (240, 210, 190), (218, 182, 160), (74, 48, 108), (54, 34, 82), (38, 28, 56), (245, 138, 42)),
            # Black cat palette
            ((78, 42, 62), (238, 206, 186), (216, 180, 158), (44, 38, 56), (30, 26, 40), (34, 28, 44), (245, 138, 42)),
            # Vampire palette
            ((54, 32, 66), (244, 224, 214), (222, 196, 186), (36, 30, 48), (24, 20, 34), (42, 30, 48), (192, 46, 62)),
        ],
    },
}


class EmojiProvider:
    """Loads color emoji PNGs with disk cache, CDN fallback, and local macOS font fallback."""

    APPLE_URL = "https://cdn.jsdelivr.net/npm/emoji-datasource-apple@15.1.2/img/apple/64/{cp}.png"
    TWEMOJI_URL = "https://cdn.jsdelivr.net/gh/jdecked/twemoji@latest/assets/72x72/{cp}.png"

    def __init__(self, cache_dir: Path = EMOJI_CACHE_DIR) -> None:
        self.cache_dir = cache_dir
        self._lock = threading.Lock()
        self._memory: Dict[str, Optional[Image.Image]] = {}
        self._missing: set[str] = set()
        self._client = httpx.Client(timeout=4.0, follow_redirects=True)
        self._local_font: Optional[ImageFont.FreeTypeFont] = None
        self._local_font_loaded = False

    def _cache_key(self, ch: str) -> str:
        return "-".join(f"{ord(c):x}" for c in ch)

    def _candidate_codes(self, ch: str, strip_fe0f: bool, pad4: bool) -> str:
        parts = []
        for c in ch:
            code = ord(c)
            if strip_fe0f and code == 0xFE0F:
                continue
            parts.append(f"{code:04x}" if pad4 else f"{code:x}")
        return "-".join(parts)

    def _fetch_from_cdn(self, ch: str) -> Optional[bytes]:
        attempts = [
            (self.APPLE_URL, False, True),
            (self.APPLE_URL, False, False),
            (self.APPLE_URL, True, True),
            (self.APPLE_URL, True, False),
            (self.TWEMOJI_URL, True, False),
            (self.TWEMOJI_URL, False, False),
        ]
        seen_urls: set[str] = set()
        for tpl, strip_fe0f, pad4 in attempts:
            cp = self._candidate_codes(ch, strip_fe0f=strip_fe0f, pad4=pad4)
            if not cp:
                continue
            url = tpl.format(cp=cp)
            if url in seen_urls:
                continue
            seen_urls.add(url)
            try:
                resp = self._client.get(url)
                if resp.status_code == 200 and resp.content.startswith(b"\x89PNG"):
                    return resp.content
            except httpx.HTTPError:
                continue
        return None

    def _render_local_font(self, ch: str) -> Optional[Image.Image]:
        if not self._local_font_loaded:
            self._local_font_loaded = True
            if APPLE_EMOJI_FONT_PATH.exists():
                try:
                    self._local_font = ImageFont.truetype(str(APPLE_EMOJI_FONT_PATH), 64)
                except OSError:
                    self._local_font = None
        if self._local_font is None:
            return None
        canvas = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        try:
            draw.text((16, 16), ch, font=self._local_font, embedded_color=True)
        except Exception:
            return None
        bbox = canvas.getbbox()
        if bbox is None:
            return None
        cropped = canvas.crop(bbox)
        side = max(cropped.width, cropped.height)
        square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        square.paste(cropped, ((side - cropped.width) // 2, (side - cropped.height) // 2), cropped)
        return square

    def get_image(self, ch: str, size: int) -> Optional[Image.Image]:
        key = self._cache_key(ch)
        with self._lock:
            if key in self._memory:
                base = self._memory[key]
                return base.resize((size, size), Image.Resampling.LANCZOS) if base is not None else None
            if key in self._missing:
                return None

        base: Optional[Image.Image] = None
        cache_path = self.cache_dir / f"{key}.png"

        if cache_path.exists():
            try:
                base = Image.open(cache_path).convert("RGBA")
            except OSError:
                base = None

        if base is None:
            data = self._fetch_from_cdn(ch)
            if data is not None:
                try:
                    self.cache_dir.mkdir(parents=True, exist_ok=True)
                    cache_path.write_bytes(data)
                except OSError:
                    pass
                try:
                    base = Image.open(io.BytesIO(data)).convert("RGBA")
                except OSError:
                    base = None

        if base is None:
            base = self._render_local_font(ch)

        with self._lock:
            if base is not None:
                self._memory[key] = base
                return base.resize((size, size), Image.Resampling.LANCZOS)
            self._missing.add(key)
            return None


_emoji_provider = EmojiProvider()


def tokenize_text(text: str) -> List[Tuple[str, str]]:
    """Split text into ('text', str) and ('emoji', str) tokens."""
    tokens: List[Tuple[str, str]] = []
    pos = 0
    for item in emoji.analyze(text, join_emoji=True):
        val = item.value
        if isinstance(val, emoji.EmojiMatch):
            if val.start > pos:
                tokens.append(("text", text[pos : val.start]))
            tokens.append(("emoji", val.emoji))
            pos = val.end
    if pos < len(text):
        tokens.append(("text", text[pos:]))
    return tokens


def _split_tokens_into_words(tokens: Sequence[Tuple[str, str]]) -> List[List[Tuple[str, str]]]:
    """Group adjacent non-whitespace tokens into words, keeping emoji as standalone attachable items."""
    words: List[List[Tuple[str, str]]] = []
    current: List[Tuple[str, str]] = []
    for kind, val in tokens:
        if kind == "text":
            i = 0
            n = len(val)
            while i < n:
                if val[i].isspace():
                    if current:
                        words.append(current)
                        current = []
                    while i < n and val[i].isspace():
                        i += 1
                    words.append([("space", " ")])
                else:
                    j = i
                    while j < n and not val[j].isspace():
                        j += 1
                    current.append(("text", val[i:j]))
                    i = j
        else:
            current.append(("emoji", val))
    if current:
        words.append(current)
    return words


def _measure_piece(
    draw: ImageDraw.ImageDraw,
    kind: str,
    val: str,
    font: ImageFont.FreeTypeFont,
    emoji_advance: int,
) -> float:
    if kind == "emoji":
        return float(emoji_advance)
    return float(draw.textlength(val, font=font))


def _measure_tokens(
    draw: ImageDraw.ImageDraw,
    tokens: Sequence[Tuple[str, str]],
    font: ImageFont.FreeTypeFont,
    emoji_advance: int,
) -> float:
    return sum(_measure_piece(draw, k, v, font, emoji_advance) for k, v in tokens)


def _break_long_word(
    draw: ImageDraw.ImageDraw,
    word_tokens: Sequence[Tuple[str, str]],
    font: ImageFont.FreeTypeFont,
    emoji_advance: int,
    max_width: float,
) -> List[List[Tuple[str, str]]]:
    chunks: List[List[Tuple[str, str]]] = []
    cur: List[Tuple[str, str]] = []
    cur_w = 0.0

    for kind, val in word_tokens:
        if kind == "emoji":
            if cur and cur_w + emoji_advance > max_width:
                chunks.append(cur)
                cur = []
                cur_w = 0.0
            cur.append((kind, val))
            cur_w += emoji_advance
        else:
            for ch in val:
                cw = float(draw.textlength(ch, font=font))
                if cur and cur_w + cw > max_width:
                    chunks.append(cur)
                    cur = []
                    cur_w = 0.0
                if cur and cur[-1][0] == "text":
                    cur[-1] = ("text", cur[-1][1] + ch)
                else:
                    cur.append(("text", ch))
                cur_w += cw
    if cur:
        chunks.append(cur)
    return chunks


def wrap_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    emoji_advance: int,
    max_width: float,
) -> List[List[Tuple[str, str]]]:
    """Wrap text preserving explicit newlines, emoji clusters, and breaking oversized words."""
    lines: List[List[Tuple[str, str]]] = []
    paragraphs = text.split("\n")

    for para in paragraphs:
        if not para.strip():
            lines.append([])
            continue
        words = _split_tokens_into_words(tokenize_text(para.strip()))
        current: List[Tuple[str, str]] = []
        current_w = 0.0
        pending_space = False
        space_w = float(draw.textlength(" ", font=font))

        for item in words:
            if len(item) == 1 and item[0][0] == "space":
                if current:
                    pending_space = True
                continue

            word_w = _measure_tokens(draw, item, font, emoji_advance)
            needed = word_w + (space_w if pending_space else 0.0)

            if current and current_w + needed <= max_width:
                if pending_space:
                    current.append(("text", " "))
                    current_w += space_w
                current.extend(item)
                current_w += word_w
                pending_space = False
            elif word_w <= max_width:
                if current:
                    lines.append(current)
                current = list(item)
                current_w = word_w
                pending_space = False
            else:
                if current:
                    lines.append(current)
                    current = []
                    current_w = 0.0
                    pending_space = False
                parts = _break_long_word(draw, item, font, emoji_advance, max_width)
                for p in parts[:-1]:
                    lines.append(p)
                current = list(parts[-1])
                current_w = _measure_tokens(draw, current, font, emoji_advance)

        if current:
            lines.append(current)

    return lines if lines else [[]]


def _tint_rgb(rgb: Tuple[int, int, int], factor: float) -> Tuple[int, int, int]:
    return tuple(max(0, min(255, int(round(c * factor)))) for c in rgb)  # type: ignore[return-value]


def _draw_fluffy_circle_strip(
    draw: ImageDraw.ImageDraw,
    points: Sequence[Tuple[float, float, float]],
    fill: Tuple[int, int, int],
) -> None:
    for cx, cy, r in points:
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill)


def _draw_heart(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    size: float,
    fill: Tuple[int, ...],
) -> None:
    r = size * 0.28
    draw.ellipse((cx - size * 0.52, cy - r * 1.1, cx + size * 0.04, cy + r * 0.9), fill=fill)
    draw.ellipse((cx - size * 0.04, cy - r * 1.1, cx + size * 0.52, cy + r * 0.9), fill=fill)
    draw.polygon(
        [
            (cx - size * 0.49, cy + r * 0.28),
            (cx + size * 0.49, cy + r * 0.28),
            (cx, cy + size * 0.72),
        ],
        fill=fill,
    )


def _draw_flower(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    radius: float,
    petal_fill: Tuple[int, ...],
    center_fill: Tuple[int, ...],
) -> None:
    pr = radius * 0.52
    for i in range(5):
        ang = math.radians(i * 72 - 90)
        px = cx + math.cos(ang) * radius * 0.58
        py = cy + math.sin(ang) * radius * 0.58
        draw.ellipse((px - pr, py - pr, px + pr, py + pr), fill=petal_fill)
    cr = radius * 0.38
    draw.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=center_fill)


def _draw_bow(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    size: float,
    fill: Tuple[int, ...],
    center_fill: Tuple[int, ...],
) -> None:
    draw.polygon(
        [
            (cx, cy),
            (cx - size, cy - size * 0.62),
            (cx - size * 0.86, cy + size * 0.56),
        ],
        fill=fill,
    )
    draw.polygon(
        [
            (cx, cy),
            (cx + size, cy - size * 0.62),
            (cx + size * 0.86, cy + size * 0.56),
        ],
        fill=fill,
    )
    kr = size * 0.28
    draw.ellipse((cx - kr, cy - kr, cx + kr, cy + kr), fill=center_fill)


def draw_minimal_avatar(size: int, theme_name: str, rng: random.Random) -> Image.Image:
    """Draw a cute, faceless minimalist avatar using 4x supersampling."""
    theme = THEMES.get(theme_name, THEMES[DEFAULT_THEME])
    palettes = theme["palettes"]

    scale = 4
    s = size * scale  # work in logical 336x336 units normalized to k
    k = s / 336.0

    def p(x: float) -> float:
        return x * k

    def box(x0: float, y0: float, x1: float, y1: float) -> Tuple[float, float, float, float]:
        return (p(x0), p(y0), p(x1), p(y1))

    seasonal_variants = {
        "newyear": ("santa", "elf", "winter"),
        "valentine": ("val_beret", "val_glasses", "val_headband"),
        "easter": ("easter_bunny", "easter_chick", "easter_floral"),
        "september": ("sept_grad", "sept_bow", "sept_glasses"),
        "halloween": ("hallow_witch", "hallow_cat", "hallow_vampire"),
    }
    if theme_name in seasonal_variants:
        variants = seasonal_variants[theme_name]
        variant_idx = rng.randrange(len(variants))
        palette = palettes[variant_idx % len(palettes)]
        variant = variants[variant_idx]
    else:
        palette = rng.choice(palettes)
        variant = rng.choice(("tuft", "bob", "beanie", "glasses"))

    circle_bg, skin, skin_shade, shirt, shirt_shade, hair_hat, accent = palette

    canvas = Image.new("RGBA", (s, s), (*circle_bg, 255))
    draw = ImageDraw.Draw(canvas)

    # Subtle soft highlight bubble inside avatar background for depth
    hl_color = tuple(min(255, c + 10) for c in circle_bg) + (255,)
    draw.ellipse(box(-36, -52, 238, 214), fill=hl_color)

    # Back hair / back collar shapes
    if variant in ("bob", "val_glasses", "val_headband", "easter_floral", "sept_bow", "hallow_witch"):
        draw.ellipse(box(90, 72, 246, 224), fill=hair_hat if variant != "hallow_witch" else (58, 38, 72))
        draw.rounded_rectangle(box(92, 146, 244, 218), radius=p(24), fill=hair_hat if variant != "hallow_witch" else (58, 38, 72))

    # High vampire cape collar behind neck & shoulders
    if variant == "hallow_vampire":
        draw.polygon(
            [(p(96), p(248)), (p(74), p(150)), (p(126), p(196)), (p(210), p(196)), (p(262), p(150)), (p(240), p(248))],
            fill=shirt,
        )
        draw.polygon(
            [(p(104), p(244)), (p(86), p(164)), (p(130), p(202)), (p(206), p(202)), (p(250), p(164)), (p(232), p(244))],
            fill=accent,
        )

    # Bunny ears behind the head
    if variant == "easter_bunny":
        draw.ellipse(box(114, 24, 152, 118), fill=hair_hat)
        draw.ellipse(box(124, 36, 142, 102), fill=accent)
        draw.ellipse(box(184, 24, 222, 118), fill=hair_hat)
        draw.ellipse(box(194, 36, 212, 102), fill=accent)

    # Cat ears behind/top of head
    if variant == "hallow_cat":
        draw.polygon([(p(108), p(122)), (p(102), p(48)), (p(158), p(96))], fill=hair_hat)
        draw.polygon([(p(116), p(110)), (p(112), p(68)), (p(144), p(96))], fill=accent)
        draw.polygon([(p(228), p(122)), (p(234), p(48)), (p(178), p(96))], fill=hair_hat)
        draw.polygon([(p(220), p(110)), (p(224), p(68)), (p(192), p(96))], fill=accent)

    # Shoulders / torso
    draw.ellipse(box(52, 224, 284, 396), fill=shirt)
    draw.arc(box(56, 226, 280, 394), start=200, end=330, fill=_tint_rgb(shirt, 1.12), width=max(2, int(p(6))))

    # Collar / sweater detail
    if variant == "santa":
        _draw_fluffy_circle_strip(
            draw,
            [
                (p(136), p(230), p(18)),
                (p(154), p(237), p(18)),
                (p(168), p(239), p(19)),
                (p(182), p(237), p(18)),
                (p(200), p(230), p(18)),
            ],
            accent,
        )
        draw.rounded_rectangle(box(158, 242, 178, 340), radius=p(8), fill=accent)
        draw.ellipse(box(160, 266, 176, 282), fill=(42, 46, 52))
        draw.ellipse(box(160, 298, 176, 314), fill=(42, 46, 52))
    elif variant == "elf":
        collar_color = (196, 52, 56)
        draw.polygon(
            [
                (p(106), p(236)), (p(132), p(222)), (p(168), p(232)),
                (p(204), p(222)), (p(230), p(236)), (p(212), p(266)),
                (p(190), p(248)), (p(168), p(274)), (p(146), p(248)), (p(124), p(266)),
            ],
            fill=collar_color,
        )
        draw.ellipse(box(162, 268, 174, 280), fill=(248, 214, 118))
    elif variant == "winter":
        draw.rounded_rectangle(box(116, 216, 220, 256), radius=p(18), fill=accent)
        draw.rounded_rectangle(box(182, 244, 214, 314), radius=p(10), fill=accent)
        draw.line((p(184), p(276), p(212), p(276)), fill=hair_hat, width=max(2, int(p(8))))
        draw.line((p(184), p(296), p(212), p(296)), fill=hair_hat, width=max(2, int(p(8))))
    elif variant == "val_beret":
        draw.ellipse(box(134, 212, 202, 250), fill=shirt_shade)
        _draw_heart(draw, p(168), p(286), p(44), accent)
    elif variant == "sept_grad":
        # Crisp white shirt V + gold/red tie
        draw.polygon([(p(138), p(226)), (p(198), p(226)), (p(168), p(296))], fill=(252, 250, 246))
        draw.polygon([(p(162), p(236)), (p(174), p(236)), (p(179), p(282)), (p(168), p(296)), (p(157), p(282))], fill=accent)
    elif variant == "sept_bow":
        # White rounded school collar
        draw.ellipse(box(118, 220, 172, 258), fill=accent)
        draw.ellipse(box(164, 220, 218, 258), fill=accent)
        draw.ellipse(box(140, 214, 196, 244), fill=shirt_shade)
    elif variant == "sept_glasses":
        # White shirt under burgundy cardigan
        draw.polygon([(p(132), p(222)), (p(204), p(222)), (p(174), p(326)), (p(162), p(326))], fill=accent)
        draw.line((p(134), p(224), p(164), p(324)), fill=shirt_shade, width=max(2, int(p(6))))
        draw.line((p(202), p(224), p(172), p(324)), fill=shirt_shade, width=max(2, int(p(6))))
        draw.ellipse(box(163, 294, 173, 304), fill=(224, 190, 130))
    elif variant == "hallow_cat":
        # Pumpkin-orange scarf/bow
        draw.rounded_rectangle(box(120, 216, 216, 252), radius=p(16), fill=accent)
        _draw_bow(draw, p(168), p(252), p(24), accent, _tint_rgb(accent, 0.85))
    elif variant == "hallow_vampire":
        draw.polygon([(p(140), p(224)), (p(196), p(224)), (p(168), p(300))], fill=(246, 240, 244))
        _draw_bow(draw, p(168), p(244), p(20), accent, (132, 24, 42))
    else:
        draw.ellipse(box(134, 212, 202, 250), fill=shirt_shade)

    # Neck + chin shadow
    draw.rounded_rectangle(box(142, 186, 194, 232), radius=p(14), fill=skin)
    draw.ellipse(box(136, 194, 200, 224), fill=skin_shade)

    # Ears
    if variant == "elf":
        draw.polygon([(p(116), p(136)), (p(82), p(122)), (p(108), p(164))], fill=skin_shade)
        draw.polygon([(p(220), p(136)), (p(254), p(122)), (p(228), p(164))], fill=skin_shade)
    else:
        draw.ellipse(box(98, 134, 126, 168), fill=skin_shade)
        draw.ellipse(box(210, 134, 238, 168), fill=skin_shade)

    # Head (faceless minimalist oval)
    draw.ellipse(box(110, 82, 226, 216), fill=skin)

    # Hair / hats / accessories
    if variant == "tuft":
        draw.pieslice(box(106, 76, 230, 166), start=184, end=356, fill=hair_hat)
        draw.ellipse(box(122, 68, 202, 122), fill=hair_hat)
        draw.ellipse(box(110, 92, 146, 132), fill=hair_hat)
        draw.ellipse(box(196, 94, 226, 130), fill=hair_hat)
    elif variant == "bob":
        draw.pieslice(box(102, 72, 234, 168), start=178, end=362, fill=hair_hat)
        draw.pieslice(box(104, 80, 224, 152), start=192, end=330, fill=hair_hat)
        draw.ellipse(box(168, 86, 230, 138), fill=hair_hat)
    elif variant == "beanie":
        draw.pieslice(box(104, 62, 232, 166), start=180, end=360, fill=shirt)
        draw.rounded_rectangle(box(102, 108, 234, 136), radius=p(14), fill=shirt_shade)
        for rx in (126, 148, 170, 192, 212):
            draw.line((p(rx), p(114), p(rx), p(130)), fill=_tint_rgb(shirt_shade, 0.85), width=max(2, int(p(3))))
    elif variant in ("glasses", "val_glasses", "sept_glasses"):
        draw.pieslice(box(104, 74, 232, 166), start=180, end=360, fill=hair_hat)
        if variant == "val_glasses":
            draw.ellipse(box(168, 84, 230, 136), fill=hair_hat)
            frame = (138, 44, 76)
        elif variant == "sept_glasses":
            draw.ellipse(box(118, 68, 200, 120), fill=hair_hat)
            frame = (78, 52, 36)
        else:
            draw.ellipse(box(118, 70, 198, 120), fill=hair_hat)
            frame = (48, 52, 64) if not theme["is_dark"] else (232, 238, 246)
        lens_tint = (*frame, 28)
        lw = max(2, int(p(5.5)))
        overlay = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        od.ellipse(box(122, 134, 160, 170), fill=lens_tint, outline=frame, width=lw)
        od.ellipse(box(176, 134, 214, 170), fill=lens_tint, outline=frame, width=lw)
        od.line((p(160), p(151), p(176), p(151)), fill=frame, width=lw)
        od.line((p(112), p(148), p(122), p(150)), fill=frame, width=max(2, int(p(4))))
        od.line((p(214), p(150), p(224), p(148)), fill=frame, width=max(2, int(p(4))))
        canvas = Image.alpha_composite(canvas, overlay)
        draw = ImageDraw.Draw(canvas)
    elif variant == "santa":
        draw.polygon(
            [(p(106), p(118)), (p(136), p(56)), (p(202), p(48)), (p(244), p(82)), (p(228), p(118))],
            fill=hair_hat,
        )
        draw.polygon(
            [(p(196), p(48)), (p(244), p(76)), (p(264), p(114)), (p(236), p(118)), (p(208), p(86))],
            fill=hair_hat,
        )
        _draw_fluffy_circle_strip(
            draw,
            [
                (p(114), p(118), p(18)),
                (p(136), p(114), p(20)),
                (p(160), p(112), p(21)),
                (p(184), p(113), p(20)),
                (p(208), p(116), p(19)),
                (p(226), p(119), p(17)),
            ],
            accent,
        )
        draw.ellipse(box(240, 102, 278, 140), fill=accent)
    elif variant == "elf":
        draw.polygon(
            [(p(106), p(120)), (p(148), p(42)), (p(214), p(52)), (p(258), p(86)), (p(226), p(118))],
            fill=hair_hat,
        )
        _draw_fluffy_circle_strip(
            draw,
            [
                (p(114), p(118), p(16)),
                (p(138), p(113), p(18)),
                (p(164), p(111), p(19)),
                (p(190), p(113), p(18)),
                (p(216), p(117), p(16)),
            ],
            accent,
        )
        draw.ellipse(box(244, 72, 278, 106), fill=accent)
    elif variant == "winter":
        draw.pieslice(box(104, 64, 232, 166), start=180, end=360, fill=hair_hat)
        draw.ellipse(box(148, 38, 188, 76), fill=accent)
        draw.rounded_rectangle(box(102, 108, 234, 138), radius=p(14), fill=_tint_rgb(hair_hat, 0.82))
        for rx in (124, 146, 168, 190, 212):
            draw.line((p(rx), p(114), p(rx), p(132)), fill=_tint_rgb(hair_hat, 0.68), width=max(2, int(p(3.5))))
    elif variant == "val_beret":
        # Tilted cozy French beret
        draw.ellipse(box(96, 56, 232, 128), fill=hair_hat)
        draw.ellipse(box(156, 48, 178, 68), fill=hair_hat)
        draw.rounded_rectangle(box(108, 102, 224, 122), radius=p(10), fill=_tint_rgb(hair_hat, 0.82))
    elif variant == "val_headband":
        draw.pieslice(box(102, 72, 234, 168), start=178, end=362, fill=hair_hat)
        draw.arc(box(108, 74, 228, 186), start=194, end=346, fill=accent, width=max(3, int(p(9))))
        _draw_heart(draw, p(206), p(84), p(28), accent)
    elif variant == "easter_bunny":
        # Soft hair tuft + white headband connecting bunny ears
        draw.pieslice(box(108, 78, 228, 158), start=186, end=354, fill=(116, 86, 66))
        draw.arc(box(108, 76, 228, 180), start=194, end=346, fill=hair_hat, width=max(3, int(p(10))))
    elif variant == "easter_chick":
        # Sunny yellow cap with cute chick crest
        draw.pieslice(box(104, 66, 232, 166), start=180, end=360, fill=hair_hat)
        draw.ellipse(box(154, 46, 176, 76), fill=hair_hat)
        draw.ellipse(box(170, 50, 192, 76), fill=accent)
        draw.rounded_rectangle(box(104, 108, 232, 128), radius=p(10), fill=_tint_rgb(hair_hat, 0.9))
    elif variant == "easter_floral":
        draw.pieslice(box(102, 72, 234, 168), start=178, end=362, fill=hair_hat)
        draw.pieslice(box(104, 80, 224, 152), start=192, end=330, fill=hair_hat)
        _draw_flower(draw, p(134), p(96), p(17), (248, 178, 200), accent)
        _draw_flower(draw, p(168), p(84), p(19), (255, 255, 255), accent)
        _draw_flower(draw, p(202), p(96), p(17), (186, 224, 172), accent)
    elif variant == "sept_grad":
        # Academic mortarboard cap + gold tassel
        draw.pieslice(box(108, 78, 228, 152), start=188, end=352, fill=(64, 54, 48))
        draw.rounded_rectangle(box(116, 76, 220, 112), radius=p(8), fill=hair_hat)
        draw.polygon(
            [(p(168), p(38)), (p(262), p(74)), (p(168), p(104)), (p(74), p(74))],
            fill=_tint_rgb(hair_hat, 1.15),
        )
        draw.ellipse(box(161, 66, 175, 80), fill=accent)
        draw.line((p(168), p(73), p(246), p(80)), fill=accent, width=max(2, int(p(4.5))))
        draw.line((p(246), p(80), p(246), p(128)), fill=accent, width=max(2, int(p(5))))
        draw.ellipse(box(238, 124, 254, 146), fill=accent)
    elif variant == "sept_bow":
        draw.pieslice(box(102, 72, 234, 168), start=178, end=362, fill=hair_hat)
        draw.pieslice(box(104, 80, 224, 152), start=192, end=330, fill=hair_hat)
        _draw_bow(draw, p(114), p(92), p(24), accent, (226, 220, 214))
        _draw_bow(draw, p(222), p(92), p(24), accent, (226, 220, 214))
    elif variant == "hallow_witch":
        # Wide brim + tilted pointy witch hat + pumpkin band & gold buckle
        draw.ellipse(box(66, 98, 270, 138), fill=hair_hat)
        draw.polygon(
            [(p(116), p(114)), (p(144), p(36)), (p(202), p(24)), (p(220), p(114))],
            fill=hair_hat,
        )
        draw.polygon(
            [(p(178), p(28)), (p(226), p(22)), (p(244), p(56)), (p(200), p(58))],
            fill=hair_hat,
        )
        draw.rounded_rectangle(box(116, 94, 220, 114), radius=p(6), fill=accent)
        draw.rounded_rectangle(box(154, 90, 182, 118), radius=p(4), outline=(250, 204, 84), width=max(2, int(p(5))))
    elif variant == "hallow_cat":
        draw.pieslice(box(106, 76, 230, 162), start=184, end=356, fill=hair_hat)
        draw.ellipse(box(118, 70, 202, 120), fill=hair_hat)
    elif variant == "hallow_vampire":
        # Slicked-back hair with subtle widow's peak
        draw.pieslice(box(106, 72, 230, 162), start=180, end=360, fill=hair_hat)
        draw.polygon([(p(144), p(100)), (p(192), p(100)), (p(168), p(132))], fill=hair_hat)

    # Apply crisp circular mask
    mask = Image.new("L", (s, s), 0)
    mdraw = ImageDraw.Draw(mask)
    mdraw.ellipse((0, 0, s - 1, s - 1), fill=255)

    out = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    out.paste(canvas, (0, 0), mask)

    # Subtle outer ring for polish
    ring_color = theme["avatar_ring"]
    od = ImageDraw.Draw(out)
    ring_w = max(2, int(p(4)))
    od.ellipse((ring_w // 2, ring_w // 2, s - ring_w // 2 - 1, s - ring_w // 2 - 1), outline=ring_color, width=ring_w)

    return out.resize((size, size), Image.Resampling.LANCZOS)


def _draw_vertical_gradient(
    width: int,
    height: int,
    top_rgb: Tuple[int, int, int],
    bottom_rgb: Tuple[int, int, int],
) -> Image.Image:
    base = Image.new("RGB", (width, height), top_rgb)
    draw = ImageDraw.Draw(base)
    denom = max(height - 1, 1)
    for y in range(height):
        t = y / denom
        r = int(round(top_rgb[0] + (bottom_rgb[0] - top_rgb[0]) * t))
        g = int(round(top_rgb[1] + (bottom_rgb[1] - top_rgb[1]) * t))
        b = int(round(top_rgb[2] + (bottom_rgb[2] - top_rgb[2]) * t))
        draw.line((0, y, width, y), fill=(r, g, b))
    return base


def _draw_snowflake(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    radius: float,
    color: Tuple[int, int, int, int],
) -> None:
    w = max(1, int(round(radius * 0.18)))
    for i in range(6):
        ang = math.radians(i * 60)
        ex = cx + math.cos(ang) * radius
        ey = cy + math.sin(ang) * radius
        draw.line((cx, cy, ex, ey), fill=color, width=w)
        if radius >= 7:
            bx = cx + math.cos(ang) * (radius * 0.6)
            by = cy + math.sin(ang) * (radius * 0.6)
            for delta in (-35, 35):
                bang = math.radians(i * 60 + delta)
                tx = bx + math.cos(bang) * (radius * 0.34)
                ty = by + math.sin(bang) * (radius * 0.34)
                draw.line((bx, by, tx, ty), fill=color, width=1)


def _apply_newyear_decor(image: Image.Image, rng: random.Random) -> Image.Image:
    w, h = image.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    # Subtle background snow dots & delicate snowflakes
    dot_count = max(14, (w * h) // 8500)
    for _ in range(dot_count):
        x = rng.uniform(16, w - 16)
        y = rng.uniform(28, h - 14)
        r = rng.uniform(1.2, 2.8)
        alpha = rng.randint(24, 58)
        od.ellipse((x - r, y - r, x + r, y + r), fill=(225, 240, 255, alpha))

    flake_count = max(5, h // 58)
    for _ in range(flake_count):
        # Bias snowflakes near edges so text stays super legible
        if rng.random() < 0.72:
            x = rng.choice([rng.uniform(18, 128), rng.uniform(w - 118, w - 20)])
        else:
            x = rng.uniform(130, w - 120)
        y = rng.uniform(32, h - 18)
        rad = rng.uniform(5.5, 10.5)
        alpha = rng.randint(22, 46)
        _draw_snowflake(od, x, y, rad, (220, 238, 255, alpha))

    # Minimalist scalloped fairy-light wire along the very top (inset from rounded corners)
    wire_pts: List[Tuple[float, float]] = []
    span = 110.0
    x_start, x_end = 22, w - 21
    for x in range(x_start, x_end, 4):
        phase = ((x - x_start) % span) / span
        y = 11.0 + math.sin(phase * math.pi) * 8.5
        wire_pts.append((float(x), y))
    if len(wire_pts) >= 2:
        od.line(wire_pts, fill=(130, 165, 200, 120), width=2)

    bulb_colors = [
        (255, 214, 122),  # warm gold
        (248, 113, 113),  # soft festive red
        (110, 231, 183),  # soft mint
        (253, 230, 138),  # pale amber
    ]
    step = 48
    idx = 0
    for x in range(40, w - 36, step):
        phase = ((x - x_start) % span) / span
        y = 11.0 + math.sin(phase * math.pi) * 8.5
        rgb = bulb_colors[idx % len(bulb_colors)]
        idx += 1
        # Soft glow halo
        od.ellipse((x - 10, y - 7, x + 10, y + 13), fill=(*rgb, 24))
        od.ellipse((x - 6.5, y - 3.5, x + 6.5, y + 9.5), fill=(*rgb, 56))
        od.ellipse((x - 4.0, y - 1.0, x + 4.0, y + 7.0), fill=(*rgb, 110))
        # Tiny bulb body
        od.ellipse((x - 2.6, y + 0.4, x + 2.6, y + 5.6), fill=(*rgb, 248))

    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def _apply_valentine_decor(image: Image.Image, rng: random.Random) -> Image.Image:
    w, h = image.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    colors = [(236, 72, 118), (244, 114, 146), (251, 146, 172)]

    # Soft sparkles near margins
    for _ in range(max(10, (w * h) // 11000)):
        x = rng.choice([rng.uniform(18, 128), rng.uniform(w - 115, w - 18)])
        y = rng.uniform(18, h - 18)
        r = rng.uniform(1.6, 3.2)
        c = rng.choice(colors)
        od.ellipse((x - r, y - r, x + r, y + r), fill=(*c, rng.randint(28, 52)))

    # Delicate hearts around edges so text remains super clean
    heart_spots = [
        (w - 42, 30, 20),
        (w - 72, 54, 12),
        (w - 38, h - 34, 16),
        (28, 28, 14),
        (36, h - 28, 12),
    ]
    for hx, hy, hs in heart_spots:
        if 14 <= hy <= h - 14:
            c = rng.choice(colors)
            _draw_heart(od, hx, hy, hs, (*c, rng.randint(36, 62)))

    for _ in range(max(2, h // 110)):
        hx = rng.choice([rng.uniform(22, 120), rng.uniform(w - 108, w - 24)])
        hy = rng.uniform(36, max(40, h - 36))
        _draw_heart(od, hx, hy, rng.uniform(10, 16), (*rng.choice(colors), rng.randint(28, 48)))

    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def _apply_easter_decor(image: Image.Image, rng: random.Random) -> Image.Image:
    w, h = image.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    egg_palettes = [
        ((248, 194, 210), (255, 255, 255)),
        ((192, 224, 250), (255, 255, 255)),
        ((252, 228, 152), (244, 162, 97)),
        ((196, 232, 188), (255, 255, 255)),
    ]

    # Small spring flowers around margins
    flower_spots = [
        (w - 36, 28, 10),
        (w - 76, h - 26, 8),
        (32, h - 24, 8),
        (w - 104, 26, 7),
    ]
    for fx, fy, fr in flower_spots:
        petal = rng.choice([(252, 198, 214), (255, 255, 255), (206, 230, 255)])
        _draw_flower(od, fx, fy, fr, (*petal, 130), (250, 206, 86, 150))

    # Minimalist pastel eggs tucked near corners (clear of page badge)
    egg_spots = [(w - 118, h - 30, 12, 16), (34, 30, 10, 13)]
    for ex, ey, rx, ry in egg_spots:
        body, stripe = rng.choice(egg_palettes)
        od.ellipse((ex - rx, ey - ry, ex + rx, ey + ry), fill=(*body, 115))
        od.line((ex - rx + 2, ey, ex + rx - 2, ey), fill=(*stripe, 135), width=2)

    for _ in range(max(10, (w * h) // 13000)):
        x = rng.choice([rng.uniform(20, 125), rng.uniform(w - 115, w - 20)])
        y = rng.uniform(20, h - 20)
        r = rng.uniform(1.4, 2.8)
        od.ellipse((x - r, y - r, x + r, y + r), fill=(154, 196, 130, rng.randint(42, 74)))

    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def _draw_leaf(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    length: float,
    angle_deg: float,
    color: Tuple[int, ...],
) -> None:
    ang = math.radians(angle_deg)
    ca, sa = math.cos(ang), math.sin(ang)

    def rot(x: float, y: float) -> Tuple[float, float]:
        return (cx + x * ca - y * sa, cy + x * sa + y * ca)

    pts = [
        rot(-length * 0.55, 0),
        rot(-length * 0.15, -length * 0.36),
        rot(length * 0.58, 0),
        rot(-length * 0.15, length * 0.36),
    ]
    draw.polygon(pts, fill=color)
    stem_end = rot(-length * 0.8, 0)
    mid = rot(length * 0.25, 0)
    draw.line((stem_end, mid), fill=(*color[:3], max(20, color[3] - 20)), width=1)


def _apply_september_decor(image: Image.Image, rng: random.Random) -> Image.Image:
    w, h = image.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    leaf_colors = [(214, 108, 48), (224, 158, 52), (186, 74, 52), (206, 128, 44)]
    spots = [
        (w - 40, 32, 22, -28),
        (w - 76, 56, 15, 22),
        (w - 44, h - 32, 20, 145),
        (32, 30, 16, 40),
        (36, h - 28, 17, -140),
    ]
    for lx, ly, ll, ang in spots:
        if 16 <= ly <= h - 16:
            c = rng.choice(leaf_colors)
            _draw_leaf(od, lx, ly, ll, ang, (*c, rng.randint(52, 82)))

    for _ in range(max(2, h // 115)):
        lx = rng.choice([rng.uniform(24, 118), rng.uniform(w - 108, w - 26)])
        ly = rng.uniform(44, max(48, h - 44))
        _draw_leaf(od, lx, ly, rng.uniform(13, 19), rng.uniform(-180, 180), (*rng.choice(leaf_colors), rng.randint(36, 62)))

    for _ in range(max(8, (w * h) // 13500)):
        x = rng.choice([rng.uniform(18, 128), rng.uniform(w - 118, w - 18)])
        y = rng.uniform(18, h - 18)
        r = rng.uniform(1.3, 2.5)
        od.ellipse((x - r, y - r, x + r, y + r), fill=(214, 154, 62, rng.randint(34, 64)))

    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def _draw_bat(draw: ImageDraw.ImageDraw, cx: float, cy: float, size: float, color: Tuple[int, ...]) -> None:
    pts = [
        (cx - size, cy - size * 0.1),
        (cx - size * 0.58, cy - size * 0.42),
        (cx - size * 0.25, cy - size * 0.12),
        (cx - size * 0.12, cy - size * 0.36),
        (cx, cy - size * 0.18),
        (cx + size * 0.12, cy - size * 0.36),
        (cx + size * 0.25, cy - size * 0.12),
        (cx + size * 0.58, cy - size * 0.42),
        (cx + size, cy - size * 0.1),
        (cx + size * 0.6, cy + size * 0.12),
        (cx + size * 0.32, cy + size * 0.02),
        (cx, cy + size * 0.32),
        (cx - size * 0.32, cy + size * 0.02),
        (cx - size * 0.6, cy + size * 0.12),
    ]
    draw.polygon(pts, fill=color)


def _apply_halloween_decor(image: Image.Image, rng: random.Random) -> Image.Image:
    w, h = image.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)

    # Minimalist spiderweb in top-right corner
    web_color = (190, 168, 224, 52)
    ox, oy = w - 6, 6
    for i in range(6):
        ang = math.radians(95 + i * 16)
        r = 74
        od.line((ox, oy, ox + math.cos(ang) * r, oy + math.sin(ang) * r), fill=web_color, width=1)
    for ring_r in (22, 42, 62):
        pts = []
        for i in range(6):
            ang = math.radians(95 + i * 16)
            pts.append((ox + math.cos(ang) * ring_r, oy + math.sin(ang) * ring_r))
        od.line(pts, fill=web_color, width=1)

    # Clean transparent-cutout crescent moon in upper-right edge
    moon_size = 32
    moon_layer = Image.new("RGBA", (moon_size, moon_size), (0, 0, 0, 0))
    moon_mask = Image.new("L", (moon_size, moon_size), 0)
    mm = ImageDraw.Draw(moon_mask)
    mm.ellipse((4, 4, 26, 26), fill=105)
    mm.ellipse((10, 2, 30, 22), fill=0)
    moon_color = Image.new("RGBA", (moon_size, moon_size), (254, 226, 152, 255))
    moon_layer.paste(moon_color, (0, 0), moon_mask)
    overlay.alpha_composite(moon_layer, (w - 102, 14))

    # Subtle bats near margins (clear of bottom-right page badge)
    _draw_bat(od, w - 118, h - 26, 13, (206, 180, 236, 56))
    if h >= 170:
        _draw_bat(od, 34, 28, 11, (206, 180, 236, 48))

    # Tiny muted stars / pumpkin glow specks
    star_colors = [(250, 204, 118), (216, 180, 254), (245, 138, 42)]
    for _ in range(max(12, (w * h) // 10000)):
        x = rng.choice([rng.uniform(16, 128), rng.uniform(w - 118, w - 18)])
        y = rng.uniform(18, h - 18)
        r = rng.uniform(1.0, 2.2)
        od.ellipse((x - r, y - r, x + r, y + r), fill=(*rng.choice(star_colors), rng.randint(28, 68)))

    return Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")


def _make_seed(text: str, seed: Optional[int]) -> int:
    if seed is not None:
        return seed
    digest = hashlib.blake2b(text.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") ^ random.getrandbits(32)


def _render_lines_card(
    lines: Sequence[Sequence[Tuple[str, str]]],
    theme_name: str,
    seed: int,
    page_badge: Optional[str] = None,
) -> bytes:
    """Render a single card PNG from already wrapped text lines."""
    cfg = THEMES[theme_name]
    rng = random.Random(seed)

    font_size = 30
    font = _load_font(font_size)
    ascent, descent = font.getmetrics()
    line_height = ascent + descent
    line_step = int(round(line_height * 1.42))

    emoji_size = int(round(font_size * 1.06))
    emoji_advance = emoji_size + 2

    img_width = 680
    avatar_size = 84
    avatar_x = 26
    text_x = avatar_x + avatar_size + 22
    pad_top = cfg["pad_top"]
    pad_bottom = cfg["pad_bottom"] + (16 if page_badge else 0)
    header_inset = cfg.get("header_inset", 0)
    min_height = cfg.get("min_height", 140)

    text_block_h = line_height + (max(len(lines), 1) - 1) * line_step
    img_height = max(pad_top + text_block_h + pad_bottom, min_height)

    if cfg["bg_bottom"] is not None:
        image = _draw_vertical_gradient(img_width, img_height, cfg["bg"], cfg["bg_bottom"])
    else:
        image = Image.new("RGB", (img_width, img_height), cfg["bg"])

    decor_fns = {
        "newyear": _apply_newyear_decor,
        "valentine": _apply_valentine_decor,
        "easter": _apply_easter_decor,
        "september": _apply_september_decor,
        "halloween": _apply_halloween_decor,
    }
    decor_fn = decor_fns.get(cfg["decor"])
    if decor_fn is not None:
        image = decor_fn(image, rng)

    # Subtle inset rounded border for a crisp card feel without transparent outer corners
    border_overlay = Image.new("RGBA", (img_width, img_height), (0, 0, 0, 0))
    bd = ImageDraw.Draw(border_overlay)
    bd.rounded_rectangle(
        (5, 5, img_width - 6, img_height - 6),
        radius=20,
        outline=(*cfg["border"], cfg.get("border_alpha", 200)),
        width=cfg.get("border_width", 1),
    )
    image = Image.alpha_composite(image.convert("RGBA"), border_overlay).convert("RGBA")

    # Draw avatar (dedicated RNG seeded by message so split pages always share the same avatar)
    avatar = draw_minimal_avatar(avatar_size, theme_name, random.Random(seed))
    if len(lines) <= 3:
        avatar_y = header_inset + (img_height - header_inset - avatar_size) // 2
    else:
        avatar_y = pad_top - 4
    image.paste(avatar, (avatar_x, avatar_y), avatar)

    # Vertically center text block when card is min-height
    if pad_top + text_block_h + pad_bottom < img_height:
        extra = img_height - (pad_top + text_block_h + pad_bottom)
        y_cursor = float(pad_top + extra // 2)
    else:
        y_cursor = float(pad_top)

    draw = ImageDraw.Draw(image)
    text_color = (*cfg["text"], 255)

    for line in lines:
        x_cursor = float(text_x)
        # Visual vertical center of text line (aligned with Cyrillic cap-height)
        emoji_y = int(round(y_cursor + (ascent - emoji_size) / 2))
        for kind, val in line:
            if kind == "emoji":
                e_img = _emoji_provider.get_image(val, emoji_size)
                if e_img is not None:
                    image.paste(e_img, (int(round(x_cursor)) + 1, emoji_y), e_img)
                x_cursor += emoji_advance
            else:
                draw.text((x_cursor, y_cursor), val, font=font, fill=text_color)
                x_cursor += float(draw.textlength(val, font=font))
        y_cursor += line_step

    if page_badge:
        badge_font = _load_font(18)
        badge_overlay = Image.new("RGBA", (img_width, img_height), (0, 0, 0, 0))
        bdraw = ImageDraw.Draw(badge_overlay)
        bbox = bdraw.textbbox((0, 0), page_badge, font=badge_font)
        bw = bbox[2] - bbox[0]
        bh = bbox[3] - bbox[1]
        bx = img_width - 24 - bw
        by = img_height - 16 - bh
        pill_pad_x, pill_pad_y = 8, 3
        pill_bg = cfg["badge_bg"]
        badge_fg = cfg["badge_fg"]
        bdraw.rounded_rectangle(
            (bx - pill_pad_x, by - pill_pad_y, bx + bw + pill_pad_x, by + bh + pill_pad_y + 1),
            radius=9,
            fill=pill_bg,
        )
        bdraw.text((bx - bbox[0], by - bbox[1]), page_badge, font=badge_font, fill=badge_fg)
        image = Image.alpha_composite(image, badge_overlay)

    out = io.BytesIO()
    image.convert("RGB").save(out, format="PNG")
    return out.getvalue()


def render_cards(
    text: str,
    theme: str = DEFAULT_THEME,
    seed: Optional[int] = None,
    max_lines_per_card: int = 16,
) -> List[bytes]:
    """Render text into 1 or more balanced card PNGs if the message is very long."""
    theme_name = theme if theme in THEMES else DEFAULT_THEME
    base_seed = _make_seed(text, seed)

    font_size = 30
    font = _load_font(font_size)
    emoji_size = int(round(font_size * 1.06))
    emoji_advance = emoji_size + 2

    img_width = 680
    avatar_size = 84
    avatar_x = 26
    text_x = avatar_x + avatar_size + 22
    pad_right = 38
    max_text_width = img_width - text_x - pad_right

    temp_draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    lines = wrap_lines(temp_draw, text, font, emoji_advance, max_text_width)

    if len(lines) <= max_lines_per_card:
        return [_render_lines_card(lines, theme_name, base_seed, page_badge=None)]

    num_cards = math.ceil(len(lines) / max_lines_per_card)
    chunk_size = math.ceil(len(lines) / num_cards)
    chunks = [lines[i : i + chunk_size] for i in range(0, len(lines), chunk_size)]
    total = len(chunks)
    return [
        _render_lines_card(chunk, theme_name, base_seed, page_badge=f"{idx}/{total}")
        for idx, chunk in enumerate(chunks, start=1)
    ]


def render_card(text: str, theme: str = DEFAULT_THEME, seed: Optional[int] = None) -> bytes:
    """Render an anonymous message card PNG with emoji support and minimalist avatar."""
    theme_name = theme if theme in THEMES else DEFAULT_THEME
    base_seed = _make_seed(text, seed)

    font_size = 30
    font = _load_font(font_size)
    emoji_size = int(round(font_size * 1.06))
    emoji_advance = emoji_size + 2

    img_width = 680
    avatar_size = 84
    avatar_x = 26
    text_x = avatar_x + avatar_size + 22
    pad_right = 38
    max_text_width = img_width - text_x - pad_right

    temp_draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    lines = wrap_lines(temp_draw, text, font, emoji_advance, max_text_width)
    return _render_lines_card(lines, theme_name, base_seed, page_badge=None)
