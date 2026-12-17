"""1280x720 Modern High-CTR Thumbnail Generator for English Study Pomodoro Videos.

Studio-grade composition:
- Full-bleed vivid scenic photograph (right half kept open so the atmosphere sells the click)
- Smooth directional left-to-right gradient scrim (no heavy black borders or cartoon outlines)
- Ultra-bold Noto Sans JP Black (weight 900) with soft Gaussian drop shadow
- Strict 3-element hierarchy readable in 0.3s on mobile feeds
- Subtle floating circular timer ring on upper-right for instant "Pomodoro" recognition
- Bottom-right kept completely clear of YouTube's duration badge (e.g. '2:00:00')
"""

import logging
import os
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from src.pomodoro.planner import PomodoroPlan

logger = logging.getLogger(__name__)

THUMB_W = 1280
THUMB_H = 720


def _get_modern_sans(size: int, weight: int = 900) -> ImageFont.FreeTypeFont:
    """Load NotoSansJP variable font (Windows or Linux/Ubuntu) with bundled ShipporiMincho fallback."""
    from src.config import config

    candidates = [
        r"C:\Windows\Fonts\NotoSansJP-VF.ttf",
        r"C:\Windows\Fonts\YuGothB.ttc",
        r"C:\Windows\Fonts\BIZ-UDGothicB.ttc",
        r"C:\Windows\Fonts\meiryob.ttc",
        # Ubuntu / GitHub Actions Linux Noto CJK paths
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Black.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansJP-Bold.ttf",
        str(config.assets_dir / "fonts" / "ShipporiMincho-ExtraBold.ttf"),
        str(config.assets_dir / "fonts" / "ShipporiMincho-Bold.ttf"),
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                f = ImageFont.truetype(p, size=size)
                if "VF" in p:
                    try:
                        f.set_variation_by_axes([weight])
                    except Exception:
                        pass
                return f
            except Exception:
                continue
    return ImageFont.load_default()


def _fit_modern_sans(text: str, max_width: int, start_size: int, min_size: int = 32, weight: int = 900) -> ImageFont.FreeTypeFont:
    size = start_size
    while size >= min_size:
        f = _get_modern_sans(size=size, weight=weight)
        bb = f.getbbox(text)
        if (bb[2] - bb[0]) <= max_width:
            return f
        size -= 4
    return _get_modern_sans(size=min_size, weight=weight)


def _build_editorial_scrim(bg_path: Optional[Path], width: int, height: int) -> Image.Image:
    """Vivid full-bleed photo with smooth left-side cinematic shadow so the right side shines."""
    if bg_path and Path(bg_path).exists():
        raw = Image.open(bg_path).convert("RGB")
        photo = ImageOps.fit(raw, (width, height), method=Image.Resampling.LANCZOS, centering=(0.55, 0.5))
        photo = ImageEnhance.Contrast(photo).enhance(1.10)
        photo = ImageEnhance.Color(photo).enhance(1.14)
        base = photo.convert("RGBA")
    else:
        base = Image.new("RGBA", (width, height), (18, 20, 28, 255))

    # Build smooth 1D horizontal + vertical gradient via fast small-res resize
    gw, gh = 160, 90
    grad = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
    px = grad.load()
    for y in range(gh):
        vy = y / float(gh - 1)
        for x in range(gw):
            vx = x / float(gw - 1)
            # Strong smooth dark veil on left 55%, fading out cleanly toward the right
            left_veil = max(0.0, 1.0 - (vx / 0.78)) ** 1.35 * 215.0
            bottom_veil = max(0.0, (vy - 0.55) / 0.45) ** 1.6 * 125.0
            a = int(min(225, max(18, left_veil + bottom_veil * 0.65)))
            px[x, y] = (10, 12, 18, a)

    scrim = grad.resize((width, height), Image.Resampling.BILINEAR)
    return Image.alpha_composite(base, scrim)


def _draw_soft_shadow_text(
    canvas: Image.Image,
    pos: Tuple[int, int],
    text: str,
    font: ImageFont.FreeTypeFont,
    fill: Tuple[int, int, int, int],
    shadow_alpha: int = 175,
    shadow_blur: int = 12,
    shadow_offset: Tuple[int, int] = (0, 6),
) -> Image.Image:
    """Render clean modern typography with a soft cinematic Gaussian drop shadow (no harsh outline)."""
    x, y = pos
    sx, sy = shadow_offset
    shadow_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    sd.text((x + sx, y + sy), text, font=font, fill=(0, 0, 0, shadow_alpha))
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=shadow_blur))

    text_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    td = ImageDraw.Draw(text_layer)
    td.text((x, y), text, font=font, fill=fill)

    out = Image.alpha_composite(canvas, shadow_layer)
    return Image.alpha_composite(out, text_layer)


