"""Post engagement-prompting owner comments on published YouTube videos with 0 comments.

Reads all public videos from the authenticated channel, checks commentCount == 0,
uses the per-video `pinned_comment` from local metadata if available (or a default
CTA prompt), and posts a top-level comment via YouTube Data API v3.

Note: YouTube Data API v3 does not expose a "pin comment" endpoint; pinning still
requires one click in YouTube Studio, but posting the owner comment immediately
resolves the 0-comment state and triggers engagement.

Usage:
    python scripts/youtube_post_comments.py --dry-run
    python scripts/youtube_post_comments.py --apply
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import config

CLIENT_SECRET = config.root_dir / "config" / "youtube_client_secret.json"
COMMENT_TOKEN_PATH = config.root_dir / "config" / "youtube_comment_token.json"
MANIFEST_PATH = config.output_dir / "manifest.json"
UPLOAD_MANIFEST_PATH = config.output_dir / "uploaded_manifest.json"
SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]

DEFAULT_COMMENT = (
    "何秒で解けましたか？初見正解なら👍、ひっかかったら💡\n"
    "他の問題も毎日12:00・19:00に更新中！チャンネル登録して次の問題にも挑戦してみてください。"
)


def load_json(path: Path) -> Dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def get_youtube_service():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    creds = None
    if COMMENT_TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(COMMENT_TOKEN_PATH), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
            creds = flow.run_local_server(port=0)
        COMMENT_TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def build_vid_to_comment(manifest: Dict[str, Any], uploaded: Dict[str, Any]) -> Dict[str, str]:
    vid_map: Dict[str, str] = {}
    for fp, up in uploaded.items():
        vid = up.get("video_id", "")
        if not vid:
            continue
        mf = manifest.get(fp, {})
        meta_txt = mf.get("metadata_txt")
        meta_json = Path(meta_txt).with_suffix(".json") if meta_txt else (config.metadata_dir / f"meta_{fp}.json")
        if meta_json.exists():
            meta = load_json(meta_json)
            pc = (meta.get("pinned_comment") or "").strip()
            if pc:
                vid_map[vid] = pc
    return vid_map


def fetch_public_zero_comment_videos(youtube) -> tuple[str, List[Dict[str, Any]]]:
    ch_resp = youtube.channels().list(part="id,contentDetails", mine=True).execute()
    ch = ch_resp["items"][0]
    channel_id = ch["id"]
    uploads_pid = ch["contentDetails"]["relatedPlaylists"]["uploads"]

    video_ids: List[str] = []
    page_token = None
    while True:
        pl_resp = youtube.playlistItems().list(
            part="contentDetails",
            playlistId=uploads_pid,
            maxResults=50,
            pageToken=page_token,
        ).execute()
        for item in pl_resp.get("items", []):
            vid = item["contentDetails"]["videoId"]
            if vid not in video_ids:
                video_ids.append(vid)
        page_token = pl_resp.get("nextPageToken")
        if not page_token:
            break

    targets: List[Dict[str, Any]] = []
    for i in range(0, len(video_ids), 50):
        chunk = video_ids[i : i + 50]
        v_resp = youtube.videos().list(
            part="snippet,status,statistics",
            id=",".join(chunk),
        ).execute()
        for v in v_resp.get("items", []):
            status = v.get("status", {})
            stats = v.get("statistics", {})
            if status.get("privacyStatus") != "public":
                continue
            comments = int(stats.get("commentCount", 0))
            views = int(stats.get("viewCount", 0))
            if comments == 0:
                targets.append({
                    "video_id": v["id"],
                    "title": v.get("snippet", {}).get("title", ""),
                    "views": views,
                    "comments": comments,
                })
    targets.sort(key=lambda x: x["views"], reverse=True)
    return channel_id, targets


def main() -> None:
    parser = argparse.ArgumentParser(description="Post engagement comments on public videos with 0 comments.")
    parser.add_argument("--dry-run", action="store_true", help="Preview target videos and comment text.")
    parser.add_argument("--apply", action="store_true", help="Post comments to YouTube.")
    parser.add_argument("--limit", type=int, default=0, help="Max videos to comment on (0 = all).")
    parser.add_argument("--listening-only", action="store_true", help="Only target listening_qXX videos.")
    args = parser.parse_args()

    if not args.dry_run and not args.apply:
        parser.error("Specify --dry-run or --apply")

    youtube = get_youtube_service()
    manifest = load_json(MANIFEST_PATH)
    uploaded = load_json(UPLOAD_MANIFEST_PATH)
    vid_to_comment = build_vid_to_comment(manifest, uploaded)
    listening_vids = {
        up.get("video_id")
        for fp, up in uploaded.items()
        if str(fp).startswith("listening_q") and isinstance(up, dict) and up.get("video_id")
    }

    channel_id, targets = fetch_public_zero_comment_videos(youtube)
    if args.listening_only:
        targets = [t for t in targets if t["video_id"] in listening_vids]
    if args.limit > 0:
        targets = targets[: args.limit]

    print(f"Public videos with 0 comments: {len(targets)}")
    if args.dry_run:
        for idx, t in enumerate(targets[:15], 1):
            text = vid_to_comment.get(t["video_id"], DEFAULT_COMMENT).replace("\n", " / ")
            print(f"[{idx}] {t['video_id']} ({t['views']} views) | {t['title'][:40]} -> {text[:60]}...")
        if len(targets) > 15:
            print(f"... and {len(targets) - 15} more.")
        return

    ok = 0
    failed = 0
    for idx, t in enumerate(targets, 1):
        vid = t["video_id"]
        comment_text = vid_to_comment.get(vid, DEFAULT_COMMENT)
        try:
            youtube.commentThreads().insert(
                part="snippet",
                body={
                    "snippet": {
                        "channelId": channel_id,
                        "videoId": vid,
                        "topLevelComment": {
                            "snippet": {
                                "textOriginal": comment_text,
                            }
                        },
                    }
                },
            ).execute()
            ok += 1
            print(f"[{idx}/{len(targets)}] OK  {vid} ({t['views']} views)")
        except Exception as exc:
            failed += 1
            print(f"[{idx}/{len(targets)}] ERR {vid}: {exc}")

    print(f"\nDone! Posted: {ok}, Failed: {failed}")


if __name__ == "__main__":
    main()
