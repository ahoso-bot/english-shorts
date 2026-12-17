"""30fps Monochrome Magazine Editorial Kinetic Animation Engine using Pillow.

Features:
- Warm off-white magazine paper texture (#F4F2EC) + Playfair Display & Shippori Mincho typography
- Hidden-to-revealed explanation animations:
  1) Sticky Note Peel-off ('sticky_note')
  2) Frosted Glass Gaussian Unblur ('frosted_glass')
- Active Ken Burns Camera Zoom & Pan ('zoom_in', 'zoom_out', 'pan_left', 'pan_right', 'pan_up', 'zoom_pulse')
- Minimalist 5-second countdown timer & animated vector Like/Save CTA card
"""

import functools
import logging
import math
import random
import textwrap
from typing import Any, Dict, Generator, List, Optional, Tuple
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from src.visuals.background import WIDTH, HEIGHT, get_font

logger = logging.getLogger(__name__)

# Magazine Paper Monochrome Palette (Option B: Warm Off-White Paper + Deep Ink)
PAPER_BG = (244, 242, 236)       # #F4F2EC warm editorial off-white
PAPER_CARD = (236, 233, 225)     # #ECE9E1 subtle tonal card surface
STICKY_BG = (229, 224, 212)      # #E5E0D4 tactile cream sticky note
STICKY_FOLD = (206, 200, 187)    # #CEC8BB folded corner shadow
INK_BLACK = (20, 20, 20)         # #141414 crisp charcoal ink
INK_SOFT = (64, 61, 56)          # #403D38 secondary dark ink
INK_MUTED = (128, 124, 116)      # #807C74 muted editorial gray
HAIRLINE = (208, 203, 193)       # #D0CBC1 delicate architectural rule


def ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - pow(1.0 - x, 3)


