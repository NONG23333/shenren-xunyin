# -*- coding: utf-8 -*-
"""Sound library persistence: sounds, config, favorites and import helpers."""
import copy
import json
import os
import re
import shutil
import sys
import threading
import uuid
import wave

import numpy as np

import themes
import wheel_model
from app_constants import AUDIO_EXT, CHANNELS, DEFAULT_STOP_HOTKEY, RATE
from hotkey_utils import normalize_hotkey

MAX_SOUND_NAME = 80


def clean_file_stem(file_rel):
    """Filename stem without extension and without a trailing video-site id."""
    stem = os.path.splitext(os.path.basename(str(file_rel or "")))[0]
    stem = re.sub(r"_\d{6,}$", "", stem)
    return stem.strip()


def _default_base_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


class SoundLibrary:
    def __init__(self, config_path, lib_dir, base_dir=None, log=None):
        self.path = config_path
        self.lib_dir = lib_dir
        self.base_dir = base_dir or _default_base_dir()
        self._log = log or (lambda msg: None)
        self._lock = threading.RLock()
        self.state = {
            "sounds": [],
            "recent_sounds": [],
            "volume": 0.8,             # 输出音量（送队友 / 虚拟麦）
            "monitor_volume": 0.8,     # 本地监听音量
            "preview_volume": 0.8,     # 编辑 / 裁剪试听音量
            "monitor_device": "",
            "monitor_on": True,
            "send_device": "",
            "send_on": False,
            "stop_hotkey": DEFAULT_STOP_HOTKEY,
            "geometry": "",
            "virtual_mic": False,      # 虚拟麦克风开关（关窗口时还原系统默认麦，但记住这个意愿）
            "mic_device": "",          # 物理麦（sounddevice 设备名）
            "prev_default_mic": "",    # 接管前的系统默认录音设备 ID（端点 ID）
            "mic_gain": 1.0,
            "wheel_on": False,         # 按住语音键是否弹出转盘
            "sound_hotkeys_on": True,  # 语音包全局快捷键总开关（关闭后仍可用转盘/停止键）
            "ptt_key": "k",            # 游戏的语音快捷键（默认 K）
            "wheel_open_key": "",      # 可选：单独的轮盘键；空 = 与语音键相同
            "wheel_pick_mode": "dwell",  # dwell=悬停 / release=松开选择 / keyboard=键盘数字键
            "wheel_dwell_ms": 900,     # 鼠标悬停多久自动选择（默认 0.9 秒，足够看清）
            "wheel_relative_sensitivity": 0.55,  # 全屏游戏里相对鼠标移动 -> 转盘指针的灵敏度
            "wheel_size": 520,         # 所有转盘（含切换转盘选择器）共用的显示尺寸
            "preselect_mode": False,   # 预选模式：先选中，再按一次语音键才播
            "replay_hotkey": "",       # 重播上次音效的热键（可选）
            "stop_fade_ms": 60,        # 停止时的淡出时长（毫秒）
            "vbc_prompted": False,     # 首次启动是否已经自动提示过安装虚拟声卡
            "wheel_presets": [],       # 多套转盘预设
            "wheel_preset": "",        # 当前生效的转盘预设 id
            "wheel_switch_hotkey": "", # 弹出转盘切换选择器的热键
            "theme": "midnight",       # 界面主题
            "intro_seen": False,       # 是否看过新用户使用引导（看过不再自动弹出）
        }
        self._load()

    def _load(self):
        data = None
        try:
            if os.path.exists(self.path):
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
        except Exception as exc:
            self._log("读取语音包配置失败: %s" % exc)
            data = None
        if not isinstance(data, dict):
            return
        sounds = []
        raw_sounds = data.get("sounds")
        if isinstance(raw_sounds, list):
            for item in raw_sounds:
                if not isinstance(item, dict):
                    continue
                file_ = item.get("file")
                if not isinstance(file_, str) or not file_:
                    continue
                hk = normalize_hotkey(item.get("hotkey") or "")
                try:
                    gain = float(item.get("gain", 1.0))
                except Exception:
                    gain = 1.0
                sounds.append({
                    "id": str(item.get("id") or uuid.uuid4().hex[:8]),
                    "name": str(item.get("name") or os.path.splitext(os.path.basename(file_))[0])[:MAX_SOUND_NAME],
                    "file": file_,
                    "hotkey": hk,
                    "gain": max(0.0, min(2.0, gain)),
                    "note": str(item.get("note") or "")[:20],
                    "favorite": bool(item.get("favorite", False)),
                })
        vol = data.get("volume", 0.8)
        try:
            vol = max(0.0, min(1.0, float(vol)))
        except Exception:
            vol = 0.8
        def _vol(key):
            try:
                return max(0.0, min(1.0, float(data.get(key, vol))))
            except Exception:
                return vol
        self.state.update({
            "sounds": sounds,
            "recent_sounds": [str(x) for x in (data.get("recent_sounds") or []) if isinstance(x, str)][:30],
            "volume": vol,
            "monitor_volume": _vol("monitor_volume"),
            "preview_volume": _vol("preview_volume"),
            "monitor_device": str(data.get("monitor_device") or ""),
            "monitor_on": bool(data.get("monitor_on", True)),
            "send_device": str(data.get("send_device") or ""),
            "send_on": bool(data.get("send_on", False)),
            "stop_hotkey": normalize_hotkey(data.get("stop_hotkey") or "") or DEFAULT_STOP_HOTKEY,
            "geometry": str(data.get("geometry") or ""),
            "virtual_mic": bool(data.get("virtual_mic", False)),
            "mic_device": str(data.get("mic_device") or ""),
            "prev_default_mic": str(data.get("prev_default_mic") or ""),
            "mic_gain": max(0.0, min(2.0, float(data.get("mic_gain", 1.0) or 1.0))),
            "wheel_on": bool(data.get("wheel_on", False)),
            "sound_hotkeys_on": bool(data.get("sound_hotkeys_on", True)),
            "ptt_key": normalize_hotkey(data.get("ptt_key") or "") or "k",
            "wheel_open_key": normalize_hotkey(data.get("wheel_open_key") or ""),
            "wheel_pick_mode": (str(data.get("wheel_pick_mode") or "dwell")
                                if str(data.get("wheel_pick_mode") or "dwell") in
                                ("dwell", "release", "keyboard") else "dwell"),
            "wheel_dwell_ms": max(300, min(3000, int(float(data.get("wheel_dwell_ms", 900) or 900)))),
            "wheel_relative_sensitivity": max(0.10, min(2.0, float(data.get("wheel_relative_sensitivity", 0.55) or 0.55))),
            "wheel_size": 520,
            "preselect_mode": bool(data.get("preselect_mode", False)),
            "replay_hotkey": normalize_hotkey(data.get("replay_hotkey") or ""),
            "vbc_prompted": bool(data.get("vbc_prompted", False)),
            "stop_fade_ms": max(0, min(500, int(float(data.get("stop_fade_ms", 60) or 0)))),
        })
        sound_ids = {str(s.get("id")) for s in sounds if s.get("id")}
        presets = wheel_model.normalize_presets(data.get("wheel_presets"), sound_ids)
        if not presets:
            presets = [wheel_model.default_preset()]
        presets = wheel_model.cleanup_sound_refs(presets, sound_ids)
        active = str(data.get("wheel_preset") or "")
        if not any(p.get("id") == active for p in presets):
            active = presets[0]["id"]
        # 大小统一为全局值（旧配置第一次迁移时取当前生效转盘的大小），
        # 颜色/透明度仍保留在各预设里。
        try:
            gsize = data.get("wheel_size")
            if gsize is None:
                ap = next((p for p in presets if p.get("id") == active), presets[0])
                gsize = ap.get("size", 520)
            gsize = max(wheel_model.WHEEL_MIN_SIZE,
                        min(wheel_model.WHEEL_MAX_SIZE, int(round(float(gsize)))))
        except Exception:
            gsize = 520
        for p in presets:
            p["size"] = gsize
        self.state["wheel_size"] = gsize
        self.state["wheel_presets"] = presets
        self.state["wheel_preset"] = active
        th = str(data.get("theme") or "midnight")
        self.state["theme"] = th if th in themes.THEMES else "midnight"
        self.state["intro_seen"] = bool(data.get("intro_seen", False))
        self.state["wheel_switch_hotkey"] = normalize_hotkey(data.get("wheel_switch_hotkey") or "")

    def save(self):
        with self._lock:
            data = copy.deepcopy(self.state)
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
        except Exception as exc:
            self._log("保存语音包配置失败: %s" % exc)
            try:
                os.remove(tmp)
            except Exception:
                pass

    def get(self):
        with self._lock:
            return copy.deepcopy(self.state)

    def resolve(self, sound):
        """把配置里的 file 解析为绝对路径。"""
        p = sound.get("file") or ""
        if os.path.isabs(p):
            return p
        return os.path.join(self.base_dir, p)

    def list_files(self):
        with self._lock:
            return list(self.state["sounds"])

    def get_sound(self, sid):
        with self._lock:
            for s in self.state["sounds"]:
                if s["id"] == sid:
                    return dict(s)
        return None

    def update_sound(self, sid, **kw):
        with self._lock:
            for s in self.state["sounds"]:
                if s["id"] == sid:
                    s.update(kw)
                    self.save()
                    return True
        return False

    def remove_sound(self, sid):
        with self._lock:
            n = len(self.state["sounds"])
            self.state["sounds"] = [s for s in self.state["sounds"] if s["id"] != sid]
            if len(self.state["sounds"]) != n:
                ids = {s["id"] for s in self.state["sounds"]}
                wheel_model.cleanup_sound_refs(self.state.get("wheel_presets", []), ids)
                self.save()
                return True
        return False

    def import_file(self, src, name=None, hotkey="", gain=1.0):
        """把音频拷进 语音包/ 目录并加进库，返回新的 sound dict。"""
        if not os.path.isfile(src):
            raise RuntimeError("文件不存在：" + src)
        os.makedirs(self.lib_dir, exist_ok=True)
        base = os.path.basename(src)
        stem, ext = os.path.splitext(base)
        ext = ext.lower()
        if ext not in AUDIO_EXT:
            raise RuntimeError("不支持的格式：" + ext)
        dst = os.path.join(self.lib_dir, base)
        k = 2
        while os.path.exists(dst):
            dst = os.path.join(self.lib_dir, "%s_%d%s" % (stem, k, ext))
            k += 1
        if os.path.abspath(src) != os.path.abspath(dst):
            shutil.copy2(src, dst)
        rel = os.path.relpath(dst, self.base_dir)
        default_name = clean_file_stem(base) or stem
        snd = {
            "id": uuid.uuid4().hex[:8],
            "name": (name or default_name)[:MAX_SOUND_NAME],
            "file": rel,
            "hotkey": normalize_hotkey(hotkey or ""),
            "gain": max(0.0, min(2.0, float(gain))),
            "note": "",
            "favorite": False,
        }
        with self._lock:
            self.state["sounds"].append(snd)
            self.save()
        return dict(snd)

    def import_pcm(self, pcm, name=None, gain=1.0, hotkey=""):
        """把一段 PCM（int16 / 48kHz / 立体声）保存为语音包目录里的 WAV 并加入库。"""
        if np is None:
            raise RuntimeError("缺少 numpy")
        pcm = np.ascontiguousarray(pcm, dtype=np.int16)
        if pcm.ndim != 2 or pcm.shape[1] != CHANNELS or pcm.shape[0] < 1:
            raise RuntimeError("PCM 格式不正确")
        os.makedirs(self.lib_dir, exist_ok=True)
        stem = "".join(ch for ch in (name or "剪辑") if ch not in '\\/:*?"<>|').strip() or "剪辑"
        stem = stem[:MAX_SOUND_NAME]
        dst = os.path.join(self.lib_dir, stem + ".wav")
        k = 2
        while os.path.exists(dst):
            dst = os.path.join(self.lib_dir, "%s_%d.wav" % (stem, k))
            k += 1
        with wave.open(dst, "wb") as wf:
            wf.setnchannels(CHANNELS)
            wf.setsampwidth(2)
            wf.setframerate(RATE)
            wf.writeframes(pcm.tobytes())
        rel = os.path.relpath(dst, self.base_dir)
        snd = {
            "id": uuid.uuid4().hex[:8],
            "name": (name or stem)[:MAX_SOUND_NAME],
            "file": rel,
            "hotkey": normalize_hotkey(hotkey or ""),
            "gain": max(0.0, min(2.0, float(gain))),
            "note": "",
            "favorite": False,
        }
        with self._lock:
            self.state["sounds"].append(snd)
            self.save()
        return dict(snd)
