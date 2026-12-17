"""YouTube Long-Form Metadata & Automatic Chapter Timestamp Generator (0 LLM cost)."""

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Tuple

from src.hook_templates import get_level_meta

logger = logging.getLogger(__name__)


def format_chapter_timestamp(seconds: float) -> str:
    """Format seconds as MM:SS or H:MM:SS for YouTube Chapters."""
    sec = max(0, int(round(seconds)))
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def extract_chapters(script: Dict[str, Any], beat_timelines: List[Any]) -> List[Dict[str, Any]]:
    """Compute exact YouTube Chapter timestamps from compiled script + rendered Timeline."""
    script_beats = {b["beat_id"]: b for b in (script.get("beats") or [])}
    chapters: List[Dict[str, Any]] = []

    for bt in beat_timelines:
        bdata = script_beats.get(bt.beat_id, {})
        ch_title = (bdata.get("chapter_title") or "").strip()
        if not ch_title:
            continue
        ts_sec = 0.0 if not chapters else bt.start_time
        chapters.append({
            "time_sec": round(ts_sec, 2),
            "timestamp": format_chapter_timestamp(ts_sec),
            "title": ch_title,
        })

    # YouTube requires first chapter at 00:00 and >= 3 chapters for chapter bar to activate
    if chapters and chapters[0]["timestamp"] != "00:00":
        chapters[0]["time_sec"] = 0.0
        chapters[0]["timestamp"] = "00:00"

    return chapters


class LongformMetadataGenerator:
    """Generates YouTube long-form title, chaptered description, pinned comment, and tags."""

    def generate(self, script: Dict[str, Any], chapters: List[Dict[str, Any]]) -> Dict[str, Any]:
        mode = script.get("mode", "compilation")
        level = script.get("level", "high")
        level_meta = get_level_meta(level)

        base_title = (script.get("custom_title") or script.get("title") or "英文解釈 徹底講義").strip()
        subtitle = (script.get("subtitle") or "").strip()
        if subtitle and len(base_title) + len(subtitle) + 6 <= 95 and "【" not in base_title:
            yt_title = f"【{level_meta['short_label']}】{base_title}｜{subtitle}"
        elif "【" not in base_title:
            yt_title = f"【{level_meta['short_label']}】{base_title}"
        else:
            yt_title = base_title
        yt_title = yt_title[:100]

        # Build Chapters block
        chapter_lines = [f"{c['timestamp']} {c['title']}" for c in chapters]
        chapters_block = "\n".join(chapter_lines) if chapter_lines else "00:00 オープニング"

        # Build Takeaways block
        takeaways = script.get("takeaways") or []
        takeaway_lines = []
        for t in takeaways:
            phrase = str(t.get("phrase", "")).strip()
            meaning = str(t.get("meaning", "")).strip()
            lbl = str(t.get("label", "")).strip()
            if phrase and meaning:
                takeaway_lines.append(f"・[{lbl}] {phrase} ＝ {meaning}" if lbl else f"・{phrase} ＝ {meaning}")
            elif phrase:
                takeaway_lines.append(f"・{phrase}")
        takeaway_block = "\n".join(takeaway_lines)

        tags = [
            "#英語学習",
            "#英文解釈",
            "#英語構文",
            "#大学受験英語",
            level_meta.get("hashtag", "#難関大英語"),
            "#英語講義",
            "#大人の学び直し",
        ]
        seen = set()
        unique_tags = [t for t in tags if not (t in seen or seen.add(t))]

        voicevox_credit = str(script.get("voicevox_credit") or "VOICEVOX:青山龍星").strip()

        if mode == "compilation":
            q_count = script.get("problem_count") or len(script.get("problems") or [])
            lead = f"【{level_meta['label_ja']}｜全{q_count}問 徹底演習】\n{subtitle}" if subtitle else f"【{level_meta['label_ja']}｜全{q_count}問 徹底演習】"
            pinned_comment = f"全{q_count}問中、何問正解できましたか？一番難しかった問題番号もぜひコメントで教えてください！"
        else:
            lead = f"【{level_meta['label_ja']}｜徹底解説講義】\n{subtitle}" if subtitle else f"【{level_meta['label_ja']}｜徹底解説講義】"
            pinned_comment = "今回の講義で一番「なるほど！」と思ったポイントや、次に解説してほしい文法テーマをぜひコメントで教えてください！"

        desc_parts = [
            lead,
            "",
            "📑 目次（チャプター）",
            chapters_block,
        ]
        if takeaway_block:
            desc_parts.extend([
                "",
                "🔑 本日の重要ポイントまとめ",
                takeaway_block,
            ])
        desc_parts.extend([
            "",
            "────────────────────",
            "復習用に「高評価」と「チャンネル登録」をして、",
            "スキマ時間のショート動画と合わせて英語力を仕上げていきましょう。",
            "────────────────────",
            "",
            f"声：{voicevox_credit}",
            "",
            " ".join(unique_tags),
        ])
        description = "\n".join(desc_parts)

        return {
            "title": yt_title,
            "mode": mode,
            "level": level,
            "chapters": chapters,
            "voicevox_credit": voicevox_credit,
            "description": description,
            "pinned_comment": pinned_comment,
            "hashtags": unique_tags,
        }

    def save(self, metadata: Dict[str, Any], output_dir: Path, base_name: str) -> Tuple[Path, Path]:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        txt_path = output_dir / f"meta_{base_name}.txt"
        json_path = output_dir / f"meta_{base_name}.json"

        txt_content = (
            "=== YOUTUBE TITLE ===\n"
            f"{metadata['title']}\n\n"
            "=== PINNED COMMENT (COPY & PIN AFTER PUBLISH) ===\n"
            f"{metadata.get('pinned_comment', '')}\n\n"
            "=== YOUTUBE DESCRIPTION ===\n"
            f"{metadata['description']}\n"
        )
        txt_path.write_text(txt_content, encoding="utf-8")
        json_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

        logger.info("Saved long-form YouTube metadata: %s", txt_path)
        return txt_path, json_path
