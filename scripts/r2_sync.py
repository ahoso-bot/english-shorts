"""Cloudflare R2 (S3-compatible) Asset Sync & Unattended Episode State Manager.

Keeps Git repositories lightweight (<10 MB) by storing large background photos, BGM tracks,
and ambient audio in Cloudflare R2 (10 GB Free Tier, $0 egress), plus `pomodoro/state.json`
to automatically track `next_episode` and `next_vocab_start` across unattended weekly runs.

Required Environment Variables:
    R2_ENDPOINT_URL       e.g. https://<ACCOUNT_ID>.r2.cloudflarestorage.com
    R2_ACCESS_KEY_ID      R2 API token Access Key ID
    R2_SECRET_ACCESS_KEY  R2 API token Secret Access Key
    R2_BUCKET_NAME        e.g. english-shorts-assets

Usage:
    # 1. One-time push of local assets to Cloudflare R2
    python scripts/r2_sync.py push-assets

    # 2. Pull assets from R2 on GitHub Actions runner (skips existing same-size files)
    python scripts/r2_sync.py pull-assets

    # 3. Read / advance unattended episode state
    python scripts/r2_sync.py get-state --vocab-step 50
    python scripts/r2_sync.py advance-state --episodes-done 1 --vocab-step 50
"""

import argparse
import datetime
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict

ROOT_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv_if_present() -> None:
    """Auto-load local .env into os.environ (without overwriting explicit env vars / CI secrets)."""
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and val:
                os.environ.setdefault(key, val)
    except Exception:
        pass


ASSET_PREFIXES = [
    "assets/pomodoro_bg",
    "assets/pomodoro_bgm",
    "assets/pomodoro_ambient",
    "assets/sfx",
    "assets/fonts",
]
STATE_KEY = "pomodoro/state.json"


def _get_s3_client():
    try:
        import boto3
        from botocore.config import Config
    except ImportError:
        print("Error: boto3 is required for Cloudflare R2 sync. Install with: pip install boto3", file=sys.stderr)
        sys.exit(1)

    _load_dotenv_if_present()
    endpoint = os.environ.get("R2_ENDPOINT_URL", "").strip().strip('"').strip("'").rstrip("/")
    key_id = os.environ.get("R2_ACCESS_KEY_ID", "").strip().strip('"').strip("'")
    secret = os.environ.get("R2_SECRET_ACCESS_KEY", "").strip().strip('"').strip("'")
    bucket = os.environ.get("R2_BUCKET_NAME", "").strip().strip('"').strip("'")
    missing = [
        name for name, val in [
            ("R2_ENDPOINT_URL", endpoint),
            ("R2_ACCESS_KEY_ID", key_id),
            ("R2_SECRET_ACCESS_KEY", secret),
            ("R2_BUCKET_NAME", bucket),
        ]
        if not val or val.startswith("your_")
    ]
    if missing:
        print(
            f"Error: Missing {', '.join(missing)}.\n"
            f"Tip: Add them once to {ROOT_DIR / '.env'} (gitignored) so you never need to re-export them.",
            file=sys.stderr,
        )
        sys.exit(1)

    if len(key_id) != 32 or len(secret) != 64:
        print(
            f"Warning: R2 key length looks unusual (R2_ACCESS_KEY_ID={len(key_id)} chars [expected 32], "
            f"R2_SECRET_ACCESS_KEY={len(secret)} chars [expected 64]). Check GitHub Secrets / .env.",
            file=sys.stderr,
        )

    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=key_id,
        aws_secret_access_key=secret,
        region_name="auto",
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
    return client, bucket


