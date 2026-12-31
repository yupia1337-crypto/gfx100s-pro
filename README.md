# GFX PRO for Fujifilm GFX100S

**English** · [简体中文](README.zh-CN.md) · [Field notes](FIELD.md) · [Help wanted](https://github.com/yupia1337-crypto/gfx100s-pro/issues) · [Credits](CREDITS.md) · [Reverse engineering and feature map](docs/RESEARCH.md)

An independent camera project for the **original GFX100S running Fujifilm firmware 2.13**. It brings film previews, custom color tables, touch controls, top LCD graphics and experimental movie modes into one camera interface. The desktop tools help compare what the camera displayed, what its event log recorded and what it actually saved.

| 📷 [Camera users · Illustrated guide](docs/USER.md) | 🛠 [Developers · Full manual](docs/DEVELOPER.md) |
| --- | --- |
| Download, double-click, copy to SD, start the camera, compare your first two photos and return to the regular menu. | Set up the tools, make a visible edit, then explore menus, color, touch, the top LCD, movies, logs and tests. |
| [English camera guide](docs/USER.md) · [中文图文教程](docs/USER.zh-CN.md) | [English developer manual](docs/DEVELOPER.md) · [中文开发手册](docs/DEVELOPER.zh-CN.md) |

**For developers**　Place stock 2.13 at `inputs/GXUP0004.DAT`, double-click **Unpack.cmd** and open `regions.csv` to locate the ten regions in `ram.bin`. [Unpack and explore the files](docs/UNPACK.md)

## Build 0.26.03 on Windows x64

**[Download source ZIP](https://github.com/yupia1337-crypto/gfx100s-pro/archive/refs/heads/main.zip) · [Build guide](docs/BUILD.md) · [中文构建教程](docs/BUILD.zh-CN.md)**

1. Extract the ZIP. Download [Fujifilm GFX100S firmware 2.13](https://www.fujifilm-x.com/global/support/download/firmware/cameras/gfx100s/) and put `GXUP0004.DAT` in `inputs/`.
2. Double-click **Build.cmd**. The first run sets up portable Python, the ARM compiler and Cinema modules.
3. Open the **card** folder shown on the **Output** line. Each build lives under `output/0.26.03/` with its own readback report.

The public build includes generated top LCD artwork and an example Y25 look. The [developer guide](docs/DEVELOPER.md#lab) walks through changing a wallpaper and previewing it on your PC.

**Camera status** · The owner confirmed film scrolling and menu touch on 0.26.00. In a 0.26.03 session the log captured OG row requests while the display still showed 4K60. The saved clip and the new public build still need camera verification.

## Where help matters most

| Area | What we know | What would help |
| --- | --- | --- |
| [Touch shutter](https://github.com/yupia1337-crypto/gfx100s-pro/issues/1) | Three presses passed the first check on 0.26.02. All three ended at T18. | Distinguish a lifted finger from a changed contact or cancelled gesture. |
| [4K](https://github.com/yupia1337-crypto/gfx100s-pro/issues/2) and [Open Gate](https://github.com/yupia1337-crypto/gfx100s-pro/issues/3) | Even ordinary 4K has failed to start. The I.Q. guide only displays instructions. | Establish one working stock clip. Then trace native menu selection, timer and saved MOV separately. |
| [Top LCD](https://github.com/yupia1337-crypto/gfx100s-pro/issues/4) | Normal redraws were logged. The wallpaper disappeared at shutdown. | Check the final display handoff without adding shutdown writes. |
| [Still images](https://github.com/yupia1337-crypto/gfx100s-pro/issues/5) | Scrolling worked on the earlier build. | Compare one fixed scene across preview, confirmed selection and camera JPEG. |

We also welcome [startup measurements](https://github.com/yupia1337-crypto/gfx100s-pro/issues/6), [AF5 review](https://github.com/yupia1337-crypto/gfx100s-pro/issues/7) and [an English viewer interface](https://github.com/yupia1337-crypto/gfx100s-pro/issues/8). **No camera?** Start with the viewer. It runs against synthetic data. Comment on an issue or send a focused pull request in English or Chinese. [Contribution guide](CONTRIBUTING.md)

## Run offline

From the repository root, with Node.js 24 and Python in a virtual environment. The first two commands need only Node.js.

```sh
node gfx-pro/blackbox/viewer/verify.cjs
node gfx-pro/field2603/art/test-panel.cjs
python -m pip install -r tests/requirements.txt
python -B -X utf8 gfx-pro/field18/analysis/analysis_check.py
```

Open [黑匣子.html](gfx-pro/blackbox/viewer/黑匣子.html) locally to inspect the viewer. Its current labels are Chinese. The [sample pages](gfx-pro/blackbox/writer/sample) contain simulated events. The [host C test](CONTRIBUTING.md#touch-test) exercises the touch state machine directly.

## Source map

- [Camera application](camera/payload/src) contains the assembled 0.26.03 C sources. Start with [touch](camera/payload/src/gfxp_touch.inc), [color](camera/payload/src/gfxp_lut.inc), [optics](camera/payload/src/gfxp_hdf.c) or [top LCD](camera/payload/src/gfxp_panel.h).
- [Integration](gfx-pro/field2603) and [base layout](gfx-pro/field26) document how the camera features fit together. The active build selects six Cinema modules.
- [GFX Camera Studio](studio/manager23), [color tools](studio) and [preview analysis](gfx-pro/field18/analysis) are separate desktop components. See [source dependencies](CONTRIBUTING.md#scope).

## Acknowledgements

The project builds on work by [Yuting Xu](https://github.com/YutingXu/GFX100SFirmwarePatch) · [YuYue1208](https://github.com/YuYue1208/gfx-cinema-firmware) · [xlxsui / liweijin](https://github.com/xlxsui/gfx100s-firmware) · [Jake Teton-Landis & OpenFugaku](https://github.com/openfugaku/openfugaku-tools). Thank you to the authors and to the people who documented what happened on real cameras. [Full credits, additional contributors and data licenses](CREDITS.md) · [GPL-2.0-only](LICENSE)

For your first test, back up your photos and use a spare empty card. See [troubleshooting and card handling](docs/USER.md#help).
