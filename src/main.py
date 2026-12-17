"""Main entrypoint for the automated English Learning YouTube Shorts generator."""

import argparse
import datetime
import logging
import re
import sys
from pathlib import Path
from typing import List, Optional

from src.bgm_selector import BGMSelector
from src.config import config
from src.english_analyzer import EnglishAnalyzer
from src.metadata_generator import MetadataGenerator
from src.script_compiler import compile_blueprint
from src.script_generator import ScriptGenerator
from src.subtitles.ass_generator import ASSGenerator
from src.tts import get_japanese_tts, get_english_tts, BaseTTS
from src.tts.speaker_selector import SpeakerSelector
from src.visuals.diagrams import DiagramRenderer
from src.visuals.dynamic_visuals import DynamicVisualRenderer
from src.visuals.thumbnail_generator import ThumbnailGenerator
from src.renderer.timeline import TimelineBuilder
from src.renderer.ffmpeg_renderer import FFmpegRenderer
from src.validator.video_validator import VideoValidator


def setup_logger(log_file: Optional[Path] = None) -> logging.Logger:
    """Configure comprehensive console and file logging."""
    logger = logging.getLogger("english_shorts")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        "[%(asctime)s] [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger


def sanitize_filename(text: str, max_length: int = 30) -> str:
    """Create a safe file slug from sentence."""
    slug = re.sub(r"[^\w\s-]", "", text).strip().lower()
    slug = re.sub(r"[\s-]+", "_", slug)
    return slug[:max_length] or "sentence"


