"""Tests for visual generation components."""

import unittest
from pathlib import Path
from PIL import Image

from src.config import config
from src.visuals.background import create_gradient_background, WIDTH, HEIGHT
from src.visuals.diagrams import DiagramRenderer
from src.visuals.animations import AnimationManager


class TestVisuals(unittest.TestCase):
    def test_gradient_background(self):
        bg = create_gradient_background()
        self.assertEqual(bg.size, (WIDTH, HEIGHT))
        self.assertEqual(bg.mode, "RGBA")

    def test_diagram_scene_rendering(self):
        renderer = DiagramRenderer()
        dummy_script = {
            "sentence": "This is the least you can do to help yourself.",
            "natural_translation": "これは自分自身のためにできる最低限のことだ。",
            "literal_translation": "これはあなたが自分を助けるためにできる最も少ないことだ。",
            "scenes": [
                {
                    "scene_id": 1,
                    "type": "hook",
                    "title": "一瞬で読める？重要構文",
                    "narration": "テストナレーション",
                }
            ],
        }
        test_out = config.visuals_dir / "test_hook_scene.png"
        try:
            res = renderer.render_scene(dummy_script["scenes"][0], dummy_script, test_out)
            self.assertTrue(res.exists())
            with Image.open(res) as img:
                self.assertEqual(img.size, (1080, 1920))
        finally:
            if test_out.exists():
                test_out.unlink()


if __name__ == "__main__":
    unittest.main()
