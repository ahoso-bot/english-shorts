"""Tests for script generator and linguistic analyzer."""

import unittest
from pathlib import Path

from src.english_analyzer import EnglishAnalyzer
from src.script_generator import ScriptGenerator, ScriptValidationError


class TestScriptGenerator(unittest.TestCase):
    def setUp(self):
        self.analyzer = EnglishAnalyzer()
        self.generator = ScriptGenerator(self.analyzer)

    def test_benchmark_sentence_analysis(self):
        sentence = "This is the least you can do to help yourself."
        script = self.generator.generate_script(sentence)

        self.assertEqual(script["sentence"], sentence)
        self.assertIn("natural_translation", script)
        self.assertTrue("scenes" in script or "beats" in script)
        items = script.get("beats") or script.get("scenes")
        self.assertGreaterEqual(len(items), 5)

        # Check linguistic requirements across narration, english_audio, and displayed text
        combined_text = " ".join([
            (s.get("narration") or "") + " " + (s.get("english_audio") or "") + " " + str(s.get("main_lines") or "")
            for s in items
        ])
        self.assertIn("least", combined_text)
        self.assertIn("help yourself", combined_text)

    def test_schema_validation_failure(self):
        invalid_data = {
            "sentence": "Hello world.",
            # Missing natural_translation
            "scenes": [],
        }
        with self.assertRaises(ScriptValidationError):
            self.generator.validate_and_sanitize(invalid_data)

    def test_json_repair(self):
        raw_json_str = """```json
{
  "sentence": "Test sentence.",
  "natural_translation": "テスト文",
  "scenes": [
    {"scene_id": 1, "narration": "Scene 1", "display": {}},
    {"scene_id": 2, "narration": "Scene 2", "display": {}},
    {"scene_id": 3, "narration": "Scene 3", "display": {}},
  ]
}
```"""
        repaired = self.generator.validate_and_sanitize(raw_json_str)
        self.assertEqual(repaired["sentence"], "Test sentence.")
        self.assertEqual(len(repaired["scenes"]), 3)


if __name__ == "__main__":
    unittest.main()
