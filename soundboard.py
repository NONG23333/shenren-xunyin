# -*- coding: utf-8 -*-
"""
神人讯音 · 语音包 / 转盘（可自定义快捷键的音效板）
================================
- 导入 mp3 / wav / flac / ogg / m4a 等音频（用 ffmpeg 解码）
- 每个音效可配置全局快捷键；在游戏 / 语音软件里按一下就能播放
- 可同时输出到「本地监听设备」和「送队友的虚拟设备」（VoiceMeeter Input / VB-CABLE 等，自动识别）
- 配置：语音包_配置.json    音频库：语音包/    日志：语音包_日志.txt
- 可单独运行：pythonw soundboard.py
  也可由 音频路由开关.py 的「语音包」按钮打开

依赖：pip install sounddevice numpy   （以及 PATH 里有 ffmpeg）
"""
import ctypes
import copy
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
import importlib
import gc
import wave
from concurrent.futures import ThreadPoolExecutor

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    RES_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    RES_DIR = BASE_DIR
ASSETS_DIR = os.path.join(RES_DIR, "assets")
ICON_DIR = os.path.join(ASSETS_DIR, "icons")
CONFIG_FILE = os.path.join(BASE_DIR, "语音包_配置.json")
LIB_DIR = os.path.join(BASE_DIR, "语音包")
LOG_FILE = os.path.join(BASE_DIR, "语音包_日志.txt")
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
try:
    import paths as _paths
    _paths.RES_DIR = RES_DIR
except Exception:          # pragma: no cover
    pass
import themes
import wheel_model
import wheel_render
from wheel_editor import WheelEditorMixin
from app_constants import (RATE, CHANNELS, BLOCK, AUDIO_EXT, MAX_FILES_PER_IMPORT,
                           DEFAULT_STOP_HOTKEY, RAW_MOUSE_TOKENS, RAW_PULSE_TTL)
from hotkey_utils import (MOD_ORDER, MOD_VK, KEY_VK, normalize_hotkey,
                          parse_hotkey, pretty_hotkey, keysym_to_key, _MOD_KEYSYM)
from raw_mouse import RawMouse, RAWINPUTDEVICE, RAWINPUTHEADER, RAWMOUSE
from sound_library import SoundLibrary, MAX_SOUND_NAME, clean_file_stem
from library_filter import filter_sounds
from name_cleanup import (detect_prefix_groups, detect_duplicate_names, remaining_name,
                          expected_titles_from_files, detect_truncated_names,
                          is_truncated_name, detect_simplifiable_names)
from fx import LiveWave
try:
    from PIL import ImageTk as _PILImageTk
except Exception:          # pragma: no cover
    _PILImageTk = None

# Tk objects must not be finalized by cyclic GC in background threads
# (HotkeyWatcher / decode workers). Keep automatic GC off and collect manually
# in the Tk main thread at safe points (e.g. when a new root is created).
try:
    gc.disable()
except Exception:
    pass
try:
    import numpy as np
except Exception:          # pragma: no cover
    np = None
try:
    import sounddevice as sd
except Exception:          # pragma: no cover
    sd = None
try:
    import miniaudio as _miniaudio
except Exception:          # pragma: no cover
    _miniaudio = None
try:
    import winappaudiorouter as w_audio
except Exception:
    w_audio = None

VIRTUAL_MIC_FLAG = os.path.join(BASE_DIR, "语音包_虚拟麦.lock")   # 告诉路由面板：麦克风由语音包接管中
MEDIA_YIELD_FLAG = os.path.join(BASE_DIR, "语音包_媒体接管.lock")  # 转盘转播某应用时，告诉路由面板暂时别抢它的输出

# 音源栏里「其他发声程序」的忽略名单（系统音频基础进程 / 本程序自身）
SOURCE_SKIP = {
    "svchost.exe", "explorer.exe", "dwm.exe", "audiodg.exe", "system", "registry",
    "pythonw.exe", "python.exe", "pythonw3.13.exe", "python3.13.exe",
    "searchapp.exe", "searchhost.exe", "textinputhost.exe", "lockapp.exe",
    "startmenuexperiencehost.exe", "shellexperiencehost.exe", "gamebarpresencewriter.exe",
    "gameinputredistservice.exe", "gameinputrawinputproxy.exe",
}
WHEEL_SIZE = 520

_RAW_MOUSE = None

# ────────────────────────── 配色（与主面板一致） ──────────────────────────
BG = "#0e1016"
CARD = "#171a23"
CARD2 = "#212634"
LINE = "#2b3242"
ON = "#7b61ff"
ON_TX = "#ffffff"
ON_DIM = "#342b63"
OFF = "#252b3a"
OFF_TX = "#8a8a99"
TEXT = "#eef0f6"
MUTED = "#8b93a8"
SUB = "#a7aec2"
OK_C = "#34d399"
WARN_C = "#fbbf24"
ERR_C = "#f87171"
# 主题扩展色（_apply_theme 会覆盖）
HOVER = "#283044"
ON_HOVER = "#A596FF"
ACCENT_SOFT = "#B9AEFF"
DANGER_BG = "#3A2028"
DANGER_FG = "#FF9AA5"
DANGER_HOVER = "#4A2A34"
PLAY_BG = "#2A2350"

_log_lock = threading.Lock()


