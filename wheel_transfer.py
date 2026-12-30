# -*- coding: utf-8 -*-
"""Portable wheel packages: export one wheel preset together with its audio.

The package is a zip file (recommended extension ``.sxwheel``) containing
``manifest.json``, the referenced audio files under ``audio/`` and a short
rights notice.  Audio is always supplied by the user; this module only packs
and unpacks files that are already in the local library.
"""
import copy
import json
import os
import shutil
import tempfile
import time
import zipfile

import wheel_model

FORMAT = "shenren-xunyin-wheel"
VERSION = 1
EXT = ".sxwheel"
AUDIO_EXT = (".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".wma", ".opus")
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_AUDIO_BYTES = 512 * 1024 * 1024

RIGHTS_NOTICE = (
    "本转盘包由「神人讯音」导出，包含导出者自行提供的音频文件。\n"
    "软件本身不附带任何音频素材；分享、转发或使用前，请确认你对其中音频拥有相应权利。\n"
)


class WheelTransferError(Exception):
    pass


def _safe_member(name):
    name = str(name or "").replace("\\", "/").strip()
    if not name or name.startswith("/") or name.endswith("/"):
        return None
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    if ":" in parts[0]:
        return None
    return name


def _unique_name(base, presets):
    base = (str(base or "导入的转盘").strip() or "导入的转盘")[:24]
    names = {str(p.get("name") or "") for p in presets}
    if base not in names:
        return base
    for n in range(2, 1000):
        suffix = " (%d)" % n
        candidate = base[:max(1, 24 - len(suffix))] + suffix
        if candidate not in names:
            return candidate
    return base[:20] + " (新)"


def _materialize_preset(lib, preset):
    """Return a deep copy with concrete cells, even for auto/follow-library mode."""
    out = copy.deepcopy(preset or {})
    wheel_model.ensure_ring_fields(out)
    if out.get("mode") != "manual":
        sids = [s.get("id") for s in lib.list_files() if s.get("id")]
        for ci in range(len(wheel_model.cell_geometry(out))):
            wheel_model.set_cell(out, ci, sids[ci] if ci < len(sids) else "")
        out["mode"] = "manual"
    wheel_model.ensure_ring_fields(out)
    return out


def export_wheel(lib, preset, path):
    """Pack ``preset`` and every referenced sound into ``path``.

    Returns ``{"preset": name, "sounds": n, "missing": [labels]}``.
    """
    if not isinstance(preset, dict):
        raise WheelTransferError("没有可导出的转盘")
    packed = _materialize_preset(lib, preset)
    by_id = {s.get("id"): s for s in lib.list_files()}
    ordered_ids = []
    for sid in wheel_model.cell_sids(packed):
        if sid and sid not in ordered_ids:
            ordered_ids.append(sid)

    manifest_sounds = []
    files = []
    missing = []
    for sid in ordered_ids:
        snd = by_id.get(sid)
        if not snd:
            missing.append(sid)
            continue
        src = lib.resolve(snd)
        ext = os.path.splitext(src)[1].lower()
        if not os.path.isfile(src) or ext not in AUDIO_EXT:
            missing.append(snd.get("name") or sid)
            continue
        arc = "audio/%03d%s" % (len(files) + 1, ext)
        manifest_sounds.append({
            "orig_id": str(sid),
            "name": str(snd.get("name") or "")[:30],
            "note": str(snd.get("note") or "")[:20],
            "gain": float(snd.get("gain", 1.0) or 0.0),
            "archive": arc,
        })
        files.append((arc, src))

    manifest = {
        "format": FORMAT,
        "version": VERSION,
        "app": "神人讯音",
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "preset": packed,
        "sounds": manifest_sounds,
        "rights_notice": RIGHTS_NOTICE,
    }
    tmp = str(path) + ".tmp"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
            zf.writestr("README.txt", ("神人讯音 转盘包\n\n" + RIGHTS_NOTICE).encode("utf-8"))
            for arc, src in files:
                zf.write(src, arc)
        os.replace(tmp, str(path))
    except Exception as exc:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        raise WheelTransferError("保存转盘包失败：%s" % str(exc)[:120])
    return {"preset": packed.get("name") or "转盘", "sounds": len(files), "missing": missing}


def import_wheel(lib, path, active_size=None):
    """Import a wheel package as a NEW preset and add its audio as new sounds.

    Existing presets and sounds are never overwritten.  Returns
    ``{"preset": preset_dict, "imported_sounds": n, "skipped": [labels]}``.
    """
    try:
        zf = zipfile.ZipFile(str(path), "r")
    except Exception as exc:
        raise WheelTransferError("无法打开转盘包：%s" % str(exc)[:120])
    tempdir = tempfile.mkdtemp(prefix="srx_wheel_")
    try:
        with zf:
            names = set(zf.namelist())
            if "manifest.json" not in names:
                raise WheelTransferError("转盘包缺少 manifest.json")
            info = zf.getinfo("manifest.json")
            if info.file_size > MAX_MANIFEST_BYTES:
                raise WheelTransferError("转盘包的清单文件过大")
            try:
                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            except Exception as exc:
                raise WheelTransferError("转盘包清单损坏：%s" % str(exc)[:100])
            if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
                raise WheelTransferError("不是神人讯音转盘包")
            try:
                version = int(manifest.get("version", 0) or 0)
            except Exception:
                version = 0
            if version < 1 or version > VERSION:
                raise WheelTransferError("转盘包版本不受支持：%s" % manifest.get("version"))
            raw_preset = manifest.get("preset")
            if not isinstance(raw_preset, dict):
                raise WheelTransferError("转盘包缺少转盘数据")
            raw_sounds = manifest.get("sounds")
            raw_sounds = raw_sounds if isinstance(raw_sounds, list) else []

            mapping = {}
            imported = 0
            skipped = []
            total_bytes = 0
            for idx, item in enumerate(raw_sounds):
                if not isinstance(item, dict):
                    continue
                old_id = str(item.get("orig_id") or "")
                if not old_id or old_id in mapping:
                    continue
                arc = _safe_member(item.get("archive"))
                label = str(item.get("name") or ("音频 %d" % (idx + 1)))[:30]
                if arc is None or arc not in names or not arc.startswith("audio/"):
                    skipped.append(label)
                    continue
                try:
                    zi = zf.getinfo(arc)
                except Exception:
                    skipped.append(label)
                    continue
                total_bytes += int(zi.file_size or 0)
                if total_bytes > MAX_AUDIO_BYTES:
                    raise WheelTransferError("转盘包音频总大小超过上限")
                ext = os.path.splitext(arc)[1].lower()
                if ext not in AUDIO_EXT:
                    skipped.append(label)
                    continue
                tmpfile = os.path.join(tempdir, "s%03d%s" % (imported + 1, ext))
                try:
                    with zf.open(zi) as srcf, open(tmpfile, "wb") as dstf:
                        shutil.copyfileobj(srcf, dstf, 1024 * 1024)
                    try:
                        gain = max(0.0, min(2.0, float(item.get("gain", 1.0))))
                    except Exception:
                        gain = 1.0
                    new_snd = lib.import_file(tmpfile, name=label, hotkey="", gain=gain)
                    note = str(item.get("note") or "")[:20]
                    if note:
                        try:
                            lib.update_sound(new_snd["id"], note=note)
                        except Exception:
                            pass
                    mapping[old_id] = new_snd["id"]
                    imported += 1
                except Exception:
                    skipped.append(label)
    finally:
        shutil.rmtree(tempdir, ignore_errors=True)

    def _remap(value):
        return mapping.get(str(value or ""), "")

    new_raw = copy.deepcopy(raw_preset)
    new_raw["id"] = wheel_model.new_preset("x")["id"]
    new_raw["mode"] = "manual"
    new_raw["enabled"] = True
    new_raw["items"] = [_remap(sid) for sid in (new_raw.get("items") or [])]
    extras = new_raw.get("extras")
    extras = extras if isinstance(extras, list) else []
    new_raw["extras"] = [
        [_remap(sid) for sid in (row if isinstance(row, list) else [])]
        for row in extras
    ]
    presets = lib.state.setdefault("wheel_presets", [])
    new_raw["name"] = _unique_name(raw_preset.get("name"), presets)
    if active_size is not None:
        try:
            new_raw["size"] = int(active_size)
        except Exception:
            pass
    sound_ids = {s.get("id") for s in lib.list_files() if s.get("id")}
    preset = wheel_model.normalize_preset(new_raw, sound_ids, fallback_name="导入的转盘")
    if preset is None:
        raise WheelTransferError("转盘数据无效")
    preset["enabled"] = True
    presets.append(preset)
    lib.state["wheel_preset"] = preset["id"]
    try:
        lib.save()
    except Exception as exc:
        raise WheelTransferError("保存导入的转盘失败：%s" % str(exc)[:100])
    return {"preset": preset, "imported_sounds": imported, "skipped": skipped}
