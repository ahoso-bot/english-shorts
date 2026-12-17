"""YouTube Shorts Performance & A/B Attribution Tracker (YouTube Data API v3).

Joins output/uploaded_manifest.json with local metadata (level, question_format,
title_angle, title_template_id, hook_template_id, duration_sec) and fetches live
view/like/comment statistics to identify winning hooks and title angles.

Usage:
    # Offline inventory & attribution summary (no API call)
    python scripts/youtube_analytics.py --offline

    # Live YouTube stats fetch & Markdown/CSV report
    python scripts/youtube_analytics.py
"""

import argparse
import csv
import datetime
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import config

UPLOAD_MANIFEST = config.output_dir / "uploaded_manifest.json"
MANIFEST_PATH = config.output_dir / "manifest.json"
CLIENT_SECRET = config.root_dir / "config" / "youtube_client_secret.json"
ANALYTICS_TOKEN = config.root_dir / "config" / "youtube_analytics_token.json"
REPORT_MD = config.output_dir / "analytics_report.md"
REPORT_CSV = config.output_dir / "analytics_report.csv"

READONLY_SCOPES = ["https://www.googleapis.com/auth/youtube.readonly"]


def load_json(path: Path) -> Dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def get_readonly_youtube_service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    if not CLIENT_SECRET.exists():
        print(f"ERROR: OAuth client secret not found: {CLIENT_SECRET}")
        sys.exit(1)

    creds = None
    if ANALYTICS_TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(ANALYTICS_TOKEN), READONLY_SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), READONLY_SCOPES)
            creds = flow.run_local_server(port=0)
        ANALYTICS_TOKEN.write_text(creds.to_json(), encoding="utf-8")

    return build("youtube", "v3", credentials=creds)


def fetch_video_stats(youtube, video_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    stats_map: Dict[str, Dict[str, Any]] = {}
    for i in range(0, len(video_ids), 50):
        chunk = video_ids[i : i + 50]
        resp = youtube.videos().list(part="statistics,snippet,status", id=",".join(chunk)).execute()
        for item in resp.get("items", []):
            vid = item["id"]
            st = item.get("statistics", {})
            stats_map[vid] = {
                "views": int(st.get("viewCount", 0)),
                "likes": int(st.get("likeCount", 0)),
                "comments": int(st.get("commentCount", 0)),
                "privacy": item.get("status", {}).get("privacyStatus", ""),
                "live_title": item.get("snippet", {}).get("title", ""),
            }
    return stats_map


def enrich_records(uploaded: Dict[str, Any], manifest: Dict[str, Any], stats_map: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for fp, up in uploaded.items():
        vid = up.get("video_id", "")
        mf = manifest.get(fp, {})
        meta_json = Path(mf.get("metadata_txt", "")).with_suffix(".json") if mf.get("metadata_txt") else None
        meta = load_json(meta_json) if meta_json and meta_json.exists() else {}
        st = stats_map.get(vid, {})

        views = st.get("views", 0)
        likes = st.get("likes", 0)
        comments = st.get("comments", 0)
        like_rate = round((likes / views) * 100, 2) if views > 0 else 0.0

        rows.append({
            "fingerprint": fp,
            "video_id": vid,
            "url": up.get("url", f"https://youtube.com/shorts/{vid}"),
            "publish_at": up.get("publish_at", ""),
            "privacy": st.get("privacy", "scheduled/unknown"),
            "title": st.get("live_title") or up.get("title", ""),
            "level": up.get("level") or mf.get("level") or meta.get("level") or "unknown",
            "question_format": up.get("question_format") or mf.get("question_format") or meta.get("question_format") or "unknown",
            "title_angle": up.get("title_angle") or mf.get("title_angle") or meta.get("title_angle") or "legacy",
            "title_template_id": up.get("title_template_id") or mf.get("title_template_id") or meta.get("title_template_id") or "legacy",
            "hook_template_id": up.get("hook_template_id") or mf.get("hook_template_id") or meta.get("hook_template_id") or "unknown",
            "duration_sec": mf.get("duration_sec", 0.0),
            "views": views,
            "likes": likes,
            "comments": comments,
            "like_rate_pct": like_rate,
        })
    return rows


def summarize_group(rows: List[Dict[str, Any]], key: str) -> List[str]:
    buckets: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        buckets[str(r.get(key, "unknown"))].append(r)

    lines = [
        f"| {key} | Videos | Total Views | Avg Views | Avg Likes | Avg Comments |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    sorted_items = sorted(
        buckets.items(),
        key=lambda kv: (sum(x["views"] for x in kv[1]) / max(1, len(kv[1]))),
        reverse=True,
    )
    for val, items in sorted_items:
        n = len(items)
        tv = sum(x["views"] for x in items)
        av = tv / n
        al = sum(x["likes"] for x in items) / n
        ac = sum(x["comments"] for x in items) / n
        lines.append(f"| `{val}` | {n} | {tv} | {av:.1f} | {al:.1f} | {ac:.1f} |")
    return lines


def main():
    parser = argparse.ArgumentParser(description="Analyze YouTube Shorts performance by format, level, hook & title angle.")
    parser.add_argument("--offline", action="store_true", help="Skip YouTube API call and output attribution inventory only.")
    args = parser.parse_args()

    uploaded = load_json(UPLOAD_MANIFEST)
    if not uploaded:
        print("No uploaded videos found in output/uploaded_manifest.json.")
        return

    manifest = load_json(MANIFEST_PATH)
    video_ids = [v["video_id"] for v in uploaded.values() if v.get("video_id")]

    stats_map: Dict[str, Dict[str, Any]] = {}
    if not args.offline and video_ids:
        youtube = get_readonly_youtube_service()
        stats_map = fetch_video_stats(youtube, video_ids)

    rows = enrich_records(uploaded, manifest, stats_map)
    rows.sort(key=lambda r: (r["views"], r["publish_at"]), reverse=True)

    # Write CSV
    fieldnames = list(rows[0].keys())
    with open(REPORT_CSV, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    jst = datetime.timezone(datetime.timedelta(hours=9))
    now_str = datetime.datetime.now(jst).strftime("%Y-%m-%d %H:%M JST")
    mode = "OFFLINE INVENTORY" if args.offline else "LIVE YOUTUBE API"

    md_lines = [
        f"# YouTube Shorts Analytics Report ({now_str} | {mode})",
        "",
        f"Tracked Videos: **{len(rows)}** | Total Views: **{sum(r['views'] for r in rows)}** | Total Likes: **{sum(r['likes'] for r in rows)}**",
        "",
        "## Performance by Question Format",
        *summarize_group(rows, "question_format"),
        "",
        "## Performance by Level",
        *summarize_group(rows, "level"),
        "",
        "## Performance by Title Angle (A/B Test)",
        *summarize_group(rows, "title_angle"),
        "",
        "## Performance by Hook Template",
        *summarize_group(rows, "hook_template_id"),
        "",
        "## Video Leaderboard",
        "| PublishAt | Level | Format | Angle | Views | Likes | Comments | Title |",
        "| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- |",
    ]
    for r in rows:
        md_lines.append(
            f"| {r['publish_at'][:16]} | `{r['level']}` | `{r['question_format']}` | `{r['title_angle']}` "
            f"| {r['views']} | {r['likes']} | {r['comments']} | [{r['title'][:45]}]({r['url']}) |"
        )

    report = "\n".join(md_lines) + "\n"
    REPORT_MD.write_text(report, encoding="utf-8")
    print(report)
    print(f"Saved: {REPORT_MD} and {REPORT_CSV}")


if __name__ == "__main__":
    main()
