# -*- coding: utf-8 -*-
"""Low-cost sound-wave visuals for the Tkinter UI.

The sidebar waveform is driven by the playing clip's real amplitude envelope
(a small list of 0..1 peaks, sampled around the playhead), so its shape
follows the audio instead of a fixed sine.  Only a few dozen canvas
rectangles are updated per tick; backgrounds are generated once per resize
and cached.  Standard Tk widgets do not support true per-pixel frosted
transparency, so the glass look is simulated with dark gradients, soft glows
and fine highlights.
"""
import math
import tkinter as tk
from collections import OrderedDict

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageTk
except Exception:  # pragma: no cover
    Image = ImageDraw = ImageFilter = ImageTk = None

_BG_CACHE = OrderedDict()
_BG_CACHE_MAX = 8


def _rgb(value, fallback=(20, 30, 45)):
    try:
        s = str(value).strip().lstrip("#")
        if len(s) == 3:
            s = "".join(ch * 2 for ch in s)
        if len(s) == 6:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except Exception:
        pass
    return fallback


def _mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _render_glass_bg(w, h, palette):
    if Image is None:
        return None
    bg = _rgb(palette.get("bg"), (10, 16, 24))
    on = _rgb(palette.get("on"), (120, 180, 255))
    card2 = _rgb(palette.get("card2"), (25, 40, 55))
    accent = _rgb(palette.get("ok", palette.get("on")), on)
    sw, sh = max(80, int(w / 2)), max(48, int(h / 2))
    base = Image.new("RGB", (sw, sh), bg)
    draw = ImageDraw.Draw(base)
    for y in range(sh):
        t = y / float(max(1, sh - 1))
        draw.line((0, y, sw, y), fill=_mix(_mix(bg, card2, 0.24), bg, t))
    glow = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((-sw * 0.7, sh * 0.04, sw * 1.5, sh * 0.55), fill=on + (30,))
    gd.ellipse((-sw * 0.4, sh * 0.52, sw * 1.6, sh * 1.05), fill=accent + (20,))
    try:
        glow = glow.filter(ImageFilter.GaussianBlur(max(8, min(sw, sh) // 5)))
    except Exception:
        pass
    base = Image.alpha_composite(base.convert("RGBA"), glow)
    hi = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    ImageDraw.Draw(hi).line((0, 0, sw, 0), fill=(255, 255, 255, 26), width=1)
    base = Image.alpha_composite(base, hi)
    return base.convert("RGB").resize((max(1, int(w)), max(1, int(h))), Image.LANCZOS)


def make_glass_bg(w, h, palette):
    try:
        w, h = int(w), int(h)
    except Exception:
        return None
    if w < 20 or h < 20 or Image is None:
        return None
    key = (w, h, palette.get("bg"), palette.get("card2"), palette.get("on"),
           palette.get("ok"), palette.get("muted"))
    img = _BG_CACHE.get(key)
    if img is not None:
        _BG_CACHE.move_to_end(key)
        return img
    img = _render_glass_bg(w, h, palette)
    if img is not None:
        _BG_CACHE[key] = img
        while len(_BG_CACHE) > _BG_CACHE_MAX:
            _BG_CACHE.popitem(last=False)
    return img


class LiveWave(tk.Canvas):
    """Audio-reactive sidebar waveform.

    While a clip plays, ``wave_fn`` returns the most recent samples of the
    left and right channels (about 45 ms, values -1..1).  They are drawn as a
    live oscilloscope trace, so the shape changes with the sound being played
    instead of scrolling the whole clip.  With nothing playing, a gentle
    ambient bar pattern is shown.  Only a few canvas items are updated per
    tick; the background image is rebuilt only on resize.
    """

    def __init__(self, parent, palette, width=208, height=300, active_fn=None,
                 wave_fn=None, interval=75, bars=34, **kw):
        super().__init__(parent, width=int(width), height=int(height),
                         bg=palette.get("bg", "#0b0d12"), highlightthickness=0, bd=0,
                         takefocus=0, **kw)
        self._palette = dict(palette or {})
        self._active_fn = active_fn
        self._wave_fn = wave_fn
        self._interval = max(40, int(interval))
        self._cw = int(width)
        self._ch = int(height)
        self._bars_n = max(8, int(bars))
        self._t = 0.0
        self._phase = 0.0
        self._job = None
        self._resize_job = None
        self._photo = None
        self._bars = []
        self._lines = []
        self._scope = False
        self._bg_item = None
        self._palette_rgb = (
            _rgb(self._palette.get("on"), (124, 92, 255)),
            _rgb(self._palette.get("ok", self._palette.get("accent_soft", self._palette.get("on"))),
                 (124, 92, 255)),
        )
        self.bind("<Configure>", self._on_configure)
        self.after(50, self._init)

    def _init(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        self._render_bg()
        self._build_items()
        self._tick()

    def _render_bg(self):
        try:
            self.delete("bg")
        except Exception:
            return
        img = make_glass_bg(self._cw, self._ch, self._palette)
        if img is not None and ImageTk is not None:
            try:
                self._photo = ImageTk.PhotoImage(img)
                self._bg_item = self.create_image(0, 0, anchor="nw", image=self._photo,
                                                  tags="bg")
                self.tag_lower("bg")
                return
            except Exception:
                self._photo = None
        try:
            self.create_rectangle(0, 0, self._cw, self._ch,
                                  fill=self._palette.get("bg", "#0b0d12"),
                                  outline="", tags="bg")
            self.tag_lower("bg")
        except Exception:
            pass

    def _build_items(self):
        try:
            self.delete("wave")
        except Exception:
            return
        self._bars = []
        self._lines = []
        self._scope = False
        w, h = max(20, self._cw), max(20, self._ch)
        cy = h * 0.52
        axis_col = _rgb(self._palette.get("line"), (46, 70, 96))
        try:
            self.create_line(12, cy, w - 12, cy, fill="#%02x%02x%02x" % axis_col,
                             width=1, tags=("wave", "waveaxis"))
        except Exception:
            pass
        pad = 14.0
        slot = max(2.0, (w - 2.0 * pad) / float(self._bars_n))
        bw = max(2.0, slot * 0.52)
        for i in range(self._bars_n):
            x0 = pad + i * slot + (slot - bw) / 2.0
            try:
                item = self.create_rectangle(
                    x0, cy - 1, x0 + bw, cy + 1, fill="#ffffff", outline="",
                    tags=("wave", "wavebar"))
            except Exception:
                continue
            self._bars.append(item)
        for idx in range(2):
            try:
                line = self.create_line(
                    0, cy, 1, cy, fill="#ffffff", width=(2 if idx == 0 else 1),
                    smooth=False, state="hidden", tags=("wave", "wavescope"))
            except Exception:
                line = None
            self._lines.append(line)

    def _on_configure(self, event):
        if event.width < 20 or event.height < 20:
            return
        self._cw, self._ch = int(event.width), int(event.height)
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.after(80, self._resize_redraw)

    def _resize_redraw(self):
        self._resize_job = None
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        self._render_bg()
        self._build_items()
        self._update_wave()

    def _active(self):
        try:
            return bool(self._active_fn and self._active_fn())
        except Exception:
            return False

    def _wave_data(self):
        try:
            if self._wave_fn is not None:
                data = self._wave_fn()
                if data:
                    return data
        except Exception:
            pass
        return None

    def _set_scope(self, on):
        if on == self._scope:
            return
        self._scope = on
        try:
            for item in self._bars:
                self.itemconfigure(item, state=("hidden" if on else "normal"))
            for item in self._lines:
                self.itemconfigure(item, state=("normal" if on else "hidden"))
        except Exception:
            pass

    def _update_wave(self):
        W, H = max(20, self._cw), max(20, self._ch)
        cy = H * 0.52
        max_half = max(36.0, min(H * 0.30, 180.0))
        c1, c2 = self._palette_rgb
        data = self._wave_data()
        self._set_scope(bool(data))
        if data:
            self._draw_scope(data, W, cy, max_half, c1, c2)
            return
        if not self._bars:
            return
        active = self._active()
        n = len(self._bars)
        pad = 14.0
        slot = max(2.0, (W - 2.0 * pad) / float(n))
        bw = max(2.0, slot * 0.52)
        for i, item in enumerate(self._bars):
            x0 = pad + i * slot + (slot - bw) / 2.0
            try:
                base = 0.5 + 0.5 * math.sin(i * 0.42 + self._phase * 1.15)
                ripple = 0.5 + 0.5 * math.sin(i * 0.19 - self._phase * 0.83 + 1.4)
                amp = (0.06 + 0.24 * base * ripple) * (1.4 if active else 1.0)
                half_h = max(1.0, amp * max_half)
                self.coords(item, x0, cy - half_h, x0 + bw, cy + half_h)
                k = 0.5 + 0.5 * math.sin(self._phase - i * 0.30)
                col = _mix(c1, c2, max(0.0, min(1.0, 0.06 + 0.46 * k)))
                self.itemconfigure(item, fill="#%02x%02x%02x" % col)
            except Exception:
                pass

    def _draw_scope(self, data, W, cy, max_half, c1, c2):
        try:
            left, right = data[0], data[1]
        except Exception:
            return
        peak = 0.0
        for vals in (left, right):
            for v in vals:
                try:
                    av = abs(float(v))
                except Exception:
                    continue
                if av > peak:
                    peak = av
        gain = (0.92 / max(peak, 0.08)) if peak > 1e-4 else 0.0
        pad = 12.0
        x0 = pad
        x1 = max(pad + 1.0, W - pad)
        for idx, vals in enumerate((left, right)):
            item = self._lines[idx] if idx < len(self._lines) else None
            if item is None or not vals:
                continue
            m = len(vals)
            pts = []
            for j, v in enumerate(vals):
                x = x0 + (x1 - x0) * (j / float(max(1, m - 1)))
                try:
                    y = cy - max(-1.15, min(1.15, float(v) * gain)) * max_half
                except Exception:
                    y = cy
                pts.extend((x, y))
            try:
                self.coords(item, *pts)
                k = 0.5 + 0.5 * math.sin(self._phase * 1.2 + idx * 2.1)
                if idx == 0:
                    col = _mix(c1, c2, 0.20 + 0.65 * k)
                else:
                    col = _mix(c2, c1, 0.14 + 0.50 * k)
                self.itemconfigure(item, fill="#%02x%02x%02x" % col)
            except Exception:
                pass

    def _tick(self):
        self._job = None
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            self._phase = (self._phase + 0.16) % (2.0 * math.pi)
            self._t += 1
            if self.winfo_viewable():
                self._update_wave()
            self._job = self.after(self._interval, self._tick)
        except Exception:
            pass

    def destroy(self):
        for attr in ("_job", "_resize_job"):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
                setattr(self, attr, None)
        try:
            super().destroy()
        except Exception:
            pass
