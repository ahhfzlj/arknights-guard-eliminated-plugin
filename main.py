from __future__ import annotations

import argparse
import ctypes
import sys

import cv2
import numpy as np
import pygame
from PySide6.QtWidgets import QApplication

from src.capture.backend import init_maa_toolkit
from src.capture.normalizer import normalize_frame
from src.config.manager import ConfigManager
from src.paths import get_builtin_audio_path, get_builtin_test_image_path, resolve_resource_path
from src.ui.hotkey import GlobalHotkeyFilter
from src.ui.main_window import MainWindow
from src.ui.theme import DARK_QSS
from src.vision.detector import EliminationDetector, TemplateSpec


def enable_dpi_awareness() -> None:
    """Enable per-monitor DPI awareness on Windows before creating Qt GUI."""
    if sys.platform != "win32":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE = 2
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


def run_self_check() -> int:
    """Verify bundled maafw DLLs, default template, detector, and pygame.mixer load offline."""
    ok_toolkit = init_maa_toolkit()
    if not ok_toolkit:
        print("SELF_CHECK_FAIL: Toolkit.init_option failed", file=sys.stderr)
        return 2

    cfg = ConfigManager().load()
    default_entry = cfg.templates[0]
    tmpl_path = resolve_resource_path(default_entry.path)
    spec = TemplateSpec.from_file(
        default_entry.name,
        tmpl_path,
        color_filter=default_entry.color_filter,
        multi_scale=default_entry.multi_scale,
    )
    if spec is None:
        print(f"SELF_CHECK_FAIL: Cannot load default template {tmpl_path}", file=sys.stderr)
        return 3

    detector = EliminationDetector([spec])
    res = detector.detect(np.zeros((200, 200, 3), dtype=np.uint8), threshold=0.75)
    if res.count != 0:
        print("SELF_CHECK_FAIL: Non-zero detection on blank frame", file=sys.stderr)
        return 4

    sample_path = get_builtin_test_image_path()
    if not sample_path.exists():
        print(f"SELF_CHECK_FAIL: Missing builtin test image {sample_path}", file=sys.stderr)
        return 6
    sample_raw = cv2.imdecode(np.fromfile(str(sample_path), dtype=np.uint8), cv2.IMREAD_COLOR)
    sample_norm = normalize_frame(sample_raw, target_short_side=720)
    if sample_norm is None or detector.detect(sample_norm, threshold=0.75).count != 3:
        print("SELF_CHECK_FAIL: Builtin test image detection mismatch", file=sys.stderr)
        return 7

    audio_path = get_builtin_audio_path()
    if not audio_path.exists():
        print(f"SELF_CHECK_FAIL: Missing builtin audio {audio_path}", file=sys.stderr)
        return 8

    try:
        if pygame.mixer.get_init() is None:
            pygame.mixer.init()
        pygame.mixer.music.load(str(audio_path))
        pygame.mixer.music.play(start=cfg.audio.start_sec)
        pygame.mixer.music.stop()
        pygame.mixer.quit()
    except Exception as exc:
        print(f"SELF_CHECK_FAIL: pygame.mixer init/play failed: {exc}", file=sys.stderr)
        return 5

    print("SELF_CHECK_OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--self-check", action="store_true")
    args, _unknown = parser.parse_known_args(argv)

    if args.self_check:
        return run_self_check()

    enable_dpi_awareness()
    app = QApplication(sys.argv)
    app.setStyleSheet(DARK_QSS)

    window = MainWindow()
    hotkey_filter = GlobalHotkeyFilter(parent=app)
    app.installNativeEventFilter(hotkey_filter)
    hotkey_filter.f9_pressed.connect(window.manual_reset)
    window.show()
    hotkey_filter.register_f9(int(window.winId()))

    try:
        return app.exec()
    finally:
        hotkey_filter.unregister()
        app.removeNativeEventFilter(hotkey_filter)


if __name__ == "__main__":
    raise SystemExit(main())
