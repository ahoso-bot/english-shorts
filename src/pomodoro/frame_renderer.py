"""1920x1080 Editorial Pillow Frame Renderer for English Study Pomodoro Videos.

Uses two-level caching so 1-2 hour videos render at high speed:
1. Base background image (aspect-cover crop + gentle blur + theme tint + magazine frame) is built once.
2. Static card layer (glass panels + current Focus vocab mini-card OR Break quote column + Now Playing)
   is cached and only redrawn when the card, phase, or BGM track changes.
3. Per-second dynamic pass draws only the circular timer arc, countdown digits, and bottom timeline bar.
"""

import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

try:
    import cv2  # type: ignore
except ImportError:
    cv2 = None

from src.pomodoro.audio_builder import NowPlayingSlot
from src.pomodoro.planner import BreakQuoteSlot, FocusVocabSlot, PhaseSegment, PomodoroPlan
from src.pomodoro.themes import PomodoroTheme, get_theme
from src.visuals.background import get_font
from src.visuals.kinetic_animator import ease_in_out_sine, ease_out_cubic, fit_font, wrap_text_to_pixel_width

POMO_WIDTH = 1920
POMO_HEIGHT = 1080


def format_mmss(seconds: int) -> str:
    sec = max(0, int(seconds))
    m = sec // 60
    s = sec % 60
    return f"{m:02d}:{s:02d}"


def rgb_image_to_yuv420p_bytes(img: Image.Image) -> bytes:
    """Convert RGB PIL image to planar YUV420P bytes (~10x faster via OpenCV SIMD when available)."""
    if cv2 is not None:
        return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2YUV_I420).tobytes()
    ycbcr = np.asarray(img.convert("YCbCr"))
    y = ycbcr[:, :, 0]
    u = ycbcr[::2, ::2, 1]
    v = ycbcr[::2, ::2, 2]
    return y.tobytes() + u.tobytes() + v.tobytes()


def fast_blend_rgb(img1: Image.Image, img2: Image.Image, alpha: float) -> Image.Image:
    """Fast SIMD image cross-dissolve via OpenCV addWeighted, with Pillow fallback."""
    a = max(0.0, min(1.0, float(alpha)))
    if cv2 is not None:
        arr = cv2.addWeighted(np.asarray(img1), 1.0 - a, np.asarray(img2), a, 0.0)
        return Image.fromarray(arr, mode="RGB")
    return Image.blend(img1, img2, a)


def sanitize_editorial_text(text: str) -> str:
    """Replace rare Unicode symbols missing from ShipporiMincho/PlayfairDisplay with clean equivalents."""
    return (
        text.replace("⇔", "対:")
        .replace("↔", "対:")
        .replace("≒", "＝")
        .replace("⇒", "→")
        .replace("♪", "")
        .strip()
    )


