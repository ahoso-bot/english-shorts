"""Unit tests for per-video BGMSelector."""

import unittest

from src.bgm_selector import BGMSelector


class TestBGMSelector(unittest.TestCase):
    def test_lists_available_bgm_tracks(self):
        selector = BGMSelector()
        tracks = selector.list_tracks()
        self.assertGreaterEqual(len(tracks), 2)

    def test_rotate_mode_varies_bgm_across_videos(self):
        selector = BGMSelector()
        tracks = selector.list_tracks()
        picked = [
            selector.select(sentence=f"Test sentence number {i}", mode="rotate").name
            for i in range(len(tracks))
        ]
        # Every track should be visited once in a full rotation cycle with no consecutive repeats
        self.assertEqual(len(set(picked)), len(tracks))
        for a, b in zip(picked, picked[1:]):
            self.assertNotEqual(a, b)

    def test_hash_mode_avoids_immediate_repeat(self):
        selector = BGMSelector()
        first = selector.select(sentence="Same sentence", mode="hash")
        second = selector.select(sentence="Same sentence", mode="hash")
        self.assertNotEqual(first.name, second.name)

    def test_blueprint_override_wins(self):
        selector = BGMSelector()
        tracks = selector.list_tracks()
        target = tracks[-1].name
        chosen = selector.select(sentence="Any sentence", override_name=target, mode="rotate")
        self.assertEqual(chosen.name, target)


if __name__ == "__main__":
    unittest.main()
