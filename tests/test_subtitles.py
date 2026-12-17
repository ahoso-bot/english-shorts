"""Tests for ASS subtitle generator."""

import unittest
from pathlib import Path

from src.subtitles.ass_generator import ASSGenerator, format_ass_time, split_text_lines
from src.config import config


class TestSubtitles(unittest.TestCase):
    def test_format_ass_time(self):
        self.assertEqual(format_ass_time(0.0), "0:00:00.00")
        self.assertEqual(format_ass_time(1.234), "0:00:01.23")
        self.assertEqual(format_ass_time(65.5), "0:01:05.50")
        self.assertEqual(format_ass_time(3661.05), "1:01:01.05")

    def test_split_text_lines(self):
        short_text = "短いテキストです"
        self.assertEqual(split_text_lines(short_text), short_text)

        long_text = "正解は、「これは自分自身のためにできる、最低限のことだ」です！"
        split = split_text_lines(long_text)
        self.assertIn("\\N", split)

    def test_generate_ass_file(self):
        gen = ASSGenerator()
        events = [
            {
                "start": 0.0,
                "end": 3.5,
                "text": "This is the least you can do to help yourself.",
                "style": "EnglishPronounce",
            },
            {
                "start": 3.5,
                "end": 7.0,
                "text": "これは自分自身のためにできる最低限のことだ。",
                "style": "Narration",
                "highlight": "最低限",
            },
        ]
        out_file = config.subtitles_dir / "test_output.ass"
        try:
            res_path = gen.generate(events, out_file)
            self.assertTrue(res_path.exists())
            content = res_path.read_text(encoding="utf-8")
            self.assertIn("[Script Info]", content)
            self.assertIn("[V4+ Styles]", content)
            self.assertIn("PlayResX: 1080", content)
            self.assertIn("Dialogue: 0,0:00:00.00,0:00:03.50,EnglishPronounce", content)
            self.assertIn("Dialogue: 0,0:00:03.50,0:00:07.00,Narration", content)
            self.assertIn("{\\c&H0000D7FF\\}最低限{\\r}", content)
        finally:
            if out_file.exists():
                out_file.unlink()


if __name__ == "__main__":
    unittest.main()
