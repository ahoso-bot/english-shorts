"""Deterministic Blueprint-to-Script Compiler for Zero-Waste Mass Production.

Separates LLM reasoning (tiny ~10-line linguistic blueprint) from deterministic production
engineering (hook hydration, reveal animations, camera motions, SFX, countdown, Like/Save CTA).
"""

import hashlib
import textwrap
from typing import Any, Dict, List

from src.hook_templates import build_hook_beat

CTA_VARIANTS = [
    (
        "あとで見返せるように、いいねと保存をして覚えてね。",
        "あとで見返せるように、いいねと保存をして覚えてね",
        "保存して復習",
    ),
    (
        "初見で解けたら高評価、何秒で解けたかコメントで教えてね。",
        "初見で解けたら👍 何秒で解けたかコメントへ",
        "コメントで報告",
    ),
    (
        "復習用に保存して、明日の1問も一緒に鍛えよう。",
        "保存して復習＋チャンネル登録で毎日1問",
        "保存＆登録",
    ),
]


def split_sentence_for_display(sentence: str, max_chars_per_line: int = 26) -> List[List[str]]:
    """Split an English sentence into clean editorial display lines (3-5 lines max)."""
    lines = textwrap.wrap(sentence.strip(), width=max_chars_per_line)
    styled = []
    for idx, line in enumerate(lines):
        if idx == 0:
            style = "yellow"
        elif idx == len(lines) - 1:
            style = "cyan"
        else:
            style = "white"
        styled.append([line, style])
    return styled


