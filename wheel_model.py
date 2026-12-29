# -*- coding: utf-8 -*-
"""Data model for wheel presets (pure functions, no Tk/audio dependencies)."""
import re
import uuid

WHEEL_MIN_SECTORS = 4
WHEEL_MAX_SECTORS = 9
WHEEL_MIN_SIZE = 360
WHEEL_MAX_SIZE = 1200
WHEEL_MAX_RINGS = 2          # 每个扇区最多环切两次 -> 最多 3 个同心格
WHEEL_MAX_CELLS = WHEEL_MAX_SECTORS * (WHEEL_MAX_RINGS + 1)   # 27
DEFAULT_WHEEL_NAME = "默认转盘"
DEFAULT_STYLE = {
    "size": 520,
    "opacity": 0.95,
    "base_color": "#1f1f2b",
    "highlight_color": "#7b61ff",
    "text_color": "#eef0f6",
}
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _clamp(val, lo, hi, default):
    try:
        return max(lo, min(hi, int(round(float(val)))))
    except Exception:
        return default


def _color(val, default):
    if isinstance(val, str) and _COLOR_RE.match(val.strip()):
        return val.strip().lower()
    return default


def new_preset(name=DEFAULT_WHEEL_NAME, preset_id=None, sectors=8):
    sectors = _clamp(sectors, WHEEL_MIN_SECTORS, WHEEL_MAX_SECTORS, 8)
    return {
        "id": str(preset_id or uuid.uuid4().hex[:8]),
        "name": (str(name or DEFAULT_WHEEL_NAME)[:24] or DEFAULT_WHEEL_NAME),
        "mode": "auto",
        "enabled": True,
        "sectors": sectors,
        "items": [""] * sectors,
        "rings": [0] * sectors,          # 每个扇区的环切次数（0..2）
        "extras": [[] for _ in range(sectors)],  # 每个扇区的额外音频（band 1 / 2）
        "size": int(DEFAULT_STYLE["size"]),
        "opacity": float(DEFAULT_STYLE["opacity"]),
        "base_color": DEFAULT_STYLE["base_color"],
        "highlight_color": DEFAULT_STYLE["highlight_color"],
        "text_color": DEFAULT_STYLE["text_color"],
    }


def default_preset(name=DEFAULT_WHEEL_NAME):
    return new_preset(name)


def normalize_preset(raw, sound_ids, fallback_name="转盘"):
    if not isinstance(raw, dict):
        return None
    pid = str(raw.get("id") or uuid.uuid4().hex[:8])
    name = str(raw.get("name") or fallback_name)[:24] or fallback_name
    sectors = _clamp(raw.get("sectors", 8), WHEEL_MIN_SECTORS, WHEEL_MAX_SECTORS, 8)
    mode = raw.get("mode") if raw.get("mode") in ("auto", "manual") else "auto"
    raw_items = raw.get("items")
    raw_items = list(raw_items) if isinstance(raw_items, list) else []
    items = []
    for i in range(sectors):
        sid = str(raw_items[i]) if i < len(raw_items) and raw_items[i] else ""
        items.append(sid if sid in sound_ids else "")
    raw_rings = raw.get("rings")
    raw_rings = list(raw_rings) if isinstance(raw_rings, list) else []
    raw_extras = raw.get("extras")
    raw_extras = list(raw_extras) if isinstance(raw_extras, list) else []
    rings, extras = [], []
    for i in range(sectors):
        try:
            ring = int(raw_rings[i]) if i < len(raw_rings) else 0
        except Exception:
            ring = 0
        ring = max(0, min(WHEEL_MAX_RINGS, ring))
        rings.append(ring)
        row_raw = raw_extras[i] if i < len(raw_extras) and isinstance(raw_extras[i], list) else []
        row = []
        for b in range(ring):
            sid = str(row_raw[b]) if b < len(row_raw) and row_raw[b] else ""
            row.append(sid if sid in sound_ids else "")
        extras.append(row)
    return {
        "id": pid,
        "name": name,
        "mode": mode,
        "enabled": bool(raw.get("enabled", True)),
        "sectors": sectors,
        "items": items,
        "rings": rings,
        "extras": extras,
        "size": _clamp(raw.get("size", DEFAULT_STYLE["size"]),
                       WHEEL_MIN_SIZE, WHEEL_MAX_SIZE, DEFAULT_STYLE["size"]),
        "opacity": max(0.30, min(1.0, float(raw.get("opacity", DEFAULT_STYLE["opacity"])))),
        "base_color": _color(raw.get("base_color"), DEFAULT_STYLE["base_color"]),
        "highlight_color": _color(raw.get("highlight_color"), DEFAULT_STYLE["highlight_color"]),
        "text_color": _color(raw.get("text_color"), DEFAULT_STYLE["text_color"]),
    }


