"""Visual animation effects and progressive disclosure generator."""

import logging
from pathlib import Path
from typing import Any, Dict, List, Tuple
from PIL import Image, ImageDraw

from src.visuals.diagrams import DiagramRenderer

logger = logging.getLogger(__name__)


class AnimationManager:
    """Manages visual animations and progressive disclosure frames for scenes."""

    def __init__(self):
        self.renderer = DiagramRenderer()

    def generate_scene_frames(
        self,
        scene: Dict[str, Any],
        script: Dict[str, Any],
        output_dir: Path,
    ) -> List[Path]:
        """Generate static or sequential visual frames for a scene."""
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        scene_id = scene.get("scene_id", 1)
        base_frame_path = output_dir / f"scene_{scene_id}_frame.png"

        # Render primary scene visual
        self.renderer.render_scene(scene, script, base_frame_path)
        return [base_frame_path]

    @staticmethod
    def build_ffmpeg_motion_filter(duration: float, zoom_rate: float = 0.04) -> str:
        """Create a subtle dynamic Ken-Burns zoom effect filter for FFmpeg."""
        total_frames = int(duration * 30)
        # Smooth subtle zoom from 1.0 to 1.0 + zoom_rate
        return f"zoompan=z='min(zoom+{zoom_rate}/{total_frames},1.{int(zoom_rate*100):02d})':d={total_frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1080x1920:fps=30"
