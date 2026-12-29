# -*- coding: utf-8 -*-
"""Generate the app icon (.ico) and a consistent line-icon set (PNG).

Run with a Python that has Pillow:
    python make_icons.py
Assets are written to <this dir>/assets/icons and assets/app.ico.
"""
import math
import os
from PIL import Image, ImageDraw

BASE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(BASE, "assets")
ICONS = os.path.join(ASSETS, "icons")
os.makedirs(ICONS, exist_ok=True)

WHITE = (238, 241, 248, 255)
MUTED = (154, 163, 184, 255)
ACCENT = (124, 92, 245, 255)


def canvas(size=18, scale=4, color=WHITE):
    img = Image.new("RGBA", (size * scale, size * scale), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img), scale


def save(img, name, scale=4):
    size = img.width // scale
    img = img.resize((size, size), Image.LANCZOS)
    img.save(os.path.join(ICONS, name))


def rr(d, box, radius, fill=None, outline=None, width=1):
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def line(d, pts, color=WHITE, width=2, scale=4):
    d.line([(int(x * scale), int(y * scale)) for x, y in pts], fill=color,
           width=int(width * scale), joint="curve")


def ellipse(d, box, fill=None, outline=None, width=2, scale=4):
    d.ellipse([int(v * scale) for v in box], fill=fill, outline=outline, width=int(width * scale))


def icon_plus(color=WHITE):
    img, d, s = canvas(color=color)
    rr(d, (3 * s, 8.2 * s, 15 * s, 9.8 * s), 0.8 * s, fill=color)
    rr(d, (8.2 * s, 3 * s, 9.8 * s, 15 * s), 0.8 * s, fill=color)
    save(img, "plus.png")


def icon_minus(color=WHITE):
    img, d, s = canvas(color=color)
    rr(d, (3 * s, 8.2 * s, 15 * s, 9.8 * s), 0.8 * s, fill=color)
    save(img, "minus.png")


def icon_folder():
    img, d, s = canvas()
    d.polygon([(2 * s, 5 * s), (7 * s, 5 * s), (8.7 * s, 7 * s), (16 * s, 7 * s),
               (16 * s, 14.5 * s), (2 * s, 14.5 * s)], fill=WHITE)
    d.rounded_rectangle((2 * s, 8.2 * s, 16 * s, 14.5 * s), radius=1.4 * s, fill=WHITE)
    save(img, "folder.png")


def icon_stop():
    img, d, s = canvas()
    rr(d, (4.5 * s, 4.5 * s, 13.5 * s, 13.5 * s), 2.2 * s, fill=WHITE)
    save(img, "stop.png")


def icon_edit(color=MUTED):
    img, d, s = canvas(color=color)
    # pencil from lower-left to upper-right
    d.polygon([(4.2 * s, 13.2 * s), (4.8 * s, 10.2 * s), (11.4 * s, 3.6 * s),
               (14.4 * s, 6.6 * s), (7.8 * s, 13.2 * s)], fill=color)
    d.polygon([(4.2 * s, 13.2 * s), (4.8 * s, 10.2 * s), (7.8 * s, 13.2 * s)], fill=color)
    d.line([(10.4 * s, 4.6 * s), (13.4 * s, 7.6 * s)], fill=(23, 26, 35, 255), width=int(1.1 * s))
    save(img, "edit.png")


def icon_route():
    img, d, s = canvas()
    # three nodes connected like a small router
    line(d, [(4, 5), (9, 9), (4, 13)], WHITE, 1.7)
    line(d, [(9, 9), (14, 9)], WHITE, 1.7)
    for cx, cy in ((3.4, 4.6), (3.4, 13.4), (14.6, 9)):
        ellipse(d, (cx - 2, cy - 2, cx + 2, cy + 2), fill=WHITE, scale=s)
    save(img, "route.png")


def icon_mic(color=WHITE):
    img, d, s = canvas(color=color)
    rr(d, (6.3 * s, 2.2 * s, 11.7 * s, 10.4 * s), 2.7 * s, fill=color)
    d.arc((4.1 * s, 6.2 * s, 13.9 * s, 13.6 * s), start=0, end=180, fill=color, width=int(1.5 * s))
    line(d, [(9, 13.2), (9, 15.8)], color, 1.5)
    line(d, [(6.1, 15.8), (11.9, 15.8)], color, 1.5)
    save(img, "mic.png")


def icon_speaker(color=WHITE):
    img, d, s = canvas(color=color)
    d.polygon([(2.6 * s, 7 * s), (6 * s, 7 * s), (10.4 * s, 3.3 * s),
               (10.4 * s, 14.7 * s), (6 * s, 11 * s), (2.6 * s, 11 * s)], fill=color)
    for w, r in ((1.05, 4.0), (1.05, 6.0)):
        d.arc(((9.6 - r) * s, (9 - r) * s, (9.6 + r) * s, (9 + r) * s), start=-48, end=48,
              fill=color, width=int(w * s))
    save(img, "speaker.png")


