"""Deterministic second-by-second timeline, vocab card, break quote, and chapter planner."""

import json
import math
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from src.config import config
from src.longform.metadata import format_chapter_timestamp

THEME_QUOTE_TAGS: Dict[str, Tuple[str, ...]] = {
    "editorial_light": ("morning", "action", "habit", "learning"),
    "midnight_dark": ("night", "focus", "resilience", "learning"),
    "sepia_press": ("exam", "learning", "resilience", "habit"),
}

VOCAB_BANK_CATALOG: Dict[str, Tuple[str, str]] = {
    "teppeki_target": ("pomodoro/vocab_bank.json", "東大・京大・早慶 頻出英単語"),
    "systan": ("pomodoro/vocab_banks/systan.json", "共通テスト・MARCH・国公立 頻出英単語"),
    "passtan_p1": ("pomodoro/vocab_banks/passtan_p1.json", "英検準1級 合格必須英単語"),
    "sokujuku": ("pomodoro/vocab_banks/sokujuku.json", "難関大・共通テスト 頻出英熟語"),
    "complete": ("pomodoro/vocab_banks/complete.json", "東大・医学部・最難関大 英単語"),
}


def resolve_vocab_bank_path(bank_name: Optional[str] = None) -> Tuple[Path, Optional[str]]:
    """Resolve a vocab bank key or file path into (path, default_label)."""
    key = (bank_name or "").strip()
    if not key:
        rel, label = VOCAB_BANK_CATALOG["teppeki_target"]
        return config.input_dir / rel, label
    low = key.lower()
    if low in VOCAB_BANK_CATALOG:
        rel, label = VOCAB_BANK_CATALOG[low]
        return config.input_dir / rel, label
    cand = Path(key)
    if cand.exists():
        return cand, None
    rel, label = VOCAB_BANK_CATALOG["teppeki_target"]
    return config.input_dir / rel, label


@dataclass
class PhaseSegment:
    phase: str  # "intro" | "focus" | "break"
    session_index: int  # 0 for intro, 1-based for focus/break
    total_sessions: int
    start_sec: int
    end_sec: int

    @property
    def duration_sec(self) -> int:
        return max(0, self.end_sec - self.start_sec)


@dataclass
class FocusVocabSlot:
    start_sec: int
    end_sec: int
    no: int
    total_vocab: int
    word: str
    meaning_ja: str
    session_index: int


@dataclass
class BreakQuoteSlot:
    start_sec: int
    end_sec: int
    quote_id: str
    quote: str
    author: str
    translation_ja: str
    vocab_note: str
    session_index: int


@dataclass
class SfxEvent:
    time_sec: float
    kind: str  # "start" | "break_start" | "focus_start" | "complete"
    sfx_path: Path
    volume: float = 0.45


@dataclass
class PomodoroPlan:
    title: str
    subtitle: str
    theme: str
    intro_sec: int
    focus_sec: int
    break_sec: int
    sessions: int
    total_duration_sec: int
    vocab_interval_sec: int
    quotes_per_break: int
    vocab_label: str
    vocab_range: Tuple[int, int]
    total_vocab_bank: int
    episode: Optional[int]
    speak_quotes: bool
    bgm_volume: float
    ambient_volume: float
    binaural: bool = True
    focus_bgm: str = ""
    break_bgm: str = ""
    ambient_sound: str = ""
    preset_name: str = ""
    segments: List[PhaseSegment] = field(default_factory=list)
    focus_cards: List[FocusVocabSlot] = field(default_factory=list)
    break_quotes: List[BreakQuoteSlot] = field(default_factory=list)
    break_reviews: List[FocusVocabSlot] = field(default_factory=list)
    sfx_events: List[SfxEvent] = field(default_factory=list)
    chapters: List[Dict[str, Any]] = field(default_factory=list)

    def segment_at(self, sec: int) -> PhaseSegment:
        clamped = max(0, min(sec, max(0, self.total_duration_sec - 1)))
        for seg in self.segments:
            if seg.start_sec <= clamped < seg.end_sec:
                return seg
        return self.segments[-1]

    def vocab_at(self, sec: int) -> Optional[FocusVocabSlot]:
        for slot in self.focus_cards:
            if slot.start_sec <= sec < slot.end_sec:
                return slot
        return None

    def review_at(self, sec: int) -> Optional[FocusVocabSlot]:
        for slot in self.break_reviews:
            if slot.start_sec <= sec < slot.end_sec:
                return slot
        return None

    def quote_at(self, sec: int) -> Optional[BreakQuoteSlot]:
        for slot in self.break_quotes:
            if slot.start_sec <= sec < slot.end_sec:
                return slot
        return None


