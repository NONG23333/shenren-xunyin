# -*- coding: utf-8 -*-
"""High-resolution wheel renderer (Pillow, supersampled, anti-aliased).

Both the runtime overlay and the editor preview draw through this module so
that arcs stay smooth and transparency can be composited over any backdrop.
When Pillow is missing the callers fall back to their old Canvas drawing.
"""
import math
import os

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:          # pragma: no cover
    Image = ImageDraw = ImageFont = None

_FONT_DIR = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
_FONT_FILES = {
    False: ("msyh.ttc", "msyhl.ttc", "simhei.ttf", "simsun.ttc"),
    True: ("msyhbd.ttc", "msyh.ttc", "simhei.ttf", "simsun.ttc"),
}
_font_cache = {}


def available():
    return Image is not None


def _font(px, bold=False):
    px = max(6, int(px))
    key = (px, bool(bold))
    f = _font_cache.get(key)
    if f is not None:
        return f
    for name in _FONT_FILES[bool(bold)]:
        path = os.path.join(_FONT_DIR, name)
        if os.path.isfile(path):
            try:
                f = ImageFont.truetype(path, px)
                _font_cache[key] = f
                return f
            except Exception:
                continue
    try:
        f = ImageFont.load_default()
    except Exception:
        f = None
    _font_cache[key] = f
    return f


# ────────────────────────── geometry ──────────────────────────
def layout(items):
    """Group slices into sectors/bands.

    Each item may carry sector / band / bands metadata (ring-cut layout).
    Legacy uniform pages (one band per sector) are detected automatically.
    Returns [{"sector": s, "bands": b, "cells": {band: item_index}}].
    """
    items = list(items or [])
    if not items:
        return []
    if all(isinstance(it, dict) and "sector" in it and "band" in it for it in items):
        order = []
        info = {}
        for idx, it in enumerate(items):
            s = int(it.get("sector", 0))
            if s not in info:
                info[s] = {"sector": s, "bands": 1, "cells": {}}
                order.append(s)
            info[s]["bands"] = max(info[s]["bands"], int(it.get("bands", 1) or 1))
            info[s]["cells"][int(it.get("band", 0))] = idx
        return [info[s] for s in sorted(order)]
    return [{"sector": i, "bands": 1, "cells": {0: i}} for i in range(len(items))]


def _pts(r, a0, a1, cx, cy, steps=28):
    out = []
    for k in range(steps + 1):
        a = a0 + (a1 - a0) * k / float(steps)
        out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return out


def _wrap(draw, text, font, max_w):
    """Character-wise wrap (works for CJK and Latin); returns list of lines."""
    text = str(text or "")
    if not text:
        return []
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        trial = cur + ch
        try:
            w = draw.textlength(trial, font=font)
        except Exception:
            w = len(trial) * 8
        if cur and w > max_w:
            lines.append(cur)
            cur = ch
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def _fit(draw, text, font, max_w, max_lines):
    lines = _wrap(draw, text, font, max_w)
    if len(lines) <= max_lines:
        return lines
    lines = lines[:max_lines]
    last = lines[-1]
    while last:
        try:
            w = draw.textlength(last + "…", font=font)
        except Exception:
            w = (len(last) + 1) * 8
        if w <= max_w or len(last) <= 1:
            break
        last = last[:-1]
    lines[-1] = last + "…"
    return lines


