"""Tests for video validator."""

import unittest
from pathlib import Path

from src.validator.video_validator import VideoValidator


class TestValidator(unittest.TestCase):
    def setUp(self):
        self.validator = VideoValidator()

    def test_missing_file_validation(self):
        missing = Path("non_existent_video_file.mp4")
        result = self.validator.validate(missing)
        self.assertFalse(result.is_valid)
        self.assertIn("File not found", result.errors[0])

    def test_parse_fraction(self):
        self.assertAlmostEqual(self.validator._parse_fraction("30/1"), 30.0)
        self.assertAlmostEqual(self.validator._parse_fraction("30000/1001"), 29.97002997)
        self.assertAlmostEqual(self.validator._parse_fraction("25"), 25.0)


if __name__ == "__main__":
    unittest.main()
