# Build GFX PRO on Windows

[简体中文](BUILD.zh-CN.md) · [Project home](../README.md) · [Contributing](../CONTRIBUTING.md) · [Illustrated camera guide](USER.md) · [Developer manual](DEVELOPER.md) · [Unpack and explore the files](UNPACK.md)

**Original Fujifilm GFX100S · Fujifilm 2.13 · GFX PRO 0.26.03**

## First build

1. On Windows 10 or 11 x64, [download the source ZIP](https://github.com/yupia1337-crypto/gfx100s-pro/archive/refs/heads/main.zip) and extract it to a local NTFS folder. Allow about 2 GB of free space.
2. Get **GXUP0004.DAT** from [Fujifilm’s GFX100S firmware page](https://www.fujifilm-x.com/global/support/download/firmware/cameras/gfx100s/). Use version **2.13**. Place the file in the extracted **inputs** folder.
3. Double-click **Build.cmd**. Leave the window open through the first download and compilation. At **Full image readback passed**, the **Output** line gives the path to your **card** folder.

```text
gfx100s-pro-main/
├── Build.cmd
├── inputs/
│   └── GXUP0004.DAT
├── camera/
└── gfx-pro/
```

The first run downloads about 795 MB. It uses Windows curl and tar to prepare a private Python runtime, then downloads LLVM and the camera modules. It keeps the firmware on your PC. Further builds reuse the local cache and can run offline. The output stays on disk. You can build with the camera disconnected and the SD card removed.

## What you get

```text
output/0.26.03/run-<date>-<time>-<id>/
├── card/
│   ├── FFBOOT.BIN
│   ├── FFINIT.BIN
│   ├── GFXWALL.BIN, GFXW02.BIN … GFXW15.BIN
│   ├── LUTS/
│   ├── GFXLOG/
│   └── GFXBOX/
├── integration.json
├── kit/
└── af5/
```

Keep **FFBOOT.BIN** and **FFINIT.BIN** together with the resources from the same run. The public build includes 17 LUT files, 15 generated mountain scenes for the top LCD and two log markers. The Y25 slot uses an example blue-sky grade. The original owner's preset and artwork stay private.

Each run creates a new folder. **integration.json** records the six Cinema modules, application registrations and packed image readback. The **hardware** field tracks a separate on-camera assessment. **kit** and **af5** contain intermediate files for developers.

## Tools

| Tool | Purpose | Setup |
| --- | --- | --- |
| [Python 3.14.6, embedded x64](https://www.python.org/ftp/python/3.14.6/) | Build scripts, menus and image assembly | Automatic, under `.tools/` |
| [Android NDK r27d for Windows](https://github.com/android/ndk/wiki/Unsupported-Downloads#r27d) | Clang, LLD and LLVM for the ARMv7 camera application | Automatic, under `.tools/` |
| [GFX Cinema v14.4.0](https://github.com/YuYue1208/gfx-cinema-firmware/tree/v14.4.0/gfx100s) | GFX100S profile, movie, AF, color and packing resources | Automatic, under `gfx-pro/field25/cinema/vendor/` |
| VS Code or another editor | Edit Python and C sources | Optional |
| Git and Node.js 24 | Submit changes and run the offline viewer tests | Optional |

To run from PowerShell with automatic exit, use the following command in the extracted folder.

```powershell
.\Build.cmd --no-pause
```

If you already have the Windows NDK r27d, set `$env:GFX_NDK = 'C:\tools\android-ndk-r27d'` before running the command. Use the NDK root containing `source.properties`.

## Your first edit

Try a change you can see on the computer. Open [tooling/resources.py](../tooling/resources.py), find `landscape()`, change the sun's vertical center from `y-66` to `y-52`, and rebuild. Compare the new **card/GFXWALL.BIN** with the previous one using the [wallpaper preview](../tools/preview.py). The script creates **wallpaper.bmp** beside each completed run’s integration.json. The sun moves up 14 pixels.

```powershell
.\.tools\python-3.14.6\python.exe tools\preview.py
```

| Want to work on | Start here |
| --- | --- |
| Change a menu label | [Menu definitions](../camera/packer/gfxp_page.py) and [native UI](../camera/payload/src/gfxp_native.inc) |
| Understand touch shutter | [Touch conditions](../camera/payload/src/gfxp_touch.inc) and [state machine](../camera/payload/src/gfxp_touch.h) |
| Edit a color look | [Source tables](../resources/looks) and [LUT selection](../camera/payload/src/gfxp_lut.inc) |
| Follow the camera build | [Entry point](../build.py) → [compile](../gfx-pro/field2603/resident.py) → [combine](../gfx-pro/field2603/integrate.py) → [pack and read back](../gfx-pro/field26/pack.py) |
| Read camera events | [Offline viewer](../gfx-pro/blackbox/viewer/黑匣子.html) and [synthetic fixtures](../gfx-pro/blackbox/writer/sample) |

## Optional ARM checks

With a development installation of Python 3.14, run the following from PowerShell to exercise the latest completed image, top LCD and startup code in Unicorn. The one-click build uses its own Python.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install unicorn==2.1.4
$job = Get-ChildItem output\0.26.03 -Directory |
    Where-Object { Test-Path (Join-Path $_.FullName 'integration.json') } |
    Sort-Object Name -Descending | Select-Object -First 1
foreach ($name in 'image','panel','startup') {
    .\.venv\Scripts\python.exe -B -X utf8 "gfx-pro/field2603/test_$name.py" --job $job.Name
    if ($LASTEXITCODE) { break }
}
```

See [field notes](../FIELD.md) for observations still needed from cameras. When sharing a change, submit the source and test results. Keep the original DAT and generated boot files local.
