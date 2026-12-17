"""Tests for TTS engines."""

import unittest
from pathlib import Path

from src.config import config
from src.tts import get_japanese_tts, get_english_tts, BaseTTS


class TestTTS(unittest.TestCase):
    def test_get_tts_engines(self):
        ja_tts = get_japanese_tts()
        en_tts = get_english_tts()
        self.assertIsNotNone(ja_tts)
        self.assertIsNotNone(en_tts)
        self.assertTrue(ja_tts.voice.startswith("voicevox:") or "ja-JP" in ja_tts.voice)
        self.assertIn("en-US", en_tts.voice)

    def test_audio_generation(self):
        ja_tts = get_japanese_tts()
        test_path = config.audio_dir / "test_unit_ja.mp3"
        try:
            generated = ja_tts.generate("テスト音声です。", test_path)
            self.assertTrue(generated.exists())
            self.assertGreater(generated.stat().st_size, 1000)
            duration = BaseTTS.get_duration(generated)
            self.assertGreater(duration, 0.5)
        finally:
            if test_path.exists():
                test_path.unlink()


if __name__ == "__main__":
    unittest.main()
