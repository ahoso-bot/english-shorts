"""Refresh YouTube metadata (titles, descriptions, pinned comments) without re-rendering MP4s.

Reads output/batch_summary.csv + corresponding output/scripts/script_*.json,
re-runs MetadataGenerator (using the new spoiler-free Title Engine), and updates
output/metadata/meta_*.txt, meta_*.json, output/manifest.json, and output/batch_summary.csv.

Usage:
    python scripts/refresh_metadata.py --dry-run
    python scripts/refresh_metadata.py                 # refresh unuploaded pending videos only
    python scripts/refresh_metadata.py --all           # refresh all rows in batch_summary.csv
"""

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import config
from src.metadata_generator import MetadataGenerator

SUMMARY_CSV = config.output_dir / "batch_summary.csv"
MANIFEST_PATH = config.output_dir / "manifest.json"
UPLOAD_MANIFEST = config.output_dir / "uploaded_manifest.json"


def load_json(path: Path) -> Dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def main():
    parser = argparse.ArgumentParser(description="Refresh YouTube metadata without re-rendering MP4s.")
    parser.add_argument("--all", action="store_true", help="Refresh all items (including already uploaded).")
    parser.add_argument("--dry-run", action="store_true", help="Preview new titles without modifying files.")
    args = parser.parse_args()

    if not SUMMARY_CSV.exists():
        print(f"Summary CSV not found: {SUMMARY_CSV}")
        sys.exit(1)

    uploaded = load_json(UPLOAD_MANIFEST)
    manifest = load_json(MANIFEST_PATH)
    gen = MetadataGenerator()

    with open(SUMMARY_CSV, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows: List[Dict[str, str]] = list(reader)

    updated_count = 0
    for row in rows:
        fp = row.get("fingerprint", "").strip()
        if not fp:
            continue
        if not args.all and fp in uploaded:
            continue

        meta_txt = Path(row.get("metadata_txt", "").strip())
        if not meta_txt.name.startswith("meta_"):
            continue
        base_name = meta_txt.stem[len("meta_"):]
        script_path = config.scripts_dir / f"script_{base_name}.json"

        if script_path.exists():
            script = json.loads(script_path.read_text(encoding="utf-8"))
        else:
            # Fallback to existing meta JSON if script JSON is unavailable
            meta_json = meta_txt.with_suffix(".json")
            if not meta_json.exists():
                continue
            script = json.loads(meta_json.read_text(encoding="utf-8"))

        new_meta = gen.generate(script)
        old_title = row.get("youtube_title", "")
        new_title = new_meta["title"]

        print(f"[{fp}] ({new_meta['title_template_id']} / {new_meta['title_angle']})")
        print(f"  OLD: {old_title}")
        print(f"  NEW: {new_title}")

        if not args.dry_run:
            gen.save(new_meta, config.metadata_dir, base_name)
            row["youtube_title"] = new_title
            if fp in manifest:
                manifest[fp]["youtube_title"] = new_title
                manifest[fp]["title_template_id"] = new_meta["title_template_id"]
                manifest[fp]["title_angle"] = new_meta["title_angle"]
                manifest[fp]["hook_template_id"] = new_meta["hook_template_id"]
        updated_count += 1

    if not args.dry_run and updated_count > 0:
        with open(SUMMARY_CSV, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nRefreshed {updated_count} item(s) across metadata/, manifest.json, and batch_summary.csv.")
    else:
        print(f"\n{'[DRY-RUN] Would refresh' if args.dry_run else 'Refreshed'} {updated_count} item(s).")


if __name__ == "__main__":
    main()
