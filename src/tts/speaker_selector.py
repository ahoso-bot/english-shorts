"""Per-video VOICEVOX character selector for vocal variety & automatic license crediting."""

import hashlib
import random
from typing import Any, Dict, List, Optional

from src.config import config

DEFAULT_SPEAKERS: List[Dict[str, Any]] = [
    {
        "id": 13,
        "name": "青山龍星（ノーマル）",
        "credit": "VOICEVOX:青山龍星",
        "speed": 1.26,
        "pitch": 0.0,
        "intonation": 1.05,
        "volume": 1.05,
    },
    {
        "id": 11,
        "name": "玄野武宏（ノーマル）",
        "credit": "VOICEVOX:玄野武宏",
        "speed": 1.22,
        "pitch": 0.0,
        "intonation": 1.05,
        "volume": 1.05,
    },
    {
        "id": 21,
        "name": "剣崎雌雄（ノーマル）",
        "credit": "VOICEVOX:剣崎雌雄",
        "speed": 1.22,
        "pitch": 0.0,
        "intonation": 1.02,
        "volume": 1.05,
    },
    {
        "id": 2,
        "name": "四国めたん（ノーマル）",
        "credit": "VOICEVOX:四国めたん",
        "speed": 1.20,
        "pitch": 0.0,
        "intonation": 1.05,
        "volume": 1.05,
    },
    {
        "id": 8,
        "name": "春日部つむぎ（ノーマル）",
        "credit": "VOICEVOX:春日部つむぎ",
        "speed": 1.20,
        "pitch": 0.0,
        "intonation": 1.05,
        "volume": 1.05,
    },
]


class SpeakerSelector:
    """Selects a VOICEVOX speaker profile per video (rotate / hash / random / fixed)."""

    def __init__(self, speakers: Optional[List[Dict[str, Any]]] = None):
        cfg_speakers = config.tts.get("voicevox_speakers")
        self.speakers: List[Dict[str, Any]] = list(speakers or cfg_speakers or DEFAULT_SPEAKERS)
        self._last_speaker_id: Optional[int] = None
        self._rotation_index: int = 0

    def get_by_id(self, speaker_id: int) -> Optional[Dict[str, Any]]:
        for sp in self.speakers:
            if int(sp["id"]) == int(speaker_id):
                return dict(sp)
        return None

    def select(
        self,
        sentence: str = "",
        override_id: Optional[int] = None,
        mode: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Select a VOICEVOX speaker profile for the current video."""
        # 1. Explicit blueprint override
        if override_id is not None:
            found = self.get_by_id(int(override_id))
            if found:
                self._last_speaker_id = int(found["id"])
                return found
            # Unknown custom speaker ID: still honor it gracefully
            self._last_speaker_id = int(override_id)
            return {
                "id": int(override_id),
                "name": f"VOICEVOX Speaker {override_id}",
                "credit": f"VOICEVOX (speaker:{override_id})",
                "speed": config.tts.get("voicevox_speed", 1.24),
                "pitch": config.tts.get("voicevox_pitch", 0.0),
                "intonation": config.tts.get("voicevox_intonation", 1.05),
                "volume": config.tts.get("voicevox_volume", 1.05),
            }

        resolved_mode = (mode or config.tts.get("voicevox_speaker_mode") or "rotate").strip().lower()

        if resolved_mode == "fixed" or len(self.speakers) == 1:
            fixed_id = int(config.tts.get("voicevox_speaker_id", 13))
            chosen = self.get_by_id(fixed_id) or dict(self.speakers[0])
        elif resolved_mode == "hash":
            digest = int(hashlib.md5(f"speaker::{sentence.strip().lower()}".encode("utf-8")).hexdigest(), 16)
            chosen = dict(self.speakers[digest % len(self.speakers)])
            if len(self.speakers) > 1 and int(chosen["id"]) == self._last_speaker_id:
                chosen = dict(self.speakers[(digest + 1) % len(self.speakers)])
        elif resolved_mode == "random":
            pool = [s for s in self.speakers if int(s["id"]) != self._last_speaker_id] or self.speakers
            chosen = dict(random.choice(pool))
        else:
            # Default: "rotate" — starts at sentence-derived offset, never repeats back-to-back
            if self._last_speaker_id is None and sentence.strip():
                digest = int(hashlib.md5(f"speaker::{sentence.strip().lower()}".encode("utf-8")).hexdigest(), 16)
                self._rotation_index = digest % len(self.speakers)
            chosen = dict(self.speakers[self._rotation_index % len(self.speakers)])
            if len(self.speakers) > 1 and int(chosen["id"]) == self._last_speaker_id:
                self._rotation_index += 1
                chosen = dict(self.speakers[self._rotation_index % len(self.speakers)])
            self._rotation_index += 1

        self._last_speaker_id = int(chosen["id"])
        return chosen
