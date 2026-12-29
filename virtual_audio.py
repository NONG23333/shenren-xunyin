# -*- coding: utf-8 -*-
"""First-run guide for the virtual sound card (VB-CABLE by VB-Audio).

The bundled installer is kept byte-for-byte as downloaded from VB-Audio:
  https://vb-audio.com/Cable/  (VBCABLE_Driver_Pack46.zip)
We only extract it to a temp folder and launch the official Setup program;
the driver installation itself is performed by VB-Audio's own setup.
"""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
import webbrowser

import paths

BG = "#0e1016"
CARD = "#171a23"
CARD2 = "#212634"
LINE = "#2b3242"
TEXT = "#eef0f6"
MUTED = "#8b93a8"
SUB = "#a7aec2"
ON = "#7b61ff"
OK_C = "#34d399"
WARN_C = "#fbbf24"
ERR_C = "#f87171"
OFFICIAL_URL = "https://vb-audio.com/Cable/"
DONATE_URL = "https://vb-audio.com/Services/licensing.htm"
PACK_NAME = "VBCABLE_Driver_Pack46.zip"


def pack_path():
    base = getattr(paths, "RES_DIR", None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "third_party", PACK_NAME)


def pack_available():
    return os.path.isfile(pack_path())


def _setup_exe(folder):
    name = "VBCABLE_Setup_x64.exe" if sys.maxsize > 2 ** 32 and os.name == "nt" else "VBCABLE_Setup.exe"
    p = os.path.join(folder, name)
    if not os.path.isfile(p):
        p = os.path.join(folder, "VBCABLE_Setup_x64.exe")
    if not os.path.isfile(p):
        p = os.path.join(folder, "VBCABLE_Setup.exe")
    return p


def extract_pack(dest=None):
    """Extract the unmodified official ZIP and return (folder, setup_exe)."""
    if not pack_available():
        raise RuntimeError("程序目录里没有找到自带的 VB-CABLE 官方安装包")
    import zipfile
    dest = dest or tempfile.mkdtemp(prefix="vb-cable-")
    with zipfile.ZipFile(pack_path(), "r") as z:
        z.extractall(dest)
    setup = _setup_exe(dest)
    if not os.path.isfile(setup):
        raise RuntimeError("VB-CABLE 压缩包里找不到安装程序")
    return dest, setup


def run_elevated_and_wait(exe, workdir):
    """Run the official Setup as administrator and wait for it to finish."""
    import ctypes.wintypes as wt

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wt.DWORD),
            ("fMask", wt.ULONG),
            ("hwnd", wt.HWND),
            ("lpVerb", wt.LPCWSTR),
            ("lpFile", wt.LPCWSTR),
            ("lpParameters", wt.LPCWSTR),
            ("lpDirectory", wt.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wt.HINSTANCE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wt.LPCWSTR),
            ("hkeyClass", wt.HKEY),
            ("dwHotKey", wt.DWORD),
            ("hIconOrMonitor", wt.HANDLE),
            ("hProcess", wt.HANDLE),
        ]

    SEE_MASK_NOCLOSEPROCESS = 0x00000040
    SW_SHOWNORMAL = 1
    sei = SHELLEXECUTEINFOW()
    sei.cbSize = ctypes.sizeof(SHELLEXECUTEINFOW)
    sei.fMask = SEE_MASK_NOCLOSEPROCESS
    sei.hwnd = None
    sei.lpVerb = "runas"
    sei.lpFile = exe
    sei.lpParameters = None
    sei.lpDirectory = workdir
    sei.nShow = SW_SHOWNORMAL
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
    shell32.ShellExecuteExW.restype = ctypes.c_bool
    if not shell32.ShellExecuteExW(ctypes.byref(sei)):
        err = ctypes.get_last_error()
        raise RuntimeError("启动官方安装程序失败（错误 %d）；如果你点了“取消”，可以稍后重试" % err)
    hp = sei.hProcess
    if not hp:
        return 0
    try:
        kernel32.WaitForSingleObject(hp, 0xFFFFFFFF)
        code = ctypes.c_ulong(0)
        kernel32.GetExitCodeProcess(hp, ctypes.byref(code))
        return int(code.value)
    finally:
        try:
            kernel32.CloseHandle(hp)
        except Exception:
            pass


