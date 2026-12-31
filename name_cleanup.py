# -*- coding: utf-8 -*-
"""Helpers for tidying sound names: repeated prefixes and duplicate names.

Pure functions (no Tk / no file IO) so they are easy to test.
"""
import os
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


def file_stem(file_rel):
    """Audio file name without extension and without a trailing video-site id."""
    base = os.path.basename(str(file_rel or ""))
    stem = os.path.splitext(base)[0]
    stem = re.sub(r"_\d{6,}$", "", stem)
    return stem.strip()


def expected_titles_from_files(sounds, limit=80):
    """Rebuild full titles from audio file names, removing shared prefixes.

    Returns {sound_id: full_title}.  Names that were shortened at import time
    (the old 30-character limit) can be recovered from the untouched file.
    """
    rows = []
    stems = {}
    for s in sounds or []:
        sid = s.get("id")
        if not sid:
            continue
        stem = file_stem(s.get("file", ""))
        if not stem:
            continue
        stems[sid] = stem
        rows.append({"id": sid, "name": stem})
    groups = detect_prefix_groups(rows)
    prefix_of = {}
    for g in groups:
        for sid in g["ids"]:
            prefix_of[sid] = g["prefix"]
    out = {}
    for sid, stem in stems.items():
        pre = prefix_of.get(sid)
        title = remaining_name(stem, pre) if pre else stem
        title = title.strip()
        if title:
            out[sid] = title[:int(limit)]
    return out


def detect_truncated_names(sounds, limit=80):
    """Return {sid: full_title} for names that look cut off compared to the file."""
    expected = expected_titles_from_files(sounds, limit)
    changes = {}
    for s in sounds or []:
        sid = s.get("id")
        cur = str(s.get("name", "")).strip()
        if not sid or sid not in expected:
            continue
        exp = expected[sid]
        if is_truncated_name(cur, exp):
            changes[sid] = exp
    return changes


def is_truncated_name(cur, exp):
    """True when ``cur`` looks like a cut-off prefix of the full ``exp`` title.

    A name that only differs by a duplicate-file suffix like ``_2`` does not
    count as truncated.
    """
    cur = str(cur or "").strip()
    exp = str(exp or "").strip()
    if not cur or not exp or len(exp) <= len(cur) or not exp.startswith(cur):
        return False
    if re.fullmatch(re.escape(cur) + r"_\d+", exp):
        return False
    return True


_PART_LEAD = re.compile(r"^\s*[Pp]\s*\d+\b\s*(?:\d+\s*[.、:：]\s*)?")
_NUM_LEAD = re.compile(r"^\s*\d+\s*[.、:：]\s*")
_QUALITY_TAG = re.compile(
    r"[【\[][^】\]]*(?:4K|8K|1080P|720P|HDR|HD|60FPS|高清|超清|修复|"
    r"Hi-?Res|无损|收藏级画质|画质)[^】\]]*[】\]]", re.I)
_TRAIL_ID = re.compile(r"_\d{1,}$")
_TRAIL_NOISE = re.compile(
    r"\s*(?:[-–—|·]\s*)?(?:官方)?(?:高清)?(?:完整版MV|官方MV|高清MV|"
    r"完整版|高清版|官方版|HD版|MV|mv)\s*$")
_TRAIL_BRACKET_NOISE = re.compile(
    r"\s*[【\[]\s*(?:官方MV|高清MV|完整版MV|MV|完整版|高清|官方版)\s*[】\]]\s*$", re.I)


def simplify_song_name(name, limit=80):
    """Strip part numbers, quality tags, MV and trailing ids.

    Only structural noise is removed; the remaining "title - artist" part is
    left in its original order.  Names without such noise are returned as-is.
    """
    nm = str(name or "").strip()
    if not nm:
        return ""
    nm = _TRAIL_ID.sub("", nm).strip()
    for _ in range(5):
        before = nm
        nm = _PART_LEAD.sub("", nm)
        nm = _QUALITY_TAG.sub("", nm)
        nm = _NUM_LEAD.sub("", nm)
        nm = nm.strip(" \t-–—_·,:：|/")
        if nm == before:
            break
    for _ in range(4):
        before = nm
        nm = _TRAIL_BRACKET_NOISE.sub("", nm)
        nm = _TRAIL_NOISE.sub("", nm).strip()
        nm = nm.strip(" \t-–—_·,:：|/")
        if nm == before:
            break
    # keep the usual "artist - title" spacing when a spaced dash is used
    nm = re.sub(r"\s+[-–—]\s*", " - ", nm)
    return nm[:int(limit)].strip()


def detect_simplifiable_names(sounds, limit=80):
    """Return {sid: simplified_name} for sounds whose display name can be tidied."""
    changes = {}
    for s in sounds or []:
        sid = s.get("id")
        cur = str(s.get("name", "")).strip()
        if not sid or not cur:
            continue
        new = simplify_song_name(cur, limit)
        if new and new != cur:
            changes[sid] = new
    return changes
