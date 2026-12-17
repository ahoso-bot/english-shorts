"""Automated TikTok Scheduled Uploader via Zernio API.

Reads output/batch_summary.csv + output/metadata/meta_*.json + output/videos/video_*.mp4,
uploads unuploaded videos to Zernio presigned storage, schedules (or publishes) them to
the connected TikTok account, and records post IDs in output/tiktok_uploaded_manifest.json
to prevent duplicate uploads.

Usage:
    # 1. Verify Zernio API key and connected TikTok account
    python scripts/tiktok_upload.py --check-account

    # 2. Dry-run to inspect schedule and captions without uploading
    python scripts/tiktok_upload.py --dry-run --start-date 2026-11-27 --time 19:00

    # 3. Actual scheduled upload (JST)
    python scripts/tiktok_upload.py --start-date 2026-11-27 --time 19:00 --interval-hours 24

    # 4. Publish immediately (limit 1 recommended for testing)
    python scripts/tiktok_upload.py --publish-now --limit 1
"""

import argparse
import csv
import datetime
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import config

ZERNIO_BASE_URL = "https://zernio.com/api/v1"
SUMMARY_CSV = config.output_dir / "batch_summary.csv"
RENDER_MANIFEST = config.output_dir / "manifest.json"
TIKTOK_MANIFEST = config.output_dir / "tiktok_uploaded_manifest.json"
DEFAULT_TIMEZONE = "Asia/Tokyo"


def load_manifest() -> Dict[str, Any]:
    if TIKTOK_MANIFEST.exists():
        try:
            return json.loads(TIKTOK_MANIFEST.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_manifest(data: Dict[str, Any]) -> None:
    TIKTOK_MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    TIKTOK_MANIFEST.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def get_api_key() -> str:
    key = os.getenv("ZERNIO_API_KEY", "").strip()
    if not key:
        print("ERROR: ZERNIO_API_KEY is not set in environment or .env file.")
        sys.exit(1)
    return key


def zernio_headers(api_key: str) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }


def resolve_tiktok_account(api_key: str, account_id_override: str = "") -> Dict[str, Any]:
    """Fetch connected TikTok account from Zernio /accounts and validate it is active."""
    resp = requests.get(
        f"{ZERNIO_BASE_URL}/accounts",
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=30,
    )
    resp.raise_for_status()
    accounts = resp.json().get("accounts", [])
    tiktok_accounts = [a for a in accounts if a.get("platform") == "tiktok"]

    if not tiktok_accounts:
        print("ERROR: No TikTok accounts connected in Zernio. Connect one at https://zernio.com first.")
        sys.exit(1)

    target_id = (account_id_override or os.getenv("ZERNIO_TIKTOK_ACCOUNT_ID", "")).strip()
    if target_id:
        for acc in tiktok_accounts:
            if acc.get("_id") == target_id:
                return acc
        print(f"ERROR: ZERNIO_TIKTOK_ACCOUNT_ID '{target_id}' not found among connected TikTok accounts.")
        sys.exit(1)

    active = [a for a in tiktok_accounts if a.get("isActive")]
    return active[0] if active else tiktok_accounts[0]


def build_tiktok_caption(meta: Dict[str, Any], sentence: str) -> str:
    """Format a concise TikTok caption with relevant hashtags (excluding YouTube-only tags)."""
    raw_title = (meta.get("title") or "").strip()
    for yt_tag in ("#YouTubeShorts", "#Shorts"):
        raw_title = raw_title.replace(yt_tag, "")
    clean_title = " ".join(raw_title.split())

    raw_tags = meta.get("hashtags", [])
    tags = [t for t in raw_tags if t not in ("#YouTubeShorts", "#Shorts")]
    if "#TikTok" not in tags:
        tags.append("#TikTok")
    tag_line = " ".join(tags)

    parts = [clean_title]
    if sentence:
        parts.append(f"📖 {sentence}")
    if tag_line:
        parts.append(tag_line)

    caption = "\n\n".join(p for p in parts if p)
    return caption[:2200]


