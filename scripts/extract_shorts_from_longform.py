"""Extract 9:16 Shorts Content Blueprints from a 16:9 Long-Form Blueprint JSON.

Implements the "Long-Form First -> Auto-Extract Shorts" workflow at 0 LLM cost.

Usage:
    # 1. Extract Shorts blueprints and merge into input/queue.json
    python scripts/extract_shorts_from_longform.py --input input/longform/sample_lecture.json --merge-queue

    # 2. Extract AND immediately render all extracted 9:16 Shorts via batch_produce.py
    python scripts/extract_shorts_from_longform.py --input input/longform/sample_lecture.json --merge-queue --produce
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import config
from src.longform.shorts_extractor import extract_shorts_blueprints, merge_into_shorts_queue

DEFAULT_EXTRACTED_QUEUE = config.output_dir / "longform" / "extracted_shorts_queue.json"
DEFAULT_MAIN_QUEUE = config.input_dir / "queue.json"


def main():
    parser = argparse.ArgumentParser(description="Extract Shorts blueprints from a long-form blueprint JSON.")
    parser.add_argument("--input", type=str, required=True, help="Path to long-form blueprint JSON (object or list).")
    parser.add_argument(
        "--out-queue",
        type=str,
        default=str(DEFAULT_EXTRACTED_QUEUE),
        help="Path to write the extracted Shorts queue JSON.",
    )
    parser.add_argument(
        "--merge-queue",
        action="store_true",
        help="Also deduplicate and append extracted blueprints into input/queue.json.",
    )
    parser.add_argument(
        "--main-queue",
        type=str,
        default=str(DEFAULT_MAIN_QUEUE),
        help="Target Shorts queue when --merge-queue is set (default: input/queue.json).",
    )
    parser.add_argument(
        "--produce",
        action="store_true",
        help="Immediately run scripts/batch_produce.py on the extracted Shorts queue.",
    )
    parser.add_argument("--limit", type=int, default=0, help="Optional max Shorts to render when --produce is set.")
    args = parser.parse_args()

    in_path = Path(args.input)
    if not in_path.exists():
        print(f"Long-form blueprint not found: {in_path}")
        sys.exit(1)

    raw = json.loads(in_path.read_text(encoding="utf-8"))
    lf_list: List[Dict[str, Any]] = raw if isinstance(raw, list) else [raw]

    all_extracted: List[Dict[str, Any]] = []
    for lf_bp in lf_list:
        clips = extract_shorts_blueprints(lf_bp)
        all_extracted.extend(clips)

    if not all_extracted:
        print("No Shorts-eligible sentences/examples found in the long-form blueprint.")
        sys.exit(0)

    out_queue_path = Path(args.out_queue)
    out_queue_path.parent.mkdir(parents=True, exist_ok=True)
    out_queue_path.write_text(json.dumps(all_extracted, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Extracted {len(all_extracted)} Shorts blueprint(s) -> {out_queue_path}")
    for i, bp in enumerate(all_extracted, start=1):
        print(f"  [{i}] ({bp.get('level', 'high')}/{bp.get('question_format', '')}) {bp.get('sentence', '')}")

    if args.merge_queue:
        added, skipped, _ = merge_into_shorts_queue(all_extracted, Path(args.main_queue))
        print(f"Merged into {args.main_queue}: +{added} added, {skipped} duplicate(s) skipped.")

    if args.produce:
        cmd = [
            sys.executable,
            str(ROOT_DIR / "scripts" / "batch_produce.py"),
            "--queue",
            str(out_queue_path),
        ]
        if args.limit > 0:
            cmd.extend(["--limit", str(args.limit)])
        print(f"\nRunning Shorts batch factory: {' '.join(cmd)}")
        res = subprocess.run(cmd)
        sys.exit(res.returncode)


if __name__ == "__main__":
    main()
