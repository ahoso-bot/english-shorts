"""Educational diagram and slide renderer using Pillow."""

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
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


class DiagramRenderer:
    """Renders scene diagram cards for 1080x1920 vertical shorts."""

    def __init__(self):
        self.font_title = get_font("ja", size=48, bold=True)
        self.font_header = get_font("ja", size=38, bold=True)
        self.font_en_large = get_font("en", size=58, bold=True)
        self.font_en_med = get_font("en", size=46, bold=True)
        self.font_ja_large = get_font("ja", size=48, bold=True)
        self.font_ja_med = get_font("ja", size=36, bold=False)
        self.font_badge = get_font("ja", size=28, bold=True)
        self.font_small = get_font("ja", size=28, bold=False)

    def render_scene(self, scene: Dict[str, Any], script: Dict[str, Any], output_path: Path) -> Path:
        """Render a specific scene into a 1080x1920 PNG file."""
        scene_type = scene.get("type", "scene")
        scene_id = scene.get("scene_id", 1)

        img = create_gradient_background()
        draw = ImageDraw.Draw(img)

        # 1. Top Channel Header (y = 130 ~ 210)
        self._draw_top_bar(draw, scene_id, len(script.get("scenes", [])))

        # 2. Main Visual Area based on Scene Type
        if scene_type == "hook":
            self._render_hook(draw, scene, script)
        elif scene_type == "meaning":
            self._render_meaning(draw, scene, script)
        elif scene_type == "key_expressions":
            self._render_key_expressions(draw, scene, script)
        elif scene_type == "syntax_analysis":
            self._render_syntax_analysis(draw, scene, script)
        elif scene_type == "summary":
            self._render_summary(draw, scene, script)
        else:
            self._render_generic(draw, scene, script)

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(output_path, format="PNG")
        logger.info("Rendered scene %d image: %s", scene_id, output_path)
        return output_path

    def _draw_top_bar(self, draw: ImageDraw.ImageDraw, current_scene: int, total_scenes: int):
        """Draw top banner and progress indicator."""
        # Top banner text
        banner_text = "30秒英語構文マスター"
        draw_badge(draw, 70, 140, banner_text, self.font_badge, bg_color=(0, 191, 255), text_color=(10, 16, 34))

        # Scene indicator
        step_text = f"STEP {current_scene}/{total_scenes}"
        draw_badge(draw, 840, 140, step_text, self.font_badge, bg_color=(44, 62, 107), text_color=(255, 255, 255))

        # Thin divider
        draw.line([(70, 220), (1010, 220)], fill=(44, 62, 107, 180), width=2)

    def _render_hook(self, draw: ImageDraw.ImageDraw, scene: Dict[str, Any], script: Dict[str, Any]):
        """Render Scene 1: Hook."""
        sentence = script.get("sentence", "")

        # Header Question
        draw.text((70, 280), "一瞬で読める？重要構文", font=self.font_title, fill=(255, 215, 0))

        # Main Card for English Sentence
        draw_rounded_card(draw, (70, 390, 1010, 800), radius=28, fill=(22, 32, 58, 240), outline=(0, 191, 255, 200), width=3)
        draw_badge(draw, 110, 430, "TARGET SENTENCE", self.font_badge, bg_color=(0, 191, 255), text_color=(10, 16, 34))

        # Multiline English Sentence
        lines = self._wrap_english(sentence, max_words=5)
        curr_y = 520
        for line in lines:
            draw.text((110, curr_y), line, font=self.font_en_large, fill=(255, 255, 255))
            curr_y += 85

        # Sub prompt card
        draw_rounded_card(draw, (70, 860, 1010, 1140), radius=24, fill=(16, 24, 44, 220), outline=(44, 62, 107, 200))
        draw_badge(draw, 110, 900, "QUESTION", self.font_badge, bg_color=(255, 215, 0), text_color=(10, 16, 34))
        draw.text((110, 980), "この文の自然な日本語訳、\nパッと頭に浮かびますか？", font=self.font_ja_large, fill=(255, 255, 255))

    def _render_meaning(self, draw: ImageDraw.ImageDraw, scene: Dict[str, Any], script: Dict[str, Any]):
        """Render Scene 2: Meaning and Natural Translation."""
        sentence = script.get("sentence", "")
        natural = script.get("natural_translation", "これは自分自身のためにできる最低限のことだ。")
        literal = script.get("literal_translation", "これはあなたが自分を助けるためにできる最も少ないことだ。")

        draw.text((70, 280), "全体の意味と自然な訳", font=self.font_title, fill=(255, 215, 0))

        # English Card
        draw_rounded_card(draw, (70, 370, 1010, 560), radius=20, fill=(22, 32, 58, 220))
        draw.text((100, 400), "英文：", font=self.font_badge, fill=(0, 191, 255))
        draw.text((100, 450), sentence, font=self.font_en_med, fill=(255, 255, 255))

        # Natural Translation Card (Large & Highlighted)
        draw_rounded_card(draw, (70, 600, 1010, 980), radius=28, fill=(26, 42, 77, 255), outline=(0, 250, 154, 230), width=3)
        draw_badge(draw, 110, 640, "正解・自然な日本語訳", self.font_badge, bg_color=(0, 250, 154), text_color=(10, 16, 34))

        # Natural text split
        draw.text((110, 730), "「これは自分自身のためにできる", font=self.font_ja_large, fill=(255, 255, 255))
        draw.text((110, 820), "　最低限のことだ」", font=self.font_ja_large, fill=(255, 215, 0))

        # Literal Comparison Card
        draw_rounded_card(draw, (70, 1020, 1010, 1260), radius=20, fill=(16, 24, 44, 220), outline=(44, 62, 107, 180))
        draw.text((110, 1050), "直訳との比較：", font=self.font_badge, fill=(176, 196, 222))
        draw.text((110, 1110), f"直訳：{literal}", font=self.font_ja_med, fill=(176, 196, 222))
        draw.text((110, 1175), "point ──「最も少ない」から「最低限」へ昇華！", font=self.font_small, fill=(0, 191, 255))

    def _render_key_expressions(self, draw: ImageDraw.ImageDraw, scene: Dict[str, Any], script: Dict[str, Any]):
        """Render Scene 3: Key Expressions."""
        draw.text((70, 280), "重要表現 2大ポイント！", font=self.font_title, fill=(255, 215, 0))

        # Point 1 Card: the least
        draw_rounded_card(draw, (70, 380, 1010, 770), radius=24, fill=(22, 32, 58, 240), outline=(0, 191, 255, 200), width=2)
        draw_badge(draw, 110, 420, "POINT 1", self.font_badge, bg_color=(0, 191, 255), text_color=(10, 16, 34))
        draw.text((260, 420), "the least", font=self.font_en_large, fill=(255, 255, 255))
        draw.text((110, 520), "意味：最低限のこと / 少なくともこれだけは", font=self.font_ja_large, fill=(255, 215, 0))
        draw.text((110, 610), "・little (少ない) の最上級 least の名詞用法\n・the least you can do ＝ できる最低限のこと", font=self.font_ja_med, fill=(220, 230, 242))

        # Point 2 Card: help yourself
        draw_rounded_card(draw, (70, 820, 1010, 1230), radius=24, fill=(22, 32, 58, 240), outline=(255, 215, 0, 200), width=2)
        draw_badge(draw, 110, 860, "POINT 2", self.font_badge, bg_color=(255, 215, 0), text_color=(10, 16, 34))
        draw.text((260, 860), "help yourself", font=self.font_en_large, fill=(255, 255, 255))
        draw.text((110, 960), "意味：自分で何とかする / 自立する", font=self.font_ja_large, fill=(0, 250, 154))
        draw.text((110, 1050), "※ 日常会話の「ご自由にどうぞ」ではなく、\n　 文字通り「自分自身を助ける・立ち直る」の意味！", font=self.font_ja_med, fill=(220, 230, 242))

    def _render_syntax_analysis(self, draw: ImageDraw.ImageDraw, scene: Dict[str, Any], script: Dict[str, Any]):
        """Render Scene 4: Syntax & Grammar Breakdown."""
        draw.text((70, 280), "構文解析（文法構造）", font=self.font_title, fill=(255, 215, 0))

        # Syntax Structure Card
        draw_rounded_card(draw, (70, 380, 1010, 1250), radius=28, fill=(22, 32, 58, 250), outline=(0, 191, 255, 220), width=3)
        draw_badge(draw, 110, 420, "SYNTAX BREAKDOWN", self.font_badge, bg_color=(0, 191, 255), text_color=(10, 16, 34))

        # Block 1: Main Clause (SVC)
        draw_badge(draw, 110, 500, "主節：S + V + C", self.font_badge, bg_color=(44, 62, 107), text_color=(255, 255, 255))
        draw.text((110, 560), "This (S)  is (V)  the least (C)", font=self.font_en_med, fill=(255, 215, 0))

        # Block 2: Relative Clause (Omitted that)
        draw.line([(110, 650), (970, 650)], fill=(44, 62, 107, 180), width=2)
        draw_badge(draw, 110, 680, "修飾節：関係代名詞thatの省略", self.font_badge, bg_color=(255, 107, 107), text_color=(255, 255, 255))
        draw.text((110, 740), "the least [ (that) you can do ]", font=self.font_en_med, fill=(255, 255, 255))
        draw.text((110, 810), "↑ 目的格のthatが省略され、the leastを修飾", font=self.font_ja_med, fill=(0, 191, 255))

        # Block 3: Infinitive of Purpose
        draw.line([(110, 890), (970, 890)], fill=(44, 62, 107, 180), width=2)
        draw_badge(draw, 110, 920, "不定詞：副詞的用法（目的）", self.font_badge, bg_color=(0, 250, 154), text_color=(10, 16, 34))
        draw.text((110, 980), "[ to help yourself ]", font=self.font_en_med, fill=(255, 255, 255))
        draw.text((110, 1050), "＝「自分自身を助けるために」", font=self.font_ja_large, fill=(0, 250, 154))
        draw.text((110, 1130), "全体：「自分を助けるためにできる最低限のこと」", font=self.font_ja_med, fill=(220, 230, 242))

    def _render_summary(self, draw: ImageDraw.ImageDraw, scene: Dict[str, Any], script: Dict[str, Any]):
        """Render Scene 5: Summary & Key Takeaway."""
        sentence = script.get("sentence", "")

        draw.text((70, 280), "本日の最重要まとめ！", font=self.font_title, fill=(255, 215, 0))

        # Core Takeaway Card
        draw_rounded_card(draw, (70, 390, 1010, 780), radius=28, fill=(26, 42, 77, 255), outline=(255, 215, 0, 240), width=3)
        draw_badge(draw, 110, 430, "MUST REMEMBER", self.font_badge, bg_color=(255, 215, 0), text_color=(10, 16, 34))
        draw.text((110, 520), "the least you can do", font=self.font_en_large, fill=(255, 255, 255))
        draw.text((110, 620), "＝「最低限できること」", font=self.font_ja_large, fill=(255, 215, 0))

        # Full Sentence Recap Card
        draw_rounded_card(draw, (70, 830, 1010, 1250), radius=24, fill=(22, 32, 58, 240), outline=(0, 191, 255, 200), width=2)
        draw_badge(draw, 110, 870, "FULL SENTENCE RECAP", self.font_badge, bg_color=(0, 191, 255), text_color=(10, 16, 34))
        lines = self._wrap_english(sentence, max_words=5)
        curr_y = 950
        for line in lines:
            draw.text((110, curr_y), line, font=self.font_en_med, fill=(255, 255, 255))
            curr_y += 70

        draw.text((110, curr_y + 10), "これは自分自身のためにできる最低限のことだ。", font=self.font_ja_med, fill=(0, 250, 154))

    def _render_generic(self, draw: ImageDraw.ImageDraw, scene: Dict[str, Any], script: Dict[str, Any]):
        """Fallback for generic scenes."""
        title = scene.get("title", "English Shorts")
        display = scene.get("display", {})
        main_text = display.get("main_text", "")
        sub_text = display.get("sub_text", "")

        draw.text((70, 280), title, font=self.font_title, fill=(255, 215, 0))
        draw_rounded_card(draw, (70, 390, 1010, 1100), radius=28, fill=(22, 32, 58, 240), outline=(0, 191, 255, 200), width=2)
        draw.text((110, 480), main_text, font=self.font_ja_large, fill=(255, 255, 255))
        if sub_text:
            draw.text((110, 700), sub_text, font=self.font_ja_med, fill=(176, 196, 222))

    def _wrap_english(self, text: str, max_words: int = 5) -> List[str]:
        words = text.split()
        lines = []
        for i in range(0, len(words), max_words):
            lines.append(" ".join(words[i : i + max_words]))
        return lines
