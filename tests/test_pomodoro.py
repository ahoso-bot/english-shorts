"""Unit tests for the 16:9 English Study Pomodoro video production engine."""

import tempfile
import unittest
from pathlib import Path

from src.pomodoro.audio_builder import NowPlayingSlot, format_track_display_name, resolve_phase_tracks
from src.pomodoro.frame_renderer import PomodoroFrameRenderer, format_mmss, rgb_image_to_yuv420p_bytes
from src.pomodoro.metadata import PomodoroMetadataGenerator
from src.pomodoro.pipeline import PomodoroProductionPipeline
from src.pomodoro.planner import (
    VOCAB_BANK_CATALOG,
    build_pomodoro_plan,
    load_quotes_bank,
    load_used_quote_ids,
    record_used_quote_ids,
)
from src.pomodoro.renderer import PomodoroVideoRenderer, compute_safe_chunk_ranges
from src.pomodoro.themes import THEMES, resolve_background_image
from src.pomodoro.thumbnail import PomodoroThumbnailGenerator


def _sample_spec(theme: str = "editorial_light") -> dict:
    return {
        "title": "英語勉強用ポモドーロ テスト",
        "subtitle": "ながら暗記＆休憩に英語の格言",
        "theme": theme,
        "intro_sec": 10,
        "focus_sec": 45,
        "break_sec": 30,
        "sessions": 2,
        "vocab_interval_sec": 15,
        "quotes_per_break": 2,
        "vocab_start": 1,
        "focus_bgm": "rain",
        "break_bgm": "waves",
        "episode": 1,
        "speak_quotes": False,
    }


