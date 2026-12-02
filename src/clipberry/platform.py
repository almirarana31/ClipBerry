import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter

WINDOWS = sys.platform == "win32"
if WINDOWS:
    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    def signature(dll, name, result, *arguments):
        fn = getattr(dll, name)
        fn.restype = result
        fn.argtypes = arguments

    signature(user, "GetClipboardSequenceNumber", wintypes.DWORD)
    signature(user, "GetForegroundWindow", wintypes.HWND)
    signature(user, "GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    signature(user, "OpenClipboard", wintypes.BOOL, wintypes.HWND)
    signature(user, "CloseClipboard", wintypes.BOOL)
    signature(user, "RegisterClipboardFormatW", wintypes.UINT, wintypes.LPCWSTR)
    signature(user, "IsClipboardFormatAvailable", wintypes.BOOL, wintypes.UINT)
    signature(user, "GetClipboardData", wintypes.HANDLE, wintypes.UINT)
    signature(kernel, "OpenProcess", wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    signature(kernel, "QueryFullProcessImageNameW", wintypes.BOOL, wintypes.HANDLE, wintypes.DWORD,
              wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    signature(kernel, "CloseHandle", wintypes.BOOL, wintypes.HANDLE)
    signature(kernel, "GlobalLock", ctypes.c_void_p, wintypes.HGLOBAL)
    signature(kernel, "GlobalUnlock", wintypes.BOOL, wintypes.HGLOBAL)
    signature(kernel, "GlobalSize", ctypes.c_size_t, wintypes.HGLOBAL)
    signature(user, "RegisterHotKey", wintypes.BOOL, wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
    signature(user, "UnregisterHotKey", wintypes.BOOL, wintypes.HWND, ctypes.c_int)


def sequence():
    return user.GetClipboardSequenceNumber() if WINDOWS else None


def clipboard_state():
    if not WINDOWS:
        return "ready"
    if not user.OpenClipboard(None):
        return "locked"
    try:
        excluded = user.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing")
        if user.IsClipboardFormatAvailable(excluded):
            return "excluded"
        for name in ("CanIncludeInClipboardHistory", "CanUploadToCloudClipboard"):
            kind = user.RegisterClipboardFormatW(name)
            if not user.IsClipboardFormatAvailable(kind):
                continue
            handle = user.GetClipboardData(kind)
            if not handle or kernel.GlobalSize(handle) < 4:
                return "excluded"
            ptr = kernel.GlobalLock(handle)
            if not ptr:
                return "excluded"
            try:
                if ctypes.c_uint32.from_address(ptr).value == 0:
                    return "excluded"
            finally:
                kernel.GlobalUnlock(handle)
        return "ready"
    finally:
        user.CloseClipboard()


def foreground_process():
    if not WINDOWS:
        return ""
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(user.GetForegroundWindow(), ctypes.byref(pid))
    handle = kernel.OpenProcess(0x1000, False, pid.value)
    if handle:
        try:
            size = wintypes.DWORD(32768)
            buffer = ctypes.create_unicode_buffer(size.value)
            if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                return Path(buffer.value).name
        finally:
            kernel.CloseHandle(handle)
    return ""


def hotkey_parts(value):
    parts = [part.strip().upper() for part in value.split("+")]
    modifiers = {"ALT": 1, "CTRL": 2, "SHIFT": 4, "WIN": 8}
    prefix = parts[:-1]
    key = parts[-1]
    if not prefix or len(set(prefix)) != len(prefix) or any(p not in modifiers for p in prefix):
        raise ValueError("Use a modifier and a letter, digit, or F1–F24.")
    if len(key) == 1 and key.isascii() and key.isalnum():
        virtual = ord(key)
    elif key.startswith("F") and key[1:].isascii() and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        virtual = 0x6f + int(key[1:])
    else:
        raise ValueError("Use a letter, digit, or F1–F24.")
    if set(prefix) == {"WIN"} and key == "V":
        raise ValueError("Windows reserves Win+V.")
    return sum(modifiers[p] for p in prefix) | 0x4000, virtual


class Hotkey(QAbstractNativeEventFilter):
    def __init__(self, app, callback):
        super().__init__()
        self.callback = callback
        self.current = None
        self.parts = None
        app.installNativeEventFilter(self)

    def register(self, value):
        parts = hotkey_parts(value)
        if parts == self.parts:
            return
        if not WINDOWS:
            raise ValueError("Global shortcuts require Windows.")
        key = 2 if self.current == 1 else 1
        if not user.RegisterHotKey(None, key, *parts):
            raise ValueError("That shortcut is unavailable. Choose another combination.")
        self.close()
        self.current, self.parts = key, parts

    def close(self):
        if self.current is not None:
            user.UnregisterHotKey(None, self.current)
            self.current = self.parts = None

    def nativeEventFilter(self, event_type, message):
        if WINDOWS and bytes(event_type) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam == self.current:
                self.callback()
                return True, 0
        return False, 0


def startup(enabled=None):
    if not WINDOWS:
        return False
    import winreg
    key_name = r"Software\Microsoft\Windows\CurrentVersion\Run"
    if enabled is None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
                return bool(winreg.QueryValueEx(key, "ClipBerry")[0])
        except FileNotFoundError:
            return False
    command = f'"{sys.executable}" --tray'
    if not getattr(sys, "frozen", False):
        command = f'"{sys.executable}" "{Path(sys.argv[0]).resolve()}" --tray'
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_name, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, "ClipBerry", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "ClipBerry")
            except FileNotFoundError:
                pass
    return enabled

