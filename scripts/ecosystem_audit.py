"""Ecosystem Health Audit CLI for English Shorts Factory (0 LLM cost, offline).

Inspects rendered inventory, scheduled YouTube runway, content mix balance,
title uniqueness, video durations, and template stock.

Usage:
    python scripts/ecosystem_audit.py
    python scripts/ecosystem_audit.py --save
"""

import argparse
import csv
import datetime
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.config import config
from src.hook_templates import load_hook_registry
from src.title_engine import load_title_registry

SUMMARY_CSV = config.output_dir / "batch_summary.csv"
MANIFEST_PATH = config.output_dir / "manifest.json"
UPLOAD_MANIFEST = config.output_dir / "uploaded_manifest.json"
AUDIT_MD = config.output_dir / "ecosystem_audit.md"

OPTIMAL_MAX_SEC = 38.0
RECOMMENDED_RUNWAY_DAYS = 14


def load_json(path: Path) -> Dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def load_csv(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def build_audit_report() -> str:
    jst = datetime.timezone(datetime.timedelta(hours=9))
    now_jst = datetime.datetime.now(jst)

    uploaded = load_json(UPLOAD_MANIFEST)
    manifest = load_json(MANIFEST_PATH)
    summary_rows = load_csv(SUMMARY_CSV)
    title_reg = load_title_registry()
    hook_reg = load_hook_registry()

    # 1. Upload Runway
    future_slots: List[datetime.datetime] = []
    all_slots: List[datetime.datetime] = []
    for entry in uploaded.values():
        p_str = entry.get("publish_at", "")
        if p_str:
            try:
                dt = datetime.datetime.fromisoformat(p_str)
                all_slots.append(dt)
                if dt > now_jst:
                    future_slots.append(dt)
            except ValueError:
                pass

    latest_slot = max(all_slots) if all_slots else None
    runway_days = (latest_slot - now_jst).days if latest_slot and latest_slot > now_jst else 0
    next_open_date = (
        (latest_slot + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
        if latest_slot and latest_slot > now_jst
        else (now_jst + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    )

    # 2. Pending unuploaded videos
    pending_rows = [
        r for r in summary_rows
        if r.get("fingerprint") and r["fingerprint"] not in uploaded and Path(r.get("video_path", "")).exists()
    ]

    # 3. Content mix & durations
    levels = Counter(r.get("level", "unknown") for r in summary_rows)
    formats = Counter(r.get("question_format", "unknown") for r in summary_rows)
    durations = []
    over_target = []
    for r in summary_rows:
        try:
            d = float(r.get("duration_sec", 0))
            if d > 0:
                durations.append(d)
                if d > OPTIMAL_MAX_SEC:
                    over_target.append((d, r.get("sentence", "")[:45]))
        except ValueError:
            pass

    avg_dur = sum(durations) / len(durations) if durations else 0.0

    # 4. Title uniqueness & length
    title_counts = Counter(r.get("youtube_title", "").strip() for r in summary_rows if r.get("youtube_title"))
    dup_titles = {t: c for t, c in title_counts.items() if c > 1}
    long_titles = [r.get("youtube_title", "") for r in summary_rows if len(r.get("youtube_title", "")) > 98]

    # 5. Template stock counts
    title_tpl_total = sum(len(v) for v in title_reg.get("templates", {}).values())
    hook_tpl_total = sum(len(v) for v in hook_reg.get("templates", {}).values())

    # 6. Actionable Alerts
    alerts: List[str] = []
    if runway_days < RECOMMENDED_RUNWAY_DAYS:
        alerts.append(
            f"[RUNWAY] Scheduled runway is {runway_days} day(s) (< {RECOMMENDED_RUNWAY_DAYS} days target). "
            f"Next open publish date: {next_open_date} (19:00 JST)."
        )
    if dup_titles:
        alerts.append(
            f"[TITLES] Found {len(dup_titles)} duplicate title(s) in batch_summary.csv. "
            "Run `python scripts/refresh_metadata.py` to upgrade pending titles without re-rendering."
        )
    if len(summary_rows) >= 5:
        top_fmt, top_cnt = formats.most_common(1)[0]
        if top_cnt / len(summary_rows) > 0.65:
            alerts.append(
                f"[MIX] Content mix skewed: '{top_fmt}' is {top_cnt}/{len(summary_rows)} "
                f"({top_cnt * 100 // len(summary_rows)}%). Mix in syntax_complex / idiom_trap for brand differentiation."
            )
    if over_target:
        alerts.append(
            f"[PACING] {len(over_target)} video(s) exceed {OPTIMAL_MAX_SEC:.0f}s (avg {avg_dur:.1f}s). "
            "Keep explanation narrations concise (25-38 JP chars) to boost 100%+ rewatch rate."
        )
    if not alerts:
        alerts.append("[OK] All ecosystem health checks passed!")

    lines = [
        f"# English Shorts Ecosystem Audit ({now_jst.strftime('%Y-%m-%d %H:%M JST')})",
        "",
        "## 1. Pipeline & Runway Status",
        f"- **Uploaded / Scheduled Videos**: {len(uploaded)} (Upcoming: {len(future_slots)})",
        f"- **Latest Scheduled Slot**: {latest_slot.strftime('%Y-%m-%d %H:%M JST') if latest_slot else 'None'}",
        f"- **Scheduled Runway**: **{runway_days} day(s)** (Target: >= {RECOMMENDED_RUNWAY_DAYS} days)",
        f"- **Next Open Publish Date**: `{next_open_date}`",
        f"- **Rendered in Manifest**: {len(manifest)} | **In batch_summary.csv**: {len(summary_rows)} | **Ready to Upload (Pending)**: {len(pending_rows)}",
        f"- **Creative Stock**: {title_tpl_total} Title Templates ({len(title_reg.get('angles', {}))} angles) / {hook_tpl_total} Hook Templates",
        "",
        "## 2. Content Mix & Pacing",
        f"- **By Level**: {dict(levels)}",
        f"- **By Format**: {dict(formats)}",
        f"- **Duration**: avg `{avg_dur:.1f}s` (min `{min(durations) if durations else 0:.1f}s`, max `{max(durations) if durations else 0:.1f}s`, >{OPTIMAL_MAX_SEC:.0f}s: {len(over_target)})",
        f"- **Duplicate Titles**: {len(dup_titles)} | **Over-length Titles (>98 chars)**: {len(long_titles)}",
        "",
        "## 3. Recommended Actions",
    ]
    for a in alerts:
        lines.append(f"- {a}")

    if pending_rows:
        lines.append("")
        lines.append(f"## 4. Pending Unuploaded Videos ({len(pending_rows)})")
        for r in pending_rows:
            lines.append(f"- `{r['fingerprint']}` [{r['level']}/{r['question_format']}] {r['youtube_title']}")

    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Audit English Shorts production & publishing ecosystem.")
    parser.add_argument("--save", action="store_true", help="Also write report to output/ecosystem_audit.md.")
    args = parser.parse_args()

    report = build_audit_report()
    print(report)
    if args.save:
        AUDIT_MD.write_text(report, encoding="utf-8")
        print(f"Saved audit report to: {AUDIT_MD}")


if __name__ == "__main__":
    main()
