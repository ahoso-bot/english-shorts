"""Deterministic Long-Form Blueprint -> Shorts Blueprint Extractor (0 LLM cost).

Implements the "Long-Form First -> Auto-Extract Shorts" workflow:
- From a `compilation` long-form blueprint: extracts every problem directly as a Shorts blueprint.
- From a `lecture` long-form blueprint: extracts every `example` slide (and any explicit `shorts_clips`
  or `problems` list) into fully valid Shorts Content Blueprints compatible with `src/script_compiler.py`
  and `scripts/batch_produce.py`.
- Preserves `source_longform_title` so extracted Shorts descriptions automatically promote the full video.
"""

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple


def _norm_sentence(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip()).lower()


def _trim_narration(text: str, max_chars: int = 46) -> str:
    """Keep Shorts explanation narration crisp (~30-46 Japanese chars)."""
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if len(clean) <= max_chars:
        return clean
    # Prefer cutting at the first sentence boundary if long
    parts = [p.strip() for p in re.split(r"(?<=。)", clean) if p.strip()]
    if parts and len(parts[0]) <= max_chars + 10:
        return parts[0]
    return clean[: max_chars - 1].rstrip("、, ") + "。"


def _build_main_lines_from_note(note: str, focus_phrase: str, translation: str) -> List[List[str]]:
    """Build 2-line Monochrome Magazine explanation lines deterministically."""
    lines: List[List[str]] = []
    if focus_phrase:
        lines.append([focus_phrase[:28], "white"])
    if note:
        # Split note cleanly around arrow/colon or length
        short_note = note.split("。")[0].strip()
        if len(short_note) > 22:
            short_note = short_note[:21] + "…"
        lines.append([short_note, "yellow"])
    elif translation:
        lines.append([translation[:22], "yellow"])
    if not lines:
        lines = [["構文の急所を見抜く", "yellow"]]
    return lines


def _extract_from_lecture_slide(
    slide: Dict[str, Any],
    chapter_title: str,
    level: str,
    longform_title: str,
    summary_items: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Convert a lecture `example` or `question` slide into a valid Shorts blueprint."""
    sentence = (slide.get("sentence") or slide.get("english_audio") or "").strip()
    translation = (slide.get("translation") or slide.get("natural_translation") or "").strip()
    note = (slide.get("note") or slide.get("sub_text") or "").strip()
    narration = (slide.get("narration") or note or f"{chapter_title}の重要ポイントです。").strip()
    focus_phrase = (slide.get("focus_phrase") or "").strip()
    slide_title = (slide.get("title") or chapter_title or "重要構文").strip()

    if not focus_phrase:
        # Use first 3-4 words of sentence as fallback focus phrase
        words = sentence.split()
        focus_phrase = " ".join(words[: min(4, len(words))])

    # Infer core phrase/meaning from slide or matching summary item
    core_phrase = (slide.get("core_phrase") or focus_phrase).strip()
    core_meaning = (slide.get("core_meaning") or "").strip()
    if not core_meaning and summary_items:
        core_meaning = str(summary_items[0].get("meaning", "")).strip()
    if not core_meaning:
        core_meaning = slide_title[:18]

    q_format = slide.get("question_format") or ("fill_in_blank" if slide.get("choices") else "syntax_complex")

    bp: Dict[str, Any] = {
        "sentence": sentence,
        "level": slide.get("level") or level,
        "question_format": q_format,
        "natural_translation": translation or "（本編講義の例文解説）",
        "grammar_summary": note or slide_title,
        "core_phrase": core_phrase,
        "core_meaning": core_meaning,
        "key_points": [pt for pt in [slide_title, note] if pt],
        "explanations": [
            {
                "badge": "POINT 01",
                "stamp": slide_title[:12],
                "focus_phrase": focus_phrase,
                "main_lines": _build_main_lines_from_note(note, focus_phrase, translation),
                "sub_text": note[:36] if note else f"{chapter_title}の重要ポイント",
                "narration": _trim_narration(narration),
                "reveal_effect": "frosted_glass",
                "camera_motion": "zoom_in",
            }
        ],
        "source_longform_title": longform_title,
    }
    if slide.get("choices"):
        bp["choices"] = slide["choices"]
    if slide.get("answer_label"):
        bp["answer_label"] = slide["answer_label"]
    if slide.get("english_audio"):
        bp["english_audio_override"] = slide["english_audio"]
    return bp


def extract_shorts_blueprints(longform_bp: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract Shorts-compatible Content Blueprints from a long-form blueprint.

    Priority & sources:
    1. `problems` list (compilation mode or lecture with embedded practice problems)
    2. `shorts_clips` explicit list (optional custom Shorts blueprints attached to any long-form JSON)
    3. `sections[*].slides[*]` where layout in ("example", "question") and `sentence` is present
    """
    title = (longform_bp.get("title") or "").strip()
    level = longform_bp.get("level", "high")
    summary_items = longform_bp.get("summary_items") or []

    extracted: List[Dict[str, Any]] = []
    seen_sentences = set()

    def _add(bp: Dict[str, Any]):
        norm = _norm_sentence(bp.get("sentence", ""))
        if not norm or norm in seen_sentences:
            return
        seen_sentences.add(norm)
        item = dict(bp)
        if title and not item.get("source_longform_title"):
            item["source_longform_title"] = title
        extracted.append(item)

    # 1. Explicit `shorts_clips` (highest fidelity if author provided custom Shorts overrides)
    for clip in longform_bp.get("shorts_clips") or []:
        if clip.get("sentence"):
            _add(clip)

    # 2. Compilation `problems`
    for prob in longform_bp.get("problems") or []:
        if prob.get("sentence"):
            _add(prob)

    # 3. Lecture `sections` -> `example` / `question` slides
    for sec in longform_bp.get("sections") or []:
        ch_title = (sec.get("chapter_title") or "").strip()
        for slide in sec.get("slides") or []:
            layout = (slide.get("layout") or "").strip().lower()
            if layout in ("example", "question") and (slide.get("sentence") or slide.get("english_audio")):
                if slide.get("skip_shorts"):
                    continue
                bp = _extract_from_lecture_slide(
                    slide=slide,
                    chapter_title=ch_title,
                    level=level,
                    longform_title=title,
                    summary_items=summary_items,
                )
                _add(bp)

    return extracted


def merge_into_shorts_queue(
    new_blueprints: List[Dict[str, Any]],
    queue_path: Path,
) -> Tuple[int, int, List[Dict[str, Any]]]:
    """Append deduplicated Shorts blueprints into `queue_path` (e.g., input/queue.json).

    Returns (added_count, skipped_duplicate_count, updated_queue).
    """
    queue_path = Path(queue_path)
    existing: List[Dict[str, Any]] = []
    if queue_path.exists():
        try:
            loaded = json.loads(queue_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                existing = loaded
        except Exception:
            existing = []

    existing_norms = {_norm_sentence(item.get("sentence", "")) for item in existing}
    added = 0
    skipped = 0

    for bp in new_blueprints:
        norm = _norm_sentence(bp.get("sentence", ""))
        if not norm or norm in existing_norms:
            skipped += 1
            continue
        existing.append(bp)
        existing_norms.add(norm)
        added += 1

    queue_path.parent.mkdir(parents=True, exist_ok=True)
    queue_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
    return added, skipped, existing
