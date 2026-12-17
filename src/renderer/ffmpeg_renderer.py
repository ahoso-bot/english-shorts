"""FFmpeg video renderer for YouTube Shorts."""

import functools
import logging
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.bgm_selector import get_bgm_volume
from src.config import config
from src.renderer.timeline import Timeline

logger = logging.getLogger(__name__)


def escape_ffmpeg_filter_path(path: Path) -> str:
    """Escape file path for FFmpeg filter arguments on Windows."""
    resolved = path.resolve().as_posix()
    # On Windows, escape colon after drive letter: C:/path -> C\:/path
    escaped = resolved.replace(":", r"\:")
    return escaped


_QSV_VALID_PRESETS = {"veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"}


@functools.lru_cache(maxsize=4)
def is_qsv_available(ffmpeg_bin: str) -> bool:
    """Probe whether Intel Quick Sync Video (h264_qsv) actually works on this host."""
    try:
        res = subprocess.run(
            [
                ffmpeg_bin,
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=black:s=128x128:d=0.1:r=30",
                "-frames:v",
                "1",
                "-c:v",
                "h264_qsv",
                "-pix_fmt",
                "nv12",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            timeout=10,
        )
        return res.returncode == 0
    except Exception as e:
        logger.debug("h264_qsv availability check failed: %s", e)
        return False


def build_video_encoder_args(
    ffmpeg_bin: str,
    video_cfg: Dict[str, Any],
    default_preset: str = "veryfast",
) -> List[str]:
    """Build FFmpeg video encoder CLI args, using h264_qsv when configured and available.

    Automatically falls back to libx264 if h264_qsv is unavailable on the current machine.
    """
    requested = str(video_cfg.get("video_codec", "libx264")).strip()
    preset = str(video_cfg.get("preset", default_preset)).strip()

    if requested in ("h264_qsv", "auto"):
        if is_qsv_available(ffmpeg_bin):
            qsv_preset = str(video_cfg.get("qsv_preset", preset)).strip()
            if qsv_preset not in _QSV_VALID_PRESETS:
                qsv_preset = "veryfast"
            qsv_quality = int(video_cfg.get("qsv_quality", video_cfg.get("crf", 22)))
            logger.info(
                "Using Intel QSV hardware encoder: h264_qsv (preset=%s, global_quality=%d)",
                qsv_preset,
                qsv_quality,
            )
            return [
                "-c:v",
                "h264_qsv",
                "-preset",
                qsv_preset,
                "-global_quality",
                str(qsv_quality),
                "-pix_fmt",
                "nv12",
            ]
        logger.warning("h264_qsv is unavailable on this host; falling back to libx264.")
        requested = "libx264"

    crf = int(video_cfg.get("crf", 20))
    logger.info("Using software video encoder: %s (preset=%s, crf=%d)", requested, preset, crf)
    return [
        "-c:v",
        requested,
        "-preset",
        preset,
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
    ]


class FFmpegRenderer:
    """Compiles scenes, audio, and subtitles into a broadcast-ready YouTube Shorts MP4."""

    def __init__(self):
        self.ffmpeg_bin = config.ffmpeg_path
        self.ffprobe_bin = config.ffprobe_path

    def render(
        self,
        timeline: Timeline,
        ass_path: Path,
        output_mp4: Path,
        bgm_path: Optional[Path] = None,
    ) -> Path:
        """Render complete video into MP4."""
        output_mp4 = Path(output_mp4)
        output_mp4.parent.mkdir(parents=True, exist_ok=True)
        work_dir = output_mp4.parent / f"temp_render_{output_mp4.stem}_{os.getpid()}"
        work_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 1. Generate master voice audio track
            master_voice_path = work_dir / "master_voice.wav"
            self._build_master_audio(timeline, master_voice_path)

            # 2. Generate or process BGM
            master_audio_path = work_dir / "master_audio.wav"
            self._mix_bgm_and_voice(
                master_voice_path,
                timeline.total_duration,
                master_audio_path,
                bgm_path=bgm_path,
            )

            # 3. Create video stream from scene frames
            concat_file_path = work_dir / "concat_scenes.txt"
            self._write_concat_file(timeline, concat_file_path)

            # 4. Final render with video, audio, and ASS subtitles
            self._render_final_mp4(
                concat_file_path=concat_file_path,
                master_audio_path=master_audio_path,
                ass_path=ass_path,
                total_duration=timeline.total_duration,
                output_mp4=output_mp4,
            )

            logger.info("Successfully rendered MP4: %s", output_mp4)
            return output_mp4

        finally:
            # Clean up intermediate render files
            self._cleanup_temp_dir(work_dir)

    def render_kinetic(
        self,
        script: Dict[str, Any],
        timeline: Timeline,
        output_mp4: Path,
        bgm_path: Optional[Path] = None,
    ) -> Path:
        """Render 30fps real-time animated video by piping raw RGB24 frames directly into FFmpeg."""
        from src.visuals.kinetic_animator import KineticAnimator

        output_mp4 = Path(output_mp4)
        output_mp4.parent.mkdir(parents=True, exist_ok=True)
        work_dir = output_mp4.parent / f"temp_render_kinetic_{output_mp4.stem}_{os.getpid()}"
        work_dir.mkdir(parents=True, exist_ok=True)

        try:
            # 1. Master voice + SFX track
            master_voice_path = work_dir / "master_voice.wav"
            self._build_master_audio(timeline, master_voice_path)

            # 2. Mix BGM
            master_audio_path = work_dir / "master_audio.wav"
            self._mix_bgm_and_voice(
                master_voice_path,
                timeline.total_duration,
                master_audio_path,
                bgm_path=bgm_path,
            )

            # 3. Pipe 30fps raw frames into FFmpeg
            video_cfg = config.video
            width = video_cfg.get("width", 1080)
            height = video_cfg.get("height", 1920)
            fps = video_cfg.get("fps", 30)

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
                f"{width}x{height}",
                "-r",
                str(fps),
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
                "-t",
                f"{timeline.total_duration:.3f}",
                "-shortest",
                str(output_mp4),
            ]

            logger.info("Starting 30fps FFmpeg kinetic pipe render...")
            stderr_log = work_dir / "ffmpeg_kinetic_stderr.log"
            with open(stderr_log, "wb") as err_f:
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=err_f,
                )

                animator = KineticAnimator(width=width, height=height, fps=fps)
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
                logger.error("FFmpeg kinetic render failed:\n%s", err_msg[-1200:])
                raise RuntimeError(f"FFmpeg kinetic render failed with code {proc.returncode}")

            logger.info("Successfully rendered 30fps kinetic MP4: %s", output_mp4)
            return output_mp4

        finally:
            self._cleanup_temp_dir(work_dir)

    def _build_master_audio(self, timeline: Timeline, output_wav: Path):
        """Assemble all scene voice clips into a single synchronous audio track."""
        clips = timeline.audio_clips
        if not clips:
            # Generate silent wav of total duration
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

        # Prepare inputs and adelay filter
        cmd = [self.ffmpeg_bin, "-y"]
        filter_parts = []
        mix_inputs = []

        for idx, clip in enumerate(clips):
            cmd.extend(["-i", str(clip.path)])
            delay_ms = max(0, int(round(clip.start_time * 1000)))
            vol = getattr(clip, "volume", 1.0)
            # Volume and adelay in ms for stereo
            filter_parts.append(
                f"[{idx}:a]volume={vol:.2f},adelay={delay_ms}|{delay_ms},aformat=sample_rates=48000:channel_layouts=stereo[a{idx}]"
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
            f"{timeline.total_duration:.3f}",
            "-c:a",
            "pcm_s16le",
            str(output_wav),
        ])

        logger.debug("Running FFmpeg master audio synthesis: %s", " ".join(cmd))
        subprocess.run(cmd, check=True, capture_output=True)

    def _mix_bgm_and_voice(
        self,
        voice_wav: Path,
        duration: float,
        output_wav: Path,
        bgm_path: Optional[Path] = None,
    ):
        """Mix master voice with subtle background music."""
        bgm_enabled = config.audio.get("bgm_enabled", True)
        bgm_vol = get_bgm_volume(bgm_path)

        if not bgm_enabled:
            # Copy voice track directly
            cmd = [self.ffmpeg_bin, "-y", "-i", str(voice_wav), "-c:a", "pcm_s16le", str(output_wav)]
            subprocess.run(cmd, check=True, capture_output=True)
            return

        # If external BGM is provided and exists, use it
        if bgm_path and bgm_path.exists():
            bgm_input = str(bgm_path)
            fade_out_st = max(0.0, duration - 2.0)
            filter_complex = (
                f"[0:a]volume=1.0[voice];"
                f"[1:a]volume={bgm_vol},"
                f"afade=t=in:st=0:d=1.0,afade=t=out:st={fade_out_st:.2f}:d=2.0[bgm];"
                f"[voice][bgm]amix=inputs=2:duration=first:dropout_transition=0[outa]"
            )
            cmd = [
                self.ffmpeg_bin,
                "-y",
                "-i",
                str(voice_wav),
                "-stream_loop",
                "-1",
                "-i",
                bgm_input,
                "-filter_complex",
                filter_complex,
                "-map",
                "[outa]",
                "-t",
                f"{duration:.3f}",
                "-c:a",
                "pcm_s16le",
                str(output_wav),
            ]
        else:
            # Generate a synthesized gentle ambient chord pad
            # Harmonic soothing chord progression (F major / A minor ambient tones)
            filter_complex = (
                f"sine=frequency=220:duration={duration}[s1];"
                f"sine=frequency=330:duration={duration}[s2];"
                f"sine=frequency=440:duration={duration}[s3];"
                f"[s1][s2][s3]amix=inputs=3,lowpass=f=800,volume={bgm_vol*0.6},"
                f"afade=t=in:st=0:d=1.5,afade=t=out:st={duration-2.0:.2f}:d=2.0[synth_bgm];"
                f"[0:a][synth_bgm]amix=inputs=2:duration=first:dropout_transition=0[outa]"
            )
            cmd = [
                self.ffmpeg_bin,
                "-y",
                "-i",
                str(voice_wav),
                "-filter_complex",
                filter_complex,
                "-map",
                "[outa]",
                "-t",
                f"{duration:.3f}",
                "-c:a",
                "pcm_s16le",
                str(output_wav),
            ]

        subprocess.run(cmd, check=True, capture_output=True)

    def _write_concat_file(self, timeline: Timeline, concat_txt: Path):
        """Write FFmpeg concat demuxer file for scene still images."""
        lines = []
        items = getattr(timeline, "beats", None) or getattr(timeline, "scenes", [])
        for item in items:
            img_path = item.image_path.resolve().as_posix()
            lines.append(f"file '{img_path}'")
            lines.append(f"duration {item.duration:.3f}")

        # The last image must be repeated once without duration according to concat demuxer spec
        if items:
            last_img = items[-1].image_path.resolve().as_posix()
            lines.append(f"file '{last_img}'")

        with open(concat_txt, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def _render_final_mp4(
        self,
        concat_file_path: Path,
        master_audio_path: Path,
        ass_path: Path,
        total_duration: float,
        output_mp4: Path,
    ):
        """Execute final FFmpeg render pass combining video, ASS subtitles, and master audio."""
        escaped_ass = escape_ffmpeg_filter_path(ass_path)
        video_cfg = config.video

        # Video filter: set fps to 30, scale to 1080x1920, burn ASS subtitles
        vf_string = f"fps=30,scale=1080:1920,ass='{escaped_ass}'"

        encoder_args = build_video_encoder_args(self.ffmpeg_bin, video_cfg, default_preset="fast")

        cmd = [
            self.ffmpeg_bin,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_file_path),
            "-i",
            str(master_audio_path),
            "-vf",
            vf_string,
            *encoder_args,
            "-c:a",
            video_cfg.get("audio_codec", "aac"),
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-t",
            f"{total_duration:.3f}",
            str(output_mp4),
        ]

        logger.info("Executing final FFmpeg render pass...")
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        if res.returncode != 0:
            logger.error("FFmpeg render failed:\nSTDOUT:\n%s\nSTDERR:\n%s", res.stdout, res.stderr)
            raise RuntimeError(f"FFmpeg render returned error code {res.returncode}:\n{res.stderr[-1000:]}")

    def _cleanup_temp_dir(self, temp_dir: Path):
        """Clean up temporary render artifacts."""
        if not temp_dir.exists():
            return
        for item in temp_dir.iterdir():
            try:
                if item.is_file():
                    item.unlink()
            except Exception:
                pass
        try:
            temp_dir.rmdir()
        except Exception:
            pass
