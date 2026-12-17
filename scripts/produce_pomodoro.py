"""CLI Batch Producer for 16:9 English Study Pomodoro BGM Videos.

Outputs MP4, 1280x720 thumbnail, YouTube chaptered metadata, and output/pomodoro/batch_summary.csv
which is directly compatible with `scripts/youtube_upload_longform.py --csv output/pomodoro/batch_summary.csv`.

Usage:
    # 1. Quick 2.5-min demo to verify visuals, audio, and chapters
    python scripts/produce_pomodoro.py --preset demo_2min

    # 2. Full 1-hour morning session (No.1-50)
    python scripts/produce_pomodoro.py --preset morning_1h_25x2 --episode 1 --vocab-start 1

    # 3. Full 2-hour midnight session (No.1-100) with optional English quote TTS
    python scripts/produce_pomodoro.py --preset midnight_2h_25x4 --episode 1 --vocab-start 1 --speak-quotes

    # 4. Preview YouTube scheduled upload
    python scripts/youtube_upload_longform.py --csv output/pomodoro/batch_summary.csv --dry-run
"""

import argparse
import csv
import datetime
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import config
from src.main import setup_logger
from src.pomodoro.pipeline import PomodoroProductionPipeline

POMO_DIR = config.output_dir / "pomodoro"
MANIFEST_PATH = POMO_DIR / "manifest.json"
SUMMARY_CSV = POMO_DIR / "batch_summary.csv"
PRESETS_PATH = config.input_dir / "pomodoro" / "presets.json"


def spec_fingerprint(spec: Dict[str, Any]) -> str:
    canonical = json.dumps(spec, ensure_ascii=False, sort_keys=True)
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


