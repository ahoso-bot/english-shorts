"""Phase-separated calm Pomodoro audio builder (separate Focus vs Break soundscapes + gentle chimes).

Never falls back to the energetic Shorts BGM folder (`assets/bgm/`).
Resolution priority for Focus / Break soundscapes:
  1. Explicit keyword/filename override (`focus_bgm` / `break_bgm`) across `assets/pomodoro_bgm/` & `assets/pomodoro_ambient/`
  2. Dedicated phase subfolder: `assets/pomodoro_bgm/focus/` or `assets/pomodoro_bgm/break/`
  3. Dedicated Pomodoro BGM folder: `assets/pomodoro_bgm/`
  4. Newly added calm nature/noise folder: `assets/pomodoro_ambient/` (ensuring Focus != Break!)
"""

import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from src.bgm_selector import SUPPORTED_AUDIO_EXTS
from src.config import config
from src.pomodoro.planner import PhaseSegment, PomodoroPlan

logger = logging.getLogger(__name__)


@dataclass
class NowPlayingSlot:
    start_sec: float
    end_sec: float
    track_name: str
    file_path: Path


def format_track_display_name(path: Path) -> str:
    """Turn raw Pixabay/Mixkit filenames into clean display titles."""
    stem = path.stem
    stem = re.sub(r"^TEST_", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"_BigSoundBank\.com$", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"\(ID\s*\d+\)", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"^mixkit-", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"^VSQSE_\d+_", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"^\d{5,}-", "", stem)
    stem = re.sub(r"-\d{3,}$", "", stem)
    stem = re.sub(r"quot", " ", stem, flags=re.IGNORECASE)
    stem = re.sub(r"royalty[-_ ]free", "", stem, flags=re.IGNORECASE)
    stem = stem.replace("_", " ").replace("-", " ")
    cleaned = re.sub(r"\s+", " ", stem).strip().title()
    return cleaned[:48] if cleaned else path.stem


def _list_audio_files(folder: Path) -> List[Path]:
    if not folder.exists():
        return []
    return sorted(
        [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_AUDIO_EXTS],
        key=lambda p: p.name.lower(),
    )


def _match_by_keyword(files: List[Path], keyword: str) -> Optional[Path]:
    if not keyword:
        return None
    cand = Path(keyword)
    if cand.exists():
        return cand
    kw = keyword.strip().lower()
    for f in files:
        if f.name.lower() == kw or kw in f.name.lower():
            return f
    return None


