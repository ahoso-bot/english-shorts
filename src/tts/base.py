"""Base abstract class for TTS engines and audio measurement."""

import abc
import json
import logging
import subprocess
from pathlib import Path
from typing import Optional

from src.config import config

logger = logging.getLogger(__name__)


class TTSError(Exception):
    """Raised when TTS generation fails."""
    pass


class BaseTTS(abc.ABC):
    """Abstract base class for all TTS generators."""

    def __init__(self, voice: str, rate: str = "+0%", volume: str = "+0%", pitch: str = "+0Hz"):
        self.voice = voice
        self.rate = rate
        self.volume = volume
        self.pitch = pitch

    @abc.abstractmethod
    def generate(self, text: str, output_path: Path) -> Path:
        """Generate speech audio file synchronously."""
        pass

    @staticmethod
    def get_duration(audio_path: Path) -> float:
        """Get audio duration in seconds using ffprobe."""
        if not audio_path.exists():
            raise FileNotFoundError(f"Audio file not found: {audio_path}")

        ffprobe_bin = config.ffprobe_path
        cmd = [
            ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(audio_path),
        ]
        try:
            res = subprocess.run(
                cmd, capture_output=True, text=True, check=True, encoding="utf-8"
            )
            data = json.loads(res.stdout)
            duration = float(data["format"]["duration"])
            return duration
        except Exception as e:
            logger.error("Failed to get audio duration for %s: %s", audio_path, e)
            raise TTSError(f"Could not probe audio duration: {e}")
