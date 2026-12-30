# -*- coding: utf-8 -*-
"""Hotkey parsing/formatting helpers shared by the soundboard and library."""
from app_constants import RAW_MOUSE_TOKENS

MOD_ORDER = ("ctrl", "shift", "alt")
MOD_VK = {
    "ctrl": (0x11, 0xA2, 0xA3),
    "shift": (0x10, 0xA0, 0xA1),
    "alt": (0x12, 0xA4, 0xA5),
}
KEY_VK = {}
for _c in "abcdefghijklmnopqrstuvwxyz":
    KEY_VK[_c] = ord(_c.upper())
for _c in "0123456789":
    KEY_VK[_c] = ord(_c)
for _i in range(1, 13):
    KEY_VK["f%d" % _i] = 0x6F + _i
KEY_VK.update({
    "space": 0x20, "tab": 0x09, "insert": 0x2D, "delete": 0x2E,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "pause": 0x13,
    "num0": 0x60, "num1": 0x61, "num2": 0x62, "num3": 0x63, "num4": 0x64,
    "num5": 0x65, "num6": 0x66, "num7": 0x67, "num8": 0x68, "num9": 0x69,
    "num*": 0x6A, "num+": 0x6B, "num-": 0x6D, "num.": 0x6E, "num/": 0x6F,
})
_MOD_KEYSYM = {
    "Control_L": "ctrl", "Control_R": "ctrl", "Shift_L": "shift", "Shift_R": "shift",
    "Alt_L": "alt", "Alt_R": "alt",
}
_SPECIAL_KEYSYM = {
    "space": "space", "Tab": "tab", "Insert": "insert", "Delete": "delete",
    "Home": "home", "End": "end", "Prior": "pageup", "Next": "pagedown",
    "Up": "up", "Down": "down", "Left": "left", "Right": "right", "Pause": "pause",
}
_KP_SYMS = {
    "KP_0": "num0", "KP_1": "num1", "KP_2": "num2", "KP_3": "num3", "KP_4": "num4",
    "KP_5": "num5", "KP_6": "num6", "KP_7": "num7", "KP_8": "num8", "KP_9": "num9",
    "KP_Insert": "num0", "KP_End": "num1", "KP_Down": "num2", "KP_Next": "num3",
    "KP_Left": "num4", "KP_Begin": "num5", "KP_Right": "num6", "KP_Home": "num7",
    "KP_Up": "num8", "KP_Prior": "num9", "KP_Delete": "num.", "KP_Add": "num+",
    "KP_Subtract": "num-", "KP_Multiply": "num*", "KP_Divide": "num/",
}


def normalize_hotkey(parts):
    """['ctrl','alt','1'] 或 'ctrl+alt+1' -> 规范字符串，失败返回 ''。"""
    if isinstance(parts, str):
        parts = parts.split("+")
    mods = []
    key = None
    for raw in parts:
        p = (raw or "").strip().lower()
        if not p:
            continue
        if p in MOD_ORDER:
            if p not in mods:
                mods.append(p)
        else:
            if key is not None:
                return ""
            key = p
    if not key or (key not in KEY_VK and key not in RAW_MOUSE_TOKENS):
        return ""
    mods.sort(key=lambda m: MOD_ORDER.index(m))
    return "+".join(mods + [key])


def parse_hotkey(combo):
    """返回 (mods_tuple, code) 或 None。code：键盘为 VK 整数，鼠标/滚轮为字符串 token。"""
    norm = normalize_hotkey(combo or "")
    if not norm:
        return None
    parts = norm.split("+")
    key = parts[-1]
    if key in RAW_MOUSE_TOKENS:
        return tuple(parts[:-1]), key
    return tuple(parts[:-1]), KEY_VK[key]


def pretty_hotkey(combo):
    norm = normalize_hotkey(combo or "")
    if not norm:
        return "未设键"
    out = []
    for p in norm.split("+"):
        if p in MOD_ORDER:
            out.append({"ctrl": "Ctrl", "shift": "Shift", "alt": "Alt"}[p])
        else:
            up = p.upper()
            if p in ("mouse3", "mouse4", "mouse5"):
                out.append({"mouse3": "Mouse3", "mouse4": "Mouse4", "mouse5": "Mouse5"}[p])
            elif p in ("wheelup", "wheeldown", "wheelleft", "wheelright"):
                out.append({"wheelup": "滚轮上", "wheeldown": "滚轮下",
                            "wheelleft": "滚轮左", "wheelright": "滚轮右"}[p])
            elif up.startswith("NUM"):
                out.append("Num " + p[3:])
            elif up.startswith("F") and up[1:].isdigit():
                out.append(up)
            elif len(p) == 1:
                out.append(up)
            else:
                out.append(p.capitalize())
    return "+".join(out)


def keysym_to_key(ks):
    if ks in _SPECIAL_KEYSYM:
        return _SPECIAL_KEYSYM[ks]
    if ks in _KP_SYMS:
        return _KP_SYMS[ks]
    if len(ks) == 1 and ks.lower() in KEY_VK:
        return ks.lower()
    if ks in ("Escape",):
        return None
    if ks.startswith("F") and ks[1:].isdigit() and 1 <= int(ks[1:]) <= 12:
        return ks.lower()
    return None
