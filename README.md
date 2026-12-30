# GFX PRO for Fujifilm GFX100S

**English** · [简体中文](README.zh-CN.md) · [Field notes](FIELD.md) · [Help wanted](https://github.com/yupia1337-crypto/gfx100s-pro/issues) · [Credits](CREDITS.md)

An independent camera project for the **original GFX100S running Fujifilm firmware 2.13**. It brings film previews, custom color tables, touch controls, top LCD graphics and experimental movie modes into one camera interface. The desktop tools help compare what the camera displayed, what its event log recorded and what it actually saved.

**0.26.03 · Experimental source snapshot**  
The local build passed offline checks and was copied to a test card. Camera acceptance is still open. The owner confirmed film scrolling and menu touch on **0.26.00**. Touch shutter and wallpaper retention at shutdown failed on that version.

This repository contains editable source and offline tests. It omits Fujifilm firmware, boot files, private photographs, personal presets and deployment archives. The camera build depends on external modules and previous local builds. A fresh checkout supports the offline checks below. There is no installable camera release here. This project is independent of Fujifilm and targets neither the GFX100 nor the GFX100S II.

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
- [Integration](gfx-pro/field2603) and [base layout](gfx-pro/field26) document how the camera features fit together. Some modules in the source tree are inactive.
- [GFX Camera Studio](studio/manager23), [color tools](studio) and [preview analysis](gfx-pro/field18/analysis) are separate desktop components. See [source dependencies](CONTRIBUTING.md#scope).

## Acknowledgements

The project builds on work by [Yuting Xu](https://github.com/YutingXu/GFX100SFirmwarePatch) · [YuYue1208](https://github.com/YuYue1208/gfx-cinema-firmware) · [xlxsui / liweijin](https://github.com/xlxsui/gfx100s-firmware) · [Jake Teton-Landis & OpenFugaku](https://github.com/openfugaku/openfugaku-tools). Thank you to the authors and to the people who documented what happened on real cameras. [Full credits, additional contributors and data licenses](CREDITS.md) · [GPL-2.0-only](LICENSE)

Experimental camera software can cause hangs or lost images. Keep original media backed up. If a camera freezes, goes black or shows abnormal card activity, stop the test and preserve the evidence.
