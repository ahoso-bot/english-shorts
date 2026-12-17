"""TTS factory and audio manager."""

from src.config import config
from src.tts.base import BaseTTS, TTSError
from src.tts.japanese_tts import JapaneseTTS
from src.tts.english_tts import EnglishTTS
from src.tts.yukkuri_tts import YukkuriTTS
from src.tts.voicevox_tts import VoicevoxTTS


def get_japanese_tts() -> BaseTTS:
    tts_cfg = config.tts
    engine = tts_cfg.get("engine", "voicevox")
    if engine == "voicevox":
        return VoicevoxTTS(
            speaker_id=tts_cfg.get("voicevox_speaker_id", 13),  # 13 = 青山龍星（ノーマル）
            speed_scale=tts_cfg.get("voicevox_speed", 1.18),
            pitch_scale=tts_cfg.get("voicevox_pitch", 0.0),
            intonation_scale=tts_cfg.get("voicevox_intonation", 1.05),
            volume_scale=tts_cfg.get("voicevox_volume", 1.05),
            fallback_voice=tts_cfg.get("japanese_voice", "ja-JP-KeitaNeural"),
            fallback_rate=tts_cfg.get("rate_ja", "+15%"),
        )
    if engine == "yukkuri":
        return YukkuriTTS(
            voice=tts_cfg.get("japanese_voice", "ja-JP-NanamiNeural"),
            rate=tts_cfg.get("rate_ja", "+22%"),
            volume=tts_cfg.get("volume", "+0%"),
            pitch=tts_cfg.get("pitch_ja", "+6Hz"),
            style=tts_cfg.get("yukkuri_style", "reimu"),
        )
    return JapaneseTTS(
        voice=tts_cfg.get("japanese_voice", "ja-JP-KeitaNeural"),
        rate=tts_cfg.get("rate_ja", "+18%"),
        volume=tts_cfg.get("volume", "+0%"),
        pitch=tts_cfg.get("pitch_ja", "+0Hz"),
    )


def get_english_tts() -> EnglishTTS:
    tts_cfg = config.tts
    return EnglishTTS(
        voice=tts_cfg.get("english_voice", "en-US-AndrewNeural"),
        rate=tts_cfg.get("rate_en", "+5%"),
        volume=tts_cfg.get("volume", "+0%"),
        pitch=tts_cfg.get("pitch_en", "+0Hz"),
    )


__all__ = [
    "BaseTTS",
    "TTSError",
    "JapaneseTTS",
    "EnglishTTS",
    "YukkuriTTS",
    "VoicevoxTTS",
    "get_japanese_tts",
    "get_english_tts",
]