class VirtualAudioDialog(tk.Toplevel):
    def __init__(self, parent, on_installed=None):
        super().__init__(parent, bg=CARD)
        self.on_installed = on_installed
        self.title("安装虚拟声卡 · VB-CABLE")
        self.resizable(False, False)
        self.configure(highlightthickness=1, highlightbackground=LINE)
        w, h = 620, 520
        try:
            x = parent.winfo_rootx() + max(0, (parent.winfo_width() - w) // 2)
            y = parent.winfo_rooty() + 40
        except Exception:
            x, y = 200, 100
        self.geometry("%dx%d+%d+%d" % (w, h, x, y))
        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._polling = False
        self._done = False
        self._installed = False
        self._result = {}

        pad = 22
        head = tk.Frame(self, bg=CARD)
        head.pack(fill="x", padx=pad, pady=(18, 0))
        icon_path = os.path.join(getattr(paths, "RES_DIR", ""), "assets", "app_256.png")
        try:
            img = tk.PhotoImage(file=icon_path)
            img = img.subsample(6, 6)
            self._icon = img
            tk.Label(head, image=img, bg=CARD).pack(side="left", padx=(0, 12))
        except Exception:
            pass
        tb = tk.Frame(head, bg=CARD)
        tb.pack(side="left")
        tk.Label(tb, text="还差一块虚拟声卡", bg=CARD, fg=TEXT,
                 font=("Microsoft YaHei UI", 16, "bold")).pack(anchor="w")
        tk.Label(tb, text="装好后，物理麦 + 音效就能混成一支虚拟麦克风", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w", pady=(3, 0))

        tk.Label(self, bg=CARD, fg=SUB, justify="left", anchor="w", wraplength=560,
                 font=("Microsoft YaHei UI", 9),
                 text="本程序使用 VB-CABLE 把声音送进语音软件。它是 VB-Audio 的虚拟声卡驱动，"
                      "Windows 需要它才能把程序输出的声音变成“麦克风”。").pack(
            fill="x", padx=pad, pady=(16, 8))

        box = tk.Frame(self, bg=CARD2, highlightthickness=1, highlightbackground=LINE)
        box.pack(fill="x", padx=pad, pady=(0, 12))
        tk.Label(box, text="随程序自带的官方安装包", bg=CARD2, fg=TEXT,
                 font=("Microsoft YaHei UI", 9, "bold"), anchor="w").pack(
            fill="x", padx=14, pady=(12, 4))
        tk.Label(box, bg=CARD2, fg=SUB, justify="left", anchor="w", wraplength=530,
                 font=("Microsoft YaHei UI", 9),
                 text="• VBCABLE_Driver_Pack46.zip，原样来自 vb-cable.com\n"
                      "• VB-CABLE 是捐赠软件（donationware），欢迎到官网支持作者\n"
                      "• 本程序只解压并启动官方安装程序，不会修改驱动或做静默安装\n"
                      "• 安装需要管理员权限；装完必须重启电脑").pack(
            fill="x", padx=14, pady=(0, 12))

        links = tk.Frame(self, bg=CARD)
        links.pack(fill="x", padx=pad)
        for text, url in (("打开 VB-CABLE 官网", OFFICIAL_URL), ("查看捐赠 / 授权说明", DONATE_URL)):
            b = tk.Label(links, text=text, bg=CARD, fg="#9b8cff", cursor="hand2",
                         font=("Microsoft YaHei UI", 9, "underline"))
            b.pack(side="left", padx=(0, 18))
            b.bind("<Button-1>", lambda e, u=url: webbrowser.open(u))

        self.msg = tk.Label(self, text="", bg=CARD, fg=MUTED, justify="left", anchor="w",
                            wraplength=560, font=("Microsoft YaHei UI", 9))
        self.msg.pack(fill="x", padx=pad, pady=(16, 0))

        foot = tk.Frame(self, bg=CARD)
        foot.pack(fill="x", padx=pad, pady=(14, 18), side="bottom")
        self.close_btn = self._btn(foot, "稍后再说", self._close, padx=14)
        self.close_btn.pack(side="left")
        self.install_btn = self._btn(foot, "安装 VB-CABLE（管理员）", self._start_install,
                                     accent=True, padx=16, icon="install")
        self.install_btn.pack(side="right")
        if not pack_available():
            self.install_btn.configure(state="disabled", bg="#30364a", fg=MUTED)
            self._set_msg("程序目录里没有找到自带的 VB-CABLE 安装包；请从官网下载。", WARN_C)

        self.after(80, self._grab)
        self.after(150, self._poll)

    def _btn(self, parent, text, cmd, accent=False, padx=10, icon=None):
        bgc = ON if accent else CARD2
        fgc = "#ffffff" if accent else SUB
        img = None
        if icon:
            try:
                img = tk.PhotoImage(file=os.path.join(getattr(paths, "RES_DIR", ""),
                                                       "assets", "icons", icon + ".png"))
                self._btn_img = getattr(self, "_btn_img", []) + [img]
            except Exception:
                img = None
        b = tk.Button(parent, text=text, command=cmd, bg=bgc, fg=fgc, relief="flat", bd=0,
                      padx=padx, pady=6, font=("Microsoft YaHei UI", 9),
                      activebackground=ON if accent else "#2b3244",
                      activeforeground="#ffffff", highlightthickness=0, cursor="hand2",
                      takefocus=0, image=img, compound="left" if (img is not None and text) else "none")
        return b

    def _grab(self):
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except Exception:
            pass

    def _set_msg(self, text, color=MUTED):
        try:
            self.msg.configure(text=text, fg=color)
        except Exception:
            pass

    def _start_install(self):
        if self._polling or self._done:
            return
        if not pack_available():
            self._set_msg("没有找到自带的 VB-CABLE 安装包，请从官网下载。", WARN_C)
            return
        self._polling = True
        try:
            self.install_btn.configure(state="disabled", bg="#30364a", fg=MUTED)
        except Exception:
            pass
        self._set_msg("正在解压官方安装包…", MUTED)
        result = {}
        self._result = result

        def work():
            try:
                folder, setup = extract_pack()
                result["folder"] = folder
                code = run_elevated_and_wait(setup, folder)
                result["code"] = code
            except Exception as exc:
                result["error"] = str(exc)

        self._worker = threading.Thread(target=work, daemon=True)
        self._worker.start()

    def _poll(self):
        if self._done:
            return
        if self._polling:
            try:
                alive = self._worker.is_alive()
            except Exception:
                alive = False
            if alive:
                self.after(200, self._poll)
                return
            self._polling = False
            res = self._result or {}
            if res.get("error"):
                self._set_msg("安装没有完成：" + str(res["error"])[:180], ERR_C)
                try:
                    self.install_btn.configure(state="normal", bg=ON, fg="#ffffff")
                except Exception:
                    pass
            else:
                self._installed = True
                self._set_msg("官方安装程序已结束。请重启电脑，重启后虚拟声卡才会出现；"
                              "如果安装器已经提示重启，按它说的做即可。", OK_C)
                try:
                    self.install_btn.configure(text="重新检测", command=self._recheck,
                                               state="normal", bg=ON, fg="#ffffff")
                except Exception:
                    pass
                self._recheck()
        self.after(200, self._poll)

    def _recheck(self):
        if self.on_installed is not None:
            try:
                self.on_installed()
            except Exception:
                pass

    def _close(self):
        self._done = True
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


def show_install_dialog(parent, on_installed=None):
    """Open the virtual-sound-card guide (modal). Returns the dialog."""
    dlg = VirtualAudioDialog(parent, on_installed=on_installed)
    return dlg


def apply_theme(p):
    global BG, CARD, CARD2, LINE, TEXT, MUTED, SUB, ON, OK_C, WARN_C, ERR_C
    BG, CARD, CARD2, LINE = p["bg"], p["card"], p["card2"], p["line"]
    TEXT, MUTED, SUB = p["text"], p["muted"], p["sub"]
    ON, OK_C, WARN_C, ERR_C = p["on"], p["ok"], p["warn"], p["err"]
