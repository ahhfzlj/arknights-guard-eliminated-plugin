from __future__ import annotations

import sys
from pathlib import Path

BUILTIN_TEMPLATE_REL = "assets/templates/eliminated_red_default.png"
BUILTIN_AUDIO_REL = "assets/audio/yuai_sifeng.mp3"
BUILTIN_TEST_IMAGE_REL = "assets/samples/eliminated_full_game_ref.jpg"


def get_app_dir() -> Path:
    """Return writable application directory (project root or exe directory when frozen)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_resource_dir() -> Path:
    """Return read-only bundled resource directory (project root or sys._MEIPASS)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent.parent


def resolve_resource_path(relative_or_abs: str | Path) -> Path:
    """Resolve a path relative to resource dir unless already absolute."""
    p = Path(relative_or_abs)
    if p.is_absolute():
        return p
    # Check writable app_dir first (user overrides / user templates), then bundled resource_dir.
    app_candidate = get_app_dir() / p
    if app_candidate.exists():
        return app_candidate
    return get_resource_dir() / p


def get_user_templates_dir() -> Path:
    """Return writable directory for user-captured custom templates."""
    d = get_app_dir() / "user_templates"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_default_config_path() -> Path:
    """Return path to config.json beside the executable / project root."""
    return get_app_dir() / "config.json"


def get_builtin_audio_path() -> Path:
    """Return resolved path to the bundled default Yuai MP3."""
    return resolve_resource_path(BUILTIN_AUDIO_REL)


def get_builtin_test_image_path() -> Path:
    """Return resolved path to the bundled static test sample image."""
    return resolve_resource_path(BUILTIN_TEST_IMAGE_REL)