def normalize_presets(raw, sound_ids):
    out, seen = [], set()
    if isinstance(raw, list):
        for i, r in enumerate(raw):
            p = normalize_preset(r, sound_ids, "转盘 %d" % (i + 1))
            if p and p["id"] not in seen:
                seen.add(p["id"])
                out.append(p)
    return out


def cleanup_sound_refs(presets, sound_ids):
    ids = set(sound_ids)
    for p in presets:
        p["items"] = [sid if sid in ids else "" for sid in p.get("items", [])]
        rings = p.get("rings") or []
        extras = p.get("extras") or []
        cleaned = []
        for i, row in enumerate(extras):
            n = rings[i] if i < len(rings) else 0
            row = list(row) if isinstance(row, list) else []
            cleaned.append([(str(row[b]) if b < len(row) and row[b] in ids else "")
                            for b in range(n)])
        p["extras"] = cleaned
    return presets


def active_preset(presets, active_id):
    if not presets:
        return None
    for p in presets:
        if p.get("id") == active_id:
            return p
    return presets[0]


def auto_items(sounds, sectors):
    sectors = _clamp(sectors, WHEEL_MIN_SECTORS, WHEEL_MAX_SECTORS, 8)
    ids = [str(s.get("id")) for s in sounds if s.get("id")][:sectors]
    return ids + [""] * (sectors - len(ids))


# ────────────────────────── ring-cut (环切) helpers ──────────────────────────
def preset_rings(preset, sectors=None):
    """Return a per-sector ring-cut list clamped to 0..2 (always fixed length)."""
    sectors = int((preset or {}).get("sectors", sectors or 8)) if sectors is None else sectors
    sectors = _clamp(sectors, WHEEL_MIN_SECTORS, WHEEL_MAX_SECTORS, 8)
    raw = (preset or {}).get("rings")
    raw = list(raw) if isinstance(raw, list) else []
    out = []
    for i in range(sectors):
        try:
            v = int(raw[i]) if i < len(raw) else 0
        except Exception:
            v = 0
        out.append(max(0, min(WHEEL_MAX_RINGS, v)))
    return out


def ensure_ring_fields(preset):
    """Make sure rings/extras exist and match sectors/rings lengths (in place)."""
    sectors = _clamp((preset or {}).get("sectors", 8), WHEEL_MIN_SECTORS, WHEEL_MAX_SECTORS, 8)
    rings = preset_rings(preset, sectors)
    extras_raw = preset.get("extras")
    extras_raw = list(extras_raw) if isinstance(extras_raw, list) else []
    extras = []
    for i in range(sectors):
        row = extras_raw[i] if i < len(extras_raw) and isinstance(extras_raw[i], list) else []
        row = [str(sid) if sid else "" for sid in row]
        row = (row + [""] * rings[i])[:rings[i]]
        extras.append(row)
    items = list(preset.get("items") or [])
    preset["items"] = [str(sid) if sid else "" for sid in (items + [""] * sectors)[:sectors]]
    preset["sectors"] = sectors
    preset["rings"] = rings
    preset["extras"] = extras
    return preset


def cell_geometry(preset):
    """Flat list of (sector, band, bands) for every cell, sector-major."""
    preset = ensure_ring_fields(preset or {})
    out = []
    for i, ring in enumerate(preset["rings"]):
        bands = 1 + int(ring)
        for b in range(bands):
            out.append((i, b, bands))
    return out


def cell_sids(preset):
    """Flat list of sound ids, one per cell (sector-major, inner band first)."""
    preset = ensure_ring_fields(preset or {})
    out = []
    for i, ring in enumerate(preset["rings"]):
        out.append(preset["items"][i])
        extras = preset["extras"][i]
        for b in range(ring):
            out.append(extras[b] if b < len(extras) else "")
    return out


def get_cell(preset, cell_index):
    """Return (sector, band, sid) for a flat cell index, or None."""
    if cell_index is None or cell_index < 0:
        return None
    geom = cell_geometry(preset)
    if cell_index >= len(geom):
        return None
    sector, band, _bands = geom[cell_index]
    if band == 0:
        sid = preset["items"][sector]
    else:
        extras = preset["extras"][sector]
        sid = extras[band - 1] if band - 1 < len(extras) else ""
    return sector, band, sid


def set_cell(preset, cell_index, sid):
    preset = ensure_ring_fields(preset)
    geom = cell_geometry(preset)
    if cell_index is None or cell_index < 0 or cell_index >= len(geom):
        return False
    sector, band, _ = geom[cell_index]
    if band == 0:
        preset["items"][sector] = sid or ""
    else:
        preset["extras"][sector][band - 1] = sid or ""
    return True


def find_cell(preset, sector, band):
    """Flat cell index for a (sector, band) pair, or None."""
    for idx, (s, b, _bands) in enumerate(cell_geometry(preset)):
        if s == sector and b == band:
            return idx
    return None


def total_cells(preset):
    return len(cell_geometry(preset))


def _media_items(media):
    return [{"kind": "media", "exe": m.get("exe"), "label": m.get("name") or m.get("exe") or "媒体"}
            for m in (media or [])]


