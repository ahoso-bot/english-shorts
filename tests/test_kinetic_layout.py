"""Unit tests ensuring long English/Japanese text on answer_reveal never overflows horizontally."""

import unittest
from PIL import Image, ImageDraw

from src.visuals.kinetic_animator import (
    KineticAnimator,
    get_font,
    text_pixel_width,
    wrap_text_to_pixel_width,
)


class TestKineticLayoutOverflow(unittest.TestCase):
    def setUp(self):
        self.anim = KineticAnimator()

    def test_long_answer_main_lines_stay_inside_safe_width(self):
        beat = {
            "type": "answer_reveal",
            "main_lines": [
                ["正解：1. the most challenging things about living abroad in a foreign country", "yellow"],
                ["海外生活で最も大変なことの一つは、友人や家族から遠く離れていることだ。", "white"],
            ],
            "reveal_effect": "frosted_glass",
            "reveal_start_idx": 0,
        }
        layout = self.anim._prepare_beat_layout(beat)
        self.assertGreaterEqual(len(layout["specs"]), 3)
        for sp in layout["specs"]:
            pad = 56 if sp["style"] == "yellow" else 0
            self.assertLessEqual(
                sp["tw"] + pad,
                830,
                f"Line overflowed safe width: {sp['text']} ({sp['tw']}px + {pad}px)",
            )

    def test_long_english_sub_caption_wraps_inside_rules(self):
        img = Image.new("RGB", (self.anim.width, self.anim.height), (244, 242, 236))
        draw = ImageDraw.Draw(img)
        long_sub = (
            "It was held that life was renewed on that day, which was thought magically "
            "to repeat one's actual birth."
        )
        # Should render without raising and wrap cleanly inside 852px
        self.anim._draw_sub_caption(draw, long_sub, y_pos=1340)

        font = get_font("en", size=22, bold=False)
        wrapped = wrap_text_to_pixel_width(long_sub, font, 852, max_lines=3)
        self.assertGreaterEqual(len(wrapped), 2)
        for ln in wrapped:
            self.assertLessEqual(text_pixel_width(ln, font), 852)

    def test_long_top_sentence_card_renders_without_overflow(self):
        img = Image.new("RGB", (self.anim.width, self.anim.height), (244, 242, 236))
        draw = ImageDraw.Draw(img)
        long_sent = (
            "There is more leisure time available today than most people know how to use; "
            "devoting some fraction of this leisure time to continuing education could do much "
            "to raise the level of civilization."
        )
        bottom_y = self.anim._draw_top_editorial_hud(
            draw=draw,
            sentence=long_sent,
            focus_phrase="more leisure time",
            badge_text="TRANSLATION",
            beat_idx=6,
            total_beats=7,
            progress=0.85,
            local_t=1.0,
        )
        self.assertGreater(bottom_y, 260)
        self.assertLess(bottom_y, 460)


if __name__ == "__main__":
    unittest.main()
