"""Unit tests for Japanese TTS pronunciation normalizer and per-video VOICEVOX SpeakerSelector."""

import unittest

from src.metadata_generator import MetadataGenerator
from src.tts.pronunciation import normalize_for_japanese_tts
from src.tts.speaker_selector import SpeakerSelector


class TestPronunciationNormalizer(unittest.TestCase):
    def test_grammar_homographs_read_correctly(self):
        self.assertIn("げんざいけい", normalize_for_japanese_tts("未来でも現在形を使います。"))
        self.assertIn("しんこうけい", normalize_for_japanese_tts("状態動詞は進行形にできません。"))
        self.assertIn("げんざいしんこうけい", normalize_for_japanese_tts("現在進行形は不可です。"))
        self.assertIn("どうしのげんけい", normalize_for_japanese_tts("後ろは動詞の原形が来ます。"))
        self.assertIn("ふかさんめいし", normalize_for_japanese_tts("adviceは不可算名詞です。"))

    def test_english_grammar_formulas_normalized(self):
        out = normalize_for_japanese_tts("allow O to do は、Oが〜するのを許すという意味です。")
        self.assertIn("アラウ、オー、トゥー、ドゥー", out)
        self.assertNotIn("allow", out)

        out2 = normalize_for_japanese_tts("forget to do はこれから〜するのを忘れる。")
        self.assertIn("フォゲット、トゥー、ドゥー", out2)

        out3 = normalize_for_japanese_tts("S + V + O の語順に注目しましょう。")
        self.assertIn("エス", out3)
        self.assertIn("ブイ", out3)
        self.assertIn("オー", out3)


class TestSpeakerSelector(unittest.TestCase):
    def test_rotate_mode_varies_speaker_across_videos(self):
        selector = SpeakerSelector()
        n = len(selector.speakers)
        self.assertGreaterEqual(n, 3)
        picked = [selector.select(sentence=f"Sentence {i}", mode="rotate")["id"] for i in range(n)]
        self.assertEqual(len(set(picked)), n)
        for a, b in zip(picked, picked[1:]):
            self.assertNotEqual(a, b)

    def test_override_speaker_id(self):
        selector = SpeakerSelector()
        sp = selector.select(sentence="Test", override_id=2, mode="rotate")
        self.assertEqual(sp["id"], 2)
        self.assertEqual(sp["credit"], "VOICEVOX:四国めたん")

    def test_metadata_uses_dynamic_voicevox_credit(self):
        meta = MetadataGenerator().generate({
            "sentence": "Test sentence.",
            "level": "standard",
            "question_format": "fill_in_blank",
            "natural_translation": "テスト訳",
            "voicevox_credit": "VOICEVOX:玄野武宏",
        })
        self.assertIn("声：VOICEVOX:玄野武宏", meta["description"])


if __name__ == "__main__":
    unittest.main()