def build_pages(preset, sounds, media, none_label="没有可发送的声音"):
    """Build wheel pages from a preset. Returns [[slice, ...], ...].

    Slice kinds: clip / media / more / empty / none.
    Manual mode preserves slot positions (empty slots stay as empty).
    Ring-cut sectors (rings 0..2) yield 1..3 concentric cells per sector;
    a wheel therefore holds at most 9 x 3 = 27 clips.
    Non-soundboard audio sources (apps / browser / physical mic) are shown in
    the separate source dock above the wheel and are NOT added here; the
    ``media`` argument is accepted for backwards compatibility only.
    """
    preset = preset or {}
    sectors = _clamp(preset.get("sectors", 8), WHEEL_MIN_SECTORS, WHEEL_MAX_SECTORS, 8)
    mode = (preset or {}).get("mode") if (preset or {}).get("mode") in ("auto", "manual") else "auto"
    by_id = {str(s.get("id")): s for s in (sounds or []) if s.get("id")}

    def clip_item(sid):
        snd = by_id.get(sid) or {}
        # 备注优先于语音包名显示在转盘上
        return {"kind": "clip", "sid": sid,
                "label": (snd.get("note") or snd.get("name") or "语音")}

    rings = preset_rings(preset, sectors)
    use_rings = (mode == "manual") or any(rings)
    if use_rings:
        if mode == "manual":
            preset = ensure_ring_fields(preset)
        geom = cell_geometry(preset)
        cap = len(geom)

        def decorate(item, idx):
            if idx < cap:
                s, b, bands = geom[idx]
                item = dict(item)
                item.update({"sector": s, "band": b, "bands": bands})
            return item

        if mode == "manual":
            cells = []
            for idx in range(cap):
                s, b, _bands = geom[idx]
                if b == 0:
                    sid = preset["items"][s]
                else:
                    row = preset["extras"][s]
                    sid = row[b - 1] if b - 1 < len(row) else ""
                cells.append(clip_item(sid) if (sid and sid in by_id)
                             else {"kind": "empty", "label": "空位"})
            src = cells
            if not any(it.get("kind") in ("clip", "media") for it in src):
                return [[{"kind": "none", "label": none_label}]]
        else:
            src = [clip_item(str(s.get("id"))) for s in (sounds or []) if s.get("id")]
            if not src:
                return [[{"kind": "none", "label": none_label}]]

        if len(src) <= cap:
            page = src + [{"kind": "empty", "label": "空位"}] * (cap - len(src))
            return [[decorate(it, i) for i, it in enumerate(page)]]
        pages, i = [], 0
        chunk_size = max(1, cap - 1)
        while i < len(src):
            chunk = src[i:i + chunk_size]
            i += chunk_size
            page = chunk + [{"kind": "empty", "label": "空位"}] * (chunk_size - len(chunk))
            page = page + [{"kind": "more", "label": "下一页 ▸"}]
            pages.append([decorate(it, k) for k, it in enumerate(page)])
        return pages

    # ---- legacy auto layout (no ring cuts): one slot per available sound ----
    items = [clip_item(str(s.get("id"))) for s in (sounds or []) if s.get("id")]
    if not items:
        return [[{"kind": "none", "label": none_label}]]
    if len(items) <= sectors:
        return [items]
    pages, i = [], 0
    chunk_size = sectors - 1
    while i < len(items):
        chunk = items[i:i + chunk_size]
        i += chunk_size
        pages.append(chunk + [{"kind": "more", "label": "下一页 ▸"}])
    return pages


def blend_color(c1, c2, t):
    """Blend two #rrggbb colors; t=0 -> c1, t=1 -> c2."""
    def parse(c):
        c = c.lstrip("#")
        return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    r1, g1, b1 = parse(c1)
    r2, g2, b2 = parse(c2)
    t = max(0.0, min(1.0, float(t)))
    return "#%02x%02x%02x" % (int(round(r1 + (r2 - r1) * t)),
                               int(round(g1 + (g2 - g1) * t)),
                               int(round(b1 + (b2 - b1) * t)))


def build_preset_pages(presets, sectors, none_label="没有启用的转盘"):
    """Pages for the wheel-switcher picker: one sector per enabled preset."""
    sectors = _clamp(sectors, WHEEL_MIN_SECTORS, WHEEL_MAX_SECTORS, 8)
    items = [{"kind": "preset", "pid": p.get("id"), "label": p.get("name") or "转盘"}
             for p in (presets or []) if p.get("id")]
    if not items:
        return [[{"kind": "none", "label": none_label}]]
    if len(items) <= sectors:
        return [items]
    pages, i = [], 0
    chunk_size = sectors - 1
    while i < len(items):
        chunk = items[i:i + chunk_size]
        i += chunk_size
        pages.append(chunk + [{"kind": "more", "label": "下一页 ▸"}])
    return pages