def _build_item_from_record(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    fp = str(row.get("fingerprint", "")).strip()
    video_path = Path(str(row.get("video_path", "")).strip())
    if not fp or not video_path.exists():
        return None

    meta_txt = Path(str(row.get("metadata_txt", "")).strip())
    meta_json = meta_txt.with_suffix(".json")
    if meta_json.exists():
        meta = json.loads(meta_json.read_text(encoding="utf-8"))
    else:
        meta = {
            "title": row.get("youtube_title") or video_path.stem,
            "hashtags": ["#英語学習", "#英語"],
        }

    sentence = str(row.get("sentence", "")).strip()
    caption = build_tiktok_caption(meta, sentence)

    return {
        "fingerprint": fp,
        "sentence": sentence,
        "video_path": video_path,
        "title": meta.get("title", video_path.stem),
        "caption": caption,
        "level": meta.get("level") or row.get("level", ""),
        "question_format": meta.get("question_format") or row.get("question_format", ""),
        "timestamp": str(row.get("timestamp", "")),
    }


def load_pending_items(
    csv_path: Path,
    uploaded: Dict[str, Any],
    source: str = "all",
    dedupe_sentence: bool = True,
) -> List[Dict[str, Any]]:
    """Load unuploaded videos from manifest.json and/or batch_summary.csv."""
    candidates: Dict[str, Dict[str, Any]] = {}

    if source in ("all", "manifest") and RENDER_MANIFEST.exists():
        try:
            render_manifest = json.loads(RENDER_MANIFEST.read_text(encoding="utf-8"))
            for fp, rec in render_manifest.items():
                if not isinstance(rec, dict):
                    continue
                rec_copy = dict(rec)
                rec_copy.setdefault("fingerprint", fp)
                item = _build_item_from_record(rec_copy)
                if item:
                    candidates[item["fingerprint"]] = item
        except Exception as e:
            print(f"Warning: Could not read {RENDER_MANIFEST}: {e}")

    if source in ("all", "csv") and csv_path.exists():
        with open(csv_path, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                item = _build_item_from_record(row)
                if item:
                    candidates[item["fingerprint"]] = item
    elif source == "csv" and not csv_path.exists():
        print(f"Batch summary CSV not found: {csv_path}")
        return []

    uploaded_sentences = {
        str(v.get("caption", "")).splitlines()[2].lstrip("📖 ").strip()
        for v in uploaded.values()
        if isinstance(v, dict) and len(str(v.get("caption", "")).splitlines()) >= 3
    }

    # Filter out already uploaded fingerprints and optionally deduplicate by sentence (keep newest)
    by_sentence: Dict[str, Dict[str, Any]] = {}
    pending: List[Dict[str, Any]] = []

    for item in candidates.values():
        if item["fingerprint"] in uploaded:
            continue
        sent = item["sentence"]
        if dedupe_sentence and sent:
            if sent in uploaded_sentences:
                continue
            prev = by_sentence.get(sent)
            if prev is None or item["video_path"].stat().st_mtime > prev["video_path"].stat().st_mtime:
                by_sentence[sent] = item
        else:
            pending.append(item)

    if dedupe_sentence:
        pending.extend(by_sentence.values())

    pending.sort(key=lambda x: x["video_path"].stat().st_mtime)
    return pending


def upload_media_to_zernio(api_key: str, video_path: Path) -> str:
    """Request presigned URL from Zernio, PUT the MP4 binary, and return publicUrl."""
    file_size = video_path.stat().st_size
    presign_resp = requests.post(
        f"{ZERNIO_BASE_URL}/media/presign",
        headers=zernio_headers(api_key),
        json={
            "filename": video_path.name,
            "contentType": "video/mp4",
            "size": file_size,
        },
        timeout=30,
    )
    presign_resp.raise_for_status()
    presign_data = presign_resp.json()
    upload_url = presign_data["uploadUrl"]
    public_url = presign_data["publicUrl"]

    with open(video_path, "rb") as f:
        put_resp = requests.put(
            upload_url,
            headers={"Content-Type": "video/mp4"},
            data=f,
            timeout=300,
        )
    put_resp.raise_for_status()
    return public_url


def create_tiktok_post(
    api_key: str,
    account_id: str,
    caption: str,
    media_url: str,
    scheduled_for: Optional[str],
    publish_now: bool,
    privacy_level: str,
    draft: bool,
) -> Dict[str, Any]:
    """Create a scheduled or immediate TikTok post via Zernio POST /v1/posts."""
    payload: Dict[str, Any] = {
        "content": caption,
        "mediaItems": [
            {
                "type": "video",
                "url": media_url,
            }
        ],
        "platforms": [
            {
                "platform": "tiktok",
                "accountId": account_id,
            }
        ],
        "tiktokSettings": {
            "privacy_level": privacy_level,
            "allow_comment": True,
            "allow_duet": True,
            "allow_stitch": True,
            "content_preview_confirmed": True,
            "express_consent_given": True,
            "draft": draft,
        },
    }

    if publish_now:
        payload["publishNow"] = True
    elif scheduled_for:
        payload["scheduledFor"] = scheduled_for
        payload["timezone"] = DEFAULT_TIMEZONE

    resp = requests.post(
        f"{ZERNIO_BASE_URL}/posts",
        headers=zernio_headers(api_key),
        json=payload,
        timeout=60,
    )
    if not resp.ok:
        raise RuntimeError(f"Zernio API error {resp.status_code}: {resp.text}")
    return resp.json()


def main() -> None:
    parser = argparse.ArgumentParser(description="Schedule-upload generated English Shorts to TikTok via Zernio.")
    parser.add_argument("--csv", type=str, default=str(SUMMARY_CSV), help="Path to batch_summary.csv.")
    parser.add_argument(
        "--source",
        type=str,
        default="all",
        choices=["all", "manifest", "csv"],
        help="Where to load pending videos from (default: all = manifest.json + batch_summary.csv).",
    )
    parser.add_argument("--no-dedupe", action="store_true", help="Do not deduplicate multiple renders of the same sentence.")
    parser.add_argument("--account-id", type=str, default="", help="Override ZERNIO_TIKTOK_ACCOUNT_ID.")
    parser.add_argument("--start-date", type=str, default="", help="First publish date YYYY-MM-DD (default: day after latest scheduled post, or tomorrow JST).")
    parser.add_argument("--time", type=str, default="19:00", help="Daily publish time HH:MM in JST (default: 19:00).")
    parser.add_argument("--interval-hours", type=int, default=24, help="Hours between scheduled posts (default: 24).")
    parser.add_argument("--limit", type=int, default=0, help="Max videos to upload per run (default: 0 = all pending).")
    parser.add_argument("--publish-now", action="store_true", help="Publish immediately instead of scheduling.")
    parser.add_argument("--draft", action="store_true", help="Send to TikTok Creator Inbox as draft instead of direct publish.")
    parser.add_argument(
        "--privacy",
        type=str,
        default="PUBLIC_TO_EVERYONE",
        choices=["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY"],
        help="TikTok privacy level (default: PUBLIC_TO_EVERYONE).",
    )
    parser.add_argument("--check-account", action="store_true", help="Verify Zernio API key and connected TikTok account, then exit.")
    parser.add_argument("--dry-run", action="store_true", help="Preview schedule and captions without uploading.")
    args = parser.parse_args()

    api_key = get_api_key()

    if args.check_account:
        acc = resolve_tiktok_account(api_key, args.account_id)
        print("Zernio TikTok Account Connected:")
        print(f"  Account ID:  {acc.get('_id')}")
        print(f"  Username:    @{acc.get('username')} ({acc.get('displayName')})")
        print(f"  Profile URL: {acc.get('profileUrl')}")
        print(f"  Status:      {acc.get('platformStatus')} (active={acc.get('isActive')})")
        return

    uploaded = load_manifest()

    jst = datetime.timezone(datetime.timedelta(hours=9))
    now_jst = datetime.datetime.now(jst)
    if args.start_date:
        y, m, d = [int(x) for x in args.start_date.split("-")]
    else:
        latest_dt = now_jst
        for v in uploaded.values():
            pub = v.get("publish_at", "")
            if pub and pub != "immediate":
                try:
                    dt = datetime.datetime.fromisoformat(pub)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=jst)
                    if dt > latest_dt:
                        latest_dt = dt
                except ValueError:
                    pass
        next_day = latest_dt + datetime.timedelta(days=1)
        y, m, d = next_day.year, next_day.month, next_day.day
    hh, mm = [int(x) for x in args.time.split(":")]
    first_slot = datetime.datetime(y, m, d, hh, mm, 0, tzinfo=jst)

    pending = load_pending_items(
        Path(args.csv),
        uploaded,
        source=args.source,
        dedupe_sentence=not args.no_dedupe,
    )

    if not pending:
        print("No pending unuploaded videos found for TikTok.")
        return

    account_id = args.account_id or os.getenv("ZERNIO_TIKTOK_ACCOUNT_ID", "").strip()
    if not args.dry_run:
        acc = resolve_tiktok_account(api_key, account_id)
        account_id = acc["_id"]
        print(f"Using TikTok account: @{acc.get('username')} ({account_id})")

    batch = pending[: args.limit] if args.limit > 0 else pending
    print(f"Found {len(pending)} pending video(s). Processing {len(batch)} in this run:")

    for idx, item in enumerate(batch):
        slot = first_slot + datetime.timedelta(hours=args.interval_hours * idx)
        # Local naive ISO string paired with timezone="Asia/Tokyo"
        scheduled_local = None if args.publish_now else slot.strftime("%Y-%m-%dT%H:%M:%S")
        publish_label = "IMMEDIATE" if args.publish_now else f"{scheduled_local} ({DEFAULT_TIMEZONE})"

        print(f"\n[{idx + 1}/{len(batch)}] {item['title']}")
        print(f"  Video:     {item['video_path']}")
        print(f"  Schedule:  {publish_label}")
        print(f"  Privacy:   {args.privacy} (draft={args.draft})")
        print(f"  Caption:   {item['caption'].splitlines()[0]}...")

        if args.dry_run:
            print("  [DRY-RUN] Skipping Zernio media upload and post creation.")
            continue

        print("  Uploading video to Zernio storage...")
        media_url = upload_media_to_zernio(api_key, item["video_path"])
        print(f"  Media uploaded: {media_url}")

        result = create_tiktok_post(
            api_key=api_key,
            account_id=account_id,
            caption=item["caption"],
            media_url=media_url,
            scheduled_for=scheduled_local,
            publish_now=args.publish_now,
            privacy_level=args.privacy,
            draft=args.draft,
        )
        post_obj = result.get("post", result)
        post_id = post_obj.get("_id", "")
        post_status = post_obj.get("status", "")
        print(f"  Post created! ID: {post_id} (status={post_status})")

        uploaded[item["fingerprint"]] = {
            "post_id": post_id,
            "status": post_status,
            "account_id": account_id,
            "media_url": media_url,
            "title": item["title"],
            "caption": item["caption"],
            "level": item.get("level", ""),
            "question_format": item.get("question_format", ""),
            "publish_at": "immediate" if args.publish_now else slot.isoformat(),
            "uploaded_at": datetime.datetime.now(jst).isoformat(),
        }
        save_manifest(uploaded)

    print("\nDone.")


if __name__ == "__main__":
    main()
