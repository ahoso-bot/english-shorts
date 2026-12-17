"""Automated quality inspection for rendered YouTube Shorts MP4 files."""

import json
import logging
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import config

logger = logging.getLogger(__name__)


@dataclass
class ValidationResult:
    """Detailed result of video quality inspection."""
    is_valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def log_summary(self):
        if self.is_valid:
            logger.info("Video Validation PASSED: %s", self.metadata)
        else:
            logger.error("Video Validation FAILED: %s", self.errors)


class VideoValidator:
    """Validates MP4 specifications against YouTube Shorts quality guidelines."""

    def __init__(self):
        self.ffprobe_bin = config.ffprobe_path
        self.ffmpeg_bin = config.ffmpeg_path
        val_cfg = config.validation
        self.min_duration = val_cfg.get("allowed_min_duration", 20.0)
        self.max_duration = val_cfg.get("allowed_max_duration", 60.0)

    def validate(self, video_path: Path) -> ValidationResult:
        """Execute comprehensive validation on target MP4."""
        video_path = Path(video_path)
        errors = []
        warnings = []
        metadata = {}

        # 1. Existence and size
        if not video_path.exists():
            return ValidationResult(is_valid=False, errors=[f"File not found: {video_path}"])

        file_size = video_path.stat().st_size
        metadata["file_size_bytes"] = file_size
        if file_size < 100_000:
            errors.append(f"File size too small ({file_size} bytes). Likely corrupt.")

        # 2. FFprobe stream inspection
        try:
            probe_data = self._probe_file(video_path)
        except Exception as e:
            return ValidationResult(is_valid=False, errors=[f"FFprobe execution failed: {e}"])

        streams = probe_data.get("streams", [])
        format_info = probe_data.get("format", {})

        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

        if not video_stream:
            errors.append("No video stream found in container.")
        if not audio_stream:
            errors.append("No audio stream found in container.")

        # 3. Video resolution check (1080x1920)
        if video_stream:
            width = int(video_stream.get("width", 0))
            height = int(video_stream.get("height", 0))
            metadata["width"] = width
            metadata["height"] = height
            metadata["video_codec"] = video_stream.get("codec_name")

            if width != 1080 or height != 1920:
                errors.append(f"Resolution mismatch: expected 1080x1920, found {width}x{height}.")

            # 4. Frame rate check (30 fps)
            fps_str = video_stream.get("r_frame_rate", "0/0")
            fps = self._parse_fraction(fps_str)
            metadata["fps"] = fps
            if not (29.5 <= fps <= 30.5):
                errors.append(f"Frame rate mismatch: expected 30fps, found {fps:.2f}fps ({fps_str}).")

        # 5. Audio track verification
        if audio_stream:
            metadata["audio_codec"] = audio_stream.get("codec_name")
            metadata["sample_rate"] = audio_stream.get("sample_rate")
            metadata["channels"] = audio_stream.get("channels")

        # 6. Duration checks
        container_duration = float(format_info.get("duration", 0.0))
        metadata["duration"] = container_duration

        if container_duration < self.min_duration:
            errors.append(f"Video duration ({container_duration:.1f}s) is below minimum allowed ({self.min_duration}s).")
        elif container_duration > self.max_duration:
            errors.append(f"Video duration ({container_duration:.1f}s) exceeds maximum allowed ({self.max_duration}s).")

        # Audio vs Container duration sync check
        if audio_stream and "duration" in audio_stream:
            audio_dur = float(audio_stream["duration"])
            if abs(container_duration - audio_dur) > 1.0:
                warnings.append(f"Audio/Video duration discrepancy: video={container_duration:.2f}s, audio={audio_dur:.2f}s")

        # 7. Black screen check
        try:
            is_all_black = self._check_black_screen(video_path, container_duration)
            if is_all_black:
                errors.append("Video screen appears to be completely black.")
        except Exception as e:
            warnings.append(f"Black screen detection skipped: {e}")

        is_valid = len(errors) == 0
        result = ValidationResult(is_valid=is_valid, errors=errors, warnings=warnings, metadata=metadata)
        result.log_summary()
        return result

    def _probe_file(self, path: Path) -> Dict[str, Any]:
        """Run ffprobe on file and return parsed JSON."""
        cmd = [
            self.ffprobe_bin,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True, encoding="utf-8")
        return json.loads(res.stdout)

    def _check_black_screen(self, path: Path, duration: float) -> bool:
        """Detect if video is completely black using blackdetect filter."""
        # Probe first 5 seconds or full duration
        probe_dur = min(duration, 5.0)
        cmd = [
            self.ffmpeg_bin,
            "-t",
            str(probe_dur),
            "-i",
            str(path),
            "-vf",
            "blackdetect=d=2.0:pix_th=0.10",
            "-f",
            "null",
            "-",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        # Check stderr for black_start: 0 and black_end matching probe_dur
        if "black_start:0" in res.stderr and f"black_duration:{probe_dur}" in res.stderr:
            return True
        return False

    @staticmethod
    def _parse_fraction(frac_str: str) -> float:
        try:
            if "/" in frac_str:
                num, den = frac_str.split("/")
                return float(num) / float(den) if float(den) != 0 else 0.0
            return float(frac_str)
        except Exception:
            return 0.0
