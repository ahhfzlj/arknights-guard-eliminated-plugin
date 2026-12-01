from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from PySide6.QtWidgets import QApplication

import main as app_main
from src.config.manager import ConfigManager
from src.paths import BUILTIN_AUDIO_REL
from src.ui.main_window import BUILTIN_AUDIO_DISPLAY, MainWindow


def test_main_window_smoke_and_profile_switching(tmp_path):
    app = QApplication.instance() or QApplication([])
    cfg_mgr = ConfigManager(tmp_path / "config.json")
    win = MainWindow(config_manager=cfg_mgr)
    try:
        assert win.profile_combo.count() >= 2
        # Default audio starts as builtin Yuai at 0.0s, full length (0.0 -> "放完")
        assert win.audio_path_edit.text() == BUILTIN_AUDIO_DISPLAY
        assert win._config.audio.file_path == BUILTIN_AUDIO_REL
        assert win.start_sec_spin.value() == 0.0
        assert win.duration_sec_spin.value() == 0.0
        assert win.duration_sec_spin.specialValueText() == "放完"

        win.audio_path_edit.setText("D:/audio/test.mp3")
        win.start_sec_spin.setValue(5.0)
        win.duration_sec_spin.setValue(12.0)
        win.threshold_slider.setValue(80)
        assert win._config.profiles["PC 端"].threshold == 0.80

        # Switch to 模拟器端 -> audio setting persists globally, profile threshold loads separately
        win.profile_combo.setCurrentText("模拟器端")
        assert win.audio_path_edit.text() == "D:/audio/test.mp3"
        assert win._config.current_profile().mode == "adb"
        assert win.threshold_slider.value() == 75

        # Restore builtin Yuai audio
        win.restore_builtin_audio_btn.click()
        assert win.audio_path_edit.text() == BUILTIN_AUDIO_DISPLAY
        assert win._config.audio.file_path == BUILTIN_AUDIO_REL
        assert win.start_sec_spin.value() == 0.0
        assert win.duration_sec_spin.value() == 0.0

        win.manual_reset()
        assert "已手动重置本局" in win.status_label.text()
    finally:
        win.close()
        app.processEvents()


def test_main_window_simulation_and_builtin_image_test(tmp_path):
    app = QApplication.instance() or QApplication([])
    cfg_mgr = ConfigManager(tmp_path / "config.json")
    win = MainWindow(config_manager=cfg_mgr)
    played: list[tuple[str, float]] = []

    def fake_play_clip(**kwargs):
        played.append((kwargs["file_path"], kwargs["start_sec"]))
        return True, ""

    win._audio.play_clip = fake_play_clip  # type: ignore[method-assign]
    try:
        win.sim_plus_one_btn.click()
        assert "当前淘汰数: 1" in win.count_label.text()
        assert len(played) == 1
        assert played[0] == (BUILTIN_AUDIO_REL, 0.0)

        win.sim_plus_two_btn.click()
        assert "当前淘汰数: 3" in win.count_label.text()
        assert len(played) == 2

        win.manual_reset()
        win.test_builtin_img_btn.click()
        assert "当前淘汰数: 3" in win.count_label.text()
        assert len(played) == 3
        assert win.preview_label.pixmap() is not None and not win.preview_label.pixmap().isNull()
    finally:
        win.close()
        app.processEvents()


def test_self_check_entry():
    assert app_main.run_self_check() == 0
