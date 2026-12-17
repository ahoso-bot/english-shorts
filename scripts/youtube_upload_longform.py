"""Automated YouTube Long-Form Scheduled Uploader (YouTube Data API v3).

Reuses the channel's existing OAuth credentials (config/youtube_client_secret.json
and config/youtube_token.json), reads output/longform/batch_summary.csv, uploads
16:9 MP4 videos with scheduled JST publishAt timestamps, attaches 1280x720 custom
thumbnails, and records uploaded IDs in output/longform/uploaded_manifest.json.

Usage:
    # Preview schedule without uploading
    python scripts/youtube_upload_longform.py --dry-run --start-date 2026-11-28 --time 18:00

    # Execute scheduled upload
    python scripts/youtube_upload_longform.py --start-date 2026-11-28 --time 18:00 --interval-hours 168
"""

import argparse
import csv
import datetime
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.youtube_upload import get_authenticated_youtube_service
from src.config import config

LF_DIR = config.output_dir / "longform"
SUMMARY_CSV = LF_DIR / "batch_summary.csv"
UPLOAD_MANIFEST = LF_DIR / "uploaded_manifest.json"


def load_upload_manifest() -> Dict[str, Any]:
    if UPLOAD_MANIFEST.exists():
        try:
            return json.loads(UPLOAD_MANIFEST.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_upload_manifest(data: Dict[str, Any]):
    UPLOAD_MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    UPLOAD_MANIFEST.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_pending_items(csv_path: Path, uploaded: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not csv_path.exists():
        print(f"Long-form summary CSV not found: {csv_path}")
        return []

    pending = []
    with open(csv_path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            fp = row.get("fingerprint", "").strip()
            video_path = Path(row.get("video_path", "").strip())
            if not fp or fp in uploaded or not video_path.exists():
                continue

            meta_txt = Path(row.get("metadata_txt", "").strip())
            meta_json = meta_txt.with_suffix(".json")
            if meta_json.exists():
                meta = json.loads(meta_json.read_text(encoding="utf-8"))
            else:
                meta = {
                    "title": row.get("youtube_title") or row.get("title") or video_path.stem,
                    "description": "#英語学習 #英文解釈",
                    "hashtags": ["#英語学習", "#英文解釈"],
                }

            thumb_str = (row.get("thumbnail_path") or "").strip()
            thumb_path = Path(thumb_str) if thumb_str and Path(thumb_str).exists() else None

            pending.append({
                "fingerprint": fp,
                "mode": row.get("mode", ""),
                "level": row.get("level", ""),
                "video_path": video_path,
                "thumbnail_path": thumb_path,
                "title": meta["title"][:100],
                "description": meta["description"],
                "tags": [t.lstrip("#") for t in meta.get("hashtags", [])],
            })
    return pending


def upload_longform_video(youtube, item: Dict[str, Any], publish_at_iso: Optional[str]) -> str:
    import random
    import time
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    status_body: Dict[str, Any] = {
        "privacyStatus": "private",
        "selfDeclaredMadeForKids": False,
    }
    if publish_at_iso:
        status_body["publishAt"] = publish_at_iso

    body = {
        "snippet": {
            "title": item["title"],
            "description": item["description"],
            "tags": item["tags"][:15],
            "categoryId": "27",  # Education
            "defaultLanguage": "ja",
            "defaultAudioLanguage": "ja",
        },
        "status": status_body,
    }

    # 8 MB chunks (multiple of 256 KB) with exponential backoff for resilient 500MB+ CI uploads
    media = MediaFileUpload(
        str(item["video_path"]),
        mimetype="video/mp4",
        chunksize=8 * 1024 * 1024,
        resumable=True,
    )
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    retryable_statuses = {429, 500, 502, 503, 504}
    max_retries = 6
    response = None
    retry = 0
    while response is None:
        try:
            status, response = request.next_chunk()
            retry = 0
            if status:
                print(f"  Upload progress: {int(status.progress() * 100)}%")
        except HttpError as e:
            code = getattr(getattr(e, "resp", None), "status", None)
            if code in retryable_statuses and retry < max_retries:
                retry += 1
                sleep_s = (2 ** retry) + random.uniform(0.5, 2.0)
                print(f"  Transient HTTP {code} during upload; retrying in {sleep_s:.1f}s ({retry}/{max_retries})...")
                time.sleep(sleep_s)
            else:
                raise
        except Exception as e:
            if retry < max_retries:
                retry += 1
                sleep_s = (2 ** retry) + random.uniform(0.5, 2.0)
                print(f"  Transient network error ({e}); retrying in {sleep_s:.1f}s ({retry}/{max_retries})...")
                time.sleep(sleep_s)
            else:
                raise

    video_id = response["id"]
    print(f"  Uploaded OK! Video ID: {video_id} (https://www.youtube.com/watch?v={video_id})")

    if item.get("thumbnail_path") and item["thumbnail_path"].exists():
        for t_try in range(1, 4):
            try:
                youtube.thumbnails().set(
                    videoId=video_id,
                    media_body=MediaFileUpload(str(item["thumbnail_path"]), mimetype="image/png"),
                ).execute()
                print("  1280x720 custom thumbnail attached.")
                break
            except Exception as e:
                if t_try < 3:
                    time.sleep(2 ** t_try)
                else:
                    print(f"  Note: Thumbnail upload skipped ({e})")

    return video_id


def main():
    parser = argparse.ArgumentParser(description="Schedule-upload 16:9 long-form English videos to YouTube.")
    parser.add_argument("--csv", type=str, default=str(SUMMARY_CSV), help="Path to output/longform/batch_summary.csv.")
    parser.add_argument("--start-date", type=str, default="", help="First publish date YYYY-MM-DD (default: tomorrow JST).")
    parser.add_argument("--time", type=str, default="18:00", help="Publish time HH:MM in JST (default: 18:00).")
    parser.add_argument("--interval-hours", type=int, default=168, help="Hours between scheduled uploads (default: 168 = weekly).")
    parser.add_argument("--limit", type=int, default=3, help="Max videos to upload per run (default: 3).")
    parser.add_argument("--dry-run", action="store_true", help="Preview schedule without uploading.")
    args = parser.parse_args()

    jst = datetime.timezone(datetime.timedelta(hours=9))
    now_jst = datetime.datetime.now(jst)
    if args.start_date:
        y, m, d = [int(x) for x in args.start_date.split("-")]
    else:
        tmrw = now_jst + datetime.timedelta(days=1)
        y, m, d = tmrw.year, tmrw.month, tmrw.day
    hh, mm = [int(x) for x in args.time.split(":")]
    first_slot = datetime.datetime(y, m, d, hh, mm, 0, tzinfo=jst)

    uploaded = load_upload_manifest()
    pending = load_pending_items(Path(args.csv), uploaded)

    if not pending:
        print("No pending unuploaded long-form videos found.")
        return

    batch = pending[: args.limit]
    print(f"Found {len(pending)} pending long-form video(s). Processing {len(batch)} in this run:")

    youtube = None if args.dry_run else get_authenticated_youtube_service()

    for idx, item in enumerate(batch):
        slot = first_slot + datetime.timedelta(hours=args.interval_hours * idx)
        publish_iso = slot.isoformat()
        print(f"\n[{idx + 1}/{len(batch)}] {item['title']}")
        print(f"  Mode:       {item['mode']}")
        print(f"  Video:      {item['video_path']}")
        print(f"  Thumbnail:  {item['thumbnail_path']}")
        print(f"  PublishAt:  {publish_iso} (JST)")

        if args.dry_run:
            print("  [DRY-RUN] Skipping API upload.")
            continue

        vid_id = upload_longform_video(youtube, item, publish_iso)
        uploaded[item["fingerprint"]] = {
            "video_id": vid_id,
            "url": f"https://www.youtube.com/watch?v={vid_id}",
            "title": item["title"],
            "mode": item.get("mode", ""),
            "level": item.get("level", ""),
            "publish_at": publish_iso,
            "uploaded_at": datetime.datetime.now(jst).isoformat(),
        }
        save_upload_manifest(uploaded)

    print("\nDone.")


if __name__ == "__main__":
    main()
