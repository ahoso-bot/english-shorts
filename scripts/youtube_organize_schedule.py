"""Organize and bulk-schedule already-uploaded YouTube Shorts via YouTube Data API v3.

Reads all videos from the authenticated YouTube channel's uploads playlist,
matches each video to local output/manifest.json + output/metadata/meta_*.json
(by fileDetails.fileName, title/stem, or existing uploaded_manifest.json),
detects duplicates and already-scheduled/public videos, interleaves levels and
question formats for optimal channel balance, and updates metadata + publishAt
schedules using videos.update (50 quota units/video -> up to ~190 videos/day).

Usage:
    # 1. Inspect channel videos and local matches (read-only)
    python scripts/youtube_organize_schedule.py --inspect

    # 2. Preview balanced schedule plan without modifying YouTube
    python scripts/youtube_organize_schedule.py --dry-run

    # 3. Apply metadata + scheduled publishAt to YouTube & sync uploaded_manifest.json
    python scripts/youtube_organize_schedule.py --apply

    # Optional: 2 videos/day at 12:00 and 19:00 JST
    python scripts/youtube_organize_schedule.py --dry-run --slots 12:00,19:00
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

from src.config import config

MANIFEST_PATH = config.output_dir / "manifest.json"
UPLOAD_MANIFEST_PATH = config.output_dir / "uploaded_manifest.json"
PLAN_JSON_PATH = config.output_dir / "youtube_schedule_plan.json"
PLAN_MD_PATH = config.output_dir / "youtube_schedule_plan.md"
CLIENT_SECRET = config.root_dir / "config" / "youtube_client_secret.json"
MANAGE_TOKEN_PATH = config.root_dir / "config" / "youtube_manage_token.json"

SCOPES = ["https://www.googleapis.com/auth/youtube"]
JST = datetime.timezone(datetime.timedelta(hours=9))


def _norm_key(text: str) -> str:
    """Normalize a filename/stem/title for fuzzy exact matching."""
    s = (text or "").strip().lower()
    if s.endswith(".mp4"):
        s = s[:-4]
    s = re.sub(r"[\s_\-]+", "_", s)
    s = re.sub(r"[^a-z0-9_]", "", s)
    return s.strip("_")


def get_youtube_service():
    """Authenticate with full YouTube manage scope (read + update)."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError:
        print("ERROR: Required packages not installed.")
        sys.exit(1)

    if not CLIENT_SECRET.exists():
        print(f"ERROR: OAuth client secret not found: {CLIENT_SECRET}")
        sys.exit(1)

    creds = None
    if MANAGE_TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(MANAGE_TOKEN_PATH), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            print("Opening browser for YouTube channel management OAuth consent...")
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
            creds = flow.run_local_server(port=0)
        MANAGE_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def fetch_channel_videos(youtube) -> List[Dict[str, Any]]:
    """Fetch all videos (public, private, scheduled, drafts) from the channel's uploads playlist."""
    ch_resp = youtube.channels().list(mine=True, part="contentDetails,snippet").execute()
    items = ch_resp.get("items", [])
    if not items:
        raise RuntimeError("No YouTube channel found for authenticated account.")

    ch_title = items[0].get("snippet", {}).get("title", "Unknown")
    uploads_playlist_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    print(f"Connected to YouTube channel: {ch_title} (uploads playlist: {uploads_playlist_id})")

    video_ids: List[str] = []
    next_page = None
    while True:
        pl_resp = youtube.playlistItems().list(
            playlistId=uploads_playlist_id,
            part="contentDetails",
            maxResults=50,
            pageToken=next_page,
        ).execute()
        for it in pl_resp.get("items", []):
            vid = it.get("contentDetails", {}).get("videoId")
            if vid:
                video_ids.append(vid)
        next_page = pl_resp.get("nextPageToken")
        if not next_page:
            break

    print(f"Found {len(video_ids)} total video(s) on channel.")
    videos: List[Dict[str, Any]] = []
    for i in range(0, len(video_ids), 50):
        chunk = video_ids[i : i + 50]
        v_resp = youtube.videos().list(
            id=",".join(chunk),
            part="snippet,status,fileDetails",
            maxResults=50,
        ).execute()
        for v in v_resp.get("items", []):
            snippet = v.get("snippet", {})
            status = v.get("status", {})
            file_details = v.get("fileDetails", {})
            videos.append({
                "video_id": v["id"],
                "title": snippet.get("title", ""),
                "description": snippet.get("description", ""),
                "published_at": snippet.get("publishedAt", ""),
                "privacy_status": status.get("privacyStatus", ""),
                "upload_status": status.get("uploadStatus", ""),
                "publish_at": status.get("publishAt", ""),
                "made_for_kids": status.get("selfDeclaredMadeForKids", None),
                "file_name": file_details.get("fileName", ""),
            })
    return videos