# ────────────────────────── renderer ──────────────────────────
def render_wheel(items, style, size, selected=None, title="", subtitle="",
                 top_label="", footer="", alpha=1.0, ss=2):
    """Render the wheel to an RGBA image of ``size`` × ``size``.

    Rounded arcs are drawn at ``ss``× resolution and downsampled with LANCZOS,
    which removes the jagged edges of the old Canvas polygon drawing.
    Returns None when Pillow is unavailable.
    """
    if Image is None:
        return None
    size = max(80, int(size))
    S = size * ss
    sc = (size / 520.0) * ss
    cx = cy = S / 2.0
    outer, R, hub, cc = 250.0 * sc, 232.0 * sc, 78.0 * sc, 66.0 * sc
    st = dict(style or {})
    base_col = st.get("base_color") or "#1f1f2b"
    hi_col = st.get("highlight_color") or "#7b61ff"
    txt_col = st.get("text_color") or "#eef0f6"
    alt_col = _blend(base_col, hi_col, 0.09)
    empty_col = _blend(base_col, "#000000", 0.28)
    center_col = _blend(base_col, "#000000", 0.50)
    ring_col = _blend(base_col, "#ffffff", 0.22)
    outline_col = _blend(base_col, "#ffffff", 0.30)
    muted_col = _blend(txt_col, base_col, 0.45)

    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((cx - outer, cy - outer, cx + outer, cy + outer),
              fill=base_col, outline=ring_col, width=max(1, int(round(2 * sc))))

    items = list(items or [])
    secs = layout(items)
    n = len(secs)

    def _fill(idx, item):
        hovered = (selected is not None and idx == selected)
        kind = (item or {}).get("kind")
        if hovered:
            return hi_col, "#ffffff"
        if kind in ("empty", None):
            return empty_col, outline_col
        return (base_col if idx % 2 == 0 else alt_col), outline_col

    for si, sec in enumerate(secs):
        bands = max(1, int(sec.get("bands") or 1))
        a0 = math.radians(-90.0 + si * 360.0 / n)
        a1 = math.radians(-90.0 + (si + 1) * 360.0 / n)
        for b in range(bands):
            idx = sec["cells"].get(b)
            item = items[idx] if idx is not None and idx < len(items) else None
            r_in = hub + (R - hub) * b / float(bands)
            r_out = hub + (R - hub) * (b + 1) / float(bands)
            pts = _pts(r_out, a0, a1, cx, cy) + list(reversed(_pts(r_in, a0, a1, cx, cy)))
            fill, outline = _fill(idx, item)
            d.polygon(pts, fill=fill)
            d.line(pts + [pts[0]], fill=outline, width=max(1, int(round(1.5 * sc))))
            if item is None:
                continue
            mid = (a0 + a1) / 2.0
            rmid = (r_in + r_out) / 2.0
            tx = cx + rmid * math.cos(mid)
            ty = cy + rmid * math.sin(mid)
            kind = item.get("kind")
            label = item.get("label") or ""
            if kind == "clip":
                num = "♪ %d" % (idx + 1)
            elif kind == "media":
                num = "▶ %d" % (idx + 1)
            elif kind == "more":
                num = "▸"
            elif kind == "empty":
                num = "·"
            elif kind == "preset":
                num = str(idx + 1)
            elif kind == "none":
                num = ""
            else:
                num = str(idx + 1)
            hovered = (selected is not None and idx == selected)
            fg_num = "#ffffff" if hovered else (muted_col if kind in ("empty", None) else hi_col)
            fg_txt = "#ffffff" if hovered else (muted_col if kind in ("empty", None) else txt_col)
            band_h = (R - hub) / bands
            # available arc width at the cell mid radius, kept a little inside
            arc_w = max(30.0, abs((a1 - a0)) * rmid * 0.72)
            f_num = _font(max(7, 9 * sc) * 1.0, True)
            f_txt = _font(max(7, 9 * sc), hovered)
            if kind == "empty":
                # single muted dot/word to keep empty ring cells clean
                if band_h >= 30 * sc:
                    d.text((tx, ty), text="空位" if bands > 1 or sec.get("bands", 1) > 1 else "空位",
                           font=f_txt, fill=fg_txt, anchor="mm")
                continue
            if band_h >= 42 * sc:
                d.text((tx, ty - 10 * sc), num, font=f_num, fill=fg_num, anchor="mm")
                lines = _fit(d, label, f_txt, arc_w, 2)
                if len(lines) == 1:
                    d.text((tx, ty + 9 * sc), lines[0], font=f_txt, fill=fg_txt, anchor="mm")
                elif lines:
                    d.text((tx, ty + 9 * sc), "\n".join(lines), font=f_txt, fill=fg_txt,
                           anchor="mm", align="center", spacing=0)
            else:
                lines = _fit(d, label, f_txt, arc_w, 1)
                if lines:
                    d.text((tx, ty), num + " " + lines[0], font=f_txt, fill=fg_txt, anchor="mm")

    # center hub
    d.ellipse((cx - cc, cy - cc, cx + cc, cy + cc), fill=center_col,
              outline=(hi_col if selected is not None else outline_col),
              width=max(1, int(round(2 * sc))))
    f_title = _font(max(8, 11 * sc), True)
    f_sub = _font(max(6, 7.5 * sc), False)
    if title:
        lines = _fit(d, title, f_title, cc * 1.45, 2)
        if len(lines) == 1:
            d.text((cx, cy - (9 * sc if subtitle else 0)), lines[0], font=f_title,
                   fill="#ffffff", anchor="mm")
        elif lines:
            d.text((cx, cy - (9 * sc if subtitle else 0)), "\n".join(lines), font=f_title,
                   fill="#ffffff", anchor="mm", align="center", spacing=0)
    if subtitle:
        lines = _fit(d, subtitle, f_sub, cc * 1.55, 2)
        if lines:
            d.text((cx, cy + (11 * sc if title else 0)), "\n".join(lines), font=f_sub,
                   fill=muted_col, anchor="mm", align="center", spacing=0)
    if top_label:
        f_top = _font(max(7, 8 * sc), False)
        d.text((cx, 18 * sc), top_label, font=f_top, fill=_desat(st.get("text_color") or "#eef0f6", 0.6),
               anchor="mm")
    if footer:
        f_foot = _font(max(6, 8 * sc), False)
        d.text((cx, S - 15 * sc), footer, font=f_foot, fill=_desat(st.get("text_color") or "#eef0f6", 0.6),
               anchor="mm")

    try:
        img = img.resize((size, size), Image.LANCZOS)
    except Exception:
        pass
    if alpha < 0.999:
        a = img.getchannel("A").point(lambda v: int(v * max(0.0, min(1.0, alpha))))
        img.putalpha(a)
    return img


