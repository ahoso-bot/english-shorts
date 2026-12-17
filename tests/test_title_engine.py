"""Unit tests for deterministic Title Engine, expanded Hook Templates, and MetadataGenerator."""

import unittest

from src.hook_templates import build_hook_beat, load_hook_registry
from src.metadata_generator import MetadataGenerator
from src.script_compiler import compile_blueprint
from src.title_engine import infer_teaser_hint, load_title_registry, select_pinned_comment, select_title


class TestTitleAndHookEcosystem(unittest.TestCase):
    def test_title_registry_has_rich_stock(self):
        reg = load_title_registry()
        templates = reg["templates"]
        for fmt in ("fill_in_blank", "syntax_complex", "translation", "idiom_trap", "grammar_nuance"):
            self.assertIn(fmt, templates)
            self.assertGreaterEqual(len(templates[fmt]), 6)

    def test_hook_registry_expanded(self):
        reg = load_hook_registry()
        for fmt in ("fill_in_blank", "syntax_complex", "translation", "idiom_trap", "grammar_nuance"):
            self.assertGreaterEqual(len(reg["templates"][fmt]), 5)

    def test_fill_in_blank_titles_are_diverse_and_spoiler_free(self):
        sentences = [
            ("My friend gave me (   ) on how to keep fit.", "some advice", "adviceは不可算名詞"),
            ("Don't forget (   ) some milk while you are out.", "to buy", "forget to do＝これから〜するのを忘れる"),
            ("Jack will call you when he (   ) in Kasugai.", "arrives", "時を表す副詞節中は現在形"),
            ("(   ) the bad weather, we stayed at home.", "Because of", "後ろが名詞句なので前置詞句"),
            ("Do you mean that the whole building (   ) to you?", "belongs", "belongは状態動詞のため進行形不可"),
        ]
        titles = set()
        for sent, answer, summary in sentences:
            info = select_title({
                "sentence": sent,
                "level": "standard",
                "question_format": "fill_in_blank",
                "core_phrase": answer,
                "grammar_summary": summary,
            })
            self.assertLessEqual(len(info["title"]), 98)
            self.assertIn("#Shorts", info["title"])
            self.assertNotIn(answer, info["title"])
            titles.add(info["title"])
        self.assertGreaterEqual(len(titles), 4)

    def test_teaser_hint_inference(self):
        self.assertEqual(infer_teaser_hint({"grammar_summary": "adviceは不可算名詞"}), "不可算名詞")
        self.assertEqual(infer_teaser_hint({"grammar_summary": "先行詞がモノの関係代名詞"}), "関係詞")
        self.assertEqual(infer_teaser_hint({"teaser_hint": "接続詞の使い分け"}), "接続詞の使い分け")

    def test_metadata_generator_outputs_ab_tags_and_pinned_comment(self):
        bp = {
            "sentence": "There is far too much philosophy for there to be a general answer.",
            "level": "expert",
            "question_format": "syntax_complex",
            "natural_translation": "一般的な答えを出すには哲学はあまりにも多すぎる。",
            "core_phrase": "too ... for there to be ~",
            "core_meaning": "〜があるにはあまりに…すぎる",
            "grammar_summary": "too...to構文の意味上の主語にthere to beを用いた難関構文",
            "key_points": ["too...to構文の応用"],
            "explanations": [
                {
                    "main_lines": [["too ... for there to be", "yellow"]],
                    "narration": "there to be が意味上の主語を伴う構文です。",
                }
            ],
        }
        script = compile_blueprint(bp)
        meta = MetadataGenerator().generate(script)
        self.assertTrue(meta["title_template_id"].startswith("syn_"))
        self.assertTrue(meta["hook_template_id"].startswith("syntax_"))
        self.assertIn("too ... for there to be ~", meta["pinned_comment"])
        self.assertIn("#Shorts", meta["title"])

    def test_custom_title_and_angle_override(self):
        info = select_title({
            "sentence": "Test sentence.",
            "level": "high",
            "question_format": "idiom_trap",
            "core_phrase": "help yourself",
            "title_angle": "curiosity_gap",
        })
        self.assertEqual(info["title_angle"], "curiosity_gap")

        custom = select_title({
            "sentence": "Test sentence.",
            "custom_title": "【特別回】これ訳せる？ #Shorts",
        })
        self.assertEqual(custom["title_template_id"], "custom")
        self.assertEqual(custom["title"], "【特別回】これ訳せる？ #Shorts")

    def test_hook_beat_rotation(self):
        b1 = build_hook_beat(level="high", question_format="syntax_complex", sentence="Sentence A", variant=3)
        self.assertEqual(b1["template_id"], "syntax_04")


if __name__ == "__main__":
    unittest.main()
