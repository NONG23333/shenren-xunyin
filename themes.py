# -*- coding: utf-8 -*-
"""Color themes for 神人讯音. Each theme provides the same set of keys."""

THEMES = {
    "midnight": {
        "name": "午夜紫",
        "bg": "#0B0D12", "card": "#141821", "card2": "#1D2330", "line": "#2A3242",
        "on": "#8B7CFF", "on_dim": "#2E2858", "on_hover": "#A596FF",
        "hover": "#283044", "off": "#222938", "off_tx": "#8C95AB",
        "on_tx": "#FFFFFF", "text": "#F3F5FC", "muted": "#8C95AB", "sub": "#B1B8CA",
        "ok": "#3DDC97", "warn": "#FFC857", "err": "#FF6B7A",
        "danger_bg": "#3A2028", "danger_fg": "#FF9AA5", "danger_hover": "#4A2A34",
        "play_bg": "#2A2350", "accent_soft": "#B9AEFF",
    },
    "ocean": {
        "name": "海盐蓝",
        "bg": "#07141C", "card": "#0D202B", "card2": "#14303E", "line": "#24475A",
        "on": "#2F9FD8", "on_dim": "#123C53", "on_hover": "#4CB4E8",
        "hover": "#1B3B4B", "off": "#172B37", "off_tx": "#86A9BD",
        "on_tx": "#FFFFFF", "text": "#EAF6FC", "muted": "#86A9BD", "sub": "#A9C6D6",
        "ok": "#3DD6A3", "warn": "#F6C453", "err": "#FF7373",
        "danger_bg": "#3A1F26", "danger_fg": "#FF9AA5", "danger_hover": "#4B2A32",
        "play_bg": "#123B4F", "accent_soft": "#8ED8F8",
    },
    "forest": {
        "name": "森夜绿",
        "bg": "#0B1411", "card": "#12201B", "card2": "#19302A", "line": "#28463D",
        "on": "#36C98F", "on_dim": "#124A37", "on_hover": "#5EDDA9",
        "hover": "#223C34", "off": "#1C2B26", "off_tx": "#8CA79D",
        "on_tx": "#FFFFFF", "text": "#EFF8F4", "muted": "#8CA79D", "sub": "#B2C9C0",
        "ok": "#5BE0A8", "warn": "#E9C46A", "err": "#F07C7C",
        "danger_bg": "#3A2024", "danger_fg": "#FF9AA5", "danger_hover": "#4C2B30",
        "play_bg": "#1E3D34", "accent_soft": "#9BE7C4",
    },
    "sakura": {
        "name": "樱雾粉",
        "bg": "#161018", "card": "#211823", "card2": "#2E2233", "line": "#46324C",
        "on": "#FF6FB5", "on_dim": "#5A2544", "on_hover": "#FF8FC6",
        "hover": "#3A2A42", "off": "#2A1F2E", "off_tx": "#B28FA7",
        "on_tx": "#FFFFFF", "text": "#FDF2FA", "muted": "#B28FA7", "sub": "#D3B6C8",
        "ok": "#5FE0B0", "warn": "#FFD166", "err": "#FF7C92",
        "danger_bg": "#3E1F2A", "danger_fg": "#FFA0B3", "danger_hover": "#502733",
        "play_bg": "#4A2340", "accent_soft": "#FFB3D9",
    },
}

ORDER = ["midnight", "ocean", "forest", "sakura"]


def get(name):
    return THEMES.get(name, THEMES["midnight"])


def names():
    return [(k, THEMES[k]["name"]) for k in ORDER]
