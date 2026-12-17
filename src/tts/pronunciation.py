"""Japanese TTS Pronunciation Normalizer for English Grammar Explanations.

Fixes two major issues in VOICEVOX / Japanese TTS:
1. Japanese grammar homographs (e.g. 現在形 -> げんざいけい, 進行形 -> しんこうけい, 原形 -> げんけい).
2. Embedded English phrases & grammar formulas (e.g. `allow O to do` -> `アラウ、オー、トゥー、ドゥー`,
   `S + V + O` -> `エス プラス ブイ プラス オー`, `forget to do` -> `フォゲット、トゥー、ドゥー`).
"""

import json
import re
from typing import Any, Dict, Optional

from src.config import config

DICT_PATH = config.root_dir / "config" / "pronunciation_dict.json"

_CACHE: Optional[Dict[str, Any]] = None


def load_pronunciation_dict() -> Dict[str, Any]:
    global _CACHE
    if _CACHE is None:
        with open(DICT_PATH, "r", encoding="utf-8") as f:
            _CACHE = json.load(f)
    return _CACHE


def normalize_for_japanese_tts(text: str) -> str:
    """Convert misread Japanese grammar terms and embedded English formulas into TTS-friendly kana."""
    if not text:
        return text

    data = load_pronunciation_dict()
    result = text

    # 1. Replace Japanese grammar homographs (longest keys first so 現在進行形 beats 進行形)
    ja_readings: Dict[str, str] = data.get("ja_readings", {})
    for term in sorted(ja_readings.keys(), key=len, reverse=True):
        if term in result:
            result = result.replace(term, ja_readings[term])

    # 2. Replace multi-word English grammar patterns (longest first, word-boundary safe)
    en_phrases: Dict[str, str] = data.get("en_phrases", {})
    for phrase in sorted(en_phrases.keys(), key=len, reverse=True):
        # Match phrase case-insensitively except keep uppercase placeholders flexible
        pattern = re.compile(r"(?<![A-Za-z])" + re.escape(phrase) + r"(?![A-Za-z])", re.IGNORECASE)
        if pattern.search(result):
            result = pattern.sub(en_phrases[phrase], result)

    # 3. Replace standalone uppercase grammar placeholders (S, V, O, C, M, A, B)
    #    e.g. "allow O to do", "S + V", "O の後ろ", "A と B"
    syntax_symbols: Dict[str, str] = data.get("syntax_symbols", {})
    for sym, kana in syntax_symbols.items():
        # Match standalone uppercase letter not surrounded by ASCII letters
        sym_pat = re.compile(r"(?<![A-Za-z])" + re.escape(sym) + r"(?![A-Za-z])")
        result = sym_pat.sub(kana, result)

    # 4. Replace remaining known English words inside Japanese narration
    en_words: Dict[str, str] = data.get("en_words", {})

    def _replace_en_word(match: re.Match) -> str:
        word = match.group(0)
        low = word.lower()
        if low in en_words:
            return en_words[low]
        return word

    result = re.sub(r"[A-Za-z]+", _replace_en_word, result)

    # 5. Clean up formula punctuation for natural Japanese reading rhythm
    result = re.sub(r"\s*[＋+]\s*", "、プラス、", result)
    result = re.sub(r"\s*\.\.\.\s*", "、", result)
    result = re.sub(r"\s*[~〜]\s*", "、", result)
    # Collapse redundant spaces/commas between katakana chunks into smooth pauses
    result = re.sub(r"(?<=[\u30A0-\u30FF])\s+(?=[\u30A0-\u30FF])", "、", result)
    result = re.sub(r"、{2,}", "、", result)
    result = re.sub(r"\s{2,}", " ", result).strip()

    return result
