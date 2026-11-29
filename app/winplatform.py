"""Windows-only niceties: fullscreen detection, autostart and a global hotkey.

Every entry point is guarded so importing this module on another OS is safe.
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal
from PySide6.QtWidgets import QApplication

WINDOWS = sys.platform == "win32"
HOTKEY_SEQUENCE = "Ctrl+Alt+U"
HOTKEY_ID = 0xB0B0

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_NAME = "CodeMode"
_MOD_ALT = 0x0001
_MOD_CONTROL = 0x0002
_MOD_NOREPEAT = 0x4000
_WM_HOTKEY = 0x0312


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_ulong),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", ctypes.c_ulong),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", ctypes.c_uint),
        ("pt", _POINT),
        ("lPrivate", ctypes.c_uint),
    ]


def fullscreen_active(exclude_hwnd: int | None = None) -> bool:
    """True when the foreground window covers its whole monitor."""
    if not WINDOWS:
        return False
    try:
        user32 = ctypes.windll.user32
        hwnd = int(user32.GetForegroundWindow() or 0)
        if not hwnd or (exclude_hwnd and hwnd == exclude_hwnd):
            return False
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return False
        rect = _RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return False
        monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return False
        area = info.rcMonitor
        return (
            rect.left <= area.left
            and rect.top <= area.top
            and rect.right >= area.right
            and rect.bottom >= area.bottom
        )
    except Exception:
        return False


def autostart_supported() -> bool:
    return WINDOWS


def _launcher_command() -> str:
    executable = Path(sys.executable)
    if getattr(sys, "frozen", False):
        return f'"{executable}"'
    if executable.name.lower() == "python.exe":
        windowless = executable.with_name("pythonw.exe")
        if windowless.exists():
            executable = windowless
    script = Path(__file__).resolve().parent.parent / "run_widget.py"
    return f'"{executable}" "{script}" --hidden'


def autostart_enabled() -> bool:
    if not WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, _RUN_NAME)
            return bool(str(value).strip())
    except OSError:
        return False


def set_autostart(enabled: bool) -> None:
    if not WINDOWS:
        raise RuntimeError("Autostart is only supported on Windows.")
    import winreg

    if enabled:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
            winreg.SetValueEx(key, _RUN_NAME, 0, winreg.REG_SZ, _launcher_command())
        return

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, _RUN_NAME)
    except FileNotFoundError:
        pass


class _NativeFilter(QAbstractNativeEventFilter):
    def __init__(self, on_hotkey):
        super().__init__()
        self._on_hotkey = on_hotkey

    def nativeEventFilter(self, event_type, message):  # noqa: N802 (Qt API)
        try:
            if WINDOWS and b"windows" in bytes(event_type):
                address = message.__int__() if hasattr(message, "__int__") else int(message)
                msg = ctypes.cast(address, ctypes.POINTER(_MSG)).contents
                if msg.message == _WM_HOTKEY and int(msg.wParam) == HOTKEY_ID:
                    self._on_hotkey()
        except Exception:
            pass
        return False


class GlobalHotkey(QObject):
    activated = Signal()

    def __init__(self):
        super().__init__()
        self._registered = False
        self._hwnd: int | None = None
        self._filter: _NativeFilter | None = None

    @property
    def registered(self) -> bool:
        return self._registered

    def register(self, window) -> bool:
        if not WINDOWS:
            return False
        self.unregister()
        try:
            hwnd = int(window.winId())
            modifiers = _MOD_CONTROL | _MOD_ALT | _MOD_NOREPEAT
            if not ctypes.windll.user32.RegisterHotKey(hwnd, HOTKEY_ID, modifiers, ord("U")):
                return False
            native = _NativeFilter(self.activated.emit)
            application = QApplication.instance()
            if application is not None:
                application.installNativeEventFilter(native)
            self._filter = native
            self._hwnd = hwnd
            self._registered = True
            return True
        except Exception:
            self.unregister()
            return False

    def unregister(self) -> None:
        if self._filter is not None:
            application = QApplication.instance()
            if application is not None:
                application.removeNativeEventFilter(self._filter)
            self._filter = None
        if WINDOWS and self._registered:
            try:
                ctypes.windll.user32.UnregisterHotKey(self._hwnd, HOTKEY_ID)
            except Exception:
                pass
        self._hwnd = None
        self._registered = False
