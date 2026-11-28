from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

WM_HOTKEY = 0x0312
VK_F9 = 0x78


class GlobalHotkeyFilter(QAbstractNativeEventFilter, QObject):
    """Windows global hotkey listener using RegisterHotKey (no low-level hooks)."""

    f9_pressed = Signal()

    def __init__(self, hotkey_id: int = 1, parent=None) -> None:
        QAbstractNativeEventFilter.__init__(self)
        QObject.__init__(self, parent)
        self._hotkey_id = int(hotkey_id)
        self._hwnd: int = 0
        self._registered = False

    def register_f9(self, hwnd: int) -> bool:
        if sys.platform != "win32" or not hwnd:
            return False
        self.unregister()
        try:
            ok = bool(ctypes.windll.user32.RegisterHotKey(int(hwnd), self._hotkey_id, 0, VK_F9))
        except Exception:
            ok = False
        if ok:
            self._hwnd = int(hwnd)
            self._registered = True
        return ok

    def unregister(self) -> None:
        if sys.platform == "win32" and self._registered and self._hwnd:
            try:
                ctypes.windll.user32.UnregisterHotKey(int(self._hwnd), self._hotkey_id)
            except Exception:
                pass
        self._registered = False
        self._hwnd = 0

    def nativeEventFilter(self, event_type, message):  # type: ignore[override]
        if sys.platform == "win32" and self._registered:
            try:
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and int(msg.wParam) == self._hotkey_id:
                    self.f9_pressed.emit()
                    return True, 0
            except Exception:
                pass
        return False, 0
