# -*- coding: utf-8 -*-
"""Background Raw Input mouse/wheel listener (Tk hidden window + WndProc)."""
import ctypes
import threading
import time
import traceback
import tkinter as tk

from app_constants import RAW_PULSE_TTL


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", ctypes.c_ushort), ("usUsage", ctypes.c_ushort),
                ("dwFlags", ctypes.c_ulong), ("hwndTarget", ctypes.c_void_p)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", ctypes.c_ulong), ("dwSize", ctypes.c_ulong),
                ("hDevice", ctypes.c_void_p), ("wParam", ctypes.c_size_t)]


class RAWMOUSE(ctypes.Structure):
    # usFlags(2) + padding(2) + usButtonFlags(2) + usButtonData(2) + ...
    _fields_ = [("usFlags", ctypes.c_ushort), ("_pad", ctypes.c_ushort),
                ("usButtonFlags", ctypes.c_ushort), ("usButtonData", ctypes.c_ushort),
                ("ulRawButtons", ctypes.c_ulong), ("lLastX", ctypes.c_long),
                ("lLastY", ctypes.c_long), ("ulExtraInformation", ctypes.c_ulong)]


class RawMouse:
    """用 RegisterRawInputDevices(RIDEV_INPUTSINK) 在后台收鼠标侧键/中键/滚轮（不抢焦点）。"""

    def __init__(self, master, log=None):
        self._lock = threading.Lock()
        self._pressed = set()
        self._pulses = {}
        self._dx = 0
        self._dy = 0
        self.win = None
        self._hwnd = None
        self._old_proc = None
        self._proc = None
        self.ok = False
        self._log = log or (lambda msg: None)
        try:
            self.win = tk.Toplevel(master)
            self.win.withdraw()
            self.win.update_idletasks()
            u = ctypes.WinDLL("user32", use_last_error=True)
            u.GetParent.restype = ctypes.c_void_p
            u.GetParent.argtypes = [ctypes.c_void_p]
            hwnd = u.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            self._hwnd = hwnd
            self._u = u
            WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_uint,
                                         ctypes.c_size_t, ctypes.c_ssize_t)
            self._wndproc_ref = WNDPROC(self._wndproc)
            u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
            u.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            u.CallWindowProcW.restype = ctypes.c_ssize_t
            u.CallWindowProcW.argtypes = [ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_uint,
                                          ctypes.c_size_t, ctypes.c_ssize_t]
            new_ptr = ctypes.cast(self._wndproc_ref, ctypes.c_void_p).value
            self._old_proc = u.SetWindowLongPtrW(hwnd, -4, new_ptr)   # GWLP_WNDPROC
            u.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), ctypes.c_uint, ctypes.c_uint]
            u.RegisterRawInputDevices.restype = ctypes.c_bool
            dev = RAWINPUTDEVICE(0x01, 0x02, 0x00000100, hwnd)        # mouse, RIDEV_INPUTSINK
            self.ok = bool(u.RegisterRawInputDevices(ctypes.byref(dev), 1, ctypes.sizeof(dev)))
            if not self.ok:
                self._log("RegisterRawInputDevices 失败 err=%s" % ctypes.get_last_error())
        except Exception:
            self._log("RawMouse 初始化失败: " + traceback.format_exc())
            self.ok = False

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == 0x00FF:          # WM_INPUT
                self._on_raw(lparam)
        except Exception:
            pass
        try:
            if self._old_proc:
                return self._u.CallWindowProcW(self._old_proc, hwnd, msg, wparam, lparam)
        except Exception:
            pass
        return 0

    def _on_raw(self, lparam):
        u = self._u
        u.GetRawInputData.restype = ctypes.c_uint
        u.GetRawInputData.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p,
                                      ctypes.POINTER(ctypes.c_uint), ctypes.c_uint]
        size = ctypes.c_uint(0)
        hdr_size = ctypes.sizeof(RAWINPUTHEADER)
        n = u.GetRawInputData(ctypes.c_void_p(lparam), 0x10000003, None,
                              ctypes.byref(size), hdr_size)
        if n == 0xFFFFFFFF or size.value < hdr_size:
            return
        buf = ctypes.create_string_buffer(size.value)
        got = u.GetRawInputData(ctypes.c_void_p(lparam), 0x10000003, buf,
                                ctypes.byref(size), hdr_size)
        if got != size.value:
            return
        raw = buf.raw
        hdr = RAWINPUTHEADER.from_buffer_copy(raw[:hdr_size])
        if hdr.dwType != 0:            # RIM_TYPEMOUSE
            return
        ms_size = ctypes.sizeof(RAWMOUSE)
        if len(raw) < hdr_size + ms_size:
            return
        ms = RAWMOUSE.from_buffer_copy(raw[hdr_size:hdr_size + ms_size])
        flags = ms.usButtonFlags
        now = time.time()
        with self._lock:
            # 相对鼠标位移（全屏 FPS 里系统光标被锁定，只有 Raw Input 还能拿到）
            if (not (ms.usFlags & 0x01)) and (ms.lLastX or ms.lLastY):
                self._dx += int(ms.lLastX)
                self._dy += int(ms.lLastY)
            if flags & 0x0010:
                self._pressed.add("mouse3")
            if flags & 0x0020:
                self._pressed.discard("mouse3")
            if flags & 0x0040:
                self._pressed.add("mouse4")
            if flags & 0x0080:
                self._pressed.discard("mouse4")
            if flags & 0x0100:
                self._pressed.add("mouse5")
            if flags & 0x0200:
                self._pressed.discard("mouse5")
            if flags & 0x0400:         # RI_MOUSE_WHEEL
                d = ctypes.c_short(ms.usButtonData).value
                if d:
                    self._pulses["wheelup" if d > 0 else "wheeldown"] = now
            if flags & 0x0800:         # RI_MOUSE_HWHEEL
                d = ctypes.c_short(ms.usButtonData).value
                if d:
                    self._pulses["wheelright" if d > 0 else "wheelleft"] = now

    def down(self, token):
        now = time.time()
        with self._lock:
            if token in self._pressed:
                return True
            t = self._pulses.get(token, 0.0)
            return bool(t and now - t <= RAW_PULSE_TTL)

    def current_tokens(self):
        now = time.time()
        out = set()
        with self._lock:
            out |= self._pressed
            for k, t in self._pulses.items():
                if t and now - t <= RAW_PULSE_TTL:
                    out.add(k)
        return out

    def take_delta(self):
        """Return and clear accumulated raw mouse movement (dx, dy)."""
        with self._lock:
            d = (self._dx, self._dy)
            self._dx = 0
            self._dy = 0
            return d

    def close(self):
        try:
            if self._hwnd and self._old_proc:
                self._u.SetWindowLongPtrW(self._hwnd, -4, self._old_proc)
        except Exception:
            pass
        self._old_proc = None
        try:
            if self.win is not None:
                self.win.destroy()
        except Exception:
            pass
        self.win = None

