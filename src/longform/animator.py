"""16:9 (1920x1080) 30fps Monochrome Magazine Editorial Animator for Long-Form Videos.

Matches the exact Paper Monochrome aesthetic of the Shorts channel
(warm off-white paper #F4F2EC, deep charcoal ink #141414, Playfair Display + Shippori Mincho)
adapted for widescreen 16:9 reading comfort and fast long-form rendering via smart frame caching.
"""

import logging
import math
import random
from typing import Any, Dict, Generator, List, Optional, Tuple
from PIL import Image, ImageDraw, ImageFilter

from src.visuals.background import get_font
from src.visuals.kinetic_animator import (
    HAIRLINE,
    INK_BLACK,
    INK_MUTED,
    INK_SOFT,
    PAPER_BG,
    PAPER_CARD,
    ease_out_cubic,
    fit_font,
    is_ascii_text,
    text_pixel_width,
    wrap_text_to_pixel_width,
)

logger = logging.getLogger(__name__)

LF_WIDTH = 1920
LF_HEIGHT = 1080


class LongformAnimator:
    """Generates 1920x1080 30fps RGB24 frames for 16:9 Monochrome Magazine videos."""

    def __init__(self, width: int = LF_WIDTH, height: int = LF_HEIGHT, fps: int = 30):
        self.width = width
        self.height = height
        self.fps = fps
        self._paper_base = self._build_paper_canvas()

    def _build_paper_canvas(self) -> Image.Image:
        tile_sz = 200
        tile = Image.new("RGB", (tile_sz, tile_sz), PAPER_BG)
        px = tile.load()
        rng = random.Random(2026)
        r0, g0, b0 = PAPER_BG
        for y in range(tile_sz):
            for x in range(tile_sz):
                d = rng.randint(-4, 4)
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

    def _draw_chrome(
        self,
        draw: ImageDraw.ImageDraw,
        video_title: str,
        progress_label: str,
        progress_px: int,
    ):
        """Draw consistent 16:9 magazine header bar and subtle top progress indicator."""
        # Top masthead bar
        f_mast = get_font("en", size=28, bold=True)
        draw.text((64, 24), "ENGLISH EDITORIAL", font=f_mast, fill=INK_BLACK)

        # Short video title in center-left
        if video_title:
            short_title = video_title if len(video_title) <= 34 else video_title[:33] + "…"
            f_vt = get_font("ja", size=24, bold=False)
            vt_bb = f_vt.getbbox(short_title)
            vtw = vt_bb[2] - vt_bb[0]
            draw.text((int((self.width - vtw) / 2 - vt_bb[0]), 28 - vt_bb[1]), short_title, font=f_vt, fill=INK_MUTED)

        # Progress badge on top-right
        if progress_label:
            f_pr = get_font("en", size=22, bold=True)
            pb = f_pr.getbbox(progress_label)
            pw = (pb[2] - pb[0]) + 34
            ph = 38
            px1 = self.width - 64 - pw
            py1 = 22
            draw.rounded_rectangle([px1, py1, px1 + pw, py1 + ph], radius=ph // 2, fill=INK_BLACK)
            draw.text(
                (px1 + 17 - pb[0], py1 + int((ph - (pb[3] - pb[1])) / 2) - pb[1]),
                progress_label,
                font=f_pr,
                fill=PAPER_BG,
            )

        # Hairline divider + progress fill
        draw.line([(0, 80), (self.width, 80)], fill=HAIRLINE, width=2)
        if progress_px > 0:
            draw.rectangle([0, 78, min(self.width, progress_px), 83], fill=INK_BLACK)

    def _draw_subtitle_strip(self, draw: ImageDraw.ImageDraw, text: Optional[str]):
        """Draw clean editorial subtitle bar at bottom safe zone."""
        if not text or not text.strip():
            return
        clean = " ".join(text.strip().split())
        font_type = "en" if is_ascii_text(clean) else "ja"
        max_sub_w = self.width - 260
        sub_sz = 34
        font = get_font(font_type, size=sub_sz, bold=True)
        lines = wrap_text_to_pixel_width(clean, font, max_width=max_sub_w, max_lines=2)
        while sub_sz > 22 and lines and any(text_pixel_width(ln, font) > max_sub_w for ln in lines):
            sub_sz -= 2
            font = get_font(font_type, size=sub_sz, bold=True)
            lines = wrap_text_to_pixel_width(clean, font, max_width=max_sub_w, max_lines=2)
        if not lines:
            return

        line_h = int(sub_sz * 1.35)
        box_h = 26 + len(lines) * line_h
        box_y2 = self.height - 28
        box_y1 = box_y2 - box_h
        box_x1 = 100
        box_x2 = self.width - 100

        draw.rounded_rectangle([box_x1, box_y1, box_x2, box_y2], radius=14, fill=(255, 255, 255), outline=HAIRLINE, width=2)

        curr_y = box_y1 + 14
        for ln in lines:
            bb = font.getbbox(ln)
            tw = bb[2] - bb[0]
            draw.text((int((self.width - tw) / 2 - bb[0]), curr_y - bb[1]), ln, font=font, fill=INK_BLACK)
            curr_y += line_h

    def _draw_pill(
        self,
        draw: ImageDraw.ImageDraw,
        x: int,
        y: int,
        text: str,
        font_type: str = "en",
        font_size: int = 24,
        inverted: bool = True,
        center_x: Optional[int] = None,
    ) -> Tuple[int, int]:
        font = get_font(font_type, size=font_size, bold=True)
        bb = font.getbbox(text)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        pw, ph = tw + 44, th + 20
        if center_x is not None:
            x = int(center_x - pw / 2)
        bg = INK_BLACK if inverted else PAPER_CARD
        fg = PAPER_BG if inverted else INK_BLACK
        outline = None if inverted else INK_BLACK
        draw.rounded_rectangle([x, y, x + pw, y + ph], radius=ph // 2, fill=bg, outline=outline, width=2 if outline else 0)
        draw.text((x + 22 - bb[0], y + int((ph - th) / 2) - bb[1]), text, font=font, fill=fg)
        return pw, ph

    def _draw_card(
        self,
        draw: ImageDraw.ImageDraw,
        xy: Tuple[int, int, int, int],
        fill: Tuple[int, int, int] = (255, 255, 255),
        outline: Tuple[int, int, int] = INK_BLACK,
        border_w: int = 3,
        shadow: bool = True,
        radius: int = 20,
    ):
        x1, y1, x2, y2 = xy
        if shadow:
            draw.rounded_rectangle([x1 + 8, y1 + 10, x2 + 8, y2 + 10], radius=radius, fill=(214, 209, 198))
        draw.rounded_rectangle([x1, y1, x2, y2], radius=radius, fill=fill, outline=outline, width=border_w)

    def _apply_frosted_reveal(
        self,
        img: Image.Image,
        region: Tuple[int, int, int, int],
        local_t: float,
        reveal_duration: float = 0.70,
    ):
        """Apply frosted-glass Gaussian unblur animation to a rectangular region."""
        if local_t >= reveal_duration:
            return
        progress = ease_out_cubic(local_t / max(0.01, reveal_duration))
        blur_radius = max(0.0, 14.0 * (1.0 - progress))
        if blur_radius < 0.6:
            return
        x1, y1, x2, y2 = region
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(self.width, x2), min(self.height, y2)
        if x2 <= x1 + 4 or y2 <= y1 + 4:
            return
        crop = img.crop((x1, y1, x2, y2)).filter(ImageFilter.GaussianBlur(radius=blur_radius))
        img.paste(crop, (x1, y1))

    # ------------------------------------------------------------------
    # Slide Layout Renderers
    # ------------------------------------------------------------------

    def _render_title_cover(self, img: Image.Image, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        # Editorial double cover frame
        draw.rectangle([52, 108, self.width - 52, self.height - 140], outline=INK_BLACK, width=4)
        draw.rectangle([66, 122, self.width - 66, self.height - 154], outline=HAIRLINE, width=2)

        badge = beat.get("badge_text", "ENGLISH LECTURE")
        self._draw_pill(draw, 0, 185, badge, font_type="ja", font_size=30, inverted=True, center_x=self.width // 2)

        title = beat.get("title_text", "英文解釈 徹底講義")
        f_title = fit_font(title, "ja", max_width=1580, start_size=88, min_size=48, bold=True)
        t_lines = wrap_text_to_pixel_width(title, f_title, max_width=1580, max_lines=2)
        cy = 310
        for ln in t_lines:
            bb = f_title.getbbox(ln)
            tw = bb[2] - bb[0]
            draw.text((int((self.width - tw) / 2 - bb[0]), cy - bb[1]), ln, font=f_title, fill=INK_BLACK)
            cy += (bb[3] - bb[1]) + 34

        draw.line([(self.width // 2 - 220, cy + 16), (self.width // 2 + 220, cy + 16)], fill=INK_BLACK, width=3)

        subtitle = beat.get("subtitle_text", "")
        if subtitle:
            f_sub = fit_font(subtitle, "ja", max_width=1480, start_size=40, min_size=26, bold=False)
            sb = f_sub.getbbox(subtitle)
            draw.text((int((self.width - (sb[2] - sb[0])) / 2 - sb[0]), cy + 54 - sb[1]), subtitle, font=f_sub, fill=INK_SOFT)

        meta = beat.get("meta_line", "MONOCHROME ENGLISH LECTURE")
        f_meta = get_font("en_italic", size=28, bold=False)
        mb = f_meta.getbbox(meta)
        draw.text((int((self.width - (mb[2] - mb[0])) / 2 - mb[0]), self.height - 210 - mb[1]), meta, font=f_meta, fill=INK_MUTED)

    def _render_chapter_card(self, img: Image.Image, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        # Bold dark charcoal centerpiece card on paper canvas
        cx1, cy1, cx2, cy2 = 180, 210, self.width - 180, self.height - 220
        self._draw_card(draw, (cx1, cy1, cx2, cy2), fill=INK_BLACK, outline=INK_BLACK, border_w=4, shadow=True, radius=24)

        ch_num = beat.get("chapter_num", "CHAPTER 01")
        f_num = get_font("en", size=34, bold=True)
        nb = f_num.getbbox(ch_num)
        draw.text((int((self.width - (nb[2] - nb[0])) / 2 - nb[0]), cy1 + 100 - nb[1]), ch_num, font=f_num, fill=(195, 190, 180))

        draw.line([(self.width // 2 - 140, cy1 + 164), (self.width // 2 + 140, cy1 + 164)], fill=(120, 116, 108), width=2)

        title = beat.get("title_text", "")
        f_t = fit_font(title, "ja", max_width=1360, start_size=78, min_size=44, bold=True)
        t_lines = wrap_text_to_pixel_width(title, f_t, max_width=1360, max_lines=2)
        ty = cy1 + 225
        for ln in t_lines:
            bb = f_t.getbbox(ln)
            draw.text((int((self.width - (bb[2] - bb[0])) / 2 - bb[0]), ty - bb[1]), ln, font=f_t, fill=PAPER_BG)
            ty += (bb[3] - bb[1]) + 28

        sub = beat.get("subtitle_text", "")
        if sub:
            f_s = fit_font(sub, "ja", max_width=1320, start_size=34, min_size=24, bold=False)
            sb = f_s.getbbox(sub)
            draw.text((int((self.width - (sb[2] - sb[0])) / 2 - sb[0]), cy2 - 115 - sb[1]), sub, font=f_s, fill=(210, 205, 196))

    def _render_question_or_countdown(
        self,
        img: Image.Image,
        draw: ImageDraw.ImageDraw,
        beat: Dict[str, Any],
        local_t: float,
        beat_dur: float,
        is_countdown: bool,
    ):
        badge = beat.get("badge_text", "QUESTION")
        self._draw_pill(draw, 110, 126, badge, font_type="en" if is_ascii_text(badge) else "ja", font_size=26, inverted=True)

        # Countdown indicator on top-right
        if is_countdown:
            fixed_dur = float(beat.get("fixed_duration") or beat_dur or 5.0)
            remaining = max(0.0, fixed_dur - local_t)
            sec_num = max(1, int(math.ceil(remaining))) if remaining > 0.05 else 0
            f_cd = get_font("en", size=54, bold=True)
            cd_txt = f"{sec_num}s"
            cb = f_cd.getbbox(cd_txt)
            draw.text((self.width - 110 - (cb[2] - cb[0]) - cb[0], 112 - cb[1]), cd_txt, font=f_cd, fill=INK_BLACK)

            # Countdown progress bar
            bar_x1, bar_x2 = 110, self.width - 110
            bar_y = 194
            draw.rounded_rectangle([bar_x1, bar_y, bar_x2, bar_y + 12], radius=6, fill=HAIRLINE)
            frac = max(0.0, min(1.0, remaining / max(0.1, fixed_dur)))
            fill_x2 = bar_x1 + int((bar_x2 - bar_x1) * frac)
            if fill_x2 > bar_x1 + 4:
                draw.rounded_rectangle([bar_x1, bar_y, fill_x2, bar_y + 12], radius=6, fill=INK_BLACK)

        # Main English Question Card
        choices = beat.get("choices") or []
        card_y1 = 232 if is_countdown else 210
        card_y2 = 620 if choices else 760
        self._draw_card(draw, (110, card_y1, self.width - 110, card_y2), fill=(255, 255, 255), outline=INK_BLACK, border_w=4)

        sentence = (beat.get("sentence") or "").strip()
        if not sentence and beat.get("main_lines"):
            sentence = " ".join(ln[0] for ln in beat["main_lines"])

        clean_en = sentence.replace("(　)", "(     )")
        max_card_w = (self.width - 220) - 140
        start_sz = 56 if len(clean_en) <= 75 else (48 if len(clean_en) <= 120 else 40)
        f_en = get_font("en", size=start_sz, bold=True)
        en_lines = wrap_text_to_pixel_width(clean_en, f_en, max_width=max_card_w, max_lines=5)
        line_h = int(start_sz * 1.45)
        total_h = len(en_lines) * line_h
        ey = card_y1 + int(((card_y2 - card_y1) - total_h) / 2)
        for ln in en_lines:
            bb = f_en.getbbox(ln)
            tw = bb[2] - bb[0]
            draw.text((int((self.width - tw) / 2 - bb[0]), ey - bb[1]), ln, font=f_en, fill=INK_BLACK)
            ey += line_h

        # Optional 4-choice 2x2 grid
        if choices:
            grid_y1 = card_y2 + 34
            col_w = (self.width - 220 - 36) // 2
            row_h = 84
            for i, ch in enumerate(choices[:4]):
                col = i % 2
                row = i // 2
                bx1 = 110 + col * (col_w + 36)
                by1 = grid_y1 + row * (row_h + 22)
                self._draw_card(draw, (bx1, by1, bx1 + col_w, by1 + row_h), fill=PAPER_CARD, outline=INK_BLACK, border_w=2, shadow=False, radius=14)
                f_ch = fit_font(ch, "en" if is_ascii_text(ch) else "ja", max_width=col_w - 48, start_size=34, min_size=22, bold=True)
                cb = f_ch.getbbox(ch)
                draw.text((bx1 + 28 - cb[0], by1 + int((row_h - (cb[3] - cb[1])) / 2) - cb[1]), ch, font=f_ch, fill=INK_BLACK)

        sub = beat.get("sub_text", "")
        if sub:
            f_sub = get_font("ja", size=28, bold=False)
            sb = f_sub.getbbox(sub)
            sy = (card_y2 + 250) if choices else (card_y2 + 40)
            draw.text((int((self.width - (sb[2] - sb[0])) / 2 - sb[0]), min(sy, 865) - sb[1]), sub, font=f_sub, fill=INK_MUTED)

    def _render_split_explanation(
        self,
        img: Image.Image,
        draw: ImageDraw.ImageDraw,
        beat: Dict[str, Any],
        local_t: float,
    ):
        """2-column 16:9 editorial layout: Left = English reference, Right = Point explanation."""
        # Left Column: Target English Sentence Reference Card
        lx1, ly1, lx2, ly2 = 76, 128, 860, 885
        self._draw_card(draw, (lx1, ly1, lx2, ly2), fill=(255, 255, 255), outline=INK_BLACK, border_w=3)
        self._draw_pill(draw, lx1 + 36, ly1 + 34, "TARGET SENTENCE", font_type="en", font_size=22, inverted=False)

        sentence = (beat.get("sentence") or "").strip().replace("(　)", "(   )")
        f_en = get_font("en", size=40 if len(sentence) <= 90 else 34, bold=True)
        en_lines = wrap_text_to_pixel_width(sentence, f_en, max_width=(lx2 - lx1) - 84, max_lines=7)
        ey = ly1 + 126
        for ln in en_lines:
            bb = f_en.getbbox(ln)
            draw.text((lx1 + 42 - bb[0], ey - bb[1]), ln, font=f_en, fill=INK_BLACK)
            ey += 58

        focus = (beat.get("focus_phrase") or "").strip()
        if focus:
            fy1 = max(ey + 36, ly2 - 190)
            draw.line([(lx1 + 36, fy1 - 24), (lx2 - 36, fy1 - 24)], fill=HAIRLINE, width=2)
            f_fl = get_font("en", size=20, bold=True)
            draw.text((lx1 + 42, fy1 - 6), "FOCUS POINT", font=f_fl, fill=INK_MUTED)
            f_fp = fit_font(focus, "en" if is_ascii_text(focus) else "ja", max_width=(lx2 - lx1) - 108, start_size=36, min_size=22, bold=True)
            fp_lines = wrap_text_to_pixel_width(focus, f_fp, max_width=(lx2 - lx1) - 108, max_lines=2)
            fpy = fy1 + 32
            for fln in fp_lines:
                fb = f_fp.getbbox(fln)
                ftw, fth = fb[2] - fb[0], fb[3] - fb[1]
                draw.rectangle([lx1 + 38, fpy - 6, lx1 + 54 + ftw, fpy + fth + 10], fill=INK_BLACK)
                draw.text((lx1 + 46 - fb[0], fpy - fb[1]), fln, font=f_fp, fill=PAPER_BG)
                fpy += fth + 22

        # Right Column: Explanation Card
        rx1, ry1, rx2, ry2 = 900, 128, self.width - 76, 885
        self._draw_card(draw, (rx1, ry1, rx2, ry2), fill=PAPER_CARD, outline=INK_BLACK, border_w=4)

        badge = beat.get("badge_text", "POINT")
        pw, _ = self._draw_pill(draw, rx1 + 40, ry1 + 36, badge, font_type="en" if is_ascii_text(badge) else "ja", font_size=24, inverted=True)

        stamp = (beat.get("stamp_text") or "").strip()
        if stamp:
            self._draw_pill(draw, rx1 + 56 + pw, ry1 + 36, stamp, font_type="ja", font_size=24, inverted=False)

        main_lines = beat.get("main_lines") or []
        curr_y = ry1 + 145
        reveal_y1 = curr_y
        reveal_start = int(beat.get("reveal_start_idx", 1 if len(main_lines) >= 2 else 0))

        for idx, item in enumerate(main_lines[:5]):
            txt = item[0] if isinstance(item, (list, tuple)) else str(item)
            style = item[1] if isinstance(item, (list, tuple)) and len(item) > 1 else "white"
            if idx == reveal_start:
                reveal_y1 = curr_y - 12

            ftype = "en" if is_ascii_text(txt) else "ja"
            f_ln = fit_font(txt, ftype, max_width=(rx2 - rx1) - 108, start_size=48, min_size=28, bold=True)
            wrapped = wrap_text_to_pixel_width(txt, f_ln, max_width=(rx2 - rx1) - 108, max_lines=2)
            for wln in wrapped:
                wb = f_ln.getbbox(wln)
                wtw, wth = wb[2] - wb[0], wb[3] - wb[1]
                if style == "yellow":
                    draw.rectangle([rx1 + 38, curr_y - 8, rx1 + 66 + wtw, curr_y + wth + 12], fill=INK_BLACK)
                    draw.text((rx1 + 52 - wb[0], curr_y - wb[1]), wln, font=f_ln, fill=PAPER_BG)
                else:
                    draw.text((rx1 + 44 - wb[0], curr_y - wb[1]), wln, font=f_ln, fill=INK_BLACK)
                curr_y += wth + 30
            curr_y += 12

        sub_text = (beat.get("sub_text") or "").strip()
        if sub_text:
            sy1 = max(curr_y + 20, ry2 - 140)
            draw.line([(rx1 + 40, sy1 - 20), (rx2 - 40, sy1 - 20)], fill=HAIRLINE, width=2)
            f_sub = get_font("ja", size=30, bold=False)
            sub_lines = wrap_text_to_pixel_width(sub_text, f_sub, max_width=(rx2 - rx1) - 96, max_lines=2)
            for sln in sub_lines:
                sb = f_sub.getbbox(sln)
                draw.text((rx1 + 44 - sb[0], sy1 - sb[1]), sln, font=f_sub, fill=INK_SOFT)
                sy1 += 44

        if beat.get("reveal_effect") == "frosted_glass":
            self._apply_frosted_reveal(img, (rx1 + 12, reveal_y1, rx2 - 12, ry2 - 12), local_t)

    def _render_answer(self, img: Image.Image, draw: ImageDraw.ImageDraw, beat: Dict[str, Any], local_t: float):
        pw, _ = self._draw_pill(draw, 110, 122, beat.get("badge_text", "ANSWER"), font_type="en", font_size=26, inverted=True)
        stamp = beat.get("stamp_text", "正解・完全訳")
        if stamp:
            self._draw_pill(draw, max(330, 110 + pw + 24), 122, stamp, font_type="ja", font_size=26, inverted=False)

        cx1, cy1, cx2, cy2 = 110, 198, self.width - 110, 885
        self._draw_card(draw, (cx1, cy1, cx2, cy2), fill=(255, 255, 255), outline=INK_BLACK, border_w=4)

        # Original English at top
        sentence = (beat.get("sentence") or "").strip()
        f_en = get_font("en", size=34, bold=False)
        en_lines = wrap_text_to_pixel_width(sentence, f_en, max_width=(cx2 - cx1) - 120, max_lines=2)
        ey = cy1 + 44
        for ln in en_lines:
            bb = f_en.getbbox(ln)
            draw.text((int((self.width - (bb[2] - bb[0])) / 2 - bb[0]), ey - bb[1]), ln, font=f_en, fill=INK_MUTED)
            ey += 46

        div_y = ey + 22
        draw.line([(cx1 + 70, div_y), (cx2 - 70, div_y)], fill=HAIRLINE, width=2)

        # Bold Japanese natural translation
        tr = (beat.get("natural_translation") or "").strip()
        f_tr = fit_font(tr, "ja", max_width=(cx2 - cx1) - 140, start_size=62, min_size=36, bold=True)
        tr_lines = wrap_text_to_pixel_width(tr, f_tr, max_width=(cx2 - cx1) - 140, max_lines=3)
        ty = div_y + 56
        for ln in tr_lines:
            bb = f_tr.getbbox(ln)
            draw.text((int((self.width - (bb[2] - bb[0])) / 2 - bb[0]), ty - bb[1]), ln, font=f_tr, fill=INK_BLACK)
            ty += (bb[3] - bb[1]) + 32

        # Core phrase takeaway bar at bottom of card
        core_p = (beat.get("core_phrase") or "").strip()
        core_m = (beat.get("core_meaning") or "").strip()
        if core_p or core_m:
            bar_y1 = cy2 - 126
            draw.rounded_rectangle([cx1 + 60, bar_y1, cx2 - 60, cy2 - 36], radius=14, fill=INK_BLACK)
            core_str = f"{core_p}   ＝   {core_m}" if (core_p and core_m) else (core_p or core_m)
            f_c = fit_font(core_str, "ja", max_width=(cx2 - cx1) - 180, start_size=34, min_size=22, bold=True)
            cb = f_c.getbbox(core_str)
            draw.text(
                (int((self.width - (cb[2] - cb[0])) / 2 - cb[0]), bar_y1 + int((90 - (cb[3] - cb[1])) / 2) - cb[1]),
                core_str,
                font=f_c,
                fill=PAPER_BG,
            )

        if beat.get("reveal_effect") == "frosted_glass":
            self._apply_frosted_reveal(img, (cx1 + 20, div_y + 10, cx2 - 20, cy2 - 20), local_t)

    def _render_concept(self, img: Image.Image, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        badge = beat.get("badge_text", "CORE CONCEPT")
        self._draw_pill(draw, 100, 120, badge, font_type="en" if is_ascii_text(badge) else "ja", font_size=24, inverted=True)

        title = beat.get("title_text", "")
        if title:
            f_t = fit_font(title, "ja", max_width=1700, start_size=58, min_size=34, bold=True)
            tb = f_t.getbbox(title)
            draw.text((100 - tb[0], 194 - tb[1]), title, font=f_t, fill=INK_BLACK)
            draw.line([(100, 272), (self.width - 100, 272)], fill=INK_BLACK, width=3)

        bullets = beat.get("bullets") or []
        callout = (beat.get("callout") or "").strip()

        card_y1 = 304
        card_y2 = 710 if callout else 860
        self._draw_card(draw, (100, card_y1, self.width - 100, card_y2), fill=(255, 255, 255), outline=INK_BLACK, border_w=3)

        by = card_y1 + 46
        f_b = get_font("ja", size=38 if len(bullets) <= 3 else 32, bold=True)
        for idx, btxt in enumerate(bullets[:5], start=1):
            num_str = f"{idx:02d}"
            f_n = get_font("en", size=26, bold=True)
            draw.rounded_rectangle([146, by, 212, by + 44], radius=10, fill=INK_BLACK)
            nb = f_n.getbbox(num_str)
            draw.text((146 + int((66 - (nb[2] - nb[0])) / 2) - nb[0], by + 8 - nb[1]), num_str, font=f_n, fill=PAPER_BG)

            b_lines = wrap_text_to_pixel_width(str(btxt), f_b, max_width=self.width - 390, max_lines=2)
            for bl in b_lines:
                bb = f_b.getbbox(bl)
                draw.text((238 - bb[0], by + 2 - bb[1]), bl, font=f_b, fill=INK_BLACK)
                by += 48
            by += 22

        if callout:
            cy1 = card_y2 + 30
            cy2 = 880
            self._draw_card(draw, (100, cy1, self.width - 100, cy2), fill=INK_BLACK, outline=INK_BLACK, border_w=3, shadow=False, radius=16)
            f_co = fit_font(callout, "ja", max_width=self.width - 280, start_size=40, min_size=24, bold=True)
            cb = f_co.getbbox(callout)
            draw.text(
                (int((self.width - (cb[2] - cb[0])) / 2 - cb[0]), cy1 + int(((cy2 - cy1) - (cb[3] - cb[1])) / 2) - cb[1]),
                callout,
                font=f_co,
                fill=PAPER_BG,
            )

    def _render_comparison(self, img: Image.Image, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        self._draw_pill(draw, 100, 118, beat.get("badge_text", "COMPARISON"), font_type="en", font_size=24, inverted=True)
        title = beat.get("title_text", "")
        if title:
            f_t = fit_font(title, "ja", max_width=1700, start_size=52, min_size=32, bold=True)
            tb = f_t.getbbox(title)
            draw.text((100 - tb[0], 188 - tb[1]), title, font=f_t, fill=INK_BLACK)

        # Left Card (muted paper card)
        lx1, ly1, lx2, ly2 = 100, 278, 935, 875
        self._draw_card(draw, (lx1, ly1, lx2, ly2), fill=PAPER_CARD, outline=INK_SOFT, border_w=3)
        self._draw_pill(draw, lx1 + 36, ly1 + 32, beat.get("left_title", "BEFORE / NG"), font_type="ja", font_size=28, inverted=False)
        ly = ly1 + 125
        f_l = get_font("ja", size=34, bold=False)
        for line in (beat.get("left_lines") or [])[:5]:
            for wl in wrap_text_to_pixel_width(str(line), f_l, max_width=(lx2 - lx1) - 88, max_lines=2):
                bb = f_l.getbbox(wl)
                draw.text((lx1 + 44 - bb[0], ly - bb[1]), wl, font=f_l, fill=INK_SOFT)
                ly += 48
            ly += 18

        # Right Card (high-contrast pure white card)
        rx1, ry1, rx2, ry2 = 985, 278, self.width - 100, 875
        self._draw_card(draw, (rx1, ry1, rx2, ry2), fill=(255, 255, 255), outline=INK_BLACK, border_w=4)
        self._draw_pill(draw, rx1 + 36, ry1 + 32, beat.get("right_title", "AFTER / OK"), font_type="ja", font_size=28, inverted=True)
        ry = ry1 + 125
        f_r = get_font("ja", size=36, bold=True)
        for line in (beat.get("right_lines") or [])[:5]:
            for wl in wrap_text_to_pixel_width(str(line), f_r, max_width=(rx2 - rx1) - 88, max_lines=2):
                bb = f_r.getbbox(wl)
                draw.text((rx1 + 44 - bb[0], ry - bb[1]), wl, font=f_r, fill=INK_BLACK)
                ry += 50
            ry += 18

    def _render_example(self, img: Image.Image, draw: ImageDraw.ImageDraw, beat: Dict[str, Any], local_t: float):
        pw, _ = self._draw_pill(draw, 110, 120, beat.get("badge_text", "EXAMPLE"), font_type="en", font_size=24, inverted=True)
        title = beat.get("title_text", "")
        if title:
            title_x = max(340, 110 + pw + 28)
            f_t = fit_font(title, "ja", max_width=self.width - title_x - 110, start_size=34, min_size=24, bold=True)
            tb = f_t.getbbox(title)
            draw.text((title_x - tb[0], 124 - tb[1]), title, font=f_t, fill=INK_SOFT)

        # Top English Card (auto-size & multi-line wrap so long sentences never overflow)
        self._draw_card(draw, (110, 198, self.width - 110, 505), fill=(255, 255, 255), outline=INK_BLACK, border_w=4)
        sentence = (beat.get("sentence") or "").strip()
        if len(sentence) <= 70:
            en_sz, en_max_lines = 50, 3
        elif len(sentence) <= 130:
            en_sz, en_max_lines = 40, 4
        elif len(sentence) <= 190:
            en_sz, en_max_lines = 34, 5
        else:
            en_sz, en_max_lines = 30, 5
        f_en = get_font("en", size=en_sz, bold=True)
        en_lines = wrap_text_to_pixel_width(sentence, f_en, max_width=self.width - 340, max_lines=en_max_lines)
        en_line_h = int(en_sz * 1.38)
        ey = 198 + max(18, int((307 - len(en_lines) * en_line_h) / 2))
        for ln in en_lines:
            bb = f_en.getbbox(ln)
            draw.text((int((self.width - (bb[2] - bb[0])) / 2 - bb[0]), ey - bb[1]), ln, font=f_en, fill=INK_BLACK)
            ey += en_line_h

        # Bottom Translation + Note Card (multi-line wrap for long Japanese translations)
        by1, by2 = 540, 880
        self._draw_card(draw, (110, by1, self.width - 110, by2), fill=PAPER_CARD, outline=INK_BLACK, border_w=3)
        tr = (beat.get("translation") or "").strip()
        tr_bottom = by1 + 148
        if tr:
            tr_max_w = self.width - 320
            tr_sz = 44 if len(tr) <= 32 else (36 if len(tr) <= 64 else 31)
            f_tr = get_font("ja", size=tr_sz, bold=True)
            tr_lines = wrap_text_to_pixel_width(tr, f_tr, max_width=tr_max_w, max_lines=3)
            tr_line_h = int(tr_sz * 1.38)
            ty = by1 + (52 if len(tr_lines) == 1 else (36 if len(tr_lines) == 2 else 24))
            for tl in tr_lines:
                tb = f_tr.getbbox(tl)
                draw.text((int((self.width - (tb[2] - tb[0])) / 2 - tb[0]), ty - tb[1]), tl, font=f_tr, fill=INK_BLACK)
                ty += tr_line_h
            tr_bottom = max(by1 + 148, ty + 10)

        note = (beat.get("note") or "").strip()
        if note:
            div_y = min(tr_bottom, by2 - 135)
            draw.line([(170, div_y), (self.width - 170, div_y)], fill=HAIRLINE, width=2)
            f_n = get_font("ja", size=30, bold=False)
            n_lines = wrap_text_to_pixel_width(note, f_n, max_width=self.width - 340, max_lines=2)
            ny = div_y + 24
            for nl in n_lines:
                nb = f_n.getbbox(nl)
                draw.text((int((self.width - (nb[2] - nb[0])) / 2 - nb[0]), ny - nb[1]), nl, font=f_n, fill=INK_SOFT)
                ny += 42

        if beat.get("reveal_effect") == "frosted_glass":
            self._apply_frosted_reveal(img, (120, by1 + 10, self.width - 120, by2 - 10), local_t)

    def _render_summary(self, img: Image.Image, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        self._draw_pill(draw, 100, 118, beat.get("badge_text", "KEY TAKEAWAYS"), font_type="en", font_size=24, inverted=True)
        title = beat.get("title_text", "本日の総まとめ")
        f_t = fit_font(title, "ja", max_width=1400, start_size=50, min_size=32, bold=True)
        tb = f_t.getbbox(title)
        draw.text((380 - tb[0], 116 - tb[1]), title, font=f_t, fill=INK_BLACK)

        items = beat.get("items") or []
        cols = 2 if len(items) > 4 else 1
        col_w = (self.width - 200 - (36 if cols == 2 else 0)) // cols
        rows_per_col = math.ceil(len(items[:8]) / cols) if items else 1
        row_h = min(138, (640 - (rows_per_col - 1) * 18) // max(1, rows_per_col))

        for idx, it in enumerate(items[:8]):
            col = idx // rows_per_col if cols == 2 else 0
            row = idx % rows_per_col if cols == 2 else idx
            x1 = 100 + col * (col_w + 36)
            y1 = 212 + row * (row_h + 18)
            self._draw_card(draw, (x1, y1, x1 + col_w, y1 + row_h), fill=(255, 255, 255), outline=INK_BLACK, border_w=2, shadow=False, radius=14)

            lbl = str(it.get("label", f"{idx + 1:02d}"))
            self._draw_pill(draw, x1 + 20, y1 + 18, lbl, font_type="en", font_size=20, inverted=True)

            phrase = str(it.get("phrase", ""))
            meaning = str(it.get("meaning", ""))
            f_p = fit_font(phrase, "en" if is_ascii_text(phrase) else "ja", max_width=col_w - 150, start_size=30, min_size=20, bold=True)
            pb = f_p.getbbox(phrase)
            draw.text((x1 + 126 - pb[0], y1 + 20 - pb[1]), phrase, font=f_p, fill=INK_BLACK)

            if meaning:
                f_m = fit_font(meaning, "ja", max_width=col_w - 150, start_size=24, min_size=18, bold=False)
                mb = f_m.getbbox(meaning)
                draw.text((x1 + 126 - mb[0], y1 + 66 - mb[1]), f"＝ {meaning}", font=f_m, fill=INK_SOFT)

    def _render_outro(self, img: Image.Image, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        draw.rectangle([72, 118, self.width - 72, self.height - 140], outline=INK_BLACK, width=3)
        self._draw_pill(draw, 0, 165, beat.get("badge_text", "THANK YOU FOR WATCHING"), font_type="en", font_size=26, inverted=True, center_x=self.width // 2)

        title = beat.get("title_text", "ご視聴ありがとうございました")
        f_t = fit_font(title, "ja", max_width=1500, start_size=68, min_size=38, bold=True)
        tb = f_t.getbbox(title)
        draw.text((int((self.width - (tb[2] - tb[0])) / 2 - tb[0]), 268 - tb[1]), title, font=f_t, fill=INK_BLACK)

        sub = beat.get("subtitle_text", "")
        if sub:
            f_s = fit_font(sub, "ja", max_width=1500, start_size=34, min_size=24, bold=False)
            sb = f_s.getbbox(sub)
            draw.text((int((self.width - (sb[2] - sb[0])) / 2 - sb[0]), 366 - sb[1]), sub, font=f_s, fill=INK_SOFT)

        # Clean placeholder frames for YouTube End Screen video cards
        for sx1, label in [(170, "NEXT RECOMMENDED"), (1070, "PLAYLIST / ARCHIVE")]:
            self._draw_card(draw, (sx1, 470, sx1 + 680, 840), fill=PAPER_CARD, outline=HAIRLINE, border_w=2, shadow=False, radius=18)
            f_l = get_font("en", size=22, bold=True)
            lb = f_l.getbbox(label)
            draw.text((sx1 + int((680 - (lb[2] - lb[0])) / 2) - lb[0], 645 - lb[1]), label, font=f_l, fill=INK_MUTED)

    # ------------------------------------------------------------------
    # Frame Generator with Smart Steady-State Caching
    # ------------------------------------------------------------------

    def render_single_frame(
        self,
        video_title: str,
        beat: Dict[str, Any],
        local_t: float,
        beat_dur: float,
        progress_px: int,
    ) -> bytes:
        img = self._paper_base.copy()
        draw = ImageDraw.Draw(img)

        self._draw_chrome(
            draw=draw,
            video_title=video_title,
            progress_label=beat.get("progress_label", ""),
            progress_px=progress_px,
        )

        layout = beat.get("layout") or beat.get("type") or "concept"
        if layout == "title_cover":
            self._render_title_cover(img, draw, beat)
        elif layout == "chapter_card":
            self._render_chapter_card(img, draw, beat)
        elif layout == "question":
            self._render_question_or_countdown(img, draw, beat, local_t, beat_dur, is_countdown=False)
        elif layout == "countdown":
            self._render_question_or_countdown(img, draw, beat, local_t, beat_dur, is_countdown=True)
        elif layout == "split_explanation":
            self._render_split_explanation(img, draw, beat, local_t)
        elif layout == "answer":
            self._render_answer(img, draw, beat, local_t)
        elif layout == "comparison":
            self._render_comparison(img, draw, beat)
        elif layout == "example":
            self._render_example(img, draw, beat, local_t)
        elif layout == "summary":
            self._render_summary(img, draw, beat)
        elif layout == "outro":
            self._render_outro(img, draw, beat)
        else:
            self._render_concept(img, draw, beat)

        # Subtitle caption strip synced to current beat narration / English audio
        sub_text = beat.get("narration") or beat.get("english_audio")
        if layout not in ("title_cover", "chapter_card"):
            self._draw_subtitle_strip(draw, sub_text)

        return img.tobytes()

    def generate_frames(
        self,
        script: Dict[str, Any],
        beat_timelines: List[Any],
        total_duration: float,
    ) -> Generator[bytes, None, None]:
        """Yield 1920x1080 RGB24 raw frames at self.fps with steady-state byte caching."""
        video_title = script.get("title", "")
        script_beats = {b["beat_id"]: b for b in (script.get("beats") or [])}
        total_frames = max(1, int(math.ceil(total_duration * self.fps)))

        beat_idx = 0
        num_beats = len(beat_timelines)

        last_cache_key = None
        last_frame_bytes: Optional[bytes] = None

        for frame_i in range(total_frames):
            t = frame_i / self.fps
            while beat_idx + 1 < num_beats and t >= beat_timelines[beat_idx].end_time:
                beat_idx += 1

            bt = beat_timelines[beat_idx]
            beat_data = script_beats.get(bt.beat_id, {})
            local_t = max(0.0, t - bt.start_time)
            layout = beat_data.get("layout") or beat_data.get("type") or "concept"

            # Quantize progress bar to 4px steps for ultra-fast steady-state caching
            raw_progress_px = int((t / max(0.1, total_duration)) * self.width)
            quant_progress_px = (raw_progress_px // 4) * 4

            is_animating = (
                layout == "countdown"
                or (beat_data.get("reveal_effect") == "frosted_glass" and local_t < 0.75)
            )

            if is_animating:
                # Render live animation frame
                frame_bytes = self.render_single_frame(
                    video_title=video_title,
                    beat=beat_data,
                    local_t=local_t,
                    beat_dur=bt.duration,
                    progress_px=quant_progress_px,
                )
                last_cache_key = None
                last_frame_bytes = frame_bytes
                yield frame_bytes
            else:
                cache_key = (bt.beat_id, quant_progress_px)
                if cache_key == last_cache_key and last_frame_bytes is not None:
                    yield last_frame_bytes
                else:
                    frame_bytes = self.render_single_frame(
                        video_title=video_title,
                        beat=beat_data,
                        local_t=local_t,
                        beat_dur=bt.duration,
                        progress_px=quant_progress_px,
                    )
                    last_cache_key = cache_key
                    last_frame_bytes = frame_bytes
                    yield frame_bytes
