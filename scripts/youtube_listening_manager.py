"""Audit, deduplicate, schedule, and upload missing Common Test Listening Shorts (Q01-Q34).

Uses YouTube Data API v3 (config/youtube_manage_token.json):
- --inspect: Read-only audit of channel videos vs master_queue.json (duplicates, scheduled, drafts, missing)
- --apply:   Schedule all already-uploaded unscheduled drafts via videos.update (50 units/video),
             optionally delete duplicates (--delete-duplicates), and upload missing ones (--upload-missing).
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.youtube_organize_schedule import (
    JST,
    UPLOAD_MANIFEST_PATH,
    fetch_channel_videos,
    get_youtube_service,
)
from src.config import config

MASTER_QUEUE = ROOT_DIR / "input" / "listening" / "master_queue.json"
Q_RE = re.compile(r"listening_q(\d{2})", re.IGNORECASE)
TITLE_Q_RE = re.compile(r"【共通テスト英語リスニング】Q\.(\d{2})")


def detect_listening_id(yt_video: Dict[str, Any]) -> Optional[str]:
    fn = yt_video.get("file_name") or ""
    title = yt_video.get("title") or ""
    for text in (fn, title):
        m = Q_RE.search(text)
        if m:
            return f"listening_q{int(m.group(1)):02d}"
    m2 = TITLE_Q_RE.search(title)
    if m2:
        return f"listening_q{int(m2.group(1)):02d}"
    return None


def load_meta_for_id(vid_id: str) -> Dict[str, Any]:
    meta_json = config.metadata_dir / f"meta_{vid_id}.json"
    if not meta_json.exists():
        raise FileNotFoundError(f"Missing metadata JSON: {meta_json}")
    return json.loads(meta_json.read_text(encoding="utf-8"))


def audit_channel(yt) -> Dict[str, Any]:
    master = json.loads(MASTER_QUEUE.read_text(encoding="utf-8"))
    master_ids = [bp["id"] for bp in master]
    master_by_id = {bp["id"]: bp for bp in master}

    all_vids = fetch_channel_videos(yt)
    by_qid: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    occupied_06_dates = set()

    for v in all_vids:
        pub = v.get("publish_at") or ""
        if pub:
            try:
                dt = datetime.datetime.fromisoformat(pub.replace("Z", "+00:00")).astimezone(JST)
                if dt.hour == 6 and dt.minute == 0:
                    occupied_06_dates.add(dt.date().isoformat())
            except Exception:
                pass
        qid = detect_listening_id(v)
        if qid and qid in master_by_id:
            by_qid[qid].append(v)

    # For each qid, pick primary video (prefer public/scheduled, else earliest/latest valid private)
    primary: Dict[str, Dict[str, Any]] = {}
    duplicates: Dict[str, List[Dict[str, Any]]] = {}
    missing: List[str] = []

    for qid in master_ids:
        matches = by_qid.get(qid, [])
        if not matches:
            missing.append(qid)
            continue

        def sort_key(v: Dict[str, Any]):
            is_pub = 0 if v["privacy_status"] == "public" else 1
            is_sched = 0 if v.get("publish_at") else 1
            return (is_pub, is_sched, v.get("published_at", ""))

        matches_sorted = sorted(matches, key=sort_key)
        primary[qid] = matches_sorted[0]
        if len(matches_sorted) > 1:
            duplicates[qid] = matches_sorted[1:]

    return {
        "master": master,
        "master_by_id": master_by_id,
        "all_count": len(all_vids),
        "primary": primary,
        "duplicates": duplicates,
        "missing": missing,
        "occupied_06_dates": sorted(occupied_06_dates),
    }


def print_audit(report: Dict[str, Any]):
    primary = report["primary"]
    duplicates = report["duplicates"]
    missing = report["missing"]
    print("\n================ LISTENING CHANNEL AUDIT ================")
    print(f"Master queue total:      {len(report['master'])} (Q01-Q34)")
    print(f"Found on channel:        {len(primary)}")
    print(f"Missing (not uploaded):  {len(missing)} -> {missing}")
    dup_total = sum(len(v) for v in duplicates.values())
    print(f"Duplicate copies found:  {dup_total} across {len(duplicates)} question(s)")
    print(f"Existing 06:00 slots:    {report['occupied_06_dates'][:10]} (total {len(report['occupied_06_dates'])})")

    print("\n--- Matched Primary Videos ---")
    for bp in report["master"]:
        qid = bp["id"]
        if qid not in primary:
            print(f"  {qid} | MISSING (not on YouTube)")
            continue
        v = primary[qid]
        dups = duplicates.get(qid, [])
        dup_str = f"  [DUP x{len(dups)}: {[d['video_id'] for d in dups]}]" if dups else ""
        print(
            f"  {qid} | {v['video_id']} | {v['privacy_status']:<8} | "
            f"pubAt={v.get('publish_at') or '-':<25} | file={v.get('file_name') or '-'}{dup_str}"
        )


def update_video_schedule(yt, video_id: str, meta: Dict[str, Any], publish_iso: str):
    tags = [t.lstrip("#") for t in meta.get("hashtags", [])][:15]
    body = {
        "id": video_id,
        "snippet": {
            "title": meta["title"][:100],
            "description": meta["description"],
            "tags": tags,
            "categoryId": "27",
            "defaultLanguage": "ja",
            "defaultAudioLanguage": "ja",
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_iso,
            "selfDeclaredMadeForKids": False,
        },
    }
    yt.videos().update(part="snippet,status", body=body).execute()


def upload_new_video(yt, mp4_path: Path, meta: Dict[str, Any], publish_iso: str) -> str:
    from googleapiclient.http import MediaFileUpload

    tags = [t.lstrip("#") for t in meta.get("hashtags", [])][:15]
    body = {
        "snippet": {
            "title": meta["title"][:100],
            "description": meta["description"],
            "tags": tags,
            "categoryId": "27",
            "defaultLanguage": "ja",
            "defaultAudioLanguage": "ja",
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": publish_iso,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(str(mp4_path), mimetype="video/mp4", resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    return resp["id"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inspect", action="store_true", help="Read-only audit.")
    parser.add_argument("--apply", action="store_true", help="Apply schedule updates & optional cleanup/uploads.")
    parser.add_argument("--delete-duplicates", action="store_true", help="Delete duplicate private copies on YouTube.")
    parser.add_argument("--upload-missing", action="store_true", help="Upload missing listening videos.")
    parser.add_argument("--upload-limit", type=int, default=5, help="Max new uploads in this run.")
    parser.add_argument("--start-date", default="2026-12-10", help="First publish date YYYY-MM-DD.")
    parser.add_argument("--time", default="06:00", help="Daily publish time HH:MM JST.")
    parser.add_argument("--interval-hours", type=int, default=24)
    args = parser.parse_args()

    yt = get_youtube_service()
    report = audit_channel(yt)
    print_audit(report)

    if args.inspect or not args.apply:
        return

    y, m, d = [int(x) for x in args.start_date.split("-")]
    hh, mm = [int(x) for x in args.time.split(":")]
    base_slot = datetime.datetime(y, m, d, hh, mm, 0, tzinfo=JST)

    # 1. Delete duplicate copies (only private/unscheduled ones for safety)
    if args.delete_duplicates and report["duplicates"]:
        print("\n--- Deleting Duplicate Copies ---")
        for qid, dup_list in report["duplicates"].items():
            for dv in dup_list:
                if dv["privacy_status"] == "public":
                    print(f"  SKIP public duplicate {qid} ({dv['video_id']})")
                    continue
                yt.videos().delete(id=dv["video_id"]).execute()
                print(f"  DELETED duplicate {qid} -> {dv['video_id']} (file={dv.get('file_name')})")

    uploaded_manifest = (
        json.loads(UPLOAD_MANIFEST_PATH.read_text(encoding="utf-8"))
        if UPLOAD_MANIFEST_PATH.exists()
        else {}
    )

    # 2. Assign deterministic sequential 06:00 slots for Q01..Q34 (index 0..33)
    new_uploads_done = 0
    print("\n--- Scheduling & Uploading Q01-Q34 ---")
    for idx, bp in enumerate(report["master"]):
        qid = bp["id"]
        slot_iso = (base_slot + datetime.timedelta(hours=args.interval_hours * idx)).isoformat()
        meta = load_meta_for_id(qid)

        if qid in report["primary"]:
            v = report["primary"][qid]
            vid_id = v["video_id"]
            if v["privacy_status"] == "public":
                print(f"  [PUBLIC] {qid} ({vid_id}) already public -> skipping update")
                continue
            update_video_schedule(yt, vid_id, meta, slot_iso)
            print(f"  [SCHEDULED] {qid} ({vid_id}) -> {slot_iso} | {meta['title']}")
            uploaded_manifest[qid] = {
                "video_id": vid_id,
                "url": f"https://youtube.com/shorts/{vid_id}",
                "title": meta["title"],
                "level": "standard",
                "question_format": "listening",
                "publish_at": slot_iso,
                "uploaded_at": datetime.datetime.now(JST).isoformat(),
            }
        elif args.upload_missing:
            if new_uploads_done >= args.upload_limit:
                print(f"  [DEFERRED] {qid} -> reached upload-limit ({args.upload_limit})")
                continue
            mp4_path = ROOT_DIR / "output" / "videos" / f"{qid}.mp4"
            vid_id = upload_new_video(yt, mp4_path, meta, slot_iso)
            new_uploads_done += 1
            print(f"  [UPLOADED+SCHEDULED] {qid} ({vid_id}) -> {slot_iso} | {meta['title']}")
            uploaded_manifest[qid] = {
                "video_id": vid_id,
                "url": f"https://youtube.com/shorts/{vid_id}",
                "title": meta["title"],
                "level": "standard",
                "question_format": "listening",
                "publish_at": slot_iso,
                "uploaded_at": datetime.datetime.now(JST).isoformat(),
            }
        else:
            print(f"  [MISSING] {qid} (pass --upload-missing to upload)")

        UPLOAD_MANIFEST_PATH.write_text(json.dumps(uploaded_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\nAll requested operations completed.")


if __name__ == "__main__":
    main()
