# -*- coding: utf-8 -*-
"""Low-cost procedural sound-wave visuals for the Tkinter UI.

The sidebar uses a small animated waveform (3 lines, ~12 fps, only canvas
coords/colors are updated).  Backgrounds are generated once per resize and
cached; no heavy image is redrawn per frame.  Standard Tk widgets do not
support true per-pixel frosted transparency, so the glass look is simulated
with dark gradients, soft glows and fine highlights.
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
    """Animated procedural waveform strip (moving sine lines, flowing colors).

    ``active_fn`` can drive a stronger/faster wave while audio is playing.
    Only a handful of canvas line items are updated per tick; no per-frame
    image rendering or Pillow work is done.
    """

    def __init__(self, parent, palette, width=208, height=300, active_fn=None,
                 interval=80, **kw):
        super().__init__(parent, width=int(width), height=int(height),
                         bg=palette.get("bg", "#0b0d12"), highlightthickness=0, bd=0,
                         takefocus=0, **kw)
        self._palette = dict(palette or {})
        self._active_fn = active_fn
        self._interval = max(40, int(interval))
        self._cw = int(width)
        self._ch = int(height)
        self._t = 0.0
        self._phase = 0.0
        self._job = None
        self._resize_job = None
        self._photo = None
        self._items = []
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
        self._build_lines()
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

    def _build_lines(self):
        try:
            self.delete("wave")
        except Exception:
            return
        self._items = []
        for idx in range(3):
            item = self.create_line(
                0, 0, 1, 1, fill="#ffffff", width=(2 if idx == 1 else 1),
                smooth=False, tags=("wave", "wave%d" % idx))
            self._items.append(item)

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
        self._build_lines()
        self._update_lines()

    def _active(self):
        try:
            return bool(self._active_fn and self._active_fn())
        except Exception:
            return False

    def _update_lines(self):
        if not self._items:
            return
        W, H = max(20, self._cw), max(20, self._ch)
        active = self._active()
        amp_factor = 1.0 if active else 0.55
        speed = 1.0 if active else 0.55
        c1, c2 = self._palette_rgb
        for idx, item in enumerate(self._items):
            base_y = H * (0.34 + idx * 0.14)
            amp = max(3.0, H * (0.035 + 0.014 * idx)) * amp_factor
            pts = []
            try:
                for x in range(-8, W + 10, 7):
                    t = x / float(W)
                    y = (base_y
                         + math.sin(t * (2.4 + idx * 0.55) * 2.0 * math.pi
                                    + self._phase * speed * (0.8 + idx * 0.18)
                                    + idx * 1.1) * amp)
                    pts.extend((x, y))
                self.coords(item, *pts)
                k = 0.5 + 0.5 * math.sin(self._phase * 0.75 + idx * 1.35)
                col = _mix(c1, c2, 0.18 + 0.55 * k)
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
                self._update_lines()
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
