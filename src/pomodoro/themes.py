"""Visual themes and background image resolver for English Study Pomodoro videos."""

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.config import config

SUPPORTED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


@dataclass(frozen=True)
class PomodoroTheme:
    name: str
    label_ja: str
    default_bg: str
    bg_overlay_rgba: Tuple[int, int, int, int]
    card_bg_rgba: Tuple[int, int, int, int]
    card_secondary_rgba: Tuple[int, int, int, int]
    card_border_rgba: Tuple[int, int, int, int]
    frame_border_rgba: Tuple[int, int, int, int]
    text_primary: Tuple[int, int, int]
    text_secondary: Tuple[int, int, int]
    text_muted: Tuple[int, int, int]
    accent: Tuple[int, int, int]
    accent_text: Tuple[int, int, int]
    ring_track_rgba: Tuple[int, int, int, int]
    ring_fill_focus: Tuple[int, int, int]
    ring_fill_break: Tuple[int, int, int]
    bar_track_rgba: Tuple[int, int, int, int]
    blur_radius: float = 3.0


THEMES: Dict[str, PomodoroTheme] = {
    "editorial_light": PomodoroTheme(
        name="editorial_light",
        label_ja="モノクロ雑誌ライト",
        default_bg="bg_06_alpine_sunrise.jpg",
        bg_overlay_rgba=(244, 242, 236, 82),
        card_bg_rgba=(248, 246, 240, 224),
        card_secondary_rgba=(238, 234, 224, 214),
        card_border_rgba=(28, 27, 25, 190),
        frame_border_rgba=(248, 246, 240, 170),
        text_primary=(20, 20, 20),
        text_secondary=(64, 60, 54),
        text_muted=(118, 113, 105),
        accent=(20, 20, 20),
        accent_text=(248, 246, 240),
        ring_track_rgba=(208, 203, 193, 255),
        ring_fill_focus=(20, 20, 20),
        ring_fill_break=(92, 76, 56),
        bar_track_rgba=(208, 203, 193, 255),
        blur_radius=2.5,
    ),
    "midnight_dark": PomodoroTheme(
        name="midnight_dark",
        label_ja="深夜書斎ダーク",
        default_bg="bg_09_milky_way.jpg",
        bg_overlay_rgba=(14, 15, 22, 105),
        card_bg_rgba=(20, 22, 30, 212),
        card_secondary_rgba=(30, 33, 44, 198),
        card_border_rgba=(232, 223, 205, 110),
        frame_border_rgba=(232, 223, 205, 95),
        text_primary=(246, 242, 234),
        text_secondary=(206, 199, 186),
        text_muted=(154, 149, 140),
        accent=(232, 194, 122),
        accent_text=(20, 20, 24),
        ring_track_rgba=(68, 72, 86, 255),
        ring_fill_focus=(232, 194, 122),
        ring_fill_break=(144, 196, 178),
        bar_track_rgba=(68, 72, 86, 255),
        blur_radius=2.0,
    ),
    "sepia_press": PomodoroTheme(
        name="sepia_press",
        label_ja="セピア新聞クラシック",
        default_bg="bg_01_sunset_biplane.jpg",
        bg_overlay_rgba=(38, 29, 20, 96),
        card_bg_rgba=(243, 236, 222, 222),
        card_secondary_rgba=(232, 222, 204, 212),
        card_border_rgba=(72, 54, 38, 185),
        frame_border_rgba=(243, 236, 222, 155),
        text_primary=(42, 31, 22),
        text_secondary=(86, 68, 52),
        text_muted=(132, 112, 92),
        accent=(76, 52, 34),
        accent_text=(248, 242, 230),
        ring_track_rgba=(198, 186, 168, 255),
        ring_fill_focus=(76, 52, 34),
        ring_fill_break=(136, 94, 54),
        bar_track_rgba=(198, 186, 168, 255),
        blur_radius=2.5,
    ),
}


def get_theme(name: str) -> PomodoroTheme:
    key = (name or "editorial_light").strip().lower()
    return THEMES.get(key, THEMES["editorial_light"])


def list_background_images(bg_dir: Optional[Path] = None) -> List[Path]:
    target = Path(bg_dir) if bg_dir else (config.assets_dir / "pomodoro_bg")
    if not target.exists():
        return []
    imgs = [
        p for p in target.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_IMAGE_EXTS
    ]
    return sorted(imgs, key=lambda p: p.name.lower())


def resolve_background_image(
    theme_name: str,
    bg_override: Optional[str] = None,
    episode: Optional[int] = None,
    bg_dir: Optional[Path] = None,
) -> Optional[Path]:
    """Resolve background image path: explicit override > episode rotation > theme default > first available."""
    target_dir = Path(bg_dir) if bg_dir else (config.assets_dir / "pomodoro_bg")

    if bg_override:
        cand = Path(bg_override)
        if cand.exists():
            return cand
        cand_in_dir = target_dir / bg_override
        if cand_in_dir.exists():
            return cand_in_dir

    available = list_background_images(target_dir)
    if episode is not None and episode >= 1 and available:
        return available[(episode - 1) % len(available)]

    theme = get_theme(theme_name)
    default_cand = target_dir / theme.default_bg
    if default_cand.exists():
        return default_cand

    return available[0] if available else None


def resolve_phase_backgrounds(
    theme_name: str,
    bg_override: Optional[str] = None,
    episode: Optional[int] = None,
    bg_dir: Optional[Path] = None,
) -> Dict[str, Optional[Path]]:
    """Resolve 3 distinct background photos for intro, focus, and break phases."""
    target_dir = Path(bg_dir) if bg_dir else (config.assets_dir / "pomodoro_bg")
    available = list_background_images(target_dir)

    focus_bg = resolve_background_image(theme_name, bg_override=bg_override, episode=episode, bg_dir=target_dir)
    if len(available) < 2:
        return {"intro": focus_bg, "focus": focus_bg, "break": focus_bg}

    # Rotate 3 distinct indices per episode so intro, focus, and break each have a fresh scenic photo
    if bg_override and focus_bg in available:
        base_idx = available.index(focus_bg)
        intro_bg = available[(base_idx + 1) % len(available)]
        break_bg = available[(base_idx + 2) % len(available)]
    elif episode is not None and episode >= 1:
        ep_base = ((episode - 1) * 3) % len(available)
        intro_bg = available[ep_base % len(available)]
        focus_bg = available[(ep_base + 1) % len(available)]
        break_bg = available[(ep_base + 2) % len(available)]
    else:
        base_idx = available.index(focus_bg) if focus_bg in available else 0
        intro_bg = available[(base_idx + 1) % len(available)]
        break_bg = available[(base_idx + 2) % len(available)]

    return {
        "intro": intro_bg,
        "focus": focus_bg,
        "break": break_bg,
    }
