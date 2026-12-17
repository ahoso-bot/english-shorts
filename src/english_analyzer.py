"""Linguistic analysis module for English learning Shorts (Blueprint-first architecture)."""

import json
import logging
import re
from typing import Any, Dict, Optional
import requests

from src.config import config
from src.script_compiler import compile_blueprint

logger = logging.getLogger(__name__)


# Curated Compact Content Blueprints (compiled deterministically into full 30fps scripts)
BENCHMARK_BLUEPRINTS: Dict[str, Dict[str, Any]] = {
    "this is the least you can do to help yourself.": {
        "sentence": "This is the least you can do to help yourself.",
        "level": "high",
        "question_format": "idiom_trap",
        "hook_variant": 0,
        "display_chunks": [
            ["This is the least", "yellow"],
            ["you can do", "white"],
            ["to help yourself.", "cyan"],
        ],
        "natural_translation": "これは自分自身のためにできる最低限のことだ。",
        "literal_translation": "これはあなたが自分を助けるためにできる最も少ないことだ。",
        "translation_lines": [
            ["これは自分自身のために", "white"],
            ["できる最低限のことだ。", "yellow"],
        ],
        "translation_sub_text": "to help yourself ＝ 自分を助けるために（目的の副詞的用法）",
        "grammar_summary": "SVC構造に、目的格関係代名詞thatの省略と目的を表す不定詞が組み合わさった構文。",
        "core_phrase": "the least you can do",
        "core_meaning": "最低限できること",
        "key_points": [
            "help yourself：食事の『ご自由にどうぞ』ではなく、文字通り『自分を助ける＝自分で何とかする』",
            "the least (that) you can do：littleの最上級the leastの後ろに目的格関係代名詞thatが省略",
            "to help yourself：不定詞の副詞的用法（目的：自分を助けるために）",
        ],
        "explanations": [
            {
                "type": "debunk_trap",
                "badge": "COMMON TRAP",
                "stamp": "要注意",
                "focus_phrase": "help yourself",
                "main_lines": [
                    ["× ご自由にどうぞ", "strike"],
                    ["help yourself", "cyan"],
                    ["＝ 自分で何とかする", "yellow"],
                ],
                "sub_text": "食事の場面とは違う意味。文脈から見抜こう",
                "narration": "ご自由にどうぞは誤訳。ここでは文字通り、自分で何とかするの意味です。",
                "reveal_effect": "frosted_glass",
                "reveal_label": "IDIOM TRAP",
                "reveal_start_idx": 1,
                "camera_motion": "zoom_in",
                "sfx": "debunk",
            },
            {
                "type": "syntax_omit",
                "badge": "SYNTAX BREAKDOWN",
                "stamp": "that 省略",
                "focus_phrase": "the least you can do",
                "main_lines": [
                    ["the least (that) you can do", "yellow"],
                    ["＝ あなたができる最低限のこと", "cyan"],
                ],
                "sub_text": "SVC構造 ＋ 目的格関係代名詞 that の省略",
                "narration": "the least は最低限のこと。後ろに関係代名詞 that が省略されています。",
                "reveal_effect": "frosted_glass",
                "reveal_label": "SYNTAX KEY",
                "reveal_start_idx": 0,
                "camera_motion": "zoom_out",
                "sfx": "highlight",
            },
        ],
    },
    "there is far too much philosophy, composed under far too wide a range of conditions, for there to be a general answer to that question.": {
        "sentence": "There is far too much philosophy, composed under far too wide a range of conditions, for there to be a general answer to that question.",
        "level": "expert",
        "question_format": "syntax_complex",
        "hook_variant": 0,
        "display_chunks": [
            ["There is far too much philosophy,", "yellow"],
            ["composed under far too wide", "white"],
            ["a range of conditions,", "white"],
            ["for there to be a general answer", "cyan"],
            ["to that question.", "cyan"],
        ],
        "natural_translation": "あまりにも多様な条件下で書かれた哲学が多すぎるため、その問いに一般的な答えは存在しない。",
        "literal_translation": "あまりにも広い範囲の条件の下で構成されたあまりにも多くの哲学が存在するため、その問いに対する一般的な答えが存在することはできない。",
        "translation_lines": [
            ["多様な条件下の哲学が多すぎるため、", "white"],
            ["その問いに一般的な答えは", "white"],
            ["存在し得ない。", "yellow"],
        ],
        "translation_sub_text": "too ... for there to be ~（…すぎて〜は存在できない）",
        "answer_narration": "つなげると、あまりにも多様な条件下で書かれた哲学が多すぎるため、その問いに一般的な答えは存在し得ない、となります。",
        "grammar_summary": "too ... for A to V（意味上の主語thereを含む存在構文）に、カンマで挟まれた過去分詞句と『too + 形容詞 + a + 名詞』語順が組み合わさった難関構文。",
        "core_phrase": "too ... for there to be ~",
        "core_meaning": "…すぎて〜は存在できない",
        "key_points": [
            "骨格：There is far too much philosophy ... for there to be a general answer（too ... for A to V 構文）",
            "挿入句：, composed under far too wide a range of conditions, は philosophy を修飾する過去分詞句",
            "語順注意：『too + 形容詞 + a + 単数名詞』→ far too wide a range（a far too wide range は不可）",
            "for there to be ~：不定詞の意味上の主語に形式主語 there を置いた『〜が存在するには』の形",
        ],
        "explanations": [
            {
                "type": "syntax_omit",
                "badge": "POINT 01 / SKELETON",
                "stamp": "骨格を見抜く",
                "focus_phrase": "far too much philosophy",
                "main_lines": [
                    ["There is too much philosophy", "white"],
                    ["for there to be a general answer", "yellow"],
                    ["＝ 哲学が多すぎて一般的答えは存在しない", "cyan"],
                ],
                "sub_text": "too ... for there to be ~（…すぎて〜は存在できない）",
                "narration": "まずカンマの挿入を外すと、骨格は too ... for there to be の構文。哲学が多すぎて一般的な答えは存在できない、となります。",
                "reveal_effect": "frosted_glass",
                "reveal_label": "CORE SKELETON",
                "reveal_start_idx": 1,
                "camera_motion": "zoom_in",
                "sfx": "highlight",
            },
            {
                "type": "grammar_nuance",
                "badge": "POINT 02 / INSERTION",
                "stamp": "語順に注意",
                "focus_phrase": "far too wide a range",
                "main_lines": [
                    [", composed under ... ,", "white"],
                    ["far too wide a range", "yellow"],
                    ["too ＋ 形容詞 ＋ a ＋ 単数名詞", "cyan"],
                ],
                "sub_text": "カンマ間は philosophy を修飾する過去分詞句",
                "narration": "カンマの間は過去分詞の挿入。too 形容詞 a 名詞の語順で、あまりにも広い範囲の条件下で書かれた、と修飾します。",
                "reveal_effect": "frosted_glass",
                "reveal_label": "GRAMMAR FOCUS",
                "reveal_start_idx": 1,
                "camera_motion": "zoom_out",
                "sfx": "insight",
            },
        ],
        "takeaway_lines": [
            ["too ... for there to be ~", "yellow"],
            ["＝ …すぎて〜は存在できない", "cyan"],
        ],
        "cta_narration": "too for there to be で、あまりに何々すぎて存在できない。あとで見返せるように、いいねと保存をして覚えてね。",
    },
}


