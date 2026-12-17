"""Tests for timeline builder."""

import unittest
from pathlib import Path

from src.renderer.timeline import TimelineBuilder, AudioClip, SceneTimeline


class TestTimeline(unittest.TestCase):
    def test_timeline_construction(self):
        builder = TimelineBuilder(pause_between_clips=0.3, pause_scene_end=0.5)

        script = {
            "sentence": "This is a test.",
            "scenes": [
                {
                    "scene_id": 1,
                    "type": "hook",
                    "narration": "テストのナレーション1です。",
                    "english_audio": "This is a test.",
                },
                {
                    "scene_id": 2,
                    "type": "meaning",
                    "narration": "テストのナレーション2です。",
                    "english_audio": None,
                },
            ],
        }

        scene_assets = [
            {
                "scene_id": 1,
                "image_path": Path("scene1.png"),
                "ja_audio_path": Path("ja1.mp3"),
                "ja_duration": 3.0,
                "en_audio_path": Path("en1.mp3"),
                "en_duration": 2.0,
            },
            {
                "scene_id": 2,
                "image_path": Path("scene2.png"),
                "ja_audio_path": Path("ja2.mp3"),
                "ja_duration": 4.0,
                "en_audio_path": None,
                "en_duration": 0.0,
            },
        ]

        timeline = builder.build(script, scene_assets)

        self.assertGreaterEqual(len(timeline.scenes), 2)
        self.assertEqual(len(timeline.audio_clips), 3)  # en1, ja1, ja2
        self.assertGreater(timeline.total_duration, 9.0)

        # Check subtitles
        self.assertEqual(len(timeline.subtitle_events), 3)
        self.assertEqual(timeline.subtitle_events[0]["style"], "EnglishPronounce")
        self.assertEqual(timeline.subtitle_events[1]["style"], "Narration")


if __name__ == "__main__":
    unittest.main()