def push_assets():
    s3, bucket = _get_s3_client()
    uploaded = 0
    skipped = 0
    for rel_dir in ASSET_PREFIXES:
        local_dir = ROOT_DIR / rel_dir
        if not local_dir.exists():
            continue
        for fpath in sorted(local_dir.rglob("*")):
            if not fpath.is_file() or fpath.name.startswith("."):
                continue
            key = fpath.relative_to(ROOT_DIR).as_posix()
            local_size = fpath.stat().st_size
            try:
                head = s3.head_object(Bucket=bucket, Key=key)
                if head.get("ContentLength") == local_size:
                    skipped += 1
                    continue
            except Exception:
                pass
            print(f"Uploading {key} ({local_size / 1024:.1f} KB)...")
            s3.upload_file(str(fpath), bucket, key)
            uploaded += 1
    print(f"R2 push complete: {uploaded} uploaded, {skipped} unchanged.")


def pull_assets():
    s3, bucket = _get_s3_client()
    downloaded = 0
    skipped = 0
    paginator = s3.get_paginator("list_objects_v2")
    for prefix in ASSET_PREFIXES:
        for page in paginator.paginate(Bucket=bucket, Prefix=prefix + "/"):
            for obj in page.get("Contents") or []:
                key = obj["Key"]
                if key.endswith("/"):
                    continue
                size = int(obj.get("Size", 0))
                local_path = ROOT_DIR / key
                if local_path.exists() and local_path.stat().st_size == size:
                    skipped += 1
                    continue
                local_path.parent.mkdir(parents=True, exist_ok=True)
                s3.download_file(bucket, key, str(local_path))
                downloaded += 1
    print(f"R2 pull complete: {downloaded} downloaded, {skipped} already up-to-date.")


def read_state(default_episode: int = 1, default_vocab_start: int = 1) -> Dict[str, Any]:
    s3, bucket = _get_s3_client()
    try:
        resp = s3.get_object(Bucket=bucket, Key=STATE_KEY)
        return json.loads(resp["Body"].read().decode("utf-8"))
    except Exception:
        return {
            "next_episode": default_episode,
            "next_vocab_start": default_vocab_start,
            "total_vocab_bank": 1324,
            "last_run_utc": "",
        }


def write_state(state: Dict[str, Any]):
    s3, bucket = _get_s3_client()
    body = json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8")
    s3.put_object(Bucket=bucket, Key=STATE_KEY, Body=body, ContentType="application/json")


def main():
    parser = argparse.ArgumentParser(description="Cloudflare R2 asset sync & episode state manager.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("push-assets", help="Upload local assets/pomodoro_* to R2.")
    sub.add_parser("pull-assets", help="Download assets/pomodoro_* from R2.")

    p_get = sub.add_parser("get-state", help="Print current state JSON from R2.")
    p_get.add_argument("--default-episode", type=int, default=2)
    p_get.add_argument("--default-vocab-start", type=int, default=51)

    p_adv = sub.add_parser("advance-state", help="Increment episode & vocab_start in R2 state.json.")
    p_adv.add_argument("--episodes-done", type=int, default=1)
    p_adv.add_argument("--vocab-step", type=int, default=50)
    p_adv.add_argument("--total-vocab", type=int, default=1324)

    args = parser.parse_args()
    if args.cmd == "push-assets":
        push_assets()
    elif args.cmd == "pull-assets":
        pull_assets()
    elif args.cmd == "get-state":
        st = read_state(args.default_episode, args.default_vocab_start)
        print(json.dumps(st, ensure_ascii=False))
    elif args.cmd == "advance-state":
        st = read_state(default_episode=2, default_vocab_start=51)
        ep = int(st.get("next_episode", 2)) + args.episodes_done
        vstart = int(st.get("next_vocab_start", 51)) + args.episodes_done * args.vocab_step
        if vstart > args.total_vocab:
            vstart = ((vstart - 1) % args.total_vocab) + 1
        st["next_episode"] = ep
        st["next_vocab_start"] = vstart
        st["last_run_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        write_state(st)
        print(f"Advanced R2 state -> {json.dumps(st, ensure_ascii=False)}")


if __name__ == "__main__":
    main()
