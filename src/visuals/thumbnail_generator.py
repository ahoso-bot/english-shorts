"""Zero-token Monochrome Magazine Cover Thumbnail Generator (1080x1920 PNG).

Generates an editorial cover thumbnail for YouTube Studio, TikTok, and Instagram Reels
matching the exact Paper Monochrome aesthetic (Playfair Display + Shippori Mincho).
"""

import logging
import random
import textwrap
from pathlib import Path
from typing import Any, Dict

from PIL import Image, ImageDraw

from src.hook_templates import get_level_meta
from src.visuals.background import WIDTH, HEIGHT, get_font
from src.visuals.kinetic_animator import (
    PAPER_BG,
    PAPER_CARD,
    INK_BLACK,
    INK_SOFT,
    INK_MUTED,
    HAIRLINE,
    fit_font,
    is_ascii_text,
)

logger = logging.getLogger(__name__)


class ThumbnailGenerator:
    """Renders high-CTR monochrome magazine cover thumbnails (1080x1920)."""

    def __init__(self, width: int = WIDTH, height: int = HEIGHT):
        self.width = width
        self.height = height

    def _make_paper_canvas(self) -> Image.Image:
        tile_sz = 180
        tile = Image.new("RGB", (tile_sz, tile_sz), PAPER_BG)
        px = tile.load()
        rng = random.Random(2026)
        r0, g0, b0 = PAPER_BG
        for y in range(tile_sz):
            for x in range(tile_sz):
                d = rng.randint(-5, 5)
                px[x, y] = (max(0, min(255, r0 + d)), max(0, min(255, g0 + d)), max(0, min(255, b0 + d)))

        canvas = Image.new("RGB", (self.width, self.height), PAPER_BG)
        for ty in range(0, self.height, tile_sz):
            for tx in range(0, self.width, tile_sz):
                canvas.paste(tile, (tx, ty))
        return canvas

    def generate(self, script: Dict[str, Any], output_path: Path) -> Path:
        """Render and save a crisp magazine-cover thumbnail PNG."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        img = self._make_paper_canvas()
        draw = ImageDraw.Draw(img)

        level = script.get("level", "high")
        q_format = script.get("question_format", "translation")
        level_meta = get_level_meta(level)
        sentence = script.get("sentence", "").strip()
        beats = script.get("beats") or []
        hook_beat = beats[0] if beats else {}

        # 1. Outer Double Magazine Cover Frame
        draw.rectangle([42, 42, self.width - 42, self.height - 42], outline=INK_BLACK, width=4)
        draw.rectangle([54, 54, self.width - 54, self.height - 54], outline=HAIRLINE, width=2)

        # 2. Magazine Masthead (Top Cover Title)
        f_mast = get_font("en", size=54, bold=True)
        mast = "ENGLISH EDITORIAL"
        mb = f_mast.getbbox(mast)
        draw.text((int((self.width - (mb[2] - mb[0])) / 2 - mb[0]), 98 - mb[1]), mast, font=f_mast, fill=INK_BLACK)

        f_sub_m = get_font("en_italic", size=28, bold=False)
        sub_m = "Daily 30-Second Reading & Grammar"
        smb = f_sub_m.getbbox(sub_m)
        draw.text((int((self.width - (smb[2] - smb[0])) / 2 - smb[0]), 172 - smb[1]), sub_m, font=f_sub_m, fill=INK_MUTED)
        draw.line([(86, 224), (self.width - 86, 224)], fill=INK_BLACK, width=3)

        # 3. Bold Level & Format Pill Tag
        stamp = hook_beat.get("stamp_text") or ("4択クイズ" if q_format == "fill_in_blank" else "英文解釈")
        tag_str = f"{level_meta['short_label']}  /  {stamp}"
        f_tag = fit_font(tag_str, "ja", max_width=820, start_size=44, min_size=28, bold=True)
        tb = f_tag.getbbox(tag_str)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        pw, ph = tw + 80, th + 38
        px1 = int((self.width - pw) / 2)
        py1 = 278
        draw.rounded_rectangle([px1, py1, px1 + pw, py1 + ph], radius=ph // 2, fill=INK_BLACK)
        draw.text((int((self.width - tw) / 2 - tb[0]), int(py1 + (ph - th) / 2 - tb[1])), tag_str, font=f_tag, fill=(255, 255, 255))

        # 4. Giant Hook Headline (High-CTR center-top block)
        hook_lines = hook_beat.get("main_lines") or [["5秒で解ける？", "white"], [level_meta["short_label"], "yellow"]]
        curr_y = 435
        for line_txt, style in hook_lines[:2]:
            f_h = fit_font(line_txt, "ja", max_width=860, start_size=104, min_size=52, bold=True)
            hb = f_h.getbbox(line_txt)
            htw, hth = hb[2] - hb[0], hb[3] - hb[1]
            hx = int((self.width - htw) / 2)
            if style == "yellow":
                draw.rectangle([hx - 28, curr_y - 16, hx + htw + 28, curr_y + hth + 18], fill=INK_BLACK)
                draw.text((hx - hb[0], curr_y - hb[1]), line_txt, font=f_h, fill=PAPER_BG)
            else:
                draw.text((hx - hb[0], curr_y - hb[1]), line_txt, font=f_h, fill=INK_BLACK)
            curr_y += hth + 56

        # 5. Pure-White Problem Preview Card (instantly shows the full English challenge cleanly!)
        card_x1, card_x2 = 90, self.width - 90
        card_y1 = max(790, curr_y + 34)
        clean_en = sentence.replace("(　)", "(   )")
        if len(clean_en) > 95:
            wrapped_en = textwrap.wrap(clean_en, width=34)[:6]
            f_en = get_font("en", size=38, bold=True)
            en_line_h = 52
        else:
            wrapped_en = textwrap.wrap(clean_en, width=28)[:4]
            f_en = get_font("en", size=50 if len(wrapped_en) <= 3 else 42, bold=True)
            en_line_h = 68 if len(wrapped_en) <= 3 else 56
        card_h = 92 + len(wrapped_en) * en_line_h
        card_y2 = min(1360, card_y1 + card_h)

        # Offset drop shadow + white card
        draw.rounded_rectangle([card_x1 + 10, card_y1 + 12, card_x2 + 10, card_y2 + 12], radius=22, fill=(210, 204, 192))
        draw.rounded_rectangle([card_x1, card_y1, card_x2, card_y2], radius=22, fill=(255, 255, 255), outline=INK_BLACK, width=4)

        ey = card_y1 + 48
        for wline in wrapped_en:
            eb = f_en.getbbox(wline)
            etw = eb[2] - eb[0]
            draw.text((int((self.width - etw) / 2 - eb[0]), ey - eb[1]), wline, font=f_en, fill=INK_BLACK)
            ey += en_line_h

        # Optional 4-choice teaser pills right below card
        choices = script.get("choices") or []
        if choices:
            cy_row = card_y2 + 34
            f_ch = get_font("en", size=34, bold=True)
            row_txt = "   /   ".join(choices[:4])
            f_ch = fit_font(row_txt, "en", max_width=860, start_size=34, min_size=24, bold=True)
            cb = f_ch.getbbox(row_txt)
            draw.text((int((self.width - (cb[2] - cb[0])) / 2 - cb[0]), cy_row - cb[1]), row_txt, font=f_ch, fill=INK_SOFT)

        # 6. Bottom Cover Footer Strip (safely above Shorts bottom controls)
        foot_y = 1480
        draw.line([(90, foot_y), (self.width - 90, foot_y)], fill=HAIRLINE, width=2)
        f_foot = get_font("ja", size=34, bold=True)
        foot_str = "制限時間 5秒  —  解説は動画へ"
        fb = f_foot.getbbox(foot_str)
        draw.text((int((self.width - (fb[2] - fb[0])) / 2 - fb[0]), foot_y + 26 - fb[1]), foot_str, font=f_foot, fill=INK_BLACK)

        img.save(str(output_path), format="PNG")
        logger.info("Generated monochrome magazine thumbnail: %s", output_path)
        return output_path