def load_presets() -> Dict[str, Dict[str, Any]]:
    if not PRESETS_PATH.exists():
        raise FileNotFoundError(f"Presets file not found: {PRESETS_PATH}")
    return json.loads(PRESETS_PATH.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description="Produce 16:9 English Study Pomodoro BGM videos.")
    parser.add_argument("--preset", type=str, default="", help="Preset name from input/pomodoro/presets.json.")
    parser.add_argument("--input", type=str, default="", help="Custom blueprint JSON (object or list).")
    parser.add_argument("--list-presets", action="store_true", help="List available presets and exit.")
    parser.add_argument("--episode", type=int, default=None, help="Episode number (rotates background & quotes).")
    parser.add_argument("--vocab-start", type=int, default=None, help="Starting vocabulary No. (e.g. 1, 101, 201).")
    parser.add_argument(
        "--vocab-bank",
        type=str,
        default="",
        help="Vocabulary bank key or JSON path: teppeki_target | systan | passtan_p1 | sokujuku | complete.",
    )
    parser.add_argument("--quote-start", type=int, default=None, help="Starting quote index (1-based) to avoid overlap across mixed presets.")
    parser.add_argument("--theme", type=str, default="", help="Theme override: editorial_light | midnight_dark | sepia_press.")
    parser.add_argument("--bg", type=str, default="", help="Background image filename or path override.")
    parser.add_argument("--intro", type=int, default=None, help="Intro preparation countdown seconds (0 to disable).")
    parser.add_argument("--focus-bgm", type=str, default="", help="Focus phase soundscape/BGM keyword (e.g. rain, campfire, pink).")
    parser.add_argument("--break-bgm", type=str, default="", help="Break phase soundscape/BGM keyword (e.g. waves, waterfall, rain).")
    parser.add_argument("--ambient", type=str, default="", help="Alias for --focus-bgm override.")
    parser.add_argument("--no-binaural", action="store_true", help="Disable stereo binaural beats (enabled by default).")
    parser.add_argument("--speak-quotes", action="store_true", help="Enable calm English TTS reading during break quotes.")
    parser.add_argument("--workers", type=int, default=None, help="Parallel video render workers (default: auto 2-4).")
    parser.add_argument("--output-fps", type=int, default=24, help="Output MP4 frame rate (default: 24fps smooth transitions; set 15 for fast draft).")
    parser.add_argument("--force", action="store_true", help="Re-render even if already in manifest.")
    parser.add_argument("--keep-temp", action="store_true", help="Keep temporary work directory after rendering.")
    args = parser.parse_args()

    setup_logger(config.logs_dir / "pomodoro.log")

    presets = load_presets()
    if args.list_presets:
        print("Available Pomodoro presets:")
        for k, v in presets.items():
            total_s = (int(v.get("focus_sec", 1500)) + int(v.get("break_sec", 300))) * int(v.get("sessions", 2))
            print(f"  - {k:20s} ({total_s // 60:3d}m {total_s % 60:02d}s) | theme={v.get('theme')} | {v.get('title')}")
        return

    specs: List[Dict[str, Any]] = []
    if args.input:
        raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
        specs = raw if isinstance(raw, list) else [raw]
    elif args.preset:
        if args.preset not in presets:
            print(f"Error: Unknown preset '{args.preset}'. Use --list-presets to inspect.", file=sys.stderr)
            sys.exit(1)
        spec = dict(presets[args.preset])
        spec["_preset_name"] = args.preset
        specs = [spec]
    else:
        parser.error("Specify either --preset <name> or --input <path.json> (or --list-presets).")

    # Apply CLI overrides
    for spec in specs:
        if args.episode is not None:
            spec["episode"] = args.episode
        if args.vocab_start is not None:
            spec["vocab_start"] = args.vocab_start
        if args.vocab_bank:
            spec["vocab_bank"] = args.vocab_bank
            spec["_vocab_bank_overridden"] = True
        if args.quote_start is not None:
            spec["quote_start"] = args.quote_start
        if args.theme:
            spec["theme"] = args.theme
        if args.bg:
            spec["bg_image"] = args.bg
        if args.intro is not None:
            spec["intro_sec"] = args.intro
        if args.focus_bgm:
            spec["focus_bgm"] = args.focus_bgm
        if args.break_bgm:
            spec["break_bgm"] = args.break_bgm
        if args.ambient:
            spec["ambient_sound"] = args.ambient
        if args.no_binaural:
            spec["binaural"] = False
        if args.speak_quotes:
            spec["speak_quotes"] = True

    manifest = load_manifest()
    pipeline = PomodoroProductionPipeline(output_dir=POMO_DIR, workers=args.workers, output_fps=args.output_fps)
    summary_rows: List[Dict[str, Any]] = []

    for idx, spec in enumerate(specs, start=1):
        fp = spec_fingerprint(spec)
        cached = manifest.get(fp)
        if not args.force and cached and Path(cached.get("video_path", "")).exists():
            print(f"[{idx}/{len(specs)}] Cached (skip): {cached.get('youtube_title')}")
            summary_rows.append(cached)
            continue

        preset_tag = spec.get("_preset_name") or "custom"
        ep_tag = f"_ep{int(spec['episode']):02d}" if spec.get("episode") else ""
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        base_name = f"pomodoro_{preset_tag}{ep_tag}_{stamp}"

        print(f"[{idx}/{len(specs)}] Producing Pomodoro video: {base_name} ...")
        result = pipeline.run(
            spec=spec,
            base_name=base_name,
            bg_override=args.bg or spec.get("bg_image"),
            ambient_override=args.ambient or spec.get("ambient_sound"),
            focus_bgm_override=args.focus_bgm or spec.get("focus_bgm"),
            break_bgm_override=args.break_bgm or spec.get("break_bgm"),
            keep_temp=args.keep_temp,
        )

        row = {
            "fingerprint": fp,
            "mode": "pomodoro",
            "title": result.plan.title,
            "level": result.plan.theme,
            "duration_sec": result.validation["duration_sec"],
            "chapters_count": len(result.plan.chapters),
            "video_path": str(result.video_path),
            "thumbnail_path": str(result.thumbnail_path),
            "metadata_txt": str(result.metadata_txt),
            "youtube_title": result.metadata["title"],
            "status": "OK",
        }
        manifest[fp] = row
        save_manifest(manifest)
        summary_rows.append(row)

        print(f"  Video:     {result.video_path} ({result.validation['size_mb']} MB)")
        print(f"  Thumbnail: {result.thumbnail_path}")
        print(f"  Metadata:  {result.metadata_txt}")
        print(f"  Title:     {result.metadata['title']}")

    # Include all valid manifest entries in batch_summary.csv so uploader sees full pending queue
    all_rows = [
        entry for entry in manifest.values()
        if Path(entry.get("video_path", "")).exists()
    ]
    write_summary_csv(all_rows or summary_rows)
    print(f"\nUpdated batch summary CSV -> {SUMMARY_CSV} ({len(all_rows or summary_rows)} item(s))")


if __name__ == "__main__":
    main()
