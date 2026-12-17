"""Yukkuri-style TTS module supporting SofTalk/AquesTalk, VOICEVOX, and Edge-TTS Yukkuri processing."""

import asyncio
import logging
import subprocess
import time
import urllib.request
import urllib.parse
import json
from pathlib import Path
from typing import Optional

import edge_tts

from src.config import config
from src.tts.base import BaseTTS, TTSError

logger = logging.getLogger(__name__)


class YukkuriTTS(BaseTTS):
    """Generates snappy, bright Yukkuri-style narration with automatic silence trimming (jet-cut)."""

    def __init__(
        self,
        voice: str = "ja-JP-NanamiNeural",
        rate: str = "+22%",
        volume: str = "+0%",
        pitch: str = "+6Hz",
        style: str = "reimu",  # "reimu" (high bright) or "marisa" (slightly lower)
    ):
        super().__init__(voice=voice, rate=rate, volume=volume, pitch=pitch)
        self.style = style
        self.yukkuri_dir = config.assets_dir / "yukkuri"
        self.yukkuri_dir.mkdir(parents=True, exist_ok=True)

    def generate(self, text: str, output_path: Path) -> Path:
        """Generate Yukkuri-style Japanese audio with jet-cut silence removal."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        clean_text = text.strip()
        if not clean_text:
            raise TTSError("Cannot synthesize empty text.")

        raw_path = output_path.with_name(output_path.stem + "_raw.mp3")

        # 1. Check for local SofTalk.exe (Real AquesTalk Yukkuri)
        softalk_exe = self.yukkuri_dir / "SofTalk.exe"
        if not softalk_exe.exists():
            softalk_exe = self.yukkuri_dir / "softalk" / "SofTalk.exe"
        if softalk_exe.exists():
            try:
                wav_raw = output_path.with_name(output_path.stem + "_raw.wav")
                self._generate_softalk(softalk_exe, clean_text, wav_raw)
                self._postprocess_jetcut(wav_raw, output_path, apply_yukkuri_fx=False)
                if wav_raw.exists():
                    wav_raw.unlink()
                logger.info("Generated real Yukkuri audio via SofTalk: %s", output_path)
                return output_path
            except Exception as e:
                logger.warning("SofTalk failed: %s. Falling back.", e)

        # 2. Check if VOICEVOX engine is running locally on port 50021
        if self._is_voicevox_running():
            try:
                wav_raw = output_path.with_name(output_path.stem + "_raw.wav")
                speaker_id = config.tts.get("voicevox_speaker_id", 3)  # 3 = Zundamon normal
                self._generate_voicevox(clean_text, wav_raw, speaker_id=speaker_id)
                self._postprocess_jetcut(wav_raw, output_path, apply_yukkuri_fx=False)
                if wav_raw.exists():
                    wav_raw.unlink()
                logger.info("Generated audio via VOICEVOX (speaker=%d): %s", speaker_id, output_path)
                return output_path
            except Exception as e:
                logger.warning("VOICEVOX failed: %s. Falling back.", e)

        # 3. Built-in Yukkuri-style voice processor (Edge-TTS + FFmpeg formant/EQ/jet-cut)
        try:
            asyncio.run(self._generate_edge_raw(clean_text, raw_path))
            self._postprocess_jetcut(raw_path, output_path, apply_yukkuri_fx=True)
            if raw_path.exists():
                raw_path.unlink()
            logger.info("Generated Yukkuri-style processed audio: %s", output_path)
            return output_path
        except Exception as e:
            raise TTSError(f"YukkuriTTS synthesis failed: {e}")

    async def _generate_edge_raw(self, text: str, raw_path: Path):
        communicate = edge_tts.Communicate(
            text=text,
            voice=self.voice,
            rate=self.rate,
            volume=self.volume,
            pitch=self.pitch,
        )
        await communicate.save(str(raw_path))

    def _postprocess_jetcut(self, input_audio: Path, output_path: Path, apply_yukkuri_fx: bool = True):
        """Apply Yukkuri-like formant shift, punchy EQ, and trim leading/trailing silence."""
        filters = []

        if apply_yukkuri_fx:
            # Slight formant shift up for bright, iconic Yukkuri/anime narrator vibe
            rate_mult = 1.07 if self.style == "reimu" else 0.96
            filters.append(f"asetrate=24000*{rate_mult:.3f}")
            filters.append("aresample=48000")
            # Punchy presence EQ so voice cuts cleanly through high-energy NCS BGM
            filters.append("highpass=f=160")
            filters.append("equalizer=f=2600:t=q:w=1.8:g=4.0")
            filters.append("dynaudnorm=f=150:g=11")
        else:
            filters.append("aresample=48000")
            filters.append("dynaudnorm=f=150:g=11")

        # Jet-cut: strip leading and trailing silence aggressively for dopamine pacing
        filters.append(
            "silenceremove=start_periods=1:start_silence=0.03:start_threshold=-42dB:detection=peak"
        )
        filters.append("areverse")
        filters.append(
            "silenceremove=start_periods=1:start_silence=0.04:start_threshold=-42dB:detection=peak"
        )
        filters.append("areverse")

        af_chain = ",".join(filters)
        cmd = [
            config.ffmpeg_path,
            "-y",
            "-i",
            str(input_audio),
            "-af",
            af_chain,
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            str(output_path),
        ]
        subprocess.run(cmd, check=True, capture_output=True)

    def _generate_softalk(self, softalk_exe: Path, text: str, wav_path: Path):
        if wav_path.exists():
            try:
                wav_path.unlink()
            except Exception:
                pass

        voice_type = "0" if self.style == "reimu" else "1"
        speed = "165"  # Snappy Yukkuri tempo
        cmd = [
            str(softalk_exe),
            "/PS:True",
            f"/T:{voice_type}",
            f"/S:{speed}",
            "/X:1",
            f"/R:{wav_path.resolve()}",
            f"/W:{text}",
        ]
        proc = subprocess.Popen(cmd, cwd=softalk_exe.parent)
        try:
            timeout = 25.0
            start = time.time()
            last_size = -1
            stable_count = 0
            while time.time() - start < timeout:
                if wav_path.exists():
                    curr_size = wav_path.stat().st_size
                    if curr_size > 44 and curr_size == last_size:
                        stable_count += 1
                        if stable_count >= 2:
                            break
                    else:
                        stable_count = 0
                    last_size = curr_size
                time.sleep(0.12)
            if not wav_path.exists() or wav_path.stat().st_size <= 44:
                raise TTSError(f"SofTalk did not generate audio for '{text}' within {timeout}s")
        finally:
            try:
                proc.kill()
                proc.wait(timeout=0.5)
            except Exception:
                pass

    def _is_voicevox_running(self) -> bool:
        try:
            urllib.request.urlopen("http://127.0.0.1:50021/version", timeout=0.5)
            return True
        except Exception:
            return False

    def _generate_voicevox(self, text: str, wav_path: Path, speaker_id: int = 3):
        encoded = urllib.parse.quote(text)
        query_url = f"http://127.0.0.1:50021/audio_query?text={encoded}&speaker={speaker_id}"
        req = urllib.request.Request(query_url, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            query_data = json.loads(resp.read().decode("utf-8"))

        # Speed up slightly for Shorts pacing
        query_data["speedScale"] = 1.25
        query_data["intonationScale"] = 1.2

        synth_url = f"http://127.0.0.1:50021/synthesis?speaker={speaker_id}"
        synth_req = urllib.request.Request(
            synth_url,
            data=json.dumps(query_data).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(synth_req, timeout=20) as resp:
            with open(wav_path, "wb") as f:
                f.write(resp.read())
