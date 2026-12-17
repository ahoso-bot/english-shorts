"""16:9 (1920x1080) FFmpeg Renderer for Long-Form Videos.

Handles chunked audio mixing so even 150+ voice/SFX clips in 10-20 minute videos
never exceed Windows command-line length limits, then pipes 30fps RGB24 frames
from LongformAnimator directly into FFmpeg (H.264 / AAC).
"""

import logging
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.bgm_selector import get_bgm_volume
from src.config import config
from src.longform.animator import LF_HEIGHT, LF_WIDTH, LongformAnimator
from src.renderer.ffmpeg_renderer import FFmpegRenderer, build_video_encoder_args
from src.renderer.timeline import AudioClip, Timeline

logger = logging.getLogger(__name__)


class LongformRenderer:
    """Renders 1920x1080 30fps MP4 long-form videos with chunked audio mixing and BGM."""

    def __init__(self, width: int = LF_WIDTH, height: int = LF_HEIGHT, fps: int = 30):
        self.width = width
        self.height = height
        self.fps = fps
        self.ffmpeg_bin = config.ffmpeg_path
        self._base_renderer = FFmpegRenderer()

    def _mix_clip_batch(self, clips: List[AudioClip], total_duration: float, out_wav: Path):
        cmd = [self.ffmpeg_bin, "-y"]
        filter_parts = []
        mix_inputs = []

        for idx, clip in enumerate(clips):
            cmd.extend(["-i", str(clip.path)])
            delay_ms = max(0, int(round(clip.start_time * 1000)))
            vol = getattr(clip, "volume", 1.0)
            filter_parts.append(
                f"[{idx}:a]volume={vol:.2f},adelay={delay_ms}|{delay_ms},"
                f"aformat=sample_rates=48000:channel_layouts=stereo[a{idx}]"
            )
            mix_inputs.append(f"[a{idx}]")

        filter_str = ";".join(filter_parts) + ";"
        filter_str += "".join(mix_inputs) + f"amix=inputs={len(clips)}:dropout_transition=0:normalize=0[outa]"

        cmd.extend([
            "-filter_complex",
            filter_str,
            "-map",
            "[outa]",
            "-t",
            f"{total_duration:.3f}",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ])
        subprocess.run(cmd, check=True, capture_output=True)

    def _build_master_audio_chunked(self, timeline: Timeline, output_wav: Path, work_dir: Path, chunk_size: int = 20):
        clips = timeline.audio_clips
        if not clips:
            cmd = [
                self.ffmpeg_bin,
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"anullsrc=channel_layout=stereo:sample_rate=48000:duration={timeline.total_duration}",
                "-c:a",
                "pcm_s16le",
                str(output_wav),
            ]
            subprocess.run(cmd, check=True, capture_output=True)
            return

        if len(clips) <= chunk_size:
            self._mix_clip_batch(clips, timeline.total_duration, output_wav)
            return

        # Mix in chunks of `chunk_size` to avoid Windows CLI argument length limits
        chunk_wavs: List[Path] = []
        for i in range(0, len(clips), chunk_size):
            batch = clips[i : i + chunk_size]
            cwav = work_dir / f"audio_chunk_{i // chunk_size:03d}.wav"
            self._mix_clip_batch(batch, timeline.total_duration, cwav)
            chunk_wavs.append(cwav)

        # Final sum of chunk WAVs
        cmd = [self.ffmpeg_bin, "-y"]
        mix_inputs = []
        for idx, cwav in enumerate(chunk_wavs):
            cmd.extend(["-i", str(cwav)])
            mix_inputs.append(f"[{idx}:a]")
        filter_str = "".join(mix_inputs) + f"amix=inputs={len(chunk_wavs)}:dropout_transition=0:normalize=0[outa]"
        cmd.extend([
            "-filter_complex",
            filter_str,
            "-map",
            "[outa]",
            "-t",
            f"{timeline.total_duration:.3f}",
            "-c:a",
            "pcm_s16le",
            str(output_wav),
        ])
        subprocess.run(cmd, check=True, capture_output=True)

    def _mix_segmented_bgm_and_voice(
        self,
        voice_wav: Path,
        total_duration: float,
        bgm_segments: List[Dict[str, Any]],
        output_wav: Path,
    ):
        """Mix multiple BGM tracks switched per chapter/part with smooth fade transitions."""
        valid_segs = [
            s for s in bgm_segments
            if s.get("path") and Path(s["path"]).exists() and float(s.get("end", 0)) > float(s.get("start", 0)) + 0.2
        ]
        if len(valid_segs) <= 1:
            single_path = Path(valid_segs[0]["path"]) if valid_segs else None
            self._base_renderer._mix_bgm_and_voice(voice_wav, total_duration, output_wav, bgm_path=single_path)
            return

        bgm_vol = float(config.audio.get("bgm_volume", 0.08))
        cmd = [self.ffmpeg_bin, "-y", "-i", str(voice_wav)]
        filter_parts = [
            "[0:a]aformat=sample_rates=48000:channel_layouts=stereo[voice]"
        ]
        bgm_labels = []

        # Ensure segments are sorted and strictly non-overlapping
        valid_segs = sorted(valid_segs, key=lambda s: float(s.get("start", 0.0)))
        for idx, seg in enumerate(valid_segs, start=1):
            start_s = max(0.0, float(seg["start"]))
            end_s = min(total_duration, float(seg["end"]))
            if idx < len(valid_segs):
                next_start = max(0.0, float(valid_segs[idx]["start"]))
                end_s = min(end_s, next_start)
            seg_dur = max(0.5, end_s - start_s)
            fade_d = min(1.2, seg_dur / 4.0)
            fade_out_st = max(0.0, seg_dur - fade_d)
            delay_ms = max(0, int(round(start_s * 1000)))

            seg_vol = get_bgm_volume(Path(seg["path"]), base_volume=bgm_vol)
            cmd.extend(["-stream_loop", "-1", "-i", str(seg["path"])])
            delay_part = f",adelay={delay_ms}|{delay_ms}" if delay_ms > 0 else ""
            filter_parts.append(
                f"[{idx}:a]atrim=0:{seg_dur:.3f},asetpts=PTS-STARTPTS,"
                f"aformat=sample_rates=48000:channel_layouts=stereo,"
                f"volume={seg_vol:.4f},"
                f"afade=t=in:st=0:d={fade_d:.2f},"
                f"afade=t=out:st={fade_out_st:.2f}:d={fade_d:.2f}"
                f"{delay_part}[bgm{idx}]"
            )
            bgm_labels.append(f"[bgm{idx}]")

        filter_parts.append(
            "".join(bgm_labels) + f"amix=inputs={len(bgm_labels)}:dropout_transition=0:normalize=0[bgm_all]"
        )
        filter_parts.append(
            "[voice][bgm_all]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[outa]"
        )

        cmd.extend([
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[outa]",
            "-t",
            f"{total_duration:.3f}",
            "-c:a",
            "pcm_s16le",
            str(output_wav),
        ])
        subprocess.run(cmd, check=True, capture_output=True)

    def render(
        self,
        script: Dict[str, Any],
        timeline: Timeline,
        output_mp4: Path,
        bgm_path: Optional[Path] = None,
        bgm_segments: Optional[List[Dict[str, Any]]] = None,
    ) -> Path:
        output_mp4 = Path(output_mp4)
        output_mp4.parent.mkdir(parents=True, exist_ok=True)
        work_dir = output_mp4.parent / f"temp_longform_{output_mp4.stem}"
        work_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 1. Chunked master voice + SFX audio track
            master_voice_path = work_dir / "master_voice.wav"
            self._build_master_audio_chunked(timeline, master_voice_path, work_dir)

            # 2. Mix per-part BGM segments (or single looping BGM fallback)
            master_audio_path = work_dir / "master_audio.wav"
            if bgm_segments and len(bgm_segments) > 1:
                self._mix_segmented_bgm_and_voice(
                    master_voice_path,
                    timeline.total_duration,
                    bgm_segments,
                    master_audio_path,
                )
            else:
                self._base_renderer._mix_bgm_and_voice(
                    master_voice_path,
                    timeline.total_duration,
                    master_audio_path,
                    bgm_path=bgm_path,
                )

            # 3. Pipe 1920x1080 30fps raw RGB24 frames into FFmpeg
            video_cfg = config.video
            encoder_args = build_video_encoder_args(self.ffmpeg_bin, video_cfg, default_preset="veryfast")
            cmd = [
                self.ffmpeg_bin,
                "-y",
                "-f",
                "rawvideo",
                "-vcodec",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                f"{self.width}x{self.height}",
                "-r",
                str(self.fps),
                "-i",
                "pipe:0",
                "-i",
                str(master_audio_path),
                *encoder_args,
                "-c:a",
                video_cfg.get("audio_codec", "aac"),
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-movflags",
                "+faststart",
                "-t",
                f"{timeline.total_duration:.3f}",
                "-shortest",
                str(output_mp4),
            ]

            logger.info("Starting 1920x1080 %dfps long-form FFmpeg render (%.1fs)...", self.fps, timeline.total_duration)
            stderr_log = work_dir / "ffmpeg_longform_stderr.log"
            with open(stderr_log, "wb") as err_f:
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=err_f,
                )

                animator = LongformAnimator(width=self.width, height=self.height, fps=self.fps)
                try:
                    for raw_frame in animator.generate_frames(script, timeline.beats, timeline.total_duration):
                        proc.stdin.write(raw_frame)
                except BrokenPipeError:
                    logger.warning("FFmpeg closed pipe early (likely reached target duration).")
                finally:
                    if proc.stdin:
                        proc.stdin.close()

                proc.wait()

            if proc.returncode != 0:
                err_msg = stderr_log.read_text(encoding="utf-8", errors="replace") if stderr_log.exists() else ""
                logger.error("FFmpeg long-form render failed:\n%s", err_msg[-1200:])
                raise RuntimeError(f"FFmpeg long-form render failed with code {proc.returncode}")

            logger.info("Successfully rendered 16:9 long-form MP4: %s", output_mp4)
            return output_mp4

        finally:
            try:
                shutil.rmtree(work_dir, ignore_errors=True)
            except Exception:
                pass
