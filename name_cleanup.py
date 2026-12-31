# -*- coding: utf-8 -*-
"""Helpers for tidying sound names: repeated prefixes and duplicate names.

Pure functions (no Tk / no file IO) so they are easy to test.
"""
import re

_TRAILING_SEP = " \t-–—_·.:：|/\\,"


def _clean_prefix(lcp):
    """Turn a common prefix into a useful "remove me" prefix.

    Examples:
      "【合集】BGM P2"  -> "【合集】BGM"   (drop the part number token)
      "【歌单】…「分P」P" -> "【歌单】…「分P」" (drop a trailing part letter)
    """
    p = str(lcp or "").rstrip()
    if not p:
        return ""
    p2 = re.sub(r"\s*[A-Za-z]*\d+$", "", p)
    if p2 == p:
        m = re.search(r"[A-Za-z]+$", p)
        if m and m.start() > 0 and not p[m.start() - 1].isalnum():
            p2 = p[:m.start()]
    return p2.rstrip(_TRAILING_SEP)


def detect_prefix_groups(sounds, min_prefix=4):
    """Return sibling name groups that share a repeated leading prefix.

    Each group is {"prefix": str, "ids": [sound_id, ...], "count": int}.
    The longest useful shared prefixes are chosen first, so a group is not
    listed twice under shorter prefixes.
    """
    names = [(str(s.get("id", "")), str(s.get("name", ""))) for s in (sounds or [])
             if s.get("id")]
    candidates = set()
    n = len(names)
    for i in range(n):
        a = names[i][1]
        if not a:
            continue
        for j in range(i + 1, n):
            b = names[j][1]
            if not b or a == b or a[0] != b[0]:
                continue
            limit = min(len(a), len(b))
            k = 0
            while k < limit and a[k] == b[k]:
                k += 1
            if k < int(min_prefix):
                continue
            p = _clean_prefix(a[:k])
            if len(p) >= int(min_prefix):
                candidates.add(p)
    groups = []
    assigned = set()
    for p in sorted(candidates, key=len, reverse=True):
        ids = [sid for sid, nm in names if nm.startswith(p) and sid not in assigned]
        if len(ids) < 2:
            continue
        assigned.update(ids)
        groups.append({"prefix": p, "ids": ids, "count": len(ids)})
    groups.sort(key=lambda g: (-g["count"], g["prefix"]))
    return groups


def detect_duplicate_names(sounds):
    """Return groups of sounds with exactly the same display name."""
    by = {}
    for s in (sounds or []):
        sid = s.get("id")
        nm = str(s.get("name", "")).strip()
        if not sid or not nm:
            continue
        by.setdefault(nm, []).append(sid)
    out = [{"name": nm, "ids": ids, "count": len(ids)}
           for nm, ids in by.items() if len(ids) >= 2]
    out.sort(key=lambda g: (-g["count"], g["name"]))
    return out


def remaining_name(name, prefix):
    """Remove ``prefix`` from ``name`` and tidy the leading separator."""
    nm = str(name or "")
    p = str(prefix or "")
    rest = nm[len(p):] if p and nm.startswith(p) else nm
    return rest.lstrip(" \t-–—_·.:：|/\\").strip()
