"""End-to-End 16:9 Long-Form Video Production Pipeline.

Reuses existing VOICEVOX/English TTS, SpeakerSelector, BGMSelector, TimelineBuilder,
and ASSGenerator while keeping all outputs cleanly isolated under `output/longform/`.
"""

import datetime
import json
import logging
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

from src.bgm_selector import BGMSelector
from src.config import config
from src.longform.animator import LF_HEIGHT, LF_WIDTH
from src.longform.compiler import compile_longform_blueprint
from src.longform.metadata import LongformMetadataGenerator, extract_chapters
from src.longform.renderer import LongformRenderer
from src.longform.thumbnail import LongformThumbnailGenerator
from src.renderer.timeline import TimelineBuilder
from src.subtitles.ass_generator import ASSGenerator
from src.tts import BaseTTS, get_english_tts, get_japanese_tts
from src.tts.speaker_selector import SpeakerSelector

logger = logging.getLogger(__name__)


def sanitize_longform_slug(text: str, max_length: int = 36) -> str:
    slug = re.sub(r"[^\w\s-]", "", text).strip().lower()
    slug = re.sub(r"[\s-]+", "_", slug)
    return slug[:max_length] or "longform"


class LongformProductionPipeline:
    """Orchestrates 1920x1080 long-form English video production (compilation & lecture)."""

    def __init__(self, log: Optional[logging.Logger] = None):
        self.logger = log or logger
        self.base_dir = config.output_dir / "longform"
        self.videos_dir = self.base_dir / "videos"
        self.thumbnails_dir = self.base_dir / "thumbnails"
        self.metadata_dir = self.base_dir / "metadata"
        self.scripts_dir = self.base_dir / "scripts"
        self.audio_dir = self.base_dir / "audio"
        self.subtitles_dir = self.base_dir / "subtitles"
        self.logs_dir = self.base_dir / "logs"

        for d in [
            self.base_dir,
            self.videos_dir,
            self.thumbnails_dir,
            self.metadata_dir,
            self.scripts_dir,
            self.audio_dir,
            self.subtitles_dir,
            self.logs_dir,
        ]:
            d.mkdir(parents=True, exist_ok=True)

        self.ja_tts = get_japanese_tts()
        self.en_tts = get_english_tts()
        self.speaker_selector = SpeakerSelector()
        self.bgm_selector = BGMSelector()
        self.timeline_builder = TimelineBuilder(pause_between_beats=0.22, tail_padding=0.8)
        self.ass_generator = ASSGenerator()
        self.metadata_generator = LongformMetadataGenerator()
        self.thumbnail_generator = LongformThumbnailGenerator()
        self.renderer = LongformRenderer(width=LF_WIDTH, height=LF_HEIGHT, fps=30)

    def _validate_mp4(self, mp4_path: Path) -> Dict[str, Any]:
        """Verify 1920x1080 video stream, audio stream, and non-zero duration via FFprobe."""
        cmd = [
            config.ffprobe_path,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height:format=duration",
            "-of",
            "json",
            str(mp4_path),
        ]
        res = subprocess.run(cmd, check=True, capture_output=True, text=True)
        info = json.loads(res.stdout)
        streams = info.get("streams") or []
        v_streams = [s for s in streams if s.get("codec_type") == "video"]
        a_streams = [s for s in streams if s.get("codec_type") == "audio"]
        duration = float((info.get("format") or {}).get("duration", 0.0))

        passed = (
            bool(v_streams)
            and bool(a_streams)
            and v_streams[0].get("width") == LF_WIDTH
            and v_streams[0].get("height") == LF_HEIGHT
            and duration >= 5.0
        )
        return {
            "passed": passed,
            "width": v_streams[0].get("width") if v_streams else 0,
            "height": v_streams[0].get("height") if v_streams else 0,
            "has_audio": bool(a_streams),
            "duration": round(duration, 2),
        }

    def process_blueprint(self, blueprint: Dict[str, Any]) -> Dict[str, Any]:
        title = (blueprint.get("title") or "longform_video").strip()
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = sanitize_longform_slug(title)
        base_name = f"{ts}_{slug}"

        self.logger.info("=" * 60)
        self.logger.info("START 16:9 LONG-FORM PRODUCTION: '%s'", title)
        self.logger.info("=" * 60)

        # 1. Compile blueprint deterministically
        script = compile_longform_blueprint(blueprint)
        beats = script["beats"]

        # Select VOICEVOX speaker (consistent across the entire long-form video)
        active_speaker = self.speaker_selector.select(
            sentence=title,
            override_id=script.get("voicevox_speaker_id"),
        )
        if hasattr(self.ja_tts, "set_speaker"):
            # Slightly calmer speaking speed for long-form comfort (0.94x of Shorts speed)
            base_speed = float(active_speaker.get("speed") or 1.20)
            lf_speed = round(max(1.0, min(1.18, base_speed * 0.94)), 2)
            self.ja_tts.set_speaker(
                speaker_id=active_speaker["id"],
                speed_scale=lf_speed,
                pitch_scale=active_speaker.get("pitch"),
                intonation_scale=active_speaker.get("intonation"),
                volume_scale=active_speaker.get("volume"),
            )
        script["voicevox_speaker_id"] = active_speaker["id"]
        script["voicevox_credit"] = active_speaker["credit"]

        script_path = self.scripts_dir / f"script_{base_name}.json"
        script_path.write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")

        # 2. Synthesize audio per beat
        self.logger.info(
            "[Step 1/6] Synthesizing %s (id=%d) & English TTS for %d slides/beats...",
            active_speaker["name"],
            active_speaker["id"],
            len(beats),
        )
        beat_assets = []
        for beat in beats:
            beat_id = beat["beat_id"]
            ja_text = beat.get("narration")
            en_text = beat.get("english_audio")

            audio_path = None
            audio_dur = 0.0
            is_en = False

            if ja_text:
                audio_path = self.audio_dir / f"ja_{base_name}_b{beat_id:03d}.mp3"
                self.ja_tts.generate(ja_text, audio_path)
                audio_dur = BaseTTS.get_duration(audio_path)
            elif en_text:
                audio_path = self.audio_dir / f"en_{base_name}_b{beat_id:03d}.mp3"
                self.en_tts.generate(en_text, audio_path)
                audio_dur = BaseTTS.get_duration(audio_path)
                is_en = True

            beat_assets.append({
                "beat_id": beat_id,
                "image_path": self.base_dir / f"slide_{beat_id:03d}.png",
                "audio_path": audio_path,
                "audio_duration": audio_dur,
                "is_english": is_en,
                "sfx_key": beat.get("sound_effect"),
                "visual_effect": beat.get("layout", "concept"),
                "transition": "cut",
            })

        # 3. Build synchronized timeline + YouTube chapters
        self.logger.info("[Step 2/6] Building long-form timeline and computing YouTube chapters...")
        timeline = self.timeline_builder.build_from_beats(script, beat_assets)
        chapters = extract_chapters(script, timeline.beats)

        # 4. Export ASS subtitles
        self.logger.info("[Step 3/6] Exporting ASS subtitle artifact...")
        ass_path = self.subtitles_dir / f"subtitles_{base_name}.ass"
        self.ass_generator.generate(timeline.subtitle_events, ass_path)

        # 5. Generate YouTube long-form metadata (with chapters) & 1280x720 thumbnail
        self.logger.info("[Step 4/6] Generating YouTube metadata (with %d chapters) & 1280x720 thumbnail...", len(chapters))
        yt_meta = self.metadata_generator.generate(script, chapters)
        meta_txt_path, meta_json_path = self.metadata_generator.save(yt_meta, self.metadata_dir, base_name)
        thumb_path = self.thumbnails_dir / f"thumb_{base_name}.png"
        self.thumbnail_generator.generate(script, thumb_path)

        # 6. Render 1920x1080 30fps MP4 (with per-part BGM switching across chapters)
        self.logger.info("[Step 5/6] Rendering 1920x1080 30fps MP4 (total duration %.1fs)...", timeline.total_duration)
        output_mp4 = self.videos_dir / f"longform_{base_name}.mp4"
        bgm_path = self.bgm_selector.select(sentence=title, override_name=script.get("bgm_file"))
        bgm_segments = []
        if not script.get("bgm_file") and config.audio.get("bgm_enabled", True):
            tracks = self.bgm_selector.list_tracks()
            if len(tracks) > 1 and len(chapters) > 1:
                for ch_idx, ch in enumerate(chapters):
                    seg_start = float(ch.get("time_sec", ch.get("time", 0.0)))
                    seg_end = (
                        float(
                            chapters[ch_idx + 1].get(
                                "time_sec",
                                chapters[ch_idx + 1].get("time", timeline.total_duration),
                            )
                        )
                        if ch_idx + 1 < len(chapters)
                        else float(timeline.total_duration)
                    )
                    seg_start = max(0.0, min(seg_start, float(timeline.total_duration)))
                    seg_end = max(seg_start, min(seg_end, float(timeline.total_duration)))
                    seg_track = self.bgm_selector.select(
                        sentence=f"{title}::{ch_idx}::{ch.get('title', '')}",
                        mode="rotate",
                    )
                    if seg_track and seg_end > seg_start + 0.2:
                        bgm_segments.append({
                            "start": seg_start,
                            "end": seg_end,
                            "path": seg_track,
                            "chapter": ch.get("title", ""),
                        })
                self.logger.info(
                    "Configured per-part BGM switching across %d chapters (%s).",
                    len(bgm_segments),
                    ", ".join(
                        f"[{s['start']:.1f}s-{s['end']:.1f}s] {Path(s['path']).name}"
                        for s in bgm_segments
                    ),
                )
        self.renderer.render(
            script=script,
            timeline=timeline,
            output_mp4=output_mp4,
            bgm_path=bgm_path,
            bgm_segments=bgm_segments,
        )

        # 7. FFprobe quality check
        self.logger.info("[Step 6/6] Validating rendered 16:9 MP4 with FFprobe...")
        val = self._validate_mp4(output_mp4)
        if not val["passed"]:
            raise RuntimeError(f"Long-form MP4 validation failed: {val}")

        self.logger.info(
            "LONG-FORM PRODUCTION OK: %s (%dx%d, %.1fs, %d chapters)",
            output_mp4,
            val["width"],
            val["height"],
            val["duration"],
            len(chapters),
        )
        return {
            "success": True,
            "mode": script["mode"],
            "title": title,
            "level": script["level"],
            "duration": val["duration"],
            "chapters_count": len(chapters),
            "video_path": str(output_mp4),
            "thumbnail_path": str(thumb_path),
            "metadata_txt": str(meta_txt_path),
            "metadata_json": str(meta_json_path),
            "youtube_title": yt_meta["title"],
            "voicevox_speaker": active_speaker["name"],
            "bgm_file": bgm_path.name if bgm_path else "",
        }
