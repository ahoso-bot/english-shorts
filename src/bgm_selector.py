"""Per-video BGM selector supporting rotation, deterministic hashing, and blueprint overrides."""

import hashlib
import random
from pathlib import Path
from typing import List, Optional

from src.config import config

SUPPORTED_AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".ogg", ".flac"}


def get_bgm_volume(bgm_path: Optional[Path], base_volume: Optional[float] = None) -> float:
    """Resolve effective BGM volume applying per-track multipliers from config/settings.json."""
    base_vol = float(base_volume if base_volume is not None else config.audio.get("bgm_volume", 0.08))
    if not bgm_path:
        return base_vol
    track_name = Path(bgm_path).name.lower()
    multipliers = config.audio.get("bgm_track_volume_multipliers") or {}
    for key, mult in multipliers.items():
        key_low = str(key).strip().lower()
        if key_low and (track_name == key_low or key_low in track_name):
            return round(base_vol * float(mult), 4)
    return base_vol


class BGMSelector:
    """Selects a BGM track per video so consecutive videos automatically vary their music."""

    def __init__(self, bgm_dir: Optional[Path] = None):
        self.bgm_dir = Path(bgm_dir) if bgm_dir else config.bgm_dir
        self._last_selected: Optional[str] = None
        self._rotation_index: int = 0

    def list_tracks(self) -> List[Path]:
        """Return sorted list of available BGM audio files in bgm_dir."""
        if not self.bgm_dir.exists():
            return []
        tracks = [
            p for p in self.bgm_dir.iterdir()
            if p.is_file() and p.suffix.lower() in SUPPORTED_AUDIO_EXTS
        ]
        return sorted(tracks, key=lambda p: p.name.lower())

    def select(
        self,
        sentence: str = "",
        override_name: Optional[str] = None,
        mode: Optional[str] = None,
        fallback_file: Optional[str] = None,
    ) -> Optional[Path]:
        """Select a BGM track path for a video.

        Priority:
        1. Explicit blueprint override (`override_name`) if file exists.
        2. `mode` ("rotate" | "hash" | "random" | "fixed"), defaulting to config.audio["bgm_mode"].
           - "rotate": cycles through all tracks across videos in a session, starting at a
             sentence-derived offset on the first video and never repeating the previous track.
           - "hash": deterministic md5(sentence) selection across all tracks.
           - "random": random selection avoiding the immediately preceding track.
           - "fixed": uses `fallback_file` (or config.audio["bgm_file"]).
        """
        if not config.audio.get("bgm_enabled", True):
            return None

        # 1. Blueprint-level explicit override
        if override_name:
            candidate = self.bgm_dir / override_name
            if candidate.exists():
                self._last_selected = candidate.name
                return candidate

        tracks = self.list_tracks()
        if not tracks:
            return None

        resolved_mode = (mode or config.audio.get("bgm_mode") or "rotate").strip().lower()
        fixed_name = fallback_file or config.audio.get("bgm_file")

        if resolved_mode == "fixed":
            if fixed_name:
                candidate = self.bgm_dir / fixed_name
                if candidate.exists():
                    self._last_selected = candidate.name
                    return candidate
            chosen = tracks[0]
        elif resolved_mode == "hash":
            digest = int(hashlib.md5(sentence.strip().lower().encode("utf-8")).hexdigest(), 16)
            chosen = tracks[digest % len(tracks)]
            # Avoid immediate back-to-back repeat within the same batch if multiple tracks exist
            if len(tracks) > 1 and chosen.name == self._last_selected:
                chosen = tracks[(digest + 1) % len(tracks)]
        elif resolved_mode == "random":
            pool = [t for t in tracks if t.name != self._last_selected] or tracks
            chosen = random.choice(pool)
        else:
            # Default: "rotate" — starts at deterministic sentence offset, then steps cleanly each video
            if self._last_selected is None and sentence.strip():
                digest = int(hashlib.md5(sentence.strip().lower().encode("utf-8")).hexdigest(), 16)
                self._rotation_index = digest % len(tracks)
            chosen = tracks[self._rotation_index % len(tracks)]
            if len(tracks) > 1 and chosen.name == self._last_selected:
                self._rotation_index += 1
                chosen = tracks[self._rotation_index % len(tracks)]
            self._rotation_index += 1

        self._last_selected = chosen.name
        return chosen