def icon_wheel():
    img, d, s = canvas()
    d.ellipse((2.6 * s, 2.6 * s, 15.4 * s, 15.4 * s), outline=WHITE, width=int(1.4 * s))
    d.ellipse((8.2 * s, 2.6 * s, 9.8 * s, 4.6 * s), fill=WHITE)
    for x1, y1, x2, y2 in ((9, 1.6, 9, 16.4), (1.6, 9, 16.4, 9)):
        pass
    save(img, "wheel.png")


def icon_music():
    img, d, s = canvas()
    rr(d, (11 * s, 2.8 * s, 13.4 * s, 12.4 * s), 1.0 * s, fill=WHITE)
    rr(d, (14.4 * s, 2.2 * s, 16.4 * s, 12.2 * s), 0.6 * s, fill=WHITE)
    d.polygon([(13.2 * s, 2.8 * s), (16.4 * s, 2.2 * s), (16.4 * s, 4.2 * s), (13.2 * s, 4.8 * s)], fill=WHITE)
    ellipse(d, (6.2, 10.0, 12.2, 14.6), fill=WHITE, scale=s)
    save(img, "music.png")


def icon_refresh():
    img, d, s = canvas()
    d.arc((3.4 * s, 3.4 * s, 14.6 * s, 14.6 * s), start=-70, end=230, fill=WHITE, width=int(1.5 * s))
    d.polygon([(12.2 * s, 2.2 * s), (15.6 * s, 5.6 * s), (11.3 * s, 6.7 * s)], fill=WHITE)
    save(img, "refresh.png")


def icon_trash():
    img, d, s = canvas()
    line(d, [(3.6, 5.4), (14.4, 5.4)], WHITE, 1.5)
    line(d, [(7.2, 3.2), (10.8, 3.2)], WHITE, 1.4)
    rr(d, (4.6 * s, 6.2 * s, 13.4 * s, 15.2 * s), 1.6 * s, fill=WHITE)
    for x in (7.2, 10.8):
        d.line([(x * s, 8.4 * s), (x * s, 13.0 * s)], fill=(35, 38, 50, 255), width=int(1.1 * s))
    save(img, "trash.png")


def icon_close():
    img, d, s = canvas()
    line(d, [(5, 5), (13, 13)], WHITE, 1.7)
    line(d, [(13, 5), (5, 13)], WHITE, 1.7)
    save(img, "close.png")


def icon_chevron():
    img, d, s = canvas()
    line(d, [(5.5, 7), (9, 10.6), (12.5, 7)], WHITE, 1.7)
    save(img, "chevron.png")


def icon_check():
    img, d, s = canvas()
    line(d, [(4.2, 9.2), (7.6, 12.6), (13.8, 5.6)], WHITE, 1.8)
    save(img, "check.png")


def icon_install():
    img, d, s = canvas()
    line(d, [(9, 2.4), (9, 11.2)], WHITE, 1.7)
    line(d, [(5.6, 7.8), (9, 11.2), (12.4, 7.8)], WHITE, 1.7)
    line(d, [(3.4, 13.2), (3.4, 15.4), (14.6, 15.4), (14.6, 13.2)], WHITE, 1.5)
    save(img, "install.png")


def icon_keyboard():
    img, d, s = canvas()
    rr(d, (2 * s, 4.6 * s, 16 * s, 13.4 * s), 1.8 * s, outline=WHITE, width=int(1.4 * s))
    for x in (4.4, 7.0, 9.6, 12.2, 14.8):
        d.ellipse(((x - 0.55) * s, 7.4 * s, (x + 0.55) * s, 8.6 * s), fill=WHITE)
    line(d, [(5.2, 10.9), (12.8, 10.9)], WHITE, 1.3)
    save(img, "keyboard.png")


def icon_play():
    img, d, s = canvas()
    d.polygon([(6.2 * s, 3.8 * s), (14.2 * s, 9 * s), (6.2 * s, 14.2 * s)], fill=WHITE)
    save(img, "play.png")


def icon_shirt():
    img, d, s = canvas()
    d.polygon([
        (6.2 * s, 3.6 * s), (10.2 * s, 4.6 * s), (11.7 * s, 6.2 * s),
        (14.8 * s, 5.0 * s), (17.8 * s, 8.2 * s), (15.2 * s, 10.8 * s),
        (13.2 * s, 9.4 * s), (13.2 * s, 15.4 * s), (4.8 * s, 15.4 * s),
        (4.8 * s, 9.4 * s), (2.8 * s, 10.8 * s), (0.2 * s, 8.2 * s),
        (3.2 * s, 5.0 * s), (6.3 * s, 6.2 * s)
    ], fill=WHITE)
    save(img, "shirt.png")


