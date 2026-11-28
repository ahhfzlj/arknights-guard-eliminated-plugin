from __future__ import annotations

import ctypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from maa.controller import AdbController, Win32Controller
from maa.define import (
    MaaAdbInputMethodEnum,
    MaaAdbScreencapMethodEnum,
    MaaWin32InputMethodEnum,
    MaaWin32ScreencapMethodEnum,
)
from maa.toolkit import Toolkit

from src.paths import get_app_dir, get_resource_dir

WIN32_SCREENCAP_METHODS: dict[str, int] = {
    "FramePool": int(MaaWin32ScreencapMethodEnum.FramePool),
    "DXGI_DesktopDup": int(MaaWin32ScreencapMethodEnum.DXGI_DesktopDup),
    "DXGI_DesktopDup_Window": int(MaaWin32ScreencapMethodEnum.DXGI_DesktopDup_Window),
    "PrintWindow": int(MaaWin32ScreencapMethodEnum.PrintWindow),
    "ScreenDC": int(MaaWin32ScreencapMethodEnum.ScreenDC),
    "GDI": int(MaaWin32ScreencapMethodEnum.GDI),
    "Background": int(MaaWin32ScreencapMethodEnum.Background),
}

_TOOLKIT_INITIALIZED = False
_DEFAULT_ADB_AGENT_PATH = Path(AdbController.AGENT_BINARY_PATH)


@dataclass
class WindowInfo:
    hwnd: int
    window_name: str
    class_name: str

    @property
    def display_label(self) -> str:
        title = self.window_name.strip() or "<无标题>"
        return f"{title} [{self.class_name}] (0x{self.hwnd:X})"


@dataclass
class AdbDeviceInfo:
    name: str
    adb_path: Path
    address: str
    screencap_methods: int
    input_methods: int
    config: dict[str, Any]

    @property
    def display_label(self) -> str:
        return f"{self.name} ({self.address})"


def init_maa_toolkit(user_path: str | Path | None = None) -> bool:
    global _TOOLKIT_INITIALIZED
    if _TOOLKIT_INITIALIZED:
        return True
    target = Path(user_path) if user_path is not None else get_app_dir()
    target.mkdir(parents=True, exist_ok=True)
    ok = bool(Toolkit.init_option(target))
    if ok:
        _TOOLKIT_INITIALIZED = True
    return ok


def resolve_win32_screencap_method(name: str) -> int:
    return WIN32_SCREENCAP_METHODS.get(name, int(MaaWin32ScreencapMethodEnum.FramePool))


def _resolve_adb_agent_path() -> Path:
    bundled = get_resource_dir() / "MaaAgentBinary"
    if bundled.exists():
        return bundled
    return _DEFAULT_ADB_AGENT_PATH


def _hwnd_to_int(hwnd: Any) -> int:
    if isinstance(hwnd, ctypes.c_void_p):
        return int(hwnd.value or 0)
    if hwnd is None:
        return 0
    return int(hwnd)


def list_win32_windows(include_empty: bool = False) -> list[WindowInfo]:
    init_maa_toolkit()
    raw = Toolkit.find_desktop_windows()
    result: list[WindowInfo] = []
    for win in raw:
        hwnd_val = _hwnd_to_int(win.hwnd)
        if hwnd_val == 0:
            continue
        title = (win.window_name or "").strip()
        if not include_empty and not title:
            continue
        result.append(WindowInfo(hwnd=hwnd_val, window_name=title, class_name=win.class_name or ""))
    result.sort(key=lambda w: w.window_name.lower())
    return result


def list_adb_devices() -> list[AdbDeviceInfo]:
    init_maa_toolkit()
    raw = Toolkit.find_adb_devices()
    return [
        AdbDeviceInfo(
            name=d.name,
            adb_path=Path(d.adb_path),
            address=d.address,
            screencap_methods=int(d.screencap_methods),
            input_methods=int(d.input_methods),
            config=dict(d.config or {}),
        )
        for d in raw
    ]


class ReadOnlyCaptureSession:
    """Strictly read-only capture wrapper over MaaFramework controllers (zero input methods)."""

    def __init__(self) -> None:
        self._controller: Win32Controller | AdbController | None = None
        self._mode: str = ""

    @property
    def is_connected(self) -> bool:
        return self._controller is not None

    def connect_win32(self, window: WindowInfo, screencap_method_name: str = "FramePool") -> bool:
        self.close()
        init_maa_toolkit()
        method = resolve_win32_screencap_method(screencap_method_name)
        ctrl = Win32Controller(
            hWnd=ctypes.c_void_p(int(window.hwnd)),
            screencap_method=method,
            mouse_method=MaaWin32InputMethodEnum.Null,
            keyboard_method=MaaWin32InputMethodEnum.Null,
        )
        job = ctrl.post_connection().wait()
        if not job.succeeded:
            return False
        self._controller = ctrl
        self._mode = "win32"
        return True

    def connect_adb(self, device: AdbDeviceInfo) -> bool:
        self.close()
        init_maa_toolkit()
        screencap_methods = device.screencap_methods or int(MaaAdbScreencapMethodEnum.Default)
        ctrl = AdbController(
            adb_path=device.adb_path,
            address=device.address,
            screencap_methods=screencap_methods,
            input_methods=MaaAdbInputMethodEnum.Null,
            config=device.config,
            agent_path=_resolve_adb_agent_path(),
        )
        job = ctrl.post_connection().wait()
        if not job.succeeded:
            return False
        self._controller = ctrl
        self._mode = "adb"
        return True

    def grab_frame(self) -> np.ndarray | None:
        if self._controller is None:
            return None
        job = self._controller.post_screencap().wait()
        if not job.succeeded:
            return None
        img = self._controller.cached_image
        if img is None or not isinstance(img, np.ndarray) or img.size == 0:
            return None
        return img

    def close(self) -> None:
        ctrl = self._controller
        self._controller = None
        mode = self._mode
        self._mode = ""
        if ctrl is not None and mode == "win32":
            try:
                ctrl.post_inactive().wait()
            except Exception:
                pass