def _hex(c):
    c = (c or "#000000").lstrip("#")
    try:
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except Exception:
        return 0, 0, 0


def _blend(c1, c2, t):
    r1, g1, b1 = _hex(c1)
    r2, g2, b2 = _hex(c2)
    t = max(0.0, min(1.0, float(t)))
    return "#%02x%02x%02x" % (round(r1 + (r2 - r1) * t), round(g1 + (g2 - g1) * t),
                               round(b1 + (b2 - b1) * t))


def _desat(c, t):
    r, g, b = _hex(c)
    dark = _hex("#1f1f2b")
    rr = round(r + (dark[0] - r) * t)
    gg = round(g + (dark[1] - g) * t)
    bb = round(b + (dark[2] - b) * t)
    return "#%02x%02x%02x" % (rr, gg, bb)


def over_backdrop(wheel_img, bg_img):
    """Alpha-composite a rendered wheel over an RGB/RGBA backdrop."""
    if wheel_img is None:
        return bg_img
    base = bg_img.convert("RGBA")
    base.alpha_composite(wheel_img)
    return base


def on_color(wheel_img, color):
    """Composite an RGBA wheel over a solid colour (used for the chroma-key overlay)."""
    if wheel_img is None or Image is None:
        return None
    base = Image.new("RGBA", wheel_img.size, color)
    base.alpha_composite(wheel_img)
    return base.convert("RGB")