def icon_dot():
    img, d, s = canvas()
    ellipse(d, (5.2, 5.2, 12.8, 12.8), fill=WHITE, scale=s)
    save(img, "dot.png")


def make_icon_set():
    icon_plus(); icon_minus(); icon_folder(); icon_stop(); icon_edit(); icon_route()
    icon_mic(); icon_speaker(); icon_wheel(); icon_music(); icon_refresh(); icon_trash()
    icon_close(); icon_chevron(); icon_check(); icon_install(); icon_keyboard(); icon_play(); icon_dot()
    icon_shirt()


def make_app_icon():
    """Original pale-yellow rounded-square icon: arc eyes + toothy U-shaped grin.

    The eye/mouth proportions take inspiration from the reference smiley, but the
    tile, arc eyes and toothy mouth are all drawn from scratch.
    """
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = Image.new("RGBA", (size, size))
    gp = grad.load()
    c1, c2 = (255, 238, 128), (255, 180, 46)
    for y in range(size):
        for x in range(size):
            v = (x + y) / (2.0 * (size - 1))
            gp[x, y] = (int(c1[0] + (c2[0] - c1[0]) * v),
                        int(c1[1] + (c2[1] - c1[1]) * v),
                        int(c1[2] + (c2[2] - c1[2]) * v), 255)
    # keep the original rounded-square app tile (not a round yellow-bean face)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((8, 8, size - 8, size - 8), radius=60, fill=255)
    img.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(img)

    dark = (62, 44, 34, 255)

    def _stroke_arc(p0, ctrl, p1, color, width, n=40):
        pts = []
        for i in range(n + 1):
            tt = i / float(n)
            x = (1 - tt) ** 2 * p0[0] + 2 * (1 - tt) * tt * ctrl[0] + tt ** 2 * p1[0]
            y = (1 - tt) ** 2 * p0[1] + 2 * (1 - tt) * tt * ctrl[1] + tt ** 2 * p1[1]
            pts.append((x, y))
        d.line(pts, fill=color, width=width, joint="curve")
        rr = width / 2.0
        for pt in (pts[0], pts[-1]):
            d.ellipse((pt[0] - rr, pt[1] - rr, pt[0] + rr, pt[1] + rr), fill=color)

    # rounded equal-width arcs for the squinting eyes (no tapered ends)
    _stroke_arc((26, 108), (70, 58), (114, 108), dark, 20)
    _stroke_arc((142, 108), (186, 58), (230, 108), dark, 20)

    # wide toothy grin as an equal-thickness curved band:
    # upper and lower edges follow the same smile curve, with round end caps.
    mxL, mxR = 32.0, 224.0
    cy0, cy_ctrl, half_h = 180.0, 228.0, 17.0
    xA, xB = mxL + half_h, mxR - half_h

    def _center_y(x):
        tt = (x - mxL) / (mxR - mxL)
        return (1 - tt) ** 2 * cy0 + 2 * (1 - tt) * tt * cy_ctrl + tt ** 2 * cy0

    steps = 44
    upper = [(xA + (xB - xA) * i / float(steps),
              _center_y(xA + (xB - xA) * i / float(steps)) - half_h) for i in range(steps + 1)]
    lower = [(xA + (xB - xA) * i / float(steps),
              _center_y(xA + (xB - xA) * i / float(steps)) + half_h) for i in range(steps + 1)]
    cyR = _center_y(xB)
    cyL = _center_y(xA)
    right_cap = [(xB + half_h * math.cos(math.radians(a)), cyR + half_h * math.sin(math.radians(a)))
                 for a in range(-90, 91, 10)]
    left_cap = [(xA + half_h * math.cos(math.radians(a)), cyL + half_h * math.sin(math.radians(a)))
                for a in range(90, 271, 10)]
    mouth = upper + right_cap[1:] + list(reversed(lower)) + left_cap[1:]
    d.polygon(mouth, fill=(255, 253, 247, 255))
    d.line(mouth + [mouth[0]], fill=dark, width=5, joint="curve")
    # vertical tooth separators: 6 teeth, constant mouth thickness
    for gx in (68, 97, 128, 159, 188):
        yc = _center_y(gx)
        d.rounded_rectangle((gx - 2, yc - half_h + 4, gx + 2, yc + half_h - 4),
                            radius=2, fill=dark)

    img.save(os.path.join(ASSETS, "app_256.png"))
    img.save(os.path.join(ASSETS, "app.ico"),
             sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
             bitmap_format="bmp")   # 小尺寸用 BMP（兼容资源管理器/搜索/快捷方式）
    img.resize((64, 64), Image.LANCZOS).save(os.path.join(ICONS, "app_64.png"))
    img.resize((36, 36), Image.LANCZOS).save(os.path.join(ICONS, "app_36.png"))
    print("app icon written")


if __name__ == "__main__":
    make_icon_set()
    make_app_icon()
    print("assets:", ASSETS)
