# -*- coding: utf-8 -*-
"""Build the standalone Windows distribution (PyInstaller) and zip it.

Usage:
    python build_dist.py
Outputs:
    dist/神人讯音/神人讯音.exe
    <parent>/分发/神人讯音_v52_win64.zip
"""
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile

V2 = os.path.dirname(os.path.abspath(__file__))
NAME = "神人讯音"
DIST = os.path.join(V2, "dist")
APP_DIR = os.path.join(DIST, NAME)
OUT_DIR = os.path.join(os.path.dirname(V2), "分发")
ZIP_PATH = os.path.join(OUT_DIR, "神人讯音_v52_win64.zip")


def log(msg):
    print("[build]", msg, flush=True)


def run_pyinstaller():
    if os.path.isdir(APP_DIR):
        shutil.rmtree(APP_DIR, ignore_errors=True)
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed",
        "--name", NAME,
        "--icon", os.path.join(V2, "assets", "app.ico"),
        "--add-data", os.path.join(V2, "assets") + ";assets",
        "--add-data", os.path.join(V2, "third_party", "VBCABLE_Driver_Pack46.zip") + ";third_party",
        "--collect-submodules", "winappaudiorouter",
        "--hidden-import", "sounddevice",
        "--hidden-import", "miniaudio",
        "--hidden-import", "ui_kit",
        "--hidden-import", "virtual_audio",
        "--hidden-import", "paths",
        "--hidden-import", "wheel_editor",
        "--hidden-import", "wheel_model",
        "--hidden-import", "wheel_render",
        "--hidden-import", "name_cleanup",
        "--hidden-import", "audio_trim",
        "--hidden-import", "themes",
        "--hidden-import", "PIL.Image",
        "--hidden-import", "PIL.ImageDraw",
        "--hidden-import", "PIL.ImageFont",
        "--hidden-import", "PIL.ImageTk",
        "--distpath", DIST,
        "--workpath", os.path.join(V2, "build", "work"),
        os.path.join(V2, "app_entry.py"),
    ]
    log("running PyInstaller…")
    subprocess.run(cmd, cwd=V2, check=False)
    exe = os.path.join(APP_DIR, NAME + ".exe")
    if not os.path.isfile(exe):
        raise SystemExit("PyInstaller did not produce " + exe)


def clean_runtime_artifacts():
    for name in os.listdir(APP_DIR):
        low = name.lower()
        if low.endswith((".json", ".lock", ".log", ".tmp")) or name == "语音包":
            p = os.path.join(APP_DIR, name)
            if os.path.isdir(p):
                shutil.rmtree(p, ignore_errors=True)
            else:
                try:
                    os.remove(p)
                except Exception:
                    pass


def copy_docs():
    for name in ("使用说明.txt", "第三方组件说明.txt"):
        src = os.path.join(V2, name)
        dst = os.path.join(APP_DIR, name)
        # UTF-8 with BOM so Notepad on older Windows shows Chinese correctly.
        with open(src, "r", encoding="utf-8") as f:
            text = f.read()
        with open(dst, "w", encoding="utf-8-sig", newline="\r\n") as f:
            f.write(text)
    shutil.copy2(os.path.join(V2, "assets", "app.ico"), os.path.join(APP_DIR, "神人讯音.ico"))
    # A visible, unmodified copy of the official VB-CABLE package + attribution.
    vbc_dir = os.path.join(APP_DIR, "VB-CABLE_官方安装包")
    os.makedirs(vbc_dir, exist_ok=True)
    shutil.copy2(os.path.join(V2, "third_party", "VBCABLE_Driver_Pack46.zip"),
                 os.path.join(vbc_dir, "VBCABLE_Driver_Pack46.zip"))
    note = (
        "本文件夹里的 VBCABLE_Driver_Pack46.zip 来自 https://vb-cable.com ，原样未修改。\r\n"
        "VB-CABLE 是 VB-Audio 的捐赠软件（donationware）。\r\n"
        "VB-CABLE is a donationware, all participations are welcome.\r\n"
        "官网：https://vb-cable.com\r\n"
        "授权与再分发条款：https://vb-audio.com/Services/licensing.htm\r\n"
        "本程序只会解压并启动其中的官方安装程序，不修改驱动，不做静默安装。\r\n"
        "安装需要管理员权限，安装完成后需要重启电脑。\r\n"
    )
    with open(os.path.join(vbc_dir, "来源与捐赠说明.txt"), "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(note)


def make_zip():
    os.makedirs(OUT_DIR, exist_ok=True)
    if os.path.exists(ZIP_PATH):
        os.remove(ZIP_PATH)
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for root, dirs, files in os.walk(APP_DIR):
            rel_root = os.path.relpath(root, os.path.dirname(APP_DIR))
            for fn in files:
                p = os.path.join(root, fn)
                arc = os.path.join(rel_root, fn)
                z.write(p, arc)
    log("zip: %s (%.1f MB)" % (ZIP_PATH, os.path.getsize(ZIP_PATH) / 1048576.0))


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    run_pyinstaller()
    clean_runtime_artifacts()
    copy_docs()
    make_zip()
    exe = os.path.join(APP_DIR, NAME + ".exe")
    log("exe sha256: " + digest(exe))
    log("zip sha256: " + digest(ZIP_PATH))
    log("done: " + APP_DIR)
    return 0


if __name__ == "__main__":
    sys.exit(main())
