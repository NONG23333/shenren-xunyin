# -*- coding: utf-8 -*-
"""Simple audio trim dialog (waveform + start/end handles + preview)."""
import tkinter as tk
import time

import numpy as np

try:
    import sounddevice as sd
except Exception:
    sd = None

BG = "#0e1016"
CARD = "#171a23"
CARD2 = "#212634"
LINE = "#2b3242"
ON = "#7b61ff"
TEXT = "#eef0f6"
MUTED = "#8b93a8"
SUB = "#a7aec2"
ERR_C = "#f87171"

RATE = 48000


class AudioTrimDialog(tk.Toplevel):
    def __init__(self, board, snd, sid, on_close=None):
        super().__init__(board.win, bg=CARD)
        self.board = board
        self._on_close_cb = on_close
        self.snd = dict(snd)
        self.sid = sid
        self.title("剪辑音频 · 神人讯音")
        self.resizable(False, False)
        self.configure(highlightthickness=1, highlightbackground=ON)
        w, h = 720, 524
        try:
            x = board.win.winfo_rootx() + max(0, (board.win.winfo_width() - w) // 2)
            y = board.win.winfo_rooty() + 60
        except Exception:
            x, y = 200, 80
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
        self._playing = False
        self._play_from = 0
        self._playhead = 0
        self._play_started = 0.0
        self._tick_job = None
        self._prog_scrub = False
        self._last_restart = 0.0
        self._playhead_item = None

        tk.Label(self, text="剪辑「%s」" % (snd.get("name") or "语音"), bg=CARD, fg=TEXT,
                 font=("Microsoft YaHei UI", 13, "bold"), anchor="w").pack(
            fill="x", padx=18, pady=(16, 2))
        tk.Label(self, text="拖动两侧手柄选择要保留的片段；保存后会新增一条语音包，原文件保持不变。",
                 bg=CARD, fg=MUTED, font=("Microsoft YaHei UI", 8), anchor="w").pack(
            fill="x", padx=18, pady=(0, 10))

        if self.pcm is None:
            tk.Label(self, text="无法读取音频：" + (self.err or "未知错误"), bg=CARD, fg=ERR_C,
                     justify="left", anchor="w", wraplength=660,
                     font=("Microsoft YaHei UI", 9)).pack(fill="x", padx=18, pady=20)
            self._btn(self, "关闭", self._close, padx=14).pack(pady=10)
            self.after(40, self._grab)
            return

        self.canvas = tk.Canvas(self, width=680, height=190, bg=CARD2,
                                highlightthickness=1, highlightbackground=LINE, bd=0,
                                cursor="hand2")
        self.canvas.pack(padx=18, pady=(0, 6))
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)

        # 试听进度条（只覆盖当前选区；可拖动跳转并立即试听）
        prow = tk.Frame(self, bg=CARD)
        prow.pack(fill="x", padx=18, pady=(0, 6))
        self.progress_canvas = tk.Canvas(prow, width=560, height=22, bg=CARD,
                                         highlightthickness=0, bd=0, cursor="hand2")
        self.progress_canvas.pack(side="left", fill="x", expand=True)
        self.progress_canvas.bind("<ButtonPress-1>", self._on_prog_press)
        self.progress_canvas.bind("<B1-Motion>", self._on_prog_motion)
        self.progress_canvas.bind("<ButtonRelease-1>", self._on_prog_release)
        self.progress_canvas.bind("<Configure>", lambda e: self._draw_progress())
        self.progress_time = tk.Label(prow, text="0:00.0 / 0:00.0", bg=CARD, fg=MUTED,
                                      font=("Microsoft YaHei UI", 8), width=16, anchor="e")
        self.progress_time.pack(side="left", padx=(8, 0))

        self.range_lbl = tk.Label(self, text="", bg=CARD, fg=SUB,
                                  font=("Microsoft YaHei UI", 9), anchor="w")
        self.range_lbl.pack(fill="x", padx=18)

        ctl = tk.Frame(self, bg=CARD)
        ctl.pack(fill="x", padx=18, pady=(10, 0))
        self._btn(ctl, "▶ 试听选区", self._preview, accent=True, padx=12).pack(side="left")
        self._btn(ctl, "■ 停止", self._stop, padx=10).pack(side="left", padx=(6, 0))
        self._btn(ctl, "起点 −0.1s", lambda: self._nudge("start", -int(0.1 * RATE)),
                  padx=8).pack(side="left", padx=(18, 4))
        self._btn(ctl, "起点 ＋0.1s", lambda: self._nudge("start", int(0.1 * RATE)),
                  padx=8).pack(side="left", padx=(0, 4))
        self._btn(ctl, "终点 −0.1s", lambda: self._nudge("end", -int(0.1 * RATE)),
                  padx=8).pack(side="left", padx=(0, 4))
        self._btn(ctl, "终点 ＋0.1s", lambda: self._nudge("end", int(0.1 * RATE)),
                  padx=8).pack(side="left")
        self._btn(ctl, "重置", self._reset, padx=10).pack(side="right")

        nf = tk.Frame(self, bg=CARD)
        nf.pack(fill="x", padx=18, pady=(12, 0))
        tk.Label(nf, text="新语音包名称", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left", padx=(0, 8))
        self.name_var = tk.StringVar(value=((snd.get("name") or "语音") + "（剪辑）")[:30])
        self.name_entry = tk.Entry(nf, textvariable=self.name_var, bg=CARD2, fg=TEXT,
                                   insertbackground=TEXT, relief="flat",
                                   font=("Microsoft YaHei UI", 10), highlightthickness=1,
                                   highlightbackground=LINE, highlightcolor=ON)
        self.name_entry.pack(side="left", fill="x", expand=True, ipady=4)

        self.err_lbl = tk.Label(self, text="", bg=CARD, fg=ERR_C, anchor="w",
                                font=("Microsoft YaHei UI", 8))
        self.err_lbl.pack(fill="x", padx=18, pady=(8, 0))

        foot = tk.Frame(self, bg=CARD)
        foot.pack(fill="x", padx=18, pady=(8, 14), side="bottom")
        self._btn(foot, "取消", self._close, padx=12).pack(side="right")
        self._btn(foot, "保存为新语音包", self._save, accent=True, padx=14).pack(
            side="right", padx=(0, 6))

        self._draw_wave()
        self.after(40, self._grab)
        self.after(50, self._draw_wave)

    def _btn(self, parent, text, cmd, accent=False, padx=10):
        b = tk.Button(parent, text=text, command=cmd,
                      bg=(ON if accent else CARD2), fg=("#ffffff" if accent else SUB),
                      relief="flat", bd=0, padx=padx, pady=5,
                      font=("Microsoft YaHei UI", 9), cursor="hand2",
                      activebackground=("#8d76ff" if accent else "#2b3244"),
                      activeforeground="#ffffff", highlightthickness=0, takefocus=0)
        return b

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
            self.err_lbl.configure(text=text, fg="#4ade80")
        except Exception:
            pass

    def _draw_wave(self):
        cv = self.canvas
        cv.delete("all")
        W, H = int(cv.cget("width")), int(cv.cget("height"))
        cv.create_rectangle(0, 0, W, H, fill=CARD2, outline="")
        if self.total <= 0:
            return
        # selection background
        x1 = int(W * self.start / self.total)
        x2 = int(W * self.end / self.total)
        cv.create_rectangle(x1, 0, x2, H, fill="#241f45", outline="")
        # waveform
        pcm = self.pcm
        mono = np.abs(pcm.astype(np.int32)).max(axis=1)
        bins = max(1, W)
        step = max(1, len(mono) // bins)
        mid = H / 2.0
        amp = (H / 2.0) - 14
        for x in range(W):
            a = x * step
            b = min(len(mono), a + step)
            if a >= len(mono):
                break
            peak = int(mono[a:b].max()) if b > a else 0
            hh = int(amp * peak / 32768.0)
            if hh < 1:
                continue
            inside = x1 <= x <= x2
            cv.create_line(x, mid - hh, x, mid + hh, fill=(ON if inside else "#4a4f63"))
        # handles
        for pos, label in ((self.start, "起"), (self.end, "终")):
            x = int(W * pos / self.total)
            x = max(2, min(W - 2, x))
            cv.create_line(x, 0, x, H, fill="#ffffff", width=2)
            cv.create_rectangle(x - 5, 4, x + 5, 24, fill=ON, outline="#ffffff", width=1)
            cv.create_text(x, 44, text=label, fill="#ffffff", font=("Microsoft YaHei UI", 8, "bold"))
        # playhead (updated by the preview timer without redrawing the waveform)
        px = int(W * max(0, min(self._playhead, self.total)) / self.total)
        self._playhead_item = cv.create_line(px, 0, px, H, fill="#ffd166", width=2,
                                             dash=(5, 3))
        cv.create_text(W - 10, 14, text="%.2f 秒" % (self.total / float(RATE)), anchor="e",
                       fill=MUTED, font=("Microsoft YaHei UI", 8))
        self.range_lbl.configure(
            text="起始 %.2f 秒  ·  结束 %.2f 秒  ·  保留 %.2f 秒（原长 %.2f 秒）" % (
                self.start / float(RATE), self.end / float(RATE),
                (self.end - self.start) / float(RATE), self.total / float(RATE)))
        self._draw_progress()

    @staticmethod
    def _fmt_pos(seconds):
        try:
            seconds = max(0.0, float(seconds))
        except Exception:
            seconds = 0.0
        minutes = int(seconds) // 60
        return "%d:%04.1f" % (minutes, seconds - minutes * 60)

    def _move_playhead(self):
        if self.total <= 0:
            return
        try:
            cv = self.canvas
            W, H = int(cv.cget("width")), int(cv.cget("height"))
            x = int(W * max(0, min(self._playhead, self.total)) / self.total)
            if self._playhead_item is not None:
                cv.coords(self._playhead_item, x, 0, x, H)
                cv.tag_raise(self._playhead_item)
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
            y = 11
            cv.create_line(x0, y, x1, y, fill=LINE, width=5, capstyle="round")
            span = max(1, self.end - self.start)
            ratio = 0.0
            if span > 0:
                ratio = max(0.0, min(1.0, (self._playhead - self.start) / float(span)))
            if ratio > 0:
                xe = x0 + (x1 - x0) * ratio
                cv.create_line(x0, y, xe, y, fill=ON, width=5, capstyle="round")
                cv.create_oval(xe - 5, y - 5, xe + 5, y + 5, fill="#ffffff", outline=ON, width=2)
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
        W = int(self.canvas.cget("width"))
        return int(max(0, min(self.total, round(x * self.total / float(W)))))

    def _handle_at(self, x):
        W = int(self.canvas.cget("width"))
        xs = W * self.start / self.total
        xe = W * self.end / self.total
        if abs(x - xs) <= abs(x - xe):
            return ("start", xs)
        return ("end", xe)

    def _on_press(self, event):
        if self.total <= 0:
            return
        W = int(self.canvas.cget("width"))
        xs = W * self.start / self.total
        xe = W * self.end / self.total
        if abs(event.x - xs) <= 10 and abs(event.x - xs) <= abs(event.x - xe):
            self._drag = "start"
        elif abs(event.x - xe) <= 10:
            self._drag = "end"
        elif xs < event.x < xe:
            # drag the closer handle when clicking inside the selection
            self._drag = "start" if abs(event.x - xs) < abs(event.x - xe) else "end"
        else:
            self._drag = "start" if event.x < xs else "end"
        self._move_drag(event)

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
        self._draw_wave()

    def _nudge(self, which, delta):
        if self.total <= 0:
            return
        if which == "start":
            self.start = max(0, min(self.start + delta, self.end - int(0.05 * RATE)))
        else:
            self.end = min(self.total, max(self.end + delta, self.start + int(0.05 * RATE)))
        self._after_range_change()
        self._draw_wave()

    def _reset(self):
        self.start, self.end = 0, self.total
        self._stop()
        self._playhead = 0
        self._move_playhead()
        self._draw_wave()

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
    global BG, CARD, CARD2, LINE, ON, TEXT, MUTED, SUB, ERR_C
    BG, CARD, CARD2, LINE = p["bg"], p["card"], p["card2"], p["line"]
    ON, TEXT, MUTED, SUB, ERR_C = p["on"], p["text"], p["muted"], p["sub"], p["err"]
