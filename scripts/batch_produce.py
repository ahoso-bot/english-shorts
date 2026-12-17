"""Zero-LLM Mass-Production Batch Factory for English Learning Shorts.

Reads compact Content Blueprints from input/queue.json, compiles them deterministically
(hooks, sticky-note/frosted-glass animations, zoom/pan, YouTube title & description),
keeps VOICEVOX engine warm across all videos, skips already-rendered items via manifest,
supports parallel multiprocessing workers (--workers, default 2), and writes output/batch_summary.csv.

Usage:
    python scripts/batch_produce.py
    python scripts/batch_produce.py --queue input/queue.json --workers 2
    python scripts/batch_produce.py --queue input/queue.json --workers 1 --force
"""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv
import datetime
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import config
from src.main import VideoProductionPipeline, setup_logger
from src.tts import get_japanese_tts


MANIFEST_PATH = config.output_dir / "manifest.json"
SUMMARY_CSV = config.output_dir / "batch_summary.csv"

# Per-worker pipeline instance initialized once per child process
_WORKER_PIPELINE: Optional[VideoProductionPipeline] = None


def _init_worker(log_dir_str: str, batch_ts: str):
    """Initialize a dedicated VideoProductionPipeline inside each worker process."""
    global _WORKER_PIPELINE
    pid = os.getpid()
    worker_log = Path(log_dir_str) / f"batch_{batch_ts}_worker_{pid}.log"
    w_logger = setup_logger(worker_log)
    _WORKER_PIPELINE = VideoProductionPipeline(w_logger)


def _worker_produce_one(job: Tuple[int, str, Dict[str, Any]]) -> Tuple[int, str, Dict[str, Any], Dict[str, Any]]:
    """Run VideoProductionPipeline.process_blueprint for a single job inside a worker process."""
    idx, fp, bp = job
    global _WORKER_PIPELINE
    if _WORKER_PIPELINE is None:
        w_logger = setup_logger()
        _WORKER_PIPELINE = VideoProductionPipeline(w_logger)
    try:
        result = _WORKER_PIPELINE.process_blueprint(bp)
    except Exception as e:
        result = {"success": False, "error": str(e)}
    return idx, fp, bp, (result or {"success": False})


def blueprint_fingerprint(bp: Dict[str, Any]) -> str:
    canonical = json.dumps(bp, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def load_manifest() -> Dict[str, Any]:
    if MANIFEST_PATH.exists():
        try:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}
    return {}


def save_manifest(manifest: Dict[str, Any]):
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)


def write_summary_csv(rows: List[Dict[str, Any]]):
    if not rows:
        return
    fieldnames = ["fingerprint", "sentence", "level", "question_format", "duration_sec", "video_path", "thumbnail_path", "metadata_txt", "youtube_title", "status"]
    with open(SUMMARY_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in fieldnames})


def _record_result(
    fp: str,
    bp: Dict[str, Any],
    result: Dict[str, Any],
    manifest: Dict[str, Any],
) -> Tuple[bool, Dict[str, Any]]:
    sentence = bp.get("sentence", "").strip()
    if result and result.get("success"):
        record = {
            "fingerprint": fp,
            "sentence": sentence,
            "level": bp.get("level", "high"),
            "question_format": bp.get("question_format", "translation"),
            "duration_sec": round(result.get("duration", 0.0), 2),
            "video_path": str(result.get("video_path", "")),
            "thumbnail_path": str(result.get("thumbnail_path", "")),
            "metadata_txt": str(result.get("metadata_txt", "")),
            "youtube_title": result.get("youtube_title", ""),
            "bgm_file": result.get("bgm_file", ""),
            "voicevox_speaker": result.get("voicevox_speaker", ""),
            "timestamp": datetime.datetime.now().isoformat(),
            "status": "OK",
        }
        manifest[fp] = record
        save_manifest(manifest)
        return True, record
    return False, {
        "fingerprint": fp,
        "sentence": sentence,
        "level": bp.get("level", ""),
        "question_format": bp.get("question_format", ""),
        "status": "FAILED",
    }


