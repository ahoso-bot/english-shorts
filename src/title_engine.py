"""Deterministic YouTube Shorts Title & Pinned Comment Engine (zero LLM cost).

Selects spoiler-free, high-CTR titles from config/title_templates.json using stable
sentence hashing, tracks title_template_id & title_angle for A/B analytics, and
generates engagement-driving pinned comments.
"""

import hashlib
import json
from typing import Any, Dict, List, Optional

from src.config import config
from src.hook_templates import get_level_meta

TITLE_TEMPLATES_PATH = config.root_dir / "config" / "title_templates.json"

_CACHE: Optional[Dict[str, Any]] = None

FORMAT_LABELS = {
    "translation": "英文和訳",
    "idiom_trap": "熟語・誤訳トラップ",
    "syntax_complex": "難関構文解体",
    "grammar_nuance": "語法・文法ポイント",
    "fill_in_blank": "4択英文法クイズ",
}

# Spoiler-free topic inference rules (keyword in grammar_summary/key_points -> safe category label)
_TOPIC_RULES = [
    (["不可算", "可算", "数えられない"], "不可算名詞"),
    (["最上級", "比較級", "比較"], "比較表現"),
    (["関係代名詞", "関係副詞", "先行詞"], "関係詞"),
    (["仮定法"], "仮定法"),
    (["分詞構文", "過去分詞", "現在分詞"], "分詞"),
    (["動名詞", "不定詞", "to do", "doing"], "準動詞"),
    (["状態動詞", "進行形", "時制", "現在形", "過去完了", "現在完了"], "時制・動詞"),
    (["接続詞", "前置詞句", "前置詞"], "接続詞・前置詞"),
    (["受動態", "能動態"], "態の使い分け"),
    (["語法", "第4文型", "他動詞", "自動詞"], "重要語法"),
    (["倒置", "強調", "省略", "挿入"], "難関構文"),
]


def load_title_registry() -> Dict[str, Any]:
    global _CACHE
    if _CACHE is None:
        with open(TITLE_TEMPLATES_PATH, "r", encoding="utf-8") as f:
            _CACHE = json.load(f)
    return _CACHE


def infer_teaser_hint(script: Dict[str, Any]) -> str:
    """Return a short, spoiler-free grammar category label for quiz titles."""
    explicit = str(script.get("teaser_hint", "")).strip()
    if explicit:
        return explicit

    haystack = " ".join([
        str(script.get("grammar_summary", "")),
        " ".join(str(p) for p in (script.get("key_points") or [])),
    ])
    for keywords, label in _TOPIC_RULES:
        if any(kw in haystack for kw in keywords):
            return label
    return "定番英文法"


def _stable_index(seed: str, count: int) -> int:
    if count <= 1:
        return 0
    digest = int(hashlib.md5(seed.encode("utf-8")).hexdigest(), 16)
    return digest % count


def select_title(script: Dict[str, Any]) -> Dict[str, str]:
    """Deterministically generate a high-CTR, spoiler-free YouTube Shorts title."""
    sentence = str(script.get("sentence", "")).strip()
    level = script.get("level", "high")
    q_format = script.get("question_format", "translation")
    level_meta = get_level_meta(level)
    short_label = level_meta["short_label"]
    fmt_label = FORMAT_LABELS.get(q_format, "英文解釈")

    # Explicit manual override
    custom = str(script.get("custom_title", "")).strip()
    if custom:
        return {
            "title": custom[:100],
            "title_template_id": "custom",
            "title_angle": "custom",
            "teaser_hint": infer_teaser_hint(script),
        }

    reg = load_title_registry()
    templates_by_fmt = reg.get("templates", {})
    candidates: List[Dict[str, str]] = list(
        templates_by_fmt.get(q_format) or templates_by_fmt.get("translation", [])
    )

    # Optional angle filter for A/B experiments
    requested_angle = str(script.get("title_angle", "")).strip()
    if requested_angle:
        angle_matches = [c for c in candidates if c.get("angle") == requested_angle]
        if angle_matches:
            candidates = angle_matches

    core_phrase = str(script.get("core_phrase", "")).strip()
    teaser_hint = infer_teaser_hint(script)

    # If core_phrase is missing or too long for a crisp title, prefer templates without {core_phrase}
    if not core_phrase or len(core_phrase) > 30:
        no_core = [c for c in candidates if "{core_phrase}" not in c["template"]]
        if no_core:
            candidates = no_core
        elif core_phrase:
            core_phrase = core_phrase[:27].rstrip() + "..."
        else:
            core_phrase = sentence[:24].rstrip() + ("..." if len(sentence) > 24 else "")

    idx = _stable_index(f"title::{q_format}::{sentence.lower()}", len(candidates))
    chosen = candidates[idx]

    fmt_vars = {
        "short_label": short_label,
        "label_ja": level_meta["label_ja"],
        "fmt_label": fmt_label,
        "core_phrase": core_phrase,
        "teaser_hint": teaser_hint,
    }
    title = chosen["template"].format(**fmt_vars).strip()

    # Enforce YouTube's 100-char hard limit cleanly
    if len(title) > 98:
        fallback = reg.get("fallback_templates", {}).get(
            "default", "【{short_label}】5秒で見抜ける？｜{fmt_label} #英語学習 #shorts"
        )
        title = fallback.format(**fmt_vars)[:98]

    return {
        "title": title,
        "title_template_id": chosen["id"],
        "title_angle": chosen.get("angle", "unknown"),
        "teaser_hint": teaser_hint,
    }


def select_pinned_comment(script: Dict[str, Any]) -> str:
    """Deterministically generate an engagement-driving pinned comment draft."""
    reg = load_title_registry()
    q_format = script.get("question_format", "translation")
    sentence = str(script.get("sentence", "")).strip()
    core_phrase = str(script.get("core_phrase", "")).strip() or "今日の重要ポイント"
    core_meaning = str(script.get("core_meaning", "")).strip() or str(script.get("grammar_summary", "")).strip() or "動画内で解説"

    comment_map = reg.get("pinned_comment_templates", {})
    candidates = comment_map.get(q_format) or comment_map.get("translation") or []
    if not candidates:
        return f"初見で解けましたか？感想をコメントで教えてください！\n🔑 {core_phrase} ＝ {core_meaning}"

    idx = _stable_index(f"comment::{q_format}::{sentence.lower()}", len(candidates))
    return candidates[idx].format(
        core_phrase=core_phrase,
        core_meaning=core_meaning,
    )
