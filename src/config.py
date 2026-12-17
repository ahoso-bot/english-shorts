"""Configuration management for English Shorts Video Generator."""

import json
import os
import shutil
from pathlib import Path
from dotenv import load_dotenv

# Load .env file if present in workspace root
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

CONFIG_PATH = ROOT_DIR / "config" / "settings.json"

DEFAULT_SETTINGS = {
    "video": {
        "width": 1080,
        "height": 1920,
        "fps": 30,
        "video_codec": "h264_qsv",
        "audio_codec": "aac",
        "crf": 20,
        "qsv_quality": 22,
        "preset": "fast",
        "target_duration_min": 30,
        "target_duration_max": 45,
    },
    "tts": {
        "engine": "edge_tts",
        "japanese_voice": "ja-JP-KeitaNeural",
        "english_voice": "en-US-GuyNeural",
        "rate_ja": "+10%",
        "rate_en": "+0%",
        "volume": "+0%",
    },
    "fonts": {
        "primary_font": "Meiryo",
        "english_font": "Arial",
        "title_font": "Meiryo",
        "code_font": "Consolas",
        "font_path_ja": r"C:\Windows\Fonts\meiryo.ttc",
        "font_path_ja_bold": r"C:\Windows\Fonts\meiryob.ttc",
        "font_path_en": r"C:\Windows\Fonts\arial.ttf",
        "font_path_en_bold": r"C:\Windows\Fonts\arialbd.ttf",
    },
    "colors": {
        "background": "#0b1021",
        "background_card": "#16203a",
        "border_card": "#2c3e6b",
        "text_primary": "#FFFFFF",
        "text_secondary": "#B0C4DE",
        "accent_yellow": "#FFD700",
        "accent_blue": "#00BFFF",
        "accent_green": "#00FA9A",
        "accent_red": "#FF6B6B",
    },
    "audio": {
        "bgm_enabled": True,
        "bgm_volume": 0.08,
        "sfx_enabled": True,
        "sfx_volume": 0.25,
    },
    "validation": {
        "max_retries": 2,
        "allowed_min_duration": 20.0,
        "allowed_max_duration": 60.0,
    },
}


class Config:
    def __init__(self, config_path: Path = CONFIG_PATH):
        self.root_dir = ROOT_DIR
        self.input_dir = ROOT_DIR / "input"
        self.output_dir = ROOT_DIR / "output"
        self.videos_dir = self.output_dir / "videos"
        self.audio_dir = self.output_dir / "audio"
        self.subtitles_dir = self.output_dir / "subtitles"
        self.scripts_dir = self.output_dir / "scripts"
        self.metadata_dir = self.output_dir / "metadata"
        self.thumbnails_dir = self.output_dir / "thumbnails"
        self.logs_dir = self.output_dir / "logs"
        self.visuals_dir = self.output_dir / "visuals"
        self.assets_dir = ROOT_DIR / "assets"
        self.sfx_dir = self.assets_dir / "sfx"
        self.bgm_dir = self.assets_dir / "bgm"

        for d in [
            self.input_dir,
            self.output_dir,
            self.videos_dir,
            self.audio_dir,
            self.subtitles_dir,
            self.scripts_dir,
            self.metadata_dir,
            self.thumbnails_dir,
            self.logs_dir,
            self.visuals_dir,
            self.sfx_dir,
            self.bgm_dir,
        ]:
            d.mkdir(parents=True, exist_ok=True)

        self._data = DEFAULT_SETTINGS.copy()
        if config_path.exists():
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    user_settings = json.load(f)
                    for k, v in user_settings.items():
                        if isinstance(v, dict) and k in self._data:
                            self._data[k].update(v)
                        else:
                            self._data[k] = v
            except Exception as e:
                print(f"Warning: Failed to parse {config_path}: {e}")

        # Binaries
        self.ffmpeg_path = self._resolve_binary("ffmpeg")
        self.ffprobe_path = self._resolve_binary("ffprobe")
        self.python_path = r"C:\Users\user\AppData\Local\Python\bin\python.exe"

        # API keys
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "")
        self.gemini_api_key2 = os.getenv("GEMINI_API_KEY2", "")
        self.gemini_api_keys = [
            k for k in (self.gemini_api_key, self.gemini_api_key2) if k
        ]

    def _resolve_binary(self, name: str) -> str:
        # Check standard PATH
        found = shutil.which(name)
        if found:
            return found
        # Check known WinGet path
        winget_pattern = Path(
            r"C:\Users\user\AppData\Local\Microsoft\WinGet\Packages"
        )
        if winget_pattern.exists():
            candidates = list(winget_pattern.glob(f"**/{name}.exe"))
            if candidates:
                return str(candidates[0])
        return name

    @property
    def video(self) -> dict:
        return self._data.get("video", {})

    @property
    def tts(self) -> dict:
        return self._data.get("tts", {})

    @property
    def fonts(self) -> dict:
        return self._data.get("fonts", {})

    @property
    def colors(self) -> dict:
        return self._data.get("colors", {})

    @property
    def audio(self) -> dict:
        return self._data.get("audio", {})

    @property
    def sfx(self) -> dict:
        return self._data.get("sfx", {})

    @property
    def validation(self) -> dict:
        return self._data.get("validation", {})


config = Config()
