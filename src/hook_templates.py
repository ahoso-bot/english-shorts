"""Reusable Hook Template Engine parameterized by problem level and question format."""

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Optional

from src.config import config

TEMPLATES_PATH = config.root_dir / "config" / "hook_templates.json"

_CACHE: Optional[Dict[str, Any]] = None


def load_hook_registry() -> Dict[str, Any]:
    global _CACHE
    if _CACHE is None:
        with open(TEMPLATES_PATH, "r", encoding="utf-8") as f:
            _CACHE = json.load(f)
    return _CACHE


def get_level_meta(level: str) -> Dict[str, str]:
    reg = load_hook_registry()
    levels = reg.get("levels", {})
    return levels.get(level, levels["high"])


def build_hook_beat(
    level: str = "high",
    question_format: str = "translation",
    sentence: str = "",
    variant: Optional[int] = None,
) -> Dict[str, Any]:
    """Deterministically hydrate a reusable Beat 1 hook from (level, question_format).

    Zero LLM cost: selects a curated editorial hook pattern based on difficulty level
    and question type, using a stable hash of the sentence to rotate variants naturally.
    """
    reg = load_hook_registry()
    level_meta = get_level_meta(level)
    templates_by_fmt = reg.get("templates", {})
    candidates = templates_by_fmt.get(question_format) or templates_by_fmt.get("translation", [])

    if variant is not None and 0 <= variant < len(candidates):
        tpl = candidates[variant]
    else:
        digest = int(hashlib.md5(sentence.lower().encode("utf-8")).hexdigest(), 16)
        tpl = candidates[digest % len(candidates)]

    fmt_vars = {
        "label_ja": level_meta["label_ja"],
        "short_label": level_meta["short_label"],
        "badge_prefix": level_meta["badge_prefix"],
    }

    main_lines = [[text.format(**fmt_vars), style] for text, style in tpl["main_lines"]]

    return {
        "beat_id": 1,
        "type": "hook_rank",
        "template_id": tpl["id"],
        "narration": tpl["narration"].format(**fmt_vars),
        "english_audio": None,
        "badge_text": tpl["badge"].format(**fmt_vars),
        "main_lines": main_lines,
        "sub_text": tpl["sub_text"].format(**fmt_vars),
        "stamp_text": tpl["stamp_text"],
        "focus_phrase": "",
        "visual_effect": "editorial_reveal",
        "reveal_effect": "none",
        "camera_motion": "static",
        "speedlines": None,
        "flash": None,
        "shake": False,
        "sound_effect": "hook",
        "learning_objective": f"冒頭フック（{level_meta['label_ja']} / {question_format}）",
    }
