"""Keyboard/mouse activity and Live's window title, from the operating system.

probe() returns an object with two methods, or None where this isn't
available (the timer then relies on Live's own events):

  seconds_since_input()  seconds since the last keyboard/mouse/trackpad input
                         anywhere on the computer
  front_title()          None if Live isn't the front app; otherwise the title
                         of Live's window ('' if it can't be read)

Both need no special permissions. They run inside Live's own process, so
"is Live in front?" and "what is Live's window called?" ask Live's app itself.
"""

import os
import sys


def probe():
    try:
        if sys.platform.startswith("win"):
            return _Windows()
        if sys.platform == "darwin":
            return _Mac()
    except Exception:
        pass
    return None


class _Windows(object):
    def __init__(self):
        import ctypes
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        user32.GetLastInputInfo.argtypes = [ctypes.POINTER(LASTINPUTINFO)]
        user32.GetLastInputInfo.restype = wintypes.BOOL
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        kernel32.GetTickCount.argtypes = []
        kernel32.GetTickCount.restype = wintypes.DWORD

        self._ctypes = ctypes
        self._user32 = user32
        self._kernel32 = kernel32
        self._lii = LASTINPUTINFO()
        self._lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        self._pid = os.getpid()
        self._pidbuf = wintypes.DWORD()
        self._title = ctypes.create_unicode_buffer(512)
        if self.seconds_since_input() is None:
            raise OSError("GetLastInputInfo failed")
        self.front_title()

    def seconds_since_input(self):
        if not self._user32.GetLastInputInfo(self._ctypes.byref(self._lii)):
            return None
        # Both are 32-bit millisecond tick counts; the mask handles wraparound.
        return ((self._kernel32.GetTickCount() - self._lii.dwTime) & 0xFFFFFFFF) / 1000.0

    def front_title(self):
        hwnd = self._user32.GetForegroundWindow()
        if not hwnd:
            return None
        self._user32.GetWindowThreadProcessId(hwnd, self._ctypes.byref(self._pidbuf))
        if self._pidbuf.value != self._pid:
            return None
        self._user32.GetWindowTextW(hwnd, self._title, len(self._title))
        return self._title.value


class _Mac(object):
    def __init__(self):
        import ctypes
        from ctypes import c_bool, c_char_p, c_double, c_uint32, c_void_p

        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cg.CGEventSourceSecondsSinceLastEventType.argtypes = [c_uint32, c_uint32]
        cg.CGEventSourceSecondsSinceLastEventType.restype = c_double
        self._since = cg.CGEventSourceSecondsSinceLastEventType

        objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")  # Live has it loaded already
        objc.objc_getClass.argtypes = [c_char_p]
        objc.objc_getClass.restype = c_void_p
        objc.sel_registerName.argtypes = [c_char_p]
        objc.sel_registerName.restype = c_void_p
        address = ctypes.cast(objc.objc_msgSend, c_void_p).value

        def sender(restype):
            return ctypes.CFUNCTYPE(restype, c_void_p, c_void_p)(address)

        self._send_id = sender(c_void_p)
        self._send_bool = sender(c_bool)
        self._send_str = sender(c_char_p)
        sel = objc.sel_registerName
        self._is_active = sel(b"isActive")
        self._main_window = sel(b"mainWindow")
        self._title = sel(b"title")
        self._utf8 = sel(b"UTF8String")

        ns_application = objc.objc_getClass(b"NSApplication")
        self._app = self._send_id(ns_application, sel(b"sharedApplication"))
        if not ns_application or not self._app:
            raise OSError("NSApplication unavailable")
        if self.seconds_since_input() is None:
            raise OSError("CGEventSource unavailable")
        self.front_title()

    def seconds_since_input(self):
        # HID system state, any input event type: what idle-time apps use.
        seconds = self._since(1, 0xFFFFFFFF)
        return seconds if seconds >= 0 else None

    def front_title(self):
        if not self._send_bool(self._app, self._is_active):
            return None
        window = self._send_id(self._app, self._main_window)
        if not window:
            return ""
        title = self._send_id(window, self._title)
        raw = self._send_str(title, self._utf8) if title else None
        return raw.decode("utf-8", "replace") if raw else ""
