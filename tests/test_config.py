from __future__ import annotations

import json
import sys
from pathlib import Path

from src.config.manager import AppConfig, ConfigManager, ProfileConfig
from src.paths import (
    BUILTIN_AUDIO_REL,
    BUILTIN_TEMPLATE_REL,
    BUILTIN_TEST_IMAGE_REL,
    get_app_dir,
    get_builtin_audio_path,
    get_builtin_test_image_path,
    get_resource_dir,
    resolve_resource_path,
)


def test_paths_non_frozen():
    app_dir = get_app_dir()
    res_dir = get_resource_dir()
    assert app_dir.exists()
    assert res_dir.exists()
    assert resolve_resource_path(BUILTIN_TEMPLATE_REL) == (res_dir / BUILTIN_TEMPLATE_REL)


def test_paths_frozen_onedir(monkeypatch, tmp_path):
    exe_dir = tmp_path / "dist_app"
    exe_dir.mkdir()
    internal_dir = exe_dir / "_internal"
    internal_dir.mkdir()
    fake_exe = exe_dir / "ArknightsGuardPlugin.exe"
    fake_exe.write_text("", encoding="utf-8")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setattr(sys, "_MEIPASS", str(internal_dir), raising=False)

    assert get_app_dir() == exe_dir
    assert get_resource_dir() == internal_dir


def test_default_config_has_pc_and_emulator_profiles(tmp_path):
    cfg_path = tmp_path / "config.json"
    mgr = ConfigManager(cfg_path)
    cfg = mgr.load()

    assert cfg.active_profile == "PC 端"
    assert "PC 端" in cfg.profiles
    assert "模拟器端" in cfg.profiles

    pc = cfg.profiles["PC 端"]
    assert pc.mode == "win32"
    assert pc.screencap_method == "FramePool"
    assert pc.roi_rel == [0.0, 0.12, 0.18, 0.72]
    assert pc.threshold == 0.75

    emu = cfg.profiles["模拟器端"]
    assert emu.mode == "adb"
    assert emu.threshold == 0.75

    assert cfg.templates[0].path == BUILTIN_TEMPLATE_REL
    assert cfg.templates[0].color_filter == "red"


def test_config_roundtrip_and_profile_switch_preserves_global_settings(tmp_path):
    cfg_path = tmp_path / "config.json"
    mgr = ConfigManager(cfg_path)
    cfg = mgr.load()

    cfg.profiles["PC 端"].target_name = "明日方舟"
    cfg.profiles["PC 端"].threshold = 0.81
    cfg.profiles["PC 端"].roi_rel = [0.02, 0.15, 0.14, 0.65]
    cfg.audio.file_path = "D:/music/yuai.mp3"
    cfg.audio.start_sec = 42.5
    cfg.audio.duration_sec = 12.0
    cfg.audio.fadeout_sec = 2.0
    cfg.audio.volume = 0.65
    cfg.audio.retrigger_policy = "ignore"
    cfg.trigger.mode = "once_per_match"
    cfg.trigger.debounce_frames = 4
    cfg.trigger.auto_reset_sec = 6.5
    cfg.trigger.fps = 4
    cfg.active_profile = "模拟器端"

    mgr.save(cfg)
    reloaded = mgr.load()

    assert reloaded.active_profile == "模拟器端"
    assert reloaded.profiles["PC 端"].target_name == "明日方舟"
    assert reloaded.profiles["PC 端"].threshold == 0.81
    assert reloaded.profiles["PC 端"].roi_rel == [0.02, 0.15, 0.14, 0.65]
    assert reloaded.audio.file_path == "D:/music/yuai.mp3"
    assert reloaded.audio.start_sec == 42.5
    assert reloaded.audio.retrigger_policy == "ignore"
    assert reloaded.trigger.mode == "once_per_match"
    assert reloaded.trigger.debounce_frames == 4
    assert reloaded.trigger.auto_reset_sec == 6.5
    assert reloaded.trigger.fps == 4


def test_corrupted_json_falls_back_to_defaults_without_crash(tmp_path):
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text("{broken json!!!", encoding="utf-8")

    mgr = ConfigManager(cfg_path)
    cfg = mgr.load()

    assert isinstance(cfg, AppConfig)
    assert "PC 端" in cfg.profiles
    assert "模拟器端" in cfg.profiles


def test_partial_json_fills_missing_fields(tmp_path):
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps({"active_profile": "不存在的方案", "profiles": {"自定义": {"mode": "win32"}}}),
        encoding="utf-8",
    )

    mgr = ConfigManager(cfg_path)
    cfg = mgr.load()

    assert "自定义" in cfg.profiles
    assert isinstance(cfg.profiles["自定义"], ProfileConfig)
    assert cfg.active_profile in cfg.profiles


def test_builtin_audio_and_sample_paths_non_frozen_and_frozen(monkeypatch, tmp_path):
    assert get_builtin_audio_path().exists()
    assert get_builtin_test_image_path().exists()

    exe_dir = tmp_path / "dist_onefile"
    exe_dir.mkdir()
    meipass_dir = tmp_path / "_MEI99999"
    (meipass_dir / "assets" / "audio").mkdir(parents=True)
    (meipass_dir / "assets" / "samples").mkdir(parents=True)
    (meipass_dir / BUILTIN_AUDIO_REL).write_bytes(b"fake-mp3")
    (meipass_dir / BUILTIN_TEST_IMAGE_REL).write_bytes(b"fake-jpg")
    fake_exe = exe_dir / "ArknightsGuardPlugin.exe"
    fake_exe.write_text("", encoding="utf-8")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass_dir), raising=False)

    assert get_builtin_audio_path() == meipass_dir / BUILTIN_AUDIO_REL
    assert get_builtin_test_image_path() == meipass_dir / BUILTIN_TEST_IMAGE_REL


def test_default_audio_config_uses_builtin_yuai_from_start(tmp_path):
    cfg_path = tmp_path / "config.json"
    cfg = ConfigManager(cfg_path).load()
    assert cfg.audio.file_path == BUILTIN_AUDIO_REL
    assert cfg.audio.start_sec == 0.0
    assert cfg.audio.duration_sec == 0.0
    assert cfg.audio.fadeout_sec == 1.5

    # Empty file_path in an older config falls back to builtin audio
    cfg_path.write_text(json.dumps({"audio": {"file_path": ""}}), encoding="utf-8")
    migrated = ConfigManager(cfg_path).load()
    assert migrated.audio.file_path == BUILTIN_AUDIO_REL
    assert migrated.audio.start_sec == 0.0
    assert migrated.audio.duration_sec == 0.0


def test_old_builtin_white_template_migrates_to_builtin_red(tmp_path):
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "templates": [
                    {
                        "name": "默认白色淘汰图标",
                        "path": "assets/templates/eliminated_white_default.png",
                        "enabled": True,
                        "white_filter": True,
                        "multi_scale": True,
                        "builtin": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    migrated = ConfigManager(cfg_path).load()
    assert migrated.templates[0].path == BUILTIN_TEMPLATE_REL
    assert migrated.templates[0].color_filter == "red"
    assert migrated.templates[0].name == "默认红色淘汰图标"
