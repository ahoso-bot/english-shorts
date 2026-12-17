"""VOICEVOX TTS engine (Aoyama Ryusei / stylish male voice) with auto-launch & Edge-TTS fallback."""

import atexit
import asyncio
import io
import json
import logging
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from typing import List, Optional

import edge_tts

from src.config import config
from src.tts.base import BaseTTS, TTSError
from src.tts.pronunciation import normalize_for_japanese_tts

logger = logging.getLogger(__name__)

# Shared headless engine handle so batch runs keep VOICEVOX warm across all videos
_MANAGED_ENGINE_PROC: Optional[subprocess.Popen] = None


def _shutdown_managed_engine():
    global _MANAGED_ENGINE_PROC
    if _MANAGED_ENGINE_PROC is not None and _MANAGED_ENGINE_PROC.poll() is None:
        try:
            _MANAGED_ENGINE_PROC.terminate()
            _MANAGED_ENGINE_PROC.wait(timeout=3)
        except Exception:
            try:
                _MANAGED_ENGINE_PROC.kill()
            except Exception:
                pass
    _MANAGED_ENGINE_PROC = None


atexit.register(_shutdown_managed_engine)


class VoicevoxTTS(BaseTTS):
    """Generates stylish Japanese narration using VOICEVOX (default: 青山龍星 speaker_id=13)."""

    DEFAULT_ENGINE_PATHS = [
        Path(os.path.expandvars(r"%LOCALAPPDATA%\Programs\VOICEVOX\vv-engine\run.exe")),
        Path(r"C:\Users\user\AppData\Local\Programs\VOICEVOX\vv-engine\run.exe"),
        Path(r"C:\Program Files\VOICEVOX\vv-engine\run.exe"),
    ]

    def __init__(
        self,
        speaker_id: int = 13,  # 13 = 青山龍星（ノーマル）, 84 = 青山龍星（しっとり）
        speed_scale: float = 1.16,
        pitch_scale: float = 0.0,
        intonation_scale: float = 1.05,
        volume_scale: float = 1.05,
        host: str = "127.0.0.1",
        port: int = 50021,
        fallback_voice: str = "ja-JP-KeitaNeural",
        fallback_rate: str = "+15%",
    ):
        super().__init__(voice=f"voicevox:{speaker_id}", rate=f"{speed_scale:.2f}x", volume="+0%", pitch="+0Hz")
        self.speaker_id = int(speaker_id)
        self.speed_scale = float(speed_scale)
        self.pitch_scale = float(pitch_scale)
        self.intonation_scale = float(intonation_scale)
        self.volume_scale = float(volume_scale)
        self.base_url = f"http://{host}:{port}"
        self.host = host
        self.port = port
        self.fallback_voice = fallback_voice
        self.fallback_rate = fallback_rate

    def _is_engine_up(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.base_url}/version", timeout=1.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    def _find_engine_exe(self) -> Optional[Path]:
        custom = config.tts.get("voicevox_engine_path")
        if custom and Path(custom).exists():
            return Path(custom)
        for p in self.DEFAULT_ENGINE_PATHS:
            if p.exists():
                return p
        return None

    def ensure_engine_running(self, timeout_sec: float = 35.0) -> bool:
        """Ensure local VOICEVOX engine is running, auto-launching headless run.exe if needed."""
        global _MANAGED_ENGINE_PROC
        if self._is_engine_up():
            return True

        exe = self._find_engine_exe()
        if not exe:
            logger.warning("VOICEVOX engine executable not found on this machine.")
            return False

        logger.info("Auto-starting local VOICEVOX engine headless: %s", exe)
        _MANAGED_ENGINE_PROC = subprocess.Popen(
            [str(exe), "--host", self.host, "--port", str(self.port)],
            cwd=str(exe.parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        deadline = time.time() + timeout_sec
        while time.time() < deadline:
            if self._is_engine_up():
                logger.info("VOICEVOX engine ready on %s", self.base_url)
                return True
            if _MANAGED_ENGINE_PROC.poll() is not None:
                logger.warning("VOICEVOX engine exited prematurely with code %s", _MANAGED_ENGINE_PROC.returncode)
                return False
            time.sleep(0.5)

        logger.warning("Timed out waiting for VOICEVOX engine after %.1fs", timeout_sec)
        return False

    def set_speaker(
        self,
        speaker_id: int,
        speed_scale: Optional[float] = None,
        pitch_scale: Optional[float] = None,
        intonation_scale: Optional[float] = None,
        volume_scale: Optional[float] = None,
    ):
        """Switch active VOICEVOX speaker and prosody for the next video."""
        self.speaker_id = int(speaker_id)
        self.voice = f"voicevox:{self.speaker_id}"
        if speed_scale is not None:
            self.speed_scale = float(speed_scale)
            self.rate = f"{self.speed_scale:.2f}x"
        if pitch_scale is not None:
            self.pitch_scale = float(pitch_scale)
        if intonation_scale is not None:
            self.intonation_scale = float(intonation_scale)
        if volume_scale is not None:
            self.volume_scale = float(volume_scale)

    def generate(self, text: str, output_path: Path) -> Path:
        """Synthesize Japanese narration via VOICEVOX with pronunciation normalization & post-processing."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        clean_text = text.strip()
        if not clean_text:
            raise TTSError("Cannot synthesize empty text.")

        tts_text = normalize_for_japanese_tts(clean_text)
        if tts_text != clean_text:
            logger.debug("Normalized Japanese TTS text: '%s' -> '%s'", clean_text, tts_text)

        if self.ensure_engine_running():
            wav_raw = output_path.with_name(output_path.stem + "_vv_raw.wav")
            try:
                self._synthesize_voicevox(tts_text, wav_raw)
                self._postprocess_audio(wav_raw, output_path)
                if wav_raw.exists():
                    wav_raw.unlink()
                logger.info("Generated VOICEVOX audio (speaker=%d): %s", self.speaker_id, output_path)
                return output_path
            except Exception as vv_err:
                logger.warning("VOICEVOX synthesis failed: %s. Falling back to Edge-TTS male.", vv_err)
                if wav_raw.exists():
                    wav_raw.unlink()

        # Fallback: Edge-TTS stylish male voice (KeitaNeural)
        try:
            raw_mp3 = output_path.with_name(output_path.stem + "_edge_raw.mp3")
            asyncio.run(self._synthesize_edge_fallback(tts_text, raw_mp3))
            self._postprocess_audio(raw_mp3, output_path)
            if raw_mp3.exists():
                raw_mp3.unlink()
            logger.info("Generated fallback Edge-TTS male audio (%s): %s", self.fallback_voice, output_path)
            return output_path
        except Exception as e:
            raise TTSError(f"VoicevoxTTS and Edge-TTS fallback both failed: {e}")

    @staticmethod
    def _split_text_chunks(text: str) -> List[str]:
        """Split Japanese narration by sentence-ending punctuation (。！？) to avoid CPU synthesis timeouts."""
        raw_parts = re.split(r"(?<=[。！？])", (text or "").strip())
        chunks = [p.strip() for p in raw_parts if p and p.strip()]
        return chunks or [(text or "").strip()]

    def _synthesize_voicevox_chunk(self, text: str) -> bytes:
        encoded = urllib.parse.quote(text)
        query_url = f"{self.base_url}/audio_query?text={encoded}&speaker={self.speaker_id}"
        req = urllib.request.Request(query_url, method="POST")
        with urllib.request.urlopen(req, timeout=60) as resp:
            query_data = json.loads(resp.read().decode("utf-8"))

        # Tune VOICEVOX prosody for crisp, stylish editorial pacing
        query_data["speedScale"] = self.speed_scale
        query_data["pitchScale"] = self.pitch_scale
        query_data["intonationScale"] = self.intonation_scale
        query_data["volumeScale"] = self.volume_scale
        query_data["prePhonemeLength"] = 0.05
        query_data["postPhonemeLength"] = 0.06

        synth_url = f"{self.base_url}/synthesis?speaker={self.speaker_id}"
        synth_req = urllib.request.Request(
            synth_url,
            data=json.dumps(query_data).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(synth_req, timeout=180) as resp:
            return resp.read()

    def _synthesize_voicevox(self, text: str, wav_path: Path):
        chunks = self._split_text_chunks(text)
        if len(chunks) == 1:
            wav_bytes = self._synthesize_voicevox_chunk(chunks[0])
            with open(wav_path, "wb") as f:
                f.write(wav_bytes)
            return

        logger.debug("Splitting VOICEVOX narration into %d sentence chunks.", len(chunks))
        pcm_segments: List[bytes] = []
        wav_params = None
        for chunk in chunks:
            wav_bytes = self._synthesize_voicevox_chunk(chunk)
            with wave.open(io.BytesIO(wav_bytes), "rb") as r:
                if wav_params is None:
                    wav_params = r.getparams()
                pcm_segments.append(r.readframes(r.getnframes()))

        if wav_params is None:
            raise TTSError("VOICEVOX returned no audio frames.")

        # Insert a short natural breath pause (0.12s) between sentence chunks
        pause_frames = int(wav_params.framerate * 0.12)
        silence = b"\x00" * (pause_frames * wav_params.nchannels * wav_params.sampwidth)

        with wave.open(str(wav_path), "wb") as w:
            w.setnchannels(wav_params.nchannels)
            w.setsampwidth(wav_params.sampwidth)
            w.setframerate(wav_params.framerate)
            for idx, seg in enumerate(pcm_segments):
                if idx > 0:
                    w.writeframes(silence)
                w.writeframes(seg)

    async def _synthesize_edge_fallback(self, text: str, out_path: Path):
        communicate = edge_tts.Communicate(
            text=text,
            voice=self.fallback_voice,
            rate=self.fallback_rate,
            volume="+0%",
            pitch="-2Hz",
        )
        await communicate.save(str(out_path))

    def _postprocess_audio(self, input_audio: Path, output_path: Path):
        """Warm editorial EQ, normalization, and gentle silence trimming."""
        filters = [
            "aresample=48000",
            # Gentle low-cut for clarity + subtle warmth/presence for baritone male voice
            "highpass=f=85",
            "equalizer=f=2200:t=q:w=1.5:g=2.0",
            "dynaudnorm=f=180:g=9",
            "silenceremove=start_periods=1:start_silence=0.03:start_threshold=-45dB:detection=peak",
            "areverse",
            "silenceremove=start_periods=1:start_silence=0.05:start_threshold=-45dB:detection=peak",
            "areverse",
        ]
        cmd = [
            config.ffmpeg_path,
            "-y",
            "-i",
            str(input_audio),
            "-af",
            ",".join(filters),
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            str(output_path),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
