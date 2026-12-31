# -*- coding: utf-8 -*-
"""Small Tk UI kit: rounded surfaces, pill buttons and a custom toggle switch."""
import base64
import io
import math
import os
import tkinter as tk
import tkinter.font as tkfont

if os.environ.get("SB_NO_PIL"):
    Image = ImageDraw = None
else:
    try:
        from PIL import Image, ImageDraw
    except Exception:            # pragma: no cover
        Image = ImageDraw = None


if os.environ.get("SB_NO_TTK"):
    ttk = None
else:
    try:
        import tkinter.ttk as ttk
    except Exception:            # pragma: no cover
        ttk = None

_PHOTO_CACHE = {}
_PHOTO_MAX = 140
_AA_ENABLED = not bool(os.environ.get("SB_DISABLE_AA"))


def _mix_hex(c1, c2, t):
    try:
        a = str(c1).lstrip("#")
        b = str(c2).lstrip("#")
        if len(a) == 3:
            a = "".join(ch * 2 for ch in a)
        if len(b) == 3:
            b = "".join(ch * 2 for ch in b)
        t = max(0.0, min(1.0, float(t)))
        vals = []
        for i in (0, 2, 4):
            x = int(a[i:i + 2], 16)
            y = int(b[i:i + 2], 16)
            vals.append(int(round(x + (y - x) * t)))
        return "#%02x%02x%02x" % tuple(vals)
    except Exception:
        return c1


def clear_photo_cache():
    """Drop Tk PhotoImage references while their Tk interpreter is still alive."""
    try:
        _PHOTO_CACHE.clear()
    except Exception:
        pass