def _draw_floating_timer_badge(canvas: Image.Image, focus_sec: int, gold: Tuple[int, int, int]) -> Image.Image:
    """Draw a sleek translucent circular Pomodoro timer cue on the upper-right open area."""
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    cx, cy, r = 1072, 198, 128
    # Soft frosted dark disc
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(12, 14, 22, 145))
    # Subtle track ring
    d.arc([cx - r + 14, cy - r + 14, cx + r - 14, cy + r - 14], start=0, end=360, fill=(255, 255, 255, 65), width=10)
    # Gold 75% active arc
    d.arc([cx - r + 14, cy - r + 14, cx + r - 14, cy + r - 14], start=-90, end=180, fill=(*gold, 245), width=12)

    t_txt = f"{focus_sec // 60}:00" if focus_sec >= 60 else f"0:{focus_sec:02d}"
    f_t = _get_modern_sans(size=60, weight=800)
    tb = f_t.getbbox(t_txt)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    d.text((cx - tw // 2 - tb[0], cy - th // 2 - 12 - tb[1]), t_txt, font=f_t, fill=(255, 255, 255, 255))

    f_sub = _get_modern_sans(size=20, weight=700)
    sub = "FOCUS"
    sb = f_sub.getbbox(sub)
    d.text((cx - (sb[2] - sb[0]) // 2 - sb[0], cy + 34 - sb[1]), sub, font=f_sub, fill=(*gold, 240))

    return Image.alpha_composite(canvas, layer)


class PomodoroThumbnailGenerator:
    """Renders 1280x720 clean, modern, high-CTR YouTube Pomodoro thumbnails."""

    def __init__(self, width: int = THUMB_W, height: int = THUMB_H):
        self.width = width
        self.height = height

    def generate(
        self,
        plan: PomodoroPlan,
        output_path: Path,
        bg_path: Optional[Path] = None,
    ) -> Path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        canvas = _build_editorial_scrim(bg_path, self.width, self.height)

        gold = (245, 200, 105)
        white = (255, 255, 255, 255)
        soft_white = (232, 234, 240, 245)
        ink = (16, 18, 24, 255)

        # Right-side sleek circular Pomodoro cue
        canvas = _draw_floating_timer_badge(canvas, plan.focus_sec, gold)

        # --- ELEMENT 1: Clean Top-Left Cycle Pill ---
        f_min = plan.focus_sec // 60 if plan.focus_sec >= 60 else plan.focus_sec
        b_min = plan.break_sec // 60 if plan.break_sec >= 60 else plan.break_sec
        unit_ja = "分" if plan.focus_sec >= 60 else "秒"
        pill_txt = f"{f_min}{unit_ja}集中 / {b_min}{unit_ja}休憩"

        pill_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        pd = ImageDraw.Draw(pill_layer)
        f_pill = _get_modern_sans(size=38, weight=800)
        pb = f_pill.getbbox(pill_txt)
        pw, ph = (pb[2] - pb[0]) + 44, (pb[3] - pb[1]) + 22
        pd.rounded_rectangle([64, 58, 64 + pw, 58 + ph], radius=12, fill=(*gold, 250))
        pd.text((64 + 22 - pb[0], 58 + 11 - pb[1]), pill_txt, font=f_pill, fill=ink)

        # Minimal subtle sub-tag next to pill
        f_tag = _get_modern_sans(size=32, weight=700)
        tag_txt = "休憩に英語格言"
        pd.text((64 + pw + 24, 68), tag_txt, font=f_tag, fill=soft_white)
        canvas = Image.alpha_composite(canvas, pill_layer)

        # --- ELEMENT 2: Giant Unmissable Hero Duration + Short Title ---
        total_min = max(1, round(plan.total_duration_sec / 60))
        if total_min >= 60:
            hrs = total_min / 60.0
            hero_num = f"{int(hrs)}時間" if abs(hrs - round(hrs)) < 0.08 else f"{hrs:.1f}時間"
        else:
            hero_num = f"{total_min}分"

        f_hero = _get_modern_sans(size=208, weight=900)
        hb = f_hero.getbbox(hero_num)
        canvas = _draw_soft_shadow_text(
            canvas,
            (58 - hb[0], 154 - hb[1]),
            hero_num,
            f_hero,
            fill=white,
            shadow_alpha=190,
            shadow_blur=16,
            shadow_offset=(0, 8),
        )

        # Crisp gold accent bar + bold Japanese main hook directly below hero
        accent_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        ad = ImageDraw.Draw(accent_layer)
        ad.rounded_rectangle([64, 396, 76, 514], radius=6, fill=(*gold, 255))
        canvas = Image.alpha_composite(canvas, accent_layer)

        line1 = "英語勉強ポモドーロ"
        f_l1 = _fit_modern_sans(line1, max_width=820, start_size=72, min_size=52, weight=900)
        l1b = f_l1.getbbox(line1)
        canvas = _draw_soft_shadow_text(
            canvas,
            (96 - l1b[0], 392 - l1b[1]),
            line1,
            f_l1,
            fill=white,
            shadow_alpha=185,
            shadow_blur=12,
        )

        line2 = "英単語 ながら暗記 BGM"
        f_l2 = _fit_modern_sans(line2, max_width=820, start_size=46, min_size=34, weight=700)
        l2b = f_l2.getbbox(line2)
        canvas = _draw_soft_shadow_text(
            canvas,
            (98 - l2b[0], 474 - l2b[1]),
            line2,
            f_l2,
            fill=(*gold, 255),
            shadow_alpha=175,
            shadow_blur=10,
        )

        # --- ELEMENT 3: Clean Bottom-Left Vocab Range Pill (kept clear of bottom-right timestamp) ---
        if plan.vocab_range[1] > 0:
            vocab_txt = f"{plan.vocab_label}  No.{plan.vocab_range[0]}〜{plan.vocab_range[1]}"
        else:
            vocab_txt = "厳選英単語 ながら暗記"

        bot_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        bd = ImageDraw.Draw(bot_layer)
        f_vb = _fit_modern_sans(vocab_txt, max_width=820, start_size=42, min_size=30, weight=800)
        vb = f_vb.getbbox(vocab_txt)
        vw, vh = (vb[2] - vb[0]) + 48, (vb[3] - vb[1]) + 26
        by1 = self.height - 56 - vh
        bd.rounded_rectangle([64, by1, 64 + vw, by1 + vh], radius=12, fill=(255, 255, 255, 238))
        bd.text((64 + 24 - vb[0], by1 + 13 - vb[1]), vocab_txt, font=f_vb, fill=ink)
        canvas = Image.alpha_composite(canvas, bot_layer)

        canvas.convert("RGB").save(str(output_path), format="PNG")
        logger.info("Generated modern v3 1280x720 Pomodoro thumbnail: %s", output_path)
        return output_path
