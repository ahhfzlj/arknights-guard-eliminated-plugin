from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from src.paths import BUILTIN_AUDIO_REL, BUILTIN_TEMPLATE_REL, get_default_config_path

DEFAULT_BUILTIN_TEMPLATE_REL = BUILTIN_TEMPLATE_REL
DEFAULT_BUILTIN_AUDIO_REL = BUILTIN_AUDIO_REL


@dataclass
class ProfileConfig:
    mode: str = "win32"  # "win32" | "adb"
    target_name: str = ""
    screencap_method: str = "FramePool"
    roi_rel: list[float] = field(default_factory=lambda: [0.0, 0.12, 0.18, 0.72])
    threshold: float = 0.75

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "ProfileConfig":
        if not isinstance(data, dict):
            return cls()
        defaults = cls()
        roi = data.get("roi_rel", defaults.roi_rel)
        if not (isinstance(roi, list) and len(roi) == 4):
            roi = list(defaults.roi_rel)
        else:
            try:
                roi = [float(v) for v in roi]
            except (TypeError, ValueError):
                roi = list(defaults.roi_rel)

        mode = str(data.get("mode", defaults.mode))
        if mode not in ("win32", "adb"):
            mode = defaults.mode

        try:
            threshold = float(data.get("threshold", defaults.threshold))
        except (TypeError, ValueError):
            threshold = defaults.threshold
        threshold = max(0.30, min(0.99, threshold))

        return cls(
            mode=mode,
            target_name=str(data.get("target_name", defaults.target_name)),
            screencap_method=str(data.get("screencap_method", defaults.screencap_method)),
            roi_rel=roi,
            threshold=threshold,
        )


@dataclass
class AudioConfig:
    file_path: str = DEFAULT_BUILTIN_AUDIO_REL
    start_sec: float = 0.0
    duration_sec: float = 0.0  # 0.0 means play until natural end
    fadeout_sec: float = 1.5
    volume: float = 0.8
    retrigger_policy: str = "interrupt"  # "interrupt" | "ignore"

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "AudioConfig":
        if not isinstance(data, dict):
            return cls()
        defaults = cls()

        def _f(key: str, default: float, low: float, high: float) -> float:
            try:
                val = float(data.get(key, default))
            except (TypeError, ValueError):
                return default
            return max(low, min(high, val))

        policy = str(data.get("retrigger_policy", defaults.retrigger_policy))
        if policy not in ("interrupt", "ignore"):
            policy = defaults.retrigger_policy

        raw_path = str(data.get("file_path", "")).strip()
        file_path = raw_path if raw_path else defaults.file_path

        return cls(
            file_path=file_path,
            start_sec=_f("start_sec", defaults.start_sec, 0.0, 36000.0),
            duration_sec=_f("duration_sec", defaults.duration_sec, 0.0, 3600.0),
            fadeout_sec=_f("fadeout_sec", defaults.fadeout_sec, 0.0, 60.0),
            volume=_f("volume", defaults.volume, 0.0, 1.0),
            retrigger_policy=policy,
        )


@dataclass
class TriggerConfig:
    mode: str = "incremental"  # "incremental" | "once_per_match"
    debounce_frames: int = 3
    auto_reset_sec: float = 5.0
    fps: int = 3

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "TriggerConfig":
        if not isinstance(data, dict):
            return cls()
        defaults = cls()

        mode = str(data.get("mode", defaults.mode))
        if mode not in ("incremental", "once_per_match"):
            mode = defaults.mode

        try:
            debounce = max(1, min(15, int(data.get("debounce_frames", defaults.debounce_frames))))
        except (TypeError, ValueError):
            debounce = defaults.debounce_frames

        try:
            auto_reset = max(0.5, min(60.0, float(data.get("auto_reset_sec", defaults.auto_reset_sec))))
        except (TypeError, ValueError):
            auto_reset = defaults.auto_reset_sec

        try:
            fps = max(1, min(10, int(data.get("fps", defaults.fps))))
        except (TypeError, ValueError):
            fps = defaults.fps

        return cls(
            mode=mode,
            debounce_frames=debounce,
            auto_reset_sec=auto_reset,
            fps=fps,
        )