def load_vocab_bank(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    target = Path(path) if path else (config.input_dir / "pomodoro" / "vocab_bank.json")
    if not target.exists():
        return []
    raw = json.loads(target.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        return list(raw.get("entries") or [])
    if isinstance(raw, list):
        return raw
    return []


def load_quotes_bank(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    target = Path(path) if path else (config.input_dir / "pomodoro" / "quotes_bank.json")
    if not target.exists():
        return []
    raw = json.loads(target.read_text(encoding="utf-8"))
    return list(raw) if isinstance(raw, list) else []


def load_used_quote_ids(history_path: Optional[Path] = None) -> List[str]:
    """Return ordered list of previously used quote IDs (oldest -> newest)."""
    if not history_path:
        return []
    target = Path(history_path)
    if not target.exists():
        return []
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return [str(x) for x in (data.get("used_ids") or []) if str(x).strip()]
        if isinstance(data, list):
            return [str(x) for x in data if str(x).strip()]
    except Exception:
        return []
    return []


def record_used_quote_ids(
    history_path: Path,
    quote_ids: List[str],
    episode: Optional[int] = None,
    preset: str = "",
) -> None:
    """Persist used quote IDs so future episodes automatically avoid repeating quotes."""
    if not quote_ids:
        return
    target = Path(history_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    existing: Dict[str, Any] = {"used_ids": [], "history": []}
    if target.exists():
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing["used_ids"] = list(loaded.get("used_ids") or [])
                existing["history"] = list(loaded.get("history") or [])
        except Exception:
            pass

    # Move newly used IDs to the tail so least-recently-used ordering is preserved
    ordered = [qid for qid in existing["used_ids"] if qid not in set(quote_ids)]
    seen_new: Set[str] = set()
    for qid in quote_ids:
        if qid and qid not in seen_new:
            seen_new.add(qid)
            ordered.append(qid)
    existing["used_ids"] = ordered
    existing["history"].append({
        "episode": episode,
        "preset": preset,
        "quote_ids": list(dict.fromkeys(quote_ids)),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    })
    target.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")


def select_ordered_quotes(
    quotes_bank: List[Dict[str, Any]],
    theme: str,
    episode: Optional[int],
    sessions: int,
    quotes_per_break: int,
    quote_start: Optional[int] = None,
    used_quote_ids: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Select quotes prioritizing theme-matched unused quotes, with LRU wrap-around."""
    if not quotes_bank:
        return []
    if quote_start is not None:
        quote_offset = (max(1, int(quote_start)) - 1) % len(quotes_bank)
        return quotes_bank[quote_offset:] + quotes_bank[:quote_offset]

    preferred_tags = set(THEME_QUOTE_TAGS.get((theme or "").strip().lower(), ()))

    def _theme_score(item: Dict[str, Any]) -> int:
        tags = {str(t).strip().lower() for t in (item.get("tags") or [])}
        return len(tags & preferred_tags)

    used_list = list(used_quote_ids or [])
    used_set = set(used_list)
    used_rank = {qid: idx for idx, qid in enumerate(used_list)}

    unused_items = [q for q in quotes_bank if str(q.get("id", "")) not in used_set]
    used_items = [q for q in quotes_bank if str(q.get("id", "")) in used_set]

    # Sort unused: theme-matched first (higher overlap first), preserving bank order within ties
    unused_sorted = sorted(unused_items, key=lambda q: (-_theme_score(q),))

    # If no history is tracked (stateless cloud run), use a fixed 12-quote stride per episode
    # so parallel mixed-preset episodes (6, 8, or 12 quotes) never collide across 10 consecutive episodes
    if not used_list and episode and episode > 1 and unused_sorted:
        stride = max(12, sessions * quotes_per_break)
        rot = ((episode - 1) * stride) % len(unused_sorted)
        unused_sorted = unused_sorted[rot:] + unused_sorted[:rot]

    # Fallback tail: least-recently-used first, with theme match as tie-breaker
    used_sorted = sorted(
        used_items,
        key=lambda q: (used_rank.get(str(q.get("id", "")), 0), -_theme_score(q)),
    )
    return unused_sorted + used_sorted


def build_pomodoro_plan(
    spec: Dict[str, Any],
    vocab_bank_path: Optional[Path] = None,
    quotes_bank_path: Optional[Path] = None,
    used_quote_ids: Optional[List[str]] = None,
    quote_history_path: Optional[Path] = None,
) -> PomodoroPlan:
    """Compile a Pomodoro blueprint/preset dict into a complete second-exact PomodoroPlan."""
    intro_sec = max(0, int(spec.get("intro_sec", 15)))
    focus_sec = max(10, int(spec.get("focus_sec", 1500)))
    break_sec = max(10, int(spec.get("break_sec", 300)))
    sessions = max(1, int(spec.get("sessions", 2)))
    vocab_interval_sec = max(5, int(spec.get("vocab_interval_sec", 60)))
    quotes_per_break = max(1, int(spec.get("quotes_per_break", 3)))
    episode = spec.get("episode")
    if episode is not None:
        episode = int(episode)

    resolved_bank_path, bank_default_label = resolve_vocab_bank_path(spec.get("vocab_bank"))
    vocab_bank = load_vocab_bank(vocab_bank_path or resolved_bank_path)
    quotes_bank = load_quotes_bank(quotes_bank_path)

    total_vocab_bank = len(vocab_bank)
    vocab_start_no = max(1, int(spec.get("vocab_start", 1)))

    # Order vocab starting from vocab_start_no (wrapping cleanly if end of bank reached)
    if vocab_bank:
        start_idx = 0
        for idx, item in enumerate(vocab_bank):
            if int(item.get("no", idx + 1)) >= vocab_start_no:
                start_idx = idx
                break
        ordered_vocab = vocab_bank[start_idx:] + vocab_bank[:start_idx]
    else:
        ordered_vocab = []

    # Select quotes by theme tags + persistent unused-quote deduplication (or explicit quote_start)
    effective_used = list(used_quote_ids) if used_quote_ids is not None else load_used_quote_ids(quote_history_path)
    ordered_quotes = select_ordered_quotes(
        quotes_bank=quotes_bank,
        theme=str(spec.get("theme") or "editorial_light"),
        episode=episode,
        sessions=sessions,
        quotes_per_break=quotes_per_break,
        quote_start=spec.get("quote_start"),
        used_quote_ids=effective_used,
    )

    countdown_321 = config.sfx_dir / "countdown_321.mp3"
    countdown_path = countdown_321 if countdown_321.exists() else (config.sfx_dir / "timer_5s.mp3")
    countdown_lead = 3.0 if countdown_321.exists() else 5.0

    segments: List[PhaseSegment] = []
    focus_cards: List[FocusVocabSlot] = []
    break_quotes: List[BreakQuoteSlot] = []
    break_reviews: List[FocusVocabSlot] = []
    sfx_events: List[SfxEvent] = []
    chapters: List[Dict[str, Any]] = []

    cursor = 0
    vocab_cursor = 0
    quote_cursor = 0

    # --- OPTIONAL INTRO / PREP COUNTDOWN ---
    if intro_sec > 0:
        segments.append(
            PhaseSegment(
                phase="intro",
                session_index=0,
                total_sessions=sessions,
                start_sec=0,
                end_sec=intro_sec,
            )
        )
        chapters.append({
            "time_sec": 0,
            "timestamp": "00:00",
            "title": f"Intro: Preparation ({intro_sec}s)",
        })
        if countdown_path.exists() and intro_sec >= int(countdown_lead):
            sfx_events.append(
                SfxEvent(
                    time_sec=float(intro_sec - countdown_lead),
                    kind="countdown",
                    sfx_path=countdown_path,
                    volume=0.72,
                )
            )
        cursor = intro_sec

    for s_idx in range(1, sessions + 1):
        # --- FOCUS PHASE ---
        f_start = cursor
        f_end = cursor + focus_sec
        segments.append(
            PhaseSegment(
                phase="focus",
                session_index=s_idx,
                total_sessions=sessions,
                start_sec=f_start,
                end_sec=f_end,
            )
        )

        f_min_str = f"{focus_sec // 60}min" if focus_sec >= 60 else f"{focus_sec}s"
        chapters.append({
            "time_sec": f_start,
            "timestamp": format_chapter_timestamp(f_start),
            "title": f"Session {s_idx}: Focus ({f_min_str})",
        })

        # Schedule vocab mini-cards inside this focus segment
        if ordered_vocab:
            num_slots = max(1, math.ceil(focus_sec / vocab_interval_sec))
            for k in range(num_slots):
                slot_start = f_start + k * vocab_interval_sec
                slot_end = min(f_end, slot_start + vocab_interval_sec)
                if slot_end <= slot_start:
                    break
                v = ordered_vocab[vocab_cursor % len(ordered_vocab)]
                vocab_cursor += 1
                focus_cards.append(
                    FocusVocabSlot(
                        start_sec=slot_start,
                        end_sec=slot_end,
                        no=int(v.get("no", vocab_cursor)),
                        total_vocab=total_vocab_bank,
                        word=str(v.get("word", "")).replace("～", "~").replace("〜", "~").strip(),
                        meaning_ja=str(v.get("meaning_ja", "")).strip(),
                        session_index=s_idx,
                    )
                )

        if countdown_path.exists() and focus_sec >= 10:
            sfx_events.append(
                SfxEvent(
                    time_sec=float(f_end - countdown_lead),
                    kind="countdown",
                    sfx_path=countdown_path,
                    volume=0.72,
                )
            )

        cursor = f_end

        # --- BREAK PHASE ---
        b_start = cursor
        b_end = cursor + break_sec
        segments.append(
            PhaseSegment(
                phase="break",
                session_index=s_idx,
                total_sessions=sessions,
                start_sec=b_start,
                end_sec=b_end,
            )
        )

        b_min_str = f"{break_sec // 60}min" if break_sec >= 60 else f"{break_sec}s"
        chapters.append({
            "time_sec": b_start,
            "timestamp": format_chapter_timestamp(b_start),
            "title": f"Break {s_idx}: English Quotes ({b_min_str})",
        })

        # Reserve last 18s of Break (when break_sec >= 30) for a 3-word Flash Review from the preceding Focus session
        session_vocab = [fc for fc in focus_cards if fc.session_index == s_idx]
        review_dur = 18 if (break_sec >= 30 and len(session_vocab) >= 1) else 0
        quotes_window_sec = max(10, break_sec - review_dur)

        if ordered_quotes:
            q_count = min(quotes_per_break, max(1, quotes_window_sec // 6))
            per_q = quotes_window_sec / q_count
            for k in range(q_count):
                q_start = b_start + int(round(k * per_q))
                q_end = (b_start + quotes_window_sec) if k == q_count - 1 else b_start + int(round((k + 1) * per_q))
                if q_end <= q_start:
                    continue
                q = ordered_quotes[quote_cursor % len(ordered_quotes)]
                quote_cursor += 1
                break_quotes.append(
                    BreakQuoteSlot(
                        start_sec=q_start,
                        end_sec=q_end,
                        quote_id=str(q.get("id", f"q{quote_cursor:03d}")),
                        quote=str(q.get("quote", "")).strip(),
                        author=str(q.get("author", "")).strip(),
                        translation_ja=str(q.get("translation_ja", "")).strip(),
                        vocab_note=str(q.get("vocab_note", "")).strip(),
                        session_index=s_idx,
                    )
                )

        if review_dur > 0 and session_vocab:
            # Pick up to 3 evenly spaced words from this Focus session (6s each = 18s)
            picks = [session_vocab[int(i * len(session_vocab) / 3) % len(session_vocab)] for i in range(3)]
            rev_start_base = b_end - review_dur
            for r_idx, pv in enumerate(picks):
                break_reviews.append(
                    FocusVocabSlot(
                        start_sec=rev_start_base + r_idx * 6,
                        end_sec=rev_start_base + (r_idx + 1) * 6,
                        no=pv.no,
                        total_vocab=pv.total_vocab,
                        word=pv.word,
                        meaning_ja=pv.meaning_ja,
                        session_index=s_idx,
                    )
                )

        if countdown_path.exists() and break_sec >= 10:
            sfx_events.append(
                SfxEvent(
                    time_sec=float(b_end - countdown_lead),
                    kind="countdown",
                    sfx_path=countdown_path,
                    volume=0.72,
                )
            )

        cursor = b_end

    if chapters and chapters[0]["timestamp"] != "00:00":
        chapters[0]["time_sec"] = 0
        chapters[0]["timestamp"] = "00:00"

    if focus_cards:
        vocab_range = (focus_cards[0].no, focus_cards[-1].no)
    else:
        vocab_range = (0, 0)

    return PomodoroPlan(
        title=str(spec.get("title") or "英語勉強用ポモドーロBGM").strip(),
        subtitle=str(spec.get("subtitle") or "ながら暗記＆休憩に英語の格言").strip(),
        theme=str(spec.get("theme") or "editorial_light").strip(),
        intro_sec=intro_sec,
        focus_sec=focus_sec,
        break_sec=break_sec,
        sessions=sessions,
        total_duration_sec=cursor,
        vocab_interval_sec=vocab_interval_sec,
        quotes_per_break=quotes_per_break,
        vocab_label=str(
            spec.get("vocab_label")
            if (spec.get("vocab_label") and not spec.get("_vocab_bank_overridden"))
            else (bank_default_label or spec.get("vocab_label") or "東大・京大・早慶 頻出英単語")
        ).strip(),
        vocab_range=vocab_range,
        total_vocab_bank=total_vocab_bank,
        episode=episode,
        speak_quotes=bool(spec.get("speak_quotes", False)),
        bgm_volume=float(spec.get("bgm_volume", 0.34)),
        ambient_volume=float(spec.get("ambient_volume", 0.08)),
        binaural=bool(spec.get("binaural", True)),
        focus_bgm=str(spec.get("focus_bgm") or "").strip(),
        break_bgm=str(spec.get("break_bgm") or "").strip(),
        ambient_sound=str(spec.get("ambient_sound") or "").strip(),
        preset_name=str(spec.get("_preset_name") or "").strip(),
        segments=segments,
        focus_cards=focus_cards,
        break_quotes=break_quotes,
        break_reviews=break_reviews,
        sfx_events=sfx_events,
        chapters=chapters,
    )
