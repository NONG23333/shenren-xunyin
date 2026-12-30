# -*- coding: utf-8 -*-
"""Audio trim dialog: waveform selection, preview, wheel nudge, save as new sound."""
import time
import tkinter as tk

import numpy as np

try:
    import sounddevice as sd
except Exception:
    sd = None

try:
    from ui_kit import RoundedButton
except Exception:
    RoundedButton = None

BG = "#0B0D12"
CARD = "#141821"
CARD2 = "#1D2330"
LINE = "#2A3242"
ON = "#8B7CFF"
ON_TX = "#FFFFFF"
ON_HOVER = "#A596FF"
ON_DIM = "#2E2858"
HOVER = "#283044"
TEXT = "#F3F5FC"
MUTED = "#8C95AB"
SUB = "#B1B8CA"
ERR_C = "#FF6B7A"
OK_C = "#3DDC97"
WARN_C = "#FFC857"
PLAY_BG = "#2A2350"
WAVE_BASE = "#565F71"

RATE = 48000
MIN_WHEEL_STEP = 0.02


def _mix(c1, c2, t):
    try:
        a = c1.lstrip("#")
        b = c2.lstrip("#")
        if len(a) == 6 and len(b) == 6:
            vals = []
            for i in (0, 2, 4):
                x = int(a[i:i + 2], 16)
                y = int(b[i:i + 2], 16)
                vals.append(int(round(x + (y - x) * t)))
            return "#%02x%02x%02x" % tuple(vals)
    except Exception:
        pass
    return "#565F71"


