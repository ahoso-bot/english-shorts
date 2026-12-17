"""Background and graphic primitives generator for YouTube Shorts (1080x1920)."""

import functools
import os
from pathlib import Path
from typing import Tuple, Optional
from PIL import Image, ImageDraw, ImageFont

from src.config import config

WIDTH = 1080
HEIGHT = 1920


@functools.lru_cache(maxsize=256)
def get_font(font_type: str = "ja", size: int = 40, bold: bool = False) -> ImageFont.FreeTypeFont:
    """Retrieve editorial font from assets/fonts first, with Windows fallback."""
    fonts_dir = config.assets_dir / "fonts"
    font_paths = {
        ("ja", True): [
            str(fonts_dir / "ShipporiMincho-ExtraBold.ttf"),
            str(fonts_dir / "ShipporiMincho-Bold.ttf"),
            r"C:\Windows\Fonts\yumindb.ttf",
            r"C:\Windows\Fonts\meiryob.ttc",
            r"C:\Windows\Fonts\YuGothB.ttc",
        ],
        ("ja", False): [
            str(fonts_dir / "ShipporiMincho-Medium.ttf"),
            str(fonts_dir / "ShipporiMincho-Regular.ttf"),
            r"C:\Windows\Fonts\yumin.ttf",
            r"C:\Windows\Fonts\meiryo.ttc",
            r"C:\Windows\Fonts\YuGothM.ttc",
        ],
        ("en", True): [
            str(fonts_dir / "PlayfairDisplay-VariableFont_wght.ttf"),
            r"C:\Windows\Fonts\georgiab.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\segoeuib.ttf",
        ],
        ("en", False): [
            str(fonts_dir / "PlayfairDisplay-VariableFont_wght.ttf"),
            r"C:\Windows\Fonts\georgia.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\segoeui.ttf",
        ],
        ("en_italic", True): [
            str(fonts_dir / "PlayfairDisplay-Italic-VariableFont_wght.ttf"),
            r"C:\Windows\Fonts\georgiaz.ttf",
            r"C:\Windows\Fonts\georgiai.ttf",
        ],
        ("en_italic", False): [
            str(fonts_dir / "PlayfairDisplay-Italic-VariableFont_wght.ttf"),
            r"C:\Windows\Fonts\georgiai.ttf",
            r"C:\Windows\Fonts\georgia.ttf",
        ],
    }

    candidates = font_paths.get((font_type, bold), font_paths[("ja", False)])
    for p in candidates:
        if os.path.exists(p):
            try:
                font = ImageFont.truetype(p, size=size)
                # Apply variable font weight axis if supported (e.g. PlayfairDisplay-VariableFont)
                if "VariableFont" in p:
                    try:
                        font.set_variation_by_axes([750 if bold else 500])
                    except Exception:
                        pass
                return font
            except Exception:
                continue

    # Fallback to default
    try:
        return ImageFont.load_default()
    except Exception:
        return ImageFont.load_default()


def create_gradient_background(
    width: int = WIDTH,
    height: int = HEIGHT,
    top_color: Tuple[int, int, int] = (10, 16, 34),     # #0a1022 dark navy
    bottom_color: Tuple[int, int, int] = (18, 30, 60),  # #121e3c deep blue
) -> Image.Image:
    """Create a high-resolution vertical gradient background."""
    base = Image.new("RGBA", (width, height), top_color)
    draw = ImageDraw.Draw(base)

    r1, g1, b1 = top_color
    r2, g2, b2 = bottom_color

    for y in range(height):
        factor = y / height
        r = int(r1 + (r2 - r1) * factor)
        g = int(g1 + (g2 - g1) * factor)
        b = int(b1 + (b2 - b1) * factor)
        draw.line([(0, y), (width, y)], fill=(r, g, b, 255))

    # Add subtle geometric ambient light circle at top
    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)
    overlay_draw.ellipse(
        [width // 2 - 400, -200, width // 2 + 400, 600],
        fill=(0, 191, 255, 18),  # subtle cyan glow
    )
    combined = Image.alpha_composite(base, overlay)
    return combined


def draw_rounded_card(
    draw: ImageDraw.ImageDraw,
    xy: Tuple[int, int, int, int],
    radius: int = 24,
    fill: Tuple[int, int, int, int] = (22, 32, 58, 230),
    outline: Optional[Tuple[int, int, int, int]] = (44, 62, 107, 255),
    width: int = 2,
):
    """Draw a modern rounded card with outline."""
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def draw_badge(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    bg_color: Tuple[int, int, int] = (0, 191, 255),
    text_color: Tuple[int, int, int] = (10, 16, 34),
    pad_x: int = 20,
    pad_y: int = 10,
) -> int:
    """Draw a pill-shaped badge and return badge total width."""
    bbox = font.getbbox(text)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]

    bw = tw + pad_x * 2
    bh = th + pad_y * 2
    radius = bh // 2

    draw.rounded_rectangle([x, y, x + bw, y + bh], radius=radius, fill=bg_color)
    draw.text((x + pad_x, y + pad_y - bbox[1]), text, font=font, fill=text_color)
    return bw
