"""Deterministic YouTube Shorts Title, Description, Pinned Comment & Hashtags generator (zero LLM cost)."""

import json
import logging
from pathlib import Path
from typing import Any, Dict, Tuple

from src.hook_templates import get_level_meta
from src.title_engine import FORMAT_LABELS, select_pinned_comment, select_title

logger = logging.getLogger(__name__)


class MetadataGenerator:
    """Generates YouTube Shorts title, description, pinned comment, and hashtags from structured script data."""

    def generate(self, script: Dict[str, Any]) -> Dict[str, Any]:
        sentence = script.get("sentence", "").strip()
        level = script.get("level", "high")
        q_format = script.get("question_format", "translation")
        level_meta = get_level_meta(level)

        natural_tr = script.get("natural_translation", "").strip()
        grammar_summary = script.get("grammar_summary", "").strip()
        core_phrase = script.get("core_phrase", "").strip()
        core_meaning = script.get("core_meaning", "").strip()
        key_points = script.get("key_points") or []

        fmt_label = FORMAT_LABELS.get(q_format, "英文解釈")

        # Deterministic, spoiler-free, A/B-tagged title selection
        title_info = select_title(script)
        title = title_info["title"]
        pinned_comment = select_pinned_comment(script)

        # Extract hook template ID for downstream analytics attribution
        beats = script.get("beats") or []
        hook_template_id = beats[0].get("template_id", "") if beats else ""

        # Build structured study-note description
        points_block = ""
        if key_points:
            bullet_lines = [f"・{pt}" for pt in key_points]
            points_block = "\n".join(bullet_lines)
        elif grammar_summary:
            points_block = f"・{grammar_summary}"

        core_block = ""
        if core_phrase and core_meaning:
            core_block = f"\n🔑 今日の核心フレーズ\n{core_phrase}\n＝ {core_meaning}\n"

        tags = [
            "#英語学習",
            "#英文解釈",
            "#英語構文",
            "#大学受験英語",
            level_meta.get("hashtag", "#難関大英語"),
            "#大人の学び直し",
            "#YouTubeShorts",
            "#shorts",
        ]
        # Deduplicate while preserving order
        seen = set()
        unique_tags = []
        for t in tags:
            if t not in seen:
                seen.add(t)
                unique_tags.append(t)

        choices = script.get("choices") or []
        choices_block = ("\n" + "\n".join(choices)) if choices else ""
        answer_label = script.get("answer_label", "").strip()
        answer_prefix = f"正解：{answer_label}\n" if answer_label else ""

        voicevox_credit = str(script.get("voicevox_credit") or "VOICEVOX:青山龍星").strip()
        source_lf_title = str(script.get("source_longform_title") or "").strip()
        longform_promo = (
            f"\n📺 本編の完全解説（通常動画）\n"
            f"「{source_lf_title}」もチャンネルからぜひご覧ください！\n"
            if source_lf_title
            else ""
        )

        description = (
            f"【{level_meta['label_ja']}｜{fmt_label}】\n"
            f"制限時間5秒で、この問題を見抜けますか？\n\n"
            f"📖 今日の問題\n"
            f"{sentence}{choices_block}\n\n"
            f"✅ 正解・自然な日本語訳\n"
            f"{answer_prefix}「{natural_tr}」\n\n"
            f"📝 解説ポイント\n"
            f"{points_block}\n"
            f"{core_block}"
            f"{longform_promo}\n"
            f"────────────────────\n"
            f"何秒で解けたか、ぜひコメント欄で教えてください！\n"
            f"あとで見返して復習できるように、\n"
            f"「いいね」と「保存」もしておいてくださいね。\n"
            f"毎日のスキマ時間に1本、本質的な英文解釈をお届けします。\n"
            f"────────────────────\n\n"
            f"声：{voicevox_credit}\n\n"
            + " ".join(unique_tags)
        )

        return {
            "title": title,
            "title_template_id": title_info["title_template_id"],
            "title_angle": title_info["title_angle"],
            "teaser_hint": title_info["teaser_hint"],
            "hook_template_id": hook_template_id,
            "voicevox_credit": voicevox_credit,
            "description": description,
            "pinned_comment": pinned_comment,
            "hashtags": unique_tags,
            "level": level,
            "question_format": q_format,
            "sentence": sentence,
        }

    def save(self, metadata: Dict[str, Any], output_dir: Path, base_name: str) -> Tuple[Path, Path]:
        """Save both copy-paste ready .txt and machine-readable .json metadata files."""
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        txt_path = output_dir / f"meta_{base_name}.txt"
        json_path = output_dir / f"meta_{base_name}.json"

        txt_content = (
            "=== YOUTUBE TITLE ===\n"
            f"{metadata['title']}\n\n"
            "=== A/B METADATA ===\n"
            f"title_template_id: {metadata.get('title_template_id', '')}\n"
            f"title_angle: {metadata.get('title_angle', '')}\n"
            f"hook_template_id: {metadata.get('hook_template_id', '')}\n\n"
            "=== PINNED COMMENT (COPY & PIN AFTER PUBLISH) ===\n"
            f"{metadata.get('pinned_comment', '')}\n\n"
            "=== YOUTUBE DESCRIPTION ===\n"
            f"{metadata['description']}\n"
        )
        txt_path.write_text(txt_content, encoding="utf-8")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)

        logger.info("Saved YouTube metadata: %s", txt_path)
        return txt_path, json_path
