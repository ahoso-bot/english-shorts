"""Unit tests for the 16:9 long-form video subsystem."""

import json
from pathlib import Path

from src.longform.animator import LF_HEIGHT, LF_WIDTH, LongformAnimator
from src.longform.compiler import compile_longform_blueprint
from src.longform.metadata import LongformMetadataGenerator, extract_chapters, format_chapter_timestamp
from src.longform.shorts_extractor import extract_shorts_blueprints, merge_into_shorts_queue
from src.longform.thumbnail import THUMB_H, THUMB_W, LongformThumbnailGenerator
from src.metadata_generator import MetadataGenerator
from src.renderer.timeline import BeatTimeline
from src.script_compiler import compile_blueprint


ROOT = Path(__file__).resolve().parent.parent


def test_compile_lecture_blueprint():
    bp = json.loads((ROOT / "input" / "longform" / "sample_lecture.json").read_text(encoding="utf-8"))
    script = compile_longform_blueprint(bp)
    assert script["mode"] == "lecture"
    assert len(script["beats"]) >= 6
    layouts = {b["layout"] for b in script["beats"]}
    assert {"title_cover", "chapter_card", "concept", "comparison", "example", "summary", "outro"}.issubset(layouts)


def test_compile_compilation_blueprint():
    bp = json.loads((ROOT / "input" / "longform" / "sample_compilation.json").read_text(encoding="utf-8"))
    script = compile_longform_blueprint(bp)
    assert script["mode"] == "compilation"
    assert script["problem_count"] == 2
    # Must start directly at 00:00 with 問① (no title_cover / chapter_card delay)
    assert script["beats"][0]["layout"] == "question"
    assert script["beats"][0]["badge_text"].startswith("問①")
    assert script["beats"][0]["chapter_title"].startswith("問①")
    layouts = {b["layout"] for b in script["beats"]}
    assert {"chapter_card", "question", "countdown", "split_explanation", "answer", "summary", "outro"}.issubset(layouts)


def test_lecture_immediate_question_and_circled_labels():
    bp = json.loads((ROOT / "input" / "longform" / "present_three_meanings.json").read_text(encoding="utf-8"))
    script = compile_longform_blueprint(bp)
    assert script["mode"] == "lecture"
    # 00:00 opens immediately with 問① question screen (no title_cover or Q1 chapter_card)
    assert script["beats"][0]["layout"] == "question"
    assert "問①" in script["beats"][0]["badge_text"]
    assert "問①" in script["beats"][0]["chapter_title"]
    assert all(b["layout"] != "title_cover" for b in script["beats"])


def test_chapters_and_metadata():
    assert format_chapter_timestamp(0) == "00:00"
    assert format_chapter_timestamp(65) == "01:05"
    assert format_chapter_timestamp(3661) == "1:01:01"

    bp = json.loads((ROOT / "input" / "longform" / "sample_compilation.json").read_text(encoding="utf-8"))
    script = compile_longform_blueprint(bp)
    fake_tls = [
        BeatTimeline(
            beat_id=b["beat_id"],
            beat_type=b["type"],
            start_time=i * 10.0,
            end_time=(i + 1) * 10.0,
            duration=10.0,
            image_path=Path("dummy.png"),
        )
        for i, b in enumerate(script["beats"])
    ]
    chapters = extract_chapters(script, fake_tls)
    assert len(chapters) >= 3
    assert chapters[0]["timestamp"] == "00:00"
    assert chapters[0]["time_sec"] == 0.0
    # Strictly increasing non-overlapping chapter boundaries for BGM switching
    for prev_ch, next_ch in zip(chapters, chapters[1:]):
        assert next_ch["time_sec"] > prev_ch["time_sec"]

    meta = LongformMetadataGenerator().generate(script, chapters)
    assert "#Shorts" not in meta["description"]
    assert "00:00" in meta["description"]


def test_animator_and_thumbnail_render(tmp_path: Path):
    bp = json.loads((ROOT / "input" / "longform" / "sample_lecture.json").read_text(encoding="utf-8"))
    script = compile_longform_blueprint(bp)

    thumb_path = tmp_path / "thumb.png"
    LongformThumbnailGenerator().generate(script, thumb_path)
    assert thumb_path.exists()
    from PIL import Image
    with Image.open(thumb_path) as im:
        assert im.size == (THUMB_W, THUMB_H)

    animator = LongformAnimator(width=LF_WIDTH, height=LF_HEIGHT, fps=30)
    for beat in script["beats"]:
        raw = animator.render_single_frame(script["title"], beat, local_t=0.25, beat_dur=3.0, progress_px=400)
        assert len(raw) == LF_WIDTH * LF_HEIGHT * 3


def test_extract_shorts_from_longform(tmp_path: Path):
    # 1. Lecture -> Shorts extraction
    lec_bp = json.loads((ROOT / "input" / "longform" / "sample_lecture.json").read_text(encoding="utf-8"))
    lec_clips = extract_shorts_blueprints(lec_bp)
    assert len(lec_clips) == 1
    assert lec_clips[0]["source_longform_title"] == lec_bp["title"]

    # Must compile cleanly through the Shorts script_compiler & MetadataGenerator
    compiled_short = compile_blueprint(lec_clips[0])
    assert compiled_short["source_longform_title"] == lec_bp["title"]
    short_meta = MetadataGenerator().generate(compiled_short)
    assert lec_bp["title"] in short_meta["description"]

    # 2. Compilation -> Shorts extraction + deduplication merge
    comp_bp = json.loads((ROOT / "input" / "longform" / "sample_compilation.json").read_text(encoding="utf-8"))
    comp_clips = extract_shorts_blueprints(comp_bp)
    assert len(comp_clips) == 2

    q_path = tmp_path / "queue.json"
    added1, skipped1, _ = merge_into_shorts_queue(comp_clips, q_path)
    assert (added1, skipped1) == (2, 0)
    added2, skipped2, _ = merge_into_shorts_queue(comp_clips, q_path)
    assert (added2, skipped2) == (0, 2)