@dataclass
class TemplateEntry:
    name: str
    path: str
    enabled: bool = True
    color_filter: str = "red"  # "red" | "white" | "none"
    multi_scale: bool = True
    builtin: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "TemplateEntry | None":
        if not isinstance(data, dict) or not data.get("path"):
            return None
        raw_cf = data.get("color_filter")
        if raw_cf in ("red", "white", "none"):
            color_filter = str(raw_cf)
        elif "white_filter" in data:
            color_filter = "white" if bool(data.get("white_filter")) else "none"
        else:
            color_filter = "none"

        path = str(data["path"])
        name = str(data.get("name", Path(path).stem))
        builtin = bool(data.get("builtin", False))
        # Migrate legacy builtin white template to builtin red template
        if builtin and path == "assets/templates/eliminated_white_default.png":
            path = DEFAULT_BUILTIN_TEMPLATE_REL
            name = "默认红色淘汰图标"
            color_filter = "red"

        return cls(
            name=name,
            path=path,
            enabled=bool(data.get("enabled", True)),
            color_filter=color_filter,
            multi_scale=bool(data.get("multi_scale", True)),
            builtin=builtin,
        )


def default_profiles() -> dict[str, ProfileConfig]:
    return {
        "PC 端": ProfileConfig(
            mode="win32",
            target_name="",
            screencap_method="FramePool",
            roi_rel=[0.0, 0.12, 0.18, 0.72],
            threshold=0.75,
        ),
        "模拟器端": ProfileConfig(
            mode="adb",
            target_name="",
            screencap_method="FramePool",
            roi_rel=[0.0, 0.12, 0.18, 0.72],
            threshold=0.75,
        ),
    }


def default_templates() -> list[TemplateEntry]:
    return [
        TemplateEntry(
            name="默认红色淘汰图标",
            path=DEFAULT_BUILTIN_TEMPLATE_REL,
            enabled=True,
            color_filter="red",
            multi_scale=True,
            builtin=True,
        )
    ]


@dataclass
class AppConfig:
    active_profile: str = "PC 端"
    profiles: dict[str, ProfileConfig] = field(default_factory=default_profiles)
    audio: AudioConfig = field(default_factory=AudioConfig)
    trigger: TriggerConfig = field(default_factory=TriggerConfig)
    templates: list[TemplateEntry] = field(default_factory=default_templates)

    def current_profile(self) -> ProfileConfig:
        if self.active_profile not in self.profiles:
            self.active_profile = next(iter(self.profiles))
        return self.profiles[self.active_profile]

    def to_dict(self) -> dict[str, Any]:
        return {
            "active_profile": self.active_profile,
            "profiles": {k: asdict(v) for k, v in self.profiles.items()},
            "audio": asdict(self.audio),
            "trigger": asdict(self.trigger),
            "templates": [asdict(t) for t in self.templates],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "AppConfig":
        if not isinstance(data, dict):
            return cls()

        raw_profiles = data.get("profiles")
        profiles: dict[str, ProfileConfig] = {}
        if isinstance(raw_profiles, dict):
            for name, pdata in raw_profiles.items():
                if isinstance(name, str) and name.strip():
                    profiles[name] = ProfileConfig.from_dict(pdata)
        if not profiles:
            profiles = default_profiles()

        active_profile = str(data.get("active_profile", "PC 端"))
        if active_profile not in profiles:
            active_profile = next(iter(profiles))

        raw_templates = data.get("templates")
        templates: list[TemplateEntry] = []
        if isinstance(raw_templates, list):
            for item in raw_templates:
                entry = TemplateEntry.from_dict(item)
                if entry is not None:
                    templates.append(entry)
        if not templates:
            templates = default_templates()

        return cls(
            active_profile=active_profile,
            profiles=profiles,
            audio=AudioConfig.from_dict(data.get("audio")),
            trigger=TriggerConfig.from_dict(data.get("trigger")),
            templates=templates,
        )


class ConfigManager:
    """Persist and restore application configuration JSON."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else get_default_config_path()

    def load(self) -> AppConfig:
        if not self.path.exists():
            return AppConfig()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            return AppConfig()
        return AppConfig.from_dict(raw)

    def save(self, config: AppConfig) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(config.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