def main():
    parser = argparse.ArgumentParser(description="Zero-LLM Batch Production Factory for English Shorts")
    parser.add_argument("--queue", type=str, default="input/queue.json", help="Path to blueprint queue JSON.")
    parser.add_argument("--force", action="store_true", help="Re-render items even if already present in manifest.")
    parser.add_argument("--limit", type=int, default=0, help="Max number of items to process (0 = all).")
    parser.add_argument("--workers", type=int, default=2, help="Number of parallel worker processes (default: 2).")
    args = parser.parse_args()

    workers = max(1, int(args.workers))
    queue_path = Path(args.queue)
    if not queue_path.exists():
        print(f"Queue file not found: {queue_path}")
        sys.exit(1)

    with open(queue_path, "r", encoding="utf-8") as f:
        items = json.load(f)

    if not isinstance(items, list) or not items:
        print("Queue JSON must be a non-empty list of Content Blueprint objects.")
        sys.exit(1)

    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    logger = setup_logger(config.logs_dir / f"batch_{ts}.log")
    manifest = load_manifest()

    # Keep summary rows ordered by queue index
    ordered_rows: Dict[int, Dict[str, Any]] = {}
    pending_jobs: List[Tuple[int, str, Dict[str, Any]]] = []
    skipped = 0

    for idx, bp in enumerate(items, start=1):
        if args.limit > 0 and len(pending_jobs) >= args.limit:
            break

        fp = blueprint_fingerprint(bp)
        sentence = bp.get("sentence", "").strip()

        if not args.force and fp in manifest and Path(manifest[fp].get("video_path", "")).exists():
            logger.info("[%d/%d] SKIP (already rendered, hash=%s): %s", idx, len(items), fp, sentence[:50])
            entry = dict(manifest[fp])
            entry["status"] = "SKIPPED_CACHED"
            ordered_rows[idx] = entry
            skipped += 1
            continue

        pending_jobs.append((idx, fp, bp))

    processed = len(pending_jobs)
    succeeded = 0

    if workers > 1 and len(pending_jobs) > 1:
        effective_workers = min(workers, len(pending_jobs))
        logger.info(
            "Starting PARALLEL batch production: %d pending videos across %d worker processes...",
            len(pending_jobs),
            effective_workers,
        )
        # Warm up shared VOICEVOX engine once in parent process so workers never race on port 50021
        try:
            ja_tts = get_japanese_tts()
            if hasattr(ja_tts, "ensure_engine_running"):
                ja_tts.ensure_engine_running()
        except Exception as e:
            logger.warning("VOICEVOX pre-warm skipped: %s", e)

        with ProcessPoolExecutor(
            max_workers=effective_workers,
            initializer=_init_worker,
            initargs=(str(config.logs_dir), ts),
        ) as executor:
            future_map = {}
            for job in pending_jobs:
                idx, fp, bp = job
                logger.info("[%d/%d] QUEUED (hash=%s): %s", idx, len(items), fp, bp.get("sentence", "").strip()[:60])
                fut = executor.submit(_worker_produce_one, job)
                future_map[fut] = job

            for fut in as_completed(future_map):
                idx, fp, bp = future_map[fut]
                try:
                    _, _, _, result = fut.result()
                except Exception as e:
                    logger.exception("[%d/%d] Worker crashed (hash=%s): %s", idx, len(items), fp, e)
                    result = {"success": False}

                ok, row = _record_result(fp, bp, result, manifest)
                ordered_rows[idx] = row
                if ok:
                    succeeded += 1
                    logger.info(
                        "[%d/%d] DONE (hash=%s, %.1fs): %s",
                        idx,
                        len(items),
                        fp,
                        row.get("duration_sec", 0.0),
                        row.get("video_path", ""),
                    )
                else:
                    logger.error("[%d/%d] FAILED (hash=%s): %s", idx, len(items), fp, bp.get("sentence", "")[:60])
    elif pending_jobs:
        pipeline = VideoProductionPipeline(logger)
        for idx, fp, bp in pending_jobs:
            sentence = bp.get("sentence", "").strip()
            logger.info("[%d/%d] PRODUCING (hash=%s): %s", idx, len(items), fp, sentence[:60])
            result = pipeline.process_blueprint(bp)
            ok, row = _record_result(fp, bp, result, manifest)
            ordered_rows[idx] = row
            if ok:
                succeeded += 1

    summary_rows = [ordered_rows[k] for k in sorted(ordered_rows.keys())]
    write_summary_csv(summary_rows)
    logger.info("=" * 60)
    logger.info(
        "BATCH FACTORY COMPLETE: %d produced (%d succeeded), %d skipped (cached), workers=%d.",
        processed,
        succeeded,
        skipped,
        workers,
    )
    logger.info("Summary CSV: %s", SUMMARY_CSV)
    logger.info("=" * 60)

    if succeeded < processed:
        sys.exit(1)


if __name__ == "__main__":
    main()