def make_preview_backdrop(size, seed=7):
    """A calm 'desktop-like' backdrop so transparency changes are visible."""
    if Image is None:
        return None
    import random
    rnd = random.Random(seed)
    img = Image.new("RGBA", (size, size), (15, 20, 32, 255))
    d = ImageDraw.Draw(img)
    # vertical gradient
    top, bot = (18, 26, 44), (48, 34, 62)
    for y in range(size):
        k = y / max(1, size - 1)
        d.line((0, y, size, y), fill=(int(top[0] + (bot[0] - top[0]) * k),
                                      int(top[1] + (bot[1] - top[1]) * k),
                                      int(top[2] + (bot[2] - top[2]) * k), 255))
    # a few soft colour blocks (drawn on a transparent layer, then alpha-composited)
    layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    palettes = [(60, 120, 190), (190, 90, 120), (90, 170, 120), (200, 160, 80), (130, 100, 190)]
    for i in range(7):
        w = rnd.randint(int(size * 0.18), int(size * 0.42))
        h = rnd.randint(int(size * 0.12), int(size * 0.30))
        x = rnd.randint(-int(w * 0.2), size - int(w * 0.5))
        y = rnd.randint(-int(h * 0.2), size - int(h * 0.5))
        c = palettes[i % len(palettes)]
        ld.rectangle((x, y, x + w, y + h), fill=(c[0], c[1], c[2], 26 + (i * 9) % 30))
    # subtle grid lines
    for i in range(0, size, max(24, size // 16)):
        ld.line((i, 0, i, size), fill=(255, 255, 255, 10))
        ld.line((0, i, size, i), fill=(255, 255, 255, 10))
    img.alpha_composite(layer)
    return img


# ────────────────────────── source dock (separate row above the wheel) ──────────────────────────
DOCK_BOX_W = 116
DOCK_BOX_H = 58
DOCK_GAP = 8
DOCK_PAD = 10


def dock_metrics(n):
    """Return (total_width, total_height, box_w, box_h, gap, pad)."""
    n = max(1, int(n))
    return (DOCK_PAD * 2 + n * DOCK_BOX_W + (n - 1) * DOCK_GAP,
            DOCK_PAD * 2 + DOCK_BOX_H, DOCK_BOX_W, DOCK_BOX_H, DOCK_GAP, DOCK_PAD)


def dock_boxes(n):
    """Box rectangles (x, y, w, h) inside the dock panel."""
    total_w, total_h, bw, bh, gap, pad = dock_metrics(n)
    return [(pad + i * (bw + gap), pad, bw, bh) for i in range(max(1, int(n)))]


def render_source_dock(items, style, hover=None, ss=2):
    """Render the independent source bar shown above the wheel.

    Layout is symmetric around the physical-mic box in the middle: programs
    are placed to its left and right. Returns an RGBA image or None.
    """
    if Image is None:
        return None
    items = list(items or [])
    n = max(1, len(items))
    total_w, total_h, bw, bh, gap, pad = dock_metrics(n)
    S = ss
    W, H = total_w * S, total_h * S
    st = dict(style or {})
    base_col = st.get("base_color") or "#1f1f2b"
    hi_col = st.get("highlight_color") or "#7b61ff"
    txt_col = st.get("text_color") or "#eef0f6"
    alt_col = _blend(base_col, hi_col, 0.09)
    panel_col = _blend(base_col, "#000000", 0.30)
    outline_col = _blend(base_col, "#ffffff", 0.30)
    muted_col = _blend(txt_col, base_col, 0.45)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # enclosing panel so the source row reads as one independent boxed area
    d.rounded_rectangle((0, 0, W - 1, H - 1), radius=18 * S, fill=panel_col,
                        outline=outline_col, width=max(1, int(round(2 * S))))
    boxes = dock_boxes(n)
    f_main = _font(11 * S, True)
    f_sub = _font(8 * S, False)
    for i, box in enumerate(boxes):
        x, y, w, h = [int(v * S) for v in box]
        item = items[i] if i < len(items) else {}
        hov = (hover is not None and i == hover)
        if item is None:
            d.rounded_rectangle((x, y, x + w - 1, y + h - 1), radius=12 * S,
                                fill=_blend(base_col, "#000000", 0.45),
                                outline=_blend(base_col, "#ffffff", 0.14),
                                width=max(1, int(round(1.2 * S))))
            d.text((x + w / 2.0, y + h / 2.0), "—", font=f_sub, fill=muted_col, anchor="mm")
            continue
        kind = item.get("kind")
        fill = hi_col if hov else (base_col if i % 2 == 0 else alt_col)
        d.rounded_rectangle((x, y, x + w - 1, y + h - 1), radius=12 * S, fill=fill,
                            outline=("#ffffff" if hov else outline_col),
                            width=max(1, int(round((2 if hov else 1.5) * S))))
        cx = x + w / 2.0
        label = item.get("label") or ("物理麦" if kind == "mic" else "程序")
        main_color = "#ffffff" if hov else txt_col
        sub_color = "#ffffff" if hov else muted_col
        if kind == "mic":
            lines = [label]
            sub = "中心音源"
            main_y, sub_y = y + h * 0.36, y + h * 0.75
        else:
            lines = _fit(d, label, f_main, (w - 10 * S), 2)
            sub = "程序音源"
            main_y, sub_y = y + h * 0.36, y + h * 0.80
        if len(lines) == 1:
            d.text((cx, main_y), lines[0], font=f_main, fill=main_color, anchor="mm")
        elif lines:
            d.text((cx, main_y), "\n".join(lines), font=f_main, fill=main_color,
                   anchor="mm", align="center", spacing=0)
        d.text((cx, sub_y), sub, font=f_sub, fill=sub_color, anchor="mm")
    try:
        img = img.resize((total_w, total_h), Image.LANCZOS)
    except Exception:
        pass
    return img
