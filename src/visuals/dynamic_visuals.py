"""High-stimulus dynamic visual renderer for high-retention YouTube Shorts."""

import logging
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image, ImageDraw, ImageFont

from src.visuals.background import (
    WIDTH,
    HEIGHT,
    create_gradient_background,
    draw_rounded_card,
    draw_badge,
    get_font,
)

logger = logging.getLogger(__name__)


class DynamicVisualRenderer:
    """Renders bold, high-contrast, kinetic visual cards tailored for mobile shorts."""

    def __init__(self):
        # Massive fonts for smartphone readability
        self.font_hero = get_font("ja", size=78, bold=True)
        self.font_hero_en = get_font("en", size=72, bold=True)
        self.font_giant = get_font("ja", size=92, bold=True)
        self.font_giant_en = get_font("en", size=84, bold=True)
        self.font_title = get_font("ja", size=54, bold=True)
        self.font_sub = get_font("ja", size=42, bold=False)
        self.font_badge = get_font("ja", size=32, bold=True)
        self.font_small = get_font("ja", size=30, bold=False)

    def render_beat(
        self,
        beat: Dict[str, Any],
        script: Dict[str, Any],
        output_path: Path,
    ) -> Path:
        """Render a single visual beat frame."""
        beat_type = beat.get("type", "beat")
        beat_id = beat.get("beat_id", 1)
        total_beats = len(script.get("beats", []))

        # Base background with subtle tech glow
        img = create_gradient_background(
            top_color=(6, 10, 24),
            bottom_color=(14, 22, 48),
        )
        draw = ImageDraw.Draw(img)

        # 1. Top status header
        self._draw_top_hud(draw, beat_id, total_beats, beat.get("learning_objective", "英語構文"))

        # 2. Main Center Stage based on beat_type
        if beat_type == "hook":
            self._render_hook_beat(draw, beat)
        elif beat_type == "target_read":
            self._render_target_read_beat(draw, beat, script)
        elif "word_focus" in beat_type:
            self._render_word_focus_beat(draw, beat)
        elif "word_meaning" in beat_type:
            self._render_word_meaning_beat(draw, beat)
        elif "syntax" in beat_type:
            self._render_syntax_beat(draw, beat)
        elif beat_type == "full_translation":
            self._render_translation_beat(draw, beat)
        elif beat_type in ["takeaway", "summary"]:
            self._render_takeaway_beat(draw, beat)
        elif beat_type == "outro_reading":
            self._render_outro_beat(draw, beat, script)
        else:
            self._render_default_beat(draw, beat)

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(output_path, format="PNG")
        logger.debug("Rendered beat %d frame: %s", beat_id, output_path)
        return output_path

    def _draw_top_hud(self, draw: ImageDraw.ImageDraw, current: int, total: int, objective: str):
        """Draw streamlined top HUD bar."""
        # Top category pill
        draw_badge(draw, 70, 130, "⚡ 30秒 英語マスター", self.font_badge, bg_color=(0, 191, 255), text_color=(10, 16, 34))

        # Step count
        draw_badge(draw, 820, 130, f"{current}/{total}", self.font_badge, bg_color=(36, 50, 84), text_color=(255, 255, 255))

        # Progress bar line
        progress = current / max(1, total)
        bar_w = int(940 * progress)
        draw.line([(70, 205), (1010, 205)], fill=(36, 50, 84), width=6)
        draw.line([(70, 205), (70 + bar_w, 205)], fill=(0, 250, 154), width=6)

    def _render_hook_beat(self, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        """Render high-energy opening hook."""
        # Eye-catching warning / challenge badge
        draw_badge(draw, 70, 360, "🔥 1秒で挑戦！", self.font_hero, bg_color=(255, 69, 0), text_color=(255, 255, 255), pad_x=32, pad_y=16)

        # Huge center question
        draw_rounded_card(draw, (70, 520, 1010, 1180), radius=36, fill=(20, 30, 56, 250), outline=(255, 215, 0), width=4)
        draw.text((120, 620), "この英文、", font=self.font_giant, fill=(255, 255, 255))
        draw.text((120, 760), "正しく訳せる？", font=self.font_giant, fill=(255, 215, 0))

        # Sub prompt
        draw_rounded_card(draw, (120, 950, 960, 1080), radius=20, fill=(10, 16, 34, 230), outline=(0, 191, 255), width=2)
        draw.text((160, 990), "直訳すると意味を誤解する代表格！", font=self.font_sub, fill=(0, 191, 255))

    def _render_target_read_beat(self, draw: ImageDraw.ImageDraw, beat: Dict[str, Any], script: Dict[str, Any]):
        """Render target sentence listening card."""
        sentence = script.get("sentence", beat.get("displayed_text", ""))

        draw_badge(draw, 70, 340, "🎧 リスニング＆チェック", self.font_badge, bg_color=(0, 191, 255), text_color=(10, 16, 34))

        # Target card
        draw_rounded_card(draw, (70, 430, 1010, 1220), radius=36, fill=(22, 34, 64, 255), outline=(0, 191, 255), width=4)

        # Word wrap sentence
        words = sentence.split()
        line1 = " ".join(words[:4])   # "This is the least"
        line2 = " ".join(words[4:7])   # "you can do"
        line3 = " ".join(words[7:])    # "to help yourself."

        draw.text((120, 540), line1, font=self.font_hero_en, fill=(255, 215, 0))
        draw.text((120, 660), line2, font=self.font_hero_en, fill=(255, 255, 255))
        draw.text((120, 780), line3, font=self.font_hero_en, fill=(0, 250, 154))

        # Bottom hint
        draw_rounded_card(draw, (120, 960, 960, 1120), radius=20, fill=(14, 20, 40, 240), outline=(44, 62, 107))
        draw.text((160, 1015), "頭の中で日本語にしてみて！", font=self.font_sub, fill=(176, 196, 222))

    def _render_word_focus_beat(self, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        """Render single keyword focus beat (e.g. the least or help yourself)."""
        displayed = beat.get("displayed_text", "")
        sub = beat.get("sub_text", "")

        draw_badge(draw, 70, 330, "🔍 ここに着目！", self.font_title, bg_color=(255, 215, 0), text_color=(10, 16, 34), pad_x=28, pad_y=14)

        draw_rounded_card(draw, (70, 480, 1010, 1200), radius=36, fill=(20, 30, 58, 255), outline=(255, 107, 107), width=4)

        lines = displayed.split("\n")
        y = 600
        for idx, line in enumerate(lines):
            color = (255, 215, 0) if idx == 0 else (255, 255, 255)
            font = self.font_giant_en if any(c.isascii() and c.isalpha() for c in line) else self.font_giant
            draw.text((120, y), line, font=font, fill=color)
            y += 130

        if sub:
            draw_rounded_card(draw, (120, 980, 960, 1110), radius=20, fill=(10, 16, 34, 240), outline=(44, 62, 107))
            draw.text((160, 1025), sub, font=self.font_sub, fill=(0, 191, 255))

    def _render_word_meaning_beat(self, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        """Render clarified word meaning with high visual reward."""
        displayed = beat.get("displayed_text", "")
        sub = beat.get("sub_text", "")

        draw_badge(draw, 70, 330, "💡 意味の正解！", self.font_title, bg_color=(0, 250, 154), text_color=(10, 16, 34), pad_x=28, pad_y=14)

        draw_rounded_card(draw, (70, 480, 1010, 1200), radius=36, fill=(24, 38, 72, 255), outline=(0, 250, 154), width=4)

        lines = displayed.split("\n")
        y = 590
        for idx, line in enumerate(lines):
            color = (0, 191, 255) if idx == 0 else (255, 215, 0)
            font = self.font_giant if not line.startswith("=") else self.font_giant
            draw.text((120, y), line, font=font, fill=color)
            y += 140

        if sub:
            draw_rounded_card(draw, (120, 980, 960, 1110), radius=20, fill=(10, 16, 34, 240), outline=(44, 62, 107))
            draw.text((160, 1025), sub, font=self.font_sub, fill=(255, 255, 255))

    def _render_syntax_beat(self, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        """Render crisp syntax architecture breakdown."""
        displayed = beat.get("displayed_text", "")
        sub = beat.get("sub_text", "")

        draw_badge(draw, 70, 320, "📐 構文の解剖", self.font_title, bg_color=(0, 191, 255), text_color=(10, 16, 34), pad_x=28, pad_y=14)

        draw_rounded_card(draw, (70, 460, 1010, 1240), radius=36, fill=(20, 32, 60, 255), outline=(0, 191, 255), width=3)

        lines = displayed.split("\n")
        y = 560
        for idx, line in enumerate(lines):
            if "↑" in line or "修飾" in line:
                color = (0, 250, 154)
                font = self.font_sub
            elif "(S)" in line or "SVC" in line:
                color = (255, 215, 0)
                font = self.font_hero
            else:
                color = (255, 255, 255)
                font = self.font_hero_en if line.isascii() else self.font_hero
            draw.text((120, y), line, font=font, fill=color)
            y += 115

        if sub:
            draw_rounded_card(draw, (120, 1020, 960, 1160), radius=20, fill=(10, 16, 34, 240), outline=(44, 62, 107))
            draw.text((160, 1065), sub, font=self.font_sub, fill=(176, 196, 222))

    def _render_translation_beat(self, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        """Render complete natural translation with gold celebration frame."""
        draw_badge(draw, 70, 300, "🎉 完全訳はこちら！", self.font_title, bg_color=(255, 215, 0), text_color=(10, 16, 34), pad_x=32, pad_y=16)

        # Celebratory gold double-border card
        draw_rounded_card(draw, (70, 450, 1010, 1260), radius=36, fill=(28, 44, 82, 255), outline=(255, 215, 0), width=5)

        draw.text((120, 540), "「これは自分自身のために", font=self.font_hero, fill=(255, 255, 255))
        draw.text((120, 660), "　できる、最低限のことだ」", font=self.font_hero, fill=(255, 215, 0))

        # Contrast box
        draw_rounded_card(draw, (120, 840, 960, 1180), radius=24, fill=(14, 20, 40, 240), outline=(44, 62, 107))
        draw.text((150, 890), "直訳：自分を助けるためにできる最も少ないこと", font=self.font_sub, fill=(176, 196, 222))
        draw.text((150, 980), "自然な訳：自分自身のためにできる最低限のこと", font=self.font_sub, fill=(0, 250, 154))
        draw.text((150, 1080), "POINT：least を『最低限』と訳すのが極上！", font=self.font_badge, fill=(255, 215, 0))

    def _render_takeaway_beat(self, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        """Render key formula to memorize."""
        draw_badge(draw, 70, 320, "🏆 今日の暗記フレーズ", self.font_title, bg_color=(0, 250, 154), text_color=(10, 16, 34), pad_x=32, pad_y=16)

        draw_rounded_card(draw, (70, 460, 1010, 1220), radius=36, fill=(22, 34, 66, 255), outline=(0, 250, 154), width=4)

        draw.text((120, 570), "the least you can do", font=self.font_hero_en, fill=(255, 215, 0))
        draw.text((120, 700), "＝『最低限できること』", font=self.font_hero, fill=(255, 255, 255))

        draw_rounded_card(draw, (120, 900, 960, 1120), radius=20, fill=(10, 16, 34, 240), outline=(44, 62, 107))
        draw.text((160, 950), "This is the least you can do...", font=self.font_sub, fill=(0, 191, 255))
        draw.text((160, 1020), "丸ごと覚えて会話で使おう！", font=self.font_sub, fill=(255, 255, 255))

    def _render_outro_beat(self, draw: ImageDraw.ImageDraw, beat: Dict[str, Any], script: Dict[str, Any]):
        """Render final shadow listening replay."""
        sentence = script.get("sentence", beat.get("displayed_text", ""))

        draw_badge(draw, 70, 340, "📢 ネイティブ音声で復習", self.font_title, bg_color=(0, 191, 255), text_color=(10, 16, 34), pad_x=28, pad_y=14)

        draw_rounded_card(draw, (70, 480, 1010, 1200), radius=36, fill=(20, 30, 58, 255), outline=(0, 191, 255), width=4)

        words = sentence.split()
        line1 = " ".join(words[:4])
        line2 = " ".join(words[4:7])
        line3 = " ".join(words[7:])

        draw.text((120, 580), line1, font=self.font_hero_en, fill=(255, 215, 0))
        draw.text((120, 690), line2, font=self.font_hero_en, fill=(255, 255, 255))
        draw.text((120, 800), line3, font=self.font_hero_en, fill=(0, 250, 154))

        draw_rounded_card(draw, (120, 980, 960, 1110), radius=20, fill=(10, 16, 34, 240), outline=(44, 62, 107))
        draw.text((160, 1025), "保存して何度もリピートしよう！", font=self.font_sub, fill=(255, 215, 0))

    def _render_default_beat(self, draw: ImageDraw.ImageDraw, beat: Dict[str, Any]):
        """Fallback for generic beat."""
        displayed = beat.get("displayed_text", "")
        sub = beat.get("sub_text", "")

        draw_badge(draw, 70, 320, "English Shorts", self.font_title, bg_color=(0, 191, 255), text_color=(10, 16, 34))
        draw_rounded_card(draw, (70, 460, 1010, 1200), radius=36, fill=(20, 30, 58, 240), outline=(44, 62, 107))
        draw.text((120, 580), displayed, font=self.font_hero, fill=(255, 255, 255))
        if sub:
            draw.text((120, 880), sub, font=self.font_sub, fill=(176, 196, 222))
