"""CLI Batch Producer for 16:9 Long-Form Monochrome Magazine English Videos.

Usage:
    # 1. Produce from a long-form blueprint JSON (single object or list of objects)
    python scripts/produce_longform.py --input input/longform/sample_lecture.json

    # 2. Auto-compile a multi-question compilation video directly from existing Shorts queue!
    python scripts/produce_longform.py --from-shorts-queue input/queue.json --count 5 --level high --title "難関大・英文解釈 5問チャレンジ"
"""

import argparse
import csv
import datetime
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import config
from src.longform.pipeline import LongformProductionPipeline
from src.longform.shorts_extractor import extract_shorts_blueprints, merge_into_shorts_queue
from src.main import setup_logger

LF_DIR = config.output_dir / "longform"
MANIFEST_PATH = LF_DIR / "manifest.json"
SUMMARY_CSV = LF_DIR / "batch_summary.csv"
EXTRACTED_SHORTS_QUEUE = LF_DIR / "extracted_shorts_queue.json"


def blueprint_fingerprint(bp: Dict[str, Any]) -> str:
    canonical = json.dumps(bp, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def load_manifest() -> Dict[str, Any]:
    if MANIFEST_PATH.exists():
        try:
            return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_manifest(data: Dict[str, Any]):
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def write_summary_csv(rows: List[Dict[str, Any]]):
    if not rows:
        return
    fieldnames = [
        "fingerprint",
        "mode",
        "title",
        "level",
        "duration_sec",
        "chapters_count",
        "video_path",
        "thumbnail_path",
        "metadata_txt",
        "youtube_title",
        "status",
    ]
    SUMMARY_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(SUMMARY_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in fieldnames})


