"""Timeline builder for audio-video synchronization, sound effects, and kinetic beats."""

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import config

logger = logging.getLogger(__name__)


@dataclass
class AudioClip:
    """An audio clip placed at a specific timestamp in the timeline."""
    path: Path
    start_time: float
    duration: float
    volume: float = 1.0
    label: str = "voice"


@dataclass
class SubtitleClip:
    """A subtitle event positioned on the timeline."""
    start: float
    end: float
    text: str
    style: str
    highlight: Optional[str] = None


@dataclass
class BeatTimeline:
    """Timeline specification for a single rapid visual beat."""
    beat_id: int
    beat_type: str
    start_time: float
    end_time: float
    duration: float
    image_path: Path
    visual_effect: str = "pop"
    transition: str = "cut"
    audio_clips: List[AudioClip] = field(default_factory=list)
    subtitles: List[SubtitleClip] = field(default_factory=list)


# Backward compatibility alias
SceneTimeline = BeatTimeline


@dataclass
class Timeline:
    """Complete video timeline container."""
    total_duration: float
    beats: List[BeatTimeline]
    scenes: List[BeatTimeline]  # Alias for backward compatibility
    audio_clips: List[AudioClip]
    subtitle_events: List[Dict[str, Any]]


class TimelineBuilder:
    """Constructs rapid 1~2s beat timeline syncing voice, sound effects, visuals, and ASS subtitles."""

    def __init__(
        self,
        pause_between_beats: float = 0.08,
        pause_between_clips: Optional[float] = None,
        pause_scene_end: Optional[float] = None,
        tail_padding: float = 0.25,
    ):
        self.pause_between = pause_between_clips if pause_between_clips is not None else pause_between_beats
        self.tail_padding = pause_scene_end if pause_scene_end is not None else tail_padding
        self.sfx_cfg = config.sfx
        self.sfx_dir = config.sfx_dir
        self.sfx_mapping = self.sfx_cfg.get("mapping", {})
        self.sfx_enabled = self.sfx_cfg.get("enabled", True)
        self.sfx_vol = self.sfx_cfg.get("volume", 0.35)

    def build_from_beats(
        self,
        script: Dict[str, Any],
        beat_assets: List[Dict[str, Any]],
    ) -> Timeline:
        """Build timeline from granular beats and synthesized assets.

        beat_assets list item format:
        {
            "beat_id": int,
            "image_path": Path,
            "audio_path": Optional[Path],
            "audio_duration": float,
            "sfx_key": Optional[str],
            "visual_effect": str,
            "transition": str,
        }
        """
        current_time = 0.05  # Snappy 0.05s initial pre-roll
        beat_timelines: List[BeatTimeline] = []
        all_audio_clips: List[AudioClip] = []
        all_subtitles: List[Dict[str, Any]] = []

        script_beats = {
            b.get("beat_id") or b.get("scene_id", 1): b
            for b in (script.get("beats") or script.get("scenes", []))
        }

        for asset in beat_assets:
            beat_id = asset["beat_id"]
            script_beat = script_beats.get(beat_id, {})
            beat_type = script_beat.get("type", "beat")
            image_path = asset["image_path"]
            visual_effect = asset.get("visual_effect", script_beat.get("visual_effect", "pop"))
            transition = asset.get("transition", script_beat.get("transition", "cut"))

            beat_start = current_time
            beat_audio_clips: List[AudioClip] = []
            beat_subs: List[SubtitleClip] = []

            # 1. Sound Effect Trigger (at start of beat)
            sfx_key = asset.get("sfx_key") or script_beat.get("sound_effect")
            if self.sfx_enabled and sfx_key and sfx_key in self.sfx_mapping:
                sfx_file = self.sfx_dir / self.sfx_mapping[sfx_key]
                if sfx_file.exists():
                    # Timer sound plays clearly during silent countdown
                    vol = 0.65 if sfx_key == "timer_5s" else self.sfx_vol
                    sfx_dur = 5.0 if sfx_key == "timer_5s" else 1.5
                    sfx_clip = AudioClip(
                        path=sfx_file,
                        start_time=beat_start,
                        duration=sfx_dur,
                        volume=vol,
                        label="sfx",
                    )
                    beat_audio_clips.append(sfx_clip)

            # 2. Voice Audio Trigger (or fixed silent duration such as 5s countdown)
            audio_path = asset.get("audio_path")
            audio_dur = asset.get("audio_duration", 0.0)
            fixed_dur = script_beat.get("fixed_duration")

            narration_text = script_beat.get("narration")
            en_text = script_beat.get("english_audio")
            displayed_text = script_beat.get("displayed_text", "")

            if fixed_dur and float(fixed_dur) > 0:
                current_time += float(fixed_dur)
            elif audio_path and audio_dur > 0:
                is_en = asset.get("is_english")
                if is_en is None:
                    is_en = bool(en_text and not narration_text) or ("en" in str(audio_path).lower())
                voice_clip = AudioClip(
                    path=audio_path,
                    start_time=current_time,
                    duration=audio_dur,
                    volume=1.0,
                    label="voice",
                )
                beat_audio_clips.append(voice_clip)

                sub_text = (en_text if is_en else (narration_text or displayed_text)) or ""
                if sub_text.strip():
                    sub_style = "EnglishPronounce" if is_en else "Narration"
                    beat_subs.append(SubtitleClip(current_time, current_time + audio_dur, sub_text.strip(), sub_style))

                current_time += audio_dur
            else:
                beat_dur = 1.2
                current_time += beat_dur

            current_time += self.pause_between
            beat_end = current_time

            bt = BeatTimeline(
                beat_id=beat_id,
                beat_type=beat_type,
                start_time=beat_start,
                end_time=beat_end,
                duration=beat_end - beat_start,
                image_path=image_path,
                visual_effect=visual_effect,
                transition=transition,
                audio_clips=beat_audio_clips,
                subtitles=beat_subs,
            )
            beat_timelines.append(bt)
            all_audio_clips.extend(beat_audio_clips)

            for sub in beat_subs:
                all_subtitles.append({
                    "start": sub.start,
                    "end": sub.end,
                    "text": sub.text,
                    "style": sub.style,
                    "highlight": sub.highlight,
                })

        total_duration = current_time + self.tail_padding
        logger.info(
            "Built dynamic timeline: %d beats, %d audio clips (voice+SFX), total duration: %.2f seconds",
            len(beat_timelines),
            len(all_audio_clips),
            total_duration,
        )

        return Timeline(
            total_duration=total_duration,
            beats=beat_timelines,
            scenes=beat_timelines,
            audio_clips=all_audio_clips,
            subtitle_events=all_subtitles,
        )

    def build(self, script: Dict[str, Any], scene_assets: List[Dict[str, Any]]) -> Timeline:
        """Fallback to build_from_beats with legacy scene splitting support."""
        normalized = []
        for a in scene_assets:
            beat_id = a.get("beat_id") or a.get("scene_id", 1)
            en_path = a.get("en_audio_path")
            ja_path = a.get("ja_audio_path")
            en_dur = a.get("en_duration", 0.0)
            ja_dur = a.get("ja_duration", 0.0)

            if en_path and ja_path:
                normalized.append({
                    "beat_id": beat_id,
                    "image_path": a["image_path"],
                    "audio_path": en_path,
                    "audio_duration": en_dur,
                    "sfx_key": None,
                    "is_english": True,
                    "visual_effect": a.get("visual_effect", "pop"),
                    "transition": a.get("transition", "cut"),
                })
                normalized.append({
                    "beat_id": beat_id,
                    "image_path": a["image_path"],
                    "audio_path": ja_path,
                    "audio_duration": ja_dur,
                    "sfx_key": a.get("sfx_key"),
                    "is_english": False,
                    "visual_effect": a.get("visual_effect", "pop"),
                    "transition": a.get("transition", "cut"),
                })
            else:
                normalized.append({
                    "beat_id": beat_id,
                    "image_path": a["image_path"],
                    "audio_path": a.get("audio_path") or ja_path or en_path,
                    "audio_duration": a.get("audio_duration") or ja_dur or en_dur,
                    "sfx_key": a.get("sfx_key"),
                    "visual_effect": a.get("visual_effect", "pop"),
                    "transition": a.get("transition", "cut"),
                })
        return self.build_from_beats(script, normalized)