def _log(msg):
    try:
        line = "[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
        with _log_lock:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line)
            try:
                if os.path.getsize(LOG_FILE) > 512 * 1024:
                    with open(LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
                        tail = f.read()[-200 * 1024:]
                    with open(LOG_FILE, "w", encoding="utf-8") as f:
                        f.write(tail)
            except Exception:
                pass
    except Exception:
        pass


# ────────────────────────── 图标资源 ──────────────────────────
_ICON_CACHE = {}
_ICON_REFS = []
_ICON_ROOT = None


def load_icon(name, size=None):
    """Load an asset PNG into a Tk PhotoImage (cached). None if missing."""
    global _ICON_ROOT
    # Tk images belong to a Tcl interpreter. When a new root is created (tests,
    # reopening the window), drop images bound to the old interpreter.
    root = getattr(tk, "_default_root", None)
    if root is not _ICON_ROOT:
        _ICON_CACHE.clear()
        _ICON_REFS.clear()
        _ICON_ROOT = root
        try:
            import ui_kit
            ui_kit.clear_photo_cache()
        except Exception:
            pass
        try:
            gc.collect()
        except Exception:
            pass
    key = (name, size)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    path = os.path.join(ICON_DIR, name)
    if not os.path.isfile(path):
        _ICON_CACHE[key] = None
        return None
    try:
        img = tk.PhotoImage(file=path)
        if size and img.width() > size:
            factor = max(1, int(round(img.width() / float(size))))
            img = img.subsample(factor, factor)
        _ICON_CACHE[key] = img
        _ICON_REFS.append(img)
        return img
    except Exception:
        _ICON_CACHE[key] = None
        return None


def apply_window_icon(win):
    ico = os.path.join(ASSETS_DIR, "app.ico")
    current_ok = False
    try:
        if os.path.isfile(ico):
            # 只设 default 只会影响之后新建的 Toplevel；当前窗口必须单独设一次，
            # 否则标题栏/任务栏仍显示 pythonw 的默认图标。
            try:
                win.iconbitmap(ico)
                current_ok = True
            except Exception:
                pass
            try:
                win.iconbitmap(default=ico)
            except Exception:
                pass
    except Exception:
        pass
    if not current_ok:
        try:
            img = load_icon("app_64.png", 32)
            if img is not None:
                win.iconphoto(True, img)
        except Exception:
            pass


try:
    from ui_kit import (ToggleSwitch, RoundedButton, RoundedCard, make_scrollbar,
                        apply_scrollbar_style, ToolTipManager, ScrollHub)
except Exception:          # 兼容旧部署：没有 ui_kit 时退回原生控件
    ToggleSwitch = RoundedButton = RoundedCard = None
    make_scrollbar = None
    apply_scrollbar_style = None
    ToolTipManager = None
    ScrollHub = None


class HotkeyWatcher(threading.Thread):
    """轮询 GetAsyncKeyState 的全局快捷键监视器（不装键盘钩子，对提权窗口也有效）。"""

    def __init__(self):
        super().__init__(daemon=True, name="hotkey-watcher")
        self._lock = threading.Lock()
        self._bindings = []       # [(handle, mods, vk, callback)]
        self._paused = False
        self._stop_evt = threading.Event()

    def set_bindings(self, bindings):
        parsed = []
        for handle, combo, callback in bindings:
            p = parse_hotkey(combo)
            if p is None:
                continue
            parsed.append((handle, p[0], p[1], callback))
        with self._lock:
            self._bindings = parsed

    def set_paused(self, flag):
        with self._lock:
            self._paused = bool(flag)

    def stop(self):
        self._stop_evt.set()

    def run(self):
        try:
            u = ctypes.WinDLL("user32", use_last_error=True)
            u.GetAsyncKeyState.argtypes = [ctypes.c_int]
            u.GetAsyncKeyState.restype = ctypes.c_short
        except Exception:
            return
        previous = set()
        while not self._stop_evt.is_set():
            with self._lock:
                paused = self._paused
                bindings = list(self._bindings)
            if paused:
                previous = set()
                time.sleep(0.04)
                continue
            active = []
            for handle, mods, code, cb in bindings:
                if isinstance(code, str):
                    down = _raw_down(code)
                else:
                    down = bool(u.GetAsyncKeyState(code) & 0x8000)
                if down:
                    for m in mods:
                        if not any(u.GetAsyncKeyState(mv) & 0x8000 for mv in MOD_VK[m]):
                            down = False
                            break
                if down:
                    active.append((handle, cb))
            active_ids = {h for h, _ in active}
            for handle, cb in active:
                if handle not in previous:
                    try:
                        cb()
                    except Exception:
                        _log("热键回调异常: " + traceback.format_exc())
            previous = active_ids
            time.sleep(0.02)


# ────────────────────────── 音频解码 ──────────────────────────
def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    cands = [
        os.path.join(RES_DIR, "bin", "ffmpeg.exe"),
        os.path.join(RES_DIR, "ffmpeg.exe"),
        os.path.join(os.path.expanduser("~"), "AppData", "Local", "Microsoft", "WinGet", "Links", "ffmpeg.exe"),
        r"C:\ffmpeg\bin\ffmpeg.exe",
        r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
    ]
    for p in cands:
        if os.path.isfile(p):
            return p
    return None


def decode_backend_ok():
    """是否有可用的解码引擎（内置 miniaudio 或 ffmpeg）。"""
    return _miniaudio is not None or find_ffmpeg() is not None


def _decode_miniaudio(path):
    """内置 miniaudio 解码（mp3 / wav / flac / ogg）。按字节读取，避开中文路径问题。"""
    with open(path, "rb") as f:
        data = f.read()
    decoded = _miniaudio.decode(data, output_format=_miniaudio.SampleFormat.SIGNED16,
                                nchannels=CHANNELS, sample_rate=RATE)
    arr = np.frombuffer(decoded.samples, dtype=np.int16)
    if arr.size < CHANNELS:
        raise RuntimeError("解码结果为空")
    return arr[: (arr.size // CHANNELS) * CHANNELS].reshape(-1, CHANNELS).copy()


def _decode_ffmpeg(path):
    ff = find_ffmpeg()
    if not ff:
        raise RuntimeError("未安装 ffmpeg")
    cmd = [ff, "-v", "error", "-i", path, "-f", "s16le", "-acodec", "pcm_s16le",
           "-ac", str(CHANNELS), "-ar", str(RATE), "-"]
    flags = 0x08000000 if os.name == "nt" else 0     # CREATE_NO_WINDOW
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=120, creationflags=flags)
    except Exception as exc:
        raise RuntimeError("ffmpeg 启动失败：%s" % exc)
    if proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError("解码失败：" + (err[-1][:80] if err else "ffmpeg 返回 %d" % proc.returncode))
    arr = np.frombuffer(proc.stdout, dtype=np.int16)
    if arr.size < CHANNELS:
        raise RuntimeError("解码结果为空")
    return arr[: (arr.size // CHANNELS) * CHANNELS].reshape(-1, CHANNELS).copy()


def decode_audio(path):
    """解码为 int16 / 48kHz / 立体声 numpy 数组 (n, 2)。

    优先用内置 miniaudio（免 ffmpeg；支持 mp3 / wav / flac / ogg），
    不支持的格式（m4a / aac / wma / opus）再回退到 ffmpeg（如果系统里有）。
    """
    if np is None:
        raise RuntimeError("缺少 numpy，请先 pip install numpy")
    if not os.path.isfile(path):
        raise RuntimeError("文件不存在：" + os.path.basename(path))
    err = None
    if _miniaudio is not None:
        try:
            return _decode_miniaudio(path)
        except Exception as exc:
            err = exc
    if find_ffmpeg():
        return _decode_ffmpeg(path)
    if err is not None:
        raise RuntimeError("解码失败（该格式可能需要 ffmpeg）：%s" % str(err)[:60])
    raise RuntimeError("需要 miniaudio 或 ffmpeg 才能解码音频")


# ────────────────────────── 播放引擎 ──────────────────────────
class AudioPlayer:
    """单音效播放（按新音效会顶掉旧的），同时推送到多个输出设备。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._shared = {"clip": None, "gain": 1.0, "gen": 0, "id": None,
                        "stopping": False, "stop_gen": -1, "stop_fade_ms": 0,
                        "send_gain": 1.0, "monitor_gain": 1.0, "start_frame": 0}
        self._pos = {}          # key -> [gen, pos, fade_left, fade_total]
        self._streams = {}      # key -> sounddevice.OutputStream
        self._devices = {}      # key -> device index
        self._errors = {}
        self._wanted = {}       # key -> device index (configured)
        self._mic = None        # MicPassthrough（只有 send 流混入）

    # ----- 设备配置 -----
    def configure(self, targets):
        """targets: {"monitor": (device_idx|None, on), "send": (device_idx|None, on)}"""
        close_keys = []
        open_items = []
        with self._lock:
            for key in ("monitor", "send"):
                idx, on = targets.get(key, (None, False))
                want = idx if (on and idx is not None) else None
                cur = self._devices.get(key)
                if want != cur:
                    if cur is not None:
                        close_keys.append(key)
                    if want is not None:
                        open_items.append((key, want))
        for key in close_keys:
            self._close_stream(key)
        for key, idx in open_items:
            self._open_stream(key, idx)

    def _open_stream(self, key, idx):
        if sd is None:
            self._errors[key] = "缺少 sounddevice"
            return
        try:
            def _cb(outdata, frames, time_info, status):
                self._callback(key, outdata, frames)

            st = sd.OutputStream(device=idx, samplerate=RATE, channels=CHANNELS,
                                 dtype="int16", blocksize=BLOCK, callback=_cb)
            st.start()
            with self._lock:
                self._streams[key] = st
                self._devices[key] = idx
                self._errors.pop(key, None)
        except Exception as exc:
            self._errors[key] = str(exc)[:80]
            _log("打开输出设备失败 %s #%s: %s" % (key, idx, exc))

    def _close_stream(self, key):
        with self._lock:
            st = self._streams.pop(key, None)
            self._devices.pop(key, None)
            self._pos.pop(key, None)
        if st is not None:
            try:
                st.stop()
                st.close()
            except Exception:
                pass

    def errors(self):
        with self._lock:
            return dict(self._errors)

    def set_mic(self, mic):
        """mic 需提供 read(frames)->float32 单声道数组；只混进 send（送队友）流。"""
        with self._lock:
            self._mic = mic

    # ----- 播放控制 -----
    def play(self, clip_id, pcm, gain=1.0):
        with self._lock:
            sg = self._shared.get("send_gain", 1.0)
            mg = self._shared.get("monitor_gain", 1.0)
            self._shared = {
                "clip": pcm,
                "gain": max(0.0, float(gain)),
                "gen": self._shared["gen"] + 1,
                "id": clip_id,
                "stopping": False, "stop_gen": -1, "stop_fade_ms": 0,
                "send_gain": sg, "monitor_gain": mg,
                "start_frame": 0,
            }

    def set_stream_gains(self, send=None, monitor=None):
        """Set independent output (teammates) and local monitor gains."""
        with self._lock:
            sh = self._shared
            if send is not None:
                sh["send_gain"] = max(0.0, min(1.0, float(send)))
            if monitor is not None:
                sh["monitor_gain"] = max(0.0, min(1.0, float(monitor)))

    def stop(self, fade_ms=0):
        """停止播放。fade_ms>0 时先做一段线性淡出再清空（避免硬切爆音）。"""
        with self._lock:
            sh = self._shared
            gen = sh["gen"]
            if sh.get("clip") is not None and fade_ms and fade_ms > 0 and self._streams:
                if sh.get("stopping") and sh.get("stop_gen") == gen:
                    return
                sh["stopping"] = True
                sh["stop_gen"] = gen
                sh["stop_fade_ms"] = max(5, min(2000, int(fade_ms)))
                return
            sg = sh.get("send_gain", 1.0)
            mg = sh.get("monitor_gain", 1.0)
            self._shared = {"clip": None, "gain": 1.0, "gen": gen + 1, "id": None,
                            "stopping": False, "stop_gen": -1, "stop_fade_ms": 0,
                            "send_gain": sg, "monitor_gain": mg, "start_frame": 0}

    def current_id(self):
        with self._lock:
            sh = self._shared
            clip = sh["clip"]
            if clip is None:
                return None
            gen = sh["gen"]
            streams = list(self._streams)
            if not streams:
                return None
            alive = False
            for key in streams:
                st = self._pos.get(key)
                if st is None or st[0] != gen:
                    alive = True          # 这一路还没跑到新的 gen，马上就出声
                    break
                if st[1] < len(clip):
                    alive = True
                    break
            return sh["id"] if alive else None

    def progress(self):
        """Return (frame, total_frames) of the clip currently loaded.

        Positions come from the audio callback counters, so the UI progress
        bar reflects what is actually being sent to the devices.
        """
        with self._lock:
            sh = self._shared
            clip = sh.get("clip")
            if clip is None:
                return 0, 0
            total = len(clip)
            gen = sh["gen"]
            pos = 0
            for st in self._pos.values():
                if st is not None and st[0] == gen:
                    pos = max(pos, int(st[1]))
            return max(0, min(pos, total)), total

    def seek(self, frame):
        """Jump every output stream to ``frame`` inside the current clip."""
        with self._lock:
            sh = self._shared
            clip = sh.get("clip")
            if clip is None:
                return
            total = len(clip)
            frame = max(0, min(int(frame), max(0, total - 1)))
            sh["start_frame"] = frame
            gen = sh["gen"]
            # A pending fade-out should not continue after a seek.
            sh["stopping"] = False
            sh["stop_gen"] = -1
            for key, st in list(self._pos.items()):
                if st is not None and st[0] == gen:
                    st[1] = frame
                    st[2] = 0
                    st[3] = 0

    def close(self):
        for key in ("monitor", "send"):
            self._close_stream(key)

    # ----- 音频回调（PortAudio 线程） -----
    def _callback(self, key, outdata, frames):
        mic = None
        acc = None
        with self._lock:
            sh = self._shared
            gen = sh["gen"]
            clip = sh["clip"]
            gain = sh["gain"] * float(sh.get("send_gain" if key == "send" else "monitor_gain", 1.0))
            if key == "send":
                mic = self._mic
            pos_state = self._pos.get(key)
            if pos_state is None or pos_state[0] != gen:
                start = max(0, int(sh.get("start_frame", 0) or 0))
                pos_state = [gen, start, 0, 0]        # gen, pos, stop-fade-left, stop-fade-total
                self._pos[key] = pos_state
            stopping = bool(sh.get("stopping")) and sh.get("stop_gen") == gen
            if stopping and pos_state[3] == 0:
                total = max(1, int(RATE * float(sh.get("stop_fade_ms", 60)) / 1000.0))
                pos_state[3] = total
                pos_state[2] = total
            if clip is not None:
                n_clip = len(clip)
                pos = pos_state[1]
                if pos < n_clip:
                    block = clip[pos:pos + frames]
                    n = len(block)
                    pos_state[1] = pos + n
                    # 音效首尾约 6ms 淡入淡出
                    fade_len = min(288, max(1, n_clip // 8))
                    env = None
                    if pos < fade_len:
                        e = min(n, fade_len - pos)
                        env = np.ones(n, dtype=np.float32)
                        env[:e] = (np.arange(pos, pos + e, dtype=np.float32) + 1.0) / float(fade_len)
                    tail_start = n_clip - fade_len
                    if pos + n > tail_start:
                        a = max(0, tail_start - pos)
                        if a < n:
                            if env is None:
                                env = np.ones(n, dtype=np.float32)
                            env[a:n] = np.minimum(env[a:n],
                                                  (n_clip - (pos + np.arange(a, n, dtype=np.float32))) / float(fade_len))
                    if pos_state[3] > 0:
                        fl = pos_state[2]
                        ft = pos_state[3]
                        fe = np.clip((fl - np.arange(n, dtype=np.float32)) / float(ft), 0.0, 1.0)
                        env = fe if env is None else env * fe
                        pos_state[2] = fl - n
                        if pos_state[2] <= 0 and stopping:
                            # 这一路淡出完毕：清空，另一路最多再响完当前回调
                            sh["clip"] = None
                            sh["stopping"] = False
                            sh["id"] = None
                    if gain > 0.0:
                        acc = block.astype(np.float32) * np.float32(gain)
                        if env is not None:
                            acc *= env[:, None]
                    if acc is None:
                        acc = None
                    else:
                        if len(acc) < frames:
                            acc = np.pad(acc, ((0, frames - len(acc)), (0, 0)))
        if acc is None and mic is None:
            outdata.fill(0)
            return
        if acc is None:
            acc = np.zeros((frames, 2), dtype=np.float32)
        if mic is not None:
            try:
                mic_block = np.asarray(mic.read(frames), dtype=np.float32).reshape(-1)
            except Exception:
                mic_block = None
            if mic_block is not None and len(mic_block) >= frames:
                acc = acc + (mic_block[:frames].astype(np.float32) * np.float32(32767.0))[:, None]
        out = np.clip(acc, -32768.0, 32767.0).astype(np.int16)
        outdata[:] = out


# ────────────────────────── 设备枚举 ──────────────────────────
def list_output_devices():
    """返回可选的输出设备 [{'index', 'name', 'api'}]，优先 Windows WASAPI。"""
    if sd is None:
        return []
    try:
        apis = sd.query_hostapis()
        devs = sd.query_devices()
    except Exception:
        return []
    wasapi = None
    for i, h in enumerate(apis):
        if "WASAPI" in h.get("name", ""):
            wasapi = i
            break
    out = []
    for i, d in enumerate(devs):
        if d.get("max_output_channels", 0) <= 0:
            continue
        if wasapi is not None and d.get("hostapi") != wasapi:
            continue
        name = (d.get("name") or "").strip()
        if not name:
            continue
        out.append({"index": i, "name": name,
                    "api": apis[d["hostapi"]]["name"] if d.get("hostapi") is not None else ""})
    if not out:      # 没拿到 WASAPI 就退回所有 host 的输出设备（去重）
        seen = set()
        for i, d in enumerate(devs):
            if d.get("max_output_channels", 0) > 0 and d.get("name") not in seen:
                seen.add(d.get("name"))
                out.append({"index": i, "name": d["name"],
                            "api": apis[d["hostapi"]]["name"]})
    return out


def _pick_device(devs, *needles, exclude=()):
    for needle in needles:
        low = needle.lower()
        for d in devs:
            nm = d["name"].lower()
            if low in nm and not any(x in nm for x in exclude):
                return d["index"], d["name"]
    return None, None


def _set_raw_mouse(rm):
    global _RAW_MOUSE
    _RAW_MOUSE = rm


def _raw_down(token):
    rm = _RAW_MOUSE
    return bool(rm is not None and rm.down(token))


def _win_u32():
    try:
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u.GetAsyncKeyState.restype = ctypes.c_short
        return u
    except Exception:
        return None


_MOUSE_BTN_VKS = (("mouse4", 0x05), ("mouse5", 0x06), ("mouse3", 0x04))


def _pressed_mouse_buttons():
    """当前按下的鼠标副键/滚轮集合（Raw Input 为主，GetAsyncKeyState 兜底）。"""
    out = set()
    rm = _RAW_MOUSE
    if rm is not None:
        try:
            out |= rm.current_tokens()
        except Exception:
            pass
    u = _win_u32()
    if u is not None:
        for name, vk in _MOUSE_BTN_VKS:
            try:
                if u.GetAsyncKeyState(vk) & 0x8000:
                    out.add(name)
            except Exception:
                pass
    return out


def _windowed_pids():
    """{pid: 可见窗口标题}（自动发现用）。"""
    try:
        u = ctypes.WinDLL("user32", use_last_error=True)
        out = {}
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def _cb(hwnd, _lparam):
            try:
                if not u.IsWindowVisible(hwnd):
                    return True
                n = u.GetWindowTextLengthW(hwnd)
                if n <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(hwnd, buf, n + 1)
                title = (buf.value or "").strip()
                if not title:
                    return True
                pid = ctypes.c_ulong(0)
                u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                p = int(pid.value)
                if p:
                    old = out.get(p)
                    if old is None or len(title) > len(old):
                        out[p] = title
            except Exception:
                pass
            return True

        u.EnumWindows(WNDENUMPROC(_cb), 0)
        return out
    except Exception:
        return {}


def _clean_title(title, exe):
    t = " ".join((title or "").split())
    for sep in (" - ", " — "):
        if sep in t:
            h = t.split(sep)[0].strip()
            if h:
                t = h
    if not t:
        return os.path.splitext(exe or "未知程序")[0]
    return t[:18]


def _find_sd_input_index(sub):
    if sd is None:
        return None
    try:
        apis = sd.query_hostapis()
        devs = sd.query_devices()
        was = next((i for i, h in enumerate(apis) if "WASAPI" in h.get("name", "")), None)
        low = sub.lower()
        for i, d in enumerate(devs):
            if was is not None and d.get("hostapi") != was:
                continue
            if d.get("max_input_channels", 0) > 0 and low in (d.get("name") or "").lower():
                return i
    except Exception:
        pass
    return None


def list_input_devices():
    """可选的物理麦克风（WASAPI 输入；排除虚拟声卡/立体声混音）。"""
    if sd is None:
        return []
    try:
        apis = sd.query_hostapis()
        devs = sd.query_devices()
    except Exception:
        return []
    wasapi = None
    for i, h in enumerate(apis):
        if "WASAPI" in h.get("name", ""):
            wasapi = i
            break
    skip = ("voicemeeter", "vb-audio", "cable", "virtual", "streaming",
            "立体声混音", "stereo mix", "内部 aux", "line in", "线路输入")
    out = []
    for i, d in enumerate(devs):
        if d.get("max_input_channels", 0) <= 0:
            continue
        if wasapi is not None and d.get("hostapi") != wasapi:
            continue
        name = (d.get("name") or "").strip()
        if not name or any(s in name.lower() for s in skip):
            continue
        out.append({"index": i, "name": name, "sr": d.get("default_samplerate") or 48000})
    return out


# 常见虚拟声卡对：(播放端关键字, 采集端关键字)。排在前面的优先。
VIRTUAL_SOUND_CARD_PAIRS = [
    ("VoiceMeeter Input", "VoiceMeeter Output"),
    ("CABLE Input", "CABLE Output"),
    ("VoiceMeeter Aux Input", "VoiceMeeter Aux Output"),
    ("VoiceMeeter VAIO3 Input", "VoiceMeeter VAIO3 Output"),
]


def detect_virtual_pair(sd_outs, mm_outs, mm_ins, prefer=""):
    """探测当前系统的虚拟声卡对（VoiceMeeter / VB-CABLE 等）。

    返回 {"send_name","send_id","send_sub","recv_name","recv_id","recv_sub"} 或 None。
    prefer 是当前配置的 send_device（播放端名字），命中时优先用那一对。
    """
    sd_names = [((d.get("name") if isinstance(d, dict) else str(d)) or "") for d in (sd_outs or [])]
    outs = list(mm_outs or [])
    ins = list(mm_ins or [])
    cands = []
    for send_sub, recv_sub in VIRTUAL_SOUND_CARD_PAIRS:
        s_low, r_low = send_sub.lower(), recv_sub.lower()
        send_sd = next((n for n in sd_names if s_low in n.lower()), None)
        if not send_sd:
            continue
        send_mm = next((d for d in outs if s_low in (getattr(d, "name", "") or "").lower()), None)
        recv_mm = next((d for d in ins if r_low in (getattr(d, "name", "") or "").lower()), None)
        if send_mm is None or recv_mm is None:
            continue
        cands.append({
            "send_name": send_sd,
            "send_id": getattr(send_mm, "id", None),
            "send_sub": send_sub,
            "recv_name": getattr(recv_mm, "name", "") or recv_sub,
            "recv_id": getattr(recv_mm, "id", None),
            "recv_sub": recv_sub,
        })
    if not cands:
        return None
    if prefer:
        low = prefer.lower()
        for c in cands:
            if c["send_name"].lower() == low or c["send_sub"].lower() in low or low in c["send_name"].lower():
                return c
    return cands[0]


# ─────────────────── 系统默认录音设备切换（IPolicyConfig） ───────────────────
class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort),
                ("Data3", ctypes.c_ushort), ("Data4", ctypes.c_ubyte * 8)]

    def __init__(self, s, **kw):
        super().__init__(**kw)
        import uuid
        u = uuid.UUID(s)
        self.Data1, self.Data2, self.Data3 = u.time_low, u.time_mid, u.time_hi_version
        b = u.bytes
        for i in range(8):
            self.Data4[i] = b[8 + i]


_RPC_E_CHANGED_MODE = -2147417850   # 0x80010106


def set_default_capture(device_id):
    """把系统默认录音设备的三个角色切到 device_id；失败抛 OSError。"""
    if not device_id:
        raise OSError("没有指定麦克风设备")
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx.restype = ctypes.c_long
    ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
    hr_init = int(ole32.CoInitializeEx(None, 0))
    need_uninit = hr_init in (0, 1)
    if hr_init < 0 and hr_init != _RPC_E_CHANGED_MODE:
        raise OSError("CoInitializeEx 失败 0x%08X" % (hr_init & 0xFFFFFFFF))
    ptr = ctypes.c_void_p()
    vt = None
    try:
        clsid = _GUID("870af99c-171d-4f9e-af0d-e63df40c2bc9")
        iid = _GUID("f8679f50-850a-41cf-9c72-430f290290c8")
        ole32.CoCreateInstance.restype = ctypes.c_long
        ole32.CoCreateInstance.argtypes = [
            ctypes.POINTER(_GUID), ctypes.c_void_p, ctypes.c_ulong,
            ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p),
        ]
        hr = int(ole32.CoCreateInstance(ctypes.byref(clsid), None, 1,
                                        ctypes.byref(iid), ctypes.byref(ptr)))
        if hr != 0 or not ptr.value:
            raise OSError("CoCreateInstance(IPolicyConfig) 失败 0x%08X" % (hr & 0xFFFFFFFF))
        vt = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        fn = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p,
                                ctypes.c_wchar_p, ctypes.c_int)(vt[13])
        for role in (0, 1, 2):
            r = int(fn(ptr, device_id, role))
            if r != 0:
                raise OSError("SetDefaultEndpoint(role=%d) 失败 0x%08X"
                              % (role, r & 0xFFFFFFFF))
    finally:
        if ptr.value and vt is not None:
            try:
                rel = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])
                rel(ptr)
            except Exception:
                pass
        if need_uninit:
            try:
                ole32.CoUninitialize()
            except Exception:
                pass


# ─────────────────── 物理麦直通（16k/44.1k → 48k，混进送队友流） ───────────────────
class MicPassthrough:
    """采集物理麦，重采样到 48kHz 单声道 float32，写进环形缓冲供输出回调读取。"""

    def __init__(self, out_rate=RATE, buffer_ms=60):
        self.out_rate = out_rate
        self._stream = None
        self.in_rate = out_rate
        self.gain = 1.0
        self.buffer_ms = max(0, int(buffer_ms))
        self.target_frames = int(out_rate * self.buffer_ms / 1000.0)
        self._primed = self.target_frames <= 0
        self._corr = 0.0
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._base = 0
        self._cursor = 0.0
        self._prev_last = 0.0
        cap = out_rate * 2
        self._ring = np.zeros(cap, dtype=np.float32) if np is not None else None
        self._w = 0
        self._r = 0
        self._avail = 0

    def start(self, device_idx, gain=1.0):
        if sd is None or np is None:
            raise RuntimeError("缺少 sounddevice / numpy")
        info = sd.query_devices(device_idx)
        sr = int(round(float(info.get("default_samplerate") or 48000)))
        self.in_rate = sr
        self.gain = float(gain)
        self._base = 0
        self._cursor = 0.0
        self._prev_last = 0.0
        self._w = self._r = self._avail = 0
        self._primed = self.target_frames <= 0
        self._corr = 0.0
        blocksize = max(128, int(sr * 0.02))
        self._stream = sd.InputStream(device=device_idx, samplerate=sr, channels=1,
                                      dtype="float32", blocksize=blocksize,
                                      callback=self._cb)
        self._stream.start()

    def _cb(self, indata, frames, time_info, status):
        try:
            mono = np.asarray(indata[:, 0], dtype=np.float32).copy()
            self._resample_write(mono)
        except Exception:
            pass

    def _resample_write(self, mono):
        L = len(mono)
        if L <= 0:
            return
        # 根据当前缓冲水位微调重采样步长（±0.3%）：补偿麦克风与声卡两套晶振的时钟漂移
        if self.target_frames > 0:
            with self._lock:
                occ = self._avail
            err = max(-1.0, min(1.0, (occ - self.target_frames) / float(self.target_frames)))
            self._corr += 0.05 * (err - self._corr)
            self._corr = max(-0.003, min(0.003, self._corr))
            step_adj = 1.0 + self._corr
        else:
            step_adj = 1.0
        with self._state_lock:
            base = self._base
            cursor = self._cursor
            prev = self._prev_last
            step = (float(self.in_rate) / float(self.out_rate)) * step_adj
            last_abs = base + L - 1
            out = None
            if cursor <= last_abs:
                n = int((last_abs - cursor) / step) + 1
                pos = cursor + step * np.arange(n, dtype=np.float64)
                ext = np.empty(L + 1, dtype=np.float32)
                ext[0] = prev
                ext[1:] = mono
                x = pos - base + 1.0
                out = np.interp(x, np.arange(L + 1, dtype=np.float64), ext).astype(np.float32)
                self._cursor = cursor + step * n
            self._base = base + L
            self._prev_last = float(mono[-1])
        if out is not None and len(out):
            self._write(out)

    def _write(self, arr):
        n = len(arr)
        with self._lock:
            ring = self._ring
            cap = len(ring)
            if n >= cap:
                ring[:] = arr[-cap:]
                self._w = 0
                self._r = 0
                self._avail = cap
                return
            end = self._w + n
            if end <= cap:
                ring[self._w:end] = arr
            else:
                first = cap - self._w
                ring[self._w:] = arr[:first]
                ring[:end - cap] = arr[first:]
            self._w = end % cap
            self._avail = self._avail + n
            # 水位过高：丢掉最旧的多余数据，稳定在目标缓冲附近（不整段清空）
            max_frames = min(cap, max(self.target_frames * 5, self.out_rate // 2))
            if self._avail > max_frames:
                drop = self._avail - max(self.target_frames, 1)
                self._r = (self._r + drop) % cap
                self._avail -= drop

    def read(self, frames):
        out = np.zeros(frames, dtype=np.float32)
        with self._lock:
            if not self._primed:
                if self._avail >= self.target_frames:
                    self._primed = True
                else:
                    return out
            avail = self._avail
            if avail <= 0:
                return out
            take = min(frames, avail)
            ring = self._ring
            cap = len(ring)
            r = self._r
            if r + take <= cap:
                out[:take] = ring[r:r + take]
            else:
                first = cap - r
                out[:first] = ring[r:]
                out[first:take] = ring[:take - first]
            self._r = (r + take) % cap
            self._avail = avail - take
        if self.gain != 1.0:
            out *= np.float32(self.gain)
        return out

    def stop(self):
        st = self._stream
        self._stream = None
        if st is not None:
            try:
                st.stop()
                st.close()
            except Exception:
                pass


class LoopbackMonitor:
    """把 VoiceMeeter Output 的混音回放到本地耳机（转播媒体时的本地监听；不含物理麦）。"""

    def __init__(self, out_rate=RATE):
        self.out_rate = out_rate
        self._ist = None
        self._ost = None
        self.in_rate = out_rate
        self.gain = 1.0
        self._lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._base = 0
        self._cursor = 0.0
        self._prev = np.zeros(2, dtype=np.float32) if np is not None else None
        cap = out_rate
        self._ring = np.zeros((cap, 2), dtype=np.float32) if np is not None else None
        self._w = 0
        self._r = 0
        self._avail = 0

    def start(self, capture_idx, play_idx, gain=1.0):
        if sd is None or np is None:
            raise RuntimeError("缺少 sounddevice / numpy")
        info = sd.query_devices(capture_idx)
        sr = int(round(float(info.get("default_samplerate") or 44100)))
        self.in_rate = sr
        self.gain = float(gain)
        self._base = 0
        self._cursor = 0.0
        self._prev = np.zeros(2, dtype=np.float32)
        self._w = self._r = self._avail = 0
        blocksize = max(128, int(sr * 0.02))

        def _in_cb(indata, frames, time_info, status):
            try:
                self._resample_write(np.asarray(indata, dtype=np.float32).copy())
            except Exception:
                pass

        def _out_cb(outdata, frames, time_info, status):
            try:
                data = self._read(frames)
                outdata[:] = np.clip(data * np.float32(self.gain * 32767.0),
                                     -32768.0, 32767.0).astype(np.int16)
            except Exception:
                outdata.fill(0)

        self._ist = sd.InputStream(device=capture_idx, samplerate=sr, channels=2,
                                   dtype="float32", blocksize=blocksize, callback=_in_cb)
        self._ost = sd.OutputStream(device=play_idx, samplerate=self.out_rate, channels=2,
                                    dtype="int16", blocksize=BLOCK, callback=_out_cb)
        self._ist.start()
        self._ost.start()

    def _resample_write(self, stereo):
        L = len(stereo)
        if L <= 0:
            return
        with self._state_lock:
            base = self._base
            cursor = self._cursor
            prev = self._prev
            step = float(self.in_rate) / float(self.out_rate)
            last_abs = base + L - 1
            out = None
            if cursor <= last_abs:
                n = int((last_abs - cursor) / step) + 1
                pos = cursor + step * np.arange(n, dtype=np.float64)
                ext = np.empty((L + 1, 2), dtype=np.float32)
                ext[0] = prev
                ext[1:] = stereo
                x = pos - base + 1.0
                xi = np.arange(L + 1, dtype=np.float64)
                c0 = np.interp(x, xi, ext[:, 0]).astype(np.float32)
                c1 = np.interp(x, xi, ext[:, 1]).astype(np.float32)
                out = np.stack([c0, c1], axis=1)
                self._cursor = cursor + step * n
            self._base = base + L
            self._prev = stereo[-1].copy()
        if out is not None and len(out):
            self._write(out)

    def _write(self, arr):
        n = len(arr)
        with self._lock:
            ring = self._ring
            cap = len(ring)
            if n >= cap:
                ring[:] = arr[-cap:]
                self._w = self._r = 0
                self._avail = cap
                return
            end = self._w + n
            if end <= cap:
                ring[self._w:end] = arr
            else:
                first = cap - self._w
                ring[self._w:] = arr[:first]
                ring[:end - cap] = arr[first:]
            self._w = end % cap
            self._avail = min(cap, self._avail + n)
            if self._avail >= cap:
                self._r = self._w

    def _read(self, frames):
        out = np.zeros((frames, 2), dtype=np.float32)
        with self._lock:
            avail = self._avail
            if avail <= 0:
                return out
            take = min(frames, avail)
            ring = self._ring
            cap = len(ring)
            r = self._r
            if r + take <= cap:
                out[:take] = ring[r:r + take]
            else:
                first = cap - r
                out[:first] = ring[r:]
                out[first:take] = ring[:take - first]
            self._r = (r + take) % cap
            self._avail = avail - take
        return out

    def stop(self):
        for attr in ("_ist", "_ost"):
            st = getattr(self, attr, None)
            setattr(self, attr, None)
            if st is not None:
                try:
                    st.stop()
                    st.close()
                except Exception:
                    pass


class WheelOverlay:
    """无焦点、鼠标穿透的置顶转盘（Tk Toplevel + 透明色 key）。"""

    CHROMA = "#010203"

    def __init__(self, master):
        self.win = tk.Toplevel(master)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-transparentcolor", self.CHROMA)
        except Exception:
            pass
        try:
            self.win.attributes("-alpha", 0.97)
        except Exception:
            pass
        self.style = dict(wheel_model.DEFAULT_STYLE)
        self.size = int(self.style["size"])
        self.cv = tk.Canvas(self.win, width=self.size, height=self.size, bg=self.CHROMA,
                            highlightthickness=0, bd=0)
        self.cv.pack()
        self.win.update_idletasks()
        self._apply_styles()
        self.visible = False
        self.pages = []
        self.page = 0
        self.hover = None
        self.center = (0, 0)
        self.hint = "K"
        self.dwell_ms = 900
        self.progress = 0.0
        self.picker = False
        self.preview = False
        self.title = ""
        self._photo = None
        self.aim = None
        self._sw = 0
        self._sh = 0

    def _apply_styles(self):
        if os.name != "nt":
            return
        try:
            u = ctypes.WinDLL("user32", use_last_error=True)
            try:
                u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
                u.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
                u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
                u.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            except Exception:
                pass
            hwnd = u.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            GWL_EXSTYLE = -20
            WS_EX_NOACTIVATE = 0x08000000
            WS_EX_TOOLWINDOW = 0x00000080
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_LAYERED = 0x00080000
            cur = u.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            u.SetWindowLongPtrW(hwnd, GWL_EXSTYLE,
                                cur | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT | WS_EX_LAYERED)
        except Exception:
            pass

    def show(self, pages, hint="K", dwell_ms=900, style=None, picker=False, title="",
             preview=False):
        self.picker = bool(picker)
        self.preview = bool(preview)
        self.title = str(title or "")
        self.style = dict(wheel_model.DEFAULT_STYLE)
        if isinstance(style, dict):
            self.style.update(style)
        self.size = int(self.style.get("size") or 520)
        try:
            self.win.attributes("-alpha", float(self.style.get("opacity", 0.95)))
        except Exception:
            pass
        self.pages = pages
        self.page = 0
        self.hover = None
        self.hint = hint
        self.dwell_ms = dwell_ms
        self.progress = 0.0
        self.aim = None
        try:
            sw = self.win.winfo_screenwidth()
            sh = self.win.winfo_screenheight()
        except Exception:
            sw, sh = 1920, 1080
        # never let an oversized wheel run off the current screen
        self.size = max(wheel_model.WHEEL_MIN_SIZE,
                        min(self.size, max(wheel_model.WHEEL_MIN_SIZE, min(sw, sh) - 24)))
        self.cv.configure(width=self.size, height=self.size)
        self._sw, self._sh = sw, sh
        self.center = (sw // 2, sh // 2)
        x = self.center[0] - self.size // 2
        y = self.center[1] - self.size // 2
        self.win.geometry("%dx%d+%d+%d" % (self.size, self.size, x, y))
        self.win.deiconify()
        self.win.lift()
        self.win.attributes("-topmost", True)
        self._apply_styles()
        self.visible = True
        self.redraw()
        try:
            self.win.update_idletasks()
        except Exception:
            pass

    def hide(self):
        self.visible = False
        try:
            self.win.withdraw()
        except Exception:
            pass

    def destroy(self):
        try:
            self.win.destroy()
        except Exception:
            pass

    def slices(self):
        if not self.pages:
            return []
        return self.pages[self.page % len(self.pages)]

    def set_aim(self, x, y):
        """Show the virtual aim marker at a screen position (None hides it)."""
        if x is None or y is None:
            self.aim = None
        else:
            self.aim = (float(x), float(y))
        self._draw_aim()

    def _draw_aim(self):
        cv = self.cv
        try:
            cv.delete("aim")
        except Exception:
            return
        if not self.visible or self.aim is None:
            return
        S = self.size
        sc = S / 520.0
        left = self.center[0] - S / 2.0
        top = self.center[1] - S / 2.0
        ax, ay = self.aim[0] - left, self.aim[1] - top
        if ax < -20 or ay < -20 or ax > S + 20 or ay > S + 20:
            return
        r = 7.0 * sc
        w = max(2, int(round(2 * sc)))
        cv.create_oval(ax - r - w, ay - r - w, ax + r + w, ay + r + w,
                       outline="#000000", width=w, tags="aim")
        cv.create_oval(ax - r, ay - r, ax + r, ay + r,
                       outline="#ffffff", width=w, tags="aim")
        rr = 2.2 * sc
        cv.create_oval(ax - rr, ay - rr, ax + rr, ay + rr,
                       fill="#ffffff", outline="", tags="aim")

    def item_at(self, x_root, y_root):
        """Return the flat cell index under a screen point (ring-cut aware)."""
        items = self.slices()
        if not items:
            return None
        secs = wheel_render.layout(items)
        if not secs:
            return None
        sc = self.size / 520.0
        cx, cy = self.center
        dx, dy = x_root - cx, y_root - cy
        dist = math.hypot(dx, dy)
        if dist < 34.0 * sc:
            return None
        deg = (math.degrees(math.atan2(dy, dx)) + 90.0) % 360.0
        si = min(len(secs) - 1, int(deg / (360.0 / len(secs))))
        sec = secs[si]
        bands = max(1, int(sec.get("bands") or 1))
        band = 0
        hub, R = 78.0 * sc, 232.0 * sc
        if bands > 1 and dist > hub:
            frac = (dist - hub) / max(1.0, R - hub)
            band = max(0, min(bands - 1, int(frac * bands)))
        return sec["cells"].get(band)

    def set_hover(self, idx):
        if idx != self.hover:
            self.hover = idx
            self.progress = 0.0
            self.redraw()

    def set_page(self, p):
        self.page = p % max(1, len(self.pages))
        self.hover = None
        self.progress = 0.0
        self.redraw()

    def set_progress(self, frac):
        frac = 0.0 if frac is None else max(0.0, min(1.0, float(frac)))
        if abs(frac - self.progress) < 0.02 and frac not in (0.0, 1.0):
            return
        self.progress = frac
        self._draw_progress()

    def _draw_progress(self):
        cv = self.cv
        cv.delete("prog")
        if self.progress <= 0.0 or self.hover is None:
            return
        sc = self.size / 520.0
        cx = cy = self.size / 2.0
        cv.create_arc(cx - 73 * sc, cy - 73 * sc, cx + 73 * sc, cy + 73 * sc, start=90,
                      extent=-360.0 * self.progress, style="arc",
                      outline="#ffffff", width=max(3, int(round(5 * sc))), tags="prog")
        cv.create_text(cx, cy + 44 * sc, text="选中中 %d%%" % round(self.progress * 100),
                       fill="#ffe08a", font=("Microsoft YaHei UI", max(7, int(round(7 * sc)))),
                       tags="prog")

    def redraw(self):
        cv = self.cv
        cv.delete("all")
        if self._draw_pil():
            self._draw_progress()
            self._draw_aim()
            return
        # ---- Pillow-less fallback (legacy Canvas drawing, no ring cuts) ----
        S = self.size
        sc = S / 520.0
        cx = cy = S / 2.0
        R, r = 232.0 * sc, 78.0 * sc
        outer = 250.0 * sc
        st = self.style
        base_col = st.get("base_color") or "#1f1f2b"
        hi_col = st.get("highlight_color") or "#7b61ff"
        txt_col = st.get("text_color") or "#eef0f6"
        alt_col = wheel_model.blend_color(base_col, hi_col, 0.09)
        empty_col = wheel_model.blend_color(base_col, "#000000", 0.28)
        center_col = wheel_model.blend_color(base_col, "#000000", 0.50)
        ring_col = wheel_model.blend_color(base_col, "#ffffff", 0.22)
        outline_col = wheel_model.blend_color(base_col, "#ffffff", 0.30)
        muted_col = wheel_model.blend_color(txt_col, base_col, 0.45)
        items = self.slices()
        n = len(items)
        cv.create_oval(cx - outer, cy - outer, cx + outer, cy + outer,
                       fill=base_col, outline=ring_col, width=max(1, int(round(2 * sc))))
        if n == 0:
            cv.create_text(cx, cy, text="没有可发送的声音", fill=txt_col,
                           font=("Microsoft YaHei UI", max(8, int(round(11 * sc))), "bold"))
            return
        step = 360.0 / n
        for i, it in enumerate(items):
            a0 = math.radians(-90.0 + i * step)
            a1 = math.radians(-90.0 + (i + 1) * step)
            pts = []
            for k in range(9):
                a = a0 + (a1 - a0) * k / 8.0
                pts += [cx + R * math.cos(a), cy + R * math.sin(a)]
            for k in range(9):
                a = a1 + (a0 - a1) * k / 8.0
                pts += [cx + r * math.cos(a), cy + r * math.sin(a)]
            hovered = (i == self.hover)
            kind = it.get("kind")
            if hovered:
                base = hi_col
            elif kind == "empty":
                base = empty_col
            else:
                base = base_col if i % 2 == 0 else alt_col
            outline = "#ffffff" if hovered else outline_col
            cv.create_polygon(pts, fill=base, outline=outline,
                              width=max(1, int(round(1.5 * sc))))
            mid = (a0 + a1) / 2.0
            tx = cx + (R + r) / 2.0 * math.cos(mid)
            ty = cy + (R + r) / 2.0 * math.sin(mid)
            label = it.get("label") or ""
            short = label if len(label) <= 9 else label[:8] + "…"
            if kind == "clip":
                num_text = "♪ %d" % (i + 1)
            elif kind == "media":
                num_text = "▶ %d" % (i + 1)
            elif kind == "more":
                num_text = "▸"
            elif kind == "empty":
                num_text = "·"
            else:
                num_text = str(i + 1)
            fg_num = "#ffffff" if hovered else (muted_col if kind == "empty" else hi_col)
            fg_txt = "#ffffff" if hovered else (muted_col if kind == "empty" else txt_col)
            cv.create_text(tx, ty - 11 * sc, text=num_text, fill=fg_num,
                           font=("Microsoft YaHei UI", max(7, int(round(9 * sc))), "bold"))
            cv.create_text(tx, ty + 9 * sc, text=short, fill=fg_txt, width=max(64, 128 * sc),
                           font=("Microsoft YaHei UI", max(7, int(round(9 * sc))),
                                 "bold" if hovered else "normal"))
        # 中心
        hov = items[self.hover] if (self.hover is not None and self.hover < n) else None
        cc = 66.0 * sc
        cv.create_oval(cx - cc, cy - cc, cx + cc, cy + cc, fill=center_col,
                       outline=(hi_col if hov is not None else outline_col),
                       width=max(1, int(round(2 * sc))))
        if hov is not None and hov.get("kind") not in ("empty", "none"):
            k = hov.get("kind")
            sub = {"clip": "语音包", "media": "转播给队友", "more": "下一页"}.get(k, "")
            cv.create_text(cx, cy - 10 * sc, text=(hov.get("label") or "")[:9], fill="#ffffff",
                           font=("Microsoft YaHei UI", max(8, int(round(10 * sc))), "bold"),
                           width=max(74, 116 * sc))
            cv.create_text(cx, cy + 13 * sc, text=sub, fill=muted_col,
                           font=("Microsoft YaHei UI", max(6, int(round(8 * sc)))))
        else:
            cv.create_text(cx, cy - 10 * sc,
                           text=("转盘选择" if self.picker else (self.title or "神人讯音")), fill=txt_col,
                           font=("Microsoft YaHei UI", max(8, int(round(10 * sc))), "bold"))
            cv.create_text(cx, cy + 12 * sc,
                           text=("悬停或按数字键选择" if self.picker else
                                 ("实际大小预览 · %d px" % int(self.size) if self.preview else
                                  "移动鼠标 · 按住 %s" % self.hint)),
                           fill=muted_col, font=("Microsoft YaHei UI", max(6, int(round(7 * sc)))))
        if len(self.pages) > 1:
            cv.create_text(cx, cy - 245 * sc, text="第 %d / %d 页" % (self.page + 1, len(self.pages)),
                           fill=muted_col, font=("Microsoft YaHei UI", max(6, int(round(8 * sc)))))
        cv.create_text(cx, cy + 245 * sc,
                       text="悬停 %.1f 秒选中（移开即取消）· 或按数字键 1-%d" % (self.dwell_ms / 1000.0, n),
                       fill=muted_col, font=("Microsoft YaHei UI", max(6, int(round(8 * sc)))))
        self._draw_progress()
        self._draw_aim()

    def _draw_pil(self):
        """Anti-aliased rendering through Pillow (used when available)."""
        if not wheel_render.available() or _PILImageTk is None:
            return False
        try:
            items = self.slices()
            n = len(items)
            hov = items[self.hover] if (self.hover is not None and 0 <= self.hover < n) else None
            if self.picker:
                title = "转盘选择"
                sub = ((hov.get("label") or "") if hov is not None
                       else "悬停或按数字键选择")
            elif self.preview:
                title = self.title or "神人讯音"
                sub = "实际大小预览 · %d px" % int(self.size)
            else:
                title = self.title or "神人讯音"
                if hov is not None and hov.get("kind") not in ("empty", "none"):
                    sub = "指向：" + (hov.get("label") or "")
                else:
                    sub = "按住 %s 打开" % (self.hint or "")
            top = ("第 %d / %d 页" % (self.page + 1, len(self.pages))
                   if len(self.pages) > 1 else "")
            if self.preview:
                footer = "松开滑块后自动隐藏"
            else:
                footer = ("悬停 %.1f 秒选中（移开即取消）· 数字键 1-%d"
                          % (self.dwell_ms / 1000.0, n)) if n else ""
            img = wheel_render.render_wheel(
                items, self.style, self.size, selected=self.hover, title=title,
                subtitle=sub, top_label=top, footer=footer, alpha=1.0)
            if img is None:
                return False
            rgb = wheel_render.on_color(img, self.CHROMA)
            self._photo = _PILImageTk.PhotoImage(rgb)
            self.cv.create_image(0, 0, anchor="nw", image=self._photo)
            return True
        except Exception:
            _log("转盘渲染异常: " + traceback.format_exc())
            return False


class SourceDockOverlay:
    """转盘上方的独立音源栏：中间是物理麦，两侧是当前在发声的程序。

    与转盘一样是置顶、无焦点、鼠标穿透的 Toplevel；由主窗口根据瞄准点
    的位置决定高亮哪一格。音频源不再占用转盘扇区。
    """

    CHROMA = "#010203"

    def __init__(self, master):
        self.win = tk.Toplevel(master)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        try:
            self.win.attributes("-transparentcolor", self.CHROMA)
        except Exception:
            pass
        try:
            self.win.attributes("-alpha", 0.95)
        except Exception:
            pass
        self.cv = tk.Canvas(self.win, width=120, height=60, bg=self.CHROMA,
                            highlightthickness=0, bd=0)
        self.cv.pack()
        self.win.update_idletasks()
        self._apply_styles()
        self.items = []
        self.style = dict(wheel_model.DEFAULT_STYLE)
        self.hover = None
        self.visible = False
        self.bounds = (0, 0, 0, 0)
        self._photo = None

    def _apply_styles(self):
        if os.name != "nt":
            return
        try:
            u = ctypes.WinDLL("user32", use_last_error=True)
            try:
                u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
                u.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
                u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
                u.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            except Exception:
                pass
            hwnd = u.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            cur = u.GetWindowLongPtrW(hwnd, -20)
            u.SetWindowLongPtrW(hwnd, -20,
                                cur | 0x08000000 | 0x00000080 | 0x00000020 | 0x00080000)
        except Exception:
            pass

    def show(self, items, style, wheel_center, wheel_radius, gap=16):
        self.items = list(items or [])
        self.hover = None
        self.style = dict(wheel_model.DEFAULT_STYLE)
        if isinstance(style, dict):
            self.style.update(style)
        n = max(1, len(self.items))
        w, h = wheel_render.dock_metrics(n)[:2]
        try:
            sw = self.win.winfo_screenwidth()
            sh = self.win.winfo_screenheight()
        except Exception:
            sw, sh = 1920, 1080
        cx, cy = wheel_center
        x = int(round(cx - w / 2.0))
        x = max(8, min(x, max(8, sw - w - 8)))
        y = int(round(cy - wheel_radius - gap - h))
        y = max(8, y)
        self.bounds = (x, y, x + w, y + h)
        self.cv.configure(width=w, height=h)
        self.win.geometry("%dx%d+%d+%d" % (w, h, x, y))
        try:
            self.win.attributes("-alpha", float(self.style.get("opacity", 0.95)))
        except Exception:
            pass
        self.win.deiconify()
        self.win.lift()
        self.win.attributes("-topmost", True)
        self._apply_styles()
        self.visible = True
        self.redraw()

    def hide(self):
        self.visible = False
        try:
            self.win.withdraw()
        except Exception:
            pass

    def destroy(self):
        try:
            self.win.destroy()
        except Exception:
            pass

    def item_at(self, x_root, y_root):
        if not self.visible or not self.items:
            return None
        x0, y0, x1, y1 = self.bounds
        if not (x0 <= x_root <= x1 and y0 <= y_root <= y1):
            return None
        for i, (bx, by, bw, bh) in enumerate(wheel_render.dock_boxes(len(self.items))):
            if self.items[i] is None:
                continue
            if x0 + bx <= x_root <= x0 + bx + bw and y0 + by <= y_root <= y0 + by + bh:
                return i
        return None

    def set_hover(self, idx):
        if idx != self.hover:
            self.hover = idx
            self.redraw()

    def redraw(self):
        if not self.visible:
            return
        cv = self.cv
        cv.delete("all")
        img = wheel_render.render_source_dock(self.items, self.style, hover=self.hover)
        if img is not None and _PILImageTk is not None:
            try:
                rgb = wheel_render.on_color(img, self.CHROMA)
                self._photo = _PILImageTk.PhotoImage(rgb)
                cv.create_image(0, 0, anchor="nw", image=self._photo)
                return
            except Exception:
                _log("音源栏渲染异常: " + traceback.format_exc())
        for i, (bx, by, bw, bh) in enumerate(wheel_render.dock_boxes(len(self.items))):
            it = self.items[i] if i < len(self.items) else {}
            fill = self.style.get("highlight_color", "#7b61ff") if i == self.hover \
                else self.style.get("base_color", "#1f1f2b")
            cv.create_rectangle(bx, by, bx + bw, by + bh, fill=fill,
                                outline="#ffffff" if i == self.hover else "#5a5a6a")
            cv.create_text(bx + bw / 2.0, by + bh / 2.0 - 6, text=it.get("label") or "程序",
                           fill="#ffffff", font=("Microsoft YaHei UI", 9, "bold"),
                           width=bw - 10)
            cv.create_text(bx + bw / 2.0, by + bh / 2.0 + 14,
                           text=("中心音源" if it.get("kind") == "mic" else "程序音源"),
                           fill="#c9c9d6", font=("Microsoft YaHei UI", 7))


# ────────────────────────── 音效库 / 配置 ──────────────────────────
# ────────────────────────── 快捷键录制对话框 ──────────────────────────
class HotkeyCaptureDialog(tk.Toplevel):
    def __init__(self, parent, current, on_done, on_cancel, height=130):
        super().__init__(parent, bg=CARD)
        self.title("录制快捷键")
        self.resizable(False, False)
        self._on_done = on_done
        self._on_cancel = on_cancel
        self._held = set()
        self._done = False
        self._prev_mouse = _pressed_mouse_buttons()
        self._poll_job = None
        self._grab_job = None
        w = 440
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - w) // 2)
        y = parent.winfo_rooty() + 90
        self.geometry("%dx%d+%d+%d" % (w, height, x, y))
        self.configure(highlightthickness=1, highlightbackground=ON)
        self.lbl = tk.Label(self, text="请按下想要的快捷键…", bg=CARD, fg=TEXT,
                            font=("Microsoft YaHei UI", 11, "bold"))
        self.lbl.pack(pady=(14, 2))
        self.sub = tk.Label(self, text="例如 F8、Ctrl+Alt+1、Num 1，也可以直接按鼠标侧键 / 中键；Esc 取消",
                            bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 8),
                            wraplength=400, justify="center")
        self.sub.pack(padx=14)
        self.combo_lbl = tk.Label(self, text="", bg=CARD, fg=OK_C,
                                  font=("Microsoft YaHei UI", 13, "bold"))
        self.combo_lbl.pack(pady=(6, 8))
        self.protocol("WM_DELETE_WINDOW", self._cancel)
        self.bind("<KeyPress>", self._on_press)
        self.bind("<KeyRelease>", self._on_release)
        self._grab_job = self.after(30, self._grab)
        self._schedule_poll(20)

    def _grab(self):
        self._grab_job = None
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except Exception:
            pass

    def destroy(self):
        for attr in ("_poll_job", "_grab_job"):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
                setattr(self, attr, None)
        super().destroy()

    def _preview(self):
        self.combo_lbl.configure(text=pretty_hotkey("+".join(list(self._held) + ["x"]))[:-1].rstrip("+"))

    def _on_press(self, event):
        ks = event.keysym
        if ks == "Escape":
            self._cancel()
            return "break"
        mod = _MOD_KEYSYM.get(ks)
        if mod:
            self._held.add(mod)
            txt = pretty_hotkey("+".join(list(self._held) + ["x"]))
            self.combo_lbl.configure(text=txt[:-1].rstrip("+") + "+…")
            return "break"
        key = keysym_to_key(ks)
        if key:
            combo = normalize_hotkey(list(self._held) + [key])
            if combo:
                self._finish(combo)
        return "break"

    def _on_release(self, event):
        mod = _MOD_KEYSYM.get(event.keysym)
        if mod:
            self._held.discard(mod)
        return "break"

    def _schedule_poll(self, ms):
        job = getattr(self, "_poll_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass
        self._poll_job = self.after(ms, self._poll_mouse)

    def _poll_mouse(self):
        """鼠标侧键/中键不走 Tk 的按键事件，这里用系统状态全局轮询（按下沿触发）。"""
        job = self._poll_job
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass
        self._poll_job = None
        if self._done:
            return
        try:
            cur = _pressed_mouse_buttons()
            new = cur - self._prev_mouse
            self._prev_mouse = cur
            if new:
                name = None
                for cand in ("mouse4", "mouse5", "mouse3", "wheelup", "wheeldown",
                             "wheelleft", "wheelright"):
                    if cand in new:
                        name = cand
                        break
                if name:
                    combo = normalize_hotkey(list(self._held) + [name])
                    if combo:
                        self._finish(combo)
                        return
            self._schedule_poll(15)
        except Exception:
            if not self._done:
                self._schedule_poll(40)

    def _finish(self, combo):
        if self._done:
            return
        self._done = True
        try:
            self.grab_release()
        except Exception:
            pass
        cb = self._on_done
        self.destroy()
        cb(combo)

    def _cancel(self):
        if self._done:
            return
        self._done = True
        try:
            self.grab_release()
        except Exception:
            pass
        cb = self._on_cancel
        self.destroy()
        cb()


# ────────────────────────── 主窗口 ──────────────────────────
LIBRARY_SORT_OPTIONS = (
    ("default", "默认顺序（导入顺序）", "默认"),
    ("name_asc", "名称 A→Z", "名称 ↑"),
    ("name_desc", "名称 Z→A", "名称 ↓"),
    ("recent", "最近播放", "最近播放"),
    ("newest", "最近添加", "最近添加"),
)


class SoundBoardWindow(WheelEditorMixin):
    def __init__(self, master=None, on_close=None, player=None, on_open_routing=None):
        self._standalone = master is None
        self._on_open_routing = on_open_routing
        if master is None:
            self.root = tk.Tk()
            self.win = self.root
        else:
            self.root = master.winfo_toplevel()
            self.win = tk.Toplevel(master)
        self._on_close = on_close
        self.lib = SoundLibrary(CONFIG_FILE, LIB_DIR, base_dir=BASE_DIR, log=_log)
        self._library_search = ""
        self._library_filter_mode = "all"
        self._library_search_job = None
        self._library_sort = self.lib.state.get("library_sort") or "default"
        if self._library_sort not in [k for k, _l, _s in LIBRARY_SORT_OPTIONS]:
            self._library_sort = "default"
        self._select_mode = False
        self._selected_ids = set()
        self._library_scroll_ts = 0.0
        self._wheel_lib_scroll_ts = 0.0
        self._apply_theme(self.lib.state.get("theme", "midnight"))
        self.player = player if player is not None else AudioPlayer()
        self._owns_player = player is None
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="decode")
        self._pcm = {}
        self._futures = {}
        self._pcm_lock = threading.Lock()
        self._decode_errors = {}
        self._msg_q = queue.Queue()
        self._ui_q = queue.Queue()
        self._tiles = {}
        self._playing = None
        self._closing = False
        self._sounds_by_id = {}
        self._devices = []
        self._device_by_name = {}
        self._input_devices = []
        self._input_by_name = {}
        self._vm_pair = None
        self.mic_pass = None
        self._last_vm_flag = 0.0
        self._hotkey_errors = []
        self._u32 = _win_u32()
        self.raw_mouse = None
        try:
            self.raw_mouse = RawMouse(self.win, log=_log)
            _set_raw_mouse(self.raw_mouse)
        except Exception:
            self.raw_mouse = None
        self.overlay = None
        self.dock = None
        self._wheel_dock_items = []
        self._dock_hover = None
        self._wheel_hover_key = None
        self.wheel_open = False
        self._wheel_consumed = False
        self._ptt_prev_down = False
        self._wheel_prev_down = False
        self._voice_prev_down = False
        self._wheel_hover = None
        self._wheel_dwell_start = 0.0
        self._wheel_open_time = 0.0
        self._wheel_arm_delay = 0.35      # 打开后先等 0.35 秒，防止没看清就选中
        self._wheel_prev_num = {}
        self._wheel_clip_sid = None
        self._preselected = None
        self._last_clip_sid = None
        self._glow_job = None
        self._glow_phase = 0.0
        self._preview_sid = None
        self._preview_t0 = 0.0
        self._preview_dur = 0.0
        self._preview_gain = 0.0
        self._replay_requested = False
        self._clear_preselect_requested = False
        self._media_state = None
        self.media_monitor = None
        self._last_media_flag = 0.0
        self._preset_picker_open = False
        self._wheel_switch_requested = False
        self._pending_tab = None
        self.ui_root = None

        win = self.win
        win.title("神人讯音")
        win.configure(bg=BG)
        win.minsize(1080, 780)
        apply_window_icon(win)
        geo = self.lib.state.get("geometry") or ""
        if geo and m_re_geom(geo):
            win.geometry(geo)
        else:
            sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
            w, h = 1200, 880
            win.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 2 - 10)))
        win.protocol("WM_DELETE_WINDOW", self.close)

        self.watcher = HotkeyWatcher()
        self.watcher.start()

        st = self.lib.get()
        self._volume = st["volume"]
        self._monitor_volume = st.get("monitor_volume", self._volume)
        self._preview_volume = st.get("preview_volume", self._volume)
        self.ptt_key = normalize_hotkey(st.get("ptt_key") or "") or "k"
        self.wheel_open_key = normalize_hotkey(st.get("wheel_open_key") or "")
        self.wheel_pick_mode = (st.get("wheel_pick_mode")
                                if st.get("wheel_pick_mode") in ("dwell", "release", "keyboard")
                                else "dwell")
        self._scroll_hub = ScrollHub(self.win) if ScrollHub is not None else None
        self._build()
        self._refresh_devices(initial=True)
        self._rebuild_grid()
        self._register_hotkeys()
        self._preload_all()
        self._apply_audio_config()
        self._update_vm_hint()
        try:
            self._glow_job = self.win.after(120, self._glow_tick)
        except Exception:
            self._glow_job = None
        if (getattr(sys, "frozen", False) and not self._vm_pair
                and not self.lib.state.get("sounds")
                and not self.lib.state.get("vbc_prompted")):
            try:
                with self.lib._lock:
                    self.lib.state["vbc_prompted"] = True
                    self.lib.save()
                self.win.after(700, self._install_virtual_audio)
            except Exception:
                pass
        # 只有用户显式勾选了「虚拟麦克风」才在启动时接管默认录音设备。
        # 开转盘、按语音键都不会自动把系统默认麦克风切走。
        if self.vm_on.get():
            self._enable_virtual_mic(initial=True)
        self._update_pre_label()
        self.win.after(20, self._ptt_tick)
        self._poll()

    def _apply_theme(self, name):
        """Apply a palette to this module and to the sub-modules that draw UI."""
        global BG, CARD, CARD2, LINE, ON, ON_TX, ON_DIM, OFF, OFF_TX, TEXT, MUTED, SUB
        global OK_C, WARN_C, ERR_C, HOVER, ON_HOVER, ACCENT_SOFT, DANGER_BG, DANGER_FG
        global DANGER_HOVER, PLAY_BG
        p = themes.get(name)
        BG = p["bg"]; CARD = p["card"]; CARD2 = p["card2"]; LINE = p["line"]
        ON = p["on"]; ON_TX = p["on_tx"]; ON_DIM = p["on_dim"]; OFF = p["off"]; OFF_TX = p["off_tx"]
        TEXT = p["text"]; MUTED = p["muted"]; SUB = p["sub"]
        OK_C = p["ok"]; WARN_C = p["warn"]; ERR_C = p["err"]
        HOVER = p["hover"]; ON_HOVER = p["on_hover"]; ACCENT_SOFT = p["accent_soft"]
        DANGER_BG = p["danger_bg"]; DANGER_FG = p["danger_fg"]; DANGER_HOVER = p["danger_hover"]
        PLAY_BG = p["play_bg"]
        if apply_scrollbar_style is not None:
            try:
                apply_scrollbar_style(p)
            except Exception:
                pass
        for modname in ("wheel_editor", "audio_trim", "virtual_audio"):
            try:
                mod = importlib.import_module(modname)
                fn = getattr(mod, "apply_theme", None)
                if fn is not None:
                    fn(p)
            except Exception:
                pass
        return p

    def _open_routing_clicked(self):
        try:
            if self._on_open_routing is not None:
                self._on_open_routing()
        except Exception:
            pass

    # ---------- 界面 ----------
    def _build(self):
        st = self.lib.get()
        _palette = themes.get(st.get("theme", "midnight"))
        apply_window_icon(self.win)
        try:
            job = getattr(self, "_library_search_job", None)
            if job is not None:
                self.win.after_cancel(job)
                self._library_search_job = None
        except Exception:
            self._library_search_job = None
        try:
            if self._scroll_hub is not None:
                self._scroll_hub.clear()
        except Exception:
            pass
        self.ui_root = tk.Frame(self.win, bg=BG)
        self.ui_root.pack(fill="both", expand=True)

        # ---------- 左侧导航 ----------
        side = tk.Frame(self.ui_root, bg=CARD, width=208)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        self.sidebar = side

        brand_box = tk.Frame(side, bg=CARD)
        brand_box.pack(fill="x", padx=18, pady=(26, 28))
        brand = load_icon("app_64.png", 46)
        if brand is not None:
            tk.Label(brand_box, image=brand, bg=CARD).pack(side="left", padx=(0, 10))
        tb = tk.Frame(brand_box, bg=CARD)
        tb.pack(side="left")
        tk.Label(tb, text="神人讯音", bg=CARD, fg=TEXT,
                 font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w")
        tk.Label(tb, text="VOICE STUPID", bg=CARD, fg=MUTED,
                 font=("Segoe UI", 7)).pack(anchor="w", pady=(2, 0))

        self._tab_btns = {}
        self.tab_library_btn = self._side_nav("library", "music", "语音包库存")
        self.tab_wheel_btn = self._side_nav("wheel", "wheel", "转盘编辑")

        self.side_wave = LiveWave(
            side, _palette, width=208, height=260,
            active_fn=lambda: bool(getattr(self, "_playing", None)),
            wave_fn=self._wave_scope)
        self.side_wave.pack(fill="both", expand=True)

        # 使用引导入口（随时可重看）
        if RoundedButton is not None:
            self.help_btn = RoundedButton(side, text="使用引导", command=lambda: self._show_intro(force=True),
                                          bg=CARD, fg=SUB, hover=CARD2, padx=14, height=38,
                                          radius=14, font=("Microsoft YaHei UI", 9), anchor="w")
        else:
            self.help_btn = tk.Button(side, text="使用引导", command=lambda: self._show_intro(force=True),
                                      bg=CARD, fg=SUB, activebackground=CARD2, activeforeground=TEXT,
                                      relief="flat", bd=0, padx=14, pady=8,
                                      font=("Microsoft YaHei UI", 9), cursor="hand2",
                                      highlightthickness=0, takefocus=0, anchor="w")
        self.help_btn.pack(fill="x", padx=10, pady=(0, 8))

        # 主题入口收起为一个衣服图标；点开后才显示配色预设
        if RoundedButton is not None:
            self.theme_btn = RoundedButton(side, text="", image=load_icon("shirt.png", 18),
                                           command=self._open_theme_menu, bg=CARD, fg=SUB,
                                           hover=CARD2, padx=12, height=42, radius=14)
        else:
            self.theme_btn = tk.Button(side, image=load_icon("shirt.png", 18),
                                       command=self._open_theme_menu, bg=CARD,
                                       activebackground=CARD2, relief="flat", bd=0,
                                       cursor="hand2", highlightthickness=0, takefocus=0,
                                       padx=10, pady=10)
        self.theme_btn.pack(anchor="w", padx=14, pady=(0, 18))

        # ---------- 右侧主区 ----------
        main = tk.Frame(self.ui_root, bg=BG)
        main.pack(side="left", fill="both", expand=True)
        head = tk.Frame(main, bg=BG)
        head.pack(fill="x", padx=28, pady=(22, 0))
        tbox = tk.Frame(head, bg=BG)
        tbox.pack(side="left")
        self.page_title = tk.Label(tbox, text="语音包库存", bg=BG, fg=TEXT,
                                   font=("Microsoft YaHei UI", 22, "bold"))
        self.page_title.pack(anchor="w")
        self.page_sub = tk.Label(tbox, text="管理音效与输出设备", bg=BG, fg=MUTED,
                                 font=("Microsoft YaHei UI", 9))
        self.page_sub.pack(anchor="w", pady=(3, 0))
        tk.Frame(tbox, bg=ON, height=3, width=44).pack(anchor="w", pady=(12, 0))
        self.head_state = tk.Label(head, text="", bg=CARD2, fg=MUTED,
                                   font=("Microsoft YaHei UI", 8), padx=12, pady=6)
        self.head_state.pack(side="right", pady=(4, 0))

        # 状态条固定底部
        if RoundedCard is not None:
            stf = RoundedCard(main, bg=BG, fill=CARD, border=LINE, radius=18)
            stf.pack(side="bottom", fill="x", padx=28, pady=(10, 16))
            host = stf.body
        else:
            stf = tk.Frame(main, bg=CARD, highlightthickness=1, highlightbackground=LINE)
            stf.pack(side="bottom", fill="x", padx=28, pady=(10, 16))
            host = stf
        # 底部播放栏左侧的停止键：不用再把鼠标移到上方工具栏的停止按钮。
        self.stop_bar_btn = self._btn(host, "停止", self._stop_play, danger=True,
                                      icon="stop", padx=10)
        self.stop_bar_btn.pack(side="left", padx=(10, 8), pady=(3, 3))
        self.status = tk.Label(host, text="就绪", bg=CARD, fg=MUTED, anchor="w", justify="left",
                               font=("Microsoft YaHei UI", 9), wraplength=820)
        self.status.pack(side="left", fill="x", expand=True, padx=(0, 12), pady=10)
        # 底部播放栏：显示当前播放进度，可点击/拖动跳转
        self.playbar_box = tk.Frame(host, bg=CARD)
        self.playbar_box.pack(side="right", padx=(6, 12), pady=8)
        self.playbar_canvas = tk.Canvas(self.playbar_box, width=220, height=20, bg=CARD,
                                        highlightthickness=0, bd=0, cursor="hand2")
        self.playbar_canvas.pack(side="left")
        self.playbar_time = tk.Label(self.playbar_box, text="0:00 / 0:00", bg=CARD, fg=MUTED,
                                     font=("Microsoft YaHei UI", 8), width=12, anchor="e")
        self.playbar_time.pack(side="left", padx=(8, 0))
        self.playbar_canvas.bind("<ButtonPress-1>", self._on_playbar_press)
        self.playbar_canvas.bind("<B1-Motion>", self._on_playbar_motion)
        self.playbar_canvas.bind("<ButtonRelease-1>", self._on_playbar_release)
        self.playbar_canvas.bind("<Configure>", lambda e: self._draw_playbar())
        self._playbar_scrubbing = False
        self._playbar_shown = (0, 0)
        try:
            self._draw_playbar()
        except Exception:
            pass

        # 内容区
        self.tab_body = tk.Frame(main, bg=BG)
        self.tab_body.pack(fill="both", expand=True, padx=28, pady=(16, 0))
        self.library_tab = tk.Frame(self.tab_body, bg=BG)
        self.wheel_tab = tk.Frame(self.tab_body, bg=BG)
        self._build_library_tab(self.library_tab, st)
        self._build_wheel_tab(self.wheel_tab)
        self._current_tab = ""
        initial = getattr(self, "_pending_tab", None) or "library"
        self._pending_tab = None
        self._show_tab(initial)

    def _side_nav(self, name, icon, text):
        img = load_icon(icon + ".png", 16)
        if RoundedButton is not None:
            b = RoundedButton(self.sidebar, text=text, image=img,
                              command=lambda: self._show_tab(name),
                              bg=CARD, fg=SUB, hover=CARD2, padx=14, height=42, radius=14,
                              font=("Microsoft YaHei UI", 10), anchor="w")
        else:
            b = tk.Button(self.sidebar, text="   " + text, image=img, compound="left", anchor="w",
                          command=lambda: self._show_tab(name),
                          bg=CARD, fg=SUB, relief="flat", bd=0, padx=14, pady=9,
                          font=("Microsoft YaHei UI", 10), cursor="hand2",
                          activebackground=CARD2, activeforeground=TEXT,
                          highlightthickness=0, takefocus=0)
            b.bind("<Enter>", lambda e, n=name: self._tab_hover(n, True))
            b.bind("<Leave>", lambda e, n=name: self._tab_hover(n, False))
        b.pack(fill="x", padx=10, pady=3)
        self._tab_btns[name] = b
        return b

    def _tab_hover(self, name, inside):
        try:
            if name == self._current_tab:
                return
            b = self._tab_btns.get(name)
            if b is not None:
                b.configure(bg=(CARD2 if inside else CARD), fg=(TEXT if inside else SUB))
        except Exception:
            pass

    def _show_tab(self, name):
        if name not in ("library", "wheel") or not hasattr(self, "tab_body"):
            return
        try:
            self._hide_size_preview()
        except Exception:
            pass
        self._current_tab = name
        for n, b in getattr(self, "_tab_btns", {}).items():
            active = (n == name)
            try:
                b.configure(bg=(ON_DIM if active else CARD),
                            fg=(TEXT if active else SUB),
                            hover=(ON_DIM if active else CARD2),
                            activebackground=(ON_DIM if active else CARD2),
                            activeforeground=TEXT)
            except Exception:
                pass
        try:
            self.library_tab.pack_forget()
            self.wheel_tab.pack_forget()
        except Exception:
            pass
        if name == "library":
            self.library_tab.pack(fill="both", expand=True)
            self.page_title.configure(text="语音包库存")
            self.page_sub.configure(text="管理音效、设备输出与虚拟麦克风")
        else:
            self.wheel_tab.pack(fill="both", expand=True)
            self.page_title.configure(text="转盘编辑")
            self.page_sub.configure(text="多套预设 · 外观与排布")
            self._refresh_wheel_editor()
            self._we_hide_ghost()

    # ---------- 悬停功能提示 ----------
    _TOOLTIPS = {
        "语音包库存": "管理语音包：点卡片播放，双击卡片改名，右上角垃圾桶删除，铅笔编辑快捷键、音量与剪辑。",
        "转盘编辑": "编辑按住语音键打开的转盘：放语音包、环切、调大小与颜色。",
        "使用引导": "重新打开新用户使用引导，随时可看。",
        "添加音频": "导入 mp3 / wav / flac / ogg 等音频文件到语音包库存。",
        "导入文件夹": "把文件夹里所有支持的音频批量导入语音包库存。",
        "停止": "立即停止正在播放的音效 / 媒体转播（带淡出）。",
        "停止键": "录制 / 修改全局停止快捷键；任意时刻按下都能停止播放。",
        "语音键": "按住这个键会打开转盘；在「转盘编辑」里可修改。",
        "语音包快捷键": "各语音包自己的全局快捷键总开关；用转盘为主时关掉可避免误触。",
        "本地监听": "把音效同时播放到你的耳机或扬声器，不影响队友听到的内容。",
        "送队友": "把音效送到虚拟声卡，让游戏或语音软件里的队友听到。",
        "虚拟麦克风": "开启后把物理麦 + 音效混成虚拟麦克风，并持续接管系统默认录音。",
        "输出音量": "送给队友 / 虚拟声卡的音效音量，不影响本地监听。",
        "监听音量": "本地耳机里听到的音效和媒体回传音量，不影响队友。",
        "试听音量": "编辑语音包或裁剪音频时试听的音量，不影响正常播放。",
        "声音输出": "决定声音送到哪里，并集中管理输出、监听、试听三路音量。",
        "语音包": "点击卡片播放；双击卡片可改名；右上角垃圾桶删除，铅笔可设置快捷键、单独音量、试听和剪辑。",
        "转盘列表": "管理多套转盘：开关决定是否出现在切换选择器里，点名字切换当前转盘。",
        "语音包库": "每个语音包是一张可拖动的卡片，拖到转盘格子上即可放置。",
        "按住语音键打开转盘": "勾选后，按住语音键会弹出转盘；松开或再按一次即关闭。",
        "预选模式": "先在转盘里选好，下一次按语音键才真正播放，减少误触。",
        "选中等待": "瞄准点停在格子上多久后自动选中；时间越短越快，越长越稳。",
        "停止淡出": "松手或停止时让声音淡出，避免突然截断的爆音。",
        "切换转盘": "设置一个热键，按下后弹出转盘选择器；再按一次可取消。",
        "重播上次": "按一下热键重播上一次播放的语音包；媒体转播不会重播。",
        "扇区数": "当前转盘的扇区数量，范围 4–9。",
        "大小（全部转盘同步）": "拖动滑块调整所有转盘和切换选择器的显示大小；拖动时屏幕会出现真实尺寸预览。",
        "透明度": "调整转盘底色、高亮和文字的整体透明程度；每套转盘独立。",
        "本格环切": "给选中的扇区切出同心层，最多 2 次，即一个扇区最多放 3 个音频。",
        "相对灵敏度": "全屏游戏锁住系统光标时，鼠标相对移动驱动白色瞄准点的速度。",
        "底色": "这套转盘的底色；只影响当前转盘，不会同步到其他转盘。",
        "高亮色": "这套转盘选中 / 悬停时的高亮颜色；只影响当前转盘。",
        "文字色": "这套转盘的文字颜色；只影响当前转盘。",
        "转盘外观": "外观与排布设置：大小全局同步；颜色、透明度按每套转盘独立。",
        "排布模式": "自动跟随语音包库存顺序，或手动把语音包拖到指定格子。",
        "自动（跟随库存）": "按库存顺序自动排布；新增语音包会排进转盘。",
        "手动排布": "手动把语音包拖进格子；拖动格子可交换位置。",
        "按库存顺序自动填充": "把库存语音包按顺序填入当前手动转盘。",
        "清空本盘": "清空当前转盘里的语音包；扇区数、环切和颜色保留。",
        "当前选中": "显示当前选中的格子；可以试听此格、清除此格或为它写备注。",
        "试听此格": "试听当前选中的格子；只走本地试听音量，不发送给队友。再次点击停止。",
        "停止试听": "停止当前试听。",
        "清除此格": "清除当前选中格子里的语音包。",
        "备注此格…": "给当前格子的语音包写备注；转盘上会优先显示备注。",
        "备注此格...": "给当前格子的语音包写备注；转盘上会优先显示备注。",
        "新建": "新建一套转盘预设。",
        "复制": "复制当前转盘及其配色、排布和环切设置。",
        "重命名": "修改当前转盘的名字。",
        "删除": "删除当前转盘预设（至少保留一套）。",
        "保存": "把当前转盘设置写回配置文件。",
        "导出转盘": "把当前转盘和它用到的音频打包成 .sxwheel，可发给别人导入；请只分享你有权传播的音频。",
        "导入转盘": "导入别人分享的转盘包，作为一套新转盘加入，不会覆盖现有转盘或语音包。",
    }

    def _tooltip_for_text(self, text):
        raw = str(text or "").strip()
        if not raw:
            return None
        first = raw.splitlines()[0].strip()
        base = first
        for sep in ("：", ":"):
            if sep in first:
                base = first.split(sep, 1)[0].strip()
                break
        for key in (first, base, first.rstrip("…")):
            if key in self._TOOLTIPS:
                return self._TOOLTIPS[key]
        return None

    def _widget_display_text(self, widget):
        t = getattr(widget, "_text", None)
        if isinstance(t, str) and t.strip():
            return t
        try:
            t = widget.cget("text")
        except Exception:
            return ""
        return t if isinstance(t, str) else ""

    def _tooltip_walk(self, widget, skip):
        if widget not in skip:
            desc = self._tooltip_for_text(self._widget_display_text(widget))
            if desc:
                self._tooltips.attach(widget, desc)
        try:
            for ch in widget.winfo_children():
                self._tooltip_walk(ch, skip)
        except Exception:
            pass

    def _attach_tooltips(self):
        """Attach hover descriptions to the main labels/buttons (call after grid rebuild)."""
        if ToolTipManager is None or not hasattr(self, "ui_root"):
            self._tooltip_count = 0
            return
        old = getattr(self, "_tooltips", None)
        if old is not None:
            try:
                old.destroy()
            except Exception:
                pass
        self._tooltips = ToolTipManager(self.win, bg=CARD, fg=TEXT, border=ON)
        skip = set()
        for attr in ("page_title", "page_sub", "head_state", "status", "wheel_current_lbl",
                     "wheel_slot_lbl", "wheel_status_lbl", "wheel_active_lbl"):
            w = getattr(self, attr, None)
            if w is not None:
                skip.add(w)
        self._tooltip_walk(self.ui_root, skip)
        # 动态文字 / 图片按钮 / 语音包卡片单独挂
        theme_btn = getattr(self, "theme_btn", None)
        if theme_btn is not None:
            self._tooltips.attach(theme_btn, "切换配色主题：午夜紫 / 海盐蓝 / 森夜绿 / 樱雾粉。")
        for sid, tile in list(getattr(self, "_tiles", {}).items()):
            snd = self._sounds_by_id.get(sid) or {}
            hk = pretty_hotkey(snd.get("hotkey") or "")
            desc = "点击播放「%s」。%s" % (snd.get("name", "语音"),
                                     ("快捷键 " + hk + "；" if hk else "") +
                                     "双击卡片可改名；右上角垃圾桶删除，铅笔可改快捷键、单独音量、试听和剪辑。")
            for key in ("card", "body", "name", "badge"):
                w = tile.get(key)
                if w is not None:
                    try:
                        self._tooltips.attach(w, desc)
                    except Exception:
                        pass
            for key, tip in (
                    ("edit", "打开编辑：快捷键、单条音量、试听和音频剪辑。"),
                    ("delete", "从库存移除这条语音包；会先确认，音频文件仍保留在 语音包/ 文件夹。"),
                    ("star", "收藏 / 取消收藏这条语音包，可在「收藏」视图里快速找到。")):
                w = tile.get(key)
                if w is not None:
                    try:
                        self._tooltips.attach(w, tip)
                    except Exception:
                        pass
        search_entry = getattr(self, "search_entry", None)
        if search_entry is not None:
            try:
                self._tooltips.attach(
                    search_entry, "按名称、备注、快捷键或文件名搜索；多个词用空格分隔。")
            except Exception:
                pass
        for mode, tip in (("all", "显示全部语音包。"),
                          ("favorite", "只显示已收藏的语音包；点卡片右上角星标收藏。"),
                          ("recent", "只显示最近播放过的语音包。")):
            w = getattr(self, "filter_btns", {}).get(mode)
            if w is not None:
                try:
                    self._tooltips.attach(w, tip)
                except Exception:
                    pass
        self._tooltip_count = self._tooltips.count

    def _open_theme_menu(self):
        try:
            active = self.lib.state.get("theme", "midnight")
            menu = tk.Menu(self.win, tearoff=0, bg=CARD, fg=TEXT,
                           activebackground=ON, activeforeground="#ffffff",
                           font=("Microsoft YaHei UI", 9))
            for key, nm in themes.names():
                menu.add_command(label=("●  " if key == active else "○  ") + nm,
                                 command=lambda k=key: self._change_theme(k))
            x = self.theme_btn.winfo_rootx()
            y = self.theme_btn.winfo_rooty()
            menu.tk_popup(x, max(0, y - 120))
        except Exception:
            pass

    # ---------- 新用户使用引导 ----------
    _INTRO_PAGES = [
        ("欢迎使用神人讯音",
         "这是一个按住语音键就能发语音包 / 转盘的音效工具。\n\n"
         "• 左侧切换「语音包库存」和「转盘编辑」\n"
         "• 左下角「使用引导」可随时重看；衣服图标切换配色主题\n"
         "• 把鼠标停在主要文字或按钮上，会显示一句功能说明\n\n"
         "下面用 3 步带你快速上手。"),
        ("第一步：把语音包放进来",
         "• 点上方「添加音频」导入 mp3 / wav / flac / ogg 等文件\n"
        "• 点卡片即可播放；双击卡片改名；右上角垃圾桶删除，铅笔可改快捷键、单条音量、试听和剪辑\n"
         "• 工具栏右侧「语音包快捷键」是总开关：主要用转盘时可以关掉，避免误触\n"
         "• 「停止键」可设置任意时刻都能用的全局停止快捷键"),
        ("第二步：把声音送给队友",
         "• 在「声音输出」里勾选「送队友」，选择虚拟声卡（如 VoiceMeeter Input / CABLE Input）\n"
         "• 需要队友同时听到你的麦克风 + 音效时，勾选「虚拟麦克风」并选择物理麦\n"
         "• 「输出音量 / 监听音量 / 试听音量」三路互相独立，按需调整\n"
         "• 不勾选「送队友」时，音效只会在本地监听里播放"),
        ("第三步：用转盘快速选语音",
         "• 在「转盘编辑」里把左侧语音包卡片拖进右侧格子；可设置扇区数、环切（一个扇区最多 3 层，整盘最多 27 个）\n"
         "• 按住语音键打开转盘：语音包在转盘里，正在发声的程序和物理麦在转盘上方的独立音源栏（物理麦居中）\n"
         "• 全屏游戏光标被锁时，移动鼠标让白色瞄准点对准格子，停住等读条走完；速度可在右侧「相对灵敏度」调\n"
         "• 「大小」滑块会同步所有转盘，拖动时屏幕会出现真实尺寸预览；颜色按每套转盘独立保存\n\n"
         "详细说明在程序目录的「使用说明.txt」。"),
    ]

    def _maybe_show_intro(self):
        if getattr(self, "_closing", False):
            return
        try:
            if self.lib.state.get("intro_seen"):
                return
        except Exception:
            return
        self._show_intro(force=False)

    def _show_intro(self, force=False):
        try:
            if not force and self.lib.state.get("intro_seen"):
                return
        except Exception:
            pass
        existing = getattr(self, "_intro_win", None)
        if existing is not None:
            try:
                if existing.winfo_exists():
                    existing.deiconify()
                    existing.lift()
                    return
            except Exception:
                pass
            self._intro_win = None
        win = tk.Toplevel(self.win)
        win.title("新用户引导 · 神人讯音")
        win.configure(bg=BG)
        win.resizable(False, False)
        try:
            win.transient(self.win)
        except Exception:
            pass
        w, h = 660, 450
        try:
            x = self.win.winfo_rootx() + max(0, (self.win.winfo_width() - w) // 2)
            y = self.win.winfo_rooty() + max(0, (self.win.winfo_height() - h) // 2)
        except Exception:
            x, y = 300, 200
        win.geometry("%dx%d+%d+%d" % (w, h, x, y))
        win.protocol("WM_DELETE_WINDOW", self._close_intro)
        self._intro_win = win
        self._intro_page = 0

        outer = tk.Frame(win, bg=BG)
        outer.pack(fill="both", expand=True, padx=22, pady=18)
        top = tk.Frame(outer, bg=BG)
        top.pack(fill="x")
        tk.Label(top, text="新用户引导", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left")
        self._intro_step = tk.Label(top, text="", bg=BG, fg=MUTED,
                                    font=("Microsoft YaHei UI", 8))
        self._intro_step.pack(side="right")
        self._intro_title = tk.Label(outer, text="", bg=BG, fg=TEXT,
                                     font=("Microsoft YaHei UI", 18, "bold"),
                                     anchor="w", justify="left")
        self._intro_title.pack(fill="x", pady=(8, 8))
        tk.Frame(outer, bg=ON, height=3, width=40).pack(anchor="w", pady=(0, 14))
        card = tk.Frame(outer, bg=CARD, highlightthickness=1, highlightbackground=LINE)
        card.pack(fill="both", expand=True, pady=(0, 14))
        self._intro_body = tk.Label(card, text="", bg=CARD, fg=TEXT,
                                    font=("Microsoft YaHei UI", 10), justify="left",
                                    anchor="nw", wraplength=580, padx=20, pady=18)
        self._intro_body.pack(fill="both", expand=True)
        bottom = tk.Frame(outer, bg=BG)
        bottom.pack(fill="x")
        tk.Button(bottom, text="跳过引导", command=self._close_intro, bg=BG, fg=MUTED,
                  activebackground=BG, activeforeground=TEXT, relief="flat", bd=0,
                  font=("Microsoft YaHei UI", 9), cursor="hand2",
                  highlightthickness=0, takefocus=0).pack(side="left")
        self._intro_next = self._btn(bottom, "下一步", self._intro_next_cmd, accent=True)
        self._intro_next.pack(side="right")
        self._intro_prev = self._btn(bottom, "上一步", self._intro_prev_cmd)
        self._intro_prev.pack(side="right", padx=(0, 8))
        self._intro_render()
        try:
            win.update_idletasks()
            win.grab_set()
            win.lift()
            win.focus_set()
        except Exception:
            pass

    def _intro_render(self):
        if getattr(self, "_intro_win", None) is None:
            return
        pages = self._INTRO_PAGES
        idx = max(0, min(len(pages) - 1, int(getattr(self, "_intro_page", 0))))
        self._intro_page = idx
        title, body = pages[idx]
        try:
            self._intro_title.configure(text=title)
            self._intro_body.configure(text=body)
            self._intro_step.configure(text="第 %d / %d 步" % (idx + 1, len(pages)))
            last = (idx >= len(pages) - 1)
            self._intro_next.configure(text=("开始使用" if last else "下一步"))
            self._intro_prev.configure(state=("disabled" if idx == 0 else "normal"))
        except Exception:
            pass

    def _intro_next_cmd(self):
        if getattr(self, "_intro_page", 0) >= len(self._INTRO_PAGES) - 1:
            self._close_intro()
            return
        self._intro_page = getattr(self, "_intro_page", 0) + 1
        self._intro_render()

    def _intro_prev_cmd(self):
        self._intro_page = max(0, getattr(self, "_intro_page", 0) - 1)
        self._intro_render()

    def _close_intro(self):
        win = getattr(self, "_intro_win", None)
        self._intro_win = None
        if win is not None:
            try:
                win.grab_release()
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass
        try:
            self.lib.state["intro_seen"] = True
            self.lib.save()
        except Exception:
            pass
        try:
            self._set_status("使用引导已看过；可随时点左下角「使用引导」重看", "info")
        except Exception:
            pass

    def _change_theme(self, name):
        if name not in themes.THEMES or name == self.lib.state.get("theme"):
            return
        self.lib.state["theme"] = name
        self.lib.save()
        self._apply_theme(name)
        self._pending_tab = self._current_tab or "library"
        self._rebuild_ui()
        self._set_status("已切换主题：" + themes.THEMES[name]["name"], "info")

    def _rebuild_ui(self):
        prev = getattr(self, "_current_tab", "library") or "library"
        self._pending_tab = prev
        try:
            if getattr(self, "_tooltips", None) is not None:
                self._tooltips.destroy()
                self._tooltips = None
        except Exception:
            pass
        try:
            self._hide_size_preview(destroy=True)
        except Exception:
            pass
        try:
            if self.overlay is not None:
                self.overlay.hide()
            if self.dock is not None:
                self.dock.hide()
        except Exception:
            pass
        self.wheel_open = False
        self._preset_picker_open = False
        try:
            if getattr(self, "ui_root", None) is not None:
                self.ui_root.destroy()
                self.ui_root = None
        except Exception:
            pass
        self._build()
        for fn in ("_refresh_devices", "_apply_audio_config", "_rebuild_grid",
                   "_register_hotkeys", "_update_vm_hint", "_update_pre_label"):
            try:
                getattr(self, fn)()
            except Exception:
                _log("界面重建 %s 失败: %s" % (fn, traceback.format_exc()))

    def _build_library_tab(self, parent, st):
        # ---------- 工具栏 ----------
        bar = tk.Frame(parent, bg=BG)
        bar.pack(fill="x", pady=(0, 12))
        self._btn(bar, "添加音频", self._add_files, accent=True, icon="plus").pack(
            side="left", padx=(0, 8))
        self._btn(bar, "导入文件夹", self._import_folder, icon="folder").pack(
            side="left", padx=(0, 8))
        self._btn(bar, "停止", self._stop_play, danger=True, icon="stop").pack(
            side="left", padx=(0, 8))
        self.btn_stop_hk = self._btn(bar, "停止键：" + pretty_hotkey(st["stop_hotkey"]),
                                     self._change_stop_hotkey, icon="keyboard")
        self.btn_stop_hk.pack(side="left")
        # 语音包全局快捷键总开关：用转盘时可以关掉，避免误触
        self.snd_hk_on = tk.BooleanVar(value=bool(st.get("sound_hotkeys_on", True)))
        if ToggleSwitch is not None:
            self.snd_hk_switch = ToggleSwitch(bar, self.snd_hk_on,
                                              command=self._on_sound_hotkeys_toggle,
                                              bg=BG, on_color=ON, off_color=CARD2)
        else:
            self.snd_hk_switch = tk.Checkbutton(
                bar, variable=self.snd_hk_on, command=self._on_sound_hotkeys_toggle,
                bg=BG, fg=TEXT, selectcolor=CARD2, activebackground=BG,
                activeforeground=TEXT, bd=0, highlightthickness=0, cursor="hand2")
        self.snd_hk_switch.pack(side="right")
        self.snd_hk_lbl = tk.Label(bar, text="语音包快捷键", bg=BG,
                                   fg=(TEXT if self.snd_hk_on.get() else MUTED),
                                   font=("Microsoft YaHei UI", 9))
        self.snd_hk_lbl.pack(side="right", padx=(0, 7))

# 三路音量（输出 / 监听 / 试听）放在声音输出卡片里
        # ---------- 卡片一：声音输出 ----------
        card, body = self._section(parent, "speaker", "声音输出", "决定声音送到哪里")
        card.pack(fill="x", pady=(0, 10))
        self.mon_on = tk.BooleanVar(value=bool(st["monitor_on"]))
        self.mon_var = tk.StringVar(value="（未选择）")
        self.send_on = tk.BooleanVar(value=bool(st["send_on"]))
        self.send_var = tk.StringVar(value="（未选择）")

        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=3)
        self._toggle(row, self.mon_on, self._on_output_change).pack(side="left")
        tk.Label(row, text="本地监听", bg=CARD, fg=TEXT,
                 font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(9, 0))
        self.mon_menu_btn = self._device_option(row, self.mon_var, self._on_monitor_pick)
        self.mon_menu_btn.pack(side="right")

        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=3)
        self._toggle(row, self.send_on, self._on_output_change).pack(side="left")
        tk.Label(row, text="送队友", bg=CARD, fg=TEXT,
                 font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(9, 0))
        self.send_menu_btn = self._device_option(row, self.send_var, self._on_send_pick)
        self.send_menu_btn.pack(side="right")

        self._divider(body)

        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=3)
        self.vm_on = tk.BooleanVar(value=bool(st.get("virtual_mic", False)))
        self._toggle(row, self.vm_on, self._on_vm_toggle).pack(side="left")
        tk.Label(row, text="虚拟麦克风", bg=CARD, fg=TEXT,
                 font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(9, 0))
        tk.Label(row, text="物理麦 + 音效混合成一支虚拟麦克风", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left", padx=(8, 0))
        self.mic_var = tk.StringVar(value="（物理麦）")
        self.mic_menu_btn = self._device_option(row, self.mic_var, self._on_mic_pick)
        self.mic_menu_btn.pack(side="right")
        tk.Label(row, text="物理麦", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="right", padx=(0, 4))

        # 三路独立音量
        vf = tk.Frame(body, bg=CARD)
        vf.pack(fill="x", pady=(10, 0))
        for _c in range(3):
            vf.grid_columnconfigure(_c, weight=1, uniform="vol")

        def _vol_group(col, label, dec_cmd, inc_cmd):
            g = tk.Frame(vf, bg=CARD)
            g.grid(row=0, column=col, sticky="ew", padx=(0, 14 if col < 2 else 0))
            tk.Label(g, text=label, bg=CARD, fg=MUTED,
                     font=("Microsoft YaHei UI", 8)).pack(side="left")
            self._btn(g, "", inc_cmd, icon="plus", padx=7).pack(side="right")
            lbl = tk.Label(g, text="", bg=CARD, fg=TEXT, width=5,
                           font=("Microsoft YaHei UI", 9, "bold"))
            lbl.pack(side="right")
            self._btn(g, "", dec_cmd, icon="minus", padx=7).pack(side="right", padx=(0, 4))
            return lbl

        self.vol_lbl = _vol_group(0, "输出音量",
                                  lambda: self._volume_step(-0.1), lambda: self._volume_step(0.1))
        self.mon_vol_lbl = _vol_group(1, "监听音量",
                                      lambda: self._monitor_volume_step(-0.1), lambda: self._monitor_volume_step(0.1))
        self.prev_vol_lbl = _vol_group(2, "试听音量",
                                       lambda: self._preview_volume_step(-0.1), lambda: self._preview_volume_step(0.1))
        self._update_volume_labels()

        hint_row = tk.Frame(body, bg=CARD)
        hint_row.pack(fill="x", pady=(9, 0))
        self.out_hint = tk.Label(hint_row, text="", bg=CARD, fg=MUTED,
                                 font=("Microsoft YaHei UI", 8), anchor="w", justify="left",
                                 wraplength=770)
        self.out_hint.pack(side="left", fill="x", expand=True)
        self.install_vbc_btn = self._btn(hint_row, "安装虚拟声卡", self._install_virtual_audio,
                                         icon="install", padx=9)
        # 只有检测不到虚拟声卡时才显示安装按钮（见 _update_vm_hint）

        # ---------- 语音包区域标题 ----------
        sec = tk.Frame(parent, bg=BG)
        sec.pack(fill="x", pady=(6, 2))
        tk.Label(sec, text="语音包", bg=BG, fg=TEXT,
                 font=("Microsoft YaHei UI", 11, "bold")).pack(side="left")
        tk.Label(sec, text="点击卡片播放 · 双击卡片改名 · 右上角垃圾桶删除 · 铅笔编辑快捷键、音量和音频剪辑", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left", padx=(10, 0))

        # 搜索与视图筛选（全部 / 收藏 / 最近）
        filter_area = tk.Frame(parent, bg=BG)
        filter_area.pack(fill="x")
        self.filter_area = filter_area
        search_row = tk.Frame(filter_area, bg=BG)
        search_row.pack(fill="x", pady=(6, 0))
        self._search_row = search_row
        tk.Label(search_row, text="搜索", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left")
        self.search_var = tk.StringVar(value=getattr(self, "_library_search", ""))
        self._sort_var = tk.StringVar(value=getattr(self, "_library_sort", "default"))
        self.search_entry = tk.Entry(
            search_row, textvariable=self.search_var, bg=CARD2, fg=TEXT,
            insertbackground=TEXT, relief="flat", font=("Microsoft YaHei UI", 9),
            highlightthickness=1, highlightbackground=LINE, highlightcolor=ON)
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(8, 8), ipady=4)
        self.search_entry.bind("<Escape>", lambda e: self._clear_library_search())
        self.search_var.trace_add("write", self._on_library_search_changed)
        self._btn(search_row, "清除", self._clear_library_search, padx=8).pack(side="left")
        self.btn_select_mode = self._btn(search_row, "多选", self._toggle_select_mode, padx=8)
        self.btn_select_mode.pack(side="left", padx=(6, 0))
        self.btn_sort = self._btn(search_row, "排序：" + self._sort_short_label(),
                                  self._open_sort_menu, padx=8)
        self.btn_sort.pack(side="left", padx=(6, 0))
        self.btn_cleanup = self._btn(search_row, "整理", self._open_name_cleanup, padx=8)
        self.btn_cleanup.pack(side="left", padx=(6, 0))
        self.search_count_lbl = tk.Label(search_row, text="", bg=BG, fg=MUTED,
                                         font=("Microsoft YaHei UI", 8))
        self.search_count_lbl.pack(side="left", padx=(8, 0))
        self.filter_btns = {}
        for _mode, _label in (("all", "全部"), ("favorite", "收藏"), ("recent", "最近")):
            _b = tk.Button(
                search_row, text=_label, command=lambda m=_mode: self._set_library_filter(m),
                bg=CARD2, fg=SUB, relief="flat", bd=0, padx=9, pady=4,
                font=("Microsoft YaHei UI", 8), cursor="hand2",
                activebackground=ON, activeforeground="#ffffff",
                highlightthickness=0, takefocus=0)
            _b.pack(side="right", padx=(6, 0))
            self.filter_btns[_mode] = _b
        self._refresh_library_filter_buttons()
        # 多选操作条：仅在「多选」模式下出现
        self.select_bar = tk.Frame(filter_area, bg=BG)
        self.select_info_lbl = tk.Label(self.select_bar, text="已选 0 个", bg=BG, fg=SUB,
                                        font=("Microsoft YaHei UI", 8))
        self.select_info_lbl.pack(side="left")
        self._btn(self.select_bar, "全选当前", self._select_all_visible, padx=8).pack(
            side="left", padx=(10, 0))
        self._btn(self.select_bar, "清空选择", self._clear_selection, padx=8).pack(
            side="left", padx=(6, 0))
        self.btn_delete_selected = self._btn(self.select_bar, "删除选中", self._delete_selected,
                                             danger=True, padx=8)
        self.btn_delete_selected.pack(side="left", padx=(6, 0))
        self._btn(self.select_bar, "退出多选", self._toggle_select_mode, padx=8).pack(
            side="left", padx=(6, 0))

        # 音效网格（可滚动）
        grid_wrap = tk.Frame(parent, bg=BG)
        grid_wrap.pack(fill="both", expand=True, pady=(4, 0))
        self.canvas = tk.Canvas(grid_wrap, bg=BG, highlightthickness=0, bd=0, height=110,
                                yscrollincrement=18)
        if make_scrollbar is not None:
            self.vsb = make_scrollbar(grid_wrap, self.canvas.yview)
        else:
            self.vsb = tk.Scrollbar(grid_wrap, orient="vertical", command=self.canvas.yview,
                                    bg=CARD2, troughcolor=BG, activebackground=ON_DIM,
                                    highlightthickness=0, bd=0, width=10)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas._scroll_notify = self._note_library_scroll
        if getattr(self, "_scroll_hub", None) is not None:
            self._scroll_hub.add(grid_wrap, self.canvas)
        self.vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=BG)
        self._inner_win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._on_library_canvas_configure)
        self._grid_cols = 3

    # ---------- 界面小部件 ----------
    def _section(self, parent, icon, title, subtitle=""):
        if RoundedCard is not None:
            card = RoundedCard(parent, bg=BG, fill=CARD, border=LINE, radius=20)
            host = card.body
        else:
            card = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=LINE)
            host = card
        head = tk.Frame(host, bg=CARD)
        head.pack(fill="x", padx=14, pady=(12, 6))
        img = load_icon(icon + ".png", 16) if icon else None
        if img is not None:
            tk.Label(head, image=img, bg=CARD).pack(side="left", padx=(0, 8))
        tk.Label(head, text=title, bg=CARD, fg=TEXT,
                 font=("Microsoft YaHei UI", 11, "bold")).pack(side="left")
        if subtitle:
            tk.Label(head, text=subtitle, bg=CARD, fg=MUTED,
                     font=("Microsoft YaHei UI", 8)).pack(side="left", padx=(10, 0))
        body = tk.Frame(host, bg=CARD)
        body.pack(fill="x", padx=14, pady=(0, 12))
        return card, body

    def _divider(self, parent):
        tk.Frame(parent, bg=LINE, height=1).pack(fill="x", pady=8)

    def _toggle(self, parent, var, command):
        if ToggleSwitch is not None:
            try:
                return ToggleSwitch(parent, var, command=command, bg=CARD,
                                    on_color=ON, off_color="#2b3244")
            except Exception:
                pass
        return tk.Checkbutton(parent, variable=var, command=command, bg=CARD, fg=TEXT,
                              selectcolor=CARD2, activebackground=CARD, activeforeground=TEXT,
                              bd=0, highlightthickness=0, cursor="hand2")

    def _btn(self, parent, text, cmd, accent=False, danger=False, width=None, padx=10, icon=None):
        if accent:
            bgc, fgc, hover = ON, ON_TX, ON_HOVER
        elif danger:
            bgc, fgc, hover = DANGER_BG, DANGER_FG, DANGER_HOVER
        else:
            bgc, fgc, hover = CARD2, SUB, HOVER
        img = load_icon(icon + ".png", 16) if icon else None
        if RoundedButton is not None:
            return RoundedButton(parent, text=text, command=cmd, bg=bgc, fg=fgc, hover=hover,
                                 image=img, padx=padx, height=34, radius=14,
                                 font=("Microsoft YaHei UI", 9),
                                 min_width=(int(width) * 14 if width else 0))
        b = tk.Button(parent, text=text, command=cmd, bg=bgc, fg=fgc, relief="flat", bd=0,
                      padx=padx, pady=6, font=("Microsoft YaHei UI", 9),
                      activebackground=hover, activeforeground="#ffffff",
                      highlightthickness=0, cursor="hand2", takefocus=0,
                      image=img, compound="left" if (img is not None and text) else "none")
        if img is not None and not text:
            b.configure(padx=7)
        if width:
            b.configure(width=width)
        b.bind("<Enter>", lambda e: b.configure(bg=hover))
        b.bind("<Leave>", lambda e: b.configure(bg=bgc))
        return b
    def _device_option(self, parent, var, command):
        """自绘的 OptionMenu 按钮（设备列表刷新时重建 menu）。"""
        b = tk.Menubutton(parent, textvariable=var, bg=CARD2, fg=TEXT, relief="flat", bd=0,
                          padx=8, pady=3, font=("Microsoft YaHei UI", 9), cursor="hand2",
                          activebackground=CARD, activeforeground=TEXT,
                          highlightthickness=0, anchor="w")
        menu = tk.Menu(b, tearoff=0, bg=CARD, fg=TEXT, activebackground=ON_DIM,
                       activeforeground=TEXT, font=("Microsoft YaHei UI", 9))
        b.configure(menu=menu)
        b._sb_menu = menu
        b._sb_command = command
        return b

    def _fill_device_menu(self, btn, var, names):
        menu = btn._sb_menu
        menu.delete(0, "end")
        for nm in names:
            menu.add_command(label=nm, command=lambda n=nm: btn._sb_command(n))
        if names:
            menu.add_separator()
            menu.add_command(label="刷新设备列表", command=self._refresh_devices)

    def _library_cols_for_width(self, width):
        try:
            width = int(width)
        except Exception:
            width = 0
        if width <= 1:
            try:
                width = max(600, int(self.win.winfo_width()) - 320)
            except Exception:
                width = 900
        # each tile wants roughly 300px; 3 columns minimum, 6 columns maximum
        cols = int((width + 18) // 312)
        return max(3, min(6, cols))

    def _configure_library_columns(self, cols):
        try:
            for c in range(8):
                self.inner.grid_columnconfigure(c, weight=0, uniform="")
            for c in range(max(1, int(cols))):
                self.inner.grid_columnconfigure(c, weight=1, uniform="tile")
        except Exception:
            pass

    def _layout_library_tiles(self, cols):
        self._grid_cols = int(cols)
        self._configure_library_columns(cols)
        try:
            for idx, (_sid, tile) in enumerate(getattr(self, "_tiles", {}).items()):
                r, c = divmod(idx, int(cols))
                tile["card"].grid_configure(row=r, column=c)
            self._sync_library_scrollregion(getattr(self, "_last_canvas_width", None))
        except Exception:
            pass

    def _sync_library_scrollregion(self, width=None):
        """Shrink/grow the inner window together with the grid layout.

        Tk keeps a Canvas window item's height at the value it had when the
        layout last changed; after switching columns (e.g. 3 -> 6 on
        maximize) the old, taller height stayed in the scrollregion, so the
        scrollbar could sit at the bottom over an empty area and the cards
        looked missing.  Re-apply the requested inner height explicitly.
        """
        if getattr(self, "_library_sync_busy", False):
            return
        self._library_sync_busy = True
        try:
            try:
                self.inner.update_idletasks()
            except Exception:
                pass
            cw = int(width or 0)
            if cw < 20:
                try:
                    cw = int(self.canvas.winfo_width())
                except Exception:
                    cw = 0
            ih = max(1, int(self.inner.winfo_reqheight()))
            opts = {"height": ih}
            if cw >= 20:
                opts["width"] = cw
            self.canvas.itemconfigure(self._inner_win, **opts)
            sw = cw if cw >= 20 else int(self.inner.winfo_reqwidth())
            self.canvas.configure(scrollregion=(0, 0, max(1, sw), ih))
        except Exception:
            pass
        finally:
            self._library_sync_busy = False

    def _on_library_canvas_configure(self, event):
        self._last_canvas_width = event.width
        try:
            self.canvas.itemconfigure(self._inner_win, width=event.width)
        except Exception:
            pass
        cols = self._library_cols_for_width(event.width)
        if cols != getattr(self, "_grid_cols", None):
            self._layout_library_tiles(cols)
        else:
            self._sync_library_scrollregion(event.width)

    # ---------- 输出设备 ----------
    def _refresh_devices(self, initial=False):
        devs = list_output_devices()
        self._devices = devs
        self._device_by_name = {d["name"]: d["index"] for d in devs}
        names = [d["name"] for d in devs]
        st = self.lib.get()

        self._vm_pair = self._detect_vm_pair()
        mon = st.get("monitor_device") or ""
        if mon not in names:
            try:
                default_name = sd.query_devices(kind="output")["name"] if sd else ""
            except Exception:
                default_name = ""
            virtual_words = ("voicemeeter", "vb-audio", "cable", "virtual", "streaming")
            physical = [d for d in devs
                        if not any(w in d["name"].lower() for w in virtual_words)]
            nm = None
            if default_name:
                nm = next((d["name"] for d in physical if default_name == d["name"]), None)
            if not nm and physical:
                nm = physical[0]["name"]
            if not nm and devs:
                nm = devs[0]["name"]
            mon = nm or ""
        send = st.get("send_device") or ""
        if send not in names:
            send = (self._vm_pair or {}).get("send_name") or ""
        # 物理麦克风
        idevs = list_input_devices()
        self._input_devices = idevs
        self._input_by_name = {d["name"]: d["index"] for d in idevs}
        mic_names = [d["name"] for d in idevs]
        mic = st.get("mic_device") or ""
        if mic not in mic_names:
            pick = None
            if sd is not None:
                try:
                    def_in = (sd.query_devices(kind="input") or {}).get("name") or ""
                except Exception:
                    def_in = ""
                if def_in:
                    pick = next((d for d in idevs
                                 if def_in.lower() in d["name"].lower()
                                 or d["name"].lower() in def_in.lower()), None)
            if pick is None and idevs:
                pick = idevs[0]
            mic = pick["name"] if pick else ""

        self._fill_device_menu(self.mon_menu_btn, self.mon_var, names)
        self._fill_device_menu(self.send_menu_btn, self.send_var, names)
        self._fill_device_menu(self.mic_menu_btn, self.mic_var, mic_names)
        self.mon_var.set(mon or "（未选择）")
        self.send_var.set(send or "（未选择）")
        self.mic_var.set(mic or "（未找到物理麦）")

        upd = {"monitor_device": mon, "send_device": send, "mic_device": mic}
        if not initial:
            pass
        if st["send_on"] and not send:
            upd["send_on"] = False
            self.send_on.set(False)
        self.lib.state.update(upd)
        self.lib.save()

    def _on_monitor_pick(self, name):
        self.lib.state["monitor_device"] = name
        self.mon_var.set(name)
        self.lib.save()
        self._apply_audio_config()

    def _on_send_pick(self, name):
        self.lib.state["send_device"] = name
        self.send_var.set(name)
        self.lib.save()
        self._apply_audio_config()

    def _on_output_change(self):
        self.lib.state["monitor_on"] = bool(self.mon_on.get())
        self.lib.state["send_on"] = bool(self.send_on.get())
        self.lib.save()
        self._apply_audio_config()

    def _apply_audio_config(self):
        mon = self.mon_var.get()
        send = self.send_var.get()
        mon_idx = self._device_by_name.get(mon)
        send_idx = self._device_by_name.get(send)
        self.player.configure({
            "monitor": (mon_idx, bool(self.mon_on.get())),
            "send": (send_idx, bool(self.send_on.get())),
        })
        self._apply_volume_gains()
        errs = self.player.errors() if hasattr(self.player, "errors") else {}
        if errs:
            self._set_status("输出设备打开失败：" + "；".join("%s %s" % kv for kv in errs.items()), "warn")
            self._log("输出设备错误: %r" % errs)

    def _update_volume_labels(self):
        try:
            self.vol_lbl.configure(text="%d%%" % round(self._volume * 100))
            self.mon_vol_lbl.configure(text="%d%%" % round(self._monitor_volume * 100))
            self.prev_vol_lbl.configure(text="%d%%" % round(self._preview_volume * 100))
        except Exception:
            pass

    def _apply_volume_gains(self):
        if hasattr(self.player, "set_stream_gains"):
            try:
                self.player.set_stream_gains(send=self._volume, monitor=self._monitor_volume)
            except Exception:
                pass
        try:
            if getattr(self, "media_monitor", None) is not None:
                self.media_monitor.gain = self._monitor_volume
        except Exception:
            pass

    # ---------- 虚拟麦克风（物理麦 + 音效直通） ----------
    def _on_mic_pick(self, name):
        self.lib.state["mic_device"] = name
        self.mic_var.set(name)
        self.lib.save()
        if self.vm_on.get() and self.mic_pass is not None:
            self._enable_virtual_mic()

    def _detect_vm_pair(self):
        """探测虚拟声卡对：sd 输出 + winappaudiorouter 的输出/采集列表。"""
        sd_outs = []
        try:
            sd_outs = list_output_devices()
        except Exception as exc:
            self._log("枚举输出设备失败: %s" % exc)
        mm_outs, mm_ins = [], []
        if w_audio is not None:
            try:
                mm_outs = w_audio.list_output_devices()
            except Exception as exc:
                self._log("枚举输出设备失败: %s" % exc)
            try:
                mm_ins = w_audio.list_input_devices()
            except Exception as exc:
                self._log("枚举录音设备失败: %s" % exc)
        return detect_virtual_pair(sd_outs, mm_outs, mm_ins,
                                   prefer=self.lib.state.get("send_device") or "")

    def _find_vm_ids(self):
        pair = self._vm_pair or self._detect_vm_pair()
        vm_in = vm_out = None
        if pair:
            self._vm_pair = pair
            vm_in = pair.get("send_name")
            vm_out = pair.get("recv_id")
        cur_default = None
        if w_audio is not None:
            try:
                for d in w_audio.list_input_devices():
                    nm = d.name or ""
                    if getattr(d, "is_default", False):
                        cur_default = (d.id, nm)
            except Exception as exc:
                self._log("枚举录音设备失败: %s" % exc)
        return vm_in, vm_out, cur_default

    def _touch_vm_flag(self):
        try:
            with open(VIRTUAL_MIC_FLAG, "w", encoding="utf-8") as f:
                f.write(str(time.time()))
            self._last_vm_flag = time.time()
        except Exception:
            pass

    def _remove_vm_flag(self):
        try:
            if os.path.exists(VIRTUAL_MIC_FLAG):
                os.remove(VIRTUAL_MIC_FLAG)
        except Exception:
            pass

    def _update_vm_hint(self):
        pair = getattr(self, "_vm_pair", None)
        recv = (pair or {}).get("recv_name") or "虚拟声卡"
        if getattr(self, "vm_on", None) is not None and self.vm_on.get():
            if not pair:
                txt = ("未检测到虚拟声卡（安装 VB-CABLE 或 Voicemeeter 后重开本程序即可启用虚拟麦克风；"
                       "本地音效 / 转盘仍可用）。")
                col = WARN_C
            else:
                txt = ("虚拟麦克风已启用：本程序正在把「物理麦 + 音效」混进「%s」，并把系统默认录音切到它。"
                       "不需要打开额外的调音台窗口。游戏 / 语音软件用默认麦克风即可"
                       "（如果游戏已经在运行，可能需要重启一次游戏才会识别新的默认麦克风）；"
                       "关闭本窗口会自动还原原来的默认麦克风。") % recv
                col = ACCENT_SOFT
        else:
            if pair:
                txt = ("勾选上面的「虚拟麦克风」：本程序把 物理麦 + 音效 混成「%s」，并切系统默认录音；"
                       "不需要打开额外的调音台窗口。也可以在语音软件里手动选「%s」当麦克风。") % (recv, recv)
                col = MUTED
            else:
                txt = ("未检测到虚拟声卡：安装 VB-CABLE 或 Voicemeeter 后重开本程序即可勾选「虚拟麦克风」"
                       "（本地音效 / 转盘仍可用）。")
                col = WARN_C
        try:
            self.out_hint.configure(text=txt, fg=col)
        except Exception:
            pass
        btn = getattr(self, "install_vbc_btn", None)
        if btn is not None:
            try:
                if not pair:
                    btn.pack(side="right", padx=(10, 0))
                else:
                    btn.pack_forget()
            except Exception:
                pass

    def _install_virtual_audio(self):
        try:
            import virtual_audio
            virtual_audio.show_install_dialog(self.win, on_installed=self._after_vbc_install)
        except Exception as exc:
            self._set_status("打不开虚拟声卡安装向导：" + str(exc)[:60], "warn")

    def _after_vbc_install(self):
        try:
            self._refresh_devices()
            self._apply_audio_config()
            self._update_vm_hint()
        except Exception:
            pass

    def _vm_fail(self, msg):
        self._log("虚拟麦克风: " + msg)
        try:
            self.vm_on.set(False)
        except Exception:
            pass
        self.lib.state["virtual_mic"] = False
        self.lib.save()
        self._update_vm_hint()
        self._set_status(msg, "warn")

    def _on_vm_toggle(self):
        if self.vm_on.get():
            self._enable_virtual_mic()
        else:
            self._disable_virtual_mic(restore=True, wanted_off=True)

    def _enable_virtual_mic(self, initial=False):
        if not (self._vm_pair or self._detect_vm_pair()):
            self._vm_fail("未检测到虚拟声卡（安装 VB-CABLE 或 Voicemeeter 后重开本程序即可启用虚拟麦克风）")
            return False
        vm_in, vm_out, cur_default = self._find_vm_ids()
        if not vm_in:
            self._vm_fail("找不到虚拟声卡的播放端（VoiceMeeter Input / CABLE Input 等）")
            return False
        if not vm_out:
            self._vm_fail("找不到虚拟声卡的采集端（VoiceMeeter Output / CABLE Output 等）")
            return False
        mic_name = self.mic_var.get()
        mic_idx = self._input_by_name.get(mic_name)
        if mic_idx is None:
            self._vm_fail("没有找到可用的物理麦克风（请检查麦克风是否已连接并在系统里启用）")
            return False
        # 送队友 -> VoiceMeeter Input（驱动Input→Output 已实测直连，无需启动 Voicemeeter）
        if self.send_var.get() != vm_in or not self.send_on.get():
            self.send_var.set(vm_in)
            self.send_on.set(True)
            self.lib.state["send_device"] = vm_in
            self.lib.state["send_on"] = True
        self._apply_audio_config()
        # 先写接管标记，路由面板的麦克风守护看到后会让出
        self._touch_vm_flag()
        try:
            if self.mic_pass is None:
                self.mic_pass = MicPassthrough()
            self.mic_pass.stop()
            self.mic_pass.start(mic_idx, gain=float(self.lib.state.get("mic_gain", 1.0)))
            if hasattr(self.player, "set_mic"):
                self.player.set_mic(self.mic_pass)
        except Exception as exc:
            self.mic_pass = None
            if hasattr(self.player, "set_mic"):
                self.player.set_mic(None)
            self._remove_vm_flag()
            self._vm_fail("物理麦克风打开失败：%s" % str(exc)[:60])
            return False
        prev = self.lib.state.get("prev_default_mic") or ""
        if cur_default:
            cid, _cname = cur_default
            if cid != vm_out:
                prev = cid
        try:
            set_default_capture(vm_out)
        except Exception as exc:
            try:
                self.mic_pass.stop()
            except Exception:
                pass
            self.mic_pass = None
            if hasattr(self.player, "set_mic"):
                self.player.set_mic(None)
            self._remove_vm_flag()
            self._vm_fail("切系统默认麦克风失败：%s" % str(exc)[:60])
            return False
        self.lib.state["prev_default_mic"] = prev
        self.lib.state["mic_device"] = mic_name
        self.lib.state["virtual_mic"] = True
        self.lib.save()
        self._update_vm_hint()
        if not initial:
            recv = (self._vm_pair or {}).get("recv_name") or "虚拟声卡"
            self._set_status("虚拟麦克风已接管：物理麦 + 音效 → %s，系统默认录音已切换" % recv, "ok")
        self._log("虚拟麦克风已启用：mic=%s prev=%s" % (mic_name, prev))
        return True

    def _disable_virtual_mic(self, restore=True, wanted_off=True):
        try:
            if hasattr(self.player, "set_mic"):
                self.player.set_mic(None)
        except Exception:
            pass
        if self.mic_pass is not None:
            try:
                self.mic_pass.stop()
            except Exception:
                pass
            self.mic_pass = None
        self._remove_vm_flag()
        if restore and w_audio is not None:
            prev = self.lib.state.get("prev_default_mic") or ""
            if prev:
                try:
                    ids = {d.id for d in w_audio.list_input_devices()}
                    if prev in ids:
                        set_default_capture(prev)
                except Exception as exc:
                    self._log("还原默认麦克风失败: %s" % exc)
        if wanted_off:
            self.lib.state["virtual_mic"] = False
            try:
                self.vm_on.set(False)
            except Exception:
                pass
            self.lib.save()
        self._update_vm_hint()
        if wanted_off:
            self._set_status("已关闭虚拟麦克风，系统默认录音已还原", "info")

    # ---------- 语音转盘 + 媒体转播 ----------
    def _on_wheel_toggle(self):
        on = bool(self.wheel_on.get())
        self.lib.state["wheel_on"] = on
        self.lib.save()
        if not on:
            self._wheel_release()
            self._preselected = None
            self._update_pre_label()
        self._update_vm_hint()
        if on and not self.vm_on.get():
            self._set_status("语音转盘已开启（按住 %s 打开）；送队友还需要开启「虚拟麦克风」"
                             % pretty_hotkey(self.ptt_key), "info")
        else:
            self._set_status("语音转盘：" + ("已开启（按住 %s 打开）" % pretty_hotkey(self.ptt_key)
                                             if on else "已关闭"), "info")

    def _dwell_text(self):
        ms = int(self.lib.state.get("wheel_dwell_ms", 900) or 900)
        return "%.1f 秒" % (ms / 1000.0)

    def _dwell_step(self, delta):
        ms = int(self.lib.state.get("wheel_dwell_ms", 900) or 900)
        ms = max(300, min(3000, int(round(ms / 1000.0 + delta, 1) * 1000)))
        self.lib.state["wheel_dwell_ms"] = ms
        self.lib.save()
        try:
            self.dwell_lbl.configure(text=self._dwell_text())
        except Exception:
            pass
        self._set_status("转盘选中等待：%.1f 秒" % (ms / 1000.0), "info")

    def _fade_text(self):
        ms = int(self.lib.state.get("stop_fade_ms", 60) or 0)
        return "%d ms" % ms

    def _stop_fade_ms(self):
        return int(self.lib.state.get("stop_fade_ms", 60) or 0)

    def _fade_step(self, delta):
        ms = int(self.lib.state.get("stop_fade_ms", 60) or 0)
        ms = max(0, min(500, ms + delta))
        self.lib.state["stop_fade_ms"] = ms
        self.lib.save()
        try:
            self.fade_lbl.configure(text=self._fade_text())
        except Exception:
            pass
        self._set_status("停止淡出：%d ms" % ms, "info")

    def _replay_text(self):
        hk = self.lib.state.get("replay_hotkey") or ""
        return "重播上次：" + (pretty_hotkey(hk) if hk else "未绑定")

    def _change_replay_key(self):
        def done(combo):
            self.lib.state["replay_hotkey"] = normalize_hotkey(combo) or ""
            self.lib.save()
            self.replay_btn.configure(text=self._replay_text())
            if self.lib.state["replay_hotkey"]:
                self.replay_clear_btn.pack(side="right")
            self._register_hotkeys()
            self._set_status("重播上次热键已设为 " + pretty_hotkey(self.lib.state["replay_hotkey"]), "ok")

        self._capture_hotkey(self.win, self.lib.state.get("replay_hotkey") or "", done, None)

    def _clear_replay_key(self):
        self.lib.state["replay_hotkey"] = ""
        self.lib.save()
        self.replay_btn.configure(text=self._replay_text())
        self.replay_clear_btn.pack_forget()
        self._register_hotkeys()
        self._set_status("已清除重播上次热键", "info")

    def _replay_from_thread(self):
        self._replay_requested = True

    def _do_replay_last(self):
        sid = self._last_clip_sid
        snd = self.lib.get_sound(sid) if sid else None
        if not snd:
            self._set_status("还没有播放过的语音包（先按一次音效，之后可用「重播上次」）", "warn")
            return
        self._play_sound(sid)
        self._set_status("重播：%s（按住语音键期间发送）" % snd.get("name", ""), "ok")

    def _update_pre_label(self):
        try:
            if self._preselected:
                self.pre_lbl.configure(text="已预选：" + (self._preselected.get("label") or "")[:10], fg="#b6a4ff")
            else:
                self.pre_lbl.configure(text="已预选：无", fg=MUTED)
        except Exception:
            pass

    def _wheel_key_combo(self):
        return self.wheel_open_key or self.ptt_key

    def _dual_key_mode(self):
        return bool(self.wheel_open_key and self.wheel_open_key != self.ptt_key)

    def _use_preselection(self):
        return bool(self.lib.state.get("preselect_mode")
                    or self._dual_key_mode()
                    or self.lib.state.get("wheel_pick_mode") == "release")

    def _wheel_open_text(self):
        if getattr(self, "wheel_open_key", ""):
            return "轮盘键：" + pretty_hotkey(self.wheel_open_key)
        return "轮盘键：同语音键"

    def _update_wheel_key_labels(self):
        try:
            if hasattr(self, "wheel_mode_lbl"):
                self.wheel_mode_lbl.configure(
                    text=("按住轮盘键打开转盘" if getattr(self, "wheel_open_key", "")
                          else "按住语音键打开转盘"))
            if hasattr(self, "wheel_open_btn"):
                self.wheel_open_btn.configure(text=self._wheel_open_text())
            if hasattr(self, "wheel_open_clear_btn"):
                if getattr(self, "wheel_open_key", ""):
                    self.wheel_open_clear_btn.pack(side="left", padx=(2, 0))
                else:
                    self.wheel_open_clear_btn.pack_forget()
        except Exception:
            pass

    def _refresh_wheel_pick_buttons(self):
        mode = self.lib.state.get("wheel_pick_mode", "dwell")
        for m, btn in getattr(self, "wheel_pick_btns", {}).items():
            active = (m == mode)
            try:
                btn.configure(bg=(ON if active else CARD2),
                              fg=("#ffffff" if active else SUB),
                              hover=(ON_HOVER if active else HOVER))
            except Exception:
                pass

    def _change_wheel_open_key(self):
        def done(combo):
            combo = normalize_hotkey(combo or "")
            self.wheel_open_key = combo
            self.lib.state["wheel_open_key"] = combo
            if combo and combo != self.ptt_key:
                self.lib.state["preselect_mode"] = True
                try:
                    self.preselect_var.set(True)
                except Exception:
                    pass
            self.lib.save()
            self._update_wheel_key_labels()
            self._wheel_release()
            self._set_status(
                ("轮盘键已设为 " + pretty_hotkey(combo)) if combo
                else "轮盘键已恢复为与语音键相同", "ok" if combo else "info")

        self._capture_hotkey(self.win, self.wheel_open_key or "", done, None)

    def _clear_wheel_open_key(self):
        self.wheel_open_key = ""
        self.lib.state["wheel_open_key"] = ""
        self.lib.save()
        self._update_wheel_key_labels()
        self._set_status("轮盘键已恢复为与语音键相同", "info")

    def _set_wheel_pick_mode(self, mode):
        if mode not in ("dwell", "release", "keyboard"):
            return
        self.lib.state["wheel_pick_mode"] = mode
        self.wheel_pick_mode = mode
        if mode == "release":
            self.lib.state["preselect_mode"] = True
            try:
                self.preselect_var.set(True)
            except Exception:
                pass
        self.lib.save()
        self._refresh_wheel_pick_buttons()
        labels = {"dwell": "悬停计时", "release": "松开轮盘键选择", "keyboard": "键盘数字键"}
        self._set_status("选盘方式：" + labels.get(mode, mode), "info")

    def _on_preselect_toggle(self):
        on = bool(self.preselect_var.get())
        self.lib.state["preselect_mode"] = on
        self.lib.save()
        if not on:
            self._preselected = None
            self._update_pre_label()
        if not on and (self._dual_key_mode() or self.lib.state.get("wheel_pick_mode") == "release"):
            self._set_status("预选开关已关，但独立轮盘键/松开选择仍会先选后播", "warn")
        else:
            self._set_status("预选模式：" + ("开（先选中，再按一次语音键播放）" if on else "关"), "info")

    def _change_ptt_key(self):
        def done(combo):
            self.ptt_key = normalize_hotkey(combo) or "k"
            self.lib.state["ptt_key"] = self.ptt_key
            self.lib.save()
            self.ptt_btn.configure(text="语音键：" + pretty_hotkey(self.ptt_key))
            self._update_wheel_key_labels()
            self._wheel_release()
            self._set_status("语音键已设为 " + pretty_hotkey(self.ptt_key), "ok")

        self._capture_hotkey(self.win, self.ptt_key, done, None)

    def _key_down(self, combo):
        p = parse_hotkey(combo or "")
        if p is None or self._u32 is None:
            return False
        mods, code = p
        if isinstance(code, str):
            if not _raw_down(code):
                return False
        elif not (self._u32.GetAsyncKeyState(code) & 0x8000):
            return False
        for m in mods:
            if not any(self._u32.GetAsyncKeyState(mv) & 0x8000 for mv in MOD_VK[m]):
                return False
        return True

    def _list_audio_sources(self):
        """正在发声、可转播的程序：动态读取窗口标题 / 进程名（不写死任何应用名）。"""
        if w_audio is None:
            return []
        try:
            sessions = w_audio.list_app_sessions()
        except Exception:
            return []
        winmap = _windowed_pids()
        by = {}
        for s in sessions:
            pn = s.process_name or ""
            if not pn or not s.process_id or s.process_id <= 0:
                continue
            k = pn.lower()
            by.setdefault(k, {"exe": pn, "pids": set()})["pids"].add(int(s.process_id))
        out = []
        seen = set()
        for k, info in by.items():
            if k in seen or k in SOURCE_SKIP:
                continue
            exe = info["exe"]
            title = ""
            for p in info["pids"]:
                if winmap.get(p):
                    title = winmap[p]
                    break
            if title:
                name = _clean_title(title, exe)
            else:
                # 没有可见窗口时用进程名（动态取自当前运行的程序，不写死任何应用名）
                name = os.path.splitext(exe)[0] or "未知程序"
            out.append({"exe": exe, "name": name})
            seen.add(k)
        out.sort(key=lambda x: x["name"].lower())
        return out[:6]

    def _wheel_active_preset(self):
        presets = self.lib.state.get("wheel_presets") or []
        preset = wheel_model.active_preset(presets, self.lib.state.get("wheel_preset") or "")
        if preset is None:
            preset = wheel_model.default_preset()
            self.lib.state["wheel_presets"] = [preset]
            self.lib.state["wheel_preset"] = preset["id"]
        return preset

    def _wheel_style(self, preset):
        try:
            size = int(self.lib.state.get("wheel_size", preset.get("size", 520)) or 520)
        except Exception:
            size = 520
        return {
            "size": size,
            "opacity": float(preset.get("opacity", 0.95)),
            "base_color": preset.get("base_color", wheel_model.DEFAULT_STYLE["base_color"]),
            "highlight_color": preset.get("highlight_color", wheel_model.DEFAULT_STYLE["highlight_color"]),
            "text_color": preset.get("text_color", wheel_model.DEFAULT_STYLE["text_color"]),
        }

    def _build_wheel_pages(self):
        preset = self._wheel_active_preset()
        # 程序/网页/物理麦等外部音源改到独立音源栏（SourceDockOverlay），
        # 不再占用转盘扇区。
        return wheel_model.build_pages(preset, self.lib.list_files(), [])

    # ---------- 全屏游戏里的相对鼠标选盘 ----------
    def _aim_reset(self):
        """Start the virtual aim at the real pointer (marker visible on the wheel)."""
        try:
            px, py = self.win.winfo_pointerxy()
        except Exception:
            px, py = 0, 0
        self._aim_pos = (float(px), float(py))
        self._aim_last_ptr = (int(px), int(py))
        self._aim_rel = False
        try:
            rm = getattr(self, "raw_mouse", None)
            if rm is not None:
                rm.take_delta()
        except Exception:
            pass
        if self.overlay is not None:
            self.overlay.set_aim(px, py)

    def _aim_bounds(self):
        """Rectangle the virtual aim may travel in: wheel disk plus dock row."""
        ov = self.overlay
        cx, cy = ov.center
        R = 232.0 * (float(ov.size) / 520.0)
        left, top, right, bottom = cx - R, cy - R, cx + R, cy + R
        if self.dock is not None and self.dock.visible:
            x0, y0, x1, y1 = self.dock.bounds
            left, right = min(left, x0), max(right, x1)
            top, bottom = min(top, y0), max(bottom, y1)
        return left, top, right, bottom

    def _aim_poll(self):
        """Advance the virtual aim and return its screen position.

        Normal desktop: follows the real cursor. In fullscreen games the cursor
        is locked/hidden, so the first Raw Input delta switches to relative mode
        and later raw deltas move the aim marker instead.
        """
        ov = self.overlay
        if ov is None or not getattr(self, "_aim_pos", None):
            return None
        rm = getattr(self, "raw_mouse", None)
        try:
            px, py = self.win.winfo_pointerxy()
        except Exception:
            px, py = self._aim_pos
        try:
            sens = float(self.lib.state.get("wheel_relative_sensitivity", 0.55) or 0.55)
        except Exception:
            sens = 0.55

        def _apply(dx, dy):
            ax, ay = self._aim_pos
            ax += dx * sens
            ay += dy * sens
            left, top, right, bottom = self._aim_bounds()
            ax = max(left, min(right, ax))
            ay = max(top, min(bottom, ay))
            self._aim_pos = (ax, ay)

        if not getattr(self, "_aim_rel", False):
            if (px, py) != getattr(self, "_aim_last_ptr", None):
                # real cursor moved -> absolute hover, drop raw deltas
                self._aim_pos = (float(px), float(py))
                self._aim_last_ptr = (int(px), int(py))
                try:
                    if rm is not None:
                        rm.take_delta()
                except Exception:
                    pass
            else:
                dx = dy = 0
                try:
                    if rm is not None:
                        dx, dy = rm.take_delta()
                except Exception:
                    dx = dy = 0
                if dx or dy:
                    # cursor is held in place while the mouse moves: captured mode
                    self._aim_rel = True
                    cx, cy = ov.center
                    R = 232.0 * (float(ov.size) / 520.0)
                    ax, ay = self._aim_pos
                    if (ax - cx) ** 2 + (ay - cy) ** 2 > (R * 1.02) ** 2:
                        self._aim_pos = (float(cx), float(cy))
                    _apply(dx, dy)
        else:
            dx = dy = 0
            try:
                if rm is not None:
                    dx, dy = rm.take_delta()
            except Exception:
                dx = dy = 0
            if dx or dy:
                _apply(dx, dy)
        ov.set_aim(self._aim_pos[0], self._aim_pos[1])
        return self._aim_pos

    def _build_dock_items(self):
        """物理麦严格居中，正在发声的程序对称分列左右（外部音源不进转盘）。

        返回的列表允许含 None 占位，让两侧槽位数量对称、麦克风永远在正中。
        """
        apps = self._list_audio_sources()
        n = len(apps)
        left = apps[:n // 2]
        right = apps[n // 2:]
        m = max(len(left), len(right))
        slots = [None] * (2 * m + 1)
        slots[m] = {"kind": "mic", "label": "物理麦"}

        def _app_item(a):
            return {"kind": "media", "exe": a.get("exe"), "label": a.get("name") or "程序"}

        # 先填靠近中间的位置，左右向外展开
        for j, a in enumerate(reversed(left)):
            slots[m - 1 - j] = _app_item(a)
        for j, a in enumerate(right):
            slots[m + 1 + j] = _app_item(a)
        return slots

    def _hide_wheel_overlays(self):
        try:
            if self.overlay is not None:
                self.overlay.hide()
        except Exception:
            pass
        try:
            if self.dock is not None:
                self.dock.hide()
        except Exception:
            pass

    def _wheel_open(self):
        try:
            self._hide_size_preview()
        except Exception:
            pass
        if self.overlay is None:
            self.overlay = WheelOverlay(self.win)
        pages = self._build_wheel_pages()
        preset = self._wheel_active_preset()
        dwell_ms = int(self.lib.state.get("wheel_dwell_ms", 900) or 900)
        pick_mode = self.lib.state.get("wheel_pick_mode", "dwell")
        wheel_combo = self._wheel_key_combo()
        if pick_mode == "keyboard":
            hint = "数字键 1-8 选择"
        elif pick_mode == "release":
            hint = pretty_hotkey(wheel_combo) + " 松开选择"
        else:
            hint = pretty_hotkey(wheel_combo)
        style = self._wheel_style(preset)
        self.overlay.show(pages, hint=hint, dwell_ms=dwell_ms,
                          style=style, picker=False,
                          title=(preset.get("name") or "神人讯音"))
        # 独立音源栏：物理麦居中，程序分列两侧；不占用转盘扇区
        self._wheel_dock_items = self._build_dock_items()
        if self.dock is None:
            self.dock = SourceDockOverlay(self.win)
        self.dock.show(self._wheel_dock_items, style, wheel_center=self.overlay.center,
                       wheel_radius=250.0 * (float(self.overlay.size) / 520.0))
        self._aim_reset()
        if pick_mode == "keyboard" and self.overlay is not None:
            try:
                self.overlay.set_aim(None, None)
                self.dock.set_hover(None)
                self.overlay.set_hover(None)
            except Exception:
                pass
        self.wheel_open = True
        self._wheel_open_time = time.time()
        self._wheel_hover = None
        self._dock_hover = None
        self._wheel_hover_key = None
        self._wheel_dwell_start = 0.0
        self._wheel_prev_num = {}

    def _wheel_select(self, idx):
        if not self.wheel_open or self.overlay is None:
            return
        items = self.overlay.slices()
        if idx < 0 or idx >= len(items):
            return
        it = items[idx]
        kind = it.get("kind")
        if kind == "more":
            self.overlay.set_page(self.overlay.page + 1)
            self._wheel_hover = None
            self._wheel_dwell_start = 0.0
            return
        if kind in ("none", "empty"):
            return
        self._wheel_consumed = True
        self._hide_wheel_overlays()
        self.wheel_open = False
        self._wheel_hover = None
        self._dock_hover = None
        self._wheel_hover_key = None
        if kind in ("clip", "media") and self._use_preselection():
            self._preselected = dict(it)
            self._update_pre_label()
            self._set_status("已预选：%s · 再按一次语音键播放（按停止键可取消）" % it.get("label", ""), "ok")
            return
        self._trigger_item(it)

    def _wheel_select_dock(self, idx):
        """从上方独立音源栏选择物理麦或某个程序。"""
        if not self.wheel_open or idx is None or idx < 0 or idx >= len(self._wheel_dock_items):
            return
        it = dict(self._wheel_dock_items[idx])
        kind = it.get("kind")
        if kind not in ("media", "mic"):
            return
        self._wheel_consumed = True
        self._hide_wheel_overlays()
        self.wheel_open = False
        self._wheel_hover = None
        self._dock_hover = None
        self._wheel_hover_key = None
        if self._use_preselection():
            self._preselected = it
            self._update_pre_label()
            self._set_status("已预选：%s · 再按一次语音键使用（按停止键可取消）"
                             % it.get("label", ""), "ok")
            return
        self._trigger_item(it)

    def _trigger_item(self, it):
        kind = it.get("kind")
        if kind == "clip":
            self._wheel_clip_sid = it.get("sid")
            self._play_sound(self._wheel_clip_sid)
            self._set_status("▶ 语音包：%s（按住语音键期间发送，松开即停）" % it.get("label", ""), "ok")
        elif kind == "media":
            self._start_media_broadcast(it.get("exe"), it.get("label") or it.get("exe"))
        elif kind == "mic":
            # 物理麦是默认混入虚拟麦的音源；选它表示回到只用物理麦说话。
            if self._media_state:
                self._stop_media_broadcast()
            if self.mic_pass is not None and hasattr(self.player, "set_mic"):
                try:
                    self.player.set_mic(self.mic_pass)
                except Exception:
                    pass
            self._set_status("🎤 物理麦：队友会听到你的麦克风（松开语音键仍保持）", "ok")

    def _wheel_release(self):
        self._hide_wheel_overlays()
        self.wheel_open = False
        self._wheel_consumed = False
        self._wheel_hover = None
        self._dock_hover = None
        self._wheel_hover_key = None
        if self._wheel_clip_sid:
            try:
                self.player.stop(fade_ms=self._stop_fade_ms())
            except Exception:
                pass
            self._wheel_clip_sid = None
        if self._media_state:
            self._stop_media_broadcast()
        if self._use_preselection() and self._preselected:
            self._set_status("已预选：%s · 再按一次语音键播放（停止键可取消）" % self._preselected.get("label", ""), "ok")

    def _touch_media_yield(self):
        if not self._media_state:
            return
        try:
            with open(MEDIA_YIELD_FLAG, "w", encoding="utf-8") as f:
                f.write(self._media_state["exe"])
            self._last_media_flag = time.time()
        except Exception:
            pass

    def _remove_media_yield(self):
        try:
            if os.path.exists(MEDIA_YIELD_FLAG):
                os.remove(MEDIA_YIELD_FLAG)
        except Exception:
            pass

    def _start_media_broadcast(self, exe, label):
        if w_audio is None:
            self._set_status("缺少 winappaudiorouter，无法转播其他程序", "warn")
            return
        pair = self._vm_pair or self._detect_vm_pair()
        if not pair:
            self._set_status("未检测到虚拟声卡（安装 VB-CABLE 或 Voicemeeter 后重开本程序即可转播）", "warn")
            return
        self._vm_pair = pair
        try:
            outs = w_audio.list_output_devices()
            vm_in = (next((d for d in outs if getattr(d, "id", None) == pair.get("send_id")), None)
                     or next((d for d in outs if (getattr(d, "name", "") or "") == pair.get("send_name")), None))
            if vm_in is None:
                raise RuntimeError("找不到虚拟声卡的播放端（%s）" % pair.get("send_sub"))
            sessions = w_audio.list_app_sessions()
        except Exception as exc:
            self._set_status("转播失败：" + str(exc)[:50], "warn")
            return
        pids = sorted({int(s.process_id) for s in sessions
                       if (s.process_name or "").lower() == (exe or "").lower() and s.process_id > 0})
        if not pids:
            self._set_status("「%s」现在没有在发声" % label, "warn")
            return
        prev = {}
        applied = []
        for pid in pids:
            try:
                cur = w_audio.get_app_output_device(process_id=pid) or {}
                prev[pid] = cur.get(pid)
                w_audio.set_app_output_device(process_id=pid, device=vm_in.id)
                applied.append(pid)
            except Exception as exc:
                self._log("转播路由失败 %s pid=%s: %s" % (exe, pid, exc))
        if not applied:
            self._set_status("转播失败：无法重定向「%s」的输出" % label, "warn")
            return
        self._media_state = {"exe": exe, "name": label, "prev": prev}
        self._touch_media_yield()
        # 转播期间物理麦不进虚拟麦，避免本地监听里听到自己的回声
        if self.mic_pass is not None and hasattr(self.player, "set_mic"):
            try:
                self.player.set_mic(None)
            except Exception:
                pass
        # 本地监听：把 VoiceMeeter Output 回放到耳机
        self.media_monitor = None
        if self.mon_on.get():
            try:
                mon_idx = self._device_by_name.get(self.mon_var.get())
                cap_idx = _find_sd_input_index(pair.get("recv_sub") or "VoiceMeeter Output")
                if mon_idx is not None and cap_idx is not None:
                    lm = LoopbackMonitor()
                    lm.start(cap_idx, mon_idx, gain=self._monitor_volume)
                    self.media_monitor = lm
            except Exception as exc:
                self._log("本地监听启动失败: %s" % exc)
                self.media_monitor = None
        self._set_status("◀ 正在转播「%s」给队友（松开语音键停止并恢复原输出）" % label, "ok")

    def _stop_media_broadcast(self):
        st = self._media_state
        self._media_state = None
        self._remove_media_yield()
        if self.media_monitor is not None:
            try:
                self.media_monitor.stop()
            except Exception:
                pass
            self.media_monitor = None
        if st and w_audio is not None:
            for pid, prevd in st.get("prev", {}).items():
                try:
                    if prevd:
                        w_audio.set_app_output_device(process_id=pid, device=prevd)
                    else:
                        w_audio.clear_app_output_device(process_id=pid)
                except Exception as exc:
                    self._log("还原媒体路由失败 pid=%s: %s" % (pid, exc))
        if self.mic_pass is not None and hasattr(self.player, "set_mic"):
            try:
                self.player.set_mic(self.mic_pass)
            except Exception:
                pass
        if st:
            self._set_status("已停止转播「%s」，输出已恢复" % st.get("name", ""), "info")

    def _wheel_hover_now(self):
        """Return (wheel_hover, dock_hover) for the current pointer position."""
        if not self.wheel_open or self.overlay is None:
            return None, None
        if self.lib.state.get("wheel_pick_mode", "dwell") == "keyboard":
            return None, None
        now = time.time()
        if now - getattr(self, "_wheel_open_time", 0.0) < getattr(self, "_wheel_arm_delay", 0.35):
            return None, None
        aim = self._aim_poll()
        if aim is None:
            return None, None
        dock_hov = None
        if self.dock is not None and self.dock.visible:
            dock_hov = self.dock.item_at(aim[0], aim[1])
        if dock_hov is not None:
            return None, dock_hov
        items = self.overlay.slices()
        hov = self.overlay.item_at(aim[0], aim[1]) if items else None
        return hov, None

    def _wheel_select_release(self):
        """Release-to-select: choose whatever is hovered when the wheel key is released."""
        if not self.wheel_open or self.overlay is None:
            return
        if self.lib.state.get("wheel_pick_mode", "dwell") != "release":
            return
        hov, dock_hov = self._wheel_hover_now()
        if dock_hov is not None:
            self._wheel_select_dock(dock_hov)
        elif hov is not None:
            self._wheel_select(hov)

    def _trigger_preselected(self):
        if not self._preselected:
            return False
        it = self._preselected
        self._preselected = None
        self._update_pre_label()
        self._wheel_consumed = True
        self._trigger_item(it)
        return True

    def _ptt_tick(self):
        if self._closing:
            return
        try:
            if self._preset_picker_open:
                self._preset_picker_tick()
                try:
                    self.win.after(20, self._ptt_tick)
                except Exception:
                    pass
                return
            wheel_on = bool(self.wheel_on.get())
            wheel_down = self._key_down(self._wheel_key_combo()) if wheel_on else False
            voice_down = self._key_down(self.ptt_key) if wheel_on else False
            dual = self._dual_key_mode()
            if not dual:
                down = wheel_down
                if down and not self._ptt_prev_down:
                    self._wheel_consumed = False
                    if not (self._use_preselection() and self._trigger_preselected()):
                        self._wheel_open()
                elif not down and self._ptt_prev_down:
                    if self.wheel_open and self.lib.state.get("wheel_pick_mode") == "release":
                        self._wheel_select_release()
                    self._wheel_release()
                self._ptt_prev_down = down
            else:
                if wheel_down and not self._wheel_prev_down:
                    self._wheel_consumed = False
                    self._wheel_open()
                elif not wheel_down and self._wheel_prev_down:
                    if self.wheel_open and self.lib.state.get("wheel_pick_mode") == "release":
                        self._wheel_select_release()
                    self._wheel_release()
                if voice_down and not self._voice_prev_down:
                    if not self._trigger_preselected():
                        self._set_status("还没有预选语音：先按轮盘键选择", "info")
                elif not voice_down and self._voice_prev_down:
                    if self._wheel_clip_sid or self._media_state:
                        self._wheel_release()
                self._wheel_prev_down = wheel_down
                self._voice_prev_down = voice_down
                self._ptt_prev_down = wheel_down

            if wheel_down and not self._wheel_consumed and self.wheel_open and self.overlay is not None:
                # 数字键 1-8（上升沿）；键盘选盘模式也走这里
                n_slices = len(self.overlay.slices()) if self.overlay is not None else 0
                for i in range(1, min(9, n_slices) + 1):
                    vk = KEY_VK[str(i)]
                    cur = bool(self._u32.GetAsyncKeyState(vk) & 0x8000)
                    if cur and not self._wheel_prev_num.get(i, False):
                        self._wheel_select(i - 1)
                        break
                    self._wheel_prev_num[i] = cur
                if self.wheel_open:
                    pick_mode = self.lib.state.get("wheel_pick_mode", "dwell")
                    if pick_mode == "keyboard":
                        self.overlay.set_progress(0.0)
                    else:
                        now = time.time()
                        hov, dock_hov = self._wheel_hover_now()
                        key = (hov, dock_hov)
                        if key != getattr(self, "_wheel_hover_key", None):
                            self._wheel_hover = hov
                            self._dock_hover = dock_hov
                            self._wheel_hover_key = key
                            self._wheel_dwell_start = now if (hov is not None or dock_hov is not None) else 0.0
                            self.overlay.set_hover(hov)
                            if self.dock is not None:
                                self.dock.set_hover(dock_hov)
                            self.overlay.set_progress(0.0)
                        elif pick_mode == "release":
                            self.overlay.set_progress(0.0)
                        elif hov is not None or dock_hov is not None:
                            dwell_s = max(0.05, float(self.lib.state.get("wheel_dwell_ms", 900) or 900) / 1000.0)
                            frac = min(1.0, (now - self._wheel_dwell_start) / dwell_s)
                            self.overlay.set_progress(frac)
                            if frac >= 1.0:
                                if dock_hov is not None:
                                    self._wheel_select_dock(dock_hov)
                                else:
                                    self._wheel_select(hov)
                        else:
                            self.overlay.set_progress(0.0)
            if self._media_state and time.time() - self._last_media_flag > 1.0:
                self._touch_media_yield()
        except Exception:
            _log("转盘 tick 异常: " + traceback.format_exc())
        try:
            self.win.after(20, self._ptt_tick)
        except Exception:
            pass

    # ---------- 语音包搜索 / 收藏 / 最近 ----------
    def _wave_scope(self, points=150):
        """实时示波器数据：返回 (左声道采样, 右声道采样)，取最近约 45ms（-1..1）。"""
        try:
            sid = getattr(self, "_playing", None)
            if sid:
                with self._pcm_lock:
                    pcm = self._pcm.get(sid)
                if pcm is not None:
                    try:
                        frames, _total = self.player.progress()
                    except Exception:
                        frames = 0
                    data = self._scope_from_pcm(pcm, frames, points)
                    if data is not None:
                        return data
            psid = getattr(self, "_preview_sid", None)
            dur = float(getattr(self, "_preview_dur", 0.0) or 0.0)
            if psid and dur > 0.0:
                elapsed = time.time() - float(getattr(self, "_preview_t0", 0.0) or 0.0)
                if 0.0 <= elapsed <= dur + 0.25:
                    with self._pcm_lock:
                        pcm = self._pcm.get(psid)
                    if pcm is not None:
                        data = self._scope_from_pcm(pcm, elapsed * float(RATE), points)
                        if data is not None:
                            return data
                else:
                    self._preview_sid = None
        except Exception:
            pass
        return None

    def _scope_from_pcm(self, pcm, frames, points=150):
        """取播放头附近最近约 45ms 的真实采样，按声道返回 -1..1 的列表。"""
        try:
            n = len(pcm)
            if n < 16:
                return None
            end = max(0, min(n, int(frames)))
            start = max(0, end - int(float(RATE) * 0.045))
            if end - start < 16:
                return None
            seg = pcm[start:end]
            if getattr(seg, "ndim", 1) > 1:
                left = seg[:, 0]
                right = seg[:, 1] if seg.shape[1] > 1 else left
            else:
                left = right = seg
            step = max(1, len(left) // int(points))
            count = int(points)
            lseq = left[::step][:count]
            rseq = right[::step][:count]
            if hasattr(lseq, "astype"):
                lvals = (lseq.astype("float64") / 32768.0).tolist()
                rvals = (rseq.astype("float64") / 32768.0).tolist()
            else:
                lvals = [float(v) / 32768.0 for v in lseq]
                rvals = [float(v) / 32768.0 for v in rseq]
            if not lvals or not rvals:
                return None
            return lvals, rvals
        except Exception:
            return None

    def _wheel_membership_colors(self):
        """Return {sound_id: highlight_color} for sounds placed in any wheel."""
        presets = self.lib.state.get("wheel_presets") or []
        active = self.lib.state.get("wheel_preset") or ""
        ordered = sorted(presets, key=lambda p: 0 if p.get("id") == active else 1)
        try:
            all_ids = [s.get("id") for s in self.lib.list_files() if s.get("id")]
        except Exception:
            all_ids = []
        colors = {}
        for preset in ordered:
            try:
                # 自动（跟随库存）模式把库存全部排进转盘；手动模式只看实际格位。
                if preset.get("mode") == "manual":
                    sids = wheel_model.cell_sids(preset)
                else:
                    sids = all_ids
            except Exception:
                continue
            color = preset.get("highlight_color") or ON
            for sid in sids:
                if sid and sid not in colors:
                    colors[sid] = color
        return colors

    def _apply_tile_glow(self):
        try:
            colors = self._wheel_membership_colors()
        except Exception:
            colors = {}
        for sid, tile in list(getattr(self, "_tiles", {}).items()):
            card = tile.get("card")
            fn = getattr(card, "set_glow", None)
            if fn is not None:
                try:
                    fn(colors.get(sid))
                except Exception:
                    pass

    def _glow_tick(self):
        self._glow_job = None
        if getattr(self, "_closing", False):
            return
        try:
            self._glow_phase = (self._glow_phase + 0.34) % (2.0 * math.pi)
            now = time.time()
            # 只更新视口内的卡片；滚动期间暂停发光动画，避免大量画布重绘造成卡顿/残影
            if now - getattr(self, "_library_scroll_ts", 0.0) >= 0.28:
                try:
                    canvas = self.canvas
                    cy0 = canvas.winfo_rooty()
                    cy1 = cy0 + canvas.winfo_height()
                    shown = bool(canvas.winfo_ismapped())
                except Exception:
                    shown = False
                if shown:
                    for tile in list(getattr(self, "_tiles", {}).values()):
                        card = tile.get("card")
                        fn = getattr(card, "set_glow_phase", None)
                        if fn is None:
                            continue
                        try:
                            if not card.winfo_ismapped():
                                continue
                            y = card.winfo_rooty()
                            if y + card.winfo_height() < cy0 or y > cy1:
                                continue
                            fn(self._glow_phase)
                        except Exception:
                            pass
            if now - getattr(self, "_wheel_lib_scroll_ts", 0.0) >= 0.28:
                try:
                    canvas = self.wheel_lib_canvas
                    cy0 = canvas.winfo_rooty()
                    cy1 = cy0 + canvas.winfo_height()
                    shown = bool(canvas.winfo_ismapped())
                except Exception:
                    shown = False
                if shown:
                    for _sid, card in list(getattr(self, "_wheel_lib_cards", []) or []):
                        fn = getattr(card, "set_glow_phase", None)
                        if fn is None:
                            continue
                        try:
                            if not card.winfo_ismapped():
                                continue
                            y = card.winfo_rooty()
                            if y + card.winfo_height() < cy0 or y > cy1:
                                continue
                            fn(self._glow_phase)
                        except Exception:
                            pass
            if not getattr(self, "_closing", False):
                self._glow_job = self.win.after(90, self._glow_tick)
        except Exception:
            pass

    def _note_library_scroll(self):
        self._library_scroll_ts = time.time()

    def _library_visible_sounds(self):
        try:
            items = filter_sounds(
                self.lib.list_files(),
                query=getattr(self, "_library_search", ""),
                mode=getattr(self, "_library_filter_mode", "all"),
                recent_ids=self.lib.state.get("recent_sounds") or [])
        except Exception:
            items = self.lib.list_files()
        try:
            return self._sort_library_sounds(items)
        except Exception:
            return items

    def _sort_library_sounds(self, items):
        mode = getattr(self, "_library_sort", "default")
        if mode == "name_asc":
            return sorted(items, key=lambda s: str(s.get("name", "")).lower())
        if mode == "name_desc":
            return sorted(items, key=lambda s: str(s.get("name", "")).lower(), reverse=True)
        if mode == "recent":
            order = {sid: i for i, sid in enumerate(self.lib.state.get("recent_sounds") or [])}
            return sorted(items, key=lambda s: order.get(s.get("id"), 10 ** 6))
        if mode == "newest":
            return list(reversed(items))
        return items

    def _sort_short_label(self):
        for key, _label, short in LIBRARY_SORT_OPTIONS:
            if key == getattr(self, "_library_sort", "default"):
                return short
        return "默认"

    def _open_sort_menu(self):
        try:
            menu = getattr(self, "_sort_menu", None)
            if menu is None:
                menu = tk.Menu(self.win, tearoff=0, bg=CARD2, fg=TEXT,
                               activebackground=ON, activeforeground="#ffffff",
                               bd=0, relief="flat", font=("Microsoft YaHei UI", 9))
                self._sort_menu = menu
            menu.delete(0, "end")
            for key, label, _short in LIBRARY_SORT_OPTIONS:
                menu.add_radiobutton(label=label, variable=self._sort_var, value=key,
                                     command=lambda k=key: self._set_library_sort(k))
            x = self.btn_sort.winfo_rootx()
            y = self.btn_sort.winfo_rooty() + self.btn_sort.winfo_height() + 2
            menu.tk_popup(x, y)
            menu.grab_release()
        except Exception:
            pass

    def _set_library_sort(self, key):
        keys = [k for k, _l, _s in LIBRARY_SORT_OPTIONS]
        if key not in keys:
            key = "default"
        self._library_sort = key
        try:
            self._sort_var.set(key)
        except Exception:
            pass
        try:
            with self.lib._lock:
                self.lib.state["library_sort"] = key
                self.lib.save()
        except Exception:
            pass
        try:
            self.btn_sort.configure(text="排序：" + self._sort_short_label())
        except Exception:
            pass
        self._apply_library_filter()

    # ---------- 多选删除 ----------
    def _toggle_select_mode(self):
        self._select_mode = not bool(getattr(self, "_select_mode", False))
        if not self._select_mode:
            self._selected_ids.clear()
        try:
            self.btn_select_mode.configure(text=("退出多选" if self._select_mode else "多选"))
        except Exception:
            pass
        for sid in list(getattr(self, "_tiles", {}).keys()):
            tile = self._tiles.get(sid)
            chk = tile.get("check") if tile else None
            if chk is not None:
                try:
                    if self._select_mode:
                        chk.pack(side="left", padx=(8, 0))
                    else:
                        chk.pack_forget()
                except Exception:
                    pass
            self._style_tile(sid)
        try:
            if self._select_mode:
                self.select_bar.pack(fill="x", pady=(6, 0))
            else:
                self.select_bar.pack_forget()
        except Exception:
            pass
        self._update_select_bar()
        if self._select_mode:
            self._set_status("多选模式：点卡片勾选，删除选中后音频文件仍保留在 语音包/ 文件夹", "info")
        else:
            self._set_status("已退出多选模式", "info")

    def _toggle_tile_selection(self, sid):
        if not getattr(self, "_select_mode", False):
            return
        if sid in self._selected_ids:
            self._selected_ids.discard(sid)
        else:
            self._selected_ids.add(sid)
        self._style_tile(sid)
        self._update_select_bar()

    def _select_all_visible(self):
        if not getattr(self, "_select_mode", False):
            return
        for snd in self._library_visible_sounds():
            sid = snd.get("id")
            if sid:
                self._selected_ids.add(sid)
        for sid in list(getattr(self, "_tiles", {}).keys()):
            self._style_tile(sid)
        self._update_select_bar()

    def _clear_selection(self):
        self._selected_ids.clear()
        for sid in list(getattr(self, "_tiles", {}).keys()):
            self._style_tile(sid)
        self._update_select_bar()

    def _update_select_bar(self):
        try:
            n = len(getattr(self, "_selected_ids", set()))
            self.select_info_lbl.configure(text="已选 %d 个" % n)
            self.btn_delete_selected.configure(text=("删除选中 (%d)" % n if n else "删除选中"))
        except Exception:
            pass

    def _delete_selected(self):
        ids = list(getattr(self, "_selected_ids", set()))
        if not ids:
            return
        try:
            if not messagebox.askyesno(
                    "批量删除语音包",
                    "从列表里移除选中的 %d 个语音包？\n（音频文件仍保留在 语音包/ 文件夹）" % len(ids),
                    parent=self.win):
                return
        except Exception:
            return
        removed = 0
        for sid in ids:
            try:
                if not self.lib.remove_sound(sid):
                    continue
                with self._pcm_lock:
                    self._pcm.pop(sid, None)
                    self._futures.pop(sid, None)
                    self._decode_errors.pop(sid, None)
                if self._playing == sid:
                    try:
                        self.player.stop()
                    except Exception:
                        pass
                removed += 1
            except Exception:
                continue
        self._selected_ids.clear()
        self._rebuild_grid()
        self._register_hotkeys()
        self._update_select_bar()
        self._set_status("已移除 %d 个语音包" % removed, "info" if removed else "warn")

    def _remove_sounds_batch(self, ids):
        """Remove list entries for several sounds; audio files stay on disk."""
        removed = 0
        for sid in list(ids or []):
            try:
                if not self.lib.remove_sound(sid):
                    continue
                with self._pcm_lock:
                    self._pcm.pop(sid, None)
                    self._futures.pop(sid, None)
                    self._decode_errors.pop(sid, None)
                if self._playing == sid:
                    try:
                        self.player.stop()
                    except Exception:
                        pass
                removed += 1
            except Exception:
                continue
        if removed and getattr(self, "_selected_ids", None):
            self._selected_ids.difference_update(set(ids or []))
        return removed

    def _batch_rename_sounds(self, changes):
        """Apply {sound_id: new_name} in one save; returns how many changed."""
        changed = 0
        try:
            with self.lib._lock:
                by_id = {s.get("id"): s for s in (self.lib.state.get("sounds") or [])}
                for sid, new_name in (changes or {}).items():
                    snd = by_id.get(sid)
                    nm = str(new_name or "").strip()[:MAX_SOUND_NAME]
                    if snd is None or not nm or snd.get("name") == nm:
                        continue
                    snd["name"] = nm
                    changed += 1
                if changed:
                    self.lib.save()
        except Exception:
            return 0
        return changed

    def _after_name_cleanup(self):
        self._rebuild_grid()
        try:
            self._register_hotkeys()
        except Exception:
            pass

    def _open_name_cleanup(self):
        try:
            NameCleanupDialog(self)
        except Exception:
            _log("打开整理名称窗口失败: " + traceback.format_exc())

    def _refresh_library_filter_buttons(self):
        for mode, btn in getattr(self, "filter_btns", {}).items():
            active = (mode == getattr(self, "_library_filter_mode", "all"))
            try:
                btn.configure(bg=(ON if active else CARD2),
                              fg=("#ffffff" if active else SUB),
                              activebackground=(ON_HOVER if active else CARD2))
            except Exception:
                pass

    def _on_library_search_changed(self, *args):
        job = getattr(self, "_library_search_job", None)
        if job is not None:
            try:
                self.win.after_cancel(job)
            except Exception:
                pass
        try:
            self._library_search_job = self.win.after(120, self._apply_library_search_entry)
        except Exception:
            self._library_search_job = None

    def _apply_library_search_entry(self):
        self._library_search_job = None
        try:
            self._library_search = self.search_var.get().strip()
        except Exception:
            self._library_search = ""
        self._apply_library_filter()

    def _apply_library_filter(self):
        try:
            if getattr(self, "_selected_ids", None):
                self._selected_ids.clear()
                self._update_select_bar()
            self._rebuild_grid()
            if hasattr(self, "canvas"):
                self.canvas.yview_moveto(0.0)
        except Exception:
            pass

    def _clear_library_search(self):
        try:
            self.search_var.set("")
        except Exception:
            self._library_search = ""
        job = getattr(self, "_library_search_job", None)
        if job is not None:
            try:
                self.win.after_cancel(job)
            except Exception:
                pass
            self._library_search_job = None
        self._library_search = ""
        self._apply_library_filter()
        try:
            self.search_entry.focus_set()
        except Exception:
            pass
        return "break"

    def _reset_library_filter(self):
        self._library_filter_mode = "all"
        self._library_search = ""
        try:
            self.search_var.set("")
        except Exception:
            pass
        job = getattr(self, "_library_search_job", None)
        if job is not None:
            try:
                self.win.after_cancel(job)
            except Exception:
                pass
            self._library_search_job = None
        self._refresh_library_filter_buttons()
        self._apply_library_filter()

    def _set_library_filter(self, mode):
        if mode not in ("all", "favorite", "recent"):
            mode = "all"
        self._library_filter_mode = mode
        self._refresh_library_filter_buttons()
        self._apply_library_filter()

    def _update_library_count(self, shown, total):
        try:
            if getattr(self, "_library_search", "") or getattr(self, "_library_filter_mode", "all") != "all":
                self.search_count_lbl.configure(text="找到 %d / %d" % (shown, total))
            else:
                self.search_count_lbl.configure(text="共 %d 个" % total)
        except Exception:
            pass

    def _toggle_favorite(self, sid):
        snd = self.lib.get_sound(sid)
        if not snd:
            return
        new = not bool(snd.get("favorite", False))
        self.lib.update_sound(sid, favorite=new)
        self._set_status(("已收藏" if new else "已取消收藏") + "「%s」" % snd.get("name", ""), "info")
        self._apply_library_filter()

    # ---------- 音效网格 ----------
    def _rebuild_grid(self):
        for child in self.inner.winfo_children():
            try:
                child.destroy()
            except Exception:
                pass
        self._tiles = {}
        sounds = self.lib.list_files()
        visible = self._library_visible_sounds()
        st = self.lib.get()
        self._sounds_by_id = {s["id"]: dict(s) for s in sounds}
        self._volume = st["volume"]
        self._monitor_volume = st.get("monitor_volume", self._volume)
        self._preview_volume = st.get("preview_volume", self._volume)
        self._update_volume_labels()

        if not sounds:
            wrap = tk.Frame(self.inner, bg=BG)
            cols = self._library_cols_for_width(self.canvas.winfo_width())
            wrap.grid(row=0, column=0, columnspan=cols, pady=(42, 16))
            empty_img = load_icon("app_64.png", 56)
            if empty_img is not None:
                tk.Label(wrap, image=empty_img, bg=BG).pack()
            tk.Label(wrap, text="还没有语音包", bg=BG, fg=TEXT,
                     font=("Microsoft YaHei UI", 14, "bold")).pack(pady=(12, 6))
            tk.Label(wrap, text="导入 mp3 / wav / flac / ogg，点一下卡片就能在游戏里播放。\n"
                                "点卡片右上角的铅笔，可以设置快捷键和单独音量。",
                     bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 9),
                     justify="center").pack()
            self._btn(wrap, "添加第一段音频", self._add_files, accent=True,
                      icon="plus").pack(pady=(16, 0))
        elif not visible:
            cols = self._library_cols_for_width(self.canvas.winfo_width())
            wrap = tk.Frame(self.inner, bg=BG)
            wrap.grid(row=0, column=0, columnspan=cols, pady=(42, 16))
            empty_img = load_icon("music.png", 56)
            if empty_img is not None:
                tk.Label(wrap, image=empty_img, bg=BG).pack()
            tk.Label(wrap, text="没有匹配的语音包", bg=BG, fg=TEXT,
                     font=("Microsoft YaHei UI", 14, "bold")).pack(pady=(12, 6))
            tk.Label(wrap, text="换个关键词，或者清空搜索 / 筛选后查看全部语音包。",
                     bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 9)).pack()
            self._btn(wrap, "清空搜索和筛选", self._reset_library_filter, accent=True,
                      icon="refresh").pack(pady=(16, 0))
        else:
            cols = self._library_cols_for_width(self.canvas.winfo_width())
            for idx, snd in enumerate(visible):
                r, c = divmod(idx, cols)
                self._make_tile(r, c, snd)
        self._grid_cols = cols
        self._configure_library_columns(cols)
        self._sync_library_scrollregion(getattr(self, "_last_canvas_width", None))
        self._apply_tile_glow()
        self._update_library_count(len(visible), len(sounds))
        self._update_head_state()
        try:
            self._refresh_wheel_editor()
        except Exception:
            pass
        try:
            self._attach_tooltips()
        except Exception:
            _log("悬停提示挂载失败: " + traceback.format_exc())

    def _make_tile(self, row, col, snd):
        sid = snd["id"]
        if RoundedCard is not None:
            card = RoundedCard(self.inner, bg=BG, fill=CARD, border=LINE, radius=18)
            host = card.body
        else:
            card = tk.Frame(self.inner, bg=CARD, highlightthickness=1, highlightbackground=LINE,
                            cursor="hand2")
            host = card
        card.configure(cursor="hand2")
        card.grid(row=row, column=col, sticky="nsew", padx=6, pady=6)
        top = tk.Frame(host, bg=CARD)
        top.pack(fill="x", padx=14, pady=(12, 0))
        hk_active = bool(snd.get("hotkey")) and bool(self.lib.state.get("sound_hotkeys_on", True))
        badge = tk.Label(top, text=pretty_hotkey(snd.get("hotkey")),
                         bg=ON_DIM if hk_active else OFF,
                         fg=ON_TX if hk_active else MUTED,
                         font=("Microsoft YaHei UI", 8, "bold"), padx=8, pady=3)
        badge.pack(side="left")
        check = tk.Label(top, text="○", bg=CARD, fg=MUTED,
                         font=("Microsoft YaHei UI", 8, "bold"), padx=4, pady=2)
        edit_img = load_icon("edit.png", 16)
        edit = tk.Label(top, image=edit_img, bg=CARD, cursor="hand2", padx=4, pady=2) \
            if edit_img is not None else tk.Label(top, text="✎", bg=CARD, fg=MUTED,
                                                  font=("Segoe UI Symbol", 10), cursor="hand2", padx=4)
        edit.pack(side="right")
        edit.bind("<Button-1>", lambda e, i=sid: self._tile_action(i, "edit"))
        del_img = load_icon("trash.png", 16)
        delete = tk.Label(top, image=del_img, bg=CARD, cursor="hand2", padx=4, pady=2) \
            if del_img is not None else tk.Label(top, text="×", bg=CARD, fg=ERR_C,
                                                  font=("Segoe UI Symbol", 12),
                                                  cursor="hand2", padx=4)
        delete.pack(side="right", padx=(0, 2))
        delete.bind("<Button-1>", lambda e, i=sid: self._tile_action(i, "delete"))
        star = tk.Label(top, text=("★" if snd.get("favorite") else "☆"), bg=CARD,
                        fg=(WARN_C if snd.get("favorite") else MUTED),
                        font=("Segoe UI Symbol", 12), cursor="hand2", padx=4, pady=0)
        star.pack(side="right", padx=(0, 2))
        star.bind("<Button-1>", lambda e, i=sid: self._tile_action(i, "favorite"))

        name = tk.Label(host, text=snd.get("name", ""), bg=CARD, fg=TEXT,
                        font=("Microsoft YaHei UI", 12, "bold"), anchor="w", justify="left",
                        wraplength=220)
        name.pack(fill="x", padx=14, pady=(9, 0))
        sub = tk.Label(host, text=self._sub_text(snd), bg=CARD, fg=MUTED,
                       font=("Microsoft YaHei UI", 8), anchor="w")
        sub.pack(fill="x", padx=14, pady=(3, 12))

        if getattr(self, "_select_mode", False):
            try:
                check.pack(side="left", padx=(8, 0))
            except Exception:
                pass
        tile = {"card": card, "body": host, "top": top, "badge": badge, "check": check,
                "name": name, "sub": sub, "edit": edit, "delete": delete, "star": star}
        self._tiles[sid] = tile
        for w in (card, host, top, badge, name, sub, check):
            w.bind("<Button-1>", lambda e, i=sid: self._tile_primary(i))
            w.bind("<Double-Button-1>", lambda e, i=sid: self._tile_secondary(i))
        self._style_tile(sid)

    def _tile_primary(self, sid):
        if getattr(self, "_select_mode", False):
            self._toggle_tile_selection(sid)
        else:
            self._play_sound(sid)

    def _tile_secondary(self, sid):
        if getattr(self, "_select_mode", False):
            return
        self._rename_sound(sid)

    def _tile_action(self, sid, action):
        if getattr(self, "_select_mode", False):
            self._toggle_tile_selection(sid)
            return
        if action == "edit":
            self._edit_sound(sid)
        elif action == "delete":
            self._remove_sound(sid)
        elif action == "favorite":
            self._toggle_favorite(sid)

    def _sub_text(self, snd):
        sid = snd["id"]
        pcm = self._pcm.get(sid)
        if sid in self._decode_errors:
            return "解码失败 · 点右上角铅笔查看"
        if pcm is not None:
            secs = len(pcm) / float(RATE)
            extra = "" if abs(float(snd.get("gain", 1.0)) - 1.0) < 0.01 else " · 音量 %d%%" % round(float(snd.get("gain", 1.0)) * 100)
            return "%.1f 秒 · 点击播放%s" % (secs, extra)
        return "准备中… · 点击播放"

    def _style_tile(self, sid):
        t = self._tiles.get(sid)
        if not t:
            return
        playing = (self._playing == sid)
        bgc = PLAY_BG if playing else CARD
        for w in (t.get("body"), t["top"], t["name"], t["sub"], t["edit"],
                  t.get("delete"), t.get("star"), t.get("check")):
            if w is None:
                continue
            try:
                w.configure(bg=bgc)
            except Exception:
                pass
        if hasattr(t["card"], "set_colors"):
            t["card"].set_colors(fill=bgc, border=(ON if playing else LINE))
        else:
            t["card"].configure(bg=bgc, highlightbackground=(ON if playing else LINE),
                                highlightthickness=(2 if playing else 1))
        hk_on = bool(self.lib.state.get("sound_hotkeys_on", True))
        hk_active = hk_on and bool(self._sounds_by_id.get(sid, {}).get("hotkey"))
        t["badge"].configure(bg=(ON if playing else (ON_DIM if hk_active else OFF)),
                             fg=("#ffffff" if playing else (ON_TX if hk_active else MUTED)))
        t["name"].configure(fg=("#ffffff" if playing else TEXT))
        fav = bool(self._sounds_by_id.get(sid, {}).get("favorite"))
        try:
            t["star"].configure(bg=bgc, fg=(WARN_C if fav else MUTED),
                                text=("★" if fav else "☆"))
        except Exception:
            pass
        chk = t.get("check")
        if chk is not None and getattr(self, "_select_mode", False):
            sel = sid in getattr(self, "_selected_ids", set())
            try:
                chk.configure(text=("✓ 已选" if sel else "○"),
                              fg=("#ffffff" if sel else MUTED),
                              bg=(ON if sel else bgc))
            except Exception:
                pass

    def _update_head_state(self):
        sounds = self.lib.list_files()
        n = len(sounds)
        if not np or not sd:
            self.head_state.configure(text="缺少依赖（sounddevice / numpy）", fg=ERR_C)
        elif not decode_backend_ok():
            self.head_state.configure(text="缺少音频解码组件", fg=ERR_C)
        elif self._hotkey_errors:
            self.head_state.configure(text="%d 个音效 · 快捷键异常 %d" % (n, len(self._hotkey_errors)), fg=WARN_C)
        elif not self.lib.state.get("sound_hotkeys_on", True):
            self.head_state.configure(text="%d 个音效 · 语音包快捷键已关（转盘可用）" % n, fg=MUTED)
        else:
            self.head_state.configure(text="%d 个音效 · 快捷键就绪" % n, fg=MUTED)

    # ---------- 解码与播放 ----------
    def _preload_all(self):
        for snd in self.lib.list_files():
            self._submit_decode(snd)

    def _submit_decode(self, snd):
        sid = snd["id"]
        if np is None or not decode_backend_ok():
            return
        with self._pcm_lock:
            if sid in self._pcm or sid in self._futures:
                return
            fut = self._executor.submit(decode_audio, self.lib.resolve(snd))
            self._futures[sid] = fut
        fut.add_done_callback(lambda f, sid=sid: self._finish_decode(sid, f))

    def _finish_decode(self, sid, fut):
        err = None
        pcm = None
        try:
            pcm = fut.result()
        except Exception as exc:
            err = str(exc)
        with self._pcm_lock:
            self._futures.pop(sid, None)
            if err is None and pcm is not None:
                self._pcm[sid] = pcm
                self._decode_errors.pop(sid, None)
            elif err:
                self._decode_errors[sid] = err
        self._ui_q.put(("decode", sid, err))

    def _after_decode_ui(self, sid, err):
        t = self._tiles.get(sid)
        snd = self._sounds_by_id.get(sid) or self.lib.get_sound(sid)
        if snd and t:
            t["sub"].configure(text=self._sub_text(snd), fg=(ERR_C if err else MUTED))
        if err:
            _log("解码失败 %s: %s" % (sid, err))
            self._set_status("解码失败：" + err, "warn")

    def _pcm_for(self, snd):
        sid = snd["id"]
        with self._pcm_lock:
            pcm = self._pcm.get(sid)
            fut = self._futures.get(sid)
            err = self._decode_errors.get(sid)
        if pcm is not None:
            return pcm
        if err:
            raise RuntimeError(err)
        if fut is None:
            if np is None:
                raise RuntimeError("缺少 numpy")
            fut = self._executor.submit(decode_audio, self.lib.resolve(snd))
            with self._pcm_lock:
                self._futures[sid] = fut
            fut.add_done_callback(lambda f, sid=sid: self._finish_decode(sid, f))
        try:
            pcm = fut.result(timeout=60)
        except Exception as exc:
            raise RuntimeError(str(exc))
        with self._pcm_lock:
            self._pcm[sid] = pcm
        return pcm

    def _preview_sound(self, sid, gain_override=None):
        """Local-only preview (编辑/裁剪试听), using preview_volume."""
        if sd is None or np is None:
            self._set_status("缺少音频输出库，无法试听", "warn")
            return False
        snd = self.lib.get_sound(sid)
        if not snd:
            return False
        try:
            pcm = self._pcm_for(snd)
            own = float(snd.get("gain", 1.0)) if gain_override is None else float(gain_override)
            gain = own * float(self._preview_volume)
            device = self._device_by_name.get(self.mon_var.get())
            try:
                sd.stop()
            except Exception:
                pass
            data = pcm.astype(np.float32) * (gain / 32768.0)
            sd.play(data, samplerate=RATE, device=device)
            try:
                self._preview_sid = sid
                self._preview_t0 = time.time()
                self._preview_dur = float(len(pcm)) / float(RATE)
                self._preview_gain = float(gain)
            except Exception:
                pass
            self._set_status("试听：%s（试听音量 %d%%）" % (snd.get("name", ""), round(self._preview_volume * 100)), "info")
            return len(pcm) / float(RATE)
        except Exception as exc:
            self._set_status("试听失败：" + str(exc)[:60], "warn")
            return False

    def _stop_preview_sound(self):
        self._preview_sid = None
        if sd is not None:
            try:
                sd.stop()
            except Exception:
                pass

    def _seek_preview_to(self, seconds):
        """Restart the local preview from ``seconds`` so the playbar can seek."""
        sid = getattr(self, "_preview_sid", None)
        if not sid or sd is None or np is None:
            return False
        snd = self._sounds_by_id.get(sid) or self.lib.get_sound(sid)
        if not snd:
            return False
        try:
            pcm = self._pcm_for(snd)
            dur = len(pcm) / float(RATE)
            seconds = max(0.0, min(float(seconds), max(0.0, dur - 0.05)))
            offset = int(seconds * RATE)
            gain = float(getattr(self, "_preview_gain", 0.0) or 0.0)
            if gain <= 0.0:
                gain = float(snd.get("gain", 1.0)) * float(self._preview_volume)
            device = self._device_by_name.get(self.mon_var.get())
            data = pcm.astype(np.float32) * (gain / 32768.0)
            try:
                sd.stop()
            except Exception:
                pass
            sd.play(data[offset:], samplerate=RATE, device=device)
            self._preview_t0 = time.time() - seconds
            self._preview_dur = dur
            return True
        except Exception:
            return False

    def _play_sound(self, sid, from_thread=False, gain_override=None):
        snd = self._sounds_by_id.get(sid) or self.lib.get_sound(sid)
        if not snd:
            return
        try:
            pcm = self._pcm_for(snd)
            own = float(snd.get("gain", 1.0)) if gain_override is None else float(gain_override)
            self.player.play(sid, pcm, own)
            self._last_clip_sid = sid
            try:
                with self.lib._lock:
                    recent = [x for x in (self.lib.state.get("recent_sounds") or []) if x != sid]
                    recent.insert(0, sid)
                    self.lib.state["recent_sounds"] = recent[:30]
                    self.lib.save()
                if (getattr(self, "_library_filter_mode", "all") == "recent"
                        and not from_thread):
                    try:
                        self.win.after(250, self._apply_library_filter)
                    except Exception:
                        pass
            except Exception:
                pass
            if not from_thread:
                self._set_status("▶ " + snd.get("name", ""), "ok")
        except Exception as exc:
            msg = "播放失败（%s）：%s" % (snd.get("name", ""), exc)
            _log(msg)
            if from_thread:
                self._msg_q.put((msg, "err"))
            else:
                self._set_status(msg, "err")

    def _trigger_from_thread(self, sid):
        self._play_sound(sid, from_thread=True)

    def _stop_play(self):
        self.player.stop(fade_ms=self._stop_fade_ms())
        # 同时停掉编辑/转盘试听（本机试听走 sd.play，不经过 AudioPlayer）。
        try:
            self._stop_preview_sound()
        except Exception:
            pass
        try:
            if hasattr(self, "_reset_wheel_preview_ui"):
                self._reset_wheel_preview_ui()
        except Exception:
            pass
        self._preselected = None
        self._update_pre_label()
        self._set_status("已停止", "info")

    # ---------- 快捷键 ----------
    def _on_sound_hotkeys_toggle(self):
        on = bool(self.snd_hk_on.get())
        self.lib.state["sound_hotkeys_on"] = on
        self.lib.save()
        try:
            if hasattr(self, "snd_hk_lbl"):
                self.snd_hk_lbl.configure(fg=(TEXT if on else MUTED))
        except Exception:
            pass
        try:
            for sid in list(getattr(self, "_tiles", {}).keys()):
                self._style_tile(sid)
        except Exception:
            pass
        self._register_hotkeys()
        if on:
            self._set_status("语音包快捷键已开启；转盘与停止键照常可用", "ok")
        else:
            self._set_status("语音包快捷键已关闭；转盘和停止键仍可用", "info")

    def _register_hotkeys(self):
        sounds = self.lib.list_files()
        stop_hk = self.lib.state.get("stop_hotkey") or DEFAULT_STOP_HOTKEY
        sound_hk_on = bool(self.lib.state.get("sound_hotkeys_on", True))
        wheel_open_hk = (self.wheel_open_key
                         if (self.wheel_open_key and self.wheel_open_key != self.ptt_key) else "")
        used = {}
        errors = []
        bindings = []
        if sound_hk_on:
            for snd in sounds:
                hk = snd.get("hotkey") or ""
                if not hk:
                    continue
                if parse_hotkey(hk) is None:
                    errors.append("%s：无效快捷键 %s" % (snd.get("name"), hk))
                    continue
                if hk in used or hk == stop_hk or hk == wheel_open_hk:
                    errors.append("%s：快捷键 %s 冲突" % (snd.get("name"), pretty_hotkey(hk)))
                    continue
                used[hk] = snd["id"]
                bindings.append(("s:" + snd["id"], hk,
                                 lambda sid=snd["id"]: self._trigger_from_thread(sid)))
        if parse_hotkey(stop_hk):
            bindings.append(("stop", stop_hk, self._stop_from_thread))
        switch_hk = self.lib.state.get("wheel_switch_hotkey") or ""
        if switch_hk:
            if parse_hotkey(switch_hk) is None:
                errors.append("切换转盘：无效快捷键 %s" % switch_hk)
            elif (switch_hk in used or switch_hk == stop_hk or switch_hk == self.ptt_key
                  or switch_hk == wheel_open_hk
                  or switch_hk == (self.lib.state.get("replay_hotkey") or "__________")):
                errors.append("切换转盘：快捷键 %s 冲突" % pretty_hotkey(switch_hk))
            else:
                used[switch_hk] = "wheel_switch"
                bindings.append(("wheel_switch", switch_hk, self._wheel_switch_from_thread))
        replay_hk = self.lib.state.get("replay_hotkey") or ""
        if replay_hk:
            if parse_hotkey(replay_hk) is None:
                errors.append("重播上次：无效快捷键 %s" % replay_hk)
            elif (replay_hk in used or replay_hk == stop_hk or replay_hk == self.ptt_key
                  or replay_hk == wheel_open_hk):
                errors.append("重播上次：快捷键 %s 冲突" % pretty_hotkey(replay_hk))
            else:
                used[replay_hk] = "replay"
                bindings.append(("replay", replay_hk, self._replay_from_thread))
        self._hotkey_errors = errors
        if hasattr(self, "watcher"):
            self.watcher.set_bindings(bindings)
        if errors:
            self._set_status("快捷键：" + "；".join(errors[:2]), "warn")
        self._update_head_state()

    def _wheel_switch_from_thread(self):
        self._wheel_switch_requested = True

    def _wheel_picker_toggle(self):
        if self.wheel_open:
            return
        try:
            self._hide_size_preview()
        except Exception:
            pass
        if self._preset_picker_open:
            self._preset_picker_open = False
            if self.overlay is not None:
                self.overlay.hide()
            self._set_status("已取消转盘选择", "info")
            return
        presets = self.lib.state.get("wheel_presets") or []
        enabled = [p for p in presets if p.get("enabled", True)] or presets
        if not enabled:
            self._set_status("没有可切换的转盘预设", "warn")
            return
        if self.overlay is None:
            self.overlay = WheelOverlay(self.win)
        if self.dock is not None:
            try:
                self.dock.hide()
            except Exception:
                pass
        active = self._wheel_active_preset()
        pages = wheel_model.build_preset_pages(enabled, int(active.get("sectors", 8)))
        dwell_ms = int(self.lib.state.get("wheel_dwell_ms", 900) or 900)
        self.overlay.show(pages, hint="选择", dwell_ms=dwell_ms,
                          style=self._wheel_style(active), picker=True, title="转盘选择")
        self._aim_reset()
        self._preset_picker_open = True
        self._wheel_open_time = time.time()
        self._wheel_hover = None
        self._wheel_hover_key = None
        self._wheel_dwell_start = 0.0
        self._wheel_prev_num = {}
        self._set_status("选择要切换到的转盘（悬停或按数字键）", "info")

    def _preset_picker_select(self, idx):
        if not self._preset_picker_open or self.overlay is None:
            return
        items = self.overlay.slices()
        if idx < 0 or idx >= len(items):
            return
        it = items[idx]
        kind = it.get("kind")
        if kind == "more":
            self.overlay.set_page(self.overlay.page + 1)
            self._wheel_hover = None
            self._wheel_dwell_start = 0.0
            return
        if kind != "preset":
            return
        pid = it.get("pid")
        presets = self.lib.state.get("wheel_presets") or []
        if not any(p.get("id") == pid for p in presets):
            return
        self.lib.state["wheel_preset"] = pid
        self.lib.save()
        self._preset_picker_open = False
        self.overlay.hide()
        self._wheel_hover = None
        self._refresh_wheel_editor()
        self._set_status("已切换到转盘：%s" % (it.get("label") or ""), "ok")

    def _preset_picker_tick(self):
        if not self._preset_picker_open or self.overlay is None:
            return
        try:
            n_slices = len(self.overlay.slices())
            for i in range(1, min(9, n_slices) + 1):
                vk = KEY_VK[str(i)]
                cur = bool(self._u32.GetAsyncKeyState(vk) & 0x8000)
                if cur and not self._wheel_prev_num.get(i, False):
                    self._preset_picker_select(i - 1)
                    break
                self._wheel_prev_num[i] = cur
            if not self._preset_picker_open:
                return
            now = time.time()
            aim = self._aim_poll()
            hov = None
            if now - getattr(self, "_wheel_open_time", 0.0) >= getattr(self, "_wheel_arm_delay", 0.35):
                items = self.overlay.slices()
                n = len(items)
                if n > 0 and aim is not None:
                    hov = self.overlay.item_at(aim[0], aim[1])
            if hov != self._wheel_hover:
                self._wheel_hover = hov
                self._wheel_dwell_start = now if hov is not None else 0.0
                self.overlay.set_hover(hov)
                self.overlay.set_progress(0.0)
            elif hov is not None:
                dwell_s = max(0.05, float(self.lib.state.get("wheel_dwell_ms", 900) or 900) / 1000.0)
                frac = min(1.0, (now - self._wheel_dwell_start) / dwell_s)
                self.overlay.set_progress(frac)
                if frac >= 1.0:
                    self._preset_picker_select(hov)
            else:
                self.overlay.set_progress(0.0)
        except Exception:
            _log("转盘选择 tick 异常: " + traceback.format_exc())

    def _stop_from_thread(self):
        try:
            self.player.stop(fade_ms=self._stop_fade_ms())
        except TypeError:
            self.player.stop()
        try:
            self._stop_preview_sound()
        except Exception:
            pass
        self._clear_preselect_requested = True
        self._msg_q.put(("已停止", "info"))

    def _pause_watcher(self, paused):
        if hasattr(self, "watcher"):
            self.watcher.set_paused(paused)

    def _capture_hotkey(self, parent, current, on_done, on_cancel):
        self._pause_watcher(True)

        def _done(combo):
            self._pause_watcher(False)
            on_done(combo)

        def _cancel():
            self._pause_watcher(False)
            if on_cancel:
                on_cancel()

        dlg = HotkeyCaptureDialog(parent, current, _done, _cancel)
        dlg.transient(parent.winfo_toplevel())
        return dlg

    def _change_stop_hotkey(self):
        def done(combo):
            cur_stop = self.lib.state.get("stop_hotkey")
            for snd in self.lib.list_files():
                if snd.get("hotkey") == combo:
                    self._set_status("该快捷键已被「%s」占用" % snd.get("name"), "warn")
                    return
            self.lib.state["stop_hotkey"] = combo
            self.lib.save()
            self.btn_stop_hk.configure(text="停止键：" + pretty_hotkey(combo))
            self._register_hotkeys()
            self._set_status("停止快捷键已设为 " + pretty_hotkey(combo), "ok")
        self._capture_hotkey(self.win, self.lib.state.get("stop_hotkey"), done, None)

    def _next_hotkey(self):
        used = {s.get("hotkey") for s in self.lib.list_files() if s.get("hotkey")}
        used.add(self.lib.state.get("stop_hotkey"))
        pool = ["ctrl+alt+%d" % i for i in range(1, 10)] + ["ctrl+alt+0"]
        pool += ["f%d" % i for i in range(1, 13)]
        for hk in pool:
            if hk not in used:
                return hk
        return ""

    # ---------- 导入 ----------
    def _add_files(self):
        files = filedialog.askopenfilenames(
            parent=self.win, title="选择要导入的音频（可多选）",
            filetypes=[("音频文件", " ".join("*" + e for e in AUDIO_EXT)), ("所有文件", "*.*")])
        if not files:
            return
        files = list(files)[:MAX_FILES_PER_IMPORT]
        self._import_paths(files)

    def _import_folder(self):
        folder = filedialog.askdirectory(parent=self.win, title="选择音频文件夹")
        if not folder:
            return
        files = []
        for root, _dirs, names in os.walk(folder):
            for nm in sorted(names):
                if nm.lower().endswith(AUDIO_EXT):
                    files.append(os.path.join(root, nm))
            if len(files) >= MAX_FILES_PER_IMPORT:
                break
        if not files:
            self._set_status("这个文件夹里没有支持的音频文件", "warn")
            return
        self._import_paths(files[:MAX_FILES_PER_IMPORT])

    @staticmethod
    def _file_digest(path, chunk=1 << 20):
        import hashlib
        h = hashlib.sha1()
        with open(path, "rb") as f:
            while True:
                block = f.read(chunk)
                if not block:
                    break
                h.update(block)
        return h.hexdigest()

    def _import_paths(self, files):
        ok_n = 0
        skipped = 0
        errors = []
        # 内容相同的文件视为重复：先按大小筛候选，再逐个比对 SHA-1
        existing = {}
        for snd in self.lib.list_files():
            try:
                p = self.lib.resolve(snd)
                sz = os.path.getsize(p)
            except Exception:
                continue
            existing.setdefault(sz, []).append([snd.get("name") or os.path.basename(p), p, None])
        for src in files:
            size = -1
            src_hash = None
            try:
                size = os.path.getsize(src)
            except Exception:
                pass
            duplicate = False
            cands = existing.get(size) if size >= 0 else None
            if cands:
                try:
                    src_hash = self._file_digest(src)
                except Exception:
                    src_hash = None
                if src_hash:
                    for item in cands:
                        if item[2] is None:
                            try:
                                item[2] = self._file_digest(item[1])
                            except Exception:
                                item[2] = ""
                        if item[2] == src_hash:
                            duplicate = True
                            break
            if duplicate:
                skipped += 1
                continue
            try:
                snd = self.lib.import_file(src, hotkey=self._next_hotkey())
                self._sounds_by_id[snd["id"]] = snd
                ok_n += 1
                if size >= 0:
                    if src_hash is None:
                        try:
                            src_hash = self._file_digest(src)
                        except Exception:
                            src_hash = None
                    if src_hash:
                        existing.setdefault(size, []).append(
                            [snd.get("name") or os.path.basename(src), src, src_hash])
            except Exception as exc:
                errors.append("%s：%s" % (os.path.basename(src), exc))
        self._rebuild_grid()
        self._register_hotkeys()
        for snd in self.lib.list_files():
            if snd["id"] in self._sounds_by_id:
                self._submit_decode(snd)
        if errors:
            self._set_status("已导入 %d 个；跳过 %d 个重复；%d 个失败：%s"
                             % (ok_n, skipped, len(errors), errors[0]), "warn")
        elif skipped and not ok_n:
            self._set_status("没有导入：%d 个音频与库存内容重复，已自动跳过" % skipped, "info")
        elif skipped:
            self._set_status("已导入 %d 个；跳过 %d 个重复音频" % (ok_n, skipped), "ok")
        else:
            self._set_status("已导入 %d 个音频，已自动分配快捷键；点 ✎ 可修改名称/快捷键/音量" % ok_n, "ok")

    # ---------- 编辑 / 删除 ----------
    def _edit_sound(self, sid):
        snd = self.lib.get_sound(sid)
        if not snd:
            return
        EditSoundDialog(self, snd, sid)

    def _rename_sound(self, sid):
        """Double-click a card to rename it quickly without opening the edit dialog."""
        snd = self.lib.get_sound(sid)
        if not snd:
            return
        # 双击时第一次点击可能已经开始播放这条语音，重命名时顺手停掉，避免边改边响。
        try:
            if hasattr(self.player, "current_id") and self.player.current_id() == sid:
                self.player.stop()
        except Exception:
            pass
        name = simpledialog.askstring("重命名语音包", "新的名称：",
                                      initialvalue=snd.get("name", ""),
                                      parent=self.win)
        if name is None:
            return
        name = name.strip()[:MAX_SOUND_NAME]
        if not name:
            self._set_status("名称不能为空", "warn")
            return
        if name == snd.get("name"):
            return
        self.lib.update_sound(sid, name=name)
        self._rebuild_grid()
        self._register_hotkeys()
        self._set_status("已重命名为「%s」" % name, "ok")

    def _remove_sound(self, sid):
        snd = self.lib.get_sound(sid)
        if not snd:
            return
        if not messagebox.askyesno("删除语音包", "从列表里移除「%s」？\n（音频文件仍保留在 语音包/ 文件夹）" % snd.get("name"), parent=self.win):
            return
        self.lib.remove_sound(sid)
        with self._pcm_lock:
            self._pcm.pop(sid, None)
            self._futures.pop(sid, None)
            self._decode_errors.pop(sid, None)
        if self._playing == sid:
            self.player.stop()
        self._rebuild_grid()
        self._register_hotkeys()
        self._set_status("已移除「%s」" % snd.get("name"), "info")

    # ---------- 音量 ----------
    def _volume_step(self, delta):
        self._volume = max(0.0, min(1.0, round(self._volume + delta, 2)))
        self._update_volume_labels()
        with self.lib._lock:
            self.lib.state["volume"] = self._volume
            self.lib.save()
        self._apply_volume_gains()
        self._set_status("输出音量：%d%%（送队友 / 虚拟麦）" % round(self._volume * 100), "info")

    def _monitor_volume_step(self, delta):
        self._monitor_volume = max(0.0, min(1.0, round(self._monitor_volume + delta, 2)))
        self._update_volume_labels()
        with self.lib._lock:
            self.lib.state["monitor_volume"] = self._monitor_volume
            self.lib.save()
        self._apply_volume_gains()
        self._set_status("监听音量：%d%%（本地耳机）" % round(self._monitor_volume * 100), "info")

    def _preview_volume_step(self, delta):
        self._preview_volume = max(0.0, min(1.0, round(self._preview_volume + delta, 2)))
        self._update_volume_labels()
        with self.lib._lock:
            self.lib.state["preview_volume"] = self._preview_volume
            self.lib.save()
        self._set_status("试听音量：%d%%（编辑 / 裁剪试听）" % round(self._preview_volume * 100), "info")

    # ---------- 状态 / 轮询 ----------
    def _set_status(self, text, level="info"):
        colors = {"ok": OK_C, "warn": WARN_C, "err": ERR_C, "info": SUB}
        try:
            self.status.configure(text=text, fg=colors.get(level, MUTED))
        except Exception:
            pass

    def _log(self, msg):
        _log(msg)

    @staticmethod
    def _fmt_time(seconds):
        try:
            seconds = max(0.0, float(seconds))
        except Exception:
            seconds = 0.0
        total = int(seconds)
        return "%d:%02d" % (total // 60, total % 60)

    def _playbar_geometry(self):
        try:
            w = int(self.playbar_canvas.winfo_width())
        except Exception:
            w = 0
        if w <= 1:
            try:
                w = int(self.playbar_canvas.cget("width"))
            except Exception:
                w = 220
        return max(1, w)

    def _draw_playbar(self):
        cv = getattr(self, "playbar_canvas", None)
        if cv is None:
            return
        try:
            cv.delete("all")
            w = self._playbar_geometry()
            pos, total = getattr(self, "_playbar_shown", (0, 0))
            ratio = (float(pos) / total) if total > 0 else 0.0
            ratio = max(0.0, min(1.0, ratio))
            x0, x1 = 6, max(7, w - 6)
            y = 10
            cv.create_line(x0, y, x1, y, fill=LINE, width=6, capstyle="round")
            if ratio > 0:
                xe = x0 + (x1 - x0) * ratio
                cv.create_line(x0, y, xe, y, fill=ON, width=6, capstyle="round")
                cv.create_oval(xe - 5, y - 5, xe + 5, y + 5, fill=TEXT, outline=ON, width=2)
        except Exception:
            pass

    def _set_playbar(self, pos, total):
        try:
            pos = int(pos)
            total = int(total)
        except Exception:
            pos, total = 0, 0
        if (pos, total) != getattr(self, "_playbar_shown", None):
            self._playbar_shown = (pos, total)
            self._draw_playbar()
        try:
            cur = pos / float(RATE) if total > 0 else 0.0
            dur = total / float(RATE) if total > 0 else 0.0
            self.playbar_time.configure(text="%s / %s" % (self._fmt_time(cur), self._fmt_time(dur)))
        except Exception:
            pass

    def _update_playbar(self):
        if getattr(self, "_playbar_scrubbing", False):
            return
        pos, total = 0, 0
        normal_playing = False
        try:
            playing = True
            if hasattr(self.player, "current_id"):
                playing = self.player.current_id() is not None
            if playing and hasattr(self.player, "progress"):
                p = self.player.progress()
                if p:
                    pos, total = p
                    normal_playing = total > 0
        except Exception:
            pos, total = 0, 0
        if not normal_playing:
            # 编辑/转盘/语音包库的本地试听走 sd.play，用起始时间和总时长推进进度条
            psid = getattr(self, "_preview_sid", None)
            pdur = float(getattr(self, "_preview_dur", 0.0) or 0.0)
            if psid and pdur > 0.0:
                elapsed = time.time() - float(getattr(self, "_preview_t0", 0.0) or 0.0)
                if 0.0 <= elapsed < pdur:
                    pos, total = int(max(0.0, elapsed) * RATE), int(pdur * RATE)
                else:
                    self._preview_sid = None
                    pos, total = 0, 0
        self._set_playbar(pos, total)

    def _playbar_frame_at(self, x):
        try:
            total = int(getattr(self, "_playbar_shown", (0, 0))[1])
        except Exception:
            total = 0
        if total <= 0:
            return 0, 0
        w = self._playbar_geometry()
        x0, x1 = 6, max(7, w - 6)
        ratio = max(0.0, min(1.0, (float(x) - x0) / float(x1 - x0)))
        return int(round(ratio * total)), total

    def _playbar_seek(self, x):
        frame, total = self._playbar_frame_at(x)
        if total <= 0:
            return
        if getattr(self, "_playing", None):
            try:
                if hasattr(self.player, "seek"):
                    self.player.seek(frame)
            except Exception:
                pass
        elif getattr(self, "_preview_sid", None):
            self._seek_preview_to(frame / float(RATE))
        self._playbar_shown = (frame, total)
        self._draw_playbar()
        try:
            self.playbar_time.configure(
                text="%s / %s" % (self._fmt_time(frame / float(RATE)),
                                  self._fmt_time(total / float(RATE))))
        except Exception:
            pass

    def _on_playbar_press(self, event):
        if getattr(self, "_playbar_shown", (0, 0))[1] <= 0:
            return "break"
        self._playbar_scrubbing = True
        self._playbar_seek(event.x)
        return "break"

    def _on_playbar_motion(self, event):
        if not getattr(self, "_playbar_scrubbing", False):
            return "break"
        self._playbar_seek(event.x)
        return "break"

    def _on_playbar_release(self, event):
        if not getattr(self, "_playbar_scrubbing", False):
            return "break"
        self._playbar_seek(event.x)
        self._playbar_scrubbing = False
        return "break"

    def _poll(self):
        if self._closing:
            return
        if self.mic_pass is not None and time.time() - self._last_vm_flag > 2.0:
            self._touch_vm_flag()
        if self._clear_preselect_requested:
            self._clear_preselect_requested = False
            if self._preselected is not None:
                self._preselected = None
                self._update_pre_label()
        if self._replay_requested:
            self._replay_requested = False
            self._do_replay_last()
        if self._wheel_switch_requested:
            self._wheel_switch_requested = False
            self._wheel_picker_toggle()
        # 播放高亮
        try:
            cur = self.player.current_id() if hasattr(self.player, "current_id") else None
        except Exception:
            cur = None
        if cur != self._playing:
            old = self._playing
            self._playing = cur
            if old:
                self._style_tile(old)
            if cur:
                self._style_tile(cur)
        self._update_playbar()
        # 解码完成（来自工作线程的消息，只在主线程碰 Tk）
        while True:
            try:
                item = self._ui_q.get_nowait()
            except queue.Empty:
                break
            try:
                if item and item[0] == "decode":
                    self._after_decode_ui(item[1], item[2])
            except Exception:
                _log("解码回调界面异常: " + traceback.format_exc())
        # 线程消息
        while True:
            try:
                text, level = self._msg_q.get_nowait()
            except queue.Empty:
                break
            self._set_status(text, level)
        try:
            self.win.after(100, self._poll)
        except Exception:
            pass

    # ---------- 关闭 ----------
    def close(self):
        if self._closing:
            return
        self._closing = True
        try:
            job = getattr(self, "_library_search_job", None)
            if job is not None:
                self.win.after_cancel(job)
                self._library_search_job = None
        except Exception:
            pass
        try:
            job = getattr(self, "_glow_job", None)
            if job is not None:
                self.win.after_cancel(job)
                self._glow_job = None
        except Exception:
            pass
        try:
            if self._media_state:
                self._stop_media_broadcast()
            if self.overlay is not None:
                self.overlay.hide()
        except Exception:
            pass
        try:
            if self.mic_pass is not None or self.vm_on.get():
                self._disable_virtual_mic(restore=True, wanted_off=False)
        except Exception:
            self._log("关闭时还原麦克风失败: " + traceback.format_exc())
        try:
            self.lib.state["geometry"] = self.win.geometry()
            self.lib.save()
        except Exception:
            pass
        try:
            self.watcher.set_bindings([])
            self.watcher.stop()
        except Exception:
            pass
        try:
            self.player.stop()
            if self._owns_player and hasattr(self.player, "close"):
                self.player.close()
        except Exception:
            pass
        try:
            self._executor.shutdown(wait=False)
        except Exception:
            pass
        try:
            self.win.unbind_all("<MouseWheel>")
        except Exception:
            pass
        try:
            self._hide_size_preview(destroy=True)
        except Exception:
            pass
        try:
            if getattr(self, "_tooltips", None) is not None:
                self._tooltips.destroy()
                self._tooltips = None
        except Exception:
            pass
        try:
            if self.overlay is not None:
                self.overlay.destroy()
                self.overlay = None
            if self.dock is not None:
                self.dock.destroy()
                self.dock = None
        except Exception:
            pass
        try:
            if self.raw_mouse is not None:
                self.raw_mouse.close()
                self.raw_mouse = None
                _set_raw_mouse(None)
        except Exception:
            pass
        try:
            import ui_kit
            ui_kit.clear_photo_cache()
        except Exception:
            pass
        try:
            cb = self._on_close
            self.win.destroy()
            if cb:
                cb()
        except Exception:
            pass


def m_re_geom(geo):
    import re
    return bool(re.match(r"^\d{3,4}x\d{3,4}[+-]\d{1,5}[+-]\d{1,5}$", geo or ""))


# ────────────────────────── 编辑弹窗 ──────────────────────────
class NameCleanupDialog(tk.Toplevel):
    """Detect repeated name prefixes and exact duplicate names; act in batch."""

    def __init__(self, board):
        super().__init__(board.win, bg=BG)
        self.board = board
        self.title("整理语音包名称")
        self.configure(highlightthickness=1, highlightbackground=ON)
        self.resizable(True, True)
        w, h = 900, 660
        x = board.win.winfo_rootx() + max(0, (board.win.winfo_width() - w) // 2)
        y = board.win.winfo_rooty() + 50
        self.geometry("%dx%d+%d+%d" % (w, h, x, y))
        self.minsize(760, 540)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self._groups = []
        self._dups = []
        self._sounds = []

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=20, pady=(16, 0))
        tk.Label(head, text="整理名称", bg=BG, fg=TEXT,
                 font=("Microsoft YaHei UI", 14, "bold")).pack(side="left")
        self.info_lbl = tk.Label(head, text="", bg=BG, fg=MUTED,
                                 font=("Microsoft YaHei UI", 9))
        self.info_lbl.pack(side="right")
        tk.Label(self, text="重复前缀 = 多个语音包共享的开头（例如「…P1 / …P2」）。选中一组后可去除、替换或删除；同名条目只在名称完全相同时列出。",
                 bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 8), anchor="w",
                 justify="left", wraplength=840).pack(fill="x", padx=20, pady=(6, 8))

        tk.Label(self, text="重复前缀", bg=BG, fg=TEXT,
                 font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w", padx=20)
        pbox = tk.Frame(self, bg=BG)
        pbox.pack(fill="both", expand=True, padx=20, pady=(4, 0))
        self.prefix_list = tk.Listbox(
            pbox, bg=CARD2, fg=TEXT, selectbackground=ON, selectforeground="#ffffff",
            activestyle="none", highlightthickness=0, bd=0, exportselection=False,
            font=("Microsoft YaHei UI", 9))
        psb = (make_scrollbar(pbox, self.prefix_list.yview) if make_scrollbar is not None
               else tk.Scrollbar(pbox, orient="vertical", command=self.prefix_list.yview,
                                 bg=CARD2, troughcolor=BG, activebackground=ON_DIM,
                                 highlightthickness=0, bd=0, width=10))
        self.prefix_list.configure(yscrollcommand=psb.set)
        psb.pack(side="right", fill="y")
        self.prefix_list.pack(side="left", fill="both", expand=True)
        self.prefix_list.bind("<<ListboxSelect>>", self._on_prefix_select)
        self.prefix_hint = tk.Label(self, text="", bg=BG, fg=MUTED,
                                    font=("Microsoft YaHei UI", 8), anchor="w")
        self.prefix_hint.pack(fill="x", padx=20, pady=(4, 0))
        pbtn = tk.Frame(self, bg=BG)
        pbtn.pack(fill="x", padx=20, pady=(6, 0))
        board._btn(pbtn, "去除此前缀", self._strip_selected, accent=True, padx=12).pack(side="left")
        board._btn(pbtn, "替换前缀…", self._replace_selected, padx=12).pack(side="left", padx=(8, 0))
        board._btn(pbtn, "删除这组语音包", self._delete_selected_group, danger=True, padx=12).pack(
            side="left", padx=(8, 0))
        rec_row = tk.Frame(self, bg=BG)
        rec_row.pack(fill="x", padx=20, pady=(6, 0))
        self.recover_btn = board._btn(rec_row, "恢复截断名称", self._recover_truncated, padx=12)
        self.recover_btn.pack(side="left")
        self.recover_hint = tk.Label(rec_row, text="", bg=BG, fg=MUTED,
                                     font=("Microsoft YaHei UI", 8), anchor="w")
        self.recover_hint.pack(side="left", padx=(10, 0))
        simp_row = tk.Frame(self, bg=BG)
        simp_row.pack(fill="x", padx=20, pady=(6, 0))
        self.simplify_btn = board._btn(simp_row, "只保留曲名/作者", self._simplify_names, padx=12)
        self.simplify_btn.pack(side="left")
        self.simplify_hint = tk.Label(simp_row, text="", bg=BG, fg=MUTED,
                                      font=("Microsoft YaHei UI", 8), anchor="w")
        self.simplify_hint.pack(side="left", padx=(10, 0))

        tk.Label(self, text="同名条目", bg=BG, fg=TEXT,
                 font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w", padx=20, pady=(16, 0))
        dbox = tk.Frame(self, bg=BG)
        dbox.pack(fill="both", expand=True, padx=20, pady=(4, 0))
        self.dup_list = tk.Listbox(
            dbox, bg=CARD2, fg=TEXT, selectbackground=ON, selectforeground="#ffffff",
            activestyle="none", highlightthickness=0, bd=0, exportselection=False,
            font=("Microsoft YaHei UI", 9), height=6)
        dsb = (make_scrollbar(dbox, self.dup_list.yview) if make_scrollbar is not None
               else tk.Scrollbar(dbox, orient="vertical", command=self.dup_list.yview,
                                 bg=CARD2, troughcolor=BG, activebackground=ON_DIM,
                                 highlightthickness=0, bd=0, width=10))
        self.dup_list.configure(yscrollcommand=dsb.set)
        dsb.pack(side="right", fill="y")
        self.dup_list.pack(side="left", fill="both", expand=True)
        self.dup_list.bind("<<ListboxSelect>>", self._on_dup_select)
        self.dup_hint = tk.Label(self, text="", bg=BG, fg=MUTED,
                                 font=("Microsoft YaHei UI", 8), anchor="w")
        self.dup_hint.pack(fill="x", padx=20, pady=(4, 0))
        dbtn = tk.Frame(self, bg=BG)
        dbtn.pack(fill="x", padx=20, pady=(6, 0))
        board._btn(dbtn, "同名只保留第一个", self._keep_first_dup, padx=12).pack(side="left")
        board._btn(dbtn, "删除全部同名", self._delete_dup_group, danger=True, padx=12).pack(
            side="left", padx=(8, 0))
        board._btn(dbtn, "关闭", self._close, padx=12).pack(side="right")

        self.status_lbl = tk.Label(self, text="", bg=BG, fg=OK_C,
                                   font=("Microsoft YaHei UI", 9), anchor="w")
        self.status_lbl.pack(fill="x", padx=20, pady=(10, 12))
        self._refresh()
        self.after(40, self._grab)

    def _grab(self):
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except Exception:
            pass

    def _close(self):
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass

    def _refresh(self):
        self._sounds = self.board.lib.list_files()
        self._groups = detect_prefix_groups(self._sounds)
        self._dups = detect_duplicate_names(self._sounds)
        self._recover_changes = detect_truncated_names(self._sounds, MAX_SOUND_NAME)
        self._simplify_changes = detect_simplifiable_names(self._sounds, MAX_SOUND_NAME)
        self.prefix_list.delete(0, "end")
        for g in self._groups:
            self.prefix_list.insert("end", "%d 个  ·  %s" % (g["count"], g["prefix"]))
        self.dup_list.delete(0, "end")
        for g in self._dups:
            self.dup_list.insert("end", "%d 个同名  ·  %s" % (g["count"], g["name"]))
        try:
            self.info_lbl.configure(text="共 %d 个语音包 · %d 组重复前缀 · %d 组同名"
                                    % (len(self._sounds), len(self._groups), len(self._dups)))
            self.prefix_hint.configure(text=("检测到 %d 组" % len(self._groups))
                                       if self._groups else "未检测到重复前缀")
            self.dup_hint.configure(text=("检测到 %d 组" % len(self._dups))
                                    if self._dups else "没有完全同名的条目")
            self.recover_btn.configure(
                text=("恢复截断名称 (%d)" % len(self._recover_changes))
                if self._recover_changes else "恢复截断名称")
            self.recover_hint.configure(
                text=("检测到 %d 个名称可能被截断，点左侧按钮从音频文件名补全"
                      % len(self._recover_changes))
                if self._recover_changes else "名称完整，无需补全")
            self.simplify_btn.configure(
                text=("只保留曲名/作者 (%d)" % len(self._simplify_changes))
                if self._simplify_changes else "只保留曲名/作者")
            self.simplify_hint.configure(
                text=("检测到 %d 个可精简名称：去掉 P 编号、画质标签、MV、末尾编号"
                      % len(self._simplify_changes))
                if self._simplify_changes else "没有可精简的名称")
            self.status_lbl.configure(text="")
        except Exception:
            pass

    def _example_for(self, ids):
        ids = list(ids or [])
        for s in self._sounds:
            if ids and s.get("id") == ids[0]:
                nm = str(s.get("name", ""))
                return nm[:36] + ("…" if len(nm) > 36 else "")
        return ""

    def _on_prefix_select(self, _event=None):
        sel = self.prefix_list.curselection()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self._groups):
            self.prefix_hint.configure(text="示例：" + self._example_for(self._groups[idx]["ids"]))

    def _on_dup_select(self, _event=None):
        sel = self.dup_list.curselection()
        if not sel:
            return
        idx = int(sel[0])
        if 0 <= idx < len(self._dups):
            self.dup_hint.configure(text="示例：" + self._example_for(self._dups[idx]["ids"]))

    def _selected_group(self):
        sel = self.prefix_list.curselection()
        if not sel:
            self.status_lbl.configure(text="请先在列表里选择一组重复前缀", fg=WARN_C)
            return None
        idx = int(sel[0])
        if 0 <= idx < len(self._groups):
            return self._groups[idx]
        return None

    def _selected_dup(self):
        sel = self.dup_list.curselection()
        if not sel:
            self.status_lbl.configure(text="请先在列表里选择一组同名条目", fg=WARN_C)
            return None
        idx = int(sel[0])
        if 0 <= idx < len(self._dups):
            return self._dups[idx]
        return None

    def _strip_selected(self):
        g = self._selected_group()
        if g is None:
            return
        expected = expected_titles_from_files(self._sounds, MAX_SOUND_NAME)
        changes = {}
        skipped = 0
        for s in self._sounds:
            if s.get("id") in g["ids"]:
                rest = remaining_name(s.get("name", ""), g["prefix"])
                exp = expected.get(s["id"], "")
                if is_truncated_name(rest, exp):
                    rest = exp
                if rest:
                    changes[s["id"]] = rest
                else:
                    skipped += 1
        changed = self.board._batch_rename_sounds(changes)
        self.board._after_name_cleanup()
        self._refresh()
        msg = "已去掉前缀，改名 %d 个" % changed
        if skipped:
            msg += "；%d 个名称原本只有前缀，已跳过" % skipped
        self.status_lbl.configure(text=msg, fg=OK_C)

    def _replace_selected(self):
        g = self._selected_group()
        if g is None:
            return
        new_prefix = simpledialog.askstring(
            "替换前缀", "把前缀「%s」替换为：" % g["prefix"], initialvalue="", parent=self)
        if new_prefix is None:
            return
        new_prefix = new_prefix.strip()
        expected = expected_titles_from_files(self._sounds, MAX_SOUND_NAME)
        changes = {}
        for s in self._sounds:
            if s.get("id") in g["ids"]:
                rest = remaining_name(s.get("name", ""), g["prefix"])
                exp = expected.get(s["id"], "")
                if is_truncated_name(rest, exp):
                    rest = exp
                new = (new_prefix + rest).strip()
                if new:
                    changes[s["id"]] = new
        changed = self.board._batch_rename_sounds(changes)
        self.board._after_name_cleanup()
        self._refresh()
        self.status_lbl.configure(text="已替换前缀，改名 %d 个" % changed, fg=OK_C)

    def _recover_truncated(self):
        changes = dict(getattr(self, "_recover_changes", {}) or {})
        if not changes:
            self.status_lbl.configure(text="没有检测到被截断的名称", fg=MUTED)
            return
        try:
            ok = messagebox.askyesno(
                "补全名称",
                "检测到 %d 个名称可能是从音频文件名截断的（例如 P5 → P5 5. 徐良 -《坏女孩》）。\n"
                "用音频文件名补全这些名称？" % len(changes),
                parent=self)
        except Exception:
            ok = False
        if not ok:
            return
        n = self.board._batch_rename_sounds(changes)
        self.board._after_name_cleanup()
        self._refresh()
        self.status_lbl.configure(text="已从文件名补全 %d 个名称" % n, fg=OK_C)

    def _simplify_names(self):
        changes = dict(getattr(self, "_simplify_changes", {}) or {})
        if not changes:
            self.status_lbl.configure(text="没有可精简的名称", fg=MUTED)
            return
        examples = []
        for s in self._sounds:
            sid = s.get("id")
            if sid in changes:
                examples.append("  %s  →  %s" % (s.get("name", ""), changes[sid]))
                if len(examples) >= 4:
                    break
        msg = ("检测到 %d 个名称可以精简（去掉 P 编号、序号、画质标签、MV 和末尾编号，"
               "只保留曲名/作者）：\n%s\n%s\n\n应用这些修改？"
               % (len(changes), "\n".join(examples),
                  "  …" if len(changes) > len(examples) else ""))
        try:
            ok = messagebox.askyesno("精简歌曲名", msg, parent=self)
        except Exception:
            ok = False
        if not ok:
            return
        n = self.board._batch_rename_sounds(changes)
        self.board._after_name_cleanup()
        self._refresh()
        self.status_lbl.configure(text="已精简 %d 个歌曲名" % n, fg=OK_C)

    def _delete_ids(self, ids, label):
        ids = [sid for sid in (ids or []) if sid]
        if not ids:
            return
        try:
            ok = messagebox.askyesno(
                "删除语音包",
                "从列表里移除%s？\n（音频文件仍保留在 语音包/ 文件夹）" % label,
                parent=self)
        except Exception:
            ok = False
        if not ok:
            return
        removed = self.board._remove_sounds_batch(ids)
        self.board._after_name_cleanup()
        self._refresh()
        self.status_lbl.configure(text="已移除 %d 个语音包" % removed, fg=OK_C)

    def _delete_selected_group(self):
        g = self._selected_group()
        if g is None:
            return
        self._delete_ids(g["ids"], "这组重复前缀的 %d 个语音包" % len(g["ids"]))

    def _keep_first_dup(self):
        g = self._selected_dup()
        if g is None:
            return
        self._delete_ids(g["ids"][1:], "这条同名语音的多余 %d 个副本（保留第一个）"
                          % (len(g["ids"]) - 1))

    def _delete_dup_group(self):
        g = self._selected_dup()
        if g is None:
            return
        self._delete_ids(g["ids"], "全部 %d 个同名语音包" % len(g["ids"]))


class EditSoundDialog(tk.Toplevel):
    def __init__(self, board, snd, sid):
        super().__init__(board.win, bg=CARD)
        self.board = board
        self.snd = dict(snd)
        self.sid = sid
        self.hotkey = snd.get("hotkey") or ""
        self.gain = float(snd.get("gain", 1.0))
        self.title("编辑语音包")
        self.resizable(False, False)
        self.configure(highlightthickness=1, highlightbackground=ON)
        w, h = 470, 340
        x = board.win.winfo_rootx() + max(0, (board.win.winfo_width() - w) // 2)
        y = board.win.winfo_rooty() + 80
        self.geometry("%dx%d+%d+%d" % (w, h, x, y))
        self.protocol("WM_DELETE_WINDOW", self.destroy)

        tk.Label(self, text="名称", bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 8), anchor="w").pack(
            fill="x", padx=16, pady=(14, 2))
        self.name_var = tk.StringVar(value=snd.get("name", ""))
        self.name_entry = tk.Entry(self, textvariable=self.name_var, bg=CARD2, fg=TEXT,
                                   insertbackground=TEXT, relief="flat", font=("Microsoft YaHei UI", 10),
                                   highlightthickness=1, highlightbackground=LINE, highlightcolor=ON)
        self.name_entry.pack(fill="x", padx=16, ipady=4)

        tk.Label(self, text="快捷键（全局；在游戏 / 语音软件里也生效）", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8), anchor="w").pack(fill="x", padx=16, pady=(12, 2))
        hkf = tk.Frame(self, bg=CARD)
        hkf.pack(fill="x", padx=16)
        self.hk_lbl = tk.Label(hkf, text=pretty_hotkey(self.hotkey), bg=CARD2, fg=TEXT,
                               font=("Microsoft YaHei UI", 10, "bold"), padx=10, pady=5, anchor="w")
        self.hk_lbl.pack(side="left", fill="x", expand=True)
        self._btn(hkf, "录制", self._record, padx=10).pack(side="left", padx=(6, 0))
        self._btn(hkf, "清除", self._clear_hotkey, padx=8).pack(side="left", padx=(4, 0))

        tk.Label(self, text="单条音量", bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 8), anchor="w").pack(
            fill="x", padx=16, pady=(12, 2))
        gf = tk.Frame(self, bg=CARD)
        gf.pack(fill="x", padx=16)
        self._btn(gf, "−", lambda: self._gain_step(-0.1), width=2).pack(side="left")
        self.gain_lbl = tk.Label(gf, text=self._gain_text(), bg=CARD, fg=TEXT, width=9,
                                 font=("Microsoft YaHei UI", 10, "bold"))
        self.gain_lbl.pack(side="left", padx=4)
        self._btn(gf, "＋", lambda: self._gain_step(0.1), width=2).pack(side="left")
        self._btn(gf, "剪辑音频…", self._open_trim, padx=10).pack(side="right", padx=(0, 6))
        self._btn(gf, "停止", self._stop_preview, padx=10).pack(side="right", padx=(0, 6))
        self._btn(gf, "试听", self._preview, padx=12).pack(side="right")

        self.err_lbl = tk.Label(self, text="", bg=CARD, fg=ERR_C, font=("Microsoft YaHei UI", 8),
                                anchor="w")
        self.err_lbl.pack(fill="x", padx=16, pady=(8, 0))

        foot = tk.Frame(self, bg=CARD)
        foot.pack(fill="x", padx=16, pady=(8, 12), side="bottom")
        self._btn(foot, "删除", self._delete, danger=True, padx=12).pack(side="left")
        self._btn(foot, "保存", self._save, accent=True, padx=16).pack(side="right")
        self._btn(foot, "取消", self.destroy, padx=12).pack(side="right", padx=(0, 6))
        self.after(40, lambda: (self.name_entry.focus_set(), self.grab_set()))

    def _btn(self, parent, text, cmd, accent=False, danger=False, width=None, padx=10):
        bgc = ON_DIM if accent else ("#4a2626" if danger else CARD2)
        fgc = TEXT if (accent or danger) else SUB
        b = tk.Button(parent, text=text, command=cmd, bg=bgc, fg=fgc, relief="flat", bd=0,
                      padx=padx, pady=4, font=("Microsoft YaHei UI", 9), cursor="hand2",
                      activebackground=ON, activeforeground=TEXT, highlightthickness=0, takefocus=0)
        if width:
            b.configure(width=width)
        return b

    def _gain_text(self):
        return "%d%%" % round(self.gain * 100)

    def _gain_step(self, d):
        self.gain = max(0.0, min(2.0, round(self.gain + d, 2)))
        self.gain_lbl.configure(text=self._gain_text())

    def _record(self):
        def done(combo):
            self.hotkey = combo
            self.hk_lbl.configure(text=pretty_hotkey(combo), fg=TEXT)
            self.err_lbl.configure(text="")

        def regrab():
            try:
                self.lift()
                self.focus_force()
                self.grab_set()
            except Exception:
                pass

        self.board._capture_hotkey(self, self.hotkey,
                                   lambda combo: (done(combo), self.after(40, regrab)),
                                   lambda: self.after(40, regrab))

    def _clear_hotkey(self):
        self.hotkey = ""
        self.hk_lbl.configure(text="未设键", fg=MUTED)

    def _preview(self):
        self.board._preview_sound(self.sid, gain_override=self.gain)

    def _stop_preview(self):
        try:
            self.board._stop_preview_sound()
        except Exception:
            pass
        try:
            self.board._set_status("已停止试听", "info")
        except Exception:
            pass

    def _open_trim(self):
        try:
            from audio_trim import AudioTrimDialog
            try:
                self.grab_release()
            except Exception:
                pass
            AudioTrimDialog(self.board, self.snd, self.sid, on_close=self._regrab)
        except Exception as exc:
            self.err_lbl.configure(text="打不开剪辑窗口：" + str(exc)[:60])

    def _regrab(self):
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except Exception:
            pass

    def _save(self):
        name = self.name_var.get().strip()[:MAX_SOUND_NAME]
        if not name:
            self.err_lbl.configure(text="名称不能为空")
            return
        hk = normalize_hotkey(self.hotkey or "")
        if self.hotkey and not hk:
            self.err_lbl.configure(text="快捷键无效")
            return
        if hk:
            for s in self.board.lib.list_files():
                if s["id"] != self.sid and s.get("hotkey") == hk:
                    self.err_lbl.configure(text="快捷键 %s 已被「%s」占用" % (pretty_hotkey(hk), s.get("name")))
                    return
            if hk == self.board.lib.state.get("stop_hotkey"):
                self.err_lbl.configure(text="快捷键 %s 已被「停止」占用" % pretty_hotkey(hk))
                return
        self.board.lib.update_sound(self.sid, name=name, hotkey=hk, gain=round(self.gain, 2))
        self.board._rebuild_grid()
        self.board._register_hotkeys()
        self.board._set_status("已保存「%s」" % name, "ok")
        self.destroy()

    def _delete(self):
        self.destroy()
        self.board._remove_sound(self.sid)


# ────────────────────────── 对外入口 ──────────────────────────
def open_window(master, on_close=None, on_open_routing=None):
    """打开语音包窗口（主界面）；on_open_routing 不为空时显示「设备路由」入口。"""
    return SoundBoardWindow(master=master, on_close=on_close, on_open_routing=on_open_routing)


def run_standalone():
    win = SoundBoardWindow(master=None)
    try:
        win.win.after(650, win._maybe_show_intro)
    except Exception:
        pass
    win.root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(run_standalone())