def _rounded_photo(w, h, radius, fill, outline="", width=1, scale=3):
    """Return a cached antialiased (Pillow) rounded-rect PhotoImage, or None."""
    if Image is None or not _AA_ENABLED:
        return None
    try:
        w, h = int(max(2, w)), int(max(2, h))
        radius = int(max(0, radius))
        key = (w, h, radius, fill, outline, int(width))
        if key in _PHOTO_CACHE:
            return _PHOTO_CACHE[key]
        big = Image.new("RGBA", (w * scale, h * scale), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        box = (scale, scale, w * scale - scale, h * scale - scale)
        if outline:
            d.rounded_rectangle(box, radius=radius * scale, fill=fill,
                                outline=outline, width=max(1, int(width * scale)))
        else:
            d.rounded_rectangle(box, radius=radius * scale, fill=fill)
        img = big.resize((w, h), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        photo = tk.PhotoImage(data=base64.b64encode(buf.getvalue()).decode("ascii"))
        if len(_PHOTO_CACHE) >= _PHOTO_MAX:
            _PHOTO_CACHE.pop(next(iter(_PHOTO_CACHE)))
        _PHOTO_CACHE[key] = photo
        return photo
    except Exception:
        return None


def make_scrollbar(parent, command):
    """Slim themed scrollbar (ttk clam style, colors updated by apply_scrollbar_style)."""
    if ttk is not None:
        try:
            return ttk.Scrollbar(parent, orient="vertical", command=command,
                                 style="Slim.Vertical.TScrollbar")
        except Exception:
            pass
    return tk.Scrollbar(parent, orient="vertical", command=command,
                        bg="#212634", troughcolor="#0e1016", highlightthickness=0, bd=0, width=10)


def apply_scrollbar_style(palette):
    """Theme the ttk scrollbar trough/thumb instead of the white native bar."""
    if ttk is None:
        return
    try:
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.layout("Slim.Vertical.TScrollbar", [
            ("Vertical.Scrollbar.trough", {
                "children": [
                    ("Vertical.Scrollbar.uparrow", {"side": "top", "sticky": ""}),
                    ("Vertical.Scrollbar.downarrow", {"side": "bottom", "sticky": ""}),
                    ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"}),
                ],
                "sticky": "ns"})])
        style.configure("Slim.Vertical.TScrollbar",
                        troughcolor=palette["bg"], background=palette["line"],
                        darkcolor=palette["line"], lightcolor=palette["line"],
                        bordercolor=palette["bg"], arrowcolor=palette["muted"],
                        gripcount=0, arrowsize=13, width=14)
        style.map("Slim.Vertical.TScrollbar",
                  background=[("active", palette["on"]), ("pressed", palette["on"])],
                  darkcolor=[("active", palette["on"]), ("pressed", palette["on"])],
                  lightcolor=[("active", palette["on"]), ("pressed", palette["on"])],
                  arrowcolor=[("active", palette["on_tx"]), ("pressed", palette["on_tx"])])
    except Exception:
        pass


def round_rect(cv, x1, y1, x2, y2, radius, fill="", outline="", width=1, tags=""):
    """Draw a rounded rectangle on a Canvas using polygon points."""
    r = max(0.0, min(float(radius), (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    if r <= 0.5:
        return cv.create_rectangle(x1, y1, x2, y2, fill=fill, outline=outline,
                                   width=width, tags=tags)
    pts = []
    corners = (
        (x1 + r, y1 + r, 180, 270),
        (x2 - r, y1 + r, 270, 360),
        (x2 - r, y2 - r, 0, 90),
        (x1 + r, y2 - r, 90, 180),
    )
    for cx, cy, a0, a1 in corners:
        for k in range(7):
            a = math.radians(a0 + (a1 - a0) * k / 6.0)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return cv.create_polygon([v for p in pts for v in p], fill=fill, outline=outline,
                             width=width, tags=tags)


class RoundedButton(tk.Canvas):
    """Pill-shaped flat button with text/icon, hover state and a Button-like API."""

    def __init__(self, parent, text="", command=None, bg="#212634", fg="#ffffff",
                 hover=None, image=None, padx=12, height=34, radius=14,
                 font=("Microsoft YaHei UI", 9), anchor="center", state="normal",
                 min_width=0, **kw):
        parent_bg = "#0e1016"
        try:
            parent_bg = parent.cget("bg")
        except Exception:
            pass
        super().__init__(parent, bg=parent_bg, highlightthickness=0, bd=0,
                         width=10, height=height, cursor="hand2", takefocus=0)
        self._text = str(text or "")
        self._command = command
        self._fill = bg
        self._fg = fg
        self._hover = hover or bg
        self._image = image
        self._padx = int(padx)
        self._height = int(height)
        self._radius = int(radius)
        self._font = font
        self._anchor = anchor
        self._state = state
        self._min_width = int(min_width or 0)
        self._hovering = False
        self._pressed = False
        self._req_w = self._measure()[0]
        self._req_h = self._height
        tk.Canvas.configure(self, width=self._req_w, height=self._req_h)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Configure>", self._on_configure)
        self._redraw()

    def _measure(self):
        try:
            f = tkfont.Font(font=self._font)
            tw = f.measure(self._text) if self._text else 0
        except Exception:
            tw = len(self._text) * 8
        iw = self._image.width() if self._image is not None else 0
        gap = 6 if (tw and iw) else 0
        w = max(self._min_width, self._padx * 2 + tw + iw + gap)
        h = max(self._height, (self._image.height() + 12) if self._image is not None else 0)
        return int(w), int(h)

    def _on_configure(self, event):
        try:
            self._cw, self._ch = event.width, event.height
            self._redraw()
        except Exception:
            pass

    def _on_enter(self, event=None):
        self._hovering = True
        self._redraw()

    def _on_leave(self, event=None):
        self._hovering = False
        self._pressed = False
        self._redraw()

    def _on_press(self, event=None):
        if self._state == "normal":
            self._pressed = True

    def _on_release(self, event=None):
        if self._pressed and self._state == "normal":
            self._pressed = False
            self.invoke()
        else:
            self._pressed = False

    def invoke(self):
        if self._state != "normal" or self._command is None:
            return None
        try:
            return self._command()
        except Exception:
            return None

    def _redraw(self):
        try:
            self.delete("all")
        except Exception:
            return
        w = getattr(self, "_cw", 0) or self._req_w
        h = getattr(self, "_ch", 0) or self._req_h
        fill = self._fill if self._state == "normal" else "#30364a"
        if self._hovering and self._state == "normal":
            fill = self._hover
        photo = _rounded_photo(w, h, self._radius, fill, "", 0)
        if photo is not None:
            self.create_image(0, 0, image=photo, anchor="nw")
        else:
            round_rect(self, 1, 1, w - 1, h - 1, self._radius, fill=fill, outline="", width=0, tags="bg")
        iw = self._image.width() if self._image is not None else 0
        try:
            f = tkfont.Font(font=self._font)
            tw = f.measure(self._text) if self._text else 0
        except Exception:
            tw = len(self._text) * 8
        gap = 6 if (tw and iw) else 0
        total = iw + gap + tw
        if self._anchor == "w":
            start = self._padx
        else:
            start = max(self._padx, (w - total) / 2.0)
        if self._image is not None:
            self.create_image(start, h / 2.0, image=self._image, anchor="w")
        if self._text:
            self.create_text(start + iw + gap, h / 2.0, text=self._text, fill=self._fg,
                             font=self._font, anchor="w")
        self._img_ref = self._image

    def configure(self, **kw):
        changed = False
        for k, v in list(kw.items()):
            if k == "text":
                self._text = str(v); changed = True
            elif k == "command":
                self._command = v
            elif k == "state":
                self._state = v; changed = True
            elif k == "bg":
                self._fill = v; changed = True
            elif k == "fg":
                self._fg = v
            elif k == "image":
                self._image = v; changed = True
            elif k == "font":
                self._font = v; changed = True
            elif k == "padx":
                self._padx = int(v); changed = True
            elif k == "anchor":
                self._anchor = v; changed = True
            elif k == "hover":
                self._hover = v
            elif k in ("activebackground", "activeforeground", "highlightbackground",
                       "highlightthickness", "takefocus", "cursor", "relief", "bd",
                       "compound", "width", "height", "overrelief"):
                # accepted for compatibility with tk.Button-style calls
                pass
            else:
                try:
                    tk.Canvas.configure(self, **{k: v})
                except Exception:
                    pass
        if changed:
            self._req_w, self._req_h = self._measure()
            try:
                tk.Canvas.configure(self, width=self._req_w, height=self._req_h)
            except Exception:
                pass
        self._redraw()
        return self

    config = configure

    def cget(self, key):
        if key == "text":
            return self._text
        if key == "state":
            return self._state
        if key == "bg":
            return self._fill
        if key == "fg":
            return self._fg
        return tk.Canvas.cget(self, key)

    def __getitem__(self, key):
        return self.cget(key)


class RoundedCard(tk.Canvas):
    """Rounded panel with an inset body frame; body children stay normal Tk widgets."""

    def __init__(self, parent, bg="#0e1016", fill="#171a23", border="#2b3242",
                 radius=18, inset=None, **kw):
        self._inset = int(inset if inset is not None else max(4, radius // 2))
        super().__init__(parent, bg=bg, highlightthickness=0, bd=0,
                         width=400, height=100, takefocus=0)
        self._fill = fill
        self._border = border
        self._radius = int(radius)
        self._bg = bg
        self.body = tk.Frame(self, bg=fill)
        self._win = self.create_window(self._inset, self._inset, window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._on_body)
        self.bind("<Configure>", self._on_canvas)
        self._last_h = 0
        self._glow_color = None
        self._glow_phase = 0.0
        self._glow_items = []

    def _desired_h(self):
        return self.body.winfo_reqheight() + 2 * self._inset

    def _on_body(self, event=None):
        h = self._desired_h()
        if h != self._last_h:
            self._last_h = h
            try:
                tk.Canvas.configure(self, height=h)
            except Exception:
                pass
        self._redraw()

    def _on_canvas(self, event):
        try:
            w = event.width
            if w > 1:
                self.itemconfigure(self._win, width=max(1, w - 2 * self._inset))
            h = self._desired_h()
            if h != self._last_h:
                self._last_h = h
                tk.Canvas.configure(self, height=h)
            self._redraw()
        except Exception:
            pass

    def _redraw(self):
        try:
            self.delete("bg")
            self.delete("glow")
            w = self.winfo_width() or int(self.cget("width"))
            h = self.winfo_height() or int(self._desired_h())
            if w <= 1:
                w = 400
            if h <= 1:
                h = self._desired_h()
            photo = _rounded_photo(w, h, self._radius, self._fill, self._border, 1)
            if photo is not None:
                self.create_image(0, 0, image=photo, anchor="nw", tags="bg")
            else:
                round_rect(self, 1, 1, w - 1, h - 1, self._radius,
                           fill=self._fill, outline=self._border, width=1, tags="bg")
            self.tag_lower("bg")
            self._draw_glow(w, h)
        except Exception:
            pass

    def _draw_glow(self, w, h):
        self._glow_items = []
        if not self._glow_color or w < 8 or h < 8:
            return
        try:
            # 外层：柔和的同色光带；内层：亮色虚线环，靠 dashoffset 循环流动。
            base = round_rect(
                self, 1, 1, w - 2, h - 2, max(2, self._radius - 1), fill="",
                outline=self._glow_color, width=4, tags=("glow", "glowring"))
            self._glow_items.append((base, 0.0))
            flow = round_rect(
                self, 2, 2, w - 3, h - 3, max(2, self._radius - 2), fill="",
                outline=self._glow_color, width=2, tags=("glow", "glowring"))
            try:
                self.itemconfigure(flow, dash=(9, 15), dashoffset=0)
            except Exception:
                pass
            self._glow_items.append((flow, 1.7))
            self._apply_glow_colors()
        except Exception:
            self._glow_items = []

    def _apply_glow_colors(self):
        if not self._glow_color or not self._glow_items:
            return
        for idx, (item, shift) in enumerate(self._glow_items):
            k = 0.5 + 0.5 * math.sin(self._glow_phase + shift)
            if idx == 0:
                color = _mix_hex(self._fill, self._glow_color, 0.45 + 0.35 * k)
            else:
                color = _mix_hex(self._glow_color, "#ffffff", 0.18 + 0.42 * k)
            try:
                if idx == 1:
                    # 虚线循环：24px 一个周期，phase 每步 0.34 → 约 2.6 秒一圈。
                    offset = int((self._glow_phase * 4.2) % 24)
                    self.itemconfigure(item, outline=color, dashoffset=offset)
                else:
                    self.itemconfigure(item, outline=color)
            except Exception:
                pass

    def set_glow(self, color=None):
        """Enable/disable an animated glow ring (color = wheel highlight color)."""
        new = color or None
        if new == self._glow_color:
            return
        self._glow_color = new
        if not self._glow_color:
            self._glow_items = []
        self._redraw()

    def set_glow_phase(self, phase):
        self._glow_phase = float(phase)
        if self._glow_color and self._glow_items:
            self._apply_glow_colors()

    def set_colors(self, fill=None, border=None):
        if fill is not None:
            self._fill = fill
            try:
                self.body.configure(bg=fill)
            except Exception:
                pass
        if border is not None:
            self._border = border
        self._redraw()

    def cget(self, key):
        if key == "highlightbackground":
            return self._border
        if key == "highlightthickness":
            return 1
        return tk.Canvas.cget(self, key)

    def __getitem__(self, key):
        return self.cget(key)


class ToggleSwitch(tk.Canvas):
    """Flat pill-shaped switch bound to a tk.BooleanVar."""
    def __init__(self, parent, variable, command=None, bg=None,
                 on_color="#7c5cf5", off_color="#2b3142",
                 knob_color="#ffffff", width=38, height=22):
        bg = bg or parent.cget("bg")
        super().__init__(parent, width=width, height=height, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.var = variable
        self.command = command
        self.on_color = on_color
        self.off_color = off_color
        self.knob_color = knob_color
        self._width = width
        self._height = height
        self._trace = variable.trace_add("write", lambda *a: self._draw())
        self.bind("<Button-1>", self._toggle)
        self.bind("<Destroy>", self._on_destroy)
        self._draw()

    def _on_destroy(self, event=None):
        try:
            self.var.trace_remove("write", self._trace)
        except Exception:
            pass

    def _toggle(self, event=None):
        self.var.set(not bool(self.var.get()))
        if self.command is not None:
            try:
                self.command()
            except Exception:
                pass
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self._width, self._height
        on = bool(self.var.get())
        track = self.on_color if on else self.off_color
        if Image is not None and _AA_ENABLED:
            try:
                key = ("toggle", w, h, on, self.on_color, self.off_color, self.knob_color)
                photo = _PHOTO_CACHE.get(key)
                if photo is None:
                    scale = 4
                    img = Image.new("RGBA", (w * scale, h * scale), (0, 0, 0, 0))
                    d = ImageDraw.Draw(img)
                    d.rounded_rectangle((scale, scale, w * scale - scale, h * scale - scale),
                                        radius=(h - 2) * scale / 2.0, fill=track)
                    knob = h - 6
                    x = (w - knob - 3) if on else 3
                    d.ellipse((x * scale, 3 * scale, (x + knob) * scale, (3 + knob) * scale),
                              fill=self.knob_color)
                    small = img.resize((w, h), Image.LANCZOS)
                    buf = io.BytesIO()
                    small.save(buf, format="PNG")
                    photo = tk.PhotoImage(data=base64.b64encode(buf.getvalue()).decode("ascii"))
                    _PHOTO_CACHE[key] = photo
                self.create_image(0, 0, image=photo, anchor="nw")
                return
            except Exception:
                pass
        self.create_oval(1, 1, h - 1, h - 1, fill=track, outline="")
        self.create_oval(w - h + 1, 1, w - 1, h - 1, fill=track, outline="")
        self.create_rectangle(h / 2.0, 1, w - h / 2.0, h - 1, fill=track, outline="")
        knob = h - 6
        x = (w - knob - 3) if on else 3
        self.create_oval(x, 3, x + knob, 3 + knob, fill=self.knob_color, outline="")

    def refresh(self):
        self._draw()


class ToolTipManager:
    """Small hover tooltip manager; tips appear ABOVE the hovered widget text."""

    def __init__(self, master, bg="#171a23", fg="#eef0f6", border="#7b61ff",
                 font=("Microsoft YaHei UI", 9)):
        self.master = master
        self.bg = bg
        self.fg = fg
        self.border = border
        self.font = font
        self._after = None
        self._pending = None
        self._tip = None
        self.count = 0

    def attach(self, widget, text, delay=380):
        text = str(text or "").strip()
        if not text:
            return
        try:
            widget.bind("<Enter>", lambda e, w=widget, t=text: self._enter(w, t), add="+")
            widget.bind("<Leave>", lambda e, w=widget: self._leave(w), add="+")
            widget.bind("<ButtonPress-1>", lambda e: self.hide(), add="+")
            self.count += 1
        except Exception:
            pass

    def _cancel(self):
        if self._after is not None:
            try:
                self.master.after_cancel(self._after)
            except Exception:
                pass
            self._after = None
        self._pending = None

    def _enter(self, widget, text):
        self._cancel()
        self.hide()
        self._pending = (widget, text)
        try:
            self._after = self.master.after(380, self._show)
        except Exception:
            self._after = None

    def _leave(self, _widget=None):
        self._cancel()
        self.hide()

    def _show(self):
        self._after = None
        pending = self._pending
        self._pending = None
        if not pending:
            return
        widget, text = pending
        try:
            if not widget.winfo_exists():
                return
            self.hide()
            tip = tk.Toplevel(self.master)
            tip.withdraw()
            tip.overrideredirect(True)
            try:
                tip.attributes("-topmost", True)
            except Exception:
                pass
            tip.configure(bg=self.border)
            lbl = tk.Label(tip, text=text, bg=self.bg, fg=self.fg, font=self.font,
                           justify="left", wraplength=300, padx=12, pady=8)
            lbl.pack(padx=1, pady=1)
            tip.update_idletasks()
            tw, th = tip.winfo_reqwidth(), tip.winfo_reqheight()
            wx, wy = widget.winfo_rootx(), widget.winfo_rooty()
            ww = widget.winfo_width()
            try:
                sw = self.master.winfo_screenwidth()
            except Exception:
                sw = 1920
            x = wx + (ww - tw) // 2
            y = wy - th - 8
            if x < 8:
                x = 8
            if x + tw > sw - 8:
                x = sw - tw - 8
            if y < 8:
                y = wy + widget.winfo_height() + 8
            tip.geometry("+%d+%d" % (x, y))
            tip.deiconify()
            tip.lift()
            self._tip = tip
        except Exception:
            self.hide()

    def hide(self):
        if self._tip is not None:
            try:
                self._tip.destroy()
            except Exception:
                pass
            self._tip = None

    def destroy(self):
        self._cancel()
        self.hide()
        self.count = 0


class ScrollHub:
    """Route the mouse wheel to the scrollable area under the pointer.

    All scroll canvases register (area_widget, canvas). A single bind_all
    handler walks up from the widget under the pointer, so multiple canvases
    and their scrollbars no longer fight over <MouseWheel> or unbind each
    other on Enter/Leave.
    """

    def __init__(self, master):
        self.master = master
        self._areas = []
        try:
            master.bind_all("<MouseWheel>", self.on_wheel, add="+")
        except Exception:
            pass

    def clear(self):
        self._areas = []

    def add(self, area, canvas):
        """Register a visible area whose wheel events scroll ``canvas``."""
        if area is None or canvas is None:
            return
        self._areas.append((area, canvas))

    def _canvas_for(self, widget):
        w = widget
        while w is not None:
            for area, cv in self._areas:
                if w == area:
                    return cv
            try:
                w = w.master
            except Exception:
                break
        return None

    def on_wheel(self, event):
        cv = self._canvas_for(getattr(event, "widget", None))
        if cv is None:
            return
        try:
            delta = int(getattr(event, "delta", 0) or 0)
            if delta == 0:
                return
            steps = -int(delta / 120)
            if steps == 0:
                steps = -1 if delta > 0 else 1
            cv.yview_scroll(steps, "units")
            cb = getattr(cv, "_scroll_notify", None)
            if cb is not None:
                try:
                    cb()
                except Exception:
                    pass
        except Exception:
            pass
