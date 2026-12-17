"""Script generation and JSON schema validation module."""

import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.config import config
from src.english_analyzer import EnglishAnalyzer

logger = logging.getLogger(__name__)


class ScriptValidationError(Exception):
    """Raised when generated script fails schema validation."""
    pass


class ScriptGenerator:
    """Coordinates linguistic analysis, validates script schema, and saves script JSON."""

    def __init__(self, analyzer: Optional[EnglishAnalyzer] = None):
        self.analyzer = analyzer or EnglishAnalyzer()

    def generate_script(self, sentence: str, save_path: Optional[Path] = None) -> Dict[str, Any]:
        """Generate and validate the educational script for the sentence."""
        raw_analysis = self.analyzer.analyze(sentence)
        script = self.validate_and_sanitize(raw_analysis)

        if save_path:
            save_path = Path(save_path)
            save_path.parent.mkdir(parents=True, exist_ok=True)
            with open(save_path, "w", encoding="utf-8") as f:
                json.dump(script, f, ensure_ascii=False, indent=2)
            logger.info("Saved script JSON to: %s", save_path)

        return script

    def validate_and_sanitize(self, data: Any) -> Dict[str, Any]:
        """Validate script against schema and attempt repair if necessary."""
        if isinstance(data, str):
            data = self._repair_json_string(data)

        if not isinstance(data, dict):
            raise ScriptValidationError("Script root must be a JSON object (dict).")

        required_root_keys = ["sentence", "natural_translation"]
        for key in required_root_keys:
            if key not in data or not data[key]:
                raise ScriptValidationError(f"Missing or empty required root field: '{key}'")

        # Support both 'beats' (high-stimulus mode) and legacy 'scenes'
        raw_beats = data.get("beats") or data.get("scenes")
        if not isinstance(raw_beats, list) or len(raw_beats) < 3:
            raise ScriptValidationError(
                f"Script must contain at least 3 beats/scenes (found: {len(raw_beats) if isinstance(raw_beats, list) else 0})."
            )

        sanitized_beats = []
        for idx, item in enumerate(raw_beats, start=1):
            if not isinstance(item, dict):
                raise ScriptValidationError(f"Beat/Scene {idx} must be a dictionary.")

            narration = item.get("narration")
            if narration is not None:
                narration = str(narration).strip()
            english_audio = item.get("english_audio")
            if english_audio is not None:
                english_audio = str(english_audio).strip()

            displayed_text = str(item.get("displayed_text") or item.get("display", {}).get("main_text") or narration or "").strip()
            sub_text = str(item.get("sub_text") or item.get("display", {}).get("sub_text") or "").strip()
            highlighted = item.get("highlighted_words") or [item.get("display", {}).get("highlight")] if item.get("display", {}).get("highlight") else []

            sanitized_beat = {
                "beat_id": idx,
                "type": str(item.get("type", "beat")),
                "narration": narration,
                "english_audio": english_audio,
                "displayed_text": displayed_text,
                "badge_text": str(item.get("badge_text", "")),
                "main_lines": item.get("main_lines") or ([[line, "white"] for line in displayed_text.split("\n") if line.strip()]),
                "choices": item.get("choices") or [],
                "sub_text": sub_text,
                "stamp_text": item.get("stamp_text"),
                "focus_phrase": str(item.get("focus_phrase", "")),
                "highlighted_words": highlighted,
                "visual_effect": str(item.get("visual_effect", "editorial_reveal")),
                "reveal_effect": str(item.get("reveal_effect", "none")),
                "reveal_label": str(item.get("reveal_label", "POINT REVEAL")),
                "reveal_start_idx": int(item.get("reveal_start_idx", 1)),
                "camera_motion": str(item.get("camera_motion", "zoom_in")),
                "fixed_duration": item.get("fixed_duration"),
                "speedlines": item.get("speedlines"),
                "flash": item.get("flash"),
                "shake": bool(item.get("shake", False)),
                "sound_effect": item.get("sound_effect"),
                "transition": str(item.get("transition", "cut")),
                "learning_objective": str(item.get("learning_objective", f"Beat {idx}")),
            }
            sanitized_beats.append(sanitized_beat)

        data["beats"] = sanitized_beats
        # Also keep scenes pointer for backwards compatibility
        data["scenes"] = sanitized_beats
        return data

    def _repair_json_string(self, text: str) -> Dict[str, Any]:
        """Attempt to repair slightly malformed JSON string (e.g. Markdown code fences)."""
        # Strip code fences
        cleaned = re.sub(r"^```(?:json)?\s*", "", text.strip(), flags=re.MULTILINE)
        cleaned = re.sub(r"\s*```$", "", cleaned.strip(), flags=re.MULTILINE)

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as err:
            # Try removing trailing commas
            fixed = re.sub(r",\s*([\]}])", r"\1", cleaned)
            try:
                return json.loads(fixed)
            except Exception:
                raise ScriptValidationError(f"Failed to parse and repair JSON script: {err}")
