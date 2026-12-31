# -*- coding: utf-8 -*-
"""Wheel editor tab (mixin for SoundBoardWindow).

Provides multiple wheel presets, drag & drop from the sound library into
sectors, sector swapping, auto/manual layout and appearance settings.
"""
import copy
import math
import time
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog
try:
    from tkinter import ttk
except Exception:
    ttk = None

import wheel_model
import wheel_render
import wheel_transfer
try:
    from ui_kit import ToggleSwitch, RoundedCard, RoundedButton, make_scrollbar
except Exception:
    ToggleSwitch = RoundedCard = RoundedButton = None
    make_scrollbar = None
try:
    from PIL import ImageTk
except Exception:
    ImageTk = None

BG = "#0e1016"
CARD = "#171a23"
CARD2 = "#212634"
LINE = "#2b3242"
ON = "#7b61ff"
ON_DIM = "#2E2858"
TEXT = "#eef0f6"
MUTED = "#8b93a8"
SUB = "#a7aec2"

PREVIEW_SIZE = 440
PREVIEW_R = 190.0
PREVIEW_RING = 68.0
PREVIEW_CENTER = 62.0


class WheelEditorMixin:
    # ---------- build ----------
    def _build_wheel_tab(self, parent):
        st = self.lib.get()
        # ---- trigger settings (moved here from the old all-in-one card) ----
        if RoundedCard is not None:
            card = RoundedCard(parent, bg=BG, fill=CARD, border=LINE, radius=20)
            card.pack(fill="x", pady=(0, 10))
            body = tk.Frame(card.body, bg=CARD)
            body.pack(fill="x", padx=12, pady=8)
        else:
            card = tk.Frame(parent, bg=CARD, highlightthickness=1, highlightbackground=LINE)
            card.pack(fill="x", pady=(0, 10))
            body = tk.Frame(card, bg=CARD)
            body.pack(fill="x", padx=14, pady=9)

        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=2)
        self.wheel_on = tk.BooleanVar(value=bool(st.get("wheel_on", False)))
        self._toggle(row, self.wheel_on, self._on_wheel_toggle).pack(side="left")
        self.wheel_mode_lbl = tk.Label(row, text="按住语音键打开转盘", bg=CARD, fg=TEXT,
                                       font=("Microsoft YaHei UI", 9))
        self.wheel_mode_lbl.pack(side="left", padx=(9, 0))
        self.ptt_btn = self._btn(row, "语音键：" + self._pretty_ptt(), self._change_ptt_key, padx=8)
        self.ptt_btn.pack(side="right")
        self._btn(row, "", lambda: self._fade_step(20), icon="plus", padx=7).pack(side="right")
        self.fade_lbl = tk.Label(row, text=self._fade_text(), bg=CARD, fg=TEXT, width=6,
                                 font=("Microsoft YaHei UI", 9, "bold"))
        self.fade_lbl.pack(side="right")
        self._btn(row, "", lambda: self._fade_step(-20), icon="minus", padx=7).pack(side="right", padx=(4, 0))
        tk.Label(row, text="停止淡出", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="right", padx=(0, 6))
        self._btn(row, "", lambda: self._dwell_step(0.2), icon="plus", padx=7).pack(side="right")
        self.dwell_lbl = tk.Label(row, text=self._dwell_text(), bg=CARD, fg=TEXT, width=6,
                                  font=("Microsoft YaHei UI", 9, "bold"))
        self.dwell_lbl.pack(side="right")
        self._btn(row, "", lambda: self._dwell_step(-0.2), icon="minus", padx=7).pack(side="right", padx=(4, 0))
        tk.Label(row, text="选中等待", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="right", padx=(0, 6))

        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(4, 2))
        self.preselect_var = tk.BooleanVar(value=bool(st.get("preselect_mode", False)))
        self._toggle(row, self.preselect_var, self._on_preselect_toggle).pack(side="left")
        tk.Label(row, text="预选模式", bg=CARD, fg=TEXT,
                 font=("Microsoft YaHei UI", 9)).pack(side="left", padx=(9, 0))
        tk.Label(row, text="先选好，再按一次语音键播放", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left", padx=(8, 0))
        self.pre_lbl = tk.Label(row, text="已预选：无", bg=CARD, fg=MUTED,
                                font=("Microsoft YaHei UI", 8))
        self.pre_lbl.pack(side="left", padx=(12, 0))
        self.replay_btn = self._btn(row, self._replay_text(), self._change_replay_key, padx=8)
        self.replay_btn.pack(side="right", padx=(8, 0))
        self.replay_clear_btn = tk.Button(row, text="×", command=self._clear_replay_key, bg=CARD,
                                          fg=MUTED, relief="flat", bd=0, padx=4, pady=3,
                                          font=("Microsoft YaHei UI", 9), cursor="hand2",
                                          activebackground=CARD, activeforeground="#f87171",
                                          highlightthickness=0, takefocus=0)
        if self.lib.state.get("replay_hotkey"):
            self.replay_clear_btn.pack(side="right", padx=(2, 0))

        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(4, 2))
        tk.Label(row, text="轮盘键", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left")
        self.wheel_open_btn = self._btn(row, self._wheel_open_text(),
                                        self._change_wheel_open_key, padx=8)
        self.wheel_open_btn.pack(side="left", padx=(8, 0))
        self.wheel_open_clear_btn = tk.Button(row, text="×", command=self._clear_wheel_open_key,
                                              bg=CARD, fg=MUTED, relief="flat", bd=0, padx=4, pady=3,
                                              font=("Microsoft YaHei UI", 9), cursor="hand2",
                                              activebackground=CARD, activeforeground="#f87171",
                                              highlightthickness=0, takefocus=0)
        if self.lib.state.get("wheel_open_key"):
            self.wheel_open_clear_btn.pack(side="left", padx=(2, 0))
        tk.Label(row, text="轮盘键只选不播；语音键触发已预选", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="right")
        self._update_wheel_key_labels()

        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(4, 2))
        tk.Label(row, text="选盘方式", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left")
        self.wheel_pick_btns = {}
        for mode, label in (("dwell", "悬停计时"), ("release", "松开选择"),
                            ("keyboard", "键盘数字键")):
            b = self._btn(row, label, lambda m=mode: self._set_wheel_pick_mode(m), padx=8)
            b.pack(side="left", padx=(8 if mode == "dwell" else 6, 0))
            self.wheel_pick_btns[mode] = b
        tk.Label(row, text="键盘模式用数字键 1-8，不移动鼠标", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="right")
        self._refresh_wheel_pick_buttons()

        row = tk.Frame(body, bg=CARD)
        row.pack(fill="x", pady=(4, 2))
        tk.Label(row, text="切换转盘", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left")
        self.wheel_switch_btn = self._btn(row, self._switch_text(), self._change_wheel_switch_key,
                                          padx=8)
        self.wheel_switch_btn.pack(side="left", padx=(8, 0))
        self.wheel_switch_clear_btn = tk.Button(row, text="×", command=self._clear_wheel_switch_key,
                                                bg=CARD, fg=MUTED, relief="flat", bd=0, padx=4, pady=3,
                                                font=("Microsoft YaHei UI", 9), cursor="hand2",
                                                activebackground=CARD, activeforeground="#f87171",
                                                highlightthickness=0, takefocus=0)
        if self.lib.state.get("wheel_switch_hotkey"):
            self.wheel_switch_clear_btn.pack(side="left", padx=(2, 0))
        tk.Label(row, text="按下后弹出转盘选择器，再选要用的那一套", bg=CARD, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="right")

        top = tk.Frame(parent, bg=BG)
        top.pack(fill="x", pady=(0, 10))
        self.wheel_current_lbl = tk.Label(top, text="当前：", bg=BG, fg=TEXT,
                                          font=("Microsoft YaHei UI", 10, "bold"))
        self.wheel_current_lbl.pack(side="left", padx=(0, 14))
        for text, cmd, icon in (
                ("新建", self._new_wheel_preset, "plus"),
                ("复制", self._duplicate_wheel_preset, "folder"),
                ("重命名", self._rename_wheel_preset, "edit"),
                ("删除", self._delete_wheel_preset, "trash"),
                ("保存", self._save_wheel_presets, "check"),
                ("导出转盘", self._export_wheel_preset, None),
                ("导入转盘", self._import_wheel_preset, None)):
            self._btn(top, text, cmd, icon=icon, padx=8).pack(side="left", padx=(0, 6))
        self.wheel_active_lbl = tk.Label(top, text="", bg=BG, fg=MUTED,
                                         font=("Microsoft YaHei UI", 8))
        self.wheel_active_lbl.pack(side="right")

        body = tk.Frame(parent, bg=BG)
        body.pack(fill="both", expand=True)
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)

        # ---- left: 转盘列表 + 语音包库（宽屏并排，窄屏上下） ----
        left = tk.Frame(body, bg=BG)
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 14))
        self._we_left = left
        pcol = tk.Frame(left, bg=BG)
        pcol.grid(row=0, column=0, sticky="nw")
        self._we_preset_col = pcol
        tk.Label(pcol, text="转盘列表", bg=BG, fg=TEXT,
                 font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")
        tk.Label(pcol, text="开关 = 是否出现在切换选择器里；点名字切换", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(anchor="w", pady=(2, 4))
        pf = tk.Frame(pcol, bg=BG)
        pf.pack(fill="both", expand=True, pady=(0, 10))
        self.preset_canvas = tk.Canvas(pf, width=230, height=146, bg=BG,
                                       highlightthickness=0, bd=0, yscrollincrement=50)
        psb = (make_scrollbar(pf, self.preset_canvas.yview) if make_scrollbar is not None
               else tk.Scrollbar(pf, orient="vertical", command=self.preset_canvas.yview,
                                 bg=CARD2, troughcolor=BG, highlightthickness=0, bd=0, width=10))
        self.preset_canvas.configure(yscrollcommand=psb.set)
        psb.pack(side="right", fill="y")
        self.preset_canvas.pack(side="left", fill="both", expand=True)
        if getattr(self, "_scroll_hub", None) is not None:
            self._scroll_hub.add(pf, self.preset_canvas)
        self.preset_inner = tk.Frame(self.preset_canvas, bg=BG)
        self._preset_inner_win = self.preset_canvas.create_window((0, 0), window=self.preset_inner, anchor="nw")
        self.preset_inner.bind("<Configure>", lambda e: self.preset_canvas.configure(scrollregion=self.preset_canvas.bbox("all")))
        self.preset_canvas.bind("<Configure>", lambda e: self.preset_canvas.itemconfigure(self._preset_inner_win, width=e.width))

        lcol = tk.Frame(left, bg=BG)
        self._we_lib_col = lcol
        tk.Label(lcol, text="语音包库", bg=BG, fg=TEXT,
                 font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")
        tk.Label(lcol, text="点击试听，按住拖到右侧扇区", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(anchor="w", pady=(2, 6))
        lf = tk.Frame(lcol, bg=BG)
        lf.pack(fill="both", expand=True)
        self.wheel_lib_canvas = tk.Canvas(lf, width=232, height=230, bg=BG,
                                          highlightthickness=0, bd=0, yscrollincrement=22)
        lsb = (make_scrollbar(lf, self.wheel_lib_canvas.yview) if make_scrollbar is not None
               else tk.Scrollbar(lf, orient="vertical", command=self.wheel_lib_canvas.yview,
                                 bg=CARD2, troughcolor=BG, highlightthickness=0, bd=0, width=10))
        self.wheel_lib_canvas.configure(yscrollcommand=lsb.set)
        lsb.pack(side="right", fill="y")
        self.wheel_lib_canvas.pack(side="left", fill="both", expand=True)
        if getattr(self, "_scroll_hub", None) is not None:
            self._scroll_hub.add(lf, self.wheel_lib_canvas)
        self.wheel_lib_canvas._scroll_notify = self._note_wheel_lib_scroll
        self.wheel_lib_inner = tk.Frame(self.wheel_lib_canvas, bg=BG)
        self._wheel_lib_win = self.wheel_lib_canvas.create_window(
            (0, 0), window=self.wheel_lib_inner, anchor="nw")
        self.wheel_lib_inner.bind("<Configure>", lambda e: self.wheel_lib_canvas.configure(
            scrollregion=self.wheel_lib_canvas.bbox("all")))
        self.wheel_lib_canvas.bind("<Configure>", lambda e: self.wheel_lib_canvas.itemconfigure(
            self._wheel_lib_win, width=e.width))
        self._wheel_lib_ids = []
        self._wheel_lib_cards = []
        self._we_wide_lists = None
        self._we_layout_left(900)
        body.bind("<Configure>", self._we_on_body_configure, add="+")

        # ---- center: preview ----
        center = tk.Frame(body, bg=BG)
        center.grid(row=0, column=1, sticky="nsew")
        holder = tk.Frame(center, bg=BG)
        holder.pack(fill="both", expand=True)
        self._wheel_preview_holder = holder
        self._preview_canvas_size = PREVIEW_SIZE
        self.wheel_preview = tk.Canvas(holder, width=PREVIEW_SIZE, height=PREVIEW_SIZE,
                                       bg=BG, highlightthickness=0, bd=0, cursor="hand2")
        self.wheel_preview.pack(expand=True, anchor="center")
        self.wheel_preview.bind("<ButtonPress-1>", self._on_wheel_preview_press)
        self.wheel_preview.bind("<B1-Motion>", self._on_wheel_drag_motion)
        self.wheel_preview.bind("<ButtonRelease-1>", self._on_wheel_drag_release)
        self.wheel_preview.bind("<Button-3>", self._on_wheel_preview_right)
        self.wheel_preview.bind("<Double-Button-1>", self._on_wheel_preview_right)
        holder.bind("<Configure>", self._on_wheel_preview_holder_configure)
        tk.Label(center, text="拖左侧语音包到格子可放置；点格子选中，右键或双击可写备注",
                 bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 8)).pack(pady=(6, 0))

        # ---- right: style & layout controls (scrollable when the window is short) ----
        rcol = tk.Frame(body, bg=BG)
        rcol.grid(row=0, column=2, sticky="nse", padx=(14, 0))
        self.wheel_right_canvas = tk.Canvas(rcol, bg=BG, width=222, highlightthickness=0,
                                            bd=0, yscrollincrement=22)
        rsb = (make_scrollbar(rcol, self.wheel_right_canvas.yview) if make_scrollbar is not None
               else tk.Scrollbar(rcol, orient="vertical", command=self.wheel_right_canvas.yview,
                                 bg=CARD2, troughcolor=BG, highlightthickness=0, bd=0, width=10))
        self.wheel_right_canvas.configure(yscrollcommand=rsb.set)
        rsb.pack(side="right", fill="y")
        self.wheel_right_canvas.pack(side="left", fill="both", expand=True)
        if getattr(self, "_scroll_hub", None) is not None:
            self._scroll_hub.add(rcol, self.wheel_right_canvas)
        right = tk.Frame(self.wheel_right_canvas, bg=BG)
        self._wheel_right_win = self.wheel_right_canvas.create_window(
            (0, 0), window=right, anchor="nw")
        right.bind("<Configure>", lambda e: self.wheel_right_canvas.configure(
            scrollregion=self.wheel_right_canvas.bbox("all")))
        self.wheel_right_canvas.bind("<Configure>", lambda e: self.wheel_right_canvas.itemconfigure(
            self._wheel_right_win, width=e.width))

        tk.Label(right, text="转盘外观", bg=BG, fg=TEXT,
                 font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w", pady=(0, 4))
        self.wheel_sectors_lbl = self._we_stepper(right, "扇区数",
                                                 lambda: self._wheel_sectors_step(-1),
                                                 lambda: self._wheel_sectors_step(1))
        size_box = tk.Frame(right, bg=BG)
        size_box.pack(fill="x", pady=3)
        size_head = tk.Frame(size_box, bg=BG)
        size_head.pack(fill="x")
        tk.Label(size_head, text="大小（全部转盘同步）", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left")
        self.wheel_size_lbl = tk.Label(size_head, text="", bg=BG, fg=TEXT,
                                       font=("Microsoft YaHei UI", 9, "bold"))
        self.wheel_size_lbl.pack(side="right")
        self._wheel_size_guard = False
        if ttk is not None:
            self.wheel_size_scale = ttk.Scale(
                size_box, from_=wheel_model.WHEEL_MIN_SIZE,
                to=wheel_model.WHEEL_MAX_SIZE, orient="horizontal",
                command=self._on_wheel_size_scale, style="Wheel.Horizontal.TScale")
        else:
            self.wheel_size_scale = tk.Scale(
                size_box, from_=wheel_model.WHEEL_MIN_SIZE,
                to=wheel_model.WHEEL_MAX_SIZE, orient="horizontal", showvalue=0,
                command=self._on_wheel_size_scale, bg=BG, fg=TEXT, troughcolor=CARD2,
                highlightthickness=0, bd=0, activebackground=ON, sliderrelief="flat")
        self.wheel_size_scale.pack(fill="x", pady=(2, 0))
        self.wheel_size_scale.bind("<ButtonPress-1>", self._on_wheel_size_press)
        self.wheel_size_scale.bind("<ButtonRelease-1>", self._on_wheel_size_release)
        try:
            self.wheel_size_scale.set(int(self.lib.state.get(
                "wheel_size", self._we_active().get("size", 520))))
        except Exception:
            pass
        self.wheel_opacity_lbl = self._we_stepper(right, "透明度",
                                                 lambda: self._wheel_opacity_step(-0.05),
                                                 lambda: self._wheel_opacity_step(0.05))
        self.wheel_rings_lbl = self._we_stepper(right, "本格环切",
                                                lambda: self._wheel_ring_step(-1),
                                                lambda: self._wheel_ring_step(1))
        self.wheel_sens_lbl = self._we_stepper(right, "相对灵敏度",
                                               lambda: self._wheel_sens_step(-0.05),
                                               lambda: self._wheel_sens_step(0.05))
        color_row = tk.Frame(right, bg=BG)
        color_row.pack(fill="x", pady=(3, 0))
        self.wheel_base_btn = self._we_color_button(color_row, "底色", "base_color")
        self.wheel_hi_btn = self._we_color_button(color_row, "高亮色", "highlight_color")
        self.wheel_text_btn = self._we_color_button(color_row, "文字色", "text_color")
        for _i, _b in enumerate((self.wheel_base_btn, self.wheel_hi_btn, self.wheel_text_btn)):
            _b.pack(side="left", fill="x", expand=True, padx=(0 if _i == 0 else 3, 0))

        tk.Label(right, text="排布模式", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(anchor="w", pady=(10, 4))
        mode_row = tk.Frame(right, bg=BG)
        mode_row.pack(fill="x")
        self.wheel_mode_auto_btn = tk.Button(
            mode_row, text="自动（跟随库存）", command=lambda: self._wheel_set_mode("auto"),
            bg=CARD2, fg=SUB, relief="flat", bd=0, padx=8, pady=5,
            font=("Microsoft YaHei UI", 8), cursor="hand2", activebackground=ON,
            activeforeground="#ffffff", highlightthickness=0, takefocus=0)
        self.wheel_mode_auto_btn.pack(side="left", fill="x", expand=True)
        self.wheel_mode_manual_btn = tk.Button(
            mode_row, text="手动排布", command=lambda: self._wheel_set_mode("manual"),
            bg=CARD2, fg=SUB, relief="flat", bd=0, padx=8, pady=5,
            font=("Microsoft YaHei UI", 8), cursor="hand2", activebackground=ON,
            activeforeground="#ffffff", highlightthickness=0, takefocus=0)
        self.wheel_mode_manual_btn.pack(side="left", fill="x", expand=True, padx=(6, 0))

        self._btn(right, "按库存顺序自动填充", self._wheel_auto_fill, icon="refresh",
                  padx=8).pack(fill="x", pady=(8, 0))
        self._btn(right, "清空本盘", self._wheel_clear, icon="trash",
                  padx=8).pack(fill="x", pady=(4, 0))

        tk.Label(right, text="当前选中", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(anchor="w", pady=(10, 2))
        self.wheel_slot_lbl = tk.Label(right, text="未选中扇区", bg=BG, fg=TEXT,
                                       font=("Microsoft YaHei UI", 9), anchor="w", justify="left",
                                       wraplength=210)
        self.wheel_slot_lbl.pack(fill="x")
        self.wheel_preview_btn = self._btn(right, "▶ 试听此格", self._wheel_preview_cell,
                                           accent=True, icon="play", padx=8)
        self.wheel_preview_btn.pack(fill="x", pady=(4, 0))
        self._btn(right, "清除此格", self._wheel_clear_slot, icon="close",
                  padx=8).pack(fill="x", pady=(4, 0))
        self.wheel_note_btn = self._btn(right, "备注此格…", self._wheel_edit_note, icon="edit",
                                        padx=8)
        self.wheel_note_btn.pack(fill="x", pady=(4, 0))

        self.wheel_status_lbl = tk.Label(
            right, text="", bg=BG, fg=MUTED, font=("Microsoft YaHei UI", 8),
            anchor="w", justify="left", wraplength=210)
        self.wheel_status_lbl.pack(fill="x", pady=(10, 0))

        self._wheel_editor_sel = None
        self._wheel_drag = None
        self._wheel_ghost = None
        self._wheel_ghost_lbl = None
        self._size_preview_overlay = None
        self._size_preview_pages = None
        self._size_preview_job = None
        self._size_preview_hide_job = None
        self._size_preview_hold = False
        self._size_preview_active = False
        self._wheel_preview_playing = False
        self._wheel_preview_sid = None
        self._wheel_preview_job = None

    def _we_stepper(self, parent, label, dec_cmd, inc_cmd):
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", pady=3)
        tk.Label(row, text=label, bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 8)).pack(side="left")
        self._btn(row, "", inc_cmd, icon="plus", padx=7).pack(side="right")
        lbl = tk.Label(row, text="", bg=BG, fg=TEXT, width=7,
                       font=("Microsoft YaHei UI", 9, "bold"))
        lbl.pack(side="right")
        self._btn(row, "", dec_cmd, icon="minus", padx=7).pack(side="right", padx=(0, 4))
        return lbl

    def _pretty_ptt(self):
        try:
            from soundboard import pretty_hotkey
            return pretty_hotkey(self.ptt_key)
        except Exception:
            return self.ptt_key

    def _we_color_button(self, parent, label, field):
        b = tk.Button(parent, text="", command=lambda: self._pick_wheel_color(field),
                      bg=CARD2, fg=TEXT, relief="flat", bd=0, padx=3, pady=4,
                      font=("Microsoft YaHei UI", 8), cursor="hand2",
                      activebackground=CARD2, activeforeground=TEXT, highlightthickness=1,
                      highlightbackground=LINE, takefocus=0, anchor="center",
                      justify="center")
        return b

    # ---------- helpers ----------
    def _we_presets(self):
        return self.lib.state.setdefault("wheel_presets", [])

    def _we_active(self):
        return self._wheel_active_preset()

    def _we_save(self):
        try:
            self.lib.save()
        except Exception:
            pass

    def _we_items(self):
        """Preview cells: flat list (sector-major) with ring-cut metadata."""
        preset = self._we_active()
        n = int(preset.get("sectors", 8))
        wheel_model.ensure_ring_fields(preset)
        geom = wheel_model.cell_geometry(preset)
        by_id = {s["id"]: s for s in self.lib.list_files()}
        sounds = self.lib.list_files()
        out = []
        for ci, (sector, band, bands) in enumerate(geom):
            if preset.get("mode") == "manual":
                sids = wheel_model.cell_sids(preset)
                sid = sids[ci] if ci < len(sids) else ""
            else:
                sid = sounds[ci]["id"] if ci < len(sounds) else ""
            snd = by_id.get(sid) if sid else None
            out.append({
                "sid": (sid if snd else ""),
                "label": ((snd.get("note") or snd.get("name") or "语音") if snd else ""),
                "name": (snd.get("name") or "") if snd else "",
                "sector": sector, "band": band, "bands": bands, "cell": ci,
                "empty": snd is None,
            })
        return out

    def _preview_display_size(self, actual_size):
        """Scale the live preview so the whole 360–1200px range is visible."""
        try:
            ratio = max(0.0, min(1.0, float(actual_size) / float(wheel_model.WHEEL_MAX_SIZE)))
        except Exception:
            ratio = 0.5
        try:
            limit = max(190, int(getattr(self, "_preview_canvas_size", PREVIEW_SIZE)) - 12)
        except Exception:
            limit = 428
        return int(max(190, min(limit, round(float(limit) * (ratio ** 0.35)))))

    def _on_wheel_preview_holder_configure(self, event):
        try:
            avail = min(int(event.width) - 8, int(event.height) - 8)
            new_size = max(360, min(860, int(avail)))
            if new_size != getattr(self, "_preview_canvas_size", PREVIEW_SIZE):
                self._preview_canvas_size = new_size
                self.wheel_preview.configure(width=new_size, height=new_size)
                self._we_draw_preview()
        except Exception:
            pass

    def _we_draw_preview(self):
        cv = self.wheel_preview
        cv.delete("all")
        preset = self._we_active()
        n = int(preset.get("sectors", 8))
        items = self._we_items()
        opacity = float(preset.get("opacity", 0.95))
        size = int(self.lib.state.get("wheel_size", preset.get("size", 520)))
        S = int(getattr(self, "_preview_canvas_size", PREVIEW_SIZE))
        if getattr(self, "_size_preview_active", False):
            # 拖动大小滑块期间只显示屏幕上的真实尺寸预览，这里收起编辑预览，
            # 避免两个转盘重叠以及背景蒙层频闪。
            cv.create_text(S / 2.0, S / 2.0 - 14, text="实际大小预览中…",
                           fill=TEXT, font=("Microsoft YaHei UI", 12, "bold"))
            cv.create_text(S / 2.0, S / 2.0 + 18,
                           text="请看屏幕正中的转盘\n松开滑块后恢复编辑预览",
                           fill=MUTED, font=("Microsoft YaHei UI", 9), justify="center")
            return
        if wheel_render.available() and ImageTk is not None:
            display = self._preview_display_size(size)
            top = "预览 · %d 扇区 · %d 格" % (n, len(items))
            footer = "大小 %d px · 透明度 %d%%" % (size, round(opacity * 100))
            wheel_img = wheel_render.render_wheel(
                items, preset, display, selected=self._wheel_editor_sel,
                title=(preset.get("name") or "转盘"),
                subtitle=("自动跟随库存" if preset.get("mode") == "auto" else "手动排布 · 可拖动"),
                top_label=top, footer=footer, alpha=opacity)
            bg = wheel_render.make_preview_backdrop(S)
            if wheel_img is not None and bg is not None:
                off = (S - display) // 2
                bg.alpha_composite(wheel_img, (max(0, off), max(0, off)))
                self._wheel_preview_photo = ImageTk.PhotoImage(bg.convert("RGB"))
                cv.create_image(0, 0, anchor="nw", image=self._wheel_preview_photo)
                return
        # ---- Pillow-less fallback (legacy Canvas drawing) ----
        if preset.get("mode") == "manual":
            pass
        sc = S / 520.0
        c = S / 2.0
        R, r = 232.0 * sc, 78.0 * sc
        outer = 250.0 * sc
        base_col = wheel_model.blend_color(preset.get("base_color", "#1f1f2b"), BG, 1 - opacity)
        hi_col = wheel_model.blend_color(preset.get("highlight_color", "#7b61ff"), BG, 1 - opacity)
        txt_col = wheel_model.blend_color(preset.get("text_color", "#eef0f6"), BG, 1 - opacity)
        alt_col = wheel_model.blend_color(base_col, hi_col, 0.10)
        ring_col = wheel_model.blend_color(base_col, "#ffffff", 0.22)
        outline_col = wheel_model.blend_color(base_col, "#ffffff", 0.30)
        muted_col = wheel_model.blend_color(txt_col, base_col, 0.45)
        cv.create_oval(c - outer, c - outer, c + outer, c + outer,
                       fill=base_col, outline=ring_col, width=2)
        step = 360.0 / n
        for i in range(n):
            it = next((x for x in items if x.get("sector") == i and x.get("band") == 0), None)
            a0 = math.radians(-90.0 + i * step)
            a1 = math.radians(-90.0 + (i + 1) * step)
            pts = []
            for k in range(9):
                a = a0 + (a1 - a0) * k / 8.0
                pts += [c + R * math.cos(a), c + R * math.sin(a)]
            for k in range(9):
                a = a1 + (a0 - a1) * k / 8.0
                pts += [c + r * math.cos(a), c + r * math.sin(a)]
            sel = (it is not None and it.get("cell") == self._wheel_editor_sel)
            fill = hi_col if sel else (base_col if i % 2 == 0 else alt_col)
            if (it is None or it.get("empty")) and not sel:
                fill = wheel_model.blend_color(base_col, "#000000", 0.25)
            outline = "#ffffff" if sel else outline_col
            cv.create_polygon(pts, fill=fill, outline=outline, width=2 if sel else 1)
            mid = (a0 + a1) / 2.0
            tx = c + (R + r) / 2.0 * math.cos(mid)
            ty = c + (R + r) / 2.0 * math.sin(mid)
            label = "空位" if (it is None or it.get("empty")) else (it.get("label") or "语音")
            short = label if len(label) <= 8 else label[:7] + "…"
            fg = "#ffffff" if sel else (muted_col if it is None else txt_col)
            fg_num = "#ffffff" if sel else (muted_col if it is None else hi_col)
            cv.create_text(tx, ty - 10, text=("·" if it is None else str(i + 1)),
                           fill=fg_num, font=("Microsoft YaHei UI", 9, "bold"))
            cv.create_text(tx, ty + 9, text=short, fill=fg, width=90,
                           font=("Microsoft YaHei UI", 8, "bold" if sel else "normal"))
        cc = PREVIEW_CENTER * sc
        cv.create_oval(c - cc, c - cc, c + cc, c + cc,
                       fill=wheel_model.blend_color(base_col, "#000000", 0.5),
                       outline=(hi_col if self._wheel_editor_sel is not None else outline_col), width=2)
        cv.create_text(c, c - 8, text=(preset.get("name") or "转盘"), fill="#ffffff",
                       font=("Microsoft YaHei UI", 10, "bold"))
        cv.create_text(c, c + 11, text="自动跟随库存" if preset.get("mode") == "auto" else "手动排布 · 可拖动",
                       fill=muted_col, font=("Microsoft YaHei UI", 7))
        cv.create_text(c, 18, text="预览 · %d 扇区" % n, fill=MUTED,
                       font=("Microsoft YaHei UI", 8))
        cv.create_text(c, S - 14, text="大小 %d px · 透明度 %d%%" % (int(self.lib.state.get(
            "wheel_size", preset.get("size", 520))),
                                                                    round(opacity * 100)),
                       fill=MUTED, font=("Microsoft YaHei UI", 8))

    def _we_refresh_preset_menu(self):
        presets = self._we_presets()
        active = self._we_active()
        if hasattr(self, "wheel_current_lbl"):
            self.wheel_current_lbl.configure(text="当前：" + active.get("name", ""))
        enabled = sum(1 for p in presets if p.get("enabled", True))
        if hasattr(self, "wheel_active_lbl"):
            self.wheel_active_lbl.configure(text="%d 套预设 · 已启用 %d 套" % (len(presets), enabled))
        self._we_rebuild_preset_list()

    def _we_rebuild_preset_list(self):
        if not hasattr(self, "preset_inner"):
            return
        for child in self.preset_inner.winfo_children():
            try:
                child.destroy()
            except Exception:
                pass
        active_id = self._we_active().get("id")
        for p in self._we_presets():
            pid = p.get("id")
            active = (pid == active_id)
            rowbg = ON_DIM if active else CARD
            if RoundedCard is not None:
                row = RoundedCard(self.preset_inner, bg=BG, fill=rowbg,
                                  border=(ON if active else LINE), radius=14)
                host = row.body
            else:
                row = tk.Frame(self.preset_inner, bg=rowbg, highlightthickness=1,
                               highlightbackground=(ON if active else LINE))
                host = row
            row.pack(fill="x", pady=2)
            var = tk.BooleanVar(value=bool(p.get("enabled", True)))
            if ToggleSwitch is not None:
                sw = ToggleSwitch(host, var,
                                  command=lambda pid=pid, v=var: self._on_wheel_enabled_toggle(pid, v),
                                  bg=rowbg, on_color=ON, off_color=CARD2, width=32, height=18)
            else:
                sw = tk.Checkbutton(host, variable=var, bg=rowbg, activebackground=rowbg,
                                    selectcolor=CARD2, bd=0, highlightthickness=0)
            sw.pack(side="left", padx=(8, 6), pady=7)
            lbl = tk.Label(host, text=(p.get("name") or "转盘") + ("  · 当前" if active else ""),
                           bg=rowbg, fg=(TEXT if active else SUB), anchor="w", cursor="hand2",
                           font=("Microsoft YaHei UI", 9, "bold" if active else "normal"))
            lbl.pack(side="left", fill="x", expand=True, padx=(0, 6), pady=6)
            lbl.bind("<Button-1>", lambda e, pid=pid: self._select_wheel_preset(pid))
            host.bind("<Button-1>", lambda e, pid=pid: self._select_wheel_preset(pid))
        try:
            # 少预设时把列表高度撑到能完整显示每一行，避免只露出半张卡片边框
            n = len(self._we_presets())
            self.preset_canvas.configure(height=min(340, max(146, n * 50 + 8)))
            self.preset_canvas.update_idletasks()
            self.preset_canvas.configure(scrollregion=self.preset_canvas.bbox("all"))
        except Exception:
            pass

    def _on_wheel_enabled_toggle(self, pid, var):
        presets = self._we_presets()
        target = next((p for p in presets if p.get("id") == pid), None)
        if target is None:
            return
        new = bool(var.get())
        others = [p for p in presets if p.get("id") != pid and p.get("enabled", True)]
        if not new and not others:
            var.set(True)
            self._wheel_note("至少保留一套启用的转盘")
            return
        target["enabled"] = new
        if not new and self.lib.state.get("wheel_preset") == pid and others:
            self.lib.state["wheel_preset"] = others[0]["id"]
        self._we_save()
        self._wheel_note("已%s「%s」" % ("启用" if new else "停用", target.get("name", "转盘")))
        try:
            self.win.after(10, self._refresh_wheel_editor)
        except Exception:
            pass

    def _switch_text(self):
        try:
            from soundboard import pretty_hotkey
        except Exception:
            pretty_hotkey = lambda s: s
        hk = self.lib.state.get("wheel_switch_hotkey") or ""
        return "切换转盘：" + (pretty_hotkey(hk) if hk else "未绑定")

    def _change_wheel_switch_key(self):
        try:
            from soundboard import normalize_hotkey, pretty_hotkey
        except Exception:
            return

        def done(combo):
            self.lib.state["wheel_switch_hotkey"] = normalize_hotkey(combo) or ""
            self._we_save()
            self.wheel_switch_btn.configure(text=self._switch_text())
            if self.lib.state["wheel_switch_hotkey"]:
                self.wheel_switch_clear_btn.pack(side="left", padx=(2, 0))
            self._register_hotkeys()
            self._set_status("切换转盘热键已设为 " + pretty_hotkey(self.lib.state["wheel_switch_hotkey"]), "ok")

        self._capture_hotkey(self.win, self.lib.state.get("wheel_switch_hotkey") or "", done, None)

    def _clear_wheel_switch_key(self):
        self.lib.state["wheel_switch_hotkey"] = ""
        self._we_save()
        self.wheel_switch_btn.configure(text=self._switch_text())
        self.wheel_switch_clear_btn.pack_forget()
        self._register_hotkeys()
        self._set_status("已清除切换转盘热键", "info")

    def _we_on_body_configure(self, event):
        try:
            self._we_layout_left(event.width)
        except Exception:
            pass

    def _we_layout_left(self, width):
        """宽屏时把语音包库放到转盘列表右侧，窄屏仍上下堆叠。"""
        try:
            wide = int(width) >= 1320
            if wide == getattr(self, "_we_wide_lists", None):
                return
            self._we_wide_lists = wide
            left = self._we_left
            pcol = self._we_preset_col
            lcol = self._we_lib_col
            pcol.grid_configure(row=0, column=0, sticky="nsew", padx=0, pady=0)
            if wide:
                lcol.grid_configure(row=0, column=1, sticky="nsew", padx=(24, 0), pady=0)
                left.grid_rowconfigure(0, weight=1)
                left.grid_rowconfigure(1, weight=0)
                left.grid_columnconfigure(0, weight=1)
                left.grid_columnconfigure(1, weight=0)
            else:
                lcol.grid_configure(row=1, column=0, sticky="nsew", padx=0, pady=(10, 0))
                left.grid_rowconfigure(0, weight=0)
                left.grid_rowconfigure(1, weight=1)
                left.grid_columnconfigure(0, weight=1)
                left.grid_columnconfigure(1, weight=0)
        except Exception:
            pass

    def _note_wheel_lib_scroll(self):
        try:
            self._wheel_lib_scroll_ts = time.time()
        except Exception:
            pass

    def _we_refresh_lib_list(self):
        if not hasattr(self, "wheel_lib_inner"):
            return
        for child in self.wheel_lib_inner.winfo_children():
            try:
                child.destroy()
            except Exception:
                pass
        self._wheel_lib_ids = []
        self._wheel_lib_cards = []
        try:
            from soundboard import pretty_hotkey
        except Exception:
            pretty_hotkey = lambda s: s
        sounds = self.lib.list_files()
        try:
            fn = getattr(self, "_wheel_membership_colors", None)
            colors = fn() if fn is not None else {}
        except Exception:
            colors = {}
        if not sounds:
            tk.Label(self.wheel_lib_inner, text="（语音库为空）", bg=BG, fg=MUTED,
                     font=("Microsoft YaHei UI", 9)).pack(pady=12)
            return
        for s in sounds:
            sid = s["id"]
            self._wheel_lib_ids.append(sid)
            hk = pretty_hotkey(s.get("hotkey") or "")
            name = s.get("name") or "语音"
            note = s.get("note") or ""
            if RoundedCard is not None:
                card = RoundedCard(self.wheel_lib_inner, bg=BG, fill=CARD, border=LINE, radius=14)
                host = card.body
                card.pack(fill="x", pady=3, padx=(0, 3))
                glow = colors.get(sid)
                if glow and hasattr(card, "set_glow"):
                    card.set_glow(glow)
            else:
                card = tk.Frame(self.wheel_lib_inner, bg=CARD, highlightthickness=1,
                                highlightbackground=LINE)
                host = card
                card.pack(fill="x", pady=3, padx=(0, 3))
            top = tk.Frame(host, bg=CARD)
            top.pack(fill="x", padx=10, pady=(7, 6 if note else 7))
            tk.Label(top, text=name, bg=CARD, fg=TEXT, anchor="w", cursor="hand2",
                     font=("Microsoft YaHei UI", 9, "bold")).pack(side="left", fill="x", expand=True)
            if hk:
                tk.Label(top, text=hk, bg=CARD, fg=MUTED, cursor="hand2",
                         font=("Microsoft YaHei UI", 8)).pack(side="right", padx=(6, 0))
            if note:
                tk.Label(host, text="备注：" + note, bg=CARD, fg=MUTED, anchor="w", cursor="hand2",
                         font=("Microsoft YaHei UI", 8)).pack(fill="x", padx=10, pady=(0, 7))
            self._bind_lib_card(card, sid)
            self._wheel_lib_cards.append((sid, card))

    def _bind_lib_card(self, widget, sid):
        """Bind press/drag/release on a card and all its children."""
        try:
            widget.configure(cursor="hand2")
        except Exception:
            pass
        widget.bind("<ButtonPress-1>", lambda e, s=sid: self._on_wheel_lib_press(e, s))
        widget.bind("<B1-Motion>", self._on_wheel_drag_motion)
        widget.bind("<ButtonRelease-1>", self._on_wheel_drag_release)
        for child in widget.winfo_children():
            self._bind_lib_card(child, sid)

    def _we_refresh_controls(self):
        preset = self._we_active()
        n = int(preset.get("sectors", 8))
        self.wheel_sectors_lbl.configure(text=str(n))
        try:
            gsize = int(self.lib.state.get("wheel_size", preset.get("size", 520)))
        except Exception:
            gsize = 520
        self.wheel_size_lbl.configure(text="%d px" % gsize)
        if hasattr(self, "wheel_size_scale"):
            self._wheel_size_guard = True
            try:
                self.wheel_size_scale.set(gsize)
            except Exception:
                pass
            self._wheel_size_guard = False
        self.wheel_opacity_lbl.configure(text="%d%%" % round(float(preset.get("opacity", 0.95)) * 100))
        try:
            self.wheel_sens_lbl.configure(
                text="%.2f" % float(self.lib.state.get("wheel_relative_sensitivity", 0.55)))
        except Exception:
            pass
        idx = self._wheel_editor_sel
        try:
            rings = wheel_model.preset_rings(preset)
            geom = wheel_model.cell_geometry(preset)
            if idx is None or idx < 0 or idx >= len(geom):
                self.wheel_rings_lbl.configure(text="—")
            else:
                sector = geom[idx][0]
                self.wheel_rings_lbl.configure(text="%d / 2" % rings[sector])
        except Exception:
            pass
        for btn, field, label in ((self.wheel_base_btn, "base_color", "底色"),
                                  (self.wheel_hi_btn, "highlight_color", "高亮色"),
                                  (self.wheel_text_btn, "text_color", "文字色")):
            col = preset.get(field, wheel_model.DEFAULT_STYLE[field])
            try:
                r = int(col[1:3], 16); g = int(col[3:5], 16); b = int(col[5:7], 16)
                lum = (0.299 * r + 0.587 * g + 0.114 * b)
                fg = "#111111" if lum > 160 else "#ffffff"
            except Exception:
                fg = TEXT
            btn.configure(text="%s\n%s" % (label, col), bg=col, fg=fg, activebackground=col,
                          activeforeground=fg)
        mode = preset.get("mode", "auto")
        self.wheel_mode_auto_btn.configure(bg=(ON if mode == "auto" else CARD2),
                                           fg=("#ffffff" if mode == "auto" else SUB))
        self.wheel_mode_manual_btn.configure(bg=(ON if mode == "manual" else CARD2),
                                             fg=("#ffffff" if mode == "manual" else SUB))
        self._we_refresh_slot_label()

    def _we_refresh_slot_label(self):
        idx = self._wheel_editor_sel
        if idx is None:
            self.wheel_slot_lbl.configure(text="未选中扇区")
            return
        items = self._we_items()
        if idx < 0 or idx >= len(items):
            self.wheel_slot_lbl.configure(text="未选中扇区")
            return
        it = items[idx]
        sector, band, bands = it.get("sector", idx), it.get("band", 0), it.get("bands", 1)
        where = "第 %d 扇区" % (sector + 1)
        if bands > 1:
            where += " · 第 %d 层" % (band + 1)
        if it.get("empty"):
            self.wheel_slot_lbl.configure(text="%s · 空位（共 %d 格）" % (where, len(items)))
        else:
            txt = "%s · %s" % (where, it.get("label") or "语音")
            if it.get("name") and it.get("name") != it.get("label"):
                txt += "\n语音包：" + it.get("name")
            self.wheel_slot_lbl.configure(text=txt)

    def _refresh_wheel_editor(self):
        if not hasattr(self, "wheel_preview"):
            return
        try:
            self._hide_size_preview()
        except Exception:
            pass
        try:
            self._we_refresh_preset_menu()
            self._we_refresh_lib_list()
            self._we_refresh_controls()
            self._we_draw_preview()
            try:
                self._apply_tile_glow()
            except Exception:
                pass
        except Exception:
            import traceback
            traceback.print_exc()

    # ---------- drag & drop ----------
    def _we_show_ghost(self, label, x, y):
        try:
            if self._wheel_ghost is None:
                g = tk.Toplevel(self.win)
                g.overrideredirect(True)
                g.attributes("-topmost", True)
                g.configure(bg=CARD2)
                lbl = tk.Label(g, text="", bg=CARD2, fg=TEXT, padx=10, pady=5,
                               font=("Microsoft YaHei UI", 9), highlightthickness=1,
                               highlightbackground=ON)
                lbl.pack()
                self._wheel_ghost = g
                self._wheel_ghost_lbl = lbl
            self._wheel_ghost_lbl.configure(text=label)
            self._wheel_ghost.geometry("+%d+%d" % (x + 14, y + 14))
            self._wheel_ghost.deiconify()
            self._wheel_ghost.lift()
        except Exception:
            pass

    def _we_hide_ghost(self):
        try:
            if self._wheel_ghost is not None:
                self._wheel_ghost.withdraw()
        except Exception:
            pass

    def _on_wheel_lib_press(self, event, sid=None):
        if sid is None:
            return "break"
        snd = self.lib.get_sound(sid) or {}
        self._wheel_drag = {
            "kind": "lib", "sid": sid, "label": snd.get("name") or "语音",
            "sx": getattr(event, "x_root", 0), "sy": getattr(event, "y_root", 0),
            "moved": False,
        }
        return "break"

    def _on_wheel_preview_press(self, event):
        idx = self._wheel_sector_at(event.x_root, event.y_root)
        self._wheel_editor_sel = idx
        self._wheel_drag = None
        if idx is not None:
            items = self._we_items()
            if 0 <= idx < len(items) and not items[idx].get("empty"):
                self._wheel_drag = {"kind": "sector", "from": idx,
                                    "sid": items[idx].get("sid"),
                                    "label": items[idx].get("label") or "语音"}
        self._we_refresh_slot_label()
        self._we_refresh_controls()
        self._we_draw_preview()

    def _on_wheel_preview_right(self, event):
        idx = self._wheel_sector_at(event.x_root, event.y_root)
        if idx is None:
            return "break"
        self._wheel_editor_sel = idx
        self._wheel_drag = None
        self._we_refresh_slot_label()
        self._we_refresh_controls()
        self._we_draw_preview()
        self._wheel_edit_note()
        return "break"

    def _on_wheel_drag_motion(self, event):
        drag = self._wheel_drag
        if not drag:
            return
        if drag.get("kind") == "lib":
            if not drag.get("moved"):
                try:
                    moved = math.hypot(event.x_root - drag.get("sx", 0),
                                       event.y_root - drag.get("sy", 0)) > 6
                except Exception:
                    moved = True
                drag["moved"] = moved
            if not drag.get("moved"):
                return
        self._we_show_ghost(drag.get("label") or "", event.x_root, event.y_root)

    def _on_wheel_drag_release(self, event):
        drag = self._wheel_drag
        self._wheel_drag = None
        self._we_hide_ghost()
        if not drag:
            return
        if drag.get("kind") == "lib" and not drag.get("moved"):
            # 没拖动 = 单击：本地试听这一条，再点一次停止
            self._wheel_preview_sid_by_click(drag.get("sid"), drag.get("label"))
            return
        target = self._wheel_sector_at(event.x_root, event.y_root)
        if target is None:
            self._wheel_note("把语音包拖到转盘扇区上再松手")
            return
        if drag.get("kind") == "lib":
            self._wheel_place_sid(target, drag.get("sid"))
        elif target != drag.get("from"):
            self._wheel_move_slot(drag.get("from"), target)

    def _wheel_sector_at(self, x_root, y_root):
        try:
            cv = self.wheel_preview
            cx = cv.winfo_rootx() + cv.winfo_width() / 2.0
            cy = cv.winfo_rooty() + cv.winfo_height() / 2.0
        except Exception:
            return None
        dx, dy = x_root - cx, y_root - cy
        dist = math.hypot(dx, dy)
        disp = self._preview_display_size(int(self.lib.state.get(
            "wheel_size", self._we_active().get("size", 520))))
        sc = disp / 520.0
        ring_r = 78.0 * sc
        outer_r = 232.0 * sc
        if dist < ring_r * 0.85 or dist > outer_r * 1.08:
            return None
        deg = (math.degrees(math.atan2(dy, dx)) + 90.0) % 360.0
        n = int(self._we_active().get("sectors", 8))
        sector = min(n - 1, int(deg / (360.0 / n)))
        preset = wheel_model.ensure_ring_fields(self._we_active())
        bands = 1 + int(preset["rings"][sector])
        band = 0
        if bands > 1:
            frac = (dist - ring_r) / max(1.0, outer_r - ring_r)
            band = max(0, min(bands - 1, int(frac * bands)))
        return wheel_model.find_cell(preset, sector, band)

    def _wheel_note(self, msg):
        try:
            self.wheel_status_lbl.configure(text=msg)
        except Exception:
            pass

    # ---------- audition (local preview) ----------
    def _wheel_preview_item(self):
        idx = self._wheel_editor_sel
        if idx is None:
            return None
        try:
            items = self._we_items()
        except Exception:
            return None
        if idx < 0 or idx >= len(items):
            return None
        return items[idx]

    def _update_wheel_preview_button(self):
        btn = getattr(self, "wheel_preview_btn", None)
        if btn is None:
            return
        text = "■ 停止试听" if getattr(self, "_wheel_preview_playing", False) else "▶ 试听此格"
        try:
            btn.configure(text=text)
        except Exception:
            pass

    def _cancel_wheel_preview_job(self):
        job = getattr(self, "_wheel_preview_job", None)
        self._wheel_preview_job = None
        if job is not None:
            try:
                self.win.after_cancel(job)
            except Exception:
                pass

    def _reset_wheel_preview_ui(self):
        """Stop the preview timer/indicators (audio itself is stopped by board)."""
        self._cancel_wheel_preview_job()
        self._wheel_preview_playing = False
        self._wheel_preview_sid = None
        self._update_wheel_preview_button()

    def _wheel_preview_finished(self):
        self._wheel_preview_job = None
        self._wheel_preview_playing = False
        self._wheel_preview_sid = None
        self._update_wheel_preview_button()

    def _stop_wheel_preview(self, silent=False):
        self._cancel_wheel_preview_job()
        if not silent:
            try:
                self._stop_preview_sound()
            except Exception:
                pass
        self._wheel_preview_playing = False
        self._wheel_preview_sid = None
        self._update_wheel_preview_button()

    def _wheel_preview_cell(self):
        """Audition the currently selected wheel cell (local preview volume)."""
        item = self._wheel_preview_item()
        sid = (item or {}).get("sid") or ""
        if not sid:
            self._wheel_note("这个格子是空的：请先选中一个放了语音包的格子")
            return
        self._wheel_preview_sid_by_click(sid, item.get("label") or item.get("name") or "语音")

    def _wheel_preview_sid_by_click(self, sid, label=None):
        """Click-to-audition one sound (library card or wheel cell)."""
        sid = str(sid or "")
        if not sid:
            self._wheel_note("这个格子是空的：请先选中一个放了语音包的格子")
            return
        if getattr(self, "_wheel_preview_playing", False) and self._wheel_preview_sid == sid:
            self._stop_wheel_preview()
            self._wheel_note("已停止试听")
            return
        self._stop_wheel_preview(silent=True)
        try:
            result = self._preview_sound(sid)
        except Exception as exc:
            result = False
        if not result:
            self._wheel_note("试听失败：请检查输出设备或音频解码")
            return
        self._wheel_preview_playing = True
        self._wheel_preview_sid = sid
        self._update_wheel_preview_button()
        label = label or "语音"
        self._wheel_note("正在试听「%s」；再点一次停止" % label)
        try:
            dur = float(result)
        except Exception:
            dur = 0.0
        if dur > 0:
            try:
                self._wheel_preview_job = self.win.after(
                    int(dur * 1000) + 150, self._wheel_preview_finished)
            except Exception:
                self._wheel_preview_job = None

    # ---------- editing operations ----------
    def _wheel_ensure_manual(self):
        preset = self._we_active()
        if preset.get("mode") != "manual":
            preset["mode"] = "manual"
            # keep any ring cuts the user already set, but materialise the
            # automatic order into concrete cells so manual editing starts
            # from what is currently visible on the wheel.
            wheel_model.ensure_ring_fields(preset)
            sids = [s.get("id") for s in self.lib.list_files() if s.get("id")]
            for ci in range(len(wheel_model.cell_geometry(preset))):
                wheel_model.set_cell(preset, ci, sids[ci] if ci < len(sids) else "")
        wheel_model.ensure_ring_fields(preset)
        return preset

    def _wheel_place_sid(self, idx, sid):
        snd = self.lib.get_sound(sid) or {}
        preset = self._wheel_ensure_manual()
        if not wheel_model.set_cell(preset, idx, sid):
            return
        self._wheel_editor_sel = idx
        self._we_save()
        self._wheel_note("已把「%s」放到第 %d 格" % (snd.get("name", "语音"), idx + 1))
        self._refresh_wheel_editor()

    def _wheel_move_slot(self, from_idx, to_idx):
        preset = self._we_active()
        if from_idx is None or to_idx is None:
            return
        preset = self._wheel_ensure_manual()
        a = wheel_model.get_cell(preset, from_idx)
        b = wheel_model.get_cell(preset, to_idx)
        if a is None or b is None:
            return
        wheel_model.set_cell(preset, from_idx, b[2])
        wheel_model.set_cell(preset, to_idx, a[2])
        self._wheel_editor_sel = to_idx
        self._we_save()
        self._wheel_note("已交换第 %d 格与第 %d 格" % (from_idx + 1, to_idx + 1))
        self._refresh_wheel_editor()

    def _wheel_set_mode(self, mode):
        preset = self._we_active()
        if mode == "manual":
            self._wheel_ensure_manual()
        else:
            preset["mode"] = "auto"
        self._we_save()
        self._wheel_note("已切换为" + ("自动（跟随库存顺序）" if mode == "auto" else "手动排布"))
        self._refresh_wheel_editor()

    def _wheel_auto_fill(self):
        preset = self._wheel_ensure_manual()
        sids = [s.get("id") for s in self.lib.list_files() if s.get("id")]
        geom = wheel_model.cell_geometry(preset)
        for ci in range(len(geom)):
            wheel_model.set_cell(preset, ci, sids[ci] if ci < len(sids) else "")
        self._wheel_editor_sel = None
        self._we_save()
        self._wheel_note("已按库存顺序填满扇区")
        self._refresh_wheel_editor()

    def _wheel_clear(self):
        preset = self._wheel_ensure_manual()
        preset["items"] = [""] * int(preset.get("sectors", 8))
        preset["extras"] = [[] for _ in range(int(preset.get("sectors", 8)))]
        wheel_model.ensure_ring_fields(preset)
        self._wheel_editor_sel = None
        self._we_save()
        self._wheel_note("已清空本转盘的语音包")
        self._refresh_wheel_editor()

    def _wheel_clear_slot(self):
        preset = self._we_active()
        idx = self._wheel_editor_sel
        if idx is None:
            self._wheel_note("先点一个扇区")
            return
        if preset.get("mode") != "manual":
            self._wheel_note("自动模式按库存顺序排布；先切到「手动排布」再清除")
            return
        if wheel_model.set_cell(preset, idx, ""):
            self._we_save()
            self._wheel_note("已清除第 %d 格" % (idx + 1))
            self._refresh_wheel_editor()

    def _wheel_sectors_step(self, delta):
        preset = self._we_active()
        old = int(preset.get("sectors", 8))
        new = max(wheel_model.WHEEL_MIN_SECTORS, min(wheel_model.WHEEL_MAX_SECTORS, old + int(delta)))
        if new == old:
            self._wheel_note("扇区数范围 %d–%d" % (wheel_model.WHEEL_MIN_SECTORS,
                                                  wheel_model.WHEEL_MAX_SECTORS))
            return
        items = list(preset.get("items") or [])
        items = (items + [""] * new)[:new]
        preset["sectors"] = new
        preset["items"] = items
        wheel_model.ensure_ring_fields(preset)
        self._wheel_editor_sel = None
        self._we_save()
        self._we_refresh_controls()
        self._we_draw_preview()

    # ---------- 转盘大小：全局同步滑块 + 屏幕实际大小预览 ----------
    def _wheel_current_size(self):
        try:
            return int(self.lib.state.get("wheel_size",
                                          self._we_active().get("size", 520)))
        except Exception:
            return 520

    def _apply_wheel_size(self, value, show_preview=False, save=True):
        try:
            val = int(round(float(value)))
        except Exception:
            return
        val = max(wheel_model.WHEEL_MIN_SIZE, min(wheel_model.WHEEL_MAX_SIZE, val))
        self._wheel_size_guard = True
        try:
            self.lib.state["wheel_size"] = val
            for p in self._we_presets():
                p["size"] = val
            if save:
                self._we_save()
            if hasattr(self, "wheel_size_lbl"):
                self.wheel_size_lbl.configure(text="%d px" % val)
            if hasattr(self, "wheel_size_scale"):
                try:
                    self.wheel_size_scale.set(val)
                except Exception:
                    pass
            self._we_draw_preview()
        finally:
            self._wheel_size_guard = False
        if show_preview:
            self._schedule_size_preview()

    def _on_wheel_size_scale(self, value):
        if getattr(self, "_wheel_size_guard", False):
            return
        try:
            raw = float(value)
        except Exception:
            return
        val = int(round(raw / 10.0) * 10)
        if val == self._wheel_current_size():
            return
        self._apply_wheel_size(val, show_preview=True)

    def _on_wheel_size_press(self, _event=None):
        self._size_preview_hold = True
        self._schedule_size_preview()

    def _on_wheel_size_release(self, _event=None):
        self._size_preview_hold = False
        self._arm_size_preview_hide()

    def _schedule_size_preview(self):
        if getattr(self, "_size_preview_job", None) is None:
            try:
                self._size_preview_job = self.win.after(40, self._render_size_preview)
            except Exception:
                self._render_size_preview()
        self._arm_size_preview_hide()

    def _arm_size_preview_hide(self):
        if getattr(self, "_size_preview_hold", False):
            job = getattr(self, "_size_preview_hide_job", None)
            if job is not None:
                try:
                    self.win.after_cancel(job)
                except Exception:
                    pass
                self._size_preview_hide_job = None
            return
        job = getattr(self, "_size_preview_hide_job", None)
        if job is not None:
            try:
                self.win.after_cancel(job)
            except Exception:
                pass
        try:
            self._size_preview_hide_job = self.win.after(1100, self._hide_size_preview)
        except Exception:
            self._size_preview_hide_job = None

    def _render_size_preview(self):
        self._size_preview_job = None
        try:
            if not getattr(self, "_size_preview_active", False):
                self._size_preview_active = True
                self._we_draw_preview()
            from soundboard import WheelOverlay
            ov = getattr(self, "_size_preview_overlay", None)
            if ov is None:
                ov = WheelOverlay(self.win)
                self._size_preview_overlay = ov
            if not getattr(self, "_size_preview_pages", None) or not ov.visible:
                self._size_preview_pages = self._build_wheel_pages()
            preset = self._we_active()
            ov.show(self._size_preview_pages, hint="", dwell_ms=0,
                    style=self._wheel_style(preset), picker=False,
                    title=(preset.get("name") or "神人讯音"), preview=True)
        except Exception:
            self._size_preview_job = None

    def _hide_size_preview(self, destroy=False):
        self._size_preview_hold = False
        was_active = getattr(self, "_size_preview_active", False)
        self._size_preview_active = False
        for attr in ("_size_preview_job", "_size_preview_hide_job"):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.win.after_cancel(job)
                except Exception:
                    pass
                setattr(self, attr, None)
        ov = getattr(self, "_size_preview_overlay", None)
        if ov is not None:
            try:
                ov.hide()
            except Exception:
                pass
            if destroy:
                try:
                    ov.destroy()
                except Exception:
                    pass
                self._size_preview_overlay = None
        self._size_preview_pages = None
        if was_active:
            try:
                self._we_draw_preview()
            except Exception:
                pass

    def _wheel_size_step(self, delta):
        """Programmatic step (kept for tests/old callers); UI uses the slider."""
        new = self._wheel_current_size() + int(delta)
        new = max(wheel_model.WHEEL_MIN_SIZE, min(wheel_model.WHEEL_MAX_SIZE, new))
        if new == self._wheel_current_size():
            self._wheel_note("大小范围 %d–%d px" % (wheel_model.WHEEL_MIN_SIZE,
                                                wheel_model.WHEEL_MAX_SIZE))
            return
        self._apply_wheel_size(new, show_preview=False)

    def _wheel_opacity_step(self, delta):
        preset = self._we_active()
        val = round(float(preset.get("opacity", 0.95)) + float(delta), 2)
        preset["opacity"] = max(0.30, min(1.0, val))
        self._we_save()
        self._we_refresh_controls()
        self._we_draw_preview()

    def _wheel_sens_step(self, delta):
        old = float(self.lib.state.get("wheel_relative_sensitivity", 0.55))
        new = max(0.10, min(2.0, round(old + float(delta), 2)))
        if abs(new - old) < 1e-9:
            self._wheel_note("相对灵敏度范围 0.10–2.00")
            return
        self.lib.state["wheel_relative_sensitivity"] = new
        self._we_save()
        self._we_refresh_controls()
        self._wheel_note("全屏相对鼠标灵敏度：%.2f" % new)

    def _wheel_ring_step(self, delta):
        idx = self._wheel_editor_sel
        if idx is None:
            self._wheel_note("先点一个格子，再设置这一扇区的环切")
            return
        if self._we_active().get("mode") != "manual":
            self._wheel_note("环切只在手动排布下生效，已切换到手动排布")
        preset = self._wheel_ensure_manual()
        geom = wheel_model.cell_geometry(preset)
        if idx < 0 or idx >= len(geom):
            return
        sector = geom[idx][0]
        old = int(preset["rings"][sector])
        new = max(0, min(wheel_model.WHEEL_MAX_RINGS, old + int(delta)))
        if new == old:
            if delta > 0:
                self._wheel_note("每格最多环切两次（最多 3 个音频，整盘最多 27 个）")
            else:
                self._wheel_note("这一扇区已经只有 1 层")
            return
        preset["rings"][sector] = new
        wheel_model.ensure_ring_fields(preset)
        self._wheel_editor_sel = wheel_model.find_cell(preset, sector, 0)
        self._we_save()
        self._wheel_note("第 %d 扇区环切为 %d 次（%d 层）" % (sector + 1, new, new + 1))
        self._refresh_wheel_editor()

    def _wheel_edit_note(self):
        idx = self._wheel_editor_sel
        if idx is None:
            self._wheel_note("先点一个放了语音包的格子，再写备注")
            return
        items = self._we_items()
        if idx < 0 or idx >= len(items) or items[idx].get("empty"):
            self._wheel_note("这个格子是空的，先放一个语音包")
            return
        sid = items[idx].get("sid")
        snd = self.lib.get_sound(sid) or {}
        name = snd.get("name") or "语音"
        new = simpledialog.askstring(
            "转盘备注",
            "给「%s」写个备注：\n转盘上会优先显示备注，留空则显示语音包名。" % name,
            initialvalue=snd.get("note") or "", parent=self.win)
        if new is None:
            return
        note = new.strip()[:20]
        self.lib.update_sound(sid, note=note)
        self._we_save()
        self._refresh_wheel_editor()
        self._wheel_note("备注已保存" if note else "已清除备注，转盘上显示语音包名")

    def _pick_wheel_color(self, field):
        preset = self._we_active()
        try:
            chosen = colorchooser.askcolor(color=preset.get(field), parent=self.win,
                                           title="选择转盘颜色")
        except Exception:
            chosen = None
        if not chosen or not chosen[1]:
            return
        preset[field] = chosen[1].lower()
        self._we_save()
        self._we_refresh_controls()
        self._we_draw_preview()

    # ---------- preset management ----------
    def _select_wheel_preset(self, pid):
        presets = self._we_presets()
        if not any(p.get("id") == pid for p in presets):
            return
        self.lib.state["wheel_preset"] = pid
        self._wheel_editor_sel = None
        self._we_save()
        self._refresh_wheel_editor()

    def _new_wheel_preset(self):
        presets = self._we_presets()
        name = simpledialog.askstring("新建转盘预设", "给新转盘起个名字：",
                                      initialvalue="转盘 %d" % (len(presets) + 1),
                                      parent=self.win)
        if not name:
            return
        p = wheel_model.new_preset(name.strip() or ("转盘 %d" % (len(presets) + 1)))
        p["mode"] = "manual"
        p["items"] = wheel_model.auto_items(self.lib.list_files(), p["sectors"])
        p["size"] = self._wheel_current_size()
        presets.append(p)
        self.lib.state["wheel_preset"] = p["id"]
        self._wheel_editor_sel = None
        self._we_save()
        self._refresh_wheel_editor()
        self._wheel_note("已新建「%s」" % p["name"])

    def _duplicate_wheel_preset(self):
        presets = self._we_presets()
        src = self._we_active()
        p = copy.deepcopy(src)
        p["id"] = wheel_model.new_preset("x")["id"]
        p["name"] = (str(src.get("name", "转盘")) + " 副本")[:24]
        p["size"] = self._wheel_current_size()
        presets.append(p)
        self.lib.state["wheel_preset"] = p["id"]
        self._wheel_editor_sel = None
        self._we_save()
        self._refresh_wheel_editor()
        self._wheel_note("已复制为「%s」" % p["name"])

    def _rename_wheel_preset(self):
        preset = self._we_active()
        name = simpledialog.askstring("重命名转盘", "新的转盘名称：",
                                      initialvalue=preset.get("name", "转盘"), parent=self.win)
        if not name:
            return
        preset["name"] = name.strip()[:24] or preset.get("name", "转盘")
        self._we_save()
        self._refresh_wheel_editor()
        self._wheel_note("已重命名为「%s」" % preset["name"])

    def _delete_wheel_preset(self):
        presets = self._we_presets()
        if len(presets) <= 1:
            self._wheel_note("至少保留一套转盘预设")
            return
        preset = self._we_active()
        if not messagebox.askyesno("删除转盘预设", "删除「%s」？" % preset.get("name", ""),
                                   parent=self.win):
            return
        presets[:] = [p for p in presets if p.get("id") != preset.get("id")]
        self.lib.state["wheel_preset"] = presets[0]["id"]
        self._wheel_editor_sel = None
        self._we_save()
        self._refresh_wheel_editor()
        self._wheel_note("已删除预设")

    def _save_wheel_presets(self):
        self._we_save()
        self._wheel_note("预设已保存到配置文件")
        try:
            self._set_status("转盘预设已保存", "ok")
        except Exception:
            pass

    def _export_wheel_preset(self):
        """Export the active wheel (layout + audio) for sharing with another user."""
        preset = self._we_active()
        try:
            wheel_model.ensure_ring_fields(preset)
            if preset.get("mode") == "manual":
                has_audio = any(sid for sid in wheel_model.cell_sids(preset))
            else:
                has_audio = bool(self.lib.list_files())
        except Exception:
            has_audio = False
        if not has_audio:
            if not messagebox.askyesno(
                    "导出空转盘", "这个转盘里还没有放置音频，仍要导出只含布局的转盘包吗？",
                    parent=self.win):
                return
        name = "".join(ch for ch in str(preset.get("name") or "转盘")
                       if ch not in '\\/:*?"<>|').strip() or "转盘"
        path = filedialog.asksaveasfilename(
            parent=self.win, title="导出转盘（连同语音包）",
            initialfile=name + wheel_transfer.EXT,
            defaultextension=wheel_transfer.EXT,
            filetypes=[("神人讯音转盘包", "*" + wheel_transfer.EXT),
                       ("ZIP 压缩包", "*.zip")])
        if not path:
            return
        try:
            rep = wheel_transfer.export_wheel(self.lib, preset, path)
        except Exception as exc:
            self._wheel_note("导出失败：" + str(exc)[:60])
            try:
                messagebox.showerror("导出转盘失败", str(exc), parent=self.win)
            except Exception:
                pass
            return
        msg = "已导出转盘「%s」和 %d 个语音包" % (rep.get("preset") or name, rep.get("sounds", 0))
        if rep.get("missing"):
            msg += "；有 %d 个音频找不到，未包含" % len(rep["missing"])
        self._wheel_note(msg)
        try:
            self._set_status(msg, "ok")
        except Exception:
            pass
        try:
            messagebox.showinfo(
                "导出完成",
                msg + "\n\n文件：" + path +
                "\n\n导出包会包含音频文件，请只分享你有权传播的内容。",
                parent=self.win)
        except Exception:
            pass

    def _import_wheel_preset(self):
        """Import a wheel package from another user as a brand-new preset."""
        path = filedialog.askopenfilename(
            parent=self.win, title="导入转盘包",
            filetypes=[("神人讯音转盘包", "*" + wheel_transfer.EXT),
                       ("ZIP 压缩包", "*.zip"), ("所有文件", "*.*")])
        if not path:
            return
        try:
            rep = wheel_transfer.import_wheel(
                self.lib, path, active_size=self._wheel_current_size())
        except Exception as exc:
            self._wheel_note("导入失败：" + str(exc)[:60])
            try:
                messagebox.showerror("导入转盘失败", str(exc), parent=self.win)
            except Exception:
                pass
            return
        preset = rep.get("preset") or {}
        self._wheel_editor_sel = None
        try:
            self._refresh_wheel_editor()
        except Exception:
            pass
        try:
            self._rebuild_grid()
        except Exception:
            pass
        msg = "已导入转盘「%s」和 %d 个语音包" % (
            preset.get("name", "导入的转盘"), rep.get("imported_sounds", 0))
        if rep.get("skipped"):
            msg += "；%d 个音频缺失或无法读取，对应格子留空" % len(rep["skipped"])
        self._wheel_note(msg)
        try:
            self._set_status(msg, "ok")
        except Exception:
            pass
        try:
            messagebox.showinfo(
                "导入完成",
                msg + "\n\n已作为一套新转盘加入，不会覆盖你现有的转盘或语音包。" +
                "\n请确认你对该转盘包内音频的使用和传播拥有相应权利。",
                parent=self.win)
        except Exception:
            pass


def apply_theme(p):
    global BG, CARD, CARD2, LINE, ON, ON_DIM, TEXT, MUTED, SUB
    BG, CARD, CARD2, LINE = p["bg"], p["card"], p["card2"], p["line"]
    ON, ON_DIM, TEXT, MUTED, SUB = p["on"], p["on_dim"], p["text"], p["muted"], p["sub"]
    if ttk is not None:
        try:
            style = ttk.Style()
            style.configure("Wheel.Horizontal.TScale",
                            troughcolor=p["card2"], background=p["on"],
                            darkcolor=p["on"], lightcolor=p["on"],
                            bordercolor=p["bg"], gripcount=0, sliderlength=18)
            style.map("Wheel.Horizontal.TScale",
                      background=[("active", p.get("hover", p["on"])),
                                  ("pressed", p.get("on_hover", p["on"]))],
                      darkcolor=[("active", p.get("hover", p["on"])),
                                 ("pressed", p.get("on_hover", p["on"]))],
                      lightcolor=[("active", p.get("hover", p["on"])),
                                  ("pressed", p.get("on_hover", p["on"]))])
        except Exception:
            pass
