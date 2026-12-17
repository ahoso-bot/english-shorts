"""Common Test English Listening YouTube Shorts Producer (1080x1920, 30fps).

Supports single blueprint (--blueprint) or batch array (--batch) mass production:
- Monochrome Magazine Editorial aesthetic (#F4F2EC paper, #141414 ink, #B83227 stamp)
- Gemini 3.8 Flash TTS (Charon / Aoede / Orus) with polite pacing & retry + Edge-TTS fallback
- Local VOICEVOX (青山龍星 speaker 13) kept warm across the entire batch
- Automatic BGM ducking during English listening + no bell chime on reveal
- Fast static-frame byte caching for 3x faster 30fps MP4 encoding
- Automatic YouTube Shorts metadata export (output/metadata/meta_<id>.txt)
"""

import argparse
import base64
import csv
import json
import logging
import math
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.bgm_selector import BGMSelector, get_bgm_volume
from src.config import config
from src.tts.english_tts import EnglishTTS
from src.tts.voicevox_tts import VoicevoxTTS
from src.visuals.background import HEIGHT, WIDTH, get_font

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("listening_short")

PAPER_BG = (244, 242, 236)       # #F4F2EC
PAPER_CARD = (236, 233, 225)     # #ECE9E1
INK_BLACK = (20, 20, 20)         # #141414
INK_SOFT = (64, 61, 56)          # #403D38
INK_MUTED = (128, 124, 116)      # #807C74
HAIRLINE = (204, 198, 188)       # #CCC6BC
STAMP_RED = (184, 50, 39)        # #B83227
WHITE = (255, 255, 255)

FPS = 30
CIRCLED = {1: "①", 2: "②", 3: "③", 4: "④"}


@dataclass
class AudioClip:
    path: Path
    start: float
    duration: float
    volume: float = 1.0
    label: str = ""


