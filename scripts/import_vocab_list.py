"""Multi-source vocabulary & idiom bank importer for the Pomodoro BGM Factory.

Supported banks (from ukaru-eigo.com):
  - teppeki_target : 鉄壁×ターゲット重複語 (1,324 words) -> input/pomodoro/vocab_bank.json
  - systan         : システム英単語 (2,027 words)        -> input/pomodoro/vocab_banks/systan.json
  - passtan_p1     : 英検準1級 でる順パス単 (1,900 words) -> input/pomodoro/vocab_banks/passtan_p1.json
  - sokujuku       : 速読英熟語 (1,084 idioms)           -> input/pomodoro/vocab_banks/sokujuku.json
  - complete       : 難関大コンプリート英単語 (5,368 words)-> input/pomodoro/vocab_banks/complete.json

Usage:
    python scripts/import_vocab_list.py --bank all
    python scripts/import_vocab_list.py --bank systan
"""

import argparse
import html
import json
import re
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
POMO_INPUT_DIR = ROOT_DIR / "input" / "pomodoro"
BANKS_DIR = POMO_INPUT_DIR / "vocab_banks"

BANK_SOURCES: Dict[str, Dict[str, Any]] = {
    "teppeki_target": {
        "label": "東大・京大・早慶 頻出英単語",
        "kind": "tablepress",
        "url": "https://ukaru-eigo.com/teppeki-target-dup-list/",
        "table_id": "tablepress-59",
        "cols": (0, 1, 2),  # (no_col, word_col, meaning_col)
        "output": POMO_INPUT_DIR / "vocab_bank.json",
    },
    "systan": {
        "label": "共通テスト・MARCH・国公立 頻出英単語",
        "kind": "tablepress",
        "url": "https://ukaru-eigo.com/systan-word-list/",
        "table_id": "tablepress-34",
        "cols": (1, 2, 3),
        "output": BANKS_DIR / "systan.json",
    },
    "passtan_p1": {
        "label": "英検準1級 合格必須英単語",
        "kind": "tablepress",
        "url": "https://ukaru-eigo.com/passtan-p1-word-list/",
        "table_id": "tablepress-50",
        "cols": (0, 1, 2),
        "output": BANKS_DIR / "passtan_p1.json",
    },
    "sokujuku": {
        "label": "難関大・共通テスト 頻出英熟語",
        "kind": "tablepress",
        "url": "https://ukaru-eigo.com/sokujuku-list/",
        "table_id": "tablepress-54",
        "cols": (0, 3, 4),
        "output": BANKS_DIR / "sokujuku.json",
    },
    "complete": {
        "label": "東大・医学部・最難関大 英単語",
        "kind": "tp58_json",
        "url": "https://ukaru-eigo.com/complete-word-list/",
        "json_url": "https://ukaru-eigo.com/wp-json/tp58-light/v1/data",
        "cols": (0, 1, 2),
        "output": BANKS_DIR / "complete.json",
    },
}


class TablePressParser(HTMLParser):
    """Lightweight stdlib HTML parser for TablePress tables."""

    def __init__(self, target_table_id: str = "tablepress-59"):
        super().__init__()
        self.target_table_id = target_table_id
        self._in_target_table = False
        self._table_depth = 0
        self._in_row = False
        self._in_cell = False
        self._current_row: List[str] = []
        self._current_cell_parts: List[str] = []
        self.rows: List[List[str]] = []

    def handle_starttag(self, tag: str, attrs):
        attr_map = dict(attrs)
        if tag == "table":
            if attr_map.get("id") == self.target_table_id:
                self._in_target_table = True
                self._table_depth = 1
            elif self._in_target_table:
                self._table_depth += 1
        elif self._in_target_table:
            if tag == "tr":
                self._in_row = True
                self._current_row = []
            elif tag in ("td", "th") and self._in_row:
                self._in_cell = True
                self._current_cell_parts = []
            elif tag == "br" and self._in_cell:
                self._current_cell_parts.append(" ")

    def handle_endtag(self, tag: str):
        if tag == "table" and self._in_target_table:
            self._table_depth -= 1
            if self._table_depth <= 0:
                self._in_target_table = False
        elif self._in_target_table:
            if tag in ("td", "th") and self._in_cell:
                raw = "".join(self._current_cell_parts)
                cleaned = re.sub(r"\s+", " ", html.unescape(raw)).strip()
                self._current_row.append(cleaned)
                self._in_cell = False
            elif tag == "tr" and self._in_row:
                if self._current_row:
                    self.rows.append(self._current_row)
                self._in_row = False

    def handle_data(self, data: str):
        if self._in_cell:
            self._current_cell_parts.append(data)


def _fetch_text(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PomodoroVocabImporter/2.0"
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.read().decode(charset, errors="replace")


def _clean_cell(val: Any) -> str:
    return re.sub(r"\s+", " ", html.unescape(str(val or ""))).strip()


def fetch_bank_entries(spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    no_col, word_col, meaning_col = spec["cols"]
    max_col = max(no_col, word_col, meaning_col)

    if spec["kind"] == "tp58_json":
        payload = json.loads(_fetch_text(spec["json_url"]))
        raw_rows = payload.get("rows") or []
    else:
        page_html = _fetch_text(spec["url"])
        parser = TablePressParser(target_table_id=spec["table_id"])
        parser.feed(page_html)
        raw_rows = parser.rows

    entries: List[Dict[str, Any]] = []
    for row in raw_rows:
        if len(row) <= max_col:
            continue
        no_str = _clean_cell(row[no_col])
        word = _clean_cell(row[word_col])
        meaning = _clean_cell(row[meaning_col])
        if not no_str.isdigit() or not word:
            continue
        entries.append({
            "no": int(no_str),
            "word": word,
            "meaning_ja": meaning,
        })

    entries.sort(key=lambda x: int(x["no"]))
    return entries


def import_bank(bank_key: str) -> Path:
    spec = BANK_SOURCES[bank_key]
    print(f"Fetching [{bank_key}] ({spec['label']}) from {spec['url']} ...")
    entries = fetch_bank_entries(spec)
    if not entries:
        raise RuntimeError(f"No entries parsed for bank '{bank_key}'")

    out_path = Path(spec["output"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "bank": bank_key,
        "label": spec["label"],
        "source_url": spec["url"],
        "count": len(entries),
        "entries": entries,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  Saved {len(entries)} entries -> {out_path}")
    print(f"  First: {entries[0]} | Last: {entries[-1]}")
    return out_path


def main():
    ap = argparse.ArgumentParser(description="Import Pomodoro vocabulary/idiom banks from ukaru-eigo.com.")
    ap.add_argument(
        "--bank",
        type=str,
        default="all",
        help="Bank key to import: all | teppeki_target | systan | passtan_p1 | sokujuku | complete",
    )
    args = ap.parse_args()

    keys = list(BANK_SOURCES.keys()) if args.bank == "all" else [args.bank]
    for k in keys:
        if k not in BANK_SOURCES:
            print(f"Unknown bank '{k}'. Choose from: {', '.join(BANK_SOURCES.keys())}", file=sys.stderr)
            sys.exit(1)
        import_bank(k)


if __name__ == "__main__":
    main()