def probe_audio_duration(path: Path) -> float:
    """Fast sub-millisecond audio duration probe via mutagen, with ffprobe fallback."""
    try:
        from mutagen import File as MutagenFile

        mf = MutagenFile(str(path))
        if mf is not None and getattr(mf, "info", None) and getattr(mf.info, "length", 0) > 0:
            return max(0.1, float(mf.info.length))
    except Exception:
        pass

    cmd = [
        config.ffprobe_path,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return max(0.1, float(res.stdout.strip()))


def resolve_phase_track_pools(
    plan: PomodoroPlan,
    bgm_dir: Optional[Path] = None,
    ambient_dir: Optional[Path] = None,
    focus_override: Optional[str] = None,
    break_override: Optional[str] = None,
) -> Tuple[List[Path], List[Path]]:
    """Resolve ordered calm track pools for Focus and Break phases (never using energetic Shorts BGM)."""
    pomo_bgm_root = Path(bgm_dir) if bgm_dir else (config.assets_dir / "pomodoro_bgm")
    pomo_amb_root = Path(ambient_dir) if ambient_dir else (config.assets_dir / "pomodoro_ambient")

    focus_sub = _list_audio_files(pomo_bgm_root / "focus")
    break_sub = _list_audio_files(pomo_bgm_root / "break")
    general_bgm = _list_audio_files(pomo_bgm_root)
    ambient_files = _list_audio_files(pomo_amb_root)

    all_candidates = focus_sub + break_sub + general_bgm + ambient_files
    ep_idx = max(0, (plan.episode or 1) - 1)

    f_kw = (focus_override or plan.focus_bgm or "").strip()
    f_exact = _match_by_keyword(all_candidates, f_kw)
    if f_exact:
        focus_pool = [f_exact]
    else:
        raw_f = focus_sub or general_bgm or ambient_files
        if raw_f:
            off = ep_idx % len(raw_f)
            focus_pool = raw_f[off:] + raw_f[:off]
        else:
            focus_pool = []

    b_kw = (break_override or plan.break_bgm or "").strip()
    b_exact = _match_by_keyword(all_candidates, b_kw)
    if b_exact:
        if focus_pool and len(focus_pool) == 1 and b_exact.resolve() == focus_pool[0].resolve():
            others = [p for p in all_candidates if p.resolve() != focus_pool[0].resolve()]
            b_exact = _match_by_keyword(others, b_kw) or (others[0] if others else b_exact)
        break_pool = [b_exact]
    else:
        raw_b = break_sub or general_bgm or ambient_files
        if raw_b:
            distinct_b = [p for p in raw_b if not focus_pool or p.resolve() != focus_pool[0].resolve()]
            base_b = distinct_b or raw_b
            off = ep_idx % len(base_b)
            break_pool = base_b[off:] + base_b[:off]
        else:
            break_pool = []

    return focus_pool, break_pool


def resolve_phase_tracks(
    plan: PomodoroPlan,
    bgm_dir: Optional[Path] = None,
    ambient_dir: Optional[Path] = None,
    focus_override: Optional[str] = None,
    break_override: Optional[str] = None,
) -> Tuple[Optional[Path], Optional[Path]]:
    """Backwards-compatible helper returning the primary Focus and Break track."""
    f_pool, b_pool = resolve_phase_track_pools(plan, bgm_dir, ambient_dir, focus_override, break_override)
    return (f_pool[0] if f_pool else None), (b_pool[0] if b_pool else None)


def discover_ambient_track(
    ambient_dir: Optional[Path] = None,
    ambient_override: Optional[str] = None,
    episode: Optional[int] = None,
) -> Optional[Path]:
    """Optional extra ambient layer (only used if ambient_volume > 0)."""
    if ambient_override and ambient_override.strip().lower() in ("none", "off", "false"):
        return None
    target = Path(ambient_dir) if ambient_dir else (config.assets_dir / "pomodoro_ambient")
    files = _list_audio_files(target)
    if not files:
        return None
    if ambient_override:
        matched = _match_by_keyword(files, ambient_override)
        if matched:
            return matched
    if episode is not None and episode >= 1:
        return files[(episode - 1) % len(files)]
    return files[0]


class PomodoroAudioBuilder:
    """Builds 48kHz stereo master audio with distinct Focus/Break soundscapes and soft chimes."""

    def __init__(self, transition_fade_sec: float = 2.0):
        self.ffmpeg_bin = config.ffmpeg_path
        self.transition_fade_sec = transition_fade_sec

    def _render_phase_segment_wav(
        self,
        track: Optional[Path],
        duration_sec: int,
        volume: float,
        fade_in: float,
        fade_out: float,
        out_wav: Path,
    ):
        dur = max(0.5, float(duration_sec))
        if not track or not track.exists():
            subprocess.run(
                [
                    self.ffmpeg_bin,
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    f"anullsrc=channel_layout=stereo:sample_rate=48000:duration={dur:.3f}",
                    "-c:a",
                    "pcm_s16le",
                    str(out_wav),
                ],
                check=True,
                capture_output=True,
            )
            return

        fi = min(fade_in, dur / 3.0)
        fo = min(fade_out, dur / 3.0)
        fo_st = max(0.0, dur - fo)

        # Gentle warmth rolloff on raw noise/water tracks; loudness normalization on music tracks
        name_low = track.name.lower()
        is_nature_noise = any(k in name_low for k in ("noise", "rain", "waterfal", "wave", "campfire"))
        tone_filter = "lowpass=f=7200," if is_nature_noise else "loudnorm=I=-18:TP=-2.0:LRA=11,"

        af = (
            f"atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
            f"aformat=sample_rates=48000:channel_layouts=stereo,"
            f"{tone_filter}"
            f"volume={volume:.3f},"
            f"afade=t=in:st=0:d={fi:.2f},"
            f"afade=t=out:st={fo_st:.2f}:d={fo:.2f}"
        )
        subprocess.run(
            [
                self.ffmpeg_bin,
                "-y",
                "-stream_loop",
                "-1",
                "-i",
                str(track),
                "-af",
                af,
                "-t",
                f"{dur:.3f}",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(out_wav),
            ],
            check=True,
            capture_output=True,
        )

    def _render_binaural_segment_wav(
        self,
        phase: str,
        duration_sec: int,
        fade_in: float,
        fade_out: float,
        out_wav: Path,
    ):
        """Synthesize gentle phase-specific stereo binaural beats (Focus: 10Hz Alpha, Break: 6Hz Theta)."""
        dur = max(0.5, float(duration_sec))
        fi = min(fade_in, dur / 3.0)
        fo = min(fade_out, dur / 3.0)
        fo_st = max(0.0, dur - fo)

        if phase == "break":
            # 6Hz Theta (deep rest & memory consolidation): L=180Hz, R=186Hz
            fl, fr, amp = 180.0, 186.0, 0.030
        else:
            # 10Hz Alpha (calm deep focus): L=200Hz, R=210Hz
            fl, fr, amp = 200.0, 210.0, 0.032

        expr = f"{amp}*sin(2*PI*{fl}*t)|{amp}*sin(2*PI*{fr}*t)"
        af = f"afade=t=in:st=0:d={fi:.2f},afade=t=out:st={fo_st:.2f}:d={fo:.2f}"
        subprocess.run(
            [
                self.ffmpeg_bin,
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"aevalsrc='{expr}':s=48000:c=stereo:d={dur:.3f}",
                "-af",
                af,
                "-t",
                f"{dur:.3f}",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(out_wav),
            ],
            check=True,
            capture_output=True,
        )

    def _concat_wavs(self, wavs: List[Path], out_wav: Path, work_dir: Path, list_name: str = "segments_concat.txt"):
        concat_list = work_dir / list_name
        lines = [f"file '{w.resolve().as_posix()}'" for w in wavs]
        concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")
        subprocess.run(
            [
                self.ffmpeg_bin,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c:a",
                "pcm_s16le",
                str(out_wav),
            ],
            check=True,
            capture_output=True,
        )

    def _synthesize_quote_tts(self, plan: PomodoroPlan, work_dir: Path) -> List[Tuple[float, Path, float, bool]]:
        """Generate optional calm English TTS for break quotes."""
        if not plan.speak_quotes or not plan.break_quotes:
            return []

        from src.tts.english_tts import EnglishTTS

        tts = EnglishTTS(rate="-6%")
        clips: List[Tuple[float, Path, float, bool]] = []
        tts_dir = work_dir / "quote_tts"
        tts_dir.mkdir(parents=True, exist_ok=True)

        for idx, q in enumerate(plan.break_quotes):
            out_mp3 = tts_dir / f"quote_{idx:03d}_{q.quote_id}.mp3"
            try:
                tts.synthesize(q.quote, out_mp3)
                if out_mp3.exists():
                    clips.append((float(q.start_sec) + 2.5, out_mp3, 0.78, False))
            except Exception as e:
                logger.warning("Quote TTS skipped for %s: %s", q.quote_id, e)
        return clips

    def _mix_overlay_events(
        self,
        base_wav: Path,
        events: List[Tuple[float, Path, float, bool]],
        duck_windows: List[Tuple[float, float]],
        total_duration_sec: int,
        work_dir: Path,
        out_wav: Path,
    ):
        """Overlay countdown SFX and optional TTS onto base track, ducking BGM during countdown windows."""
        if not events:
            if base_wav != out_wav:
                subprocess.run([self.ffmpeg_bin, "-y", "-i", str(base_wav), "-c:a", "copy", str(out_wav)], check=True, capture_output=True)
            return

        chunk_size = 16
        overlay_chunks: List[Path] = []
        for idx in range(0, len(events), chunk_size):
            batch = events[idx : idx + chunk_size]
            c_wav = work_dir / f"overlay_chunk_{idx // chunk_size:03d}.wav"
            cmd = [self.ffmpeg_bin, "-y"]
            fparts = []
            labels = []
            for j, (t_sec, p, vol, soften) in enumerate(batch):
                cmd.extend(["-i", str(p)])
                delay_ms = max(0, int(round(t_sec * 1000)))
                tone = "lowpass=f=2800,afade=t=in:st=0:d=0.04," if soften else ""
                fparts.append(
                    f"[{j}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                    f"{tone}volume={vol:.3f},adelay={delay_ms}|{delay_ms}[ev{j}]"
                )
                labels.append(f"[ev{j}]")
            fstr = ";".join(fparts) + ";" + "".join(labels) + f"amix=inputs={len(batch)}:dropout_transition=0:normalize=0[outa]"
            cmd.extend([
                "-filter_complex",
                fstr,
                "-map",
                "[outa]",
                "-t",
                f"{total_duration_sec:.3f}",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(c_wav),
            ])
            subprocess.run(cmd, check=True, capture_output=True)
            overlay_chunks.append(c_wav)

        cmd = [self.ffmpeg_bin, "-y", "-i", str(base_wav)]
        if duck_windows:
            cond = "+".join(f"between(t,{s:.2f},{e:.2f})" for s, e in duck_windows)
            base_filter = f"[0:a]volume='if({cond},0.28,1.0)':eval=frame[base_ducked];"
            labels = ["[base_ducked]"]
        else:
            base_filter = ""
            labels = ["[0:a]"]

        for k, cw in enumerate(overlay_chunks, start=1):
            cmd.extend(["-i", str(cw)])
            labels.append(f"[{k}:a]")

        fstr = base_filter + "".join(labels) + f"amix=inputs={len(labels)}:dropout_transition=0:normalize=0,alimiter=limit=0.95[final]"
        cmd.extend([
            "-filter_complex",
            fstr,
            "-map",
            "[final]",
            "-t",
            f"{total_duration_sec:.3f}",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ])
        subprocess.run(cmd, check=True, capture_output=True)

    def _render_phase_playlist_wav(
        self,
        pool: List[Path],
        start_idx: int,
        seg_start_sec: int,
        duration_sec: int,
        volume: float,
        fade_in: float,
        fade_out: float,
        work_dir: Path,
        out_wav: Path,
    ) -> Tuple[List[NowPlayingSlot], int]:
        """Render a phase segment cycling through multiple tracks with smooth 3s crossfades & loudnorm."""
        if not pool or len(pool) == 1:
            chosen = pool[0] if pool else None
            self._render_phase_segment_wav(chosen, duration_sec, volume, fade_in, fade_out, out_wav)
            slots = [NowPlayingSlot(float(seg_start_sec), float(seg_start_sec + duration_sec), format_track_display_name(chosen), chosen)] if chosen else []
            return slots, start_idx + 1

        # Pick enough tracks in rotation to cover `duration_sec`
        durations = {p: probe_audio_duration(p) for p in pool}
        chosen_tracks: List[Path] = []
        slots: List[NowPlayingSlot] = []
        xfade = 3.0
        cur_local = 0.0
        idx_cursor = start_idx
        target = float(duration_sec) + 2.0

        while cur_local < target:
            tr = pool[idx_cursor % len(pool)]
            idx_cursor += 1
            d_tr = durations[tr]
            ov = xfade if (chosen_tracks and d_tr > xfade * 2.5) else 0.0
            s_loc = max(0.0, cur_local - ov)
            e_loc = s_loc + d_tr
            chosen_tracks.append(tr)
            slots.append(
                NowPlayingSlot(
                    start_sec=float(seg_start_sec) + s_loc,
                    end_sec=float(seg_start_sec) + min(float(duration_sec), e_loc),
                    track_name=format_track_display_name(tr),
                    file_path=tr,
                )
            )
            cur_local = e_loc

        if len(chosen_tracks) == 1:
            self._render_phase_segment_wav(chosen_tracks[0], duration_sec, volume, fade_in, fade_out, out_wav)
            return slots, idx_cursor

        # Stitch tracks with 3s crossfade + loudness normalization in one FFmpeg graph (batch if >10)
        cmd = [self.ffmpeg_bin, "-y"]
        for p in chosen_tracks:
            cmd.extend(["-i", str(p)])

        fparts = []
        for i, p in enumerate(chosen_tracks):
            nlow = p.name.lower()
            is_noise = any(k in nlow for k in ("noise", "rain", "waterfal", "wave", "campfire"))
            tone = "lowpass=f=7200" if is_noise else "loudnorm=I=-18:TP=-2.0:LRA=11"
            fparts.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,{tone}[t{i}]")

        prev = "t0"
        for i in range(1, len(chosen_tracks)):
            out_lbl = f"cf{i}"
            fparts.append(f"[{prev}][t{i}]acrossfade=d={xfade:.2f}:c1=tri:c2=tri[{out_lbl}]")
            prev = out_lbl

        dur = max(0.5, float(duration_sec))
        fi = min(fade_in, dur / 3.0)
        fo = min(fade_out, dur / 3.0)
        fo_st = max(0.0, dur - fo)
        fparts.append(
            f"[{prev}]atrim=0:{dur:.3f},asetpts=PTS-STARTPTS,"
            f"volume={volume:.3f},afade=t=in:st=0:d={fi:.2f},afade=t=out:st={fo_st:.2f}:d={fo:.2f}[segout]"
        )

        cmd.extend([
            "-filter_complex",
            ";".join(fparts),
            "-map",
            "[segout]",
            "-t",
            f"{dur:.3f}",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ])
        subprocess.run(cmd, check=True, capture_output=True)
        return slots, idx_cursor

    def build_master_audio(
        self,
        plan: PomodoroPlan,
        work_dir: Path,
        output_wav: Path,
        bgm_dir: Optional[Path] = None,
        ambient_dir: Optional[Path] = None,
        ambient_override: Optional[str] = None,
        focus_bgm_override: Optional[str] = None,
        break_bgm_override: Optional[str] = None,
    ) -> List[NowPlayingSlot]:
        """Build final 48kHz stereo WAV with multi-track Focus/Break crossfades and zero-IO inline binaural."""
        work_dir.mkdir(parents=True, exist_ok=True)
        focus_pool, break_pool = resolve_phase_track_pools(
            plan=plan,
            bgm_dir=bgm_dir,
            ambient_dir=ambient_dir,
            focus_override=focus_bgm_override,
            break_override=break_bgm_override,
        )
        focus_track = focus_pool[0] if focus_pool else None
        logger.info(
            "Phase audio pools | Focus=%d track(s) (%s) | Break=%d track(s) (%s)",
            len(focus_pool),
            focus_pool[0].name if focus_pool else "None",
            len(break_pool),
            break_pool[0].name if break_pool else "None",
        )

        seg_wavs: List[Path] = []
        playlist: List[NowPlayingSlot] = []
        focus_cursor = 0
        break_cursor = 0

        for idx, seg in enumerate(plan.segments):
            seg_wav = work_dir / f"phase_{idx:03d}_{seg.phase}.wav"
            if seg.phase == "break":
                slots, break_cursor = self._render_phase_playlist_wav(
                    pool=break_pool,
                    start_idx=break_cursor,
                    seg_start_sec=seg.start_sec,
                    duration_sec=seg.duration_sec,
                    volume=plan.bgm_volume * 0.95,
                    fade_in=self.transition_fade_sec,
                    fade_out=self.transition_fade_sec,
                    work_dir=work_dir,
                    out_wav=seg_wav,
                )
            elif seg.phase == "intro":
                slots, _ = self._render_phase_playlist_wav(
                    pool=focus_pool[:1],
                    start_idx=0,
                    seg_start_sec=seg.start_sec,
                    duration_sec=seg.duration_sec,
                    volume=plan.bgm_volume * 0.72,
                    fade_in=self.transition_fade_sec,
                    fade_out=self.transition_fade_sec,
                    work_dir=work_dir,
                    out_wav=seg_wav,
                )
            else:
                slots, focus_cursor = self._render_phase_playlist_wav(
                    pool=focus_pool,
                    start_idx=focus_cursor,
                    seg_start_sec=seg.start_sec,
                    duration_sec=seg.duration_sec,
                    volume=plan.bgm_volume,
                    fade_in=self.transition_fade_sec,
                    fade_out=self.transition_fade_sec,
                    work_dir=work_dir,
                    out_wav=seg_wav,
                )
            seg_wavs.append(seg_wav)
            playlist.extend(slots)

        base_wav = work_dir / "phases_master.wav"
        self._concat_wavs(seg_wavs, base_wav, work_dir, list_name="segments_concat.txt")

        amb_path: Optional[Path] = None
        if plan.ambient_volume > 0:
            cand_amb = discover_ambient_track(
                ambient_dir=ambient_dir,
                ambient_override=ambient_override,
                episode=plan.episode,
            )
            if cand_amb and (not focus_track or cand_amb.resolve() != focus_track.resolve()):
                amb_path = cand_amb
                logger.info("Layering gentle ambient bed: %s (vol=%.2f)", amb_path.name, plan.ambient_volume)

        overlay_events: List[Tuple[float, Path, float, bool]] = [
            (ev.time_sec, ev.sfx_path, ev.volume, ev.kind != "countdown")
            for ev in plan.sfx_events
            if ev.sfx_path.exists()
        ]
        duck_windows: List[Tuple[float, float]] = [
            (max(0.0, ev.time_sec - 0.2), min(float(plan.total_duration_sec), ev.time_sec + 4.8))
            for ev in plan.sfx_events
            if ev.kind == "countdown" and ev.sfx_path.exists()
        ]
        overlay_events.extend(self._synthesize_quote_tts(plan, work_dir))

        self._mix_final_single_pass(
            plan=plan,
            base_wav=base_wav,
            ambient_path=amb_path,
            ambient_volume=plan.ambient_volume,
            events=overlay_events,
            duck_windows=duck_windows,
            total_duration_sec=plan.total_duration_sec,
            work_dir=work_dir,
            out_wav=output_wav,
        )
        return playlist

    def _build_inline_binaural_expr(self, plan: PomodoroPlan) -> str:
        """Build a zero-disk-IO stereo aevalsrc expression switching 10Hz Alpha (Focus) <-> 6Hz Theta (Break)."""
        break_conds = [f"between(t,{seg.start_sec},{seg.end_sec})" for seg in plan.segments if seg.phase == "break"]
        if break_conds:
            b_cond = "+".join(break_conds)
            left = f"if({b_cond},0.030*sin(2*PI*180*t),0.032*sin(2*PI*200*t))"
            right = f"if({b_cond},0.030*sin(2*PI*186*t),0.032*sin(2*PI*210*t))"
        else:
            left = "0.032*sin(2*PI*200*t)"
            right = "0.032*sin(2*PI*210*t)"
        return f"{left}|{right}"

    def _mix_final_single_pass(
        self,
        plan: PomodoroPlan,
        base_wav: Path,
        ambient_path: Optional[Path],
        ambient_volume: float,
        events: List[Tuple[float, Path, float, bool]],
        duck_windows: List[Tuple[float, float]],
        total_duration_sec: int,
        work_dir: Path,
        out_wav: Path,
    ):
        """Single-pass FFmpeg mix of base music, zero-IO inline binaural, ambient, and countdown/TTS overlays."""
        cmd = [self.ffmpeg_bin, "-y", "-i", str(base_wav)]
        filter_parts: List[str] = []
        bed_labels: List[str] = ["[0:a]"]
        in_idx = 1

        if plan.binaural:
            logger.info("Synthesizing inline zero-IO stereo binaural beats (Focus=10Hz Alpha, Break=6Hz Theta)...")
            expr = self._build_inline_binaural_expr(plan)
            fo_st = max(0.0, float(total_duration_sec) - 3.0)
            cmd.extend(["-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:c=stereo:d={total_duration_sec:.3f}"])
            filter_parts.append(f"[{in_idx}:a]afade=t=in:st=0:d=2.0,afade=t=out:st={fo_st:.2f}:d=3.0[bin]")
            bed_labels.append("[bin]")
            in_idx += 1

        if ambient_path and ambient_path.exists() and ambient_volume > 0:
            fo_st = max(0.0, float(total_duration_sec) - 3.0)
            cmd.extend(["-stream_loop", "-1", "-i", str(ambient_path)])
            filter_parts.append(
                f"[{in_idx}:a]atrim=0:{total_duration_sec:.3f},asetpts=PTS-STARTPTS,"
                f"aformat=sample_rates=48000:channel_layouts=stereo,"
                f"lowpass=f=6800,volume={ambient_volume:.3f},"
                f"afade=t=in:st=0:d=2.0,afade=t=out:st={fo_st:.2f}:d=3.0[amb]"
            )
            bed_labels.append("[amb]")
            in_idx += 1

        # Combine bed tracks and apply countdown ducking in one step
        if len(bed_labels) > 1:
            filter_parts.append(f"{''.join(bed_labels)}amix=inputs={len(bed_labels)}:dropout_transition=0:normalize=0[bed_raw]")
            bed_cur = "[bed_raw]"
        else:
            bed_cur = bed_labels[0]

        if duck_windows:
            cond = "+".join(f"between(t,{s:.2f},{e:.2f})" for s, e in duck_windows)
            filter_parts.append(f"{bed_cur}volume='if({cond},0.28,1.0)':eval=frame[bed_ducked]")
            final_labels = ["[bed_ducked]"]
        else:
            final_labels = [bed_cur]

        # Add overlay events directly if <= 14 (covers 1-2h Pomodoro easily!), else pre-mix chunks
        if len(events) <= 14:
            for j, (t_sec, p, vol, soften) in enumerate(events):
                cmd.extend(["-i", str(p)])
                delay_ms = max(0, int(round(t_sec * 1000)))
                tone = "lowpass=f=2800,afade=t=in:st=0:d=0.04," if soften else ""
                filter_parts.append(
                    f"[{in_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                    f"{tone}volume={vol:.3f},adelay={delay_ms}|{delay_ms}[ev{j}]"
                )
                final_labels.append(f"[ev{j}]")
                in_idx += 1
        elif events:
            ov_wav = work_dir / "overlays_all.wav"
            self._mix_overlay_events(base_wav, events, duck_windows, total_duration_sec, work_dir, ov_wav)
            cmd.extend(["-i", str(ov_wav)])
            final_labels = [f"[{in_idx}:a]"]
            in_idx += 1

        if len(final_labels) > 1:
            filter_parts.append(
                f"{''.join(final_labels)}amix=inputs={len(final_labels)}:dropout_transition=0:normalize=0,alimiter=limit=0.95[final]"
            )
            map_lbl = "[final]"
        else:
            filter_parts.append(f"{final_labels[0]}alimiter=limit=0.95[final]")
            map_lbl = "[final]"

        cmd.extend([
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            map_lbl,
            "-t",
            f"{total_duration_sec:.3f}",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ])
        subprocess.run(cmd, check=True, capture_output=True)