def probe_duration(media_path: Path) -> float:
    cmd = [
        config.ffprobe_path,
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return float(out)


def ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - pow(1.0 - x, 3)


def fit_font(text: str, font_type: str, max_width: int, start_size: int, min_size: int = 22, bold: bool = True) -> ImageFont.FreeTypeFont:
    size = start_size
    while size >= min_size:
        f = get_font(font_type, size=size, bold=bold)
        bb = f.getbbox(text)
        if (bb[2] - bb[0]) <= max_width:
            return f
        size -= 2
    return get_font(font_type, size=min_size, bold=bold)


def wrap_text(text: str, font: ImageFont.FreeTypeFont, max_width: int, max_lines: int = 4) -> List[str]:
    text = " ".join(text.strip().split())
    if not text:
        return []
    is_ascii = all(ord(c) < 128 or c in "“”‘’—…→" for c in text)
    lines: List[str] = []
    if is_ascii:
        words = text.split(" ")
        cur = ""
        for w in words:
            cand = f"{cur} {w}".strip()
            if font.getbbox(cand)[2] - font.getbbox(cand)[0] <= max_width or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = w
                if len(lines) >= max_lines - 1:
                    break
        if cur:
            used_words = sum(len(l.split(" ")) for l in lines)
            rem = " ".join(words[used_words:])
            if rem and len(lines) < max_lines:
                lines.append(rem)
    else:
        cur = ""
        for ch in text:
            cand = cur + ch
            if font.getbbox(cand)[2] - font.getbbox(cand)[0] <= max_width or not cur:
                cur = cand
            else:
                lines.append(cur)
                cur = ch
                if len(lines) >= max_lines:
                    break
        if cur and len(lines) < max_lines:
            lines.append(cur)
    return lines[:max_lines]


def draw_centered_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    cx: int,
    y: int,
    font: ImageFont.FreeTypeFont,
    fill: Tuple[int, int, int],
) -> int:
    bb = font.getbbox(text)
    tw = bb[2] - bb[0]
    th = bb[3] - bb[1]
    draw.text((cx - tw // 2 - bb[0], y - bb[1]), text, font=font, fill=fill)
    return th


def build_base_canvas() -> Image.Image:
    img = Image.new("RGB", (WIDTH, HEIGHT), PAPER_BG)
    draw = ImageDraw.Draw(img)
    draw.rectangle([24, 24, WIDTH - 24, HEIGHT - 24], outline=HAIRLINE, width=2)
    draw.rectangle([34, 34, WIDTH - 34, HEIGHT - 34], outline=INK_BLACK, width=3)
    return img


def prepare_illustration(image_path: Path, box_w: int = 964) -> Tuple[Image.Image, int, int]:
    src = Image.open(image_path).convert("RGB")
    sw, sh = src.size
    target_w = box_w
    target_h = int(round(sh * (target_w / sw)))
    resized = src.resize((target_w, target_h), Image.Resampling.LANCZOS)
    return resized, target_w, target_h


def make_highlighted_illustration(base_illus: Image.Image, answer_idx: int) -> Image.Image:
    w, h = base_illus.size
    mid_x, mid_y = w // 2, h // 2
    quads = {
        1: (0, 0, mid_x, mid_y),
        2: (mid_x, 0, w, mid_y),
        3: (0, mid_y, mid_x, h),
        4: (mid_x, mid_y, w, h),
    }
    rgba = base_illus.convert("RGBA")
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    for q_idx, rect in quads.items():
        if q_idx != answer_idx:
            odraw.rectangle(rect, fill=(244, 242, 236, 155))
    combined = Image.alpha_composite(rgba, overlay).convert("RGB")
    draw = ImageDraw.Draw(combined)

    ax1, ay1, ax2, ay2 = quads[answer_idx]
    draw.rectangle([ax1 + 4, ay1 + 4, ax2 - 4, ay2 - 4], outline=STAMP_RED, width=9)

    badge_font = get_font("ja", size=34, bold=True)
    badge_text = f"正解 {CIRCLED[answer_idx]}"
    bb = badge_font.getbbox(badge_text)
    bw = (bb[2] - bb[0]) + 34
    bh = (bb[3] - bb[1]) + 20
    bx = ax2 - bw - 16
    by = ay1 + 16
    draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=8, fill=STAMP_RED)
    draw.text((bx + 17 - bb[0], by + 10 - bb[1]), badge_text, font=badge_font, fill=WHITE)
    return combined


class GeminiEnglishTTS:
    """Natural expressive English TTS powered by Gemini 3.8 Flash TTS (direct REST, never hangs)."""

    API_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"

    VOICE_PROFILES = {
        "man": (
            "Charon",
            "natural, polite male speaker in an English listening test, clear American English, steady natural pace",
        ),
        "woman": (
            "Aoede",
            "natural, friendly female speaker in an English listening test, clear American English, steady natural pace",
        ),
        "question": (
            "Orus",
            "calm, clear, neutral English listening exam announcer reading the question",
        ),
    }

    def __init__(self, model: str = "gemini-3.8-flash-tts"):
        keys: List[Tuple[str, str]] = []
        for env_name in ["GEMINI_API_KEY", "GEMINI_API_KEY2", "GEMINI_API_KEY3"]:
            val = (os.getenv(env_name) or "").strip()
            if val:
                keys.append((env_name, val))
        if not keys:
            raise RuntimeError("No GEMINI_API_KEY* found in environment or .env")
        models = [model] + ([m for m in ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"] if m != model])
        # Build ordered pool of (key_name, api_key, model)
        self.pool: List[Tuple[str, str, str]] = [
            (kname, kval, m) for (kname, kval) in keys for m in models
        ]
        self.pool_idx = 0
        self.model = self.pool[0][2]
        self._last_call_ts = 0.0

    def _current(self) -> Tuple[str, str, str]:
        return self.pool[self.pool_idx]

    def _post_tts(self, payload: Dict[str, Any], output_path: Path, tag: str) -> Path:
        elapsed = time.time() - self._last_call_ts
        if elapsed < 15.0:
            time.sleep(15.0 - elapsed)

        last_err: Optional[Exception] = None
        for attempt in range(10):
            kname, api_key, cur_model = self._current()
            payload["model"] = cur_model
            cur_tag = f"{kname}/{cur_model}"
            try:
                self._last_call_ts = time.time()
                data_bytes = json.dumps(payload).encode("utf-8")
                req = urllib.request.Request(
                    self.API_URL,
                    data=data_bytes,
                    headers={
                        "x-goog-api-key": api_key,
                        "Content-Type": "application/json",
                    },
                )
                with urllib.request.urlopen(req, timeout=60) as resp:
                    obj = json.loads(resp.read().decode("utf-8"))
                audio_b64 = None
                for step in obj.get("steps", []):
                    if step.get("type") == "model_output":
                        for part in step.get("content", []):
                            if part.get("type") == "audio" and part.get("data"):
                                audio_b64 = part["data"]
                if not audio_b64:
                    raise RuntimeError(f"Gemini TTS returned no audio payload for {cur_tag}")
                output_path.parent.mkdir(parents=True, exist_ok=True)
                output_path.write_bytes(base64.b64decode(audio_b64))
                logger.info("Generated Gemini TTS (%s): %s", cur_tag, output_path.name)
                return output_path
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", errors="ignore")[:400]
                last_err = RuntimeError(f"HTTP {e.code} ({cur_tag}): {body}")
                if e.code == 429 and "per day" in body.lower():
                    if self.pool_idx + 1 < len(self.pool):
                        self.pool_idx += 1
                        nxt = self._current()
                        self.model = nxt[2]
                        logger.warning("Daily limit hit on %s; switching to %s/%s!", cur_tag, nxt[0], nxt[2])
                        continue
                    raise last_err
                wait_s = 22 if e.code == 429 else 10 * min(3, attempt + 1)
                logger.warning("Gemini TTS %s HTTP %d (attempt %d/10); waiting %ds...", cur_tag, e.code, attempt + 1, wait_s)
                time.sleep(wait_s)
            except Exception as err:
                last_err = err
                wait_s = 12 * min(3, attempt + 1)
                logger.warning("Gemini TTS %s error (%s, attempt %d/10); waiting %ds...", cur_tag, err, attempt + 1, wait_s)
                time.sleep(wait_s)
        raise RuntimeError(f"Gemini TTS failed after retries: {last_err}")

    def generate(self, speaker: str, text: str, output_path: Path) -> Path:
        voice, style = self.VOICE_PROFILES.get(speaker.lower(), self.VOICE_PROFILES["question"])
        payload = {
            "model": self.model,
            "input": [{
                "type": "user_input",
                "content": [{
                    "type": "text",
                    "text": text.strip(),
                    "annotations": [{"type": "speech_metadata", "style": style}],
                }],
            }],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": [{"voice": voice}]},
            "store": False,
        }
        return self._post_tts(payload, output_path, f"{self.model}/{voice}")

    def generate_multi_speaker(self, turns: List[Dict[str, str]], output_path: Path) -> Path:
        content = []
        used_speakers = []
        for turn in turns:
            spk = turn["speaker"]
            voice, style = self.VOICE_PROFILES.get(spk.lower(), self.VOICE_PROFILES["man"])
            if spk not in [s["speaker"] for s in used_speakers]:
                used_speakers.append({"speaker": spk, "voice": voice})
            content.append({
                "type": "text",
                "text": turn["text"].strip(),
                "annotations": [{
                    "type": "speech_metadata",
                    "speaker": spk,
                    "style": style,
                }],
            })
        payload = {
            "model": self.model,
            "input": [{"type": "user_input", "content": content}],
            "response_format": {"type": "audio"},
            "generation_config": {"speech_config": {"speakers": used_speakers}},
            "store": False,
        }
        return self._post_tts(payload, output_path, f"{self.model}/multi-speaker")


def synthesize_assets(
    bp: Dict[str, Any],
    work_dir: Path,
    vv_tts_holder: Dict[str, Any],
    gemini_holder: Dict[str, Any],
    force_en_tts: bool = False,
    en_engine: str = "gemini",
) -> Dict[str, Any]:
    """Generate Japanese VOICEVOX & English TTS audio and build tight <60s timeline."""
    audio_dir = work_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    en_man = EnglishTTS(voice="en-US-BrianMultilingualNeural", rate="+0%")
    en_woman = EnglishTTS(voice="en-US-EmmaMultilingualNeural", rate="+0%")
    en_narrator = EnglishTTS(voice="en-US-AndrewMultilingualNeural", rate="+0%")

    def gen_ja(text: str, out_p: Path):
        if out_p.exists() and out_p.stat().st_size > 1000:
            return
        vv = vv_tts_holder.get("instance")
        if vv is None:
            vv = VoicevoxTTS(
                speaker_id=int(config.tts.get("voicevox_speaker_id", 13)),
                speed_scale=float(config.tts.get("voicevox_speed", 1.24)),
                pitch_scale=float(config.tts.get("voicevox_pitch", 0.0)),
                intonation_scale=float(config.tts.get("voicevox_intonation", 1.05)),
                volume_scale=float(config.tts.get("voicevox_volume", 1.05)),
            )
            vv.ensure_engine_running()
            vv_tts_holder["instance"] = vv
        vv.generate(text, out_p)

    def gen_en(spk: str, text: str, out_p: Path):
        if not force_en_tts and out_p.exists() and out_p.stat().st_size > 1000:
            return
        if en_engine == "gemini":
            gm = gemini_holder.get("instance")
            if gm is None:
                gm = GeminiEnglishTTS()
                gemini_holder["instance"] = gm
            gm.generate(spk, text, out_p)
        else:
            if spk.lower() == "man":
                en_man.generate(text, out_p)
            elif spk.lower() == "woman":
                en_woman.generate(text, out_p)
            else:
                en_narrator.generate(text, out_p)

    clips: List[AudioClip] = []
    sfx_clips: List[AudioClip] = []
    sfx_vol = float(config.sfx.get("volume", 0.28))

    def add_sfx(filename: str, start: float, vol_mult: float = 1.0):
        p = config.sfx_dir / filename
        if p.exists():
            sfx_clips.append(AudioClip(path=p, start=start, duration=probe_duration(p), volume=sfx_vol * vol_mult, label=filename))

    t = 0.12

    # --- Beat 1: Hook ---
    hook_start = 0.0
    add_sfx("Shutter 5Dm4.mp3", 0.04, 0.9)
    hook_path = audio_dir / "01_hook.wav"
    gen_ja(bp["hook_ja"], hook_path)
    hook_dur = probe_duration(hook_path)
    clips.append(AudioClip(hook_path, t, hook_dur, 1.05, "hook"))
    t += hook_dur + 0.22
    hook_end = t

    # --- Beat 2: Listening Audio ---
    listen_start = t
    dialogue_segments = []
    is_monologue = len(bp["dialogue"]) == 1
    conv_turns = [turn for turn in bp["dialogue"] if turn["speaker"].lower() != "question"]
    q_turns = [turn for turn in bp["dialogue"] if turn["speaker"].lower() == "question"]

    if en_engine == "gemini" and len(conv_turns) >= 2:
        # Multi-speaker 1-shot generation for the entire Man/Woman dialogue (5x fewer API calls & smoother flow!)
        conv_path = audio_dir / "02_dialogue_multi_gemini.wav"
        if force_en_tts or not (conv_path.exists() and conv_path.stat().st_size > 1000):
            gm = gemini_holder.get("instance")
            if gm is None:
                gm = GeminiEnglishTTS()
                gemini_holder["instance"] = gm
            gm.generate_multi_speaker(conv_turns, conv_path)
        dur = probe_duration(conv_path)
        seg_start = t
        clips.append(AudioClip(conv_path, seg_start, dur, 1.12, "dialogue_multi"))
        dialogue_segments.append({
            "index": 1,
            "total": 1 + len(q_turns),
            "speaker": "DIALOGUE",
            "is_monologue": True,
            "start": seg_start,
            "end": seg_start + dur,
        })
        t += dur + 0.30
        for q_idx, q_turn in enumerate(q_turns):
            q_path = audio_dir / f"02_question_{q_idx+1:02d}_gemini.wav"
            gen_en("Question", q_turn["text"], q_path)
            q_dur = probe_duration(q_path)
            q_start = t
            clips.append(AudioClip(q_path, q_start, q_dur, 1.12, "question"))
            dialogue_segments.append({
                "index": 2,
                "total": 2,
                "speaker": "QUESTION",
                "is_monologue": True,
                "start": q_start,
                "end": q_start + q_dur,
            })
            t += q_dur + 0.22
    else:
        for idx, turn in enumerate(bp["dialogue"]):
            spk = turn["speaker"]
            txt = turn["text"]
            ext = ".wav" if en_engine == "gemini" else ".mp3"
            out_p = audio_dir / f"02_turn_{idx+1:02d}_{spk.lower()}_{en_engine}{ext}"
            gen_en(spk, txt, out_p)
            dur = probe_duration(out_p)
            if spk.lower() == "question":
                t += 0.22
            seg_start = t
            clips.append(AudioClip(out_p, seg_start, dur, 1.12, f"turn_{idx+1}_{spk}"))
            display_spk = "LISTENING" if is_monologue else spk.upper()
            dialogue_segments.append({
                "index": idx + 1,
                "total": len(bp["dialogue"]),
                "speaker": display_spk,
                "is_monologue": is_monologue,
                "start": seg_start,
                "end": seg_start + dur,
            })
            t += dur + (0.20 if spk.lower() != "question" else 0.22)
    listen_end = t

    # --- Beat 3: 5-Second Countdown ---
    countdown_start = t
    countdown_dur = 5.0
    add_sfx("timer_5s.mp3", countdown_start, 0.95)
    t += countdown_dur
    countdown_end = t

    # --- Beat 4: Answer Reveal (NO bell chime) ---
    reveal_start = t
    reveal_path = audio_dir / "04_reveal.wav"
    gen_ja(bp["reveal_ja"], reveal_path)
    reveal_dur = probe_duration(reveal_path)
    clips.append(AudioClip(reveal_path, reveal_start + 0.08, reveal_dur, 1.05, "reveal"))
    t = reveal_start + 0.08 + reveal_dur + 0.22
    reveal_end = t

    # --- Beat 5: Explanation ---
    explain_start = t
    add_sfx("mixkit-fast-writing-3196.wav", explain_start, 0.85)
    explain_path = audio_dir / "05_explain.wav"
    gen_ja(bp["explanation_ja"], explain_path)
    explain_dur = probe_duration(explain_path)
    clips.append(AudioClip(explain_path, explain_start + 0.08, explain_dur, 1.05, "explain"))
    t = explain_start + 0.08 + explain_dur + 0.22
    explain_end = t

    # --- Beat 6: CTA ---
    cta_start = t
    add_sfx("1 Click Mouse.mp3", cta_start, 0.9)
    cta_path = audio_dir / "06_cta.wav"
    gen_ja(bp["cta_ja"], cta_path)
    cta_dur = probe_duration(cta_path)
    clips.append(AudioClip(cta_path, cta_start + 0.06, cta_dur, 1.05, "cta"))
    t = cta_start + 0.06 + cta_dur + 0.35
    total_duration = t

    return {
        "clips": clips,
        "sfx_clips": sfx_clips,
        "beats": {
            "hook": (hook_start, hook_end),
            "listen": (listen_start, listen_end),
            "countdown": (countdown_start, countdown_end),
            "reveal": (reveal_start, reveal_end),
            "explain": (explain_start, explain_end),
            "cta": (cta_start, total_duration),
        },
        "dialogue_segments": dialogue_segments,
        "total_duration": total_duration,
    }


def mix_audio(timeline: Dict[str, Any], sentence_seed: str, out_audio: Path) -> Path:
    bgm_selector = BGMSelector()
    bgm_path = bgm_selector.select(sentence=sentence_seed)
    bgm_vol = get_bgm_volume(bgm_path) if bgm_path else 0.0
    total_dur = timeline["total_duration"]
    listen_s, listen_e = timeline["beats"]["listen"]

    inputs: List[str] = []
    filter_parts: List[str] = []
    mix_labels: List[str] = []

    idx = 0
    if bgm_path and bgm_path.exists():
        inputs += ["-stream_loop", "-1", "-i", str(bgm_path)]
        duck_expr = f"if(between(t,{listen_s:.2f},{listen_e:.2f}),{bgm_vol * 0.10:.4f},{bgm_vol:.4f})"
        fade_out_start = max(0.0, total_dur - 1.0)
        filter_parts.append(
            f"[{idx}:a]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,"
            f"volume='{duck_expr}':eval=frame,"
            f"afade=t=in:st=0:d=0.35,afade=t=out:st={fade_out_start:.3f}:d=1.0[bgm]"
        )
        mix_labels.append("[bgm]")
        idx += 1

    for c_i, clip in enumerate(timeline["clips"]):
        inputs += ["-i", str(clip.path)]
        ms = int(round(clip.start * 1000))
        lbl = f"v{c_i}"
        filter_parts.append(
            f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,"
            f"volume={clip.volume:.3f},adelay={ms}|{ms}[{lbl}]"
        )
        mix_labels.append(f"[{lbl}]")
        idx += 1

    for s_i, clip in enumerate(timeline["sfx_clips"]):
        inputs += ["-i", str(clip.path)]
        ms = int(round(clip.start * 1000))
        lbl = f"s{s_i}"
        filter_parts.append(
            f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,"
            f"volume={clip.volume:.3f},adelay={ms}|{ms}[{lbl}]"
        )
        mix_labels.append(f"[{lbl}]")
        idx += 1

    n_mix = len(mix_labels)
    filter_parts.append(
        f"{''.join(mix_labels)}amix=inputs={n_mix}:duration=longest:normalize=0,"
        f"atrim=0:{total_dur:.3f},alimiter=limit=0.95[aout]"
    )

    cmd = [
        config.ffmpeg_path, "-y",
        *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", "[aout]",
        "-ar", "44100",
        "-ac", "2",
        "-c:a", "pcm_s16le",
        str(out_audio),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return out_audio


def render_video(bp: Dict[str, Any], timeline: Dict[str, Any], mixed_audio: Path, out_mp4: Path, preview_dir: Path):
    base_canvas = build_base_canvas()
    illus_path = ROOT_DIR / bp["image_path"]
    illus_normal, iw, ih = prepare_illustration(illus_path, box_w=964)
    illus_answer = make_highlighted_illustration(illus_normal, int(bp["answer"]))

    hdr_draw = ImageDraw.Draw(base_canvas)
    f_badge = get_font("en", size=24, bold=True)
    f_sub = get_font("ja", size=24, bold=True)
    f_q_en = fit_font(bp["question_en"], "en", max_width=WIDTH - 160, start_size=38, min_size=26, bold=True)
    f_q_ja = fit_font(bp["question_ja"], "ja", max_width=WIDTH - 160, start_size=28, min_size=22, bold=False)

    pill_text = f"COMMON TEST LISTENING  |  Q.{bp['question_number']:02d}"
    bb = f_badge.getbbox(pill_text)
    pw, ph = (bb[2] - bb[0]) + 40, (bb[3] - bb[1]) + 18
    hdr_draw.rounded_rectangle([60, 86, 60 + pw, 86 + ph], radius=6, fill=INK_BLACK)
    hdr_draw.text((60 + 20 - bb[0], 86 + 9 - bb[1]), pill_text, font=f_badge, fill=PAPER_BG)

    tag_text = bp.get("format_tag", "対話選択・4択")
    tbb = f_sub.getbbox(tag_text)
    tw = tbb[2] - tbb[0]
    hdr_draw.text((WIDTH - 60 - tw - tbb[0], 86 + 8 - tbb[1]), tag_text, font=f_sub, fill=INK_SOFT)

    hdr_draw.line([(60, 148), (WIDTH - 60, 148)], fill=INK_BLACK, width=2)

    hdr_draw.rounded_rectangle([58, 166, WIDTH - 58, 316], radius=12, fill=PAPER_CARD, outline=HAIRLINE, width=2)
    draw_centered_text(hdr_draw, bp["question_en"], WIDTH // 2, 190, f_q_en, INK_BLACK)
    draw_centered_text(hdr_draw, bp["question_ja"], WIDTH // 2, 256, f_q_ja, INK_SOFT)

    ix = (WIDTH - iw) // 2
    iy = 344

    canvas_normal = base_canvas.copy()
    ImageDraw.Draw(canvas_normal).rectangle([ix - 4, iy - 4, ix + iw + 4, iy + ih + 4], outline=INK_BLACK, width=4)
    canvas_normal.paste(illus_normal, (ix, iy))

    canvas_answer = base_canvas.copy()
    ImageDraw.Draw(canvas_answer).rectangle([ix - 4, iy - 4, ix + iw + 4, iy + ih + 4], outline=INK_BLACK, width=4)
    canvas_answer.paste(illus_answer, (ix, iy))

    stage_top = iy + ih + 40

    f_hook_big = get_font("ja", size=50, bold=True)
    f_hook_sub = get_font("ja", size=34, bold=False)
    f_spk = get_font("en", size=34, bold=True)
    f_listen_lbl = get_font("ja", size=30, bold=True)
    f_cd_num = get_font("en", size=170, bold=True)
    f_cd_lbl = get_font("ja", size=38, bold=True)
    f_ans_big = get_font("ja", size=78, bold=True)
    f_ans_sub = fit_font(bp["answer_label_ja"], "ja", max_width=WIDTH - 180, start_size=40, min_size=28, bold=True)
    f_card_tag = get_font("ja", size=26, bold=True)
    f_card_en = get_font("en", size=28, bold=True)
    f_card_ja = get_font("ja", size=27, bold=False)
    f_cta_big = get_font("ja", size=54, bold=True)
    f_cta_sub = get_font("ja", size=34, bold=True)

    beats = timeline["beats"]
    segments = timeline["dialogue_segments"]
    total_dur = timeline["total_duration"]
    total_frames = int(math.ceil(total_dur * FPS))

    preview_dir.mkdir(parents=True, exist_ok=True)
    preview_targets = {
        "01_hook": beats["hook"][0] + 0.6,
        "02_listen": beats["listen"][0] + 2.0,
        "03_countdown": beats["countdown"][0] + 1.5,
        "04_reveal": beats["reveal"][0] + 0.8,
        "05_explain": beats["explain"][0] + 1.2,
        "06_cta": beats["cta"][0] + 0.8,
    }
    saved_previews = set()

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_cmd = [
        config.ffmpeg_path, "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{WIDTH}x{HEIGHT}",
        "-r", str(FPS),
        "-i", "-",
        "-i", str(mixed_audio),
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-crf", "20",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "192k",
        "-movflags", "+faststart",
        "-shortest",
        str(out_mp4),
    ]

    exp = bp["explanation_card"]
    ffmpeg_log = preview_dir.parent / "ffmpeg_render.log"

    # Pre-build static settled beat cards to avoid re-drawing text hundreds of times
    def draw_explain_card(draw: ImageDraw.ImageDraw, dy: int):
        card_y1, card_y2 = stage_top + 14 + dy, stage_top + 610 + dy
        draw.rounded_rectangle([58, card_y1, WIDTH - 58, card_y2], radius=16, fill=PAPER_CARD, outline=INK_BLACK, width=3)
        y_cur = card_y1 + 28
        kl_bb = f_card_tag.getbbox("KEY LINE")
        kl_w = (kl_bb[2] - kl_bb[0]) + 32
        draw.rounded_rectangle([88, y_cur, 88 + kl_w, y_cur + 40], radius=6, fill=INK_BLACK)
        draw.text((88 + 16 - kl_bb[0], y_cur + 6 - kl_bb[1]), "KEY LINE", font=f_card_tag, fill=WHITE)
        y_cur += 52
        for line in wrap_text(exp["key_quote"], f_card_en, WIDTH - 180, max_lines=3):
            draw.text((90, y_cur), line, font=f_card_en, fill=INK_BLACK)
            y_cur += 40
        y_cur += 12
        draw.line([(88, y_cur), (WIDTH - 88, y_cur)], fill=HAIRLINE, width=2)
        y_cur += 18
        b_bb = f_card_tag.getbbox("根拠")
        b_w = (b_bb[2] - b_bb[0]) + 36
        draw.rounded_rectangle([88, y_cur, 88 + b_w, y_cur + 38], radius=6, fill=STAMP_RED)
        draw.text((88 + 18 - b_bb[0], y_cur + 5 - b_bb[1]), "根拠", font=f_card_tag, fill=WHITE)
        y_cur += 46
        for line in wrap_text(exp["basis"], f_card_ja, WIDTH - 180, max_lines=2):
            draw.text((90, y_cur), line, font=f_card_ja, fill=INK_BLACK)
            y_cur += 38
        y_cur += 10
        t_bb = f_card_tag.getbbox("落とし穴")
        t_w = (t_bb[2] - t_bb[0]) + 32
        draw.rounded_rectangle([88, y_cur, 88 + t_w, y_cur + 38], radius=6, fill=INK_SOFT)
        draw.text((88 + 16 - t_bb[0], y_cur + 5 - t_bb[1]), "落とし穴", font=f_card_tag, fill=WHITE)
        y_cur += 46
        for line in wrap_text(exp["trap"], f_card_ja, WIDTH - 180, max_lines=2):
            draw.text((90, y_cur), line, font=f_card_ja, fill=INK_SOFT)
            y_cur += 38
        y_cur += 10
        draw.text((90, y_cur), "語彙：", font=f_card_tag, fill=INK_BLACK)
        for line in wrap_text(exp["vocab"], f_card_ja, WIDTH - 260, max_lines=2):
            draw.text((178, y_cur), line, font=f_card_ja, fill=INK_BLACK)
            y_cur += 36

    with open(ffmpeg_log, "wb") as log_f:
        proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=log_f)
        assert proc.stdin is not None

        cached_bytes: Optional[bytes] = None
        cached_beat_key: Optional[str] = None

        for frame_idx in range(total_frames):
            t = frame_idx / FPS

            # Determine if this frame is animated or can safely reuse cached bytes (update progress bar every 3 frames)
            if t < beats["hook"][1]:
                is_anim = (t - beats["hook"][0]) < 0.50
                beat_key = "hook_settled"
            elif t < beats["listen"][1]:
                is_anim = True
                beat_key = "listen"
            elif t < beats["countdown"][1]:
                is_anim = True
                beat_key = "countdown"
            elif t < beats["reveal"][1]:
                is_anim = (t - beats["reveal"][0]) < 0.40
                beat_key = "reveal_settled"
            elif t < beats["explain"][1]:
                is_anim = (t - beats["explain"][0]) < 0.45
                beat_key = "explain_settled"
            else:
                is_anim = (t - beats["cta"][0]) < 0.40
                beat_key = "cta_settled"

            need_preview = any((pname not in saved_previews and t >= pt) for pname, pt in preview_targets.items())

            if not is_anim and not need_preview and cached_bytes is not None and cached_beat_key == beat_key and (frame_idx % 3 != 0):
                proc.stdin.write(cached_bytes)
                continue

            in_answer_phase = t >= beats["reveal"][0]
            frame = (canvas_answer if in_answer_phase else canvas_normal).copy()
            draw = ImageDraw.Draw(frame)

            prog_ratio = min(1.0, t / total_dur)
            draw.rectangle([60, 1648, WIDTH - 60, 1656], fill=HAIRLINE)
            draw.rectangle([60, 1648, 60 + int((WIDTH - 120) * prog_ratio), 1656], fill=INK_BLACK)

            if t < beats["hook"][1]:
                p = ease_out_cubic((t - beats["hook"][0]) / 0.45)
                dy = int((1.0 - p) * 28)
                draw.rounded_rectangle([60, stage_top + 40 + dy, WIDTH - 60, stage_top + 310 + dy], radius=16, fill=PAPER_CARD, outline=INK_BLACK, width=3)
                draw_centered_text(draw, "共通テスト リスニングに挑戦！", WIDTH // 2, stage_top + 92 + dy, f_hook_big, INK_BLACK)
                draw_centered_text(draw, "音声を聞いて ①〜④ から選んでね", WIDTH // 2, stage_top + 195 + dy, f_hook_sub, INK_SOFT)

            elif t < beats["listen"][1]:
                active_seg = None
                for seg in segments:
                    if seg["start"] <= t <= seg["end"] + 0.20:
                        active_seg = seg
                        break
                spk_label = active_seg["speaker"] if active_seg else "LISTENING"
                turn_idx = active_seg["index"] if active_seg else 1
                turn_total = active_seg["total"] if active_seg else len(segments)
                is_mono = active_seg["is_monologue"] if active_seg else (len(segments) == 1)
                is_speaking = active_seg is not None and active_seg["start"] <= t <= active_seg["end"]

                card_y1, card_y2 = stage_top + 24, stage_top + 410
                draw.rounded_rectangle([60, card_y1, WIDTH - 60, card_y2], radius=16, fill=PAPER_CARD, outline=INK_BLACK, width=3)

                pill_bg = STAMP_RED if spk_label == "QUESTION" else INK_BLACK
                spk_text = f"  {spk_label}  " if is_mono else f"  {spk_label}  ({turn_idx}/{turn_total})  "
                sbb = f_spk.getbbox(spk_text)
                sw_p, sh_p = (sbb[2] - sbb[0]) + 32, (sbb[3] - sbb[1]) + 20
                sx = (WIDTH - sw_p) // 2
                sy = card_y1 + 36
                draw.rounded_rectangle([sx, sy, sx + sw_p, sy + sh_p], radius=8, fill=pill_bg)
                draw.text((sx + 16 - sbb[0], sy + 10 - sbb[1]), spk_text, font=f_spk, fill=WHITE)

                bar_count = 29
                bar_w, gap = 12, 12
                total_w = bar_count * bar_w + (bar_count - 1) * gap
                start_x = (WIDTH - total_w) // 2
                center_y = card_y1 + 215
                for bi in range(bar_count):
                    dist = abs(bi - (bar_count - 1) / 2.0) / ((bar_count - 1) / 2.0)
                    envelope = max(0.18, 1.0 - dist * 0.78)
                    if is_speaking:
                        wave = 0.35 + 0.65 * abs(math.sin(t * 9.5 + bi * 0.55) * math.cos(t * 4.2 - bi * 0.3))
                        bh = int(18 + 110 * envelope * wave)
                    else:
                        bh = int(14 + 12 * envelope)
                    bx = start_x + bi * (bar_w + gap)
                    draw.rounded_rectangle([bx, center_y - bh // 2, bx + bar_w, center_y + bh // 2], radius=5, fill=INK_BLACK)

                draw_centered_text(draw, "音声に集中して ①〜④ を聞き取ろう", WIDTH // 2, card_y2 - 72, f_listen_lbl, INK_SOFT)

            elif t < beats["countdown"][1]:
                rem = max(0.0, beats["countdown"][1] - t)
                sec_num = min(5, int(math.ceil(rem)))
                frac = rem / 5.0
                card_y1, card_y2 = stage_top + 24, stage_top + 430
                draw.rounded_rectangle([60, card_y1, WIDTH - 60, card_y2], radius=16, fill=PAPER_CARD, outline=INK_BLACK, width=3)
                draw_centered_text(draw, "①〜④ どれが正解？", WIDTH // 2, card_y1 + 38, f_cd_lbl, INK_BLACK)
                draw_centered_text(draw, str(sec_num), WIDTH // 2, card_y1 + 118, f_cd_num, STAMP_RED if sec_num <= 2 else INK_BLACK)
                bx1, bx2 = 140, WIDTH - 140
                by = card_y2 - 58
                draw.rounded_rectangle([bx1, by, bx2, by + 20], radius=10, fill=HAIRLINE)
                fill_x = bx1 + int((bx2 - bx1) * frac)
                if fill_x > bx1 + 10:
                    draw.rounded_rectangle([bx1, by, fill_x, by + 20], radius=10, fill=STAMP_RED if sec_num <= 2 else INK_BLACK)

            elif t < beats["reveal"][1]:
                p = ease_out_cubic((t - beats["reveal"][0]) / 0.35)
                dy = int((1.0 - p) * 24)
                card_y1, card_y2 = stage_top + 30 + dy, stage_top + 380 + dy
                draw.rounded_rectangle([60, card_y1, WIDTH - 60, card_y2], radius=16, fill=PAPER_CARD, outline=STAMP_RED, width=5)
                draw_centered_text(draw, f"正解は {CIRCLED[bp['answer']]} ！", WIDTH // 2, card_y1 + 64, f_ans_big, STAMP_RED)
                draw_centered_text(draw, bp["answer_label_ja"], WIDTH // 2, card_y1 + 210, f_ans_sub, INK_BLACK)

            elif t < beats["explain"][1]:
                p = ease_out_cubic((t - beats["explain"][0]) / 0.40)
                dy = int((1.0 - p) * 20)
                draw_explain_card(draw, dy)

            else:
                p = ease_out_cubic((t - beats["cta"][0]) / 0.35)
                dy = int((1.0 - p) * 20)
                card_y1, card_y2 = stage_top + 40 + dy, stage_top + 390 + dy
                draw.rounded_rectangle([60, card_y1, WIDTH - 60, card_y2], radius=16, fill=INK_BLACK)
                draw_centered_text(draw, "聞き取れた？", WIDTH // 2, card_y1 + 65, f_cta_big, PAPER_BG)
                draw_centered_text(draw, "保存して本番前に復習しよう", WIDTH // 2, card_y1 + 175, f_cta_sub, PAPER_CARD)
                draw_centered_text(draw, "♥ いいね   |   ★ 保存   |   ＋ フォロー", WIDTH // 2, card_y1 + 265, f_card_tag, HAIRLINE)

            for pname, pt in preview_targets.items():
                if pname not in saved_previews and t >= pt:
                    frame.save(preview_dir / f"{pname}.jpg", quality=88)
                    saved_previews.add(pname)

            raw = frame.tobytes()
            proc.stdin.write(raw)
            if not is_anim:
                cached_bytes = raw
                cached_beat_key = beat_key

        proc.stdin.close()
        ret = proc.wait()
    if ret != 0:
        err_txt = ffmpeg_log.read_text(encoding="utf-8", errors="ignore")[-1200:]
        raise RuntimeError(f"FFmpeg failed (code {ret}): {err_txt}")


def write_metadata(bp: Dict[str, Any], out_mp4: Path, duration: float):
    """Write spoiler-free YouTube Shorts metadata file."""
    qnum = bp["question_number"]
    theme = bp["theme"]
    title = f"【共通テスト英語リスニング】Q.{qnum:02d} {theme}｜1発で聞き取れる？ #shorts"
    script_lines = "\n".join(f"{t['speaker']}: {t['text']}" for t in bp["dialogue"])
    exp = bp["explanation_card"]
    meta_text = f"""=== YOUTUBE TITLE ===
{title}

=== YOUTUBE DESCRIPTION ===
大学入学共通テスト 英語リスニング予想問題（Q.{qnum:02d}：{theme}）
音声を聞いて ①〜④ のイラストから正解を選んでください！

■ 設問
{bp['question_en']}
（{bp['question_ja']}）

■ 復習メモ
・重要語彙：{exp['vocab']}

保存して本番前の耳慣らしに活用してください！
#shorts #共通テスト #英語リスニング #大学受験 #英語学習

音声クレジット：VOICEVOX:青山龍星

=== PINNED COMMENT (SPOILER / SCRIPT) ===
【Q.{qnum:02d} 英語スクリプト＆正解】
{script_lines}

正解：{CIRCLED[bp['answer']]}（{bp['answer_label_ja']}）
・根拠：{exp['basis']}
・落とし穴：{exp['trap']}

=== FILE INFO ===
MP4: {out_mp4.name}
Duration: {duration:.2f}s
"""
    meta_path = config.metadata_dir / f"meta_{bp['id']}.txt"
    meta_path.write_text(meta_text, encoding="utf-8")
    return title, meta_path


def process_one(
    bp: Dict[str, Any],
    vv_tts_holder: Dict[str, Any],
    gemini_holder: Dict[str, Any],
    en_engine: str,
    force_en_tts: bool,
    audio_only: bool,
    skip_existing: bool,
) -> Dict[str, Any]:
    vid_id = bp["id"]
    out_mp4 = config.videos_dir / f"{vid_id}.mp4"
    if skip_existing and not audio_only and out_mp4.exists() and out_mp4.stat().st_size > 200_000:
        dur = probe_duration(out_mp4)
        logger.info("SKIP existing %s (%.2fs)", out_mp4.name, dur)
        title, meta_path = write_metadata(bp, out_mp4, dur)
        return {"id": vid_id, "q": bp["question_number"], "mp4": str(out_mp4), "duration": dur, "title": title, "status": "skipped"}

    work_dir = config.output_dir / "listening_work" / vid_id
    work_dir.mkdir(parents=True, exist_ok=True)

    logger.info("=== [%s] Q.%02d %s ===", vid_id, bp["question_number"], bp["theme"])
    timeline = synthesize_assets(bp, work_dir, vv_tts_holder, gemini_holder, force_en_tts=force_en_tts, en_engine=en_engine)
    logger.info("[%s] Timeline duration: %.2fs", vid_id, timeline["total_duration"])

    mixed_audio = work_dir / f"{vid_id}_{en_engine}_mixed.wav"
    mix_audio(timeline, bp["question_en"], mixed_audio)

    if audio_only:
        preview_mp3 = config.audio_dir / f"{vid_id}_{en_engine}_full_preview.mp3"
        subprocess.run(
            [config.ffmpeg_path, "-y", "-i", str(mixed_audio), "-c:a", "libmp3lame", "-b:a", "192k", str(preview_mp3)],
            check=True, capture_output=True,
        )
        ls, le = timeline["beats"]["listen"]
        dialogue_mp3 = config.audio_dir / f"{vid_id}_{en_engine}_dialogue_only.mp3"
        subprocess.run(
            [config.ffmpeg_path, "-y", "-ss", f"{ls:.3f}", "-to", f"{le:.3f}", "-i", str(mixed_audio), "-c:a", "libmp3lame", "-b:a", "192k", str(dialogue_mp3)],
            check=True, capture_output=True,
        )
        logger.info("AUDIO ONLY DONE! %s", preview_mp3)
        return {"id": vid_id, "q": bp["question_number"], "mp4": str(preview_mp3), "duration": timeline["total_duration"], "title": "", "status": "audio_only"}

    preview_dir = work_dir / "previews"
    render_video(bp, timeline, mixed_audio, out_mp4, preview_dir)
    final_dur = probe_duration(out_mp4)
    title, _ = write_metadata(bp, out_mp4, final_dur)
    logger.info("DONE [%s] %s (%.2fs, %.2f MB)", vid_id, out_mp4.name, final_dur, out_mp4.stat().st_size / (1024 * 1024))
    return {"id": vid_id, "q": bp["question_number"], "mp4": str(out_mp4), "duration": final_dur, "title": title, "status": "rendered"}


def main():
    parser = argparse.ArgumentParser(description="Produce Common Test Listening YouTube Shorts.")
    parser.add_argument("--blueprint", help="Path to single listening question JSON blueprint.")
    parser.add_argument("--batch", help="Path to JSON array of listening question blueprints.")
    parser.add_argument("--start-q", type=int, default=1, help="First question number to include (batch mode).")
    parser.add_argument("--end-q", type=int, default=999, help="Last question number to include (batch mode).")
    parser.add_argument("--force-en-tts", action="store_true", help="Re-synthesize English dialogue audio.")
    parser.add_argument("--en-engine", choices=["gemini", "edge"], default="gemini", help="English TTS engine.")
    parser.add_argument("--audio-only", action="store_true", help="Only synthesize and mix audio.")
    parser.add_argument("--skip-existing", action="store_true", help="Skip already rendered MP4s.")
    args = parser.parse_args()

    if args.batch:
        bps = json.loads(Path(args.batch).read_text(encoding="utf-8"))
        bps = [b for b in bps if args.start_q <= int(b["question_number"]) <= args.end_q]
    elif args.blueprint:
        bps = [json.loads(Path(args.blueprint).read_text(encoding="utf-8"))]
    else:
        raise SystemExit("Provide either --blueprint or --batch")

    vv_holder: Dict[str, Any] = {}
    gemini_holder: Dict[str, Any] = {}
    results = []
    for bp in bps:
        res = process_one(
            bp,
            vv_tts_holder=vv_holder,
            gemini_holder=gemini_holder,
            en_engine=args.en_engine,
            force_en_tts=args.force_en_tts,
            audio_only=args.audio_only,
            skip_existing=args.skip_existing,
        )
        results.append(res)

    if args.batch and results:
        summary_csv = config.output_dir / "listening_batch_summary.csv"
        with open(summary_csv, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["q", "id", "duration", "status", "title", "mp4"])
            writer.writeheader()
            writer.writerows(results)
        logger.info("Batch summary written -> %s (%d videos)", summary_csv, len(results))


if __name__ == "__main__":
    main()
