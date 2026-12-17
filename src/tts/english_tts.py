"""English TTS engine implementation with Edge-TTS and Windows SAPI fallback."""

import asyncio
import logging
import subprocess
from pathlib import Path

import edge_tts

from src.config import config
from src.tts.base import BaseTTS, TTSError

logger = logging.getLogger(__name__)


class EnglishTTS(BaseTTS):
    """Generates clear, expressive English speech."""

    def __init__(
        self,
        voice: str = "en-US-AvaNeural",
        rate: str = "+8%",
        volume: str = "+0%",
        pitch: str = "+0Hz",
    ):
        super().__init__(voice=voice, rate=rate, volume=volume, pitch=pitch)

    def generate(self, text: str, output_path: Path) -> Path:
        """Generate English audio file."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        clean_text = text.strip()
        if not clean_text:
            raise TTSError("Cannot synthesize empty text.")

        try:
            # 1. Primary: Edge-TTS
            asyncio.run(self._generate_edge_tts(clean_text, output_path))
            logger.info("Generated English audio with Edge-TTS: %s", output_path)
            return output_path
        except Exception as edge_err:
            logger.warning("Edge-TTS English failed: %s. Attempting Windows SAPI fallback.", edge_err)
            try:
                self._generate_windows_sapi(clean_text, output_path)
                logger.info("Generated English audio with Windows SAPI: %s", output_path)
                return output_path
            except Exception as sapi_err:
                raise TTSError(f"All English TTS engines failed. Edge: {edge_err}; SAPI: {sapi_err}")

    async def _generate_edge_tts(self, text: str, output_path: Path):
        communicate = edge_tts.Communicate(
            text=text,
            voice=self.voice,
            rate=self.rate,
            volume=self.volume,
            pitch=self.pitch,
        )
        await communicate.save(str(output_path))

    def _generate_windows_sapi(self, text: str, output_path: Path):
        """Fallback to Windows SAPI."""
        wav_path = output_path.with_suffix(".wav")
        safe_text = text.replace('"', '""').replace("'", "''")
        ps_script = f"""
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SetOutputToWaveFile('{wav_path}')
$synth.Speak('{safe_text}')
$synth.Dispose()
"""
        cmd = ["powershell", "-NoProfile", "-Command", ps_script]
        subprocess.run(cmd, check=True, capture_output=True)

        if output_path.suffix.lower() == ".mp3":
            ffmpeg_cmd = [
                config.ffmpeg_path,
                "-y",
                "-i",
                str(wav_path),
                "-codec:a",
                "libmp3lame",
                "-qscale:a",
                "2",
                str(output_path),
            ]
            subprocess.run(ffmpeg_cmd, check=True, capture_output=True)
            if wav_path.exists():
                wav_path.unlink()