def build_compilation_from_shorts_queue(
    queue_path: Path,
    count: int,
    offset: int,
    level_filter: str,
    title: str,
    subtitle: str,
    countdown_sec: float,
) -> Dict[str, Any]:
    raw = json.loads(queue_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Shorts queue JSON must be a list of problem blueprints.")

    filtered = [p for p in raw if (not level_filter or p.get("level") == level_filter)]
    selected = filtered[offset : offset + count]
    if not selected:
        raise ValueError(f"No matching problems found in {queue_path} (level={level_filter!r}, offset={offset}).")

    inferred_level = level_filter or selected[0].get("level", "high")
    return {
        "mode": "compilation",
        "title": title or f"英文解釈 厳選{len(selected)}問チャレンジ",
        "subtitle": subtitle or "5秒で見抜く構文と語法の急所",
        "level": inferred_level,
        "countdown_sec": countdown_sec,
        "problems": selected,
    }


def main():
    parser = argparse.ArgumentParser(description="Produce 16:9 long-form English videos.")
    parser.add_argument("--input", type=str, default="", help="Path to long-form blueprint JSON (object or list).")
    parser.add_argument("--from-shorts-queue", type=str, default="", help="Auto-build a compilation video from a Shorts queue JSON.")
    parser.add_argument("--count", type=int, default=5, help="Number of problems to pull when using --from-shorts-queue.")
    parser.add_argument("--offset", type=int, default=0, help="Start index when using --from-shorts-queue.")
    parser.add_argument("--level", type=str, default="", help="Optional level filter (standard/high/expert/practical).")
    parser.add_argument("--title", type=str, default="", help="Video title when using --from-shorts-queue.")
    parser.add_argument("--subtitle", type=str, default="", help="Video subtitle when using --from-shorts-queue.")
    parser.add_argument("--countdown", type=float, default=5.0, help="Countdown seconds per problem (0 for listening mode).")
    parser.add_argument("--force", action="store_true", help="Re-render even if already cached in manifest.")
    parser.add_argument(
        "--no-extract-shorts",
        action="store_true",
        help="Disable automatic extraction of Shorts blueprints from the long-form blueprint.",
    )
    parser.add_argument(
        "--merge-shorts-queue",
        action="store_true",
        help="Append extracted Shorts blueprints into input/queue.json (deduplicated).",
    )
    parser.add_argument(
        "--produce-shorts",
        action="store_true",
        help="Also render all extracted 9:16 Shorts immediately via scripts/batch_produce.py.",
    )
    args = parser.parse_args()

    blueprints: List[Dict[str, Any]] = []
    if args.from_shorts_queue:
        bp = build_compilation_from_shorts_queue(
            queue_path=Path(args.from_shorts_queue),
            count=args.count,
            offset=args.offset,
            level_filter=args.level,
            title=args.title,
            subtitle=args.subtitle,
            countdown_sec=args.countdown,
        )
        blueprints.append(bp)
    elif args.input:
        in_path = Path(args.input)
        if not in_path.exists():
            print(f"Input blueprint file not found: {in_path}")
            sys.exit(1)
        data = json.loads(in_path.read_text(encoding="utf-8"))
        blueprints = data if isinstance(data, list) else [data]
    else:
        print("Specify either --input <blueprint.json> or --from-shorts-queue <input/queue.json>.")
        sys.exit(1)

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log = setup_logger(LF_DIR / "logs" / f"longform_batch_{ts}.log")
    pipeline = LongformProductionPipeline(log)
    manifest = load_manifest()

    summary_rows: List[Dict[str, Any]] = []
    succeeded = 0
    processed = 0

    for idx, bp in enumerate(blueprints, start=1):
        fp = blueprint_fingerprint(bp)
        title = bp.get("title", f"longform_{idx}")

        if not args.force and fp in manifest and Path(manifest[fp].get("video_path", "")).exists():
            log.info("[%d/%d] SKIP cached longform (hash=%s): %s", idx, len(blueprints), fp, title)
            entry = dict(manifest[fp])
            entry["status"] = "SKIPPED_CACHED"
            summary_rows.append(entry)
            continue

        processed += 1
        try:
            res = pipeline.process_blueprint(bp)
            succeeded += 1
            record = {
                "fingerprint": fp,
                "mode": res["mode"],
                "title": res["title"],
                "level": res["level"],
                "duration_sec": res["duration"],
                "chapters_count": res["chapters_count"],
                "video_path": res["video_path"],
                "thumbnail_path": res["thumbnail_path"],
                "metadata_txt": res["metadata_txt"],
                "youtube_title": res["youtube_title"],
                "voicevox_speaker": res["voicevox_speaker"],
                "bgm_file": res["bgm_file"],
                "timestamp": datetime.datetime.now().isoformat(),
                "status": "OK",
            }
            manifest[fp] = record
            save_manifest(manifest)
            summary_rows.append(record)
        except Exception as e:
            log.exception("Long-form production failed for '%s': %s", title, e)
            summary_rows.append({
                "fingerprint": fp,
                "mode": bp.get("mode", ""),
                "title": title,
                "level": bp.get("level", ""),
                "status": "FAILED",
            })

    # Merge existing manifest entries into summary CSV so uploader sees all unuploaded longform videos
    all_rows = list(manifest.values())
    write_summary_csv(all_rows if all_rows else summary_rows)
    log.info("LONG-FORM BATCH COMPLETE: %d/%d succeeded. Summary CSV: %s", succeeded, processed, SUMMARY_CSV)

    # Long-Form First -> Auto-Extract Shorts Blueprints (0 LLM cost)
    if not args.no_extract_shorts and not args.from_shorts_queue:
        extracted_clips: List[Dict[str, Any]] = []
        for bp in blueprints:
            extracted_clips.extend(extract_shorts_blueprints(bp))
        if extracted_clips:
            EXTRACTED_SHORTS_QUEUE.parent.mkdir(parents=True, exist_ok=True)
            EXTRACTED_SHORTS_QUEUE.write_text(
                json.dumps(extracted_clips, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            log.info(
                "AUTO-EXTRACTED %d Shorts blueprint(s) -> %s",
                len(extracted_clips),
                EXTRACTED_SHORTS_QUEUE,
            )
            if args.merge_shorts_queue:
                added, skipped, _ = merge_into_shorts_queue(extracted_clips, config.input_dir / "queue.json")
                log.info("Merged extracted Shorts into input/queue.json (+%d added, %d skipped).", added, skipped)
            if args.produce_shorts:
                cmd = [
                    sys.executable,
                    str(ROOT_DIR / "scripts" / "batch_produce.py"),
                    "--queue",
                    str(EXTRACTED_SHORTS_QUEUE),
                ]
                log.info("Rendering extracted 9:16 Shorts via batch_produce.py...")
                subprocess.run(cmd, check=True)

    if succeeded < processed:
        sys.exit(1)


if __name__ == "__main__":
    main()
