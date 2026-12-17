"""End-to-end 16:9 English Study Pomodoro Video Production Pipeline."""

import json
import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

from src.config import config
from src.pomodoro.audio_builder import PomodoroAudioBuilder
from src.pomodoro.metadata import PomodoroMetadataGenerator
from src.pomodoro.planner import PomodoroPlan, build_pomodoro_plan, record_used_quote_ids
from src.pomodoro.renderer import PomodoroVideoRenderer
from src.pomodoro.themes import resolve_phase_backgrounds
from src.pomodoro.thumbnail import PomodoroThumbnailGenerator

logger = logging.getLogger(__name__)


@dataclass
class PomodoroProductionResult:
    plan: PomodoroPlan
    video_path: Path
    thumbnail_path: Path
    metadata_txt: Path
    metadata_json: Path
    metadata: Dict[str, Any]
    validation: Dict[str, Any]


def validate_pomodoro_mp4(mp4_path: Path, expected_duration: int) -> Dict[str, Any]:
    """Validate rendered Pomodoro MP4 via ffprobe."""
    cmd = [
        config.ffprobe_path,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(mp4_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    probe = json.loads(res.stdout)
    streams = probe.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    duration = float(probe.get("format", {}).get("duration", 0.0))

    issues = []
    if not v_stream:
        issues.append("Missing video stream")
    else:
        if int(v_stream.get("width", 0)) != 1920 or int(v_stream.get("height", 0)) != 1080:
            issues.append(f"Unexpected resolution: {v_stream.get('width')}x{v_stream.get('height')}")
    if not a_stream:
        issues.append("Missing audio stream")
    if abs(duration - expected_duration) > 3.0:
        issues.append(f"Duration mismatch: got {duration:.1f}s vs expected {expected_duration}s")

    return {
        "passed": len(issues) == 0,
        "duration_sec": round(duration, 2),
        "width": int(v_stream.get("width", 0)) if v_stream else 0,
        "height": int(v_stream.get("height", 0)) if v_stream else 0,
        "video_codec": v_stream.get("codec_name", "") if v_stream else "",
        "audio_codec": a_stream.get("codec_name", "") if a_stream else "",
        "size_mb": round(mp4_path.stat().st_size / (1024 * 1024), 2) if mp4_path.exists() else 0.0,
        "issues": issues,
    }


class PomodoroProductionPipeline:
    """Orchestrates planning, audio building, video rendering, thumbnail, metadata, and validation."""

    def __init__(
        self,
        output_dir: Optional[Path] = None,
        workers: Optional[int] = None,
        output_fps: int = 24,
        quote_history_path: Optional[Path] = None,
    ):
        self.output_dir = Path(output_dir) if output_dir else (config.output_dir / "pomodoro")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.quote_history_path = (
            Path(quote_history_path) if quote_history_path else (self.output_dir / "used_quotes.json")
        )
        self.audio_builder = PomodoroAudioBuilder()
        self.video_renderer = PomodoroVideoRenderer(
            workers=workers,
            render_fps=output_fps,
            output_fps=output_fps,
        )
        self.thumb_gen = PomodoroThumbnailGenerator()
        self.meta_gen = PomodoroMetadataGenerator()

    def run(
        self,
        spec: Dict[str, Any],
        base_name: str,
        bg_override: Optional[str] = None,
        ambient_override: Optional[str] = None,
        focus_bgm_override: Optional[str] = None,
        break_bgm_override: Optional[str] = None,
        keep_temp: bool = False,
    ) -> PomodoroProductionResult:
        is_demo = str(spec.get("_preset_name") or "") == "demo_2min"
        plan = build_pomodoro_plan(
            spec,
            quote_history_path=None if is_demo else self.quote_history_path,
        )
        phase_bgs = resolve_phase_backgrounds(
            theme_name=plan.theme,
            bg_override=bg_override or spec.get("bg_image"),
            episode=plan.episode,
        )
        bg_path = phase_bgs["focus"]
        logger.info(
            "Pomodoro Plan ready: %s | %ds | theme=%s | intro_bg=%s | focus_bg=%s | break_bg=%s",
            base_name,
            plan.total_duration_sec,
            plan.theme,
            phase_bgs["intro"].name if phase_bgs["intro"] else None,
            phase_bgs["focus"].name if phase_bgs["focus"] else None,
            phase_bgs["break"].name if phase_bgs["break"] else None,
        )

        work_dir = self.output_dir / f"_work_{base_name}"
        work_dir.mkdir(parents=True, exist_ok=True)
        master_wav = work_dir / "master_audio.wav"

        try:
            playlist = self.audio_builder.build_master_audio(
                plan,
                work_dir=work_dir,
                output_wav=master_wav,
                ambient_override=ambient_override or spec.get("ambient_sound"),
                focus_bgm_override=focus_bgm_override or spec.get("focus_bgm"),
                break_bgm_override=break_bgm_override or spec.get("break_bgm"),
            )

            video_path = self.output_dir / f"{base_name}.mp4"
            self.video_renderer.render(
                plan=plan,
                master_audio_wav=master_wav,
                output_mp4=video_path,
                bg_path=bg_path,
                phase_bg_paths=phase_bgs,
                playlist=playlist,
                work_dir=work_dir,
            )

            thumb_path = self.output_dir / f"thumb_{base_name}.png"
            self.thumb_gen.generate(plan=plan, output_path=thumb_path, bg_path=bg_path)

            metadata = self.meta_gen.generate(plan=plan, playlist=playlist)
            meta_txt, meta_json = self.meta_gen.save(metadata, output_dir=self.output_dir, base_name=base_name)

            validation = validate_pomodoro_mp4(video_path, expected_duration=plan.total_duration_sec)
            if not validation["passed"]:
                raise RuntimeError(f"Pomodoro validation failed: {validation['issues']}")

            if not is_demo and plan.break_quotes:
                used_ids = [q.quote_id for q in plan.break_quotes]
                record_used_quote_ids(
                    self.quote_history_path,
                    used_ids,
                    episode=plan.episode,
                    preset=plan.preset_name,
                )

            logger.info(
                "Pomodoro complete! %s (%.1fs, %.2f MB) | %d chapters",
                video_path.name,
                validation["duration_sec"],
                validation["size_mb"],
                len(plan.chapters),
            )
            return PomodoroProductionResult(
                plan=plan,
                video_path=video_path,
                thumbnail_path=thumb_path,
                metadata_txt=meta_txt,
                metadata_json=meta_json,
                metadata=metadata,
                validation=validation,
            )
        finally:
            if not keep_temp and work_dir.exists():
                shutil.rmtree(work_dir, ignore_errors=True)