class TestPomodoroEngine(unittest.TestCase):
    def test_planner_timeline_chapters_and_cards(self):
        plan = build_pomodoro_plan(_sample_spec())
        self.assertEqual(plan.total_duration_sec, 10 + (45 + 30) * 2)
        self.assertEqual(len(plan.segments), 5)
        self.assertEqual(plan.chapters[0]["timestamp"], "00:00")
        self.assertIn("Intro", plan.chapters[0]["title"])
        self.assertEqual(len(plan.chapters), 5)

        # 45s focus / 15s interval = 3 cards per focus * 2 sessions = 6 cards
        self.assertEqual(len(plan.focus_cards), 6)
        self.assertEqual(plan.focus_cards[0].no == 1, True)
        self.assertEqual(plan.focus_cards[-1].no, 6)
        self.assertEqual(plan.vocab_range, (1, 6))

        # 2 quotes per break * 2 sessions = 4 quotes
        self.assertEqual(len(plan.break_quotes), 4)
        self.assertEqual(plan.segment_at(0).phase, "intro")
        self.assertEqual(plan.segment_at(10).phase, "focus")
        self.assertEqual(plan.segment_at(55).phase, "break")
        self.assertIsNotNone(plan.vocab_at(20))
        self.assertIsNotNone(plan.quote_at(60))

        # Focus & Break audio must resolve to distinct non-Shorts tracks
        f_tr, b_tr = resolve_phase_tracks(plan)
        self.assertIsNotNone(f_tr)
        self.assertIsNotNone(b_tr)
        self.assertNotEqual(f_tr.resolve(), b_tr.resolve())
        self.assertNotIn("assets\\bgm\\", str(f_tr))
        self.assertNotIn("assets\\bgm\\", str(b_tr))

    def test_format_helpers(self):
        self.assertEqual(format_mmss(0), "00:00")
        self.assertEqual(format_mmss(1500), "25:00")
        self.assertEqual(format_mmss(59), "00:59")
        self.assertIn("Alex Morgan", format_track_display_name(Path("alex-morgan-acid-jazz-573653.mp3")))

    def test_frame_renderer_all_themes(self):
        for theme_name in THEMES.keys():
            with self.subTest(theme=theme_name):
                plan = build_pomodoro_plan(_sample_spec(theme=theme_name))
                bg = resolve_background_image(theme_name, episode=1)
                playlist = [
                    NowPlayingSlot(0.0, float(plan.total_duration_sec), "Acid Jazz Lounge", Path("dummy.mp3"))
                ]
                renderer = PomodoroFrameRenderer(plan=plan, bg_path=bg, playlist=playlist)

                intro_frame = renderer.render_frame(2)
                self.assertEqual(intro_frame.size, (1920, 1080))
                self.assertEqual(intro_frame.mode, "RGB")

                focus_frame = renderer.render_frame(15)
                self.assertEqual(focus_frame.size, (1920, 1080))
                self.assertEqual(focus_frame.mode, "RGB")

                break_frame = renderer.render_frame(60)
                self.assertEqual(break_frame.size, (1920, 1080))
                self.assertEqual(break_frame.mode, "RGB")

    def test_thumbnail_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            plan = build_pomodoro_plan(_sample_spec(theme="midnight_dark"))
            bg = resolve_background_image("midnight_dark", episode=1)

            thumb_out = tmp_path / "thumb_test.png"
            PomodoroThumbnailGenerator().generate(plan, thumb_out, bg_path=bg)
            self.assertTrue(thumb_out.exists())
            self.assertGreater(thumb_out.stat().st_size, 10_000)

            meta_gen = PomodoroMetadataGenerator()
            meta = meta_gen.generate(
                plan,
                playlist=[NowPlayingSlot(0.0, 150.0, "Chill Study Jazz", Path("dummy.mp3"))],
            )
            self.assertLessEqual(len(meta["title"]), 100)
            self.assertIn("No.1〜6", meta["title"])
            self.assertIn("00:00", meta["description"])
            self.assertIn("自習室チェックイン", meta["pinned_comment"])

            txt_path, json_path = meta_gen.save(meta, tmp_path, "test_pomo")
            self.assertTrue(txt_path.exists())
            self.assertTrue(json_path.exists())

    def test_yuv420p_and_safe_chunk_ranges(self):
        plan = build_pomodoro_plan(_sample_spec())
        bg = resolve_background_image("editorial_light", episode=1)
        renderer = PomodoroFrameRenderer(plan=plan, bg_path=bg)
        yuv_bytes = renderer.render_frame_yuv420p_bytes_at(12.0)
        self.assertEqual(len(yuv_bytes), 1920 * 1080 * 3 // 2)

        ranges = compute_safe_chunk_ranges(plan, 2)
        self.assertEqual(ranges[0][0], 0)
        self.assertEqual(ranges[-1][1], plan.total_duration_sec)
        unsafe = [seg.start_sec for seg in plan.segments[1:]]
        for _, end_s in ranges[:-1]:
            for b in unsafe:
                self.assertFalse(b - 2 <= end_s <= b + 4, f"Chunk boundary {end_s} landed inside transition at {b}")

        # Regression: no post-animation flicker in the Japanese meaning area (3.75s -> 3.875s -> 4.0s)
        v_start = plan.focus_cards[1].start_sec
        box = (876, 400, 1794, 620)
        crop_375 = renderer.render_frame_at(v_start + 3.75).crop(box).tobytes()
        crop_3875 = renderer.render_frame_at(v_start + 3.875).crop(box).tobytes()
        crop_400 = renderer.render_frame_at(v_start + 4.0).crop(box).tobytes()
        self.assertEqual(crop_375, crop_3875)
        self.assertEqual(crop_3875, crop_400)

    def test_quotes_bank_expansion_theme_selection_and_dedup(self):
        bank = load_quotes_bank()
        self.assertGreaterEqual(len(bank), 110)
        ids = [q["id"] for q in bank]
        self.assertEqual(len(ids), len(set(ids)), "Duplicate quote IDs found")
        for q in bank:
            self.assertTrue(q.get("quote"))
            self.assertTrue(q.get("translation_ja"))
            self.assertTrue(q.get("tags"), f"Missing tags on {q['id']}")
            self.assertNotIn("⇔", q.get("vocab_note", ""))

        with tempfile.TemporaryDirectory() as tmp:
            hist = Path(tmp) / "used_quotes.json"
            s1 = _sample_spec(theme="midnight_dark")
            s1["episode"] = 1
            p1 = build_pomodoro_plan(s1, quote_history_path=hist)
            q1_ids = [q.quote_id for q in p1.break_quotes]
            record_used_quote_ids(hist, q1_ids, episode=1, preset="midnight_2h_25x4")
            self.assertEqual(load_used_quote_ids(hist), q1_ids)

            s2 = _sample_spec(theme="sepia_press")
            s2["episode"] = 2
            p2 = build_pomodoro_plan(s2, quote_history_path=hist)
            q2_ids = [q.quote_id for q in p2.break_quotes]
            self.assertTrue(set(q1_ids).isdisjoint(set(q2_ids)), "Ep2 reused quotes from Ep1")

    def test_varied_metadata_and_24fps_default(self):
        meta_gen = PomodoroMetadataGenerator()
        titles = set()
        hooks = set()
        for ep in (1, 2, 3):
            spec = _sample_spec(theme="midnight_dark")
            spec["_preset_name"] = "midnight_2h_25x4"
            spec["ambient_sound"] = "campfire"
            spec["episode"] = ep
            spec["vocab_start"] = (ep - 1) * 50 + 1
            plan = build_pomodoro_plan(spec)
            meta = meta_gen.generate(plan, playlist=[])
            self.assertLessEqual(len(meta["title"]), 100)
            self.assertNotIn("Hemi-Sync", meta["description"])
            titles.add(meta["title"])
            hooks.add(meta["description"].splitlines()[0])
        self.assertEqual(len(titles), 3)
        self.assertEqual(len(hooks), 3)

        # Default renderer and pipeline propagate smooth 24fps to both render_fps and output_fps
        vr = PomodoroVideoRenderer()
        self.assertEqual(vr.render_fps, 24)
        self.assertEqual(vr.output_fps, 24)
        with tempfile.TemporaryDirectory() as tmp:
            pipe = PomodoroProductionPipeline(output_dir=Path(tmp))
            self.assertEqual(pipe.video_renderer.render_fps, 24)
            self.assertEqual(pipe.video_renderer.output_fps, 24)

    def test_all_five_vocab_banks_load_and_switch_labels(self):
        expected_min = {
            "teppeki_target": 1300,
            "systan": 2000,
            "passtan_p1": 1850,
            "sokujuku": 1000,
            "complete": 5000,
        }
        for key, min_count in expected_min.items():
            with self.subTest(vocab_bank=key):
                spec = _sample_spec()
                spec["vocab_bank"] = key
                spec["_vocab_bank_overridden"] = True
                plan = build_pomodoro_plan(spec)
                self.assertGreaterEqual(plan.total_vocab_bank, min_count)
                self.assertEqual(plan.vocab_label, VOCAB_BANK_CATALOG[key][1])
                self.assertTrue(all("～" not in fc.word for fc in plan.focus_cards))
                for forbidden in ("鉄壁", "ターゲット", "システム英単語", "パス単", "速読英熟語"):
                    self.assertNotIn(forbidden, plan.vocab_label)


if __name__ == "__main__":
    unittest.main()
