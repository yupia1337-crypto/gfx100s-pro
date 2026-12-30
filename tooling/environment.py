# SPDX-License-Identifier: GPL-2.0-only
"""Local tools for the Windows camera build."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / ".tools"
NDK = Path(os.environ.get("GFX_NDK", CACHE / "android-ndk-r27d")).resolve()
TOOLCHAIN = NDK / "toolchains/llvm/prebuilt/windows-x86_64"
CINEMA = ROOT / "gfx-pro/field25/cinema/vendor/gfx100s"
UPSTREAM = "https://raw.githubusercontent.com/YuYue1208/gfx-cinema-firmware/v14.4.0/gfx100s/"
MODULES = ("ra", "fc", "gfx100s-v9-og-dual-engine", "gfx100s-v9-flog2c-iq",
           "gfx100s-v10-highrate-50-60p", "gfx100s-v10-af-super-fusion")
LOADERS = ("early-led-arm", "sd-boot-v1-xp4-loader", "sd-boot-v1-xp4-sd-card-fast-read")


def download(url, dest):
    if dest.is_file():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    meter = "-#" if dest.suffix == ".zip" else "-sS"
    subprocess.run(["curl.exe", "-fL", meter, "--retry", "3", "-o", tmp, url], check=True)
    tmp.replace(dest)


def prepare_ndk():
    if "GFX_NDK" in os.environ or (NDK / "ready.txt").exists():
        return
    archive = CACHE / "android-ndk-r27d-windows.zip"
    download("https://dl.google.com/android/repository/" + archive.name, archive)
    prefix = TOOLCHAIN.relative_to(CACHE).as_posix() + "/"
    tools = ("clang.exe", "ld.lld.exe", "llvm-objcopy.exe", "llvm-objdump.exe",
             "llvm-nm.exe", "libwinpthread-1.dll", "libxml2.dll")
    with zipfile.ZipFile(archive) as ndk:
        for name in tools:
            ndk.extract(prefix + "bin/" + name, CACHE)
        for name in ndk.namelist():
            if name.startswith(prefix + "lib/clang/18/include/") or name in (
                    "android-ndk-r27d/source.properties", "android-ndk-r27d/NOTICE"):
                ndk.extract(name, CACHE)
    subprocess.run([TOOLCHAIN / "bin/clang.exe", "--version"], check=True, stdout=subprocess.DEVNULL)
    (NDK / "ready.txt").write_text("r27d\n", "ascii")


def prepare_cinema():
    paths = ["configs/gfx100s-2.13.json", "assets/boot/packed-stage.bin",
             "assets/boot/packed-stage.json", "assets/modules/ra.bin", "assets/modules/fc.bin"]
    paths += ["assets/modules/" + name + ".json" for name in MODULES]
    paths += [f"third_party/fujimod/{name}.generated.{suffix}"
              for name in LOADERS for suffix in ("bin", "json")]
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda path: download(UPSTREAM + path, CINEMA / path), paths))
