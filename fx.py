# -*- coding: utf-8 -*-
"""Low-cost procedural sound-wave backdrops for the Tkinter UI.

The backdrop is rendered once per resize with Pillow at half resolution and
upscaled, so it costs no animation timer and very little CPU.  It is a visual
approximation of frosted glass over sound waves; standard Tk widgets do not
support true per-pixel alpha compositing.
"""
import math
import tkinter as tk
from collections import OrderedDict

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageTk
except Exception:  # pragma: no cover
    Image = ImageDraw = ImageFilter = ImageTk = None

_CACHE = OrderedDict()
_CACHE_MAX = 8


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


def _render(w, h, palette, variant):
    if Image is None:
        return None
    bg = _rgb(palette.get("bg"), (10, 16, 24))
    on = _rgb(palette.get("on"), (120, 180, 255))
    line = _rgb(palette.get("line"), (50, 80, 110))
    muted = _rgb(palette.get("muted"), (130, 150, 170))
    card2 = _rgb(palette.get("card2"), (25, 40, 55))
    accent = _rgb(palette.get("ok", palette.get("on")), on)
    sw, sh = max(80, int(w / 2)), max(48, int(h / 2))
    base = Image.new("RGB", (sw, sh), bg)
    draw = ImageDraw.Draw(base)
    for y in range(sh):
        t = y / float(max(1, sh - 1))
        c = _mix(_mix(bg, card2, 0.22), bg, t)
        draw.line((0, y, sw, y), fill=c)

    glow = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    if variant == "side":
        gd.ellipse((-sw * 0.8, sh * 0.08, sw * 1.5, sh * 0.55),
                   fill=on + (32,))
        gd.ellipse((-sw * 0.4, sh * 0.55, sw * 1.7, sh * 1.0),
                   fill=accent + (22,))
    else:
        gd.ellipse((sw * 0.25, -sh * 0.9, sw * 0.95, sh * 1.2),
                   fill=on + (34,))
        gd.ellipse((sw * 0.62, -sh * 0.3, sw * 1.15, sh * 1.3),
                   fill=accent + (22,))
    try:
        glow = glow.filter(ImageFilter.GaussianBlur(max(8, min(sw, sh) // 5)))
    except Exception:
        pass
    base = Image.alpha_composite(base.convert("RGBA"), glow)

    wave = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    wd = ImageDraw.Draw(wave)
    if variant == "side":
        ys = (0.30, 0.42, 0.54, 0.66, 0.78)
        for i, yfrac in enumerate(ys):
            pts = []
            amp = sh * (0.035 + 0.02 * (i % 3))
            phase = i * 1.27
            for x in range(-4, sw + 6, 3):
                t = x / float(max(1, sw))
                y = sh * yfrac + math.sin(t * (2.3 + i * 0.5) * math.pi + phase) * amp
                pts.append((x, y))
            wd.line(pts, fill=(_mix(line, on, 0.35 + 0.12 * i) + (92 - i * 9,)), width=1)
    else:
        for i, yfrac in enumerate((0.34, 0.48, 0.62)):
            pts = []
            phase = i * 1.1
            for x in range(-4, sw + 6, 3):
                t = x / float(max(1, sw))
                y = sh * yfrac + math.sin(t * (2.0 + i * 0.7) * math.pi + phase) * sh * (0.08 + i * 0.02)
                pts.append((x, y))
            wd.line(pts, fill=(_mix(line, on, 0.45 + 0.1 * i) + (90 - i * 10,)), width=1)
    base = Image.alpha_composite(base, wave)

    bars = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bars)
    if variant == "side":
        n = max(8, sw // 12)
        left, right = int(sw * 0.08), int(sw * 0.92)
        bw = max(2, (right - left) // n)
        base_y = int(sh * 0.86)
        for i in range(n):
            frac = max(0.08, 0.20 + 0.38 * abs(math.sin(i * 1.73 + 0.6))
                       * abs(math.cos(i * 0.47 + 0.2)))
            x0 = left + i * bw + 1
            x1 = max(x0 + 1, min(right, x0 + bw - 2))
            y0 = int(base_y - (sh * 0.26) * frac)
            c = _mix(on, accent, 0.35 + 0.35 * (i % 3) / 2.0)
            bd.rounded_rectangle((x0, y0, x1, base_y), radius=max(1, bw // 4),
                                 fill=c + (55 + (i % 4) * 8,))
    else:
        n = max(18, sw // 16)
        left, right = int(sw * 0.58), int(sw * 0.98)
        bw = max(2, (right - left) // n)
        base_y = int(sh * 0.80)
        for i in range(n):
            frac = max(0.10, 0.22 + 0.58 * abs(math.sin(i * 1.37))
                       * abs(math.cos(i * 0.53 + 0.4)))
            x0 = left + i * bw + 1
            x1 = max(x0 + 1, min(right, x0 + bw - 2))
            y0 = int(base_y - (sh * 0.48) * frac)
            c = _mix(on, accent, 0.25 + 0.45 * (i % 3) / 2.0)
            bd.rounded_rectangle((x0, y0, x1, base_y), radius=max(1, bw // 4),
                                 fill=c + (48 + (i % 4) * 7,))
    base = Image.alpha_composite(base, bars)

    # fine glass highlight along the top edge
    hi = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hi)
    hd.line((0, 0, sw, 0), fill=(255, 255, 255, 28), width=1)
    base = Image.alpha_composite(base, hi)
    return base.convert("RGB").resize((max(1, int(w)), max(1, int(h))), Image.LANCZOS)


def make_wave_image(w, h, palette, variant="side"):
    try:
        w, h = int(w), int(h)
    except Exception:
        return None
    if w < 20 or h < 20 or Image is None:
        return None
    key = (w, h, variant, palette.get("bg"), palette.get("on"), palette.get("line"),
           palette.get("card2"), palette.get("muted"), palette.get("ok"))
    img = _CACHE.get(key)
    if img is not None:
        _CACHE.move_to_end(key)
        return img
    img = _render(w, h, palette, variant)
    if img is not None:
        _CACHE[key] = img
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)
    return img


class WaveBackdrop(tk.Canvas):
    """Static procedural waveform/equalizer backdrop, re-rendered on resize only."""

    def __init__(self, parent, palette, variant="side", width=200, height=120,
                 rounded=False, **kw):
        super().__init__(parent, width=int(width), height=int(height),
                         bg=palette.get("bg", "#0b0d12"), highlightthickness=0, bd=0,
                         takefocus=0, **kw)
        self._palette = dict(palette or {})
        self._variant = variant
        self._rounded = bool(rounded)
        self._photo = None
        self._job = None
        self._last_size = None
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event):
        if event.width < 20 or event.height < 20:
            return
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
        self._job = self.after(80, self._redraw)

    def _redraw(self):
        self._job = None
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            w, h = int(self.winfo_width()), int(self.winfo_height())
        except Exception:
            w, h = 0, 0
        if w < 20 or h < 20:
            try:
                w, h = int(self.cget("width")), int(self.cget("height"))
            except Exception:
                return
        size = (w, h)
        if size == self._last_size and self._photo is not None:
            return
        self._last_size = size
        self.delete("all")
        img = make_wave_image(w, h, self._palette, self._variant)
        if img is not None and ImageTk is not None:
            try:
                if self._rounded:
                    img = img.convert("RGBA")
                    mask = Image.new("L", img.size, 0)
                    ImageDraw.Draw(mask).rounded_rectangle(
                        (0, 0, w - 1, h - 1), radius=max(8, min(18, h // 3)), fill=255)
                    img.putalpha(mask)
                    line = _rgb(self._palette.get("line"), (60, 80, 100))
                    edge = Image.new("RGBA", img.size, (0, 0, 0, 0))
                    ImageDraw.Draw(edge).rounded_rectangle(
                        (0, 0, w - 1, h - 1), radius=max(8, min(18, h // 3)),
                        outline=line + (190,), width=1)
                    img = Image.alpha_composite(img, edge)
                self._photo = ImageTk.PhotoImage(img)
                self.create_image(0, 0, anchor="nw", image=self._photo, tags="wave")
                return
            except Exception:
                self._photo = None
        # Pillow-less fallback: a few simple wave lines, still cheap.
        try:
            bg = self._palette.get("bg", "#0b0d12")
            on = self._palette.get("on", "#7b61ff")
            self.create_rectangle(0, 0, w, h, fill=bg, outline="")
            for i in range(5):
                pts = []
                amp = max(4, h * 0.035)
                for x in range(0, w + 8, 8):
                    y = h * (0.3 + i * 0.1) + math.sin((x / float(max(1, w))) * 4 * math.pi + i) * amp
                    pts.extend((x, y))
                self.create_line(*pts, fill=on, width=1)
        except Exception:
            pass

    def destroy(self):
        job = getattr(self, "_job", None)
        self._job = None
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass
        try:
            super().destroy()
        except Exception:
            pass