class EnglishAnalyzer:
    """Analyzes English sentences into compact Content Blueprints and compiles full editorial scripts."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or config.gemini_api_key

    def analyze(self, sentence: str) -> Dict[str, Any]:
        """Perform linguistic analysis and return a compiled 30fps editorial script."""
        clean_sentence = re.sub(r"\s+", " ", sentence.strip())
        norm_key = clean_sentence.lower()

        # 1. Zero-LLM deterministic hit from curated benchmark blueprints
        if norm_key in BENCHMARK_BLUEPRINTS:
            logger.info("Using curated benchmark blueprint (0 LLM tokens): %s", clean_sentence)
            bp = dict(BENCHMARK_BLUEPRINTS[norm_key])
            bp["sentence"] = clean_sentence
            return compile_blueprint(bp)

        # 2. Compact Blueprint LLM extraction (~75% cheaper than generating full beat JSON)
        if self.api_key:
            try:
                bp = self._call_gemini_blueprint_api(clean_sentence)
                if bp:
                    return compile_blueprint(bp)
            except Exception as e:
                logger.warning("Gemini API call failed: %s. Falling back to rule-based engine.", e)

        # 3. Rule-based fallback
        return compile_blueprint(self._generate_rule_based_blueprint(clean_sentence))

    def _call_gemini_blueprint_api(self, sentence: str) -> Dict[str, Any]:
        """Request ONLY a compact linguistic blueprint from Gemini; all hooks/animations/metadata are deterministic."""
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={self.api_key}"
        headers = {"Content-Type": "application/json"}

        prompt = f"""
