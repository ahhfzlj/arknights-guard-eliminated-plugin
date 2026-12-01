from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np

from maa.define import MaaAdbInputMethodEnum, MaaWin32InputMethodEnum, MaaWin32ScreencapMethodEnum
from src.capture.backend import AdbDeviceInfo, ReadOnlyCaptureSession, WindowInfo, resolve_win32_screencap_method
from src.capture.worker import CaptureWorker
from src.config.manager import TriggerConfig
from src.vision.detector import EliminationDetector, TemplateSpec


def test_resolve_win32_screencap_method_defaults_to_framepool():
    assert resolve_win32_screencap_method("FramePool") == MaaWin32ScreencapMethodEnum.FramePool
    assert resolve_win32_screencap_method("DXGI_DesktopDup") == MaaWin32ScreencapMethodEnum.DXGI_DesktopDup
    assert resolve_win32_screencap_method("PrintWindow") == MaaWin32ScreencapMethodEnum.PrintWindow
    assert resolve_win32_screencap_method("UnknownMethod") == MaaWin32ScreencapMethodEnum.FramePool


def test_win32_and_adb_controllers_explicitly_disable_all_inputs(monkeypatch):
    captured_calls: list[dict] = []

    class FakeJob:
        succeeded = True

        def wait(self):
            return self

    class FakeWin32Controller:
        def __init__(self, hWnd, screencap_method=None, mouse_method=None, keyboard_method=None):
            captured_calls.append(
                {
                    "type": "win32",
                    "hwnd": hWnd,
                    "screencap_method": screencap_method,
                    "mouse_method": mouse_method,
                    "keyboard_method": keyboard_method,
                }
            )
            self._img = np.zeros((1080, 1920, 3), dtype=np.uint8)

        def post_connection(self):
            return FakeJob()

        def post_screencap(self):
            return FakeJob()

        @property
        def cached_image(self):
            return self._img

        def post_inactive(self):
            return FakeJob()

    class FakeAdbController:
        def __init__(self, adb_path, address, screencap_methods=None, input_methods=None, config=None, agent_path=None):
            captured_calls.append(
                {
                    "type": "adb",
                    "adb_path": adb_path,
                    "address": address,
                    "screencap_methods": screencap_methods,
                    "input_methods": input_methods,
                }
            )
            self._img = np.zeros((720, 1280, 3), dtype=np.uint8)

        def post_connection(self):
            return FakeJob()

        def post_screencap(self):
            return FakeJob()

        @property
        def cached_image(self):
            return self._img

    import src.capture.backend as backend_mod

    monkeypatch.setattr(backend_mod, "Win32Controller", FakeWin32Controller)
    monkeypatch.setattr(backend_mod, "AdbController", FakeAdbController)
    monkeypatch.setattr(backend_mod, "init_maa_toolkit", lambda *_args, **_kwargs: True)

    session = ReadOnlyCaptureSession()
    assert session.connect_win32(WindowInfo(hwnd=12345, window_name="Test", class_name="Cls"), "FramePool")
    frame1 = session.grab_frame()
    assert frame1 is not None and frame1.shape == (1080, 1920, 3)

    adb_dev = AdbDeviceInfo(
        name="MuMu12",
        adb_path=Path("adb.exe"),
        address="127.0.0.1:16384",
        screencap_methods=0,
        input_methods=0,
        config={},
    )
    assert session.connect_adb(adb_dev)
    frame2 = session.grab_frame()
    assert frame2 is not None and frame2.shape == (720, 1280, 3)
    session.close()

    assert captured_calls[0]["mouse_method"] == MaaWin32InputMethodEnum.Null
    assert captured_calls[0]["keyboard_method"] == MaaWin32InputMethodEnum.Null
    assert captured_calls[0]["screencap_method"] == MaaWin32ScreencapMethodEnum.FramePool
    assert captured_calls[1]["input_methods"] == MaaAdbInputMethodEnum.Null


def test_capture_worker_processes_frames_and_triggers_once_after_debounce():
    ref_path = Path(__file__).resolve().parent / "fixtures" / "eliminated_full_game_ref.jpg"
    tmpl_path = Path(__file__).resolve().parent.parent / "assets" / "templates" / "eliminated_red_default.png"
    ref = cv2.imread(str(ref_path))
    spec = TemplateSpec.from_file("default_red", tmpl_path, color_filter="red", multi_scale=True)
    assert ref is not None and spec is not None

    # Upscale full-game screenshot to 1920x866 inside a 1920x1080 canvas
    canvas = np.zeros((1080, 1920, 3), dtype=np.uint8)
    scaled_ref = cv2.resize(ref, (1920, 866))
    canvas[0:866, 0:1920] = scaled_ref

    class FakeSession:
        def grab_frame(self):
            return canvas

        def close(self):
            pass

    worker = CaptureWorker(
        session=FakeSession(),
        detector=EliminationDetector([spec]),
        roi_rel=[0.0, 0.10, 0.20, 0.72],
        threshold=0.75,
        trigger_cfg=TriggerConfig(mode="incremental", debounce_frames=3, auto_reset_sec=5.0, fps=3),
    )

    triggered = []
    snapshots = []
    worker.triggered.connect(lambda count: triggered.append(count))
    worker.frame_processed.connect(lambda snap: snapshots.append(snap))

    # Process 4 frames synchronously via step_once()
    for i in range(4):
        worker.step_once(now=float(i) * 0.3)

    assert len(snapshots) == 4
    assert snapshots[-1].raw_count == 3
    assert snapshots[-1].confirmed_count == 3
    assert triggered == [3]  # triggered strictly once on frame 3