def ease_out_quart(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - pow(1.0 - x, 4)


def ease_in_out_sine(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return -(math.cos(math.pi * x) - 1.0) / 2.0


def ease_out_back_subtle(x: float) -> float:
    c1 = 0.85
    c3 = c1 + 1.0
    x = max(0.0, min(1.0, x))
    return 1.0 + c3 * pow(x - 1.0, 3) + c1 * pow(x - 1.0, 2)


def is_ascii_text(text: str) -> bool:
    cleaned = text.replace("＝", "=").replace("×", "x").replace("・", " ").replace("—", "-").replace("…", "...")
    return all(ord(c) < 128 for c in cleaned)


def _fast_gaussian_blur(img: Image.Image, radius: float) -> Image.Image:
    """Fast Gaussian blur via downscale -> blur -> upscale (10-30x faster, visually equivalent)."""
    if radius <= 0.5:
        return img
    w, h = img.size
    scale = 4 if radius >= 7 else (2 if radius >= 3 else 1)
    if scale == 1 or w < scale * 8 or h < scale * 8:
        return img.filter(ImageFilter.GaussianBlur(radius=radius))
    small = img.resize((max(1, w // scale), max(1, h // scale)), Image.Resampling.BILINEAR)
    blurred = small.filter(ImageFilter.GaussianBlur(radius=radius / scale))
    return blurred.resize((w, h), Image.Resampling.BILINEAR)


@functools.lru_cache(maxsize=512)
def fit_font(
    text: str,
    font_type: str,
    max_width: int,
    start_size: int,
    min_size: int = 28,
    bold: bool = True,
) -> ImageFont.FreeTypeFont:
    """Auto-shrink font size so text NEVER overflows max_width."""
    size = start_size
    while size >= min_size:
        font = get_font(font_type, size=size, bold=bold)
        bbox = font.getbbox(text)
        tw = bbox[2] - bbox[0]
        if tw <= max_width:
            return font
        size -= 3
    return get_font(font_type, size=min_size, bold=bold)


@functools.lru_cache(maxsize=2048)
def text_pixel_width(text: str, font: ImageFont.FreeTypeFont) -> int:
    if not text:
        return 0
    bb = font.getbbox(text)
    return bb[2] - bb[0]


@functools.lru_cache(maxsize=1024)
def _wrap_text_to_pixel_width_cached(
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    max_lines: int = 4,
) -> Tuple[str, ...]:
    """Cached implementation of pixel-width text wrapping."""
    clean = " ".join(text.strip().split())
    if not clean:
        return ()
    if text_pixel_width(clean, font) <= max_width:
        return (clean,)

    ascii_mode = is_ascii_text(clean)
    lines: List[str] = []

    if ascii_mode:
        words = clean.split(" ")
        curr = ""
        for w in words:
            candidate = f"{curr} {w}".strip() if curr else w
            if text_pixel_width(candidate, font) <= max_width:
                curr = candidate
            else:
                if curr:
                    lines.append(curr)
                    curr = w
                else:
                    # Single ultra-long word: break by char
                    part = ""
                    for ch in w:
                        if part and text_pixel_width(part + ch, font) > max_width:
                            lines.append(part)
                            part = ch
                        else:
                            part += ch
                    curr = part
        if curr:
            lines.append(curr)
    else:
        curr = ""
        for ch in clean:
            candidate = curr + ch
            if curr and text_pixel_width(candidate, font) > max_width:
                lines.append(curr.strip())
                curr = ch.lstrip()
            else:
                curr = candidate
        if curr.strip():
            lines.append(curr.strip())

    if len(lines) > max_lines:
        # Merge overflow tail into last allowed line (caller can shrink font if needed)
        joiner = " " if ascii_mode else ""
        head = lines[: max_lines - 1]
        tail = joiner.join(lines[max_lines - 1 :])
        lines = head + [tail]
    return tuple(lines)


def wrap_text_to_pixel_width(
    text: str,
    font: ImageFont.FreeTypeFont,
    max_width: int,
    max_lines: int = 4,
) -> List[str]:
    """Wrap English (word-aware) or Japanese (char-aware) text strictly within max_width pixels."""
    return list(_wrap_text_to_pixel_width_cached(text, font, max_width, max_lines))


def draw_heart_icon(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    size: float,
    filled: bool,
    color: Tuple[int, int, int, int],
):
    pts = []
    steps = 36
    scale = size / 32.0
    for i in range(steps):
        t = (2.0 * math.pi * i) / steps
        hx = 16.0 * (math.sin(t) ** 3)
        hy = -(13.0 * math.cos(t) - 5.0 * math.cos(2 * t) - 2.0 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + hx * scale, cy + hy * scale))

    if filled:
        draw.polygon(pts, fill=color, outline=color)
    else:
        draw.line(pts + [pts[0]], fill=color, width=3, joint="curve")


def draw_bookmark_icon(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    size: float,
    filled: bool,
    color: Tuple[int, int, int, int],
):
    w = size * 0.72
    h = size * 0.96
    x1 = cx - w / 2
    x2 = cx + w / 2
    y1 = cy - h / 2
    y2 = cy + h / 2
    notch_y = y2 - h * 0.28

    pts = [(x1, y1), (x2, y1), (x2, y2), (cx, notch_y), (x1, y2)]
    if filled:
        draw.polygon(pts, fill=color, outline=color)
    else:
        draw.line(pts + [pts[0]], fill=color, width=3)


class KineticAnimator:
    """Generates 30fps Monochrome Magazine Editorial frames with sticky-note peel, frosted glass unblur, and camera zoom/pan."""

    def __init__(self, width: int = WIDTH, height: int = HEIGHT, fps: int = 30):
        self.width = width
        self.height = height
        self.fps = fps

        self._paper_base = self._make_paper_texture()
        self._font_header_left = get_font("en_italic", size=28, bold=False)
        self._font_header_right = get_font("en", size=26, bold=True)
        self._font_cta_label = get_font("ja", size=34, bold=True)
        self._font_reveal_tag = get_font("en_italic", size=28, bold=False)
        self._font_reveal_sub = get_font("ja", size=24, bold=False)

    def _make_paper_texture(self) -> Image.Image:
        tile_sz = 180
        tile = Image.new("RGB", (tile_sz, tile_sz), PAPER_BG)
        px = tile.load()
        rng = random.Random(2026)
        r0, g0, b0 = PAPER_BG
        for y in range(tile_sz):
            for x in range(tile_sz):
                delta = rng.randint(-5, 5)
                px[x, y] = (
                    max(0, min(255, r0 + delta)),
                    max(0, min(255, g0 + delta)),
                    max(0, min(255, b0 + delta)),
                )

        canvas = Image.new("RGB", (self.width, self.height), PAPER_BG)
        for ty in range(0, self.height, tile_sz):
            for tx in range(0, self.width, tile_sz):
                canvas.paste(tile, (tx, ty))

        draw = ImageDraw.Draw(canvas)
        margin = 44
        draw.rectangle(
            [margin, margin, self.width - margin, self.height - margin],
            outline=HAIRLINE,
            width=2,
        )
        return canvas

    def _prepare_beat_layout(self, beat: Dict[str, Any]) -> Dict[str, Any]:
        """Pre-calculate typography metrics and pre-cache frosted blur / sticky-note layers."""
        main_lines = beat.get("main_lines") or []
        if not main_lines:
            displayed = beat.get("displayed_text", "")
            main_lines = [[line, "white"] for line in displayed.split("\n") if line.strip()]

        specs = []
        total_h = 0
        # Keep inside 840px safe width so padding & borders never clip!
        max_w = 820
        num_lines = len(main_lines)

        # Expand any overly long line into pixel-safe wrapped lines so text NEVER overflows horizontally
        expanded_lines: List[Tuple[str, str]] = []
        for line_text, style_key in main_lines:
            ascii_only = is_ascii_text(line_text)
            ftype = "en" if ascii_only else "ja"
            bold = style_key != "strike"
            pad_reserve = 56 if style_key == "yellow" else 0
            eff_max_w = max_w - pad_reserve
            probe_font = get_font(ftype, size=32, bold=bold)
            if text_pixel_width(line_text, probe_font) > eff_max_w:
                wrap_font = get_font(ftype, size=44 if ascii_only else 42, bold=bold)
                for sub_ln in wrap_text_to_pixel_width(line_text, wrap_font, eff_max_w, max_lines=3):
                    expanded_lines.append((sub_ln, style_key))
            else:
                expanded_lines.append((line_text, style_key))

        num_lines = len(expanded_lines)

        for idx, (line_text, style_key) in enumerate(expanded_lines):
            ascii_only = is_ascii_text(line_text)
            if style_key == "strike":
                ftype = "en" if ascii_only else "ja"
                start_sz = 50
                bold = False
            elif ascii_only:
                ftype = "en_italic" if (style_key == "cyan" and num_lines >= 3) else "en"
                start_sz = 84 if num_lines <= 2 else (68 if num_lines == 3 else 54)
                bold = True
            else:
                ftype = "ja"
                start_sz = 76 if num_lines <= 2 else (60 if num_lines == 3 else 48)
                bold = True

            pad_reserve = 56 if style_key == "yellow" else 0
            eff_max_w = max_w - pad_reserve
            font = fit_font(line_text, ftype, max_width=eff_max_w, start_size=start_sz, min_size=22, bold=bold)
            bbox = font.getbbox(line_text)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
            line_gap = 44 if num_lines <= 3 else (30 if num_lines == 4 else 22)
            lh = th + (line_gap if style_key != "strike" else 30)
            specs.append({
                "text": line_text,
                "style": style_key,
                "font": font,
                "tw": tw,
                "th": th,
                "bx": bbox[0],
                "by": bbox[1],
                "lh": lh,
            })
            total_h += lh

        reveal_effect = beat.get("reveal_effect", "none")
        if reveal_effect == "sticky_note":
            reveal_effect = "frosted_glass"
        reveal_start_idx = int(beat.get("reveal_start_idx", 1 if num_lines >= 2 else 0))
        reveal_start_idx = max(0, min(num_lines - 1, reveal_start_idx)) if num_lines > 0 else 0
        reveal_label = beat.get("reveal_label", "POINT REVEAL")

        # Pre-render static sharp layer & frosted blur keyframes for hidden lines when reveal_effect == "frosted_glass"
        frosted_cache = None
        sticky_img = None
        hidden_box = None

        if specs and reveal_effect in ("sticky_note", "frosted_glass"):
            # Compute bounding region of hidden lines relative to a standard center_y=855 stage
            center_y = 855
            curr_y = int(center_y - total_h / 2)
            hx1, hy1, hx2, hy2 = self.width, self.height, 0, 0
            for idx, sp in enumerate(specs):
                if idx >= reveal_start_idx:
                    lx = int((self.width - sp["tw"]) / 2)
                    hx1 = min(hx1, lx - 36)
                    hy1 = min(hy1, curr_y - 24)
                    hx2 = max(hx2, lx + sp["tw"] + 36)
                    hy2 = max(hy2, curr_y + sp["th"] + 28)
                curr_y += sp["lh"]

            # Enforce clean minimum editorial card dimensions
            min_w = 620
            if (hx2 - hx1) < min_w:
                mid_x = (hx1 + hx2) // 2
                hx1 = mid_x - min_w // 2
                hx2 = mid_x + min_w // 2
            hx1 = max(92, hx1)
            hx2 = min(self.width - 92, hx2)
            hy1 = max(480, hy1)
            hy2 = min(1240, hy2)
            hidden_box = (hx1, hy1, hx2, hy2)

            if reveal_effect == "frosted_glass":
                sharp_layer = self._render_lines_static_rgba(specs, center_y=center_y, start_idx=reveal_start_idx)
                # Pre-cache 5 blur levels so 30fps unblur is butter-smooth and fast
                blur_radii = [16, 11, 7, 3, 0]
                frosted_cache = [
                    sharp_layer if r == 0 else _fast_gaussian_blur(sharp_layer, radius=r)
                    for r in blur_radii
                ]
            elif reveal_effect == "sticky_note":
                sticky_img = self._prerender_sticky_note(hx2 - hx1 + 24, hy2 - hy1 + 26, reveal_label)

        return {
            "specs": specs,
            "total_h": total_h,
            "reveal_effect": reveal_effect,
            "reveal_start_idx": reveal_start_idx,
            "reveal_label": reveal_label,
            "hidden_box": hidden_box,
            "frosted_cache": frosted_cache,
            "sticky_img": sticky_img,
        }

    def _render_lines_static_rgba(
        self,
        specs: List[Dict[str, Any]],
        center_y: int,
        start_idx: int = 0,
    ) -> Image.Image:
        """Render final crisp state of a subset of lines onto an RGBA canvas (for Gaussian unblur)."""
        total_h = sum(sp["lh"] for sp in specs)
        curr_y = int(center_y - total_h / 2)
        layer = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(layer)

        for idx, sp in enumerate(specs):
            if idx >= start_idx:
                text = sp["text"]
                style = sp["style"]
                font = sp["font"]
                tw, th, bx, by = sp["tw"], sp["th"], sp["bx"], sp["by"]
                x = int((self.width - tw) / 2)
                y = curr_y

                if style == "yellow":
                    pad_x, pad_y = 26, 14
                    odraw.rectangle(
                        [x - pad_x, y - pad_y, x + tw + pad_x, y + th + pad_y],
                        fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], 255),
                    )
                    odraw.text((x - bx, y - by), text, font=font, fill=(PAPER_BG[0], PAPER_BG[1], PAPER_BG[2], 255))
                elif style in ("cyan", "green"):
                    odraw.text((x - bx, y - by), text, font=font, fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], 255))
                    odraw.line([(x, y + th + 12), (x + tw, y + th + 12)], fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], 255), width=4)
                elif style == "strike":
                    odraw.text((x - bx, y - by), text, font=font, fill=(INK_MUTED[0], INK_MUTED[1], INK_MUTED[2], 255))
                    mid_y = int(y + th * 0.52)
                    odraw.line([(x - 14, mid_y), (x + tw + 14, mid_y)], fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], 255), width=4)
                else:
                    odraw.text((x - bx, y - by), text, font=font, fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], 255))
            curr_y += sp["lh"]

        return layer

    def _prerender_sticky_note(self, w: int, h: int, label: str) -> Image.Image:
        """Pre-render a tactile monochrome magazine sticky note with folded corner and soft shadow."""
        pad = 24
        cw, ch = w + pad * 2, h + pad * 2
        img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        x1, y1 = pad, pad
        x2, y2 = pad + w, pad + h
        fold = min(44, max(24, h // 4))

        # 1. Soft tactile drop shadow
        shadow = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow)
        sdraw.polygon(
            [(x1 + 8, y1 + 12), (x2 + 8, y1 + 12), (x2 + 8, y2 - fold + 12), (x2 - fold + 8, y2 + 12), (x1 + 8, y2 + 12)],
            fill=(20, 20, 20, 48),
        )
        shadow = _fast_gaussian_blur(shadow, radius=8)
        img = Image.alpha_composite(img, shadow)
        draw = ImageDraw.Draw(img)

        # 2. Sticky note body (clipped bottom-right corner for peel dog-ear)
        note_poly = [
            (x1, y1),
            (x2, y1),
            (x2, y2 - fold),
            (x2 - fold, y2),
            (x1, y2),
        ]
        draw.polygon(note_poly, fill=(STICKY_BG[0], STICKY_BG[1], STICKY_BG[2], 250))

        # Subtle top adhesive strip band
        draw.rectangle([x1 + 2, y1 + 2, x2 - 2, y1 + 22], fill=(STICKY_FOLD[0], STICKY_FOLD[1], STICKY_FOLD[2], 140))

        # Delicate ruled notebook lines across sticky note
        for ry in range(y1 + 48, y2 - 20, 32):
            rx_end = x2 - fold - 10 if ry > y2 - fold else x2 - 18
            draw.line([(x1 + 18, ry), (rx_end, ry)], fill=(196, 190, 178, 120), width=1)

        # Crisp ink border
        draw.line(note_poly + [note_poly[0]], fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], 235), width=3)

        # 3. Folded corner triangle (peel lip)
        fold_poly = [
            (x2 - fold, y2 - fold),
            (x2, y2 - fold),
            (x2 - fold, y2),
        ]
        draw.polygon(fold_poly, fill=(STICKY_FOLD[0], STICKY_FOLD[1], STICKY_FOLD[2], 255))
        draw.line(fold_poly + [fold_poly[0]], fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], 220), width=2)

        # 4. Centered editorial label
        tag_str = f"—  {label}  —"
        tb = self._font_reveal_tag.getbbox(tag_str)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        cx = (x1 + x2) // 2
        cy = (y1 + y2) // 2
        draw.text(
            (int(cx - tw / 2 - tb[0]), int(cy - th / 2 - tb[1] - 12)),
            tag_str,
            font=self._font_reveal_tag,
            fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], 240),
        )

        sub_hint = "隠れた解説をめくる"
        sb = self._font_reveal_sub.getbbox(sub_hint)
        stw, sth = sb[2] - sb[0], sb[3] - sb[1]
        draw.text(
            (int(cx - stw / 2 - sb[0]), int(cy + 20 - sb[1])),
            sub_hint,
            font=self._font_reveal_sub,
            fill=(INK_MUTED[0], INK_MUTED[1], INK_MUTED[2], 230),
        )

        return img

    def _draw_top_editorial_hud(
        self,
        draw: ImageDraw.ImageDraw,
        sentence: str,
        focus_phrase: str,
        badge_text: str,
        beat_idx: int,
        total_beats: int,
        progress: float,
        local_t: float,
    ):
        """Draw crisp monochrome magazine header, progress bar, and multi-line safe target sentence strip."""
        left_x = 76
        right_x = self.width - 76

        # 1. Ultra-thin progress bar (Y = 76)
        draw.rectangle([left_x, 76, right_x, 81], fill=HAIRLINE)
        bar_w = max(8, int((right_x - left_x) * min(1.0, max(0.0, progress))))
        draw.rectangle([left_x, 76, left_x + bar_w, 81], fill=INK_BLACK)

        # 2. Magazine running header (Y = 96)
        draw.text((left_x, 96), "English Editorial  /  Vol. 01", font=self._font_header_left, fill=INK_MUTED)
        counter_str = f"{beat_idx:02d} / {total_beats:02d}"
        cb = self._font_header_right.getbbox(counter_str)
        cw = cb[2] - cb[0]
        draw.text((right_x - cw, 96), counter_str, font=self._font_header_right, fill=INK_BLACK)
        draw.line([(left_x, 142), (right_x, 142)], fill=HAIRLINE, width=2)

        # 3. High-Visibility Persistent Target Sentence Box (pure white card + bold ink + black highlight pill)
        badge_y = 262
        if sentence:
            card_x1, card_x2 = 76, self.width - 76
            card_inner_w = (card_x2 - card_x1) - 56  # 872px safe inner width
            card_top = 156
            single_font = fit_font(sentence, "en", max_width=card_inner_w, start_size=36, min_size=26, bold=True)
            if text_pixel_width(sentence, single_font) <= card_inner_w:
                font_mini = single_font
                bbox = font_mini.getbbox(sentence)
                tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
                card_bot = card_top + 82
                draw.rounded_rectangle([card_x1 + 4, card_top + 5, card_x2 + 4, card_bot + 5], radius=12, fill=(218, 213, 203))
                draw.rounded_rectangle([card_x1, card_top, card_x2, card_bot], radius=12, fill=(255, 255, 255), outline=INK_BLACK, width=2)
                sx = int((self.width - tw) / 2)
                sy = int(card_top + (82 - th) / 2 - bbox[1])
                base_col = INK_SOFT if (focus_phrase and focus_phrase.lower() != sentence.lower()) else INK_BLACK
                draw.text((sx, sy), sentence, font=font_mini, fill=base_col)
                if focus_phrase and focus_phrase.lower() in sentence.lower() and focus_phrase.lower() != sentence.lower():
                    idx = sentence.lower().find(focus_phrase.lower())
                    prefix = sentence[:idx]
                    match_str = sentence[idx : idx + len(focus_phrase)]
                    pw = (font_mini.getbbox(prefix)[2] - font_mini.getbbox(prefix)[0]) if prefix else 0
                    mb = font_mini.getbbox(match_str)
                    mw, mh = mb[2] - mb[0], mb[3] - mb[1]
                    draw.rounded_rectangle([sx + pw - 8, sy + mb[1] - 5, sx + pw + mw + 8, sy + mb[1] + mh + 6], radius=6, fill=INK_BLACK)
                    draw.text((sx + pw, sy), match_str, font=font_mini, fill=(255, 255, 255))
                badge_y = card_bot + 24
            else:
                # Multi-line pixel-safe wrap with automatic font shrink so long sentences NEVER clip or truncate
                font_mini = get_font("en", size=28, bold=True)
                wrapped = wrap_text_to_pixel_width(sentence, font_mini, card_inner_w, max_lines=4)
                for sz in (28, 25, 22, 20):
                    cand_font = get_font("en", size=sz, bold=True)
                    cand_lines = wrap_text_to_pixel_width(sentence, cand_font, card_inner_w, max_lines=4)
                    if all(text_pixel_width(ln, cand_font) <= card_inner_w for ln in cand_lines) and len(cand_lines) <= 4:
                        font_mini = cand_font
                        wrapped = cand_lines
                        break
                line_h = int(font_mini.size * 1.35)
                pad_v = 16
                card_bot = card_top + pad_v * 2 + len(wrapped) * line_h
                draw.rounded_rectangle([card_x1 + 4, card_top + 5, card_x2 + 4, card_bot + 5], radius=12, fill=(218, 213, 203))
                draw.rounded_rectangle([card_x1, card_top, card_x2, card_bot], radius=12, fill=(255, 255, 255), outline=INK_BLACK, width=2)
                for li, line_txt in enumerate(wrapped):
                    bbox = font_mini.getbbox(line_txt)
                    tw = bbox[2] - bbox[0]
                    sx = int((self.width - tw) / 2)
                    sy = card_top + pad_v + li * line_h
                    base_col = INK_SOFT if (focus_phrase and focus_phrase.lower() != sentence.lower()) else INK_BLACK
                    draw.text((sx, sy), line_txt, font=font_mini, fill=base_col)
                    if focus_phrase and focus_phrase.lower() in line_txt.lower() and focus_phrase.lower() != sentence.lower():
                        idx = line_txt.lower().find(focus_phrase.lower())
                        prefix = line_txt[:idx]
                        match_str = line_txt[idx : idx + len(focus_phrase)]
                        pw = (font_mini.getbbox(prefix)[2] - font_mini.getbbox(prefix)[0]) if prefix else 0
                        mb = font_mini.getbbox(match_str)
                        mw = mb[2] - mb[0]
                        mh = mb[3] - mb[1]
                        draw.rounded_rectangle([sx + pw - 7, sy + mb[1] - 4, sx + pw + mw + 7, sy + mb[1] + mh + 5], radius=5, fill=INK_BLACK)
                        draw.text((sx + pw, sy), match_str, font=font_mini, fill=(255, 255, 255))
                badge_y = card_bot + 22

        # 4. Minimalist Editorial Category Tag
        if badge_text:
            font_b = fit_font(badge_text, "en", max_width=520, start_size=28, min_size=20, bold=True)
            bb = font_b.getbbox(badge_text)
            bw = (bb[2] - bb[0]) + 64
            bh = 50
            bx1 = int((self.width - bw) / 2)
            by1 = badge_y

            draw.rectangle([bx1, by1, bx1 + bw, by1 + bh], fill=PAPER_BG, outline=INK_BLACK, width=2)
            th_b = bb[3] - bb[1]
            tx = int((self.width - (bb[2] - bb[0])) / 2)
            ty = int(by1 + (bh - th_b) / 2 - bb[1])
            draw.text((tx, ty), badge_text, font=font_b, fill=INK_BLACK)

            rule_p = ease_out_cubic(min(1.0, local_t / 0.30))
            max_wing = max(0, bx1 - left_x - 24)
            wing = int(max_wing * rule_p)
            mid_y = by1 + bh // 2
            if wing > 4:
                draw.line([(bx1 - 20 - wing, mid_y), (bx1 - 20, mid_y)], fill=HAIRLINE, width=2)
                draw.line([(bx1 + bw + 20, mid_y), (bx1 + bw + 20 + wing, mid_y)], fill=HAIRLINE, width=2)
        return badge_y + 50

    def _draw_center_editorial_lines(
        self,
        stage: Image.Image,
        layout: Dict[str, Any],
        center_y: int,
        local_t: float,
    ):
        """Draw monochrome kinetic lines + optional Sticky Note Peel or Frosted Glass Unblur on hidden lines."""
        specs = layout["specs"]
        total_h = layout["total_h"]
        curr_y = int(center_y - total_h / 2)

        reveal_effect = layout["reveal_effect"]
        reveal_start_idx = layout["reveal_start_idx"]
        hidden_box = layout["hidden_box"]

        overlay = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)

        for idx, sp in enumerate(specs):
            # If frosted_glass handles hidden lines, skip drawing them directly here (composited via blur cache below)
            if reveal_effect == "frosted_glass" and idx >= reveal_start_idx and layout["frosted_cache"]:
                curr_y += sp["lh"]
                continue

            # For sticky_note hidden lines, delay their marker sweep slightly until the note starts peeling!
            if reveal_effect == "sticky_note" and idx >= reveal_start_idx:
                line_delay = 0.48 + (idx - reveal_start_idx) * 0.08
            else:
                line_delay = idx * 0.08

            t_line = max(0.0, local_t - line_delay)
            enter_p = ease_out_quart(min(1.0, t_line / 0.28))

            # If under sticky note before peel, still draw text at full opacity underneath so peeling uncovers it!
            if reveal_effect == "sticky_note" and idx >= reveal_start_idx:
                alpha = 255
                slide_dy = 0
            else:
                alpha = int(255 * enter_p)
                slide_dy = int(30 * (1.0 - enter_p))

            text, style, font = sp["text"], sp["style"], sp["font"]
            tw, th, bx, by = sp["tw"], sp["th"], sp["bx"], sp["by"]
            x = int((self.width - tw) / 2)
            y = curr_y + slide_dy

            if style == "yellow":
                sweep_p = ease_out_cubic(min(1.0, max(0.0, (t_line - 0.06) / 0.30)))
                pad_x, pad_y = 26, 14
                rx1, ry1 = x - pad_x, y - pad_y
                rx2_full, ry2 = x + tw + pad_x, y + th + pad_y
                if sweep_p > 0.01:
                    rx2 = int(rx1 + (rx2_full - rx1) * sweep_p)
                    odraw.rectangle([rx1, ry1, rx2, ry2], fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha))
                txt_col = (PAPER_BG[0], PAPER_BG[1], PAPER_BG[2], alpha) if sweep_p > 0.35 else (INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha)
                odraw.text((x - bx, y - by), text, font=font, fill=txt_col)

            elif style in ("cyan", "green"):
                odraw.text((x - bx, y - by), text, font=font, fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha))
                ul_p = ease_out_cubic(min(1.0, max(0.0, (t_line - 0.10) / 0.28)))
                if ul_p > 0.02:
                    ul_y = y + th + 12
                    odraw.line([(x, ul_y), (int(x + tw * ul_p), ul_y)], fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha), width=4)

            elif style == "strike":
                odraw.text((x - bx, y - by), text, font=font, fill=(INK_MUTED[0], INK_MUTED[1], INK_MUTED[2], alpha))
                st_p = ease_out_cubic(min(1.0, max(0.0, (t_line - 0.14) / 0.26)))
                if st_p > 0.02:
                    mid_y = int(y + th * 0.52)
                    odraw.line([(x - 14, mid_y), (int(x - 14 + (tw + 28) * st_p), mid_y)], fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha), width=4)
            else:
                odraw.text((x - bx, y - by), text, font=font, fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha))

            curr_y += sp["lh"]

        if stage.mode == "RGBA":
            stage.alpha_composite(overlay)
        else:
            stage.paste(overlay, (0, 0), overlay)

        # --- Frosted Glass Unblur Overlay ('frosted_glass') ---
        if reveal_effect == "frosted_glass" and layout["frosted_cache"] and hidden_box:
            cache_layers = layout["frosted_cache"]
            # Hold frosted glass for 0.55s so viewer clearly perceives the blurred hidden text, then unblur smoothly 0.55..1.35s
            unblur_p = ease_out_cubic(min(1.0, max(0.0, (local_t - 0.55) / 0.80)))
            pos = unblur_p * (len(cache_layers) - 1)
            idx_lo = min(len(cache_layers) - 1, int(math.floor(pos)))
            idx_hi = min(len(cache_layers) - 1, idx_lo + 1)
            frac = pos - idx_lo

            if idx_lo == idx_hi or frac < 0.02:
                blended_txt = cache_layers[idx_lo]
            else:
                blended_txt = Image.blend(cache_layers[idx_lo], cache_layers[idx_hi], frac)

            if stage.mode == "RGBA":
                stage.alpha_composite(blended_txt)
            else:
                stage.paste(blended_txt, (0, 0), blended_txt)

            # Frosted glass milky veil & sheen dissolves smoothly as text sharpens
            veil_strength = 1.0 - unblur_p
            if veil_strength > 0.02:
                hx1, hy1, hx2, hy2 = hidden_box
                glass = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
                gdraw = ImageDraw.Draw(glass)
                veil_alpha = int(156 * veil_strength)
                border_alpha = int(200 * veil_strength)

                # Milky frosted pane
                gdraw.rounded_rectangle(
                    [hx1, hy1, hx2, hy2],
                    radius=18,
                    fill=(PAPER_BG[0], PAPER_BG[1], PAPER_BG[2], veil_alpha),
                    outline=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], border_alpha),
                    width=2,
                )
                # Subtle inner hairline frame
                gdraw.rounded_rectangle(
                    [hx1 + 8, hy1 + 8, hx2 - 8, hy2 - 8],
                    radius=12,
                    outline=(255, 255, 255, int(195 * veil_strength)),
                    width=2,
                )
                # Diagonal frosted sheen sweep across pane
                sheen_x = int(hx1 + (hx2 - hx1) * min(1.0, local_t / 1.15))
                gdraw.line(
                    [(max(hx1 + 10, sheen_x - 40), hy2 - 12), (min(hx2 - 10, sheen_x + 40), hy1 + 12)],
                    fill=(255, 255, 255, int(145 * veil_strength)),
                    width=20,
                )
                # Micro label on frosted pane
                lbl = f"—  {layout['reveal_label']}  —"
                lb = self._font_reveal_tag.getbbox(lbl)
                ltw, lth = lb[2] - lb[0], lb[3] - lb[1]
                gdraw.text(
                    (int((hx1 + hx2 - ltw) / 2 - lb[0]), int((hy1 + hy2 - lth) / 2 - lb[1])),
                    lbl,
                    font=self._font_reveal_tag,
                    fill=(INK_SOFT[0], INK_SOFT[1], INK_SOFT[2], int(235 * veil_strength)),
                )
                if stage.mode == "RGBA":
                    stage.alpha_composite(glass)
                else:
                    stage.paste(glass, (0, 0), glass)

        # --- Sticky Note Peel-off Overlay ('sticky_note') ---
        elif reveal_effect == "sticky_note" and layout["sticky_img"] is not None and hidden_box:
            peel_start = 0.58
            peel_dur = 0.72
            if local_t < peel_start + peel_dur:
                note = layout["sticky_img"]
                hx1, hy1, hx2, hy2 = hidden_box
                base_cx = (hx1 + hx2) // 2
                base_cy = (hy1 + hy2) // 2

                if local_t < peel_start:
                    # Subtle tactile hover / anticipation lift just before peeling
                    antic = max(0.0, (local_t - (peel_start - 0.12)) / 0.12)
                    angle = -1.5 + 2.5 * antic
                    dx = int(6 * antic)
                    dy = int(-6 * antic)
                    opacity = 1.0
                else:
                    p = ease_out_cubic((local_t - peel_start) / peel_dur)
                    angle = 1.0 + 14.0 * p
                    dx = int(320 * p)
                    dy = int(-240 * p)
                    opacity = max(0.0, 1.0 - p * 1.15)

                if opacity > 0.02:
                    rotated = note.rotate(angle, resample=Image.BICUBIC, expand=True)
                    if opacity < 0.99:
                        r_ch, g_ch, b_ch, a_ch = rotated.split()
                        a_ch = a_ch.point(lambda v: int(v * opacity))
                        rotated = Image.merge("RGBA", (r_ch, g_ch, b_ch, a_ch))
                    px = int(base_cx + dx - rotated.width / 2)
                    py = int(base_cy + dy - rotated.height / 2)
                    stage.paste(rotated, (px, py), rotated)

    def _draw_editorial_stamp(self, stage: Image.Image, stamp_text: str, local_t: float, y_base: int = 392):
        if not stamp_text or local_t < 0.12:
            return
        p = ease_out_cubic(min(1.0, (local_t - 0.12) / 0.24))
        alpha = int(255 * p)
        dy = int(14 * (1.0 - p))

        overlay = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)

        font_st = fit_font(stamp_text, "ja", max_width=400, start_size=34, min_size=24, bold=True)
        bb = font_st.getbbox(stamp_text)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        bw, bh = tw + 56, th + 28
        bx1 = int((self.width - bw) / 2)
        by1 = y_base + dy

        odraw.rounded_rectangle(
            [bx1, by1, bx1 + bw, by1 + bh],
            radius=bh // 2,
            fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha),
        )
        tx = int((self.width - tw) / 2 - bb[0])
        ty = int(by1 + (bh - th) / 2 - bb[1])
        odraw.text((tx, ty), stamp_text, font=font_st, fill=(PAPER_BG[0], PAPER_BG[1], PAPER_BG[2], alpha))
        stage.paste(overlay, (0, 0), overlay)

    def _draw_question_card(
        self,
        stage: Image.Image,
        layout: Dict[str, Any],
        choices: List[str],
        local_t: float,
        top_y: int = 365,
        compact: bool = False,
    ) -> int:
        """Draw ultra-legible high-contrast white editorial Question Card + optional 2x2 Choice Grid.

        Returns bottom Y coordinate of the rendered question block.
        """
        specs = layout["specs"]
        enter_p = ease_out_quart(min(1.0, local_t / 0.28))
        alpha = int(255 * enter_p)
        dy = int(22 * (1.0 - enter_p))

        overlay = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)

        # Build crisp clean question lines (no heavy black blocks obscuring readability)
        card_x1, card_x2 = 82, self.width - 82
        max_inner_w = (card_x2 - card_x1) - 88
        num_lines = len(specs)
        base_sz = 64 if num_lines <= 3 else 52
        if compact and choices:
            base_sz = min(base_sz, 58)

        q_lines = []
        total_txt_h = 0
        line_gap = 34 if not compact else 28
        for sp in specs:
            raw_t = sp["text"].replace("(　)", "(   )").replace("( )", "(   )")
            ftype = "en" if is_ascii_text(raw_t) else "ja"
            font = fit_font(raw_t, ftype, max_width=max_inner_w, start_size=base_sz, min_size=34, bold=True)
            bb = font.getbbox(raw_t)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            q_lines.append((raw_t, font, tw, th, bb[0], bb[1]))
            total_txt_h += th + line_gap

        total_txt_h = max(60, total_txt_h - line_gap)
        pad_v = 56 if not compact else 44
        card_y1 = top_y + dy
        card_y2 = card_y1 + total_txt_h + pad_v * 2

        # 1. Crisp offset shadow + pure white high-contrast paper card
        odraw.rounded_rectangle(
            [card_x1 + 8, card_y1 + 9, card_x2 + 8, card_y2 + 9],
            radius=20,
            fill=(212, 206, 194, alpha),
        )
        odraw.rounded_rectangle(
            [card_x1, card_y1, card_x2, card_y2],
            radius=20,
            fill=(255, 255, 255, alpha),
            outline=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha),
            width=3,
        )

        # Small crisp "PROBLEM" corner label on top edge
        lbl_font = get_font("en", size=22, bold=True)
        lbl_txt = "PROBLEM"
        lb = lbl_font.getbbox(lbl_txt)
        lw, lh = lb[2] - lb[0], lb[3] - lb[1]
        pill_x1 = card_x1 + 36
        pill_y1 = card_y1 - 18
        odraw.rounded_rectangle(
            [pill_x1, pill_y1, pill_x1 + lw + 32, pill_y1 + 36],
            radius=8,
            fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha),
        )
        odraw.text(
            (pill_x1 + 16 - lb[0], pill_y1 + (36 - lh) // 2 - lb[1]),
            lbl_txt,
            font=lbl_font,
            fill=(255, 255, 255, alpha),
        )

        # 2. High-contrast sentence lines inside white card (highlight blank "(   )" distinctly)
        curr_y = card_y1 + pad_v
        for raw_t, font, tw, th, bx, by in q_lines:
            x = int((self.width - tw) / 2)
            if "(   )" in raw_t:
                idx = raw_t.find("(   )")
                pre = raw_t[:idx]
                blank = "(   )"
                post = raw_t[idx + len(blank) :]
                pre_w = (font.getbbox(pre)[2] - font.getbbox(pre)[0]) if pre else 0
                bl_bb = font.getbbox(blank)
                bl_w = bl_bb[2] - bl_bb[0]
                # Draw subtle highlighted blank box
                odraw.rounded_rectangle(
                    [x + pre_w - 6, curr_y - 6, x + pre_w + bl_w + 6, curr_y + th + 10],
                    radius=10,
                    fill=(PAPER_CARD[0], PAPER_CARD[1], PAPER_CARD[2], alpha),
                    outline=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha),
                    width=3,
                )
                odraw.text((x - bx, curr_y - by), raw_t, font=font, fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha))
            else:
                odraw.text((x - bx, curr_y - by), raw_t, font=font, fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha))
            curr_y += th + line_gap

        bottom_y = card_y2

        # 3. Optional 2x2 High-Contrast Monochrome Choices Grid
        if choices:
            grid_top = card_y2 + (32 if compact else 42)
            col_gap = 28
            row_gap = 24
            box_w = (card_x2 - card_x1 - col_gap) // 2
            box_h = 104 if compact else 116

            for c_idx, choice_raw in enumerate(choices[:4]):
                c_delay = 0.08 + c_idx * 0.06
                cp = ease_out_quart(min(1.0, max(0.0, (local_t - c_delay) / 0.24)))
                c_alpha = int(255 * cp)
                c_dy = int(16 * (1.0 - cp))

                row = c_idx // 2
                col = c_idx % 2
                bx1 = card_x1 + col * (box_w + col_gap)
                by1 = grid_top + row * (box_h + row_gap) + c_dy
                bx2 = bx1 + box_w
                by2 = by1 + box_h

                # Shadow + white choice card
                odraw.rounded_rectangle([bx1 + 5, by1 + 6, bx2 + 5, by2 + 6], radius=16, fill=(214, 209, 198, c_alpha))
                odraw.rounded_rectangle(
                    [bx1, by1, bx2, by2],
                    radius=16,
                    fill=(255, 255, 255, c_alpha),
                    outline=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], c_alpha),
                    width=3,
                )

                # Split leading number ("1. few" -> num="1", body="few")
                parts = choice_raw.split(".", 1)
                if len(parts) == 2 and parts[0].strip().isdigit():
                    num_lbl = parts[0].strip()
                    body_txt = parts[1].strip()
                else:
                    num_lbl = str(c_idx + 1)
                    body_txt = choice_raw.strip()

                # Solid black number badge on left
                badge_sz = 58
                nb_x1 = bx1 + 22
                nb_y1 = by1 + (box_h - badge_sz) // 2
                odraw.rounded_rectangle(
                    [nb_x1, nb_y1, nb_x1 + badge_sz, nb_y1 + badge_sz],
                    radius=12,
                    fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], c_alpha),
                )
                num_font = get_font("en", size=34, bold=True)
                nbb = num_font.getbbox(num_lbl)
                odraw.text(
                    (int(nb_x1 + (badge_sz - (nbb[2] - nbb[0])) / 2 - nbb[0]), int(nb_y1 + (badge_sz - (nbb[3] - nbb[1])) / 2 - nbb[1])),
                    num_lbl,
                    font=num_font,
                    fill=(255, 255, 255, c_alpha),
                )

                # Crisp choice text
                c_ftype = "en" if is_ascii_text(body_txt) else "ja"
                c_font = fit_font(body_txt, c_ftype, max_width=box_w - 120, start_size=46, min_size=28, bold=True)
                cbb = c_font.getbbox(body_txt)
                cth = cbb[3] - cbb[1]
                odraw.text(
                    (nb_x1 + badge_sz + 24 - cbb[0], int(by1 + (box_h - cth) / 2 - cbb[1])),
                    body_txt,
                    font=c_font,
                    fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], c_alpha),
                )
                bottom_y = max(bottom_y, by2)

        stage.paste(overlay, (0, 0), overlay)
        return bottom_y

    def _draw_countdown_overlay(
        self,
        stage: Image.Image,
        layout: Dict[str, Any],
        choices: List[str],
        local_t: float,
        duration: float,
        steps: int = 5,
    ):
        has_choices = bool(choices)
        q_bottom = self._draw_question_card(
            stage,
            layout,
            choices=choices,
            local_t=local_t,
            top_y=360 if has_choices else 430,
            compact=has_choices,
        )

        draw = ImageDraw.Draw(stage)
        seg = max(0.01, duration / float(steps))
        step = min(steps - 1, int(local_t / seg))
        num = steps - step
        sub_t = (local_t - step * seg) / seg

        cx = self.width // 2
        if has_choices:
            cy = max(q_bottom + 135, 1145)
            cy = min(cy, 1190)
            radius = 104
        else:
            draw.line([(360, q_bottom + 36), (self.width - 360, q_bottom + 36)], fill=HAIRLINE, width=2)
            cy = max(q_bottom + 180, 1095)
            cy = min(cy, 1155)
            radius = 126

        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=(255, 255, 255), outline=HAIRLINE, width=6)

        start_ang = -90
        sweep = int(360 * (1.0 - sub_t))
        if sweep > 2:
            draw.arc([cx - radius, cy - radius, cx + radius, cy + radius], start=start_ang, end=start_ang + sweep, fill=INK_BLACK, width=10)

        scale = ease_out_back_subtle(min(1.0, sub_t / 0.22))
        base_num_sz = 104 if has_choices else 124
        font_sz = max(44, int(base_num_sz * scale))
        font_num = get_font("en", size=font_sz, bold=True)
        num_str = str(num)
        bb = font_num.getbbox(num_str)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        draw.text((int(cx - tw / 2 - bb[0]), int(cy - th / 2 - bb[1])), num_str, font=font_num, fill=INK_BLACK)

    def _draw_like_save_cta(self, stage: Image.Image, local_t: float, y_pos: int = 1100):
        enter_p = ease_out_cubic(min(1.0, max(0.0, (local_t - 0.18) / 0.30)))
        if enter_p <= 0.01:
            return

        alpha = int(255 * enter_p)
        dy = int(24 * (1.0 - enter_p))

        overlay = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)

        pill_w, pill_h = 780, 118
        px1 = int((self.width - pill_w) / 2)
        py1 = y_pos + dy
        px2, py2 = px1 + pill_w, py1 + pill_h
        cy = (py1 + py2) // 2

        odraw.rounded_rectangle(
            [px1, py1, px2, py2],
            radius=pill_h // 2,
            fill=(PAPER_CARD[0], PAPER_CARD[1], PAPER_CARD[2], alpha),
            outline=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha),
            width=3,
        )

        mid_x = self.width // 2 - 20
        odraw.line([(mid_x, py1 + 26), (mid_x, py2 - 26)], fill=(HAIRLINE[0], HAIRLINE[1], HAIRLINE[2], alpha), width=2)

        like_filled = local_t >= 0.65
        like_pop = 1.0 + (0.22 * math.sin(min(1.0, (local_t - 0.65) / 0.22) * math.pi) if like_filled else 0.0)
        heart_cx = px1 + 115
        draw_heart_icon(odraw, heart_cx, cy, size=44 * like_pop, filled=like_filled, color=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha))

        lb = self._font_cta_label.getbbox("いいね")
        odraw.text((heart_cx + 42, int(cy - (lb[3] - lb[1]) / 2 - lb[1])), "いいね", font=self._font_cta_label, fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha))

        save_filled = local_t >= 1.15
        save_pop = 1.0 + (0.22 * math.sin(min(1.0, (local_t - 1.15) / 0.22) * math.pi) if save_filled else 0.0)
        bm_cx = mid_x + 80
        draw_bookmark_icon(odraw, bm_cx, cy, size=44 * save_pop, filled=save_filled, color=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha))

        sb = self._font_cta_label.getbbox("保存して復習")
        odraw.text((bm_cx + 38, int(cy - (sb[3] - sb[1]) / 2 - sb[1])), "保存して復習", font=self._font_cta_label, fill=(INK_BLACK[0], INK_BLACK[1], INK_BLACK[2], alpha))

        stage.paste(overlay, (0, 0), overlay)

    def _draw_sub_caption(self, draw: ImageDraw.ImageDraw, sub_text: str, y_pos: int = 1340):
        if not sub_text:
            return
        rule_x1, rule_x2 = 96, self.width - 96
        max_w = (rule_x2 - rule_x1) - 36  # 852px strictly inside hairline rules
        ftype = "en" if is_ascii_text(sub_text) else "ja"

        # 1. Try crisp single-line fit first
        font_sub = fit_font(sub_text, ftype, max_width=max_w, start_size=34, min_size=24, bold=False)
        if text_pixel_width(sub_text, font_sub) <= max_w:
            lines = [sub_text]
        else:
            # 2. Wrap into 2-3 lines and auto-shrink if needed so long English/Japanese sub_text NEVER overflows
            lines = [sub_text]
            for sz in (28, 25, 22, 20, 18):
                cand_font = get_font(ftype, size=sz, bold=False)
                cand_lines = wrap_text_to_pixel_width(sub_text, cand_font, max_w, max_lines=3)
                font_sub = cand_font
                lines = cand_lines
                if all(text_pixel_width(ln, cand_font) <= max_w for ln in cand_lines):
                    break

        line_bboxes = [font_sub.getbbox(ln) for ln in lines]
        line_heights = [bb[3] - bb[1] for bb in line_bboxes]
        line_gap = 12 if len(lines) > 1 else 0
        total_txt_h = sum(line_heights) + line_gap * (len(lines) - 1)
        box_h = max(86, total_txt_h + 38)

        draw.line([(rule_x1, y_pos), (rule_x2, y_pos)], fill=HAIRLINE, width=2)
        draw.line([(rule_x1, y_pos + box_h), (rule_x2, y_pos + box_h)], fill=HAIRLINE, width=2)

        curr_y = y_pos + (box_h - total_txt_h) / 2
        for ln, bb, lh in zip(lines, line_bboxes, line_heights):
            tw = bb[2] - bb[0]
            draw.text(
                (int((self.width - tw) / 2 - bb[0]), int(curr_y - bb[1])),
                ln,
                font=font_sub,
                fill=INK_SOFT,
            )
            curr_y += lh + line_gap

    def _compute_camera_scale(self, camera_motion: str, beat_progress: float) -> float:
        motion = (camera_motion or "static").strip().lower()
        if motion not in ("zoom_in", "zoom_out"):
            return 1.0
        t = ease_out_cubic(max(0.0, min(1.0, beat_progress)))
        max_zoom = 1.045
        return (1.0 + (max_zoom - 1.0) * t) if motion == "zoom_in" else (max_zoom - (max_zoom - 1.0) * t)

    def _paste_layer_with_camera_motion(
        self,
        dst_frame: Image.Image,
        stage_img: Image.Image,
        scale: float,
        focus_y: Optional[int] = None,
        cached_bbox: Optional[Tuple[int, int, int, int]] = None,
    ):
        """Crop to non-empty content, apply subtle zoom around (center_x, focus_y), and paste only that region."""
        bbox = cached_bbox if cached_bbox is not None else stage_img.getbbox()
        if not bbox:
            return
        bx1, by1, bx2, by2 = bbox
        cropped = stage_img.crop(bbox)
        if abs(scale - 1.0) < 0.001:
            dst_frame.paste(cropped, (bx1, by1), cropped)
            return

        w, h = stage_img.size
        cx = w / 2.0
        cy = float(focus_y) if focus_y is not None else (h / 2.0)

        new_w = max(1, int(round((bx2 - bx1) * scale)))
        new_h = max(1, int(round((by2 - by1) * scale)))
        resized = cropped.resize((new_w, new_h), Image.Resampling.BILINEAR)

        dst_x = int(round(cx + (bx1 - cx) * scale))
        dst_y = int(round(cy + (by1 - cy) * scale))
        dst_frame.paste(resized, (dst_x, dst_y), resized)

    def _draw_progress_bar(self, draw: ImageDraw.ImageDraw, progress: float):
        """Draw only the 5px top editorial progress bar."""
        left_x = 76
        right_x = self.width - 76
        draw.rectangle([left_x, 76, right_x, 81], fill=HAIRLINE)
        bar_w = max(8, int((right_x - left_x) * min(1.0, max(0.0, progress))))
        draw.rectangle([left_x, 76, left_x + bar_w, 81], fill=INK_BLACK)

    def _build_beat_static_cache(
        self,
        sentence: str,
        sb: Dict[str, Any],
        beat_id: int,
        order: int,
        total_beats: int,
    ) -> Dict[str, Any]:
        """Pre-render the static per-beat base (paper + top HUD + bottom caption) once per beat."""
        vfx = sb.get("visual_effect", "editorial_reveal")
        is_question_stage = vfx in ("question_card", "countdown", "countdown_5s")
        show_sentence = sentence if (beat_id >= 4 and not is_question_stage) else ""
        badge_text = sb.get("badge_text", "")

        # Base with full wing lines (used for local_t >= 0.30, i.e., ~90% of frames)
        base_final = self._paper_base.copy()
        draw_final = ImageDraw.Draw(base_final)
        hud_bottom_y = self._draw_top_editorial_hud(
            draw=draw_final,
            sentence=show_sentence,
            focus_phrase=sb.get("focus_phrase", ""),
            badge_text=badge_text,
            beat_idx=order,
            total_beats=total_beats,
            progress=0.0,
            local_t=1.0,
        )
        self._draw_sub_caption(draw_final, sb.get("sub_text", ""), y_pos=1340)

        # Base without wing lines (used only during local_t < 0.30 when badge_text is present)
        if badge_text:
            base_early = self._paper_base.copy()
            draw_early = ImageDraw.Draw(base_early)
            self._draw_top_editorial_hud(
                draw=draw_early,
                sentence=show_sentence,
                focus_phrase=sb.get("focus_phrase", ""),
                badge_text=badge_text,
                beat_idx=order,
                total_beats=total_beats,
                progress=0.0,
                local_t=0.0,
            )
            self._draw_sub_caption(draw_early, sb.get("sub_text", ""), y_pos=1340)

            # Precompute wing geometry so early frames only draw 2 lines
            font_b = fit_font(badge_text, "en", max_width=520, start_size=28, min_size=20, bold=True)
            bb = font_b.getbbox(badge_text)
            bw = (bb[2] - bb[0]) + 64
            bx1 = int((self.width - bw) / 2)
            by1 = hud_bottom_y - 50
            wing_geom = (bx1, bw, by1 + 25, max(0, bx1 - 76 - 24))
        else:
            base_early = base_final
            wing_geom = None

        return {
            "base_final": base_final,
            "base_early": base_early,
            "hud_bottom_y": hud_bottom_y,
            "wing_geom": wing_geom,
        }

    def _apply_camera_motion(
        self,
        stage_img: Image.Image,
        camera_motion: str,
        beat_progress: float,
        focus_y: Optional[int] = None,
    ) -> Image.Image:
        """Apply subtle, crisp zoom anchored at (center_x, focus_y) to the center text layer only."""
        scale = self._compute_camera_scale(camera_motion, beat_progress)
        if abs(scale - 1.0) < 0.001:
            return stage_img

        w, h = stage_img.size
        crop_w = max(2, int(round(w / scale)))
        crop_h = max(2, int(round(h / scale)))
        x1 = (w - crop_w) // 2
        if focus_y is not None:
            y1 = int(round(focus_y * (1.0 - 1.0 / scale)))
            y1 = max(0, min(h - crop_h, y1))
        else:
            y1 = (h - crop_h) // 2
        cropped = stage_img.crop((x1, y1, x1 + crop_w, y1 + crop_h))
        return cropped.resize((w, h), Image.Resampling.BILINEAR)

    def generate_frames(
        self,
        script: Dict[str, Any],
        timeline_beats: List[Any],
        total_duration: float,
    ) -> Generator[bytes, None, None]:
        """Yield raw RGB24 bytes for every frame at 30fps, ready to pipe into FFmpeg."""
        sentence = script.get("sentence", "")
        script_beats_map = {b["beat_id"]: b for b in (script.get("beats") or script.get("scenes", []))}

        total_frames = int(math.ceil(total_duration * self.fps))
        total_beats = len(timeline_beats)

        beat_cache: Dict[int, Dict[str, Any]] = {}
        for idx, tb in enumerate(timeline_beats, start=1):
            sb = script_beats_map.get(tb.beat_id, {})
            layout = self._prepare_beat_layout(sb)
            static_info = self._build_beat_static_cache(sentence, sb, tb.beat_id, idx, total_beats)
            beat_cache[tb.beat_id] = {
                "order": idx,
                "script_beat": sb,
                "layout": layout,
                "static": static_info,
                # Lazy steady-state caches populated once each beat's entry animations finish
                "settled_question_base": None,
                "settled_text_layer": None,
                "settled_text_bbox": None,
                "settled_stage_base": None,
            }

        logger.info(
            "Starting 30fps Monochrome Magazine frame generation: %d total frames (%.2fs)",
            total_frames,
            total_duration,
        )

        last_cache_key = None
        last_frame_bytes: Optional[bytes] = None
        bar_span = self.width - 152

        for frame_idx in range(total_frames):
            t_sec = frame_idx / self.fps

            if t_sec < timeline_beats[0].start_time:
                active_tb = timeline_beats[0]
            else:
                active_tb = timeline_beats[-1]
                for tb in timeline_beats:
                    if tb.start_time <= t_sec < tb.end_time:
                        active_tb = tb
                        break

            local_t = max(0.0, t_sec - active_tb.start_time)
            beat_dur = max(0.1, active_tb.duration)
            beat_progress = min(1.0, local_t / beat_dur)
            cache = beat_cache[active_tb.beat_id]
            sb = cache["script_beat"]
            static_info = cache["static"]
            hud_bottom_y = static_info["hud_bottom_y"]

            progress = t_sec / max(0.1, total_duration)
            # Quantize progress bar to 2px steps for clean steady-state caching
            progress_px = (max(8, int(bar_span * min(1.0, max(0.0, progress)))) // 2) * 2

            vfx = sb.get("visual_effect", "editorial_reveal")
            is_cta_beat = (vfx == "cta_like_save") or (sb.get("type") == "level_up")
            choices = sb.get("choices") or []
            cam_motion = sb.get("camera_motion", "zoom_in")
            in_crossfade = (local_t < 0.10 and active_tb.beat_id > 1)

            # Fast path 1: Steady-state question_card (all entry animations finish by 0.52s)
            if vfx == "question_card" and local_t >= 0.55 and not in_crossfade:
                cache_key = (active_tb.beat_id, "qcard", progress_px)
                if cache_key == last_cache_key and last_frame_bytes is not None:
                    yield last_frame_bytes
                    continue
                if cache["settled_question_base"] is None:
                    q_base = static_info["base_final"].copy()
                    q_top = max(385, hud_bottom_y + 42) if choices else max(455, hud_bottom_y + 90)
                    self._draw_question_card(q_base, cache["layout"], choices=choices, local_t=1.0, top_y=q_top, compact=False)
                    cache["settled_question_base"] = q_base
                frame = cache["settled_question_base"].copy()
                self._draw_progress_bar(ImageDraw.Draw(frame), progress)
                frame_bytes = frame.tobytes()
                last_cache_key = cache_key
                last_frame_bytes = frame_bytes
                yield frame_bytes
                continue

            # Fast path 2: Steady-state editorial/CTA beat (all line reveals, stamp, and CTA settled)
            num_specs = len(cache["layout"]["specs"])
            reveal_effect = cache["layout"]["reveal_effect"]
            lines_settled_t = max(0.32 + num_specs * 0.08, 1.40 if reveal_effect in ("frosted_glass", "sticky_note") else 0.0)
            stage_settled_t = max(0.38 if sb.get("stamp_text") else 0.30, 1.40 if is_cta_beat else 0.30)

            if vfx not in ("countdown", "countdown_5s", "question_card") and local_t >= max(lines_settled_t, stage_settled_t) and not in_crossfade:
                scale = self._compute_camera_scale(cam_motion, beat_progress)
                scale_key = int(round(scale * 2000))
                cache_key = (active_tb.beat_id, "editorial", progress_px, scale_key)
                if cache_key == last_cache_key and last_frame_bytes is not None:
                    yield last_frame_bytes
                    continue

                center_y = 790 if is_cta_beat else 855
                if cache["settled_stage_base"] is None:
                    s_base = static_info["base_final"].copy()
                    if sb.get("stamp_text"):
                        stamp_y = max(388, hud_bottom_y + 34)
                        self._draw_editorial_stamp(s_base, sb["stamp_text"], local_t=1.0, y_base=stamp_y)
                    if is_cta_beat:
                        self._draw_like_save_cta(s_base, local_t=2.0, y_pos=1100)
                    cache["settled_stage_base"] = s_base

                if cache["settled_text_layer"] is None:
                    tl = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
                    self._draw_center_editorial_lines(tl, cache["layout"], center_y=center_y, local_t=max(local_t, lines_settled_t + 0.1))
                    cache["settled_text_layer"] = tl
                    cache["settled_text_bbox"] = tl.getbbox()

                frame = cache["settled_stage_base"].copy()
                self._draw_progress_bar(ImageDraw.Draw(frame), progress)
                self._paste_layer_with_camera_motion(
                    frame,
                    cache["settled_text_layer"],
                    scale=scale,
                    focus_y=center_y,
                    cached_bbox=cache["settled_text_bbox"],
                )
                frame_bytes = frame.tobytes()
                last_cache_key = cache_key
                last_frame_bytes = frame_bytes
                yield frame_bytes
                continue

            # Standard live animation frame using pre-rendered static beat base
            if local_t < 0.30 and static_info["wing_geom"] is not None:
                frame = static_info["base_early"].copy()
                draw = ImageDraw.Draw(frame)
                bx1, bw, mid_y, max_wing = static_info["wing_geom"]
                wing = int(max_wing * ease_out_cubic(min(1.0, local_t / 0.30)))
                if wing > 4:
                    draw.line([(bx1 - 20 - wing, mid_y), (bx1 - 20, mid_y)], fill=HAIRLINE, width=2)
                    draw.line([(bx1 + bw + 20, mid_y), (bx1 + bw + 20 + wing, mid_y)], fill=HAIRLINE, width=2)
            else:
                frame = static_info["base_final"].copy()
                draw = ImageDraw.Draw(frame)

            self._draw_progress_bar(draw, progress)

            if vfx in ("countdown", "countdown_5s"):
                steps = 5 if vfx == "countdown_5s" else 3
                self._draw_countdown_overlay(frame, cache["layout"], choices, local_t, beat_dur, steps=steps)
            elif vfx == "question_card":
                q_top = max(385, hud_bottom_y + 42) if choices else max(455, hud_bottom_y + 90)
                self._draw_question_card(frame, cache["layout"], choices=choices, local_t=local_t, top_y=q_top, compact=False)
            else:
                if sb.get("stamp_text"):
                    stamp_y = max(388, hud_bottom_y + 34)
                    self._draw_editorial_stamp(frame, sb["stamp_text"], local_t, y_base=stamp_y)

                center_y = 790 if is_cta_beat else 855
                text_layer = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
                self._draw_center_editorial_lines(text_layer, cache["layout"], center_y=center_y, local_t=local_t)
                scale = self._compute_camera_scale(cam_motion, beat_progress)
                self._paste_layer_with_camera_motion(frame, text_layer, scale=scale, focus_y=center_y)

                if is_cta_beat:
                    self._draw_like_save_cta(frame, local_t, y_pos=1100)

            # Smooth Paper Cross-Fade at Beat Entry (first 0.10s)
            if in_crossfade:
                fade_alpha = 0.25 * (1.0 - local_t / 0.10)
                frame = Image.blend(frame, self._paper_base, fade_alpha)

            frame_bytes = frame.tobytes()
            last_cache_key = None
            last_frame_bytes = frame_bytes
            yield frame_bytes
