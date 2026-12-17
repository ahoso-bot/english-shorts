"""Automated YouTube Shorts Scheduled Uploader (YouTube Data API v3).

Reads output/batch_summary.csv + output/metadata/meta_*.json + output/videos/video_*.mp4,
uploads unuploaded videos as 'private' with ISO-8601 scheduled publishAt timestamps (JST),
and records uploaded YouTube Video IDs in output/uploaded_manifest.json to prevent duplicates.

Usage:
    # 1. Dry-run to inspect schedule without uploading (requires no credentials)
    python scripts/youtube_upload.py --dry-run --start-date 2026-11-26 --time 19:00

    # 2. Actual scheduled upload (requires config/youtube_client_secret.json)
    python scripts/youtube_upload.py --start-date 2026-11-26 --time 19:00 --interval-hours 24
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

from src.config import config

SUMMARY_CSV = config.output_dir / "batch_summary.csv"
UPLOAD_MANIFEST = config.output_dir / "uploaded_manifest.json"
CLIENT_SECRET = config.root_dir / "config" / "youtube_client_secret.json"
TOKEN_PATH = config.root_dir / "config" / "youtube_token.json"

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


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


def get_authenticated_youtube_service():
    """Authenticate via OAuth2 (opens browser once on first run, reuses refresh token thereafter)."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError:
        print("ERROR: Required packages not installed. Run:")
        print(f"  {config.python_path} -m pip install google-api-python-client google-auth-oauthlib google-auth-httplib2")
        sys.exit(1)

    if not CLIENT_SECRET.exists():
        print(f"ERROR: OAuth client secret file not found: {CLIENT_SECRET}")
        print("See YOUTUBE_SETUP.md for the 3-minute free Google Cloud setup steps.")
        sys.exit(1)

    creds = None
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def load_pending_items(csv_path: Path, uploaded: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not csv_path.exists():
        print(f"Batch summary CSV not found: {csv_path}")
        return []

    pending = []
    with open(csv_path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            fp = row.get("fingerprint", "").strip()
            video_path = Path(row.get("video_path", "").strip())
            if not fp or fp in uploaded:
                continue
            if not video_path.exists():
                continue

            # Resolve metadata JSON next to metadata_txt
            meta_txt = Path(row.get("metadata_txt", "").strip())
            meta_json = meta_txt.with_suffix(".json")
            if meta_json.exists():
                meta = json.loads(meta_json.read_text(encoding="utf-8"))
            else:
                meta = {
                    "title": row.get("youtube_title") or video_path.stem,
                    "description": f"{row.get('sentence', '')}\n\n#英語学習 #Shorts",
                    "hashtags": ["#英語学習", "#Shorts"],
                }

            thumb_path = Path(row.get("thumbnail_path", "").strip()) if row.get("thumbnail_path") else None
            if not thumb_path or not thumb_path.exists():
                stem_base = video_path.stem[6:] if video_path.stem.startswith("video_") else video_path.stem
                candidate_thumb = config.thumbnails_dir / f"thumb_{stem_base}.png"
                thumb_path = candidate_thumb if candidate_thumb.exists() else None

            pending.append({
                "fingerprint": fp,
                "sentence": row.get("sentence", ""),
                "video_path": video_path,
                "thumbnail_path": thumb_path,
                "title": meta["title"][:100],
                "description": meta["description"],
                "tags": [t.lstrip("#") for t in meta.get("hashtags", [])],
                "level": meta.get("level") or row.get("level", ""),
                "question_format": meta.get("question_format") or row.get("question_format", ""),
                "title_template_id": meta.get("title_template_id", ""),
                "title_angle": meta.get("title_angle", ""),
                "hook_template_id": meta.get("hook_template_id", ""),
            })
    return pending


def upload_video(youtube, item: Dict[str, Any], publish_at_iso: Optional[str]) -> str:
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
            "categoryId": "27",  # 27 = Education
            "defaultLanguage": "ja",
            "defaultAudioLanguage": "ja",
        },
        "status": status_body,
    }

    media = MediaFileUpload(str(item["video_path"]), mimetype="video/mp4", resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"  Upload progress: {int(status.progress() * 100)}%")

    video_id = response["id"]
    print(f"  Uploaded OK! Video ID: {video_id} (https://youtube.com/shorts/{video_id})")

    # Optionally set custom thumbnail (useful for PC / regular video shelf; Shorts mobile uses video frame)
    if item.get("thumbnail_path") and item["thumbnail_path"].exists():
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(item["thumbnail_path"]), mimetype="image/png"),
            ).execute()
            print("  Custom thumbnail attached.")
        except Exception as e:
            print(f"  Note: Thumbnail upload skipped ({e})")

    return video_id


def main():
    parser = argparse.ArgumentParser(description="Schedule-upload generated English Shorts to YouTube.")
    parser.add_argument("--csv", type=str, default=str(SUMMARY_CSV), help="Path to batch_summary.csv.")
    parser.add_argument("--start-date", type=str, default="", help="First publish date YYYY-MM-DD (default: tomorrow JST).")
    parser.add_argument("--time", type=str, default="19:00", help="Daily publish time HH:MM in JST (default: 19:00).")
    parser.add_argument("--interval-hours", type=int, default=24, help="Hours between scheduled uploads (default: 24).")
    parser.add_argument("--limit", type=int, default=5, help="Max videos to upload per run (default: 5; YouTube free quota ~6/day).")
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
        print("No pending unuploaded videos found.")
        return

    batch = pending[: args.limit]
    print(f"Found {len(pending)} pending video(s). Processing {len(batch)} in this run:")

    youtube = None if args.dry_run else get_authenticated_youtube_service()

    for idx, item in enumerate(batch):
        slot = first_slot + datetime.timedelta(hours=args.interval_hours * idx)
        publish_iso = slot.isoformat()
        print(f"\n[{idx + 1}/{len(batch)}] {item['title']}")
        print(f"  Video:      {item['video_path']}")
        print(f"  Thumbnail:  {item['thumbnail_path']}")
        print(f"  PublishAt:  {publish_iso} (JST)")

        if args.dry_run:
            print("  [DRY-RUN] Skipping API upload.")
            continue

        vid_id = upload_video(youtube, item, publish_iso)
        uploaded[item["fingerprint"]] = {
            "video_id": vid_id,
            "url": f"https://youtube.com/shorts/{vid_id}",
            "title": item["title"],
            "level": item.get("level", ""),
            "question_format": item.get("question_format", ""),
            "title_template_id": item.get("title_template_id", ""),
            "title_angle": item.get("title_angle", ""),
            "hook_template_id": item.get("hook_template_id", ""),
            "publish_at": publish_iso,
            "uploaded_at": datetime.datetime.now(jst).isoformat(),
        }
        save_upload_manifest(uploaded)

    print("\nDone.")


if __name__ == "__main__":
    main()