def prepare_cover_background(
    bg_path: Optional[Path],
    theme: PomodoroTheme,
    width: int = POMO_WIDTH,
    height: int = POMO_HEIGHT,
    phase_mood: str = "focus",
) -> Image.Image:
    """Load and cover-crop background image, apply subtle blur & phase-specific atmospheric tint."""
    if bg_path and Path(bg_path).exists():
        raw = Image.open(bg_path).convert("RGB")
        fitted = ImageOps.fit(raw, (width, height), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
        blur_r = theme.blur_radius * (0.75 if phase_mood == "break" else (1.15 if phase_mood == "intro" else 1.0))
        if blur_r > 0.2:
            fitted = fitted.filter(ImageFilter.GaussianBlur(radius=blur_r))
        base = fitted.convert("RGBA")
    else:
        r, g, b, _ = theme.bg_overlay_rgba
        base = Image.new("RGBA", (width, height), (r, g, b, 255))

    # Distinct atmospheric mood tint per phase (intro=cinematic deep, focus=theme balanced, break=open & warm)
    r, g, b, a = theme.bg_overlay_rgba
    if phase_mood == "intro":
        overlay_rgba = (max(0, r - 28), max(0, g - 28), max(0, b - 22), min(165, a + 38))
    elif phase_mood == "break":
        overlay_rgba = (min(255, r + 10), min(255, g + 6), max(0, b - 8), max(48, a - 26))
    else:
        overlay_rgba = (r, g, b, a)

    overlay = Image.new("RGBA", (width, height), overlay_rgba)
    composed = Image.alpha_composite(base, overlay)

    # Subtle editorial frame border
    frame_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    fdraw = ImageDraw.Draw(frame_layer)
    fdraw.rectangle([28, 28, width - 28, height - 28], outline=theme.frame_border_rgba, width=2)
    fdraw.rectangle([38, 38, width - 38, height - 38], outline=(*theme.frame_border_rgba[:3], max(30, theme.frame_border_rgba[3] // 2)), width=1)
    composed = Image.alpha_composite(composed, frame_layer)
    return composed


def _draw_tabular_mmss(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    time_str: str,
    font,
    fill: Tuple[int, int, int],
):
    """Draw 'MM:SS' with fixed per-digit horizontal cells so digits NEVER shift/jitter when seconds tick."""
    digit_widths = [font.getbbox(str(d))[2] - font.getbbox(str(d))[0] for d in range(10)]
    cell_w = max(digit_widths) + 4
    colon_bb = font.getbbox(":")
    colon_w = max((colon_bb[2] - colon_bb[0]) + 14, int(cell_w * 0.42))

    # Reference vertical metrics from '0' so baseline stays rock-solid
    ref_bb = font.getbbox("0")
    ref_h = ref_bb[3] - ref_bb[1]
    base_y = cy - ref_h // 2 - ref_bb[1]

    chars = list(time_str)
    widths = [colon_w if ch == ":" else cell_w for ch in chars]
    total_w = sum(widths)
    cur_x = cx - total_w // 2

    for ch, w in zip(chars, widths):
        bb = font.getbbox(ch)
        ch_w = bb[2] - bb[0]
        draw_x = cur_x + (w - ch_w) // 2 - bb[0]
        draw.text((draw_x, base_y), ch, font=font, fill=fill)
        cur_x += w


class PomodoroFrameRenderer:
    """Renders 1920x1080 RGB frames for every second of a PomodoroPlan."""

    def __init__(
        self,
        plan: PomodoroPlan,
        bg_path: Optional[Path] = None,
        phase_bg_paths: Optional[Dict[str, Optional[Path]]] = None,
        playlist: Optional[List[NowPlayingSlot]] = None,
        width: int = POMO_WIDTH,
        height: int = POMO_HEIGHT,
    ):
        self.plan = plan
        self.theme: PomodoroTheme = get_theme(plan.theme)
        self.bg_path = bg_path
        self.playlist = playlist or []
        self.width = width
        self.height = height

        phase_map = phase_bg_paths or {"intro": bg_path, "focus": bg_path, "break": bg_path}
        self._base_canvases: Dict[str, Image.Image] = {
            "intro": prepare_cover_background(phase_map.get("intro") or bg_path, self.theme, width, height, phase_mood="intro"),
            "focus": prepare_cover_background(phase_map.get("focus") or bg_path, self.theme, width, height, phase_mood="focus"),
            "break": prepare_cover_background(phase_map.get("break") or bg_path, self.theme, width, height, phase_mood="break"),
        }
        self._static_cache_key: Optional[Tuple] = None
        self._static_cache_img: Optional[Image.Image] = None
        self._last_phase_end_frame: Optional[Image.Image] = None
        self._last_rendered_seg_idx: Optional[int] = None
        self._last_bytes_key: Optional[Tuple] = None
        self._last_bytes_val: Optional[bytes] = None

    def _now_playing_at(self, sec: int) -> str:
        for slot in self.playlist:
            if slot.start_sec <= sec < slot.end_sec:
                return slot.track_name
        return self.playlist[-1].track_name if self.playlist else "Ambient Study BGM"

    def _draw_rounded_panel(
        self,
        canvas: Image.Image,
        box: Tuple[int, int, int, int],
        fill_rgba: Tuple[int, int, int, int],
        outline_rgba: Tuple[int, int, int, int],
        radius: int = 24,
        outline_width: int = 2,
    ) -> Image.Image:
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        # Soft drop shadow
        x1, y1, x2, y2 = box
        d.rounded_rectangle([x1 + 4, y1 + 8, x2 + 4, y2 + 8], radius=radius, fill=(0, 0, 0, 42))
        d.rounded_rectangle(box, radius=radius, fill=fill_rgba, outline=outline_rgba, width=outline_width)
        return Image.alpha_composite(canvas, layer)

    def _draw_header(self, canvas: Image.Image, seg: PhaseSegment) -> Image.Image:
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        # Masthead pill on top-left (extra left padding for breathing status dot)
        mast = "ENGLISH EDITORIAL  ·  POMODORO STUDY"
        f_mast = get_font("en", size=24, bold=True)
        mb = f_mast.getbbox(mast)
        mw, mh = mb[2] - mb[0], mb[3] - mb[1]
        d.rounded_rectangle([66, 56, 66 + mw + 62, 56 + mh + 22], radius=22, fill=self.theme.card_bg_rgba, outline=self.theme.card_border_rgba, width=1)
        d.text((66 + 40 - mb[0], 56 + 11 - mb[1]), mast, font=f_mast, fill=(*self.theme.text_primary, 255))

        # Session badge on top-right
        if seg.phase == "intro":
            sess_txt = "PREPARATION   ·   GET READY"
        else:
            phase_lbl = "FOCUS" if seg.phase == "focus" else "BREAK"
            sess_txt = f"SESSION {seg.session_index} / {seg.total_sessions}   ·   {phase_lbl}"
        f_sess = get_font("en", size=24, bold=True)
        sb = f_sess.getbbox(sess_txt)
        sw, sh = sb[2] - sb[0], sb[3] - sb[1]
        rx1 = self.width - 66 - (sw + 44)
        d.rounded_rectangle([rx1, 56, self.width - 66, 56 + sh + 22], radius=22, fill=(*self.theme.accent, 240))
        d.text((rx1 + 22 - sb[0], 56 + 11 - sb[1]), sess_txt, font=f_sess, fill=(*self.theme.accent_text, 255))

        return Image.alpha_composite(canvas, layer)

    def _build_intro_static(self, seg: PhaseSegment, track_name: str) -> Image.Image:
        """Ultra-clean minimalist welcome stage: GET READY + giant countdown + 1 concise summary line."""
        canvas = self._base_canvases["intro"].copy()
        canvas = self._draw_header(canvas, seg)

        # Compact, airy centered glass card (generous photo margin around it)
        canvas = self._draw_rounded_panel(
            canvas,
            (320, 198, 1600, 882),
            self.theme.card_bg_rgba,
            self.theme.card_border_rgba,
            radius=36,
            outline_width=2,
        )

        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        cx = self.width // 2

        # 1. Clean Phase Title
        f_eye = get_font("en", size=64, bold=True)
        eye = "GET READY"
        eb = f_eye.getbbox(eye)
        d.text((cx - (eb[2] - eb[0]) // 2 - eb[0], 254 - eb[1]), eye, font=f_eye, fill=(*self.theme.text_primary, 255))

        d.rounded_rectangle([cx - 64, 336, cx + 64, 342], radius=3, fill=(*self.theme.ring_fill_break, 255))

        # 2. (Dynamic giant countdown occupies y=380..590)

        # 3. Single concise cycle & vocab summary line + gentle 1-line prompt
        f_min = self.plan.focus_sec // 60 if self.plan.focus_sec >= 60 else self.plan.focus_sec
        b_min = self.plan.break_sec // 60 if self.plan.break_sec >= 60 else self.plan.break_sec
        u = "分" if self.plan.focus_sec >= 60 else "秒"
        range_part = f"   ·   No.{self.plan.vocab_range[0]}〜{self.plan.vocab_range[1]}" if self.plan.vocab_range[1] > 0 else ""
        summary_txt = f"{f_min}{u}集中 ＋ {b_min}{u}休憩 × {self.plan.sessions}セット{range_part}"

        f_sum = fit_font(summary_txt, "ja", max_width=1140, start_size=38, min_size=26, bold=True)
        sb = f_sum.getbbox(summary_txt)
        d.text((cx - (sb[2] - sb[0]) // 2 - sb[0], 684 - sb[1]), summary_txt, font=f_sum, fill=(*self.theme.text_primary, 255))

        f_sub = get_font("ja", size=26, bold=False)
        sub_txt = "深呼吸して、まもなく集中タイムが始まります"
        subb = f_sub.getbbox(sub_txt)
        d.text((cx - (subb[2] - subb[0]) // 2 - subb[0], 762 - subb[1]), sub_txt, font=f_sub, fill=(*self.theme.text_secondary, 255))

        return Image.alpha_composite(canvas, layer)

    def _build_focus_static(
        self,
        seg: PhaseSegment,
        vocab: Optional[FocusVocabSlot],
        track_name: str,
    ) -> Image.Image:
        canvas = self._base_canvases["focus"].copy()
        canvas = self._draw_header(canvas, seg)

        # Left column: Timer card (x: 72..780, y: 138..942)
        canvas = self._draw_rounded_panel(
            canvas,
            (72, 138, 780, 942),
            self.theme.card_bg_rgba,
            self.theme.card_border_rgba,
            radius=28,
            outline_width=2,
        )

        # Right column top: English Mini-Card (x: 822..1848, y: 138..692)
        canvas = self._draw_rounded_panel(
            canvas,
            (822, 138, 1848, 692),
            self.theme.card_bg_rgba,
            self.theme.card_border_rgba,
            radius=28,
            outline_width=2,
        )

        # Right column bottom: Study Check-in CTA + Now Playing (x: 822..1848, y: 726..942)
        canvas = self._draw_rounded_panel(
            canvas,
            (822, 726, 1848, 942),
            self.theme.card_secondary_rgba,
            self.theme.card_border_rgba,
            radius=24,
            outline_width=1,
        )

        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        # --- Left Card static elements ---
        cx = (72 + 780) // 2
        f_lbl = get_font("en", size=54, bold=True)
        lbl = "FOCUS TIME"
        lb = f_lbl.getbbox(lbl)
        d.text((cx - (lb[2] - lb[0]) // 2 - lb[0], 164 - lb[1]), lbl, font=f_lbl, fill=(*self.theme.text_primary, 255))
        f_lbl_ja = get_font("ja", size=22, bold=True)
        lbl_ja = f"集中タイム  ·  SESSION {seg.session_index} / {seg.total_sessions}"
        ljb = f_lbl_ja.getbbox(lbl_ja)
        d.text((cx - (ljb[2] - ljb[0]) // 2 - ljb[0], 226 - ljb[1]), lbl_ja, font=f_lbl_ja, fill=(*self.theme.text_muted, 255))

        # Session dots at bottom of timer card
        dot_y = 852
        dot_r = 10
        dot_gap = 38
        total_w = (seg.total_sessions - 1) * dot_gap
        start_dx = cx - total_w // 2
        for i in range(1, seg.total_sessions + 1):
            dx = start_dx + (i - 1) * dot_gap
            if i < seg.session_index:
                fill_c = (*self.theme.accent, 255)
            elif i == seg.session_index:
                fill_c = (*self.theme.ring_fill_focus, 255)
            else:
                fill_c = self.theme.ring_track_rgba
            d.ellipse([dx - dot_r, dot_y - dot_r, dx + dot_r, dot_y + dot_r], fill=fill_c)

        f_sub = get_font("ja", size=22, bold=False)
        sub_txt = f"全{seg.total_sessions}セット中の第{seg.session_index}セット"
        sb = f_sub.getbbox(sub_txt)
        d.text((cx - (sb[2] - sb[0]) // 2 - sb[0], 884 - sb[1]), sub_txt, font=f_sub, fill=(*self.theme.text_secondary, 255))

        # --- Right Top Card: English Vocab Mini-Card ---
        card_x1, card_x2 = 876, 1794
        card_w = card_x2 - card_x1

        if vocab:
            # Top meta row (word headword & meaning are drawn dynamically for smooth slide+fade animation!)
            badge_txt = f"No. {vocab.no:04d} / {vocab.total_vocab}"
            f_badge = get_font("en", size=24, bold=True)
            bb = f_badge.getbbox(badge_txt)
            bw, bh = bb[2] - bb[0], bb[3] - bb[1]
            d.rounded_rectangle([card_x1, 180, card_x1 + bw + 34, 180 + bh + 16], radius=18, fill=(*self.theme.accent, 235))
            d.text((card_x1 + 17 - bb[0], 180 + 8 - bb[1]), badge_txt, font=f_badge, fill=(*self.theme.accent_text, 255))

            f_tag = get_font("ja", size=22, bold=True)
            tag_txt = f"ながら暗記カード  ·  {self.plan.vocab_label}"
            tb = f_tag.getbbox(tag_txt)
            d.text((card_x2 - (tb[2] - tb[0]) - tb[0], 188 - tb[1]), tag_txt, font=f_tag, fill=(*self.theme.text_muted, 255))

            # Hairline rule
            d.line([(card_x1, 242), (card_x2, 242)], fill=self.theme.card_border_rgba, width=1)

            # Subtle footer hint
            f_hint = get_font("ja", size=20, bold=False)
            hint_txt = f"※ {self.plan.vocab_interval_sec}秒ごとに切替（3秒後に和訳表示）"
            hb = f_hint.getbbox(hint_txt)
            d.text((card_x1 - hb[0], 628 - hb[1]), hint_txt, font=f_hint, fill=(*self.theme.text_muted, 255))
        else:
            f_title = fit_font(self.plan.title, "ja", max_width=card_w, start_size=50, min_size=32, bold=True)
            lines = wrap_text_to_pixel_width(self.plan.title, f_title, max_width=card_w, max_lines=3)
            ty = 310
            for ln in lines:
                lb2 = f_title.getbbox(ln)
                d.text((card_x1 - lb2[0], ty - lb2[1]), ln, font=f_title, fill=(*self.theme.text_primary, 255))
                ty += (lb2[3] - lb2[1]) + 24

        # --- Right Bottom Card: Study Check-in CTA + Now Playing ---
        f_cta_k = get_font("en", size=20, bold=True)
        d.text((card_x1, 756), "STUDY CHECK-IN", font=f_cta_k, fill=(*self.theme.text_muted, 255))

        f_cta_v = get_font("ja", size=26, bold=True)
        d.text((card_x1, 790), "今日の英語目標をコメント欄に宣言してスタートしよう", font=f_cta_v, fill=(*self.theme.text_primary, 255))

        d.line([(card_x1, 846), (card_x2, 846)], fill=self.theme.card_border_rgba, width=1)

        f_np_k = get_font("en", size=20, bold=True)
        d.text((card_x1, 868), "NOW PLAYING  ·", font=f_np_k, fill=(*self.theme.text_muted, 255))
        f_np_v = fit_font(track_name, "en", max_width=card_w - 200, start_size=24, min_size=18, bold=False)
        d.text((card_x1 + 188, 866), track_name, font=f_np_v, fill=(*self.theme.text_secondary, 255))

        return Image.alpha_composite(canvas, layer)

    def _build_break_review_static(self, seg: PhaseSegment, review: FocusVocabSlot, review_idx: int, track_name: str) -> Image.Image:
        """Sleek Break-end 3-word Flash Review card (boosts active recall & YPP educational uniqueness)."""
        canvas = self._base_canvases["break"].copy()
        canvas = self._draw_header(canvas, seg)
        canvas = self._draw_rounded_panel(
            canvas,
            (220, 224, 1700, 888),
            (*self.theme.card_bg_rgba[:3], max(210, self.theme.card_bg_rgba[3])),
            (*self.theme.accent, 225),
            radius=32,
            outline_width=3,
        )
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        # Header banner above card
        f_hero = get_font("en", size=68, bold=True)
        htxt = "QUICK REVIEW"
        hb = f_hero.getbbox(htxt)
        d.text((224 - hb[0], 130 - hb[1]), htxt, font=f_hero, fill=(0, 0, 0, 145))
        d.text((220 - hb[0], 126 - hb[1]), htxt, font=f_hero, fill=(255, 255, 255, 250))

        f_ja_h = get_font("ja", size=28, bold=True)
        jtxt = f"直前セッション 3語フラッシュ復習  ({review_idx}/3)"
        jb = f_ja_h.getbbox(jtxt)
        jx = 220 + (hb[2] - hb[0]) + 32
        d.text((jx + 2 - jb[0], 158 - jb[1]), jtxt, font=f_ja_h, fill=(0, 0, 0, 140))
        d.text((jx - jb[0], 156 - jb[1]), jtxt, font=f_ja_h, fill=(255, 255, 255, 235))

        ix1, ix2 = 290, 1630
        badge = f"REVIEW  {review_idx} / 3   ·   No. {review.no:04d}"
        f_b = get_font("en", size=24, bold=True)
        bb = f_b.getbbox(badge)
        d.rounded_rectangle([ix1, 266, ix1 + (bb[2] - bb[0]) + 36, 266 + (bb[3] - bb[1]) + 18], radius=16, fill=(*self.theme.accent, 235))
        d.text((ix1 + 18 - bb[0], 266 + 9 - bb[1]), badge, font=f_b, fill=(*self.theme.accent_text, 255))
        d.line([(ix1, 330), (ix2, 330)], fill=self.theme.card_border_rgba, width=1)

        f_np = get_font("en", size=20, bold=False)
        d.text((ix1, 836), f"BREAK SOUND  ·  {track_name}", font=f_np, fill=(*self.theme.text_muted, 255))
        return Image.alpha_composite(canvas, layer)

    def _draw_break_review_dynamic(self, draw: ImageDraw.ImageDraw, review: FocusVocabSlot, t: float):
        """Draw animated 3s recall -> 3s meaning reveal inside Break Flash Review card."""
        ix1, ix2 = 290, 1630
        iw = ix2 - ix1
        ec = max(0.0, t - float(review.start_sec))
        cdur = max(1.0, float(review.end_sec - review.start_sec))

        w_e = ease_out_cubic(min(1.0, ec / 0.5))
        w_dy = int(round((1.0 - w_e) * 22))
        f_word = fit_font(review.word, "en", max_width=iw, start_size=116, min_size=56, bold=True)
        wb = f_word.getbbox(review.word)
        wh = wb[3] - wb[1]
        draw.text((ix1 - wb[0], 392 + w_dy - wb[1]), review.word, font=f_word, fill=self._blend_rgb(self.theme.text_primary, w_e))

        rule_y = 392 + wh + 30
        draw.line([(ix1, rule_y), (ix1 + max(10, int(round(120 * w_e))), rule_y)], fill=self._blend_rgb(self.theme.accent, w_e), width=4)

        my = rule_y + 36
        if ec < 3.0:
            rem = max(1, int(math.ceil(3.0 - ec)))
            draw.rounded_rectangle([ix1, my, ix1 + 520, my + 74], radius=16, fill=self.theme.card_secondary_rgba[:3], outline=self.theme.card_border_rgba[:3], width=2)
            f_q = get_font("ja", size=28, bold=True)
            qt = f"さっき覚えた意味は？   {rem}"
            qb = f_q.getbbox(qt)
            draw.text((ix1 + 28 - qb[0], my + 37 - (qb[3] - qb[1]) // 2 - qb[1]), qt, font=f_q, fill=self.theme.text_secondary)
        else:
            m_e = ease_out_cubic(min(1.0, (ec - 3.0) / 0.5))
            m_dy = int(round((1.0 - m_e) * 20))
            clean_m = sanitize_editorial_text(review.meaning_ja)
            f_m = fit_font(clean_m, "ja", max_width=iw, start_size=48, min_size=28, bold=True)
            lines = wrap_text_to_pixel_width(clean_m, f_m, max_width=iw, max_lines=2)
            cy = my + m_dy
            for ln in lines:
                lb = f_m.getbbox(ln)
                draw.text((ix1 - lb[0], cy - lb[1]), ln, font=f_m, fill=self._blend_rgb(self.theme.text_secondary, m_e))
                cy += (lb[3] - lb[1]) + 18

        draw.rounded_rectangle([ix1, 804, ix2, 810], radius=3, fill=self.theme.bar_track_rgba[:3])
        pw = int(round((min(ec + 0.3, cdur) / cdur) * iw))
        if pw > 6:
            draw.rounded_rectangle([ix1, 804, ix1 + pw, 810], radius=3, fill=self.theme.accent)

    def _build_break_static(
        self,
        seg: PhaseSegment,
        quote: Optional[BreakQuoteSlot],
        track_name: str,
        en_prog: float = 1.0,
        ja_prog: float = 1.0,
        note_prog: float = 1.0,
    ) -> Image.Image:
        """Open photo-forward relaxation layout with smooth slide-up + fade-in staged quote reveal."""
        canvas = self._base_canvases["break"].copy()
        canvas = self._draw_header(canvas, seg)

        # Open floating quote sanctuary card (more background visible at top & sides!)
        canvas = self._draw_rounded_panel(
            canvas,
            (150, 224, 1770, 896),
            (*self.theme.card_bg_rgba[:3], max(195, self.theme.card_bg_rgba[3] - 18)),
            (*self.theme.ring_fill_break, 210),
            radius=32,
            outline_width=3,
        )

        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)

        # Warm vertical break accent stripe on left inside card
        d.rounded_rectangle([182, 260, 192, 860], radius=5, fill=(*self.theme.ring_fill_break, 235))

        inner_x1, inner_x2 = 228, 1704
        inner_w = inner_x2 - inner_x1

        # Huge unmistakable BREAK TIME title in open sky above the floating quote card!
        f_hero_brk = get_font("en", size=78, bold=True)
        brk_title = "BREAK TIME"
        btb = f_hero_brk.getbbox(brk_title)
        d.text((156 - btb[0], 124 - btb[1]), brk_title, font=f_hero_brk, fill=(0, 0, 0, 145))
        d.text((152 - btb[0], 120 - btb[1]), brk_title, font=f_hero_brk, fill=(255, 255, 255, 250))

        f_brk_ja = get_font("ja", size=30, bold=True)
        brk_ja = f"休憩タイム  ·  SESSION {seg.session_index} 完了"
        bjb = f_brk_ja.getbbox(brk_ja)
        bj_x = 152 + (btb[2] - btb[0]) + 32
        d.text((bj_x + 2 - bjb[0], 156 - bjb[1]), brk_ja, font=f_brk_ja, fill=(0, 0, 0, 140))
        d.text((bj_x - bjb[0], 154 - bjb[1]), brk_ja, font=f_brk_ja, fill=(255, 255, 255, 235))

        # Top eyebrow inside Break card
        f_eye = get_font("en", size=24, bold=True)
        d.text((inner_x1, 264), f"COFFEE BREAK {seg.session_index}  ·  ENGLISH QUOTE OF THE MOMENT", font=f_eye, fill=(*self.theme.ring_fill_break, 255))

        d.line([(inner_x1, 312), (inner_x2, 312)], fill=self.theme.card_border_rgba, width=1)

        if quote:
            en_e = ease_out_cubic(en_prog)
            en_alpha = int(round(255 * en_e))
            en_dy = int(round((1.0 - en_e) * 26))

            # Decorative opening quote mark
            f_qmark = get_font("en_italic", size=112, bold=True)
            d.text((inner_x1 - 10, 316 + en_dy), "“", font=f_qmark, fill=(*self.theme.ring_fill_break, int(round(95 * en_e))))

            # English quote in Playfair Display Italic (slides up & fades in!)
            f_en = fit_font(quote.quote, "en_italic", max_width=inner_w - 60, start_size=52, min_size=28, bold=False)
            en_lines = wrap_text_to_pixel_width(quote.quote, f_en, max_width=inner_w - 60, max_lines=4)
            if len(en_lines) >= 3 and f_en.size > 36:
                f_en = get_font("en_italic", size=36, bold=False)
                en_lines = wrap_text_to_pixel_width(quote.quote, f_en, max_width=inner_w - 60, max_lines=4)
            qy = 358
            for ln in en_lines:
                eb = f_en.getbbox(ln)
                d.text((inner_x1 + 36 - eb[0], qy + en_dy - eb[1]), ln, font=f_en, fill=(*self.theme.text_primary, en_alpha))
                qy += (eb[3] - eb[1]) + 16

            # Author
            author_txt = f"—  {quote.author}"
            author_font_type = "en" if all(ord(c) < 128 or c in "—–·" for c in author_txt) else "ja"
            f_auth = fit_font(author_txt, author_font_type, max_width=inner_w - 40, start_size=26, min_size=20, bold=True)
            ab = f_auth.getbbox(author_txt)
            d.text((inner_x2 - (ab[2] - ab[0]) - ab[0], qy + 6 + en_dy - ab[1]), author_txt, font=f_auth, fill=(*self.theme.text_secondary, en_alpha))

            # Divider & Japanese translation (smooth slide-up + fade-in after 4s!)
            div_y = max(qy + 48, 532)
            if ja_prog > 0.01:
                ja_e = ease_out_cubic(ja_prog)
                ja_alpha = int(round(255 * ja_e))
                ja_dy = int(round((1.0 - ja_e) * 22))
                d.line([(inner_x1, div_y), (inner_x2, div_y)], fill=(*self.theme.card_border_rgba[:3], ja_alpha), width=1)

                f_ja = fit_font(quote.translation_ja, "ja", max_width=inner_w, start_size=32, min_size=20, bold=True)
                ja_lines = wrap_text_to_pixel_width(quote.translation_ja, f_ja, max_width=inner_w, max_lines=3)
                if len(ja_lines) >= 3 and f_ja.size > 24:
                    f_ja = get_font("ja", size=24, bold=True)
                    ja_lines = wrap_text_to_pixel_width(quote.translation_ja, f_ja, max_width=inner_w, max_lines=3)
                jy = div_y + 22
                for ln in ja_lines:
                    jb = f_ja.getbbox(ln)
                    d.text((inner_x1 - jb[0], jy + ja_dy - jb[1]), ln, font=f_ja, fill=(*self.theme.text_primary, ja_alpha))
                    jy += (jb[3] - jb[1]) + 12

                # Vocab / Grammar editorial note pill (smooth slide-up + fade-in after 7s!)
                if quote.vocab_note and note_prog > 0.01:
                    nt_e = ease_out_cubic(note_prog)
                    nt_alpha = int(round(255 * nt_e))
                    nt_dy = int(round((1.0 - nt_e) * 18))
                    note_txt = f"KEY POINT:  {quote.vocab_note}"
                    f_note = fit_font(note_txt, "ja", max_width=inner_w - 64, start_size=22, min_size=17, bold=False)
                    nb = f_note.getbbox(note_txt)
                    nh = nb[3] - nb[1]
                    ny1 = min(jy + 14, 766) + nt_dy
                    d.rounded_rectangle(
                        [inner_x1, ny1, inner_x2, ny1 + nh + 22],
                        radius=14,
                        fill=(*self.theme.card_secondary_rgba[:3], int(round(self.theme.card_secondary_rgba[3] * nt_e))),
                        outline=(*self.theme.card_border_rgba[:3], int(round(self.theme.card_border_rgba[3] * nt_e))),
                        width=1,
                    )
                    d.text((inner_x1 + 24 - nb[0], ny1 + 11 - nb[1]), note_txt, font=f_note, fill=(*self.theme.text_secondary, nt_alpha))
            else:
                f_wait = get_font("ja", size=22, bold=False)
                d.text((inner_x1, div_y + 26), "まずは英文をそのまま味わってみよう…（まもなく和訳を表示）", font=f_wait, fill=(*self.theme.text_muted, 210))
        else:
            f_rest = get_font("ja", size=54, bold=True)
            d.text((inner_x1, 490), "少し目を閉じて、深呼吸しましょう。", font=f_rest, fill=(*self.theme.text_primary, 255))

        # Bottom Now Playing strip inside break card
        f_np = get_font("en", size=20, bold=False)
        d.text((inner_x1, 846), f"BREAK SOUND  ·  {track_name}", font=f_np, fill=(*self.theme.text_muted, 255))

        f_rest_tip = get_font("ja", size=20, bold=False)
        tip = "水分補給・ストレッチで脳をリフレッシュ"
        tb = f_rest_tip.getbbox(tip)
        d.text((inner_x2 - (tb[2] - tb[0]) - tb[0], 846 - tb[1]), tip, font=f_rest_tip, fill=(*self.theme.text_muted, 255))

        return Image.alpha_composite(canvas, layer)

    def _draw_circular_timer(
        self,
        frame: Image.Image,
        draw: ImageDraw.ImageDraw,
        cx: int,
        cy: int,
        radius: int,
        progress: float,
        remaining_sec: int,
        ring_color: Tuple[int, int, int],
    ):
        """Draw crisp 2x supersampled anti-aliased circular progress ring + leading tip dot + tabular timer."""
        pad = 24
        sz = (radius + pad) * 2
        ss = 2
        hi_sz = sz * ss
        hi_c = hi_sz // 2
        hi_r = radius * ss
        hi_bbox = [hi_c - hi_r, hi_c - hi_r, hi_c + hi_r, hi_c + hi_r]

        ring_hi = Image.new("RGBA", (hi_sz, hi_sz), (0, 0, 0, 0))
        rd = ImageDraw.Draw(ring_hi)
        rd.arc(hi_bbox, start=0, end=360, fill=(*self.theme.ring_track_rgba[:3], 255), width=14 * ss)

        sweep = max(0.0, min(360.0, progress * 360.0))
        if sweep >= 0.5:
            rd.arc(hi_bbox, start=-90, end=-90 + sweep, fill=(*ring_color, 255), width=16 * ss)

        angle_rad = math.radians(-90.0 + sweep)
        tip_r = (radius - 7) * ss
        tx = int(round(hi_c + tip_r * math.cos(angle_rad)))
        ty = int(round(hi_c + tip_r * math.sin(angle_rad)))
        rd.ellipse([tx - 11 * ss, ty - 11 * ss, tx + 11 * ss, ty + 11 * ss], fill=(*ring_color, 255))
        rd.ellipse([tx - 5 * ss, ty - 5 * ss, tx + 5 * ss, ty + 5 * ss], fill=(*self.theme.accent_text, 255))

        ring_aa = ring_hi.resize((sz, sz), Image.Resampling.LANCZOS)
        frame.paste(ring_aa, (cx - sz // 2, cy - sz // 2), ring_aa)

        # Rock-solid tabular countdown digits (zero horizontal jitter when seconds change)
        t_str = format_mmss(remaining_sec)
        f_time = get_font("en", size=120, bold=True)
        _draw_tabular_mmss(draw, cx, cy - 16, t_str, f_time, self.theme.text_primary)

        f_cap = get_font("en", size=22, bold=True)
        cap = "REMAINING"
        cb = f_cap.getbbox(cap)
        draw.text((cx - (cb[2] - cb[0]) // 2 - cb[0], cy + 72 - cb[1]), cap, font=f_cap, fill=self.theme.text_muted)

    def _draw_bottom_timeline(self, draw: ImageDraw.ImageDraw, sec: int):
        bar_x1, bar_x2 = 72, self.width - 72
        bar_y1, bar_y2 = 988, 1004
        bar_w = bar_x2 - bar_x1
        total = max(1, self.plan.total_duration_sec)

        # Background track
        draw.rounded_rectangle([bar_x1, bar_y1, bar_x2, bar_y2], radius=8, fill=self.theme.bar_track_rgba[:3])

        # Segment markers + elapsed fill
        cur_x = bar_x1 + int(round((min(sec, total) / total) * bar_w))
        if cur_x > bar_x1 + 4:
            draw.rounded_rectangle([bar_x1, bar_y1, cur_x, bar_y2], radius=8, fill=self.theme.accent)

        # Subtle dividers between focus/break phases
        for seg in self.plan.segments[1:]:
            sx = bar_x1 + int(round((seg.start_sec / total) * bar_w))
            draw.line([(sx, bar_y1 - 3), (sx, bar_y2 + 3)], fill=self.theme.text_primary, width=2)

        # Elapsed / Total label
        f_sm = get_font("en", size=20, bold=False)
        elapsed_str = f"{format_mmss(sec)} / {format_mmss(total)}"
        eb = f_sm.getbbox(elapsed_str)
        draw.text((bar_x2 - (eb[2] - eb[0]) - eb[0], 1012 - eb[1]), elapsed_str, font=f_sm, fill=self.theme.text_secondary)

    def _blend_rgb(self, fg: Tuple[int, int, int], alpha: float) -> Tuple[int, int, int]:
        bg = self.theme.card_bg_rgba[:3]
        a = max(0.0, min(1.0, alpha))
        return tuple(int(round(bg[i] * (1.0 - a) + fg[i] * a)) for i in range(3))

    def _draw_vocab_dynamic(
        self,
        draw: ImageDraw.ImageDraw,
        vocab: FocusVocabSlot,
        t: float,
        reveal_delay_sec: float = 3.0,
    ):
        """Draw smooth slide-up + fade-in English headword, 3s quiz mask -> animated Japanese meaning, & progress bar."""
        card_x1, card_x2 = 876, 1794
        card_w = card_x2 - card_x1
        elapsed_card = max(0.0, t - float(vocab.start_sec))
        card_dur = max(1.0, float(vocab.end_sec - vocab.start_sec))

        # 1. Animated English headword + expanding accent underline (0.0s -> 0.65s enter, last 0.5s gentle exit)
        exit_rem = max(0.0, card_dur - elapsed_card)
        exit_e = ease_in_out_sine(min(1.0, exit_rem / 0.5)) if exit_rem < 0.5 else 1.0
        exit_dy = int(round(-(1.0 - exit_e) * 12))

        w_e = ease_out_cubic(min(1.0, elapsed_card / 0.65)) * exit_e
        w_dy = int(round((1.0 - ease_out_cubic(min(1.0, elapsed_card / 0.65))) * 24)) + exit_dy
        f_word = fit_font(vocab.word, "en", max_width=card_w, start_size=104, min_size=52, bold=True)
        wb = f_word.getbbox(vocab.word)
        wh = wb[3] - wb[1]
        draw.text((card_x1 - wb[0], 294 + w_dy - wb[1]), vocab.word, font=f_word, fill=self._blend_rgb(self.theme.text_primary, w_e))

        rule_y = 294 + wh + 34
        rule_w = max(8, int(round(110 * w_e)))
        draw.line([(card_x1, rule_y), (card_x1 + rule_w, rule_y)], fill=self._blend_rgb(self.theme.accent, w_e), width=4)
        my = rule_y + 32

        # 2. 3-second active-recall veil (gentle exit 2.65s->3.0s) -> smooth slide-up + fade-in Japanese meaning
        if elapsed_card < reveal_delay_sec:
            rem_reveal = max(1, int(math.ceil(reveal_delay_sec - elapsed_card)))
            mask_exit = ease_in_out_sine(min(1.0, (reveal_delay_sec - elapsed_card) / 0.35)) if (reveal_delay_sec - elapsed_card) < 0.35 else 1.0
            veil_alpha = w_e * mask_exit
            draw.rounded_rectangle(
                [card_x1, my + w_dy // 2, card_x1 + 540, my + 78 + w_dy // 2],
                radius=16,
                fill=self._blend_rgb(self.theme.card_secondary_rgba[:3], veil_alpha),
                outline=self._blend_rgb(self.theme.card_border_rgba[:3], veil_alpha),
                width=2,
            )
            f_quiz = get_font("ja", size=28, bold=True)
            q_txt = f"意味を思い浮かべて…   {rem_reveal}"
            qb = f_quiz.getbbox(q_txt)
            draw.text(
                (card_x1 + 28 - qb[0], my + w_dy // 2 + 39 - (qb[3] - qb[1]) // 2 - qb[1]),
                q_txt,
                font=f_quiz,
                fill=self._blend_rgb(self.theme.text_secondary, veil_alpha),
            )
            for dot_i in range(int(reveal_delay_sec)):
                dx = card_x1 + 448 + dot_i * 26
                dy = my + w_dy // 2 + 39
                dot_c = self.theme.accent if dot_i < rem_reveal else self.theme.bar_track_rgba[:3]
                draw.ellipse([dx - 7, dy - 7, dx + 7, dy + 7], fill=self._blend_rgb(dot_c, veil_alpha))
        else:
            m_in = ease_out_cubic(min(1.0, (elapsed_card - reveal_delay_sec) / 0.65))
            m_e = m_in * exit_e
            m_dy = int(round((1.0 - m_in) * 22)) + exit_dy
            clean_meaning = sanitize_editorial_text(vocab.meaning_ja)
            f_mean = fit_font(clean_meaning, "ja", max_width=card_w, start_size=44, min_size=28, bold=True)
            mean_lines = wrap_text_to_pixel_width(clean_meaning, f_mean, max_width=card_w, max_lines=3)
            text_c = self._blend_rgb(self.theme.text_secondary, m_e)

            cur_y = my + 2 + m_dy
            for ln in mean_lines:
                mlb = f_mean.getbbox(ln)
                draw.text((card_x1 - mlb[0], cur_y - mlb[1]), ln, font=f_mean, fill=text_c)
                cur_y += (mlb[3] - mlb[1]) + 22

        # 3. Sleek per-word progress bar along bottom edge of vocab card
        bar_y1, bar_y2 = 666, 672
        draw.rounded_rectangle([card_x1, bar_y1, card_x2, bar_y2], radius=3, fill=self.theme.bar_track_rgba[:3])
        prog_w = int(round((min(elapsed_card + 0.5, card_dur) / card_dur) * card_w))
        if prog_w > 6:
            draw.rounded_rectangle([card_x1, bar_y1, card_x1 + prog_w, bar_y2], radius=3, fill=self.theme.accent)

    def _draw_breathing_dot(self, draw: ImageDraw.ImageDraw, sec: int, color: Tuple[int, int, int]):
        """Subtle breathing status dot in header so the screen feels gently alive."""
        pulse = 0.5 + 0.5 * math.sin(sec * 1.4)
        r = 5 + int(round(pulse * 2))
        c_bg = self.theme.card_bg_rgba[:3]
        blended = tuple(int(c_bg[i] * (1.0 - (0.45 + 0.55 * pulse)) + color[i] * (0.45 + 0.55 * pulse)) for i in range(3))
        draw.ellipse([86 - r, 76 - r, 86 + r, 76 + r], fill=blended)

    def _render_raw_frame(self, t: float) -> Image.Image:
        """Render the phase frame at timestamp `t` (supports fractional seconds for smooth text animations)."""
        sec = int(t)
        seg = self.plan.segment_at(sec)
        track_name = self._now_playing_at(sec)

        if seg.phase == "intro":
            cache_key = ("intro", track_name)
            if self._static_cache_key != cache_key or self._static_cache_img is None:
                self._static_cache_img = self._build_intro_static(seg, track_name).convert("RGB")
                self._static_cache_key = cache_key

            frame = self._static_cache_img.copy()
            draw = ImageDraw.Draw(frame)

            elapsed = max(0, sec - seg.start_sec)
            remaining = max(0, seg.end_sec - sec)
            progress = elapsed / max(1, seg.duration_sec)

            # Giant centered tabular countdown + sleek horizontal bar
            f_big = get_font("en", size=176, bold=True)
            _draw_tabular_mmss(draw, self.width // 2, 466, format_mmss(remaining), f_big, self.theme.text_primary)

            bx1, bx2 = self.width // 2 - 300, self.width // 2 + 300
            by1, by2 = 592, 606
            draw.rounded_rectangle([bx1, by1, bx2, by2], radius=6, fill=self.theme.bar_track_rgba[:3])
            fill_x = bx1 + int(round(progress * (bx2 - bx1)))
            if fill_x > bx1 + 4:
                draw.rounded_rectangle([bx1, by1, fill_x, by2], radius=6, fill=self.theme.ring_fill_break)

            self._draw_bottom_timeline(draw, sec)
            return frame

        if seg.phase == "focus":
            vocab = self.plan.vocab_at(sec)
            cache_key = ("focus", seg.session_index, vocab.no if vocab else None, track_name)
            if self._static_cache_key != cache_key or self._static_cache_img is None:
                self._static_cache_img = self._build_focus_static(seg, vocab, track_name).convert("RGB")
                self._static_cache_key = cache_key

            frame = self._static_cache_img.copy()
            draw = ImageDraw.Draw(frame)

            elapsed = max(0, sec - seg.start_sec)
            remaining = max(0, seg.end_sec - sec)
            progress = elapsed / max(1, seg.duration_sec)
            self._draw_circular_timer(
                frame,
                draw,
                cx=(72 + 780) // 2,
                cy=546,
                radius=224,
                progress=progress,
                remaining_sec=remaining,
                ring_color=self.theme.ring_fill_focus,
            )
            if vocab:
                self._draw_vocab_dynamic(draw, vocab, t, reveal_delay_sec=3.0)
            self._draw_breathing_dot(draw, sec, self.theme.ring_fill_focus)
            self._draw_bottom_timeline(draw, sec)
            return frame

        # --- BREAK PHASE ---
        review = self.plan.review_at(sec)
        if review is not None:
            session_revs = [r for r in self.plan.break_reviews if r.session_index == seg.session_index]
            r_idx = (session_revs.index(review) + 1) if review in session_revs else 1
            cache_key = ("break_review", seg.session_index, review.no, r_idx, track_name)
            if self._static_cache_key != cache_key or self._static_cache_img is None:
                self._static_cache_img = self._build_break_review_static(seg, review, r_idx, track_name).convert("RGB")
                self._static_cache_key = cache_key

            frame = self._static_cache_img.copy()
            draw = ImageDraw.Draw(frame)

            remaining = max(0, seg.end_sec - sec)
            f_btime = get_font("en", size=32, bold=True)
            draw.rounded_rectangle([1330, 260, 1630, 312], radius=16, fill=self.theme.ring_fill_break)
            lb = f_btime.getbbox("BREAK")
            draw.text((1352 - lb[0], 272 - lb[1]), "BREAK", font=f_btime, fill=self.theme.accent_text)
            _draw_tabular_mmss(draw, 1552, 286, format_mmss(remaining), f_btime, self.theme.accent_text)

            self._draw_break_review_dynamic(draw, review, t)
            self._draw_breathing_dot(draw, sec, self.theme.ring_fill_break)
            self._draw_bottom_timeline(draw, sec)
            return frame

        quote = self.plan.quote_at(sec)
        elapsed_q = max(0.0, t - float(quote.start_sec)) if quote else 99.0
        en_prog = round(min(1.0, elapsed_q / 0.7), 2)
        ja_prog = round(max(0.0, min(1.0, (elapsed_q - 4.0) / 0.6)), 2)
        note_prog = round(max(0.0, min(1.0, (elapsed_q - 7.0) / 0.6)), 2)

        cache_key = ("break", seg.session_index, quote.quote_id if quote else None, en_prog, ja_prog, note_prog, track_name)
        if self._static_cache_key != cache_key or self._static_cache_img is None:
            self._static_cache_img = self._build_break_static(
                seg, quote, track_name, en_prog=en_prog, ja_prog=ja_prog, note_prog=note_prog
            ).convert("RGB")
            self._static_cache_key = cache_key

        frame = self._static_cache_img.copy()
        draw = ImageDraw.Draw(frame)

        remaining = max(0, seg.end_sec - sec)
        f_btime = get_font("en", size=32, bold=True)
        draw.rounded_rectangle([1402, 248, 1704, 300], radius=16, fill=self.theme.ring_fill_break)
        lbl_txt = "BREAK"
        lb = f_btime.getbbox(lbl_txt)
        draw.text((1424 - lb[0], 260 - lb[1]), lbl_txt, font=f_btime, fill=self.theme.accent_text)
        _draw_tabular_mmss(draw, 1624, 274, format_mmss(remaining), f_btime, self.theme.accent_text)

        if quote:
            q_dur = max(1.0, float(quote.end_sec - quote.start_sec))
            qx1, qx2 = 228, 1704
            draw.rounded_rectangle([qx1, 878, qx2, 883], radius=2, fill=self.theme.bar_track_rgba[:3])
            qw = int(round((min(elapsed_q + 0.5, q_dur) / q_dur) * (qx2 - qx1)))
            if qw > 6:
                draw.rounded_rectangle([qx1, 878, qx1 + qw, 883], radius=2, fill=self.theme.ring_fill_break)

        self._draw_breathing_dot(draw, sec, self.theme.ring_fill_break)
        self._draw_bottom_timeline(draw, sec)
        return frame

    def _build_phase_transition_card(self, seg: PhaseSegment, anim_prog: float = 1.0) -> Image.Image:
        """Full-screen cinematic phase title bumper with expanding accent rule & smooth rise."""
        base = self._base_canvases.get(seg.phase, self._base_canvases["focus"]).copy()
        veil = Image.new("RGBA", base.size, (12, 14, 20, 168))
        canvas = Image.alpha_composite(base, veil)

        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        cx, cy = self.width // 2, self.height // 2

        e = ease_out_cubic(max(0.0, min(1.0, anim_prog)))
        dy = int(round((1.0 - e) * 26))
        a_full = int(round(255 * e))

        if seg.phase == "focus":
            eyebrow = f"SESSION  {seg.session_index}  /  {seg.total_sessions}"
            big_title = "FOCUS TIME"
            ja_sub = "集中タイム開始  —  自分のペースで進めよう"
            accent_c = (245, 200, 105, a_full)
        else:
            eyebrow = f"SESSION  {seg.session_index}  COMPLETE"
            big_title = "BREAK TIME"
            ja_sub = "休憩タイム  —  深呼吸して英語の名言でリフレッシュ"
            accent_c = (144, 206, 184, a_full)

        f_eye = get_font("en", size=34, bold=True)
        eb = f_eye.getbbox(eyebrow)
        d.text((cx - (eb[2] - eb[0]) // 2 - eb[0], cy - 172 + dy // 2 - eb[1]), eyebrow, font=f_eye, fill=accent_c)

        # Smoothly expanding horizontal accent rule
        half_w = max(12, int(round(136 * e)))
        d.rounded_rectangle([cx - half_w, cy - 114, cx + half_w, cy - 108], radius=3, fill=accent_c)

        # Giant unmistakably large phase title
        f_big = get_font("en", size=152, bold=True)
        bb = f_big.getbbox(big_title)
        bw, bh = bb[2] - bb[0], bb[3] - bb[1]
        d.text((cx - bw // 2 - bb[0] + 4, cy - bh // 2 - 14 + dy - bb[1] + 6), big_title, font=f_big, fill=(0, 0, 0, int(round(160 * e))))
        d.text((cx - bw // 2 - bb[0], cy - bh // 2 - 14 + dy - bb[1]), big_title, font=f_big, fill=(255, 255, 255, a_full))

        f_ja = get_font("ja", size=38, bold=True)
        jb = f_ja.getbbox(ja_sub)
        d.text((cx - (jb[2] - jb[0]) // 2 - jb[0], cy + 106 + dy - jb[1]), ja_sub, font=f_ja, fill=(235, 233, 228, int(round(245 * e))))

        return Image.alpha_composite(canvas, layer).convert("RGB")

    def _is_animating_at(self, t: float) -> bool:
        """Return True during active sub-second text/phase animation windows (aligned cleanly to integer seconds)."""
        if t < 1.0 or t >= float(self.plan.total_duration_sec) - 2.0:
            return True
        sec = int(t)
        seg = self.plan.segment_at(sec)
        seg_idx = self.plan.segments.index(seg)
        offset = t - float(seg.start_sec)

        if seg_idx > 0 and offset < 2.0:
            return True

        if seg.phase == "focus":
            vocab = self.plan.vocab_at(sec)
            if vocab:
                ec = t - float(vocab.start_sec)
                cdur = float(vocab.end_sec - vocab.start_sec)
                if ec < 1.0 or (2.0 <= ec < 4.0) or (cdur - ec) < 1.0:
                    return True
        elif seg.phase == "break":
            review = self.plan.review_at(sec)
            if review:
                er = t - float(review.start_sec)
                if er < 1.0 or (2.5 <= er < 4.0):
                    return True
            quote = self.plan.quote_at(sec)
            if quote:
                eq = t - float(quote.start_sec)
                if eq < 1.0 or (4.0 <= eq < 5.0) or (7.0 <= eq < 8.0):
                    return True
        return False

    def render_frame_at(self, t: float) -> Image.Image:
        """Render a single 1920x1080 RGB frame at fractional timestamp `t` with smooth phase & text transitions."""
        sec = int(t)
        seg = self.plan.segment_at(sec)
        seg_idx = self.plan.segments.index(seg)
        raw_frame = self._render_raw_frame(t)

        # Graceful 0.8s opening fade-in and 1.5s closing fade-out to deep charcoal
        if t < 0.8:
            black = Image.new("RGB", raw_frame.size, (12, 14, 18))
            return fast_blend_rgb(black, raw_frame, ease_in_out_sine(t / 0.8))
        rem_total = float(self.plan.total_duration_sec) - t
        if rem_total < 1.5:
            black = Image.new("RGB", raw_frame.size, (12, 14, 18))
            return fast_blend_rgb(black, raw_frame, ease_in_out_sine(max(0.0, rem_total) / 1.5))

        if sec == seg.end_sec - 1:
            self._last_phase_end_frame = raw_frame
            self._last_rendered_seg_idx = seg_idx
            return raw_frame

        offset = t - float(seg.start_sec)
        if seg_idx > 0 and offset < 1.8:
            bumper = self._build_phase_transition_card(seg, anim_prog=min(1.0, offset / 0.65))
            if offset < 0.35:
                prev_f = self._last_phase_end_frame or self._render_raw_frame(float(max(0, seg.start_sec - 1)))
                return fast_blend_rgb(prev_f, bumper, ease_in_out_sine(offset / 0.35))
            if offset < 1.0:
                return bumper
            return fast_blend_rgb(bumper, raw_frame, ease_in_out_sine((offset - 1.0) / 0.8))

        return raw_frame

    def render_frame_bytes_at(self, t: float) -> bytes:
        """Return RGB24 bytes at fractional timestamp `t`, reusing cached bytes on static sub-frames."""
        sec = int(t)
        if not self._is_animating_at(t):
            key = ("static", sec)
            if self._last_bytes_key == key and self._last_bytes_val is not None:
                return self._last_bytes_val
            val = self.render_frame_at(t).tobytes()
            self._last_bytes_key = key
            self._last_bytes_val = val
            return val

        val = self.render_frame_at(t).tobytes()
        self._last_bytes_key = None
        self._last_bytes_val = None
        return val

    def render_frame_yuv420p_bytes_at(self, t: float) -> bytes:
        """Return planar YUV420P bytes at fractional timestamp `t`, reusing cached bytes on static sub-frames."""
        sec = int(t)
        if not self._is_animating_at(t):
            key = ("static_yuv420p", sec)
            if self._last_bytes_key == key and self._last_bytes_val is not None:
                return self._last_bytes_val
            val = rgb_image_to_yuv420p_bytes(self.render_frame_at(t))
            self._last_bytes_key = key
            self._last_bytes_val = val
            return val

        val = rgb_image_to_yuv420p_bytes(self.render_frame_at(t))
        self._last_bytes_key = None
        self._last_bytes_val = None
        return val

    def render_frame(self, sec: int) -> Image.Image:
        """Backwards-compatible integer-second frame renderer."""
        return self.render_frame_at(float(sec))
