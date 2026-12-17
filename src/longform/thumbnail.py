"""16:9 (1280x720) Monochrome Magazine Cover Thumbnail Generator for Long-Form YouTube Videos."""

import logging
import random
from pathlib import Path
from typing import Any, Dict

from PIL import Image, ImageDraw

from src.hook_templates import get_level_meta
from src.visuals.background import get_font
from src.visuals.kinetic_animator import (
    HAIRLINE,
    INK_BLACK,
    INK_MUTED,
    INK_SOFT,
    PAPER_BG,
    fit_font,
    wrap_text_to_pixel_width,
)

logger = logging.getLogger(__name__)

THUMB_W = 1280
THUMB_H = 720


class LongformThumbnailGenerator:
    """Renders high-CTR 1280x720 Monochrome Magazine thumbnails for standard YouTube videos."""

    def __init__(self, width: int = THUMB_W, height: int = THUMB_H):
        self.width = width
        self.height = height

    def _make_paper_canvas(self) -> Image.Image:
        tile_sz = 160
        tile = Image.new("RGB", (tile_sz, tile_sz), PAPER_BG)
        px = tile.load()
        rng = random.Random(2026)
        r0, g0, b0 = PAPER_BG
        for y in range(tile_sz):
            for x in range(tile_sz):
                d = rng.randint(-5, 5)
                px[x, y] = (
                    max(0, min(255, r0 + d)),
                    max(0, min(255, g0 + d)),
                    max(0, min(255, b0 + d)),
                )
        canvas = Image.new("RGB", (self.width, self.height), PAPER_BG)
        for ty in range(0, self.height, tile_sz):
            for tx in range(0, self.width, tile_sz):
                canvas.paste(tile, (tx, ty))
        return canvas

    def generate(self, script: Dict[str, Any], output_path: Path) -> Path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        img = self._make_paper_canvas()
        draw = ImageDraw.Draw(img)

        level_meta = get_level_meta(script.get("level", "high"))
        mode = script.get("mode", "compilation")

        # 1. Double Editorial Cover Border
        draw.rectangle([26, 26, self.width - 26, self.height - 26], outline=INK_BLACK, width=4)
        draw.rectangle([38, 38, self.width - 38, self.height - 38], outline=HAIRLINE, width=2)

        # 2. Top Header: Masthead (left) + Level/Mode Pill (right)
        f_mast = get_font("en", size=30, bold=True)
        draw.text((70, 58), "ENGLISH EDITORIAL", font=f_mast, fill=INK_BLACK)

        if mode == "compilation":
            q_count = script.get("problem_count") or len(script.get("problems") or [])
            pill_txt = f"{level_meta['short_label']}  /  全{q_count}問"
        else:
            pill_txt = f"{level_meta['short_label']}  /  完全解説講義"

        f_pill = get_font("ja", size=28, bold=True)
        pb = f_pill.getbbox(pill_txt)
        pw, ph = (pb[2] - pb[0]) + 48, (pb[3] - pb[1]) + 22
        px1 = self.width - 70 - pw
        py1 = 52
        draw.rounded_rectangle([px1, py1, px1 + pw, py1 + ph], radius=ph // 2, fill=INK_BLACK)
        draw.text((px1 + 24 - pb[0], py1 + int((ph - (pb[3] - pb[1])) / 2) - pb[1]), pill_txt, font=f_pill, fill=PAPER_BG)

        draw.line([(66, 118), (self.width - 66, 118)], fill=INK_BLACK, width=3)

        # 3. Bold Main Headline (Center-Top)
        headline = (script.get("thumbnail_headline") or script.get("title") or "英文解釈 徹底講義").strip()
        f_hl = fit_font(headline, "ja", max_width=self.width - 170, start_size=84, min_size=46, bold=True)
        hl_lines = wrap_text_to_pixel_width(headline, f_hl, max_width=self.width - 170, max_lines=2)

        cy = 158
        for idx, ln in enumerate(hl_lines):
            hb = f_hl.getbbox(ln)
            htw, hth = hb[2] - hb[0], hb[3] - hb[1]
            hx = int((self.width - htw) / 2)
            if idx == len(hl_lines) - 1:
                draw.rectangle([hx - 24, cy - 12, hx + htw + 24, cy + hth + 16], fill=INK_BLACK)
                draw.text((hx - hb[0], cy - hb[1]), ln, font=f_hl, fill=PAPER_BG)
            else:
                draw.text((hx - hb[0], cy - hb[1]), ln, font=f_hl, fill=INK_BLACK)
            cy += hth + 40

        # 4. Subtitle
        sub = (script.get("thumbnail_sub") or script.get("subtitle") or "").strip()
        if sub:
            f_sub = fit_font(sub, "ja", max_width=self.width - 200, start_size=36, min_size=24, bold=True)
            sb = f_sub.getbbox(sub)
            draw.text((int((self.width - (sb[2] - sb[0])) / 2 - sb[0]), cy + 12 - sb[1]), sub, font=f_sub, fill=INK_SOFT)
            cy += 68

        # 5. Bottom Teaser White Card (English sample or lecture scope)
        sample_en = (script.get("thumbnail_sample_en") or "").strip()
        if not sample_en and script.get("problems"):
            sample_en = script["problems"][0].get("sentence", "")
        if not sample_en:
            # Find first example sentence in lecture sections
            for sec in script.get("sections") or []:
                for sl in sec.get("slides") or []:
                    if sl.get("sentence"):
                        sample_en = sl["sentence"]
                        break
                if sample_en:
                    break

        if sample_en:
            card_y1 = max(cy + 14, 468)
            card_y2 = self.height - 62
            draw.rounded_rectangle([94, card_y1 + 8, self.width - 82, card_y2 + 8], radius=16, fill=(210, 204, 192))
            draw.rounded_rectangle([86, card_y1, self.width - 90, card_y2], radius=16, fill=(255, 255, 255), outline=INK_BLACK, width=3)

            clean_en = sample_en.replace("(　)", "(   )")
            f_en = fit_font(clean_en, "en", max_width=self.width - 260, start_size=38, min_size=24, bold=True)
            en_lines = wrap_text_to_pixel_width(clean_en, f_en, max_width=self.width - 260, max_lines=2)
            ey = card_y1 + int(((card_y2 - card_y1) - len(en_lines) * 48) / 2)
            for ln in en_lines:
                eb = f_en.getbbox(ln)
                draw.text((int((self.width - (eb[2] - eb[0])) / 2 - eb[0]), ey - eb[1]), ln, font=f_en, fill=INK_BLACK)
                ey += 48
        else:
            f_foot = get_font("en_italic", size=28, bold=False)
            foot = "Deep-Dive Reading & Grammar Lecture"
            fb = f_foot.getbbox(foot)
            draw.text((int((self.width - (fb[2] - fb[0])) / 2 - fb[0]), self.height - 102 - fb[1]), foot, font=f_foot, fill=INK_MUTED)

        img.save(str(output_path), format="PNG")
        logger.info("Generated 16:9 longform thumbnail: %s", output_path)
        return output_path
