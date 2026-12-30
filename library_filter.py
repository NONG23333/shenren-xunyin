# -*- coding: utf-8 -*-
"""Pure filtering for the sound library (search + favorites/recent views)."""
import os

from hotkey_utils import pretty_hotkey


def _fields(sound):
    hotkey = str(sound.get("hotkey") or "")
    return [
        str(sound.get("name") or ""),
        str(sound.get("note") or ""),
        hotkey,
        pretty_hotkey(hotkey) if hotkey else "",
        "收藏" if sound.get("favorite") else "",
        os.path.basename(str(sound.get("file") or "")),
    ]


def matches_query(sound, query):
    q = str(query or "").strip().lower()
    if not q:
        return True
    hay = " ".join(_fields(sound)).lower()
    return all(token in hay for token in q.split())


def filter_sounds(sounds, query="", mode="all", recent_ids=None):
    """Return a filtered list; mode is all / favorite / recent."""
    sounds = list(sounds or [])
    mode = mode if mode in ("all", "favorite", "recent") else "all"
    if mode == "recent":
        by_id = {s.get("id"): s for s in sounds}
        ordered = []
        seen = set()
        for sid in (recent_ids or []):
            s = by_id.get(sid)
            if s is not None and sid not in seen:
                ordered.append(s)
                seen.add(sid)
        sounds = ordered
    elif mode == "favorite":
        sounds = [s for s in sounds if s.get("favorite")]
    q = str(query or "").strip()
    if q:
        sounds = [s for s in sounds if matches_query(s, q)]
    return sounds