class AudioTrimDialog(tk.Toplevel):
    def __init__(self, board, snd, sid, on_close=None):
        super().__init__(board.win, bg=BG)
        self.board = board
        self._on_close_cb = on_close
        self.snd = dict(snd)
        self.sid = sid
        self.title("剪辑音频 · 神人讯音")
        self.resizable(True, True)
        self.minsize(900, 640)
        self.configure(bg=BG, highlightthickness=0)
        w, h = 1000, 730
        try:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            w = min(w, max(900, sw - 80))
            h = min(h, max(640, sh - 100))
            px, py = board.win.winfo_rootx(), board.win.winfo_rooty()
            pw, ph = board.win.winfo_width(), board.win.winfo_height()
            x = px + max(0, (pw - w) // 2)
            y = py + max(0, (ph - h) // 2)
            x = max(16, min(x, sw - w - 16))
            y = max(16, min(y, sh - h - 40))
        except Exception:
            x, y = 120, 70
        self.geometry("%dx%d+%d+%d" % (w, h, x, y))
        self.transient(board.win)
        self.protocol("WM_DELETE_WINDOW", self._close)

        self.err = None
        try:
            self.pcm = board._pcm_for(self.snd)
        except Exception as exc:
            self.pcm = None
            self.err = str(exc)
        self.total = 0 if self.pcm is None else len(self.pcm)
        self.start = 0
        self.end = self.total
        self._drag = None
        self._active_handle = None
        self._playing = False
        self._play_from = 0
        self._playhead = 0
        self._play_started = 0.0
        self._tick_job = None
        self._prog_scrub = False
        self._last_restart = 0.0
        self._playhead_item = None
        self._wave_w = 900
        self._wave_h = 330
        self._wave_peaks = []
        self._wave_poly = None
        self._wave_on = None
        self._sel_rect = None
        self._h_line = {}
        self._h_knob = {}
        self._h_lbl = {}
        self._resize_job = None

        self.outer = tk.Frame(self, bg=BG)
        self.outer.pack(fill="both", expand=True)
        self.outer.grid_columnconfigure(0, weight=1)
        self.outer.grid_rowconfigure(1, weight=1)

        head = tk.Frame(self.outer, bg=BG)
        head.grid(row=0, column=0, sticky="ew", padx=24, pady=(18, 10))
        head.grid_columnconfigure(0, weight=1)
        tk.Label(head, text="剪辑「%s」" % (snd.get("name") or "语音"), bg=BG, fg=TEXT,
                 font=("Microsoft YaHei UI", 16, "bold"), anchor="w").grid(
            row=0, column=0, sticky="w")
        tk.Label(head, text="拖动两侧手柄选择要保留的片段；点击起点或终点手柄后，可用鼠标滚轮微调。保存后会新增一条语音包，原文件保持不变。",
                 bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 9), anchor="w").grid(
            row=1, column=0, sticky="w", pady=(5, 0))

        if self.pcm is None:
            box = tk.Frame(self.outer, bg=CARD, highlightthickness=1, highlightbackground=LINE)
            box.grid(row=1, column=0, sticky="ew", padx=24, pady=(8, 0))
            tk.Label(box, text="无法读取音频：" + (self.err or "未知错误"), bg=CARD, fg=ERR_C,
                     justify="left", anchor="w", wraplength=780,
                     font=("Microsoft YaHei UI", 10)).pack(fill="x", padx=18, pady=22)
            self._btn(self.outer, "关闭", self._close, padx=18).grid(
                row=2, column=0, sticky="e", padx=24, pady=18)
            self.after(40, self._grab)
            return

        # ---- waveform (static peaks + light-weight dynamic selection) ----
        wave_box = tk.Frame(self.outer, bg=LINE)
        wave_box.grid(row=1, column=0, sticky="nsew", padx=24)
        wave_box.grid_rowconfigure(0, weight=1)
        wave_box.grid_columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(wave_box, width=920, height=330, bg=CARD2,
                                highlightthickness=0, bd=0, cursor="hand2")
        self.canvas.grid(row=0, column=0, sticky="nsew", padx=1, pady=1)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Configure>", self._on_canvas_configure)

        # ---- preview progress ----
        prow = tk.Frame(self.outer, bg=BG)
        prow.grid(row=2, column=0, sticky="ew", padx=24, pady=(12, 0))
        prow.grid_columnconfigure(1, weight=1)
        tk.Label(prow, text="试听进度", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).grid(row=0, column=0, padx=(0, 10))
        self.progress_canvas = tk.Canvas(prow, width=700, height=26, bg=BG,
                                         highlightthickness=0, bd=0, cursor="hand2")
        self.progress_canvas.grid(row=0, column=1, sticky="ew")
        self.progress_canvas.bind("<ButtonPress-1>", self._on_prog_press)
        self.progress_canvas.bind("<B1-Motion>", self._on_prog_motion)
        self.progress_canvas.bind("<ButtonRelease-1>", self._on_prog_release)
        self.progress_canvas.bind("<Configure>", lambda e: self._draw_progress())
        self.progress_time = tk.Label(prow, text="0:00.0 / 0:00.0", bg=BG, fg=MUTED,
                                      font=("Microsoft YaHei UI", 8), width=16, anchor="e")
        self.progress_time.grid(row=0, column=2, padx=(10, 0))

        self.range_lbl = tk.Label(self.outer, text="", bg=BG, fg=SUB,
                                  font=("Microsoft YaHei UI", 9), anchor="w")
        self.range_lbl.grid(row=3, column=0, sticky="ew", padx=24, pady=(8, 0))

        self.handle_hint = tk.Label(
            self.outer, bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 8), anchor="w",
            text="点击起点/终点手柄后，滚动鼠标滚轮微调（0.02 秒/格，按住 Shift 为 0.1 秒）")
        self.handle_hint.grid(row=4, column=0, sticky="ew", padx=24, pady=(2, 0))

        # ---- play controls ----
        ctl = tk.Frame(self.outer, bg=BG)
        ctl.grid(row=5, column=0, sticky="ew", padx=24, pady=(12, 0))
        self._btn(ctl, "▶ 试听选区", self._preview, accent=True, padx=14).pack(side="left")
        self._btn(ctl, "■ 停止", self._stop, padx=12).pack(side="left", padx=(8, 0))
        self._btn(ctl, "重置", self._reset, padx=12).pack(side="right")

        # ---- fine nudge controls ----
        nudge = tk.Frame(self.outer, bg=BG)
        nudge.grid(row=6, column=0, sticky="ew", padx=24, pady=(8, 0))
        tk.Label(nudge, text="起点", bg=BG, fg=SUB, font=("Microsoft YaHei UI", 8)).pack(
            side="left", padx=(0, 6))
        self._btn(nudge, "−0.1s", lambda: self._nudge("start", -int(0.1 * RATE)),
                  padx=10).pack(side="left", padx=(0, 6))
        self._btn(nudge, "＋0.1s", lambda: self._nudge("start", int(0.1 * RATE)),
                  padx=10).pack(side="left", padx=(0, 18))
        tk.Label(nudge, text="终点", bg=BG, fg=SUB, font=("Microsoft YaHei UI", 8)).pack(
            side="left", padx=(0, 6))
        self._btn(nudge, "−0.1s", lambda: self._nudge("end", -int(0.1 * RATE)),
                  padx=10).pack(side="left", padx=(0, 6))
        self._btn(nudge, "＋0.1s", lambda: self._nudge("end", int(0.1 * RATE)),
                  padx=10).pack(side="left", padx=(0, 18))

        # ---- new sound name ----
        nf = tk.Frame(self.outer, bg=BG)
        nf.grid(row=7, column=0, sticky="ew", padx=24, pady=(12, 0))
        tk.Label(nf, text="新语音包名称", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left", padx=(0, 10))
        self.name_var = tk.StringVar(value=((snd.get("name") or "语音") + "（剪辑）")[:30])
        self.name_entry = tk.Entry(nf, textvariable=self.name_var, bg=CARD2, fg=TEXT,
                                   insertbackground=TEXT, relief="flat",
                                   font=("Microsoft YaHei UI", 10), highlightthickness=1,
                                   highlightbackground=LINE, highlightcolor=ON)
        self.name_entry.pack(side="left", fill="x", expand=True, ipady=6)

        self.err_lbl = tk.Label(self.outer, text="", bg=BG, fg=ERR_C, anchor="w",
                                font=("Microsoft YaHei UI", 8), height=1)
        self.err_lbl.grid(row=8, column=0, sticky="ew", padx=24, pady=(8, 0))

        foot = tk.Frame(self.outer, bg=BG)
        foot.grid(row=9, column=0, sticky="ew", padx=24, pady=(8, 18))
        self._btn(foot, "取消", self._close, padx=14).pack(side="right")
        self._btn(foot, "保存为新语音包", self._save, accent=True, padx=16).pack(
            side="right", padx=(0, 8))

        # Wheel over anywhere in the dialog adjusts the handle activated by a click.
        self.bind("<MouseWheel>", self._on_wheel)

        self._build_wave()
        self.after(40, self._grab)
        self.after(60, self._build_wave)

    def _btn(self, parent, text, cmd, accent=False, padx=10):
        if RoundedButton is not None:
            try:
                return RoundedButton(
                    parent, text=text, command=cmd,
                    bg=(ON if accent else CARD2),
                    fg=(ON_TX if accent else SUB),
                    hover=(ON_HOVER if accent else HOVER),
                    padx=padx, height=38, radius=16,
                    font=("Microsoft YaHei UI", 9))
            except Exception:
                pass
        return tk.Button(parent, text=text, command=cmd,
                         bg=(ON if accent else CARD2), fg=(ON_TX if accent else SUB),
                         relief="flat", bd=0, padx=padx, pady=6,
                         font=("Microsoft YaHei UI", 9), cursor="hand2",
                         activebackground=(ON_HOVER if accent else HOVER),
                         activeforeground="#ffffff", highlightthickness=0, takefocus=0)

    def _grab(self):
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except Exception:
            pass

    def _set_err(self, text=""):
        try:
            self.err_lbl.configure(text=text, fg=ERR_C)
        except Exception:
            pass

    def _set_ok(self, text=""):
        try:
            self.err_lbl.configure(text=text, fg=OK_C)
        except Exception:
            pass

    def _wave_size(self):
        try:
            W = int(self.canvas.winfo_width())
        except Exception:
            W = 0
        if W <= 1:
            try:
                W = int(self.canvas.cget("width"))
            except Exception:
                W = 900
        try:
            H = int(self.canvas.winfo_height())
        except Exception:
            H = 0
        if H <= 1:
            try:
                H = int(self.canvas.cget("height"))
            except Exception:
                H = 330
        return max(120, W), max(100, H)

    def _build_wave(self):
        """Render the waveform silhouette once; selection updates only move a few items."""
        cv = getattr(self, "canvas", None)
        if cv is None:
            return
        try:
            cv.delete("all")
        except Exception:
            return
        W, H = self._wave_size()
        self._wave_w, self._wave_h = W, H
        cv.create_rectangle(0, 0, W, H, fill=CARD2, outline="", tags="bg")
        self._sel_rect = cv.create_rectangle(0, 0, 0, H, fill=PLAY_BG, outline="", tags="selbg")
        if self.total <= 0:
            return
        pcm = self.pcm
        mono = np.abs(pcm.astype(np.int32)).max(axis=1)
        step = max(1, len(mono) // W)
        peaks = []
        for x in range(W):
            a = x * step
            b = min(len(mono), a + step)
            if a >= len(mono):
                break
            peaks.append(int(mono[a:b].max()) if b > a else 0)
        self._wave_peaks = peaks
        mid = H / 2.0
        amp = max(12.0, H / 2.0 - 26.0)
        if peaks:
            coords = []
            for x, peak in enumerate(peaks):
                coords.extend((x, mid - amp * peak / 32768.0))
            for x in range(len(peaks) - 1, -1, -1):
                coords.extend((x, mid + amp * peaks[x] / 32768.0))
            self._wave_poly = cv.create_polygon(coords, fill=WAVE_BASE, outline="", tags="wave")
        else:
            self._wave_poly = None
        self._wave_on = cv.create_polygon(0, 0, 0, 0, 0, 0, fill=ON, outline="", tags="waveon")
        self._h_line = {}
        self._h_knob = {}
        self._h_lbl = {}
        for key, label in (("start", "起"), ("end", "终")):
            self._h_line[key] = cv.create_line(0, 0, 0, H, fill=TEXT, width=2, tags="handle")
            self._h_knob[key] = cv.create_rectangle(0, 0, 0, 0, fill=ON,
                                                     outline="#ffffff", width=1, tags="handle")
            self._h_lbl[key] = cv.create_text(0, 0, text=label, fill="#ffffff",
                                              font=("Microsoft YaHei UI", 8, "bold"),
                                              tags="handle")
        cv.create_text(W - 14, 18, text="总长 %.2f 秒" % (self.total / float(RATE)),
                       anchor="ne", fill=MUTED, font=("Microsoft YaHei UI", 8), tags="hud")
        self._playhead_item = cv.create_line(0, 0, 0, H, fill=WARN_C, width=2,
                                             dash=(5, 3), tags="playhead")
        self._update_dynamic()

    def _update_dynamic(self):
        """Update selection rectangle, highlight polygon, handles and labels only."""
        if self.total <= 0 or self._sel_rect is None:
            return
        cv = self.canvas
        W, H = self._wave_w, self._wave_h
        x1 = max(0, min(W, int(round(W * self.start / float(self.total)))))
        x2 = max(0, min(W, int(round(W * self.end / float(self.total)))))
        if x2 < x1:
            x2 = x1
        try:
            cv.coords(self._sel_rect, x1, 0, x2, H)
        except Exception:
            pass
        peaks = self._wave_peaks
        if peaks and x2 > x1:
            mid = H / 2.0
            amp = max(12.0, H / 2.0 - 26.0)
            lo = max(0, min(len(peaks) - 1, x1))
            hi = max(lo, min(len(peaks) - 1, x2))
            coords = []
            for x in range(lo, hi + 1):
                coords.extend((x, mid - amp * peaks[x] / 32768.0))
            for x in range(hi, lo - 1, -1):
                coords.extend((x, mid + amp * peaks[x] / 32768.0))
            if len(coords) >= 6:
                cv.coords(self._wave_on, *coords)
            else:
                cv.coords(self._wave_on, 0, 0, 0, 0, 0, 0)
        else:
            try:
                cv.coords(self._wave_on, 0, 0, 0, 0, 0, 0)
            except Exception:
                pass
        for key, pos in (("start", self.start), ("end", self.end)):
            line_x = max(0, min(W, int(round(W * pos / float(self.total)))))
            knob_x = max(7, min(W - 7, line_x))
            try:
                cv.coords(self._h_line[key], line_x, 0, line_x, H)
                cv.coords(self._h_knob[key], knob_x - 7, 10, knob_x + 7, 34)
                cv.coords(self._h_lbl[key], knob_x, 50)
                active = (self._active_handle == key)
                cv.itemconfigure(self._h_line[key], fill=(WARN_C if active else TEXT),
                                 width=(3 if active else 2))
                cv.itemconfigure(self._h_knob[key], fill=(WARN_C if active else ON))
                cv.itemconfigure(self._h_lbl[key], fill=(WARN_C if active else "#ffffff"))
            except Exception:
                pass
        self.range_lbl.configure(
            text="起始 %.2f 秒  ·  结束 %.2f 秒  ·  保留 %.2f 秒（原长 %.2f 秒）" % (
                self.start / float(RATE), self.end / float(RATE),
                (self.end - self.start) / float(RATE), self.total / float(RATE)))
        self._move_playhead()
        self._draw_progress()

    def _draw_wave(self):
        # Backward-compatible entry point used by tests and resize handling.
        self._build_wave()

    def _on_canvas_configure(self, event):
        try:
            if event.width <= 2 or event.height <= 2:
                return
        except Exception:
            return
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.after(60, self._rebuild_after_resize)

    def _rebuild_after_resize(self):
        self._resize_job = None
        try:
            if not self.winfo_exists():
                return
            W, H = self._wave_size()
            if W == self._wave_w and H == self._wave_h:
                return
            self._build_wave()
        except Exception:
            pass

    def _update_hint(self):
        base = "点击起点/终点手柄后，滚动鼠标滚轮微调（0.02 秒/格，按住 Shift 为 0.1 秒）"
        if self._active_handle == "start":
            base = "已选中起点：滚轮微调 0.02 秒/格（Shift 0.1 秒）；也可以直接拖动手柄"
        elif self._active_handle == "end":
            base = "已选中终点：滚轮微调 0.02 秒/格（Shift 0.1 秒）；也可以直接拖动手柄"
        try:
            self.handle_hint.configure(text=base)
        except Exception:
            pass

    def _set_active(self, which):
        self._active_handle = which if which in ("start", "end") else None
        self._update_hint()
        self._update_dynamic()

    @staticmethod
    def _fmt_pos(seconds):
        try:
            seconds = max(0.0, float(seconds))
        except Exception:
            seconds = 0.0
        minutes = int(seconds) // 60
        return "%d:%04.1f" % (minutes, seconds - minutes * 60)

    def _move_playhead(self):
        if self.total <= 0 or self._playhead_item is None:
            return
        try:
            W, H = self._wave_w, self._wave_h
            x = int(W * max(0, min(self._playhead, self.total)) / self.total)
            self.canvas.coords(self._playhead_item, x, 0, x, H)
        except Exception:
            pass

    def _draw_progress(self):
        cv = getattr(self, "progress_canvas", None)
        if cv is None:
            return
        try:
            cv.delete("all")
            try:
                w = int(cv.winfo_width())
            except Exception:
                w = 0
            if w <= 1:
                w = int(cv.cget("width"))
            x0, x1 = 6, max(7, w - 6)
            y = 13
            cv.create_line(x0, y, x1, y, fill=LINE, width=5, capstyle="round")
            span = max(1, self.end - self.start)
            ratio = 0.0
            if span > 0:
                ratio = max(0.0, min(1.0, (self._playhead - self.start) / float(span)))
            if ratio > 0:
                xe = x0 + (x1 - x0) * ratio
                cv.create_line(x0, y, xe, y, fill=ON, width=5, capstyle="round")
                cv.create_oval(xe - 6, y - 6, xe + 6, y + 6, fill=TEXT, outline=ON, width=2)
            try:
                self.progress_time.configure(text="%s / %s" % (
                    self._fmt_pos((self._playhead - self.start) / float(RATE)),
                    self._fmt_pos(span / float(RATE))))
            except Exception:
                pass
        except Exception:
            pass

    def _cancel_tick(self):
        job = getattr(self, "_tick_job", None)
        self._tick_job = None
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass

    def _schedule_tick(self):
        if getattr(self, "_tick_job", None) is None:
            try:
                self._tick_job = self.after(40, self._tick)
            except Exception:
                self._tick_job = None

    def _tick(self):
        self._tick_job = None
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        if getattr(self, "_playing", False):
            now = time.monotonic()
            head = self._play_from + int((now - self._play_started) * RATE)
            if head >= self.end:
                head = self.end
                self._playing = False
            self._playhead = head
            self._move_playhead()
            self._draw_progress()
        if getattr(self, "_playing", False):
            self._schedule_tick()

    def _play_audio_from(self, frame):
        if self.pcm is None or sd is None:
            self._set_err("没有可用的播放设备")
            return
        if self.end <= self.start:
            self._set_err("选区为空")
            return
        frame = max(self.start, min(int(frame), max(self.start, self.end - 1)))
        try:
            device = None
            try:
                name = self.board.mon_var.get()
                device = self.board._device_by_name.get(name)
            except Exception:
                device = None
            sd.stop()
            gain = float(getattr(self.board, "_preview_volume", 1.0))
            data = self.pcm[frame:self.end].astype(np.float32) * (gain / 32768.0)
            if len(data) <= 0:
                return
            sd.play(data, samplerate=RATE, device=device)
            self._playing = True
            self._play_from = frame
            self._playhead = frame
            self._play_started = time.monotonic()
            self._set_err("")
            self._move_playhead()
            self._draw_progress()
            self._schedule_tick()
        except Exception as exc:
            self._playing = False
            self._set_err("试听失败：" + str(exc)[:80])

    def _x_to_sel_frame(self, x):
        try:
            w = int(self.progress_canvas.winfo_width())
        except Exception:
            w = 0
        if w <= 1:
            try:
                w = int(self.progress_canvas.cget("width"))
            except Exception:
                w = 0
        x0, x1 = 6, max(7, w - 6)
        ratio = max(0.0, min(1.0, (float(x) - x0) / float(x1 - x0)))
        return self.start + int(round(ratio * (self.end - self.start)))

    def _scrub_to(self, x, force=False):
        if self.total <= 0 or self.end <= self.start:
            return
        frame = max(self.start, min(self._x_to_sel_frame(x), self.end - 1))
        now = time.monotonic()
        if force or not self._playing or (now - self._last_restart) >= 0.08:
            self._last_restart = now
            self._play_audio_from(frame)
        else:
            # 拖动中的中间帧只移动指示器；下一次节流点再重启音频，避免爆音
            self._play_from = frame
            self._playhead = frame
            self._play_started = now
            self._move_playhead()
            self._draw_progress()

    def _on_prog_press(self, event):
        if self.total <= 0 or self.end <= self.start:
            return "break"
        self._prog_scrub = True
        self._scrub_to(event.x, force=True)
        return "break"

    def _on_prog_motion(self, event):
        if getattr(self, "_prog_scrub", False):
            self._scrub_to(event.x)
        return "break"

    def _on_prog_release(self, event):
        if getattr(self, "_prog_scrub", False):
            self._prog_scrub = False
            self._scrub_to(event.x, force=True)
        return "break"

    def _x_to_frame(self, x):
        W = self._wave_w
        return int(max(0, min(self.total, round(x * self.total / float(W)))))

    def _handle_at(self, x):
        W = self._wave_w
        xs = W * self.start / self.total
        xe = W * self.end / self.total
        if abs(x - xs) <= abs(x - xe):
            return ("start", xs)
        return ("end", xe)

    def _on_press(self, event):
        if self.total <= 0:
            return
        W = self._wave_w
        xs = W * self.start / float(self.total)
        xe = W * self.end / float(self.total)
        tol = max(12.0, min(22.0, W * 0.012))
        if abs(event.x - xs) <= tol and abs(event.x - xs) <= abs(event.x - xe):
            self._set_active("start")
            self._drag = "start"
            return
        if abs(event.x - xe) <= tol:
            self._set_active("end")
            self._drag = "end"
            return
        if xs < event.x < xe:
            # Click inside the selection: move the audition playhead there.
            frame = int(round(event.x * self.total / float(W)))
            frame = max(self.start, min(frame, self.end - 1))
            self._playhead = frame
            self._play_from = frame
            self._move_playhead()
            self._draw_progress()
            self._play_audio_from(frame)
        else:
            self._drag = None

    def _on_motion(self, event):
        if self._drag:
            self._move_drag(event)

    def _on_release(self, event):
        self._drag = None

    def _move_drag(self, event):
        f = self._x_to_frame(event.x)
        if self._drag == "start":
            self.start = max(0, min(f, self.end - int(0.05 * RATE)))
        elif self._drag == "end":
            self.end = min(self.total, max(f, self.start + int(0.05 * RATE)))
        self._after_range_change()
        self._update_dynamic()

    def _nudge(self, which, delta):
        if self.total <= 0 or which not in ("start", "end"):
            return
        if which == "start":
            self.start = max(0, min(self.start + delta, self.end - int(0.05 * RATE)))
        else:
            self.end = min(self.total, max(self.end + delta, self.start + int(0.05 * RATE)))
        self._active_handle = which
        self._after_range_change()
        self._update_hint()
        self._update_dynamic()

    def _on_wheel(self, event):
        if not self._active_handle or self.total <= 0:
            return None
        try:
            delta = int(getattr(event, "delta", 0) or 0)
        except Exception:
            delta = 0
        if delta == 0:
            return None
        mag = max(1, int(round(abs(delta) / 120.0)))
        direction = 1 if delta > 0 else -1
        state = int(getattr(event, "state", 0) or 0)
        seconds = 0.1 if (state & 0x0001) else MIN_WHEEL_STEP
        step = int(round(seconds * RATE)) * direction * mag
        self._nudge(self._active_handle, step)
        return "break"

    def _reset(self):
        self.start, self.end = 0, self.total
        self._stop()
        self._playhead = 0
        self._play_from = 0
        self._update_dynamic()

    def _after_range_change(self):
        """Selection changed: stop preview and keep the playhead inside it."""
        if getattr(self, "_playing", False):
            try:
                if sd is not None:
                    sd.stop()
            except Exception:
                pass
        self._playing = False
        self._playhead = max(self.start, min(getattr(self, "_playhead", self.start), self.end))
        self._play_from = self._playhead

    def _preview(self):
        self._play_audio_from(self.start)

    def _stop(self):
        if sd is not None:
            try:
                sd.stop()
            except Exception:
                pass
        self._playing = False
        self._prog_scrub = False
        self._cancel_tick()

    def _save(self):
        if self.pcm is None:
            return
        name = self.name_var.get().strip()[:30]
        if not name:
            self._set_err("名称不能为空")
            return
        if self.end - self.start < int(0.05 * RATE):
            self._set_err("保留片段太短（至少 0.05 秒）")
            return
        self._stop()
        try:
            trimmed = np.ascontiguousarray(self.pcm[self.start:self.end], dtype=np.int16)
            new_snd = self.board.lib.import_pcm(trimmed, name=name,
                                                gain=float(self.snd.get("gain", 1.0)))
        except Exception as exc:
            self._set_err("保存失败：" + str(exc)[:100])
            return
        try:
            with self.board._pcm_lock:
                self.board._pcm[new_snd["id"]] = trimmed
                self.board._decode_errors.pop(new_snd["id"], None)
        except Exception:
            pass
        try:
            self.board._rebuild_grid()
            self.board._refresh_wheel_editor()
            self.board._set_status("已保存剪辑「%s」（新增语音包，原文件未改）" % name, "ok")
        except Exception:
            pass
        # 保存后保持剪辑窗口打开，继续保留原音频与当前选区，方便连续裁剪多个片段。
        self._set_ok("已保存为新语音包「%s」；窗口保持打开，可继续调整选区再保存。" % name)
        self.after(20, self._grab)

    def _close(self):
        self._stop()
        self._cancel_tick()
        for job_name in ("_resize_job",):
            job = getattr(self, job_name, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
                setattr(self, job_name, None)
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass
        cb = getattr(self, "_on_close_cb", None)
        if cb is not None:
            try:
                self.board.win.after(10, cb)
            except Exception:
                pass


def apply_theme(p):
    global BG, CARD, CARD2, LINE, ON, ON_TX, ON_HOVER, ON_DIM, HOVER
    global TEXT, MUTED, SUB, ERR_C, OK_C, WARN_C, PLAY_BG, WAVE_BASE
    BG, CARD, CARD2, LINE = p["bg"], p["card"], p["card2"], p["line"]
    ON = p["on"]
    ON_TX = p.get("on_tx", "#ffffff")
    ON_HOVER = p.get("on_hover", ON)
    ON_DIM = p.get("on_dim", CARD2)
    HOVER = p.get("hover", CARD2)
    TEXT, MUTED, SUB = p["text"], p["muted"], p["sub"]
    ERR_C = p["err"]
    OK_C = p.get("ok", "#4ade80")
    WARN_C = p.get("warn", "#ffd166")
    PLAY_BG = p.get("play_bg", ON_DIM)
    WAVE_BASE = _mix(p.get("line", LINE), p.get("muted", MUTED), 0.45)