以下の英文を正確に文法解析し、YouTube Shorts用のコンパクトな設計図JSONのみを返してください。
フック文・アニメーション・タイトル・概要欄は後段のPythonが決定論的に生成するため不要です。

対象英文: "{sentence}"

出力JSONスキーマ:
{{
  "sentence": "{sentence}",
  "level": "standard" | "high" | "expert" | "practical",
  "question_format": "translation" | "idiom_trap" | "syntax_complex" | "grammar_nuance",
  "natural_translation": "自然で正確な日本語訳",
  "literal_translation": "構造が見える直訳",
  "grammar_summary": "1文の文法要約",
  "core_phrase": "覚えるべき核となる英語表現",
  "core_meaning": "核表現の短い日本語訳",
  "key_points": ["概要欄用の箇条書きポイント1", "ポイント2"],
  "explanations": [
    {{
      "badge": "POINT 01",
      "stamp": "4〜6文字のタグ",
      "focus_phrase": "英文中の注目語句",
      "main_lines": [["見出し1", "white"], ["核心語句", "yellow"], ["＝ 意味", "cyan"]],
      "sub_text": "20文字以内の補足",
      "narration": "青山龍星風の落ち着いた35文字前後の日本語解説"
    }},
    {{
      "badge": "POINT 02",
      "stamp": "4〜6文字のタグ",
      "focus_phrase": "英文中の注目語句2",
      "main_lines": [["構文ポイント", "yellow"], ["解説", "cyan"]],
      "sub_text": "20文字以内の補足",
      "narration": "35文字前後の日本語解説"
    }}
  ]
}}
"""
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "response_mime_type": "application/json",
            },
        }
        resp = requests.post(url, headers=headers, json=payload, timeout=20)
        resp.raise_for_status()
        raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(raw_text)

    def _generate_rule_based_blueprint(self, sentence: str) -> Dict[str, Any]:
        """Fallback rule-based blueprint when API is unavailable."""
        words = sentence.rstrip(".!?").split()
        first_chunk = " ".join(words[:4]) if len(words) >= 4 else sentence
        return {
            "sentence": sentence,
            "level": "high",
            "question_format": "translation",
            "natural_translation": f"「{sentence}」の自然な日本語訳",
            "literal_translation": f"「{sentence}」の直訳",
            "grammar_summary": f"全{len(words)}語の英文構造解説。",
            "core_phrase": first_chunk,
            "core_meaning": "文の核心フレーズ",
            "key_points": [f"着目表現：{first_chunk}"],
            "explanations": [
                {
                    "badge": "POINT 01",
                    "stamp": "構文確認",
                    "focus_phrase": first_chunk,
                    "main_lines": [[first_chunk, "yellow"], ["文の骨格を捉えよう", "cyan"]],
                    "sub_text": "主語と動詞の関係に注目",
                    "narration": f"まずは {first_chunk} の構造から確認しましょう。",
                },
            ],
        }