def load_local_catalog() -> Dict[str, Any]:
    """Load manifest.json, meta_*.json, and uploaded_manifest.json into lookup indices."""
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if MANIFEST_PATH.exists() else {}
    uploaded = json.loads(UPLOAD_MANIFEST_PATH.read_text(encoding="utf-8")) if UPLOAD_MANIFEST_PATH.exists() else {}

    by_filename: Dict[str, Dict[str, Any]] = {}
    by_norm_stem: Dict[str, Dict[str, Any]] = {}
    by_video_id: Dict[str, Dict[str, Any]] = {}
    by_title: Dict[str, Dict[str, Any]] = {}
    entries: List[Dict[str, Any]] = []

    # Map video_id -> fp from existing uploaded_manifest
    vid_to_fp = {v.get("video_id"): fp for fp, v in uploaded.items() if isinstance(v, dict) and v.get("video_id")}

    for fp, row in manifest.items():
        video_path = Path(row.get("video_path", ""))
        meta_txt = Path(row.get("metadata_txt", "")) if row.get("metadata_txt") else None
        meta_json = meta_txt.with_suffix(".json") if meta_txt else None
        meta: Dict[str, Any] = {}
        if meta_json and meta_json.exists():
            try:
                meta = json.loads(meta_json.read_text(encoding="utf-8"))
            except Exception:
                meta = {}

        title = (meta.get("title") or row.get("youtube_title") or video_path.stem)[:100]
        description = meta.get("description") or f"{row.get('sentence', '')}\n\n#英語学習 #Shorts"
        hashtags = meta.get("hashtags") or ["#英語学習", "#Shorts"]
        tags = [t.lstrip("#") for t in hashtags if isinstance(t, str) and t.strip()]

        entry = {
            "fingerprint": fp,
            "sentence": row.get("sentence", "").strip(),
            "level": meta.get("level") or row.get("level", "standard"),
            "question_format": meta.get("question_format") or row.get("question_format", "syntax_complex"),
            "duration_sec": row.get("duration_sec", 0),
            "timestamp": row.get("timestamp", ""),
            "video_path": str(video_path),
            "file_name": video_path.name,
            "file_stem": video_path.stem,
            "thumbnail_path": row.get("thumbnail_path", ""),
            "title": title,
            "description": description,
            "tags": tags,
            "title_template_id": meta.get("title_template_id", ""),
            "title_angle": meta.get("title_angle", ""),
            "hook_template_id": meta.get("hook_template_id", ""),
        }
        entries.append(entry)
        if video_path.name:
            by_filename[video_path.name.lower()] = entry
            by_norm_stem[_norm_key(video_path.stem)] = entry
        if title:
            by_title[title.strip()] = entry

    for vid, fp in vid_to_fp.items():
        for e in entries:
            if e["fingerprint"] == fp:
                by_video_id[vid] = e
                break

    return {
        "entries": entries,
        "by_filename": by_filename,
        "by_norm_stem": by_norm_stem,
        "by_video_id": by_video_id,
        "by_title": by_title,
        "uploaded": uploaded,
    }