def compile_blueprint(bp: Dict[str, Any]) -> Dict[str, Any]:
    """Compile a minimal Content Blueprint JSON into a full 30fps editorial production script.

    Minimal Blueprint schema:
    {
      "sentence": "...",
      "level": "standard" | "high" | "expert" | "practical",
      "question_format": "translation" | "idiom_trap" | "syntax_complex" | "grammar_nuance",
      "hook_variant": 0 (optional),
      "display_chunks": [["line1", "yellow"], ...] (optional),
      "natural_translation": "...",
      "translation_lines": [["line1", "white"], ["line2", "yellow"]] (optional),
      "translation_sub_text": "..." (optional),
      "literal_translation": "..." (optional),
      "grammar_summary": "...",
      "core_phrase": "...",
      "core_meaning": "...",
      "key_points": ["...", "..."],
      "explanations": [
        {
          "badge": "POINT 01",
          "stamp": "挿入を見抜く",
          "focus_phrase": "...",
          "main_lines": [["...", "yellow"], ["...", "cyan"]],
          "sub_text": "...",
          "narration": "...",
          "reveal_effect": "sticky_note" | "frosted_glass" (optional, auto-alternated),
          "reveal_label": "KEY POINT" (optional),
          "camera_motion": "pan_right" | "pan_left" | "zoom_in" (optional),
          "sfx": "debunk" | "highlight" | "insight" (optional)
        }
      ]
    }
    """
    sentence = bp["sentence"].strip()
    level = bp.get("level", "high")
    q_format = bp.get("question_format", "translation")

    display_chunks = bp.get("display_chunks") or split_sentence_for_display(sentence)
    natural_tr = bp["natural_translation"].strip()
    core_phrase = bp.get("core_phrase", "").strip()
    core_meaning = bp.get("core_meaning", "").strip()
    choices = bp.get("choices") or []
    en_read_text = bp.get("english_audio_override") or sentence.replace("(　)", " ... ").replace("( )", " ... ").replace("()", " ... ")

    beats: List[Dict[str, Any]] = []

    # Beat 1: Reusable Level & Format Hook Template (zero LLM tokens)
    hook_beat = build_hook_beat(
        level=level,
        question_format=q_format,
        sentence=sentence,
        variant=bp.get("hook_variant"),
    )
    beats.append(hook_beat)

    # Beat 2: Target Question Read (high-visibility question card + choices if present, static camera)
    beats.append({
        "beat_id": 2,
        "type": "target_read",
        "narration": None,
        "english_audio": en_read_text,
        "badge_text": "QUESTION",
        "main_lines": display_chunks,
        "choices": choices,
        "sub_text": "空欄に入る最も適切な選択肢を選ぼう" if choices else "まずは音声を聴きながら構造を掴もう",
        "stamp_text": None,
        "focus_phrase": sentence,
        "visual_effect": "question_card",
        "reveal_effect": "none",
        "camera_motion": "static",
        "sound_effect": "target",
        "learning_objective": "ターゲット英文提示とリスニング",
    })

    # Beat 3: 5-Second Minimalist Countdown (high-visibility question card + choices + timer)
    beats.append({
        "beat_id": 3,
        "type": "countdown",
        "narration": None,
        "english_audio": None,
        "fixed_duration": 5.0,
        "badge_text": "THINK TIME (5s)",
        "main_lines": display_chunks,
        "choices": choices,
        "sub_text": "5秒で答えを決めてね" if choices else "5秒で日本語に訳してみてね",
        "stamp_text": None,
        "focus_phrase": "",
        "visual_effect": "countdown_5s",
        "reveal_effect": "none",
        "camera_motion": "static",
        "sound_effect": "timer_5s",
        "learning_objective": "5秒シンキングタイム（問題文大表示）",
    })

    # Beats 4..N: Explanation Beats with Frosted Glass Unblur (static camera, no sticky-note)
    explanations = bp.get("explanations", [])
    default_sfx = ["debunk", "highlight", "insight"]

    next_id = 4
    for idx, exp in enumerate(explanations):
        reveal = exp.get("reveal_effect") or "frosted_glass"
        if reveal == "sticky_note":
            reveal = "frosted_glass"
        sfx = exp.get("sfx") or default_sfx[idx % len(default_sfx)]
        beats.append({
            "beat_id": next_id,
            "type": exp.get("type", "syntax_omit"),
            "narration": exp["narration"].strip(),
            "english_audio": None,
            "badge_text": exp.get("badge", f"POINT {idx + 1:02d}"),
            "main_lines": exp["main_lines"],
            "sub_text": exp.get("sub_text", ""),
            "stamp_text": exp.get("stamp"),
            "focus_phrase": exp.get("focus_phrase", ""),
            "visual_effect": "editorial_reveal",
            "reveal_effect": reveal,
            "reveal_label": exp.get("reveal_label", "FOCUSING..."),
            "reveal_start_idx": exp.get("reveal_start_idx", 1 if len(exp["main_lines"]) >= 2 else 0),
            "camera_motion": exp.get("camera_motion") or ("zoom_in" if idx % 2 == 0 else "zoom_out"),
            "sound_effect": sfx,
            "learning_objective": exp.get("learning_objective", f"解説ポイント {idx + 1}"),
        })
        next_id += 1

    # Answer Beat: Full Answer / Translation with Frosted Glass Unblur (static camera)
    tr_lines = bp.get("translation_lines")
    if not tr_lines:
        wrapped_tr = textwrap.wrap(natural_tr, width=14)
        tr_lines = [
            [ln, "yellow" if i == len(wrapped_tr) - 1 else "white"]
            for i, ln in enumerate(wrapped_tr)
        ]

    beats.append({
        "beat_id": next_id,
        "type": "answer_reveal",
        "narration": bp.get("answer_narration") or f"全体をつなげると、{natural_tr}、となります。",
        "english_audio": None,
        "badge_text": "ANSWER" if choices else "TRANSLATION",
        "main_lines": tr_lines,
        "sub_text": bp.get("translation_sub_text", "構文の骨格から自然な日本語へ"),
        "stamp_text": "正解",
        "focus_phrase": bp.get("answer_focus_phrase", sentence),
        "visual_effect": "editorial_reveal",
        "reveal_effect": "frosted_glass",
        "reveal_label": "ANSWER",
        "reveal_start_idx": 0,
        "camera_motion": bp.get("answer_camera_motion", "zoom_in"),
        "sound_effect": "fanfare",
        "learning_objective": "正解・完全訳の発表",
    })
    next_id += 1

    # Final Beat: Core Takeaway + Animated Like/Save/Comment CTA (static camera)
    takeaway_lines = bp.get("takeaway_lines") or [
        [core_phrase or sentence[:28], "yellow"],
        [f"＝ {core_meaning}" if core_meaning else "＝ 今日の重要構文", "cyan"],
    ]
    cta_idx = int(hashlib.md5(sentence.lower().encode("utf-8")).hexdigest(), 16) % len(CTA_VARIANTS)
    cta_tail, cta_sub, cta_stamp = CTA_VARIANTS[cta_idx]
    cta_narration = bp.get("cta_narration") or (
        f"{core_phrase}で{core_meaning}。" if (core_phrase and core_meaning) else "今日の重要ポイント。"
    ) + cta_tail

    beats.append({
        "beat_id": next_id,
        "type": "level_up",
        "narration": cta_narration,
        "english_audio": None,
        "badge_text": "KEY TAKEAWAY",
        "main_lines": takeaway_lines,
        "sub_text": cta_sub,
        "stamp_text": cta_stamp,
        "focus_phrase": core_phrase,
        "visual_effect": "cta_like_save",
        "reveal_effect": "none",
        "camera_motion": "static",
        "sound_effect": "success",
        "learning_objective": "コア表現の暗記定着といいね・保存・コメントの促進",
    })

    compiled = {
        "sentence": sentence,
        "level": level,
        "question_format": q_format,
        "choices": choices,
        "answer_label": bp.get("answer_label", ""),
        "natural_translation": natural_tr,
        "literal_translation": bp.get("literal_translation", natural_tr),
        "grammar_summary": bp.get("grammar_summary", ""),
        "core_phrase": core_phrase,
        "core_meaning": core_meaning,
        "key_points": bp.get("key_points", []),
        "beats": beats,
        "scenes": beats,
    }
    for opt_key in ("custom_title", "title_angle", "teaser_hint", "bgm_file", "voicevox_speaker_id", "source_longform_title"):
        if bp.get(opt_key) is not None and bp.get(opt_key) != "":
            compiled[opt_key] = bp[opt_key]
    return compiled