class VideoProductionPipeline:
    """Orchestrates end-to-end production of educational YouTube Shorts."""

    def __init__(self, logger: logging.Logger):
        self.logger = logger
        self.analyzer = EnglishAnalyzer()
        self.script_generator = ScriptGenerator(self.analyzer)
        self.metadata_generator = MetadataGenerator()
        self.thumbnail_generator = ThumbnailGenerator()
        self.ja_tts = get_japanese_tts()
        self.en_tts = get_english_tts()
        self.speaker_selector = SpeakerSelector()
        self.visual_renderer = DiagramRenderer()
        self.dynamic_renderer = DynamicVisualRenderer()
        self.timeline_builder = TimelineBuilder()
        self.ass_generator = ASSGenerator()
        self.ffmpeg_renderer = FFmpegRenderer()
        self.bgm_selector = BGMSelector()
        self.validator = VideoValidator()
        self._last_result: dict = {}

    def process_blueprint(self, blueprint: dict) -> dict:
        """Zero-LLM production path directly from a compact Content Blueprint dict."""
        clean_sentence = re.sub(r"\s+", " ", str(blueprint.get("sentence", "")).strip())
        if not clean_sentence:
            return {"success": False}

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = sanitize_filename(clean_sentence)
        base_name = f"{timestamp}_{slug}"

        self.logger.info("=" * 60)
        self.logger.info("START BLUEPRINT PRODUCTION (0 LLM): '%s'", clean_sentence)
        self.logger.info("=" * 60)

        max_retries = config.validation.get("max_retries", 2)
        attempt = 0
        while attempt <= max_retries:
            attempt += 1
            self.logger.info("Attempt %d / %d", attempt, max_retries + 1)
            try:
                raw_script = compile_blueprint(blueprint)
                script = self.script_generator.validate_and_sanitize(raw_script)
                script_path = config.scripts_dir / f"script_{base_name}.json"
                import json
                with open(script_path, "w", encoding="utf-8") as f:
                    json.dump(script, f, ensure_ascii=False, indent=2)

                ok = self._execute_beats_pipeline(clean_sentence, base_name, script, script["beats"])
                if ok:
                    return dict(self._last_result)
            except Exception as e:
                self.logger.exception("Error during blueprint attempt %d: %s", attempt, e)

        return {"success": False}

    def process_sentence(self, sentence: str) -> bool:
        """Run full automated production pipeline for a single English sentence."""
        clean_sentence = sentence.strip()
        if not clean_sentence:
            self.logger.warning("Empty sentence provided, skipping.")
            return False

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        slug = sanitize_filename(clean_sentence)
        base_name = f"{timestamp}_{slug}"

        self.logger.info("=" * 60)
        self.logger.info("START PRODUCTION: '%s'", clean_sentence)
        self.logger.info("=" * 60)

        max_retries = config.validation.get("max_retries", 2)
        attempt = 0

        while attempt <= max_retries:
            attempt += 1
            self.logger.info("Attempt %d / %d", attempt, max_retries + 1)
            try:
                success = self._execute_production_pass(clean_sentence, base_name)
                if success:
                    self.logger.info("PRODUCTION COMPLETED SUCCESSFULLY for: '%s'", clean_sentence)
                    return True
            except Exception as e:
                self.logger.exception("Error during attempt %d: %s", attempt, e)

            if attempt <= max_retries:
                self.logger.info("Retrying production pass (%d/%d)...", attempt, max_retries)

        self.logger.error("PRODUCTION FAILED after %d attempts for: '%s'", attempt, clean_sentence)
        return False

    def _execute_production_pass(self, sentence: str, base_name: str) -> bool:
        # Step 1: Linguistic Analysis and Script Generation
        self.logger.info("[Step 1/8] Analyzing English grammar and generating high-retention script...")
        script_path = config.scripts_dir / f"script_{base_name}.json"
        script = self.script_generator.generate_script(sentence, save_path=script_path)

        beats = script.get("beats")
        if beats:
            self.logger.info("Script created with %d dynamic beats: %s", len(beats), script_path)
            return self._execute_beats_pipeline(sentence, base_name, script, beats)
        else:
            self.logger.info("Script created with legacy scenes: %s", script_path)
            return self._execute_scenes_pipeline(sentence, base_name, script)

    def _execute_beats_pipeline(self, sentence: str, base_name: str, script: dict, beats: list) -> bool:
        # Select per-video VOICEVOX character (varies across videos + syncs YouTube credit!)
        active_speaker = self.speaker_selector.select(
            sentence=sentence,
            override_id=script.get("voicevox_speaker_id"),
        )
        if hasattr(self.ja_tts, "set_speaker"):
            self.ja_tts.set_speaker(
                speaker_id=active_speaker["id"],
                speed_scale=active_speaker.get("speed"),
                pitch_scale=active_speaker.get("pitch"),
                intonation_scale=active_speaker.get("intonation"),
                volume_scale=active_speaker.get("volume"),
            )
        script["voicevox_speaker_id"] = active_speaker["id"]
        script["voicevox_credit"] = active_speaker["credit"]

        # Step 2: Speech Synthesis per Beat (30fps kinetic frames are generated on-the-fly via pipe)
        self.logger.info(
            "[Step 2/8] Synthesizing %s (id=%d) & English speech for %d kinetic beats...",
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

            if ja_text:
                audio_path = config.audio_dir / f"ja_{base_name}_beat_{beat_id}.mp3"
                self.ja_tts.generate(ja_text, audio_path)
                audio_dur = BaseTTS.get_duration(audio_path)
            elif en_text:
                audio_path = config.audio_dir / f"en_{base_name}_beat_{beat_id}.mp3"
                self.en_tts.generate(en_text, audio_path)
                audio_dur = BaseTTS.get_duration(audio_path)

            beat_assets.append({
                "beat_id": beat_id,
                "image_path": config.visuals_dir / f"kinetic_beat_{beat_id}.png",
                "audio_path": audio_path,
                "audio_duration": audio_dur,
                "sfx_key": beat.get("sound_effect"),
                "visual_effect": beat.get("visual_effect", "pop_speed"),
                "transition": beat.get("transition", "cut"),
            })

        # Step 3: Synchronized Timeline Construction (Jet-Cut tight pacing)
        self.logger.info("[Step 3/8] Building tight jet-cut audio-visual beat timeline...")
        self.timeline_builder.pause_between = 0.04
        timeline = self.timeline_builder.build_from_beats(script, beat_assets)
        self.logger.info(
            "Timeline calculated: total duration = %.2f seconds (Beats: %d, Audio Clips: %d)",
            timeline.total_duration,
            len(timeline.beats),
            len(timeline.audio_clips),
        )

        # Step 4: ASS Subtitles (saved as artifact)
        self.logger.info("[Step 4/8] Generating ASS subtitle file...")
        ass_path = config.subtitles_dir / f"subtitles_{base_name}.ass"
        self.ass_generator.generate(timeline.subtitle_events, ass_path)

        # Step 4.5: Generate YouTube Shorts Title, Description, Hashtags & Monochrome Cover Thumbnail (0 LLM cost)
        self.logger.info("[Step 4.5/8] Generating YouTube Shorts metadata & cover thumbnail...")
        yt_meta = self.metadata_generator.generate(script)
        meta_txt_path, meta_json_path = self.metadata_generator.save(yt_meta, config.metadata_dir, base_name)
        thumb_path = config.thumbnails_dir / f"thumb_{base_name}.png"
        self.thumbnail_generator.generate(script, thumb_path)

        # Step 5: Render 30fps Kinetic MP4 via FFmpeg pipe with synced BGM & SFX
        self.logger.info("[Step 5/8] Rendering 30fps animated MP4 with FFmpeg (1080x1920, 30fps, H.264, AAC)...")
        output_mp4 = config.videos_dir / f"video_{base_name}.mp4"

        # Resolve per-video BGM track (rotates across assets/bgm/* by default, or uses blueprint bgm_file override)
        bgm_path = self.bgm_selector.select(
            sentence=sentence,
            override_name=script.get("bgm_file"),
        )

        if bgm_path:
            self.logger.info(
                "Using BGM track: %s (mode=%s, vol=%.2f)",
                bgm_path.name,
                config.audio.get("bgm_mode", "rotate"),
                config.audio.get("bgm_volume", 0.12),
            )

        self.ffmpeg_renderer.render_kinetic(
            script=script,
            timeline=timeline,
            output_mp4=output_mp4,
            bgm_path=bgm_path,
        )

        # Step 6: Automated Quality Inspection
        self.logger.info("[Step 6/8] Performing automated quality inspection with FFprobe...")
        val_result = self.validator.validate(output_mp4)

        # Save inspection log
        log_path = config.logs_dir / f"log_{base_name}.json"
        with open(log_path, "w", encoding="utf-8") as f:
            import json
            json.dump({
                "sentence": sentence,
                "output_mp4": str(output_mp4),
                "is_valid": val_result.is_valid,
                "errors": val_result.errors,
                "warnings": val_result.warnings,
                "metadata": val_result.metadata,
                "timestamp": datetime.datetime.now().isoformat(),
            }, f, ensure_ascii=False, indent=2)

        if not val_result.is_valid:
            self.logger.error("Validation failed: %s", val_result.errors)
            return False

        self.logger.info("[Step 7/8] Video passed all quality checks!")
        self.logger.info("Output video: %s", output_mp4)
        self.logger.info("YouTube metadata: %s", meta_txt_path)
        self.logger.info("YouTube title: %s", yt_meta["title"])
        self.logger.info("Resolution: %dx%d, FPS: %.1f, Duration: %.2fs",
                         val_result.metadata.get("width", 0),
                         val_result.metadata.get("height", 0),
                         val_result.metadata.get("fps", 0),
                         val_result.metadata.get("duration", 0))
        self._last_result = {
            "success": True,
            "video_path": str(output_mp4),
            "thumbnail_path": str(thumb_path) if "thumb_path" in locals() else "",
            "metadata_txt": str(meta_txt_path),
            "metadata_json": str(meta_json_path),
            "youtube_title": yt_meta["title"],
            "youtube_description": yt_meta["description"],
            "bgm_file": bgm_path.name if ("bgm_path" in locals() and bgm_path) else "",
            "voicevox_speaker": active_speaker["credit"] if "active_speaker" in locals() else "",
            "duration": val_result.metadata.get("duration", 0.0),
        }
        return True

    def _execute_scenes_pipeline(self, sentence: str, base_name: str, script: dict) -> bool:

        # Step 4 & 5: TTS Speech Synthesis (Japanese Narration + English Reading)
        self.logger.info("[Step 2/8] Synthesizing speech (Japanese narration & English audio)...")
        scene_assets = []
        for scene in script["scenes"]:
            scene_id = scene["scene_id"]
            ja_text = scene.get("narration", "")
            en_text = scene.get("english_audio")

            # Japanese audio
            ja_audio_path = config.audio_dir / f"ja_{base_name}_scene_{scene_id}.mp3"
            self.ja_tts.generate(ja_text, ja_audio_path)
            ja_dur = BaseTTS.get_duration(ja_audio_path)

            # English audio (if present)
            en_audio_path = None
            en_dur = 0.0
            if en_text:
                en_audio_path = config.audio_dir / f"en_{base_name}_scene_{scene_id}.mp3"
                self.en_tts.generate(en_text, en_audio_path)
                en_dur = BaseTTS.get_duration(en_audio_path)

            # Step 6: Visual diagram generation for this scene
            img_path = config.visuals_dir / f"visual_{base_name}_scene_{scene_id}.png"
            self.visual_renderer.render_scene(scene, script, img_path)

            scene_assets.append({
                "scene_id": scene_id,
                "image_path": img_path,
                "ja_audio_path": ja_audio_path,
                "ja_duration": ja_dur,
                "en_audio_path": en_audio_path,
                "en_duration": en_dur,
            })

        # Step 7: Build Timeline and sync audio-visual events
        self.logger.info("[Step 3/8] Building synchronized audio-visual timeline...")
        timeline = self.timeline_builder.build(script, scene_assets)
        self.logger.info(
            "Timeline calculated: total duration = %.2f seconds (Scenes: %d)",
            timeline.total_duration,
            len(timeline.scenes),
        )

        # Step 8: Generate styled ASS subtitles & YouTube metadata
        self.logger.info("[Step 4/8] Generating ASS subtitle file...")
        ass_path = config.subtitles_dir / f"subtitles_{base_name}.ass"
        self.ass_generator.generate(timeline.subtitle_events, ass_path)
        yt_meta = self.metadata_generator.generate(script)
        meta_txt_path, meta_json_path = self.metadata_generator.save(yt_meta, config.metadata_dir, base_name)

        # Step 9: Render final MP4 via FFmpeg
        self.logger.info("[Step 5/8] Rendering MP4 video with FFmpeg (1080x1920, 30fps, H.264, AAC)...")
        output_mp4 = config.videos_dir / f"video_{base_name}.mp4"
        self.ffmpeg_renderer.render(
            timeline=timeline,
            ass_path=ass_path,
            output_mp4=output_mp4,
        )

        # Step 10 & 11: Automated quality inspection via FFprobe
        self.logger.info("[Step 6/8] Performing automated quality inspection with FFprobe...")
        val_result = self.validator.validate(output_mp4)

        # Save inspection log
        log_path = config.logs_dir / f"log_{base_name}.json"
        with open(log_path, "w", encoding="utf-8") as f:
            import json
            json.dump({
                "sentence": sentence,
                "output_mp4": str(output_mp4),
                "is_valid": val_result.is_valid,
                "errors": val_result.errors,
                "warnings": val_result.warnings,
                "metadata": val_result.metadata,
                "timestamp": datetime.datetime.now().isoformat(),
            }, f, ensure_ascii=False, indent=2)

        if not val_result.is_valid:
            self.logger.error("Validation failed: %s", val_result.errors)
            return False

        self.logger.info("[Step 7/8] Video passed all quality checks!")
        self.logger.info("Output video: %s", output_mp4)
        self.logger.info("YouTube metadata: %s", meta_txt_path)
        self.logger.info("YouTube title: %s", yt_meta["title"])
        self.logger.info("Resolution: %dx%d, FPS: %.1f, Duration: %.2fs",
                         val_result.metadata.get("width", 0),
                         val_result.metadata.get("height", 0),
                         val_result.metadata.get("fps", 0),
                         val_result.metadata.get("duration", 0))
        self._last_result = {
            "success": True,
            "video_path": str(output_mp4),
            "thumbnail_path": str(thumb_path) if "thumb_path" in locals() else "",
            "metadata_txt": str(meta_txt_path),
            "metadata_json": str(meta_json_path),
            "youtube_title": yt_meta["title"],
            "youtube_description": yt_meta["description"],
            "bgm_file": bgm_path.name if ("bgm_path" in locals() and bgm_path) else "",
            "voicevox_speaker": active_speaker["credit"] if "active_speaker" in locals() else "",
            "duration": val_result.metadata.get("duration", 0.0),
        }
        return True


def main():
    parser = argparse.ArgumentParser(description="English Learning YouTube Shorts Automated Generator")
    parser.add_argument(
        "--text",
        type=str,
        help="Target English sentence to analyze and render into video.",
    )
    parser.add_argument(
        "--input",
        type=str,
        default="input/sentences.txt",
        help="Path to text file containing one English sentence per line.",
    )
    args = parser.parse_args()

    log_timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = config.logs_dir / f"run_{log_timestamp}.log"
    logger = setup_logger(log_file)

    sentences: List[str] = []
    if args.text:
        sentences.append(args.text.strip())
    else:
        input_file = Path(args.input)
        if not input_file.exists():
            logger.error("Input file not found: %s", input_file)
            sys.exit(1)
        with open(input_file, "r", encoding="utf-8") as f:
            for line in f:
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    sentences.append(stripped)

    if not sentences:
        logger.error("No English sentences provided to process.")
        sys.exit(1)

    logger.info("Found %d sentence(s) to process.", len(sentences))
    pipeline = VideoProductionPipeline(logger)

    total_success = 0
    for idx, sentence in enumerate(sentences, start=1):
        logger.info("\nProcessing item %d/%d...", idx, len(sentences))
        ok = pipeline.process_sentence(sentence)
        if ok:
            total_success += 1

    logger.info("\nBatch processing finished: %d / %d succeeded.", total_success, len(sentences))
    if total_success < len(sentences):
        sys.exit(1)


if __name__ == "__main__":
    main()