def match_video_to_local(yt_video: Dict[str, Any], catalog: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """Match a YouTube video object to a local manifest entry."""
    vid = yt_video["video_id"]
    if vid in catalog["by_video_id"]:
        return catalog["by_video_id"][vid], "uploaded_manifest_id"

    fn = (yt_video.get("file_name") or "").strip()
    if fn:
        if fn.lower() in catalog["by_filename"]:
            return catalog["by_filename"][fn.lower()], "file_name_exact"
        nk = _norm_key(fn)
        if nk in catalog["by_norm_stem"]:
            return catalog["by_norm_stem"][nk], "file_name_norm"

    title = (yt_video.get("title") or "").strip()
    if title:
        nt = _norm_key(title)
        if nt in catalog["by_norm_stem"]:
            return catalog["by_norm_stem"][nt], "title_as_stem"
        if title in catalog["by_title"]:
            return catalog["by_title"][title], "title_exact"

    return None, "unmatched"


def interleave_for_balance(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Order videos so fill_in_blank/syntax_complex and expert/standard are evenly distributed."""
    if len(items) <= 1:
        return list(items)

    # Group into buckets by (question_format, level), preserving newest-first or deterministic order inside each
    buckets: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for it in items:
        key = (it["local"]["question_format"], it["local"]["level"])
        buckets[key].append(it)

    # Sort each bucket by local timestamp ascending for deterministic progression
    for key in buckets:
        buckets[key].sort(key=lambda x: x["local"].get("timestamp", ""))

    # Weighted proportional interleaving (Bresenham-style smooth distribution)
    total = len(items)
    ordered: List[Dict[str, Any]] = []
    remaining = {k: list(v) for k, v in buckets.items() if v}
    initial_counts = {k: len(v) for k, v in remaining.items()}
    used_counts = {k: 0 for k in remaining}

    last_key: Optional[Tuple[str, str]] = None
    last_fmt: Optional[str] = None
    last_lvl: Optional[str] = None

    while len(ordered) < total:
        candidates = [k for k, v in remaining.items() if v]
        if not candidates:
            break

        def score(k: Tuple[str, str]) -> Tuple[float, int, int, int, str]:
            # How far behind its ideal share is this bucket?
            ideal_used = (len(ordered) + 1) * (initial_counts[k] / total)
            deficit = ideal_used - used_counts[k]
            same_key_pen = 1 if k == last_key else 0
            same_fmt_pen = 1 if k[0] == last_fmt else 0
            same_lvl_pen = 1 if k[1] == last_lvl else 0
            # Higher deficit is better; lower penalties are better
            return (-(deficit), same_key_pen, same_fmt_pen, same_lvl_pen, f"{k[0]}_{k[1]}")

        best_key = min(candidates, key=score)
        chosen = remaining[best_key].pop(0)
        ordered.append(chosen)
        used_counts[best_key] += 1
        last_key = best_key
        last_fmt = best_key[0]
        last_lvl = best_key[1]

    return ordered


def parse_iso_dt(iso_str: str) -> Optional[datetime.datetime]:
    if not iso_str:
        return None
    try:
        return datetime.datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(JST)
    except Exception:
        return None


def generate_slots(
    count: int,
    start_date: datetime.date,
    slot_times: List[Tuple[int, int]],
    existing_slots: set,
) -> List[datetime.datetime]:
    """Generate `count` future JST publishAt datetimes avoiding existing scheduled slots."""
    now_jst = datetime.datetime.now(JST) + datetime.timedelta(minutes=30)
    results: List[datetime.datetime] = []
    cur_date = start_date
    while len(results) < count:
        for hh, mm in slot_times:
            dt = datetime.datetime(cur_date.year, cur_date.month, cur_date.day, hh, mm, 0, tzinfo=JST)
            if dt <= now_jst:
                continue
            slot_key = dt.strftime("%Y-%m-%d %H:%M")
            if slot_key in existing_slots:
                continue
            results.append(dt)
            existing_slots.add(slot_key)
            if len(results) >= count:
                break
        cur_date += datetime.timedelta(days=1)
    return results


def build_plan(
    yt_videos: List[Dict[str, Any]],
    catalog: Dict[str, Any],
    start_date_str: str,
    slots_str: str,
    reschedule_all: bool = False,
) -> Dict[str, Any]:
    """Classify all channel videos and build a clean schedule plan."""
    already_published: List[Dict[str, Any]] = []
    already_scheduled: List[Dict[str, Any]] = []
    matched_pending: List[Dict[str, Any]] = []
    unmatched: List[Dict[str, Any]] = []
    duplicates: List[Dict[str, Any]] = []

    seen_sentences: Dict[str, Dict[str, Any]] = {}

    # First pass: classify matched vs unmatched and lock in public/scheduled sentences
    enriched: List[Dict[str, Any]] = []
    for yv in yt_videos:
        local, match_via = match_video_to_local(yv, catalog)
        rec = {"yt": yv, "local": local, "match_via": match_via}
        enriched.append(rec)

    # Prioritize public & already-scheduled videos first so duplicates of them are detected
    def pass_priority(rec: Dict[str, Any]) -> Tuple[int, str]:
        yv = rec["yt"]
        if yv["privacy_status"] == "public":
            return (0, yv.get("published_at", ""))
        if yv.get("publish_at") and not reschedule_all:
            return (1, yv.get("publish_at", ""))
        # Among pending, prefer newest local render timestamp
        ts = rec["local"].get("timestamp", "") if rec["local"] else ""
        # Reverse timestamp so newer comes first
        return (2, "")

    # Sort pending separately so newer local timestamp wins if duplicated
    pub_or_sched = [r for r in enriched if r["yt"]["privacy_status"] == "public" or (r["yt"].get("publish_at") and not reschedule_all)]
    others = [r for r in enriched if r not in pub_or_sched]
    others.sort(key=lambda r: (r["local"].get("timestamp", "") if r["local"] else ""), reverse=True)

    for rec in pub_or_sched + others:
        yv = rec["yt"]
        local = rec["local"]
        is_public = yv["privacy_status"] == "public"
        has_schedule = bool(yv.get("publish_at"))

        if is_public:
            already_published.append(rec)
            if local and local["sentence"]:
                seen_sentences.setdefault(local["sentence"], rec)
            continue

        if has_schedule and not reschedule_all:
            already_scheduled.append(rec)
            if local and local["sentence"]:
                seen_sentences.setdefault(local["sentence"], rec)
            continue

        if not local:
            unmatched.append(rec)
            continue

        sent = local["sentence"]
        if sent and sent in seen_sentences:
            rec["duplicate_of"] = seen_sentences[sent]["yt"]["video_id"]
            duplicates.append(rec)
            continue

        if sent:
            seen_sentences[sent] = rec
        matched_pending.append(rec)

    # Order pending items for balanced channel mix
    ordered_pending = interleave_for_balance(matched_pending)

    # Determine start date & occupied slots
    existing_slots = set()
    latest_sched_dt: Optional[datetime.datetime] = None
    for rec in already_scheduled:
        dt = parse_iso_dt(rec["yt"].get("publish_at", ""))
        if dt:
            existing_slots.add(dt.strftime("%Y-%m-%d %H:%M"))
            if latest_sched_dt is None or dt > latest_sched_dt:
                latest_sched_dt = dt

    if start_date_str:
        y, m, d = [int(x) for x in start_date_str.split("-")]
        start_date = datetime.date(y, m, d)
    elif latest_sched_dt:
        start_date = (latest_sched_dt + datetime.timedelta(days=1)).date()
    else:
        start_date = (datetime.datetime.now(JST) + datetime.timedelta(days=1)).date()

    slot_times: List[Tuple[int, int]] = []
    for part in slots_str.split(","):
        part = part.strip()
        if not part:
            continue
        hh, mm = [int(x) for x in part.split(":")]
        slot_times.append((hh, mm))
    slot_times.sort()

    assigned_dts = generate_slots(len(ordered_pending), start_date, slot_times, existing_slots)
    schedule_items: List[Dict[str, Any]] = []
    for rec, dt in zip(ordered_pending, assigned_dts):
        schedule_items.append({
            "video_id": rec["yt"]["video_id"],
            "current_title": rec["yt"]["title"],
            "file_name": rec["yt"]["file_name"],
            "match_via": rec["match_via"],
            "publish_at": dt.isoformat(),
            "publish_at_human": dt.strftime("%Y-%m-%d (%a) %H:%M JST"),
            "fingerprint": rec["local"]["fingerprint"],
            "level": rec["local"]["level"],
            "question_format": rec["local"]["question_format"],
            "new_title": rec["local"]["title"],
            "new_description": rec["local"]["description"],
            "new_tags": rec["local"]["tags"][:15],
            "title_template_id": rec["local"]["title_template_id"],
            "title_angle": rec["local"]["title_angle"],
            "hook_template_id": rec["local"]["hook_template_id"],
            "thumbnail_path": rec["local"]["thumbnail_path"],
            "sentence": rec["local"]["sentence"],
        })

    return {
        "generated_at": datetime.datetime.now(JST).isoformat(),
        "summary": {
            "total_on_youtube": len(yt_videos),
            "already_published": len(already_published),
            "already_scheduled": len(already_scheduled),
            "to_schedule": len(schedule_items),
            "duplicates_skipped": len(duplicates),
            "unmatched_skipped": len(unmatched),
            "first_new_slot": schedule_items[0]["publish_at_human"] if schedule_items else None,
            "last_new_slot": schedule_items[-1]["publish_at_human"] if schedule_items else None,
        },
        "already_published": [
            {"video_id": r["yt"]["video_id"], "title": r["yt"]["title"], "published_at": r["yt"]["published_at"]}
            for r in already_published
        ],
        "already_scheduled": [
            {
                "video_id": r["yt"]["video_id"],
                "title": r["yt"]["title"],
                "publish_at": r["yt"]["publish_at"],
                "fingerprint": r["local"]["fingerprint"] if r["local"] else "",
            }
            for r in sorted(already_scheduled, key=lambda x: x["yt"].get("publish_at", ""))
        ],
        "to_schedule": schedule_items,
        "duplicates": [
            {
                "video_id": r["yt"]["video_id"],
                "title": r["yt"]["title"],
                "file_name": r["yt"]["file_name"],
                "duplicate_of": r.get("duplicate_of", ""),
                "sentence": r["local"]["sentence"][:60] if r["local"] else "",
            }
            for r in duplicates
        ],
        "unmatched": [
            {
                "video_id": r["yt"]["video_id"],
                "title": r["yt"]["title"],
                "file_name": r["yt"]["file_name"],
                "privacy_status": r["yt"]["privacy_status"],
            }
            for r in unmatched
        ],
    }


def write_plan_reports(plan: Dict[str, Any]):
    PLAN_JSON_PATH.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    s = plan["summary"]
    lines = [
        "# YouTube 整理・予約投稿プラン",
        "",
        f"- 生成日時: {plan['generated_at']}",
        f"- YouTube上の総動画数: **{s['total_on_youtube']}本**",
        f"- 公開済み: {s['already_published']}本",
        f"- 既存予約済み（維持）: {s['already_scheduled']}本",
        f"- **今回新たに整理＆予約投稿する動画: {s['to_schedule']}本**",
        f"- 重複のためスキップ（非公開維持）: {s['duplicates_skipped']}本",
        f"- ローカル未紐づけ（非公開維持）: {s['unmatched_skipped']}本",
    ]
    if s["first_new_slot"]:
        lines.append(f"- 新規予約期間: **{s['first_new_slot']} 〜 {s['last_new_slot']}**")
    lines.append("")

    if plan["already_scheduled"]:
        lines.append("## 既存予約済み動画（維持）")
        lines.append("| 公開予定 | Video ID | タイトル |")
        lines.append("|---|---|---|")
        for it in plan["already_scheduled"]:
            dt = parse_iso_dt(it["publish_at"])
            dt_str = dt.strftime("%Y-%m-%d %H:%M JST") if dt else it["publish_at"]
            lines.append(f"| {dt_str} | `{it['video_id']}` | {it['title']} |")
        lines.append("")

    if plan["to_schedule"]:
        lines.append("## 新規予約スケジュール一覧")
        lines.append("| # | 公開予定 | Level | Format | Video ID | 新タイトル |")
        lines.append("|---|---|---|---|---|---|")
        for idx, it in enumerate(plan["to_schedule"], 1):
            lines.append(
                f"| {idx} | {it['publish_at_human']} | {it['level']} | {it['question_format']} | `{it['video_id']}` | {it['new_title']} |"
            )
        lines.append("")

    if plan["duplicates"]:
        lines.append("## 重複検出（スキップ・非公開維持）")
        lines.append("| Video ID | 元動画 ID | ファイル名 / 現タイトル | 英文 |")
        lines.append("|---|---|---|---|")
        for it in plan["duplicates"]:
            lines.append(f"| `{it['video_id']}` | `{it['duplicate_of']}` | {it['file_name'] or it['title']} | {it['sentence']} |")
        lines.append("")

    if plan["unmatched"]:
        lines.append("## ローカル未紐づけ（スキップ・非公開維持）")
        lines.append("| Video ID | 公開状態 | ファイル名 | 現タイトル |")
        lines.append("|---|---|---|---|")
        for it in plan["unmatched"]:
            lines.append(f"| `{it['video_id']}` | {it['privacy_status']} | {it['file_name']} | {it['title']} |")
        lines.append("")

    PLAN_MD_PATH.write_text("\n".join(lines), encoding="utf-8")


def apply_plan(youtube, plan: Dict[str, Any], limit: int = 0) -> Tuple[int, int]:
    """Execute videos.update for each item in plan['to_schedule'] and sync uploaded_manifest.json."""
    uploaded = json.loads(UPLOAD_MANIFEST_PATH.read_text(encoding="utf-8")) if UPLOAD_MANIFEST_PATH.exists() else {}
    items = plan["to_schedule"]
    if limit > 0:
        items = items[:limit]

    ok = 0
    failed = 0
    for idx, it in enumerate(items, 1):
        vid = it["video_id"]
        body = {
            "id": vid,
            "snippet": {
                "title": it["new_title"][:100],
                "description": it["new_description"],
                "tags": it["new_tags"][:15],
                "categoryId": "27",  # Education
                "defaultLanguage": "ja",
                "defaultAudioLanguage": "ja",
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": it["publish_at"],
                "selfDeclaredMadeForKids": False,
            },
        }
        try:
            youtube.videos().update(part="snippet,status", body=body).execute()
            ok += 1
            print(f"[{idx}/{len(items)}] OK  {vid} -> {it['publish_at_human']} | {it['new_title'][:48]}")

            uploaded[it["fingerprint"]] = {
                "video_id": vid,
                "url": f"https://youtube.com/shorts/{vid}",
                "title": it["new_title"][:100],
                "level": it["level"],
                "question_format": it["question_format"],
                "title_template_id": it.get("title_template_id", ""),
                "title_angle": it.get("title_angle", ""),
                "hook_template_id": it.get("hook_template_id", ""),
                "publish_at": it["publish_at"],
                "uploaded_at": datetime.datetime.now(JST).isoformat(),
            }
            UPLOAD_MANIFEST_PATH.write_text(json.dumps(uploaded, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            failed += 1
            print(f"[{idx}/{len(items)}] ERR {vid}: {e}")

    return ok, failed


def main():
    parser = argparse.ArgumentParser(description="Organize & schedule already-uploaded YouTube Shorts.")
    parser.add_argument("--inspect", action="store_true", help="Inspect YouTube channel videos & local matches.")
    parser.add_argument("--dry-run", action="store_true", help="Build and save schedule plan without modifying YouTube.")
    parser.add_argument("--apply", action="store_true", help="Apply metadata & scheduled publishAt to YouTube.")
    parser.add_argument("--start-date", type=str, default="", help="Start date YYYY-MM-DD JST (default: day after last scheduled).")
    parser.add_argument("--slots", type=str, default="19:00", help="Comma-separated JST times per day, e.g. '19:00' or '12:00,19:00'.")
    parser.add_argument("--reschedule-all", action="store_true", help="Also reschedule already-scheduled (non-public) videos.")
    parser.add_argument("--limit", type=int, default=0, help="Optional max videos to update in this run (0 = all).")
    args = parser.parse_args()

    if not (args.inspect or args.dry_run or args.apply):
        args.dry_run = True

    youtube = get_youtube_service()
    yt_videos = fetch_channel_videos(youtube)
    catalog = load_local_catalog()
    plan = build_plan(yt_videos, catalog, args.start_date, args.slots, reschedule_all=args.reschedule_all)
    write_plan_reports(plan)

    s = plan["summary"]
    print("\n=== SUMMARY ===")
    print(f"  Total on YouTube:    {s['total_on_youtube']}")
    print(f"  Already published:   {s['already_published']}")
    print(f"  Already scheduled:   {s['already_scheduled']}")
    print(f"  Ready to schedule:   {s['to_schedule']}")
    print(f"  Duplicates skipped:  {s['duplicates_skipped']}")
    print(f"  Unmatched skipped:   {s['unmatched_skipped']}")
    if s["first_new_slot"]:
        print(f"  New schedule window: {s['first_new_slot']} -> {s['last_new_slot']}")
    print(f"\nSaved plan report to:\n  {PLAN_MD_PATH}\n  {PLAN_JSON_PATH}")

    if args.apply:
        if not plan["to_schedule"]:
            print("\nNothing to schedule.")
            return
        print(f"\nApplying metadata & schedule updates to {len(plan['to_schedule'])} video(s)...")
        ok, failed = apply_plan(youtube, plan, limit=args.limit)
        print(f"\nDone! Updated: {ok}, Failed: {failed}")


if __name__ == "__main__":
    main()
