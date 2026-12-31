# GFX PRO developer manual

[简体中文](DEVELOPER.zh-CN.md) · [Home](../README.md) · [Illustrated camera guide](USER.md) · [Build setup](BUILD.md) · [Field notes](../FIELD.md) · [Reverse engineering and feature map](RESEARCH.md) · [Unpack and explore the files](UNPACK.md)

**0.26.03 · Original GFX100S · Fujifilm 2.13 · Windows x64**

[1 Tools](#tools) · [2 First edit](#lab) · [3 Build pipeline](#pipeline) · [4 Menus](#menu) · [5 Color and stills](#color) · [6 Touch and panel](#touch) · [7 Video and focus](#video) · [8 Logs](#logs) · [9 Tests](#tests) · [10 Contribute](#pr)

| Goal | Open first | First observable result |
| --- | --- | --- |
| Help without a camera | [黑匣子.html](../gfx-pro/blackbox/viewer/黑匣子.html) | Simulated events display and export |
| Learn the build | [resources.py](../tooling/resources.py) | The sun moves up 14 pixels on the top LCD image |
| Rename or extend a menu | [gfxp_page.py](../camera/packer/gfxp_page.py) | New English and Chinese names for wallpaper 07 on page 5 |
| Tune a look or change photo processing | [MyStyle.cube](../resources/looks/MyStyle.cube) or [gfxp_hdf.c](../camera/payload/src/gfxp_hdf.c) | The new MY table in the card folder or a pair of camera JPEGs |
| Investigate a tap or a missing clip | [gfxp_touch.inc](../camera/payload/src/gfxp_touch.inc) or [pro_menu_cancel.inc](../camera/payload/src/pro_menu_cancel.inc) | A session timeline of input, selection, requests and saves |

<a id="tools"></a>
## 1　Set up your workspace

Use Git, PowerShell and an editor such as VS Code. Run all commands from the repository root after cloning. The viewer and panel pixel tests run with Node.js 24 alone. If you downloaded the ZIP, run the last two lines in the extracted folder.

```powershell
git clone https://github.com/yupia1337-crypto/gfx100s-pro.git
Set-Location gfx100s-pro
git switch -c docs-or-feature
node gfx-pro/blackbox/viewer/verify.cjs
node gfx-pro/field2603/art/test-panel.cjs
```

Open `gfx-pro/blackbox/viewer/黑匣子.html` locally and click **查看模拟示例** (view simulated example). Inspect the sessions, timeline and exported text. For [#8 English viewer](https://github.com/yupia1337-crypto/gfx100s-pro/issues/8), start with one event family, preserve the numeric data and Chinese presentation, then cover the new English output in [verify.cjs](../gfx-pro/blackbox/viewer/verify.cjs).

**Camera build**　Download firmware 2.13 from [Fujifilm](https://www.fujifilm-x.com/global/support/download/firmware/cameras/gfx100s/) and place it at `inputs/GXUP0004.DAT`. Allow about 2 GB on a local NTFS drive on Windows 10/11 x64. The first [Build.cmd](../Build.cmd) run downloads about 795 MB and caches the tools. For an existing NDK, set `$env:GFX_NDK = 'C:\tools\android-ndk-r27d'` to the directory containing source.properties before building.

| Environment | Use | Location |
| --- | --- | --- |
| Windows curl and tar, embedded Python 3.14.6 | Bootstrap and build scripts | Automatic under `.tools/` |
| Android NDK r27d, Clang, LLD, LLVM | Compile the ARMv7 camera code | `.tools/` or GFX_NDK |
| [GFX Cinema v14.4.0](https://github.com/YuYue1208/gfx-cinema-firmware/tree/v14.4.0/gfx100s) | Model profile, six modules, loader and packing resources | Automatic under `gfx-pro/field25/cinema/vendor/gfx100s/` |
| Full Python 3.14, NumPy, Pillow, Unicorn | Image analysis and ARM tests | Separate .venv in [section 9](#tests) |
| Desktop Clang and a C standard library | Run the touch state machine on your PC | Optional host toolchain |

[Studio](../studio) is a separate Windows application with PySide6, a local image library and device services. The camera build and browser viewer run independently. [Desktop dependency and asset notes](../CONTRIBUTING.md#scope)

<a id="lab"></a>
## 2　First edit　Move the sun up 14 pixels

**Save a reference.** With the DAT in place, run these commands. The final command creates `wallpaper.bmp` for each completed build and prints its path. Open the image from this run.

```powershell
.\Build.cmd --no-pause
if ($LASTEXITCODE) { throw "Build failed" }
.\.tools\python-3.14.6\python.exe tools\preview.py
```

In [tooling/resources.py](../tooling/resources.py), find `def landscape(n)`. Change the vertical center in the circle calculation, keeping the radius and horizontal position.

```diff
-            disk = (x-cx)**2 + (y-66)**2 < (26+n%5)**2
+            disk = (x-cx)**2 + (y-52)**2 < (26+n%5)**2
```

Save and repeat the three commands above. Open the two BMPs from consecutive runs and compare landscape 01. Each run has its own directory, so the original remains available.

![Pixels decoded from two builds of GFXWALL.BIN show the sun moving up 14 pixels](images/change-en.png)

Both panels show pixels from actual builds of `card/GFXWALL.BIN`. [preview.py](../tools/preview.py) skips an eight-byte header and decodes a 304×230 monochrome image whose first pixel is at the bottom right. To undo the exercise, change 52 back to 66 and rebuild. If both images match, check the two run directories and the checkout you edited.

<a id="pipeline"></a>
## 3　Follow the source to the output

![Five stages from preparing tools and compiling the camera app through integration, assets and readback](images/pipeline-en.png)

1. [Build.cmd](../Build.cmd) starts [build.py](../build.py). In [environment.py](../tooling/environment.py), `prepare_ndk()` and `prepare_cinema()` manage downloads and caches. `MODULES` lists the active modules.
2. [run_release.py](../gfx-pro/field18/run_release.py) calls [integrate.main()](../gfx-pro/field2603/integrate.py) and records the start and outcome in `output/history/experiments.sqlite3`. In [resident.py](../gfx-pro/field2603/resident.py), `new()` creates a run directory. `make()` runs [camera/patch.py](../camera/patch.py) from the checkout with core, menus, hwlut, card_files, gfxp_hdf and gfxp_capture. Follow [features.py](../camera/features.py) to [build_payload.py](../camera/packer/build_payload.py).
3. In [integrate.py](../gfx-pro/field2603/integrate.py), `vendor()` reads the model profile and upstream modules. `resolve()` combines the application, AF5, panel and film data using [layout.py](../gfx-pro/field26/layout.py). To investigate overlaps, read `owners` and `reserves` in the report, then inspect each module’s registrations.
4. `assemble()` calls [gallery.captions()](../gfx-pro/field2603/gallery.py) for movie captions, then [resources.populate()](../tooling/resources.py) for the card directories, wallpapers, color tables and log markers.
5. [pack.emit()](../gfx-pro/field26/pack.py) builds the package and uses [readback.py](../gfx-pro/field25/cinema/readback.py) for readback. A completed job has `integration.json`. Select the latest completed job in PowerShell and keep `$job` for the tests below.

```powershell
$job = Get-ChildItem output\0.26.03 -Directory |
    Where-Object { Test-Path (Join-Path $_.FullName 'integration.json') } |
    Sort-Object Name -Descending | Select-Object -First 1
$job.FullName
Get-Content (Join-Path $job.FullName 'integration.json') -Raw |
    ConvertFrom-Json | Select-Object version, application, modules, registrations, hardware
Get-ChildItem (Join-Path $job.FullName 'card') -Recurse -File | Measure-Object
```

| Path inside a run | What to inspect |
| --- | --- |
| `kit/resident.json` and `kit/_build/gfx100s_pro_slot_a.elf` | Feature groups, compiled application and symbols |
| `af5/focus.elf` | Compiled focus module |
| `integration.json` | Version, modules, registration count, ownership and packing results. Hardware starts at PENDING. Record camera observations separately |
| `card/` | Two boot BINs, 15 landscapes, 17 LUT files and two log markers, totaling 36 files plus an empty GFXBOX directory |

The [build guide](BUILD.md) has the directory tree. Start troubleshooting at the first failing stage. For downloads check connectivity and the NDK root. For compilation find the first file and line reported. For integration check registrations and ownership. For readback preserve the run and terminal output. Keep changes in the source tree so they survive cache and output regeneration.

<a id="menu"></a>
## 4　Change a bilingual menu

**Try a rename.** In `LAB` in [gfxp_page.py](../camera/packer/gfxp_page.py), change `07 RIDGE 07` to `07 PEAK 07`. Update the English key and Chinese value in `_ui25_names`, for example `07 山峰 07`. Keep the index 07. Update the corresponding `SLOTS` entry in [gallery.py](../gfx-pro/field2603/gallery.py) for consistency. The public build compiles the existing camera source and calls only `captions()` from that script during integration. A change confined to the historical generator will leave the menu unchanged.

**Trace a selection.**

1. In [menu_builder.py](../camera/packer/menu_builder.py), `build_menu_arena()` adds 16 items after 24 stock items, eight per page. [gfxp_page.install()](../camera/packer/gfxp_page.py) supplies layout and labels. The first five rows are touch, video, lut, hdf and shoulder. Diagnostics, strength, preview, dehaze and LAB fill the remaining rows.
2. [pro_native_menus.c](../camera/payload/src/pro_native_menus.c) includes [gfxp_native.inc](../camera/payload/src/gfxp_native.inc). Follow the group number to the enum, `k_gp_counts`, value lookup and `gp_store()`. GP_VIDEO is a guide and GP_REPORT displays status. See [pro_menu_cancel.inc](../camera/payload/src/pro_menu_cancel.inc) for native cancel and confirm behavior.
3. To extend functionality, start with a choice in an existing writable group. Update the option list, bilingual dictionary, C count, read/write branches and the feature consuming the value. A new row also affects the 16-row allocation, group IDs, menu memory and pagination. Update both writer and viewer for logged values.
4. Rebuild and run the relevant ARM tests. On camera check both label lengths, access to the last option, BACK, OK, reopening and actual behavior. The renamed 07 should still select the same image, with 06 and 08 accessible.

<a id="color"></a>
## 5　Replace a look and trace preview and capture

**Replace MY.** Put your own 16×16×16 LUT in [resources/looks/MyStyle.cube](../resources/looks/MyStyle.cube). Keep the header and 4,096 rows of normalized RGB triples in the range 0 to 1. Red varies fastest, then green, then blue. A slight tint makes a good comparison with the neutral sample. Rebuild and locate MyStyle.cube and LOOK06.CUB in `card/LUTS`. Select MY at 100% and follow the [two-shot exercise](USER.md#photo).

- `SLOTS` in [resources.py](../tooling/resources.py) creates aliases LOOK01–06 for six looks. `sky()` produces the public Y25.CUB. [pro_named_lut.h](../camera/payload/src/pro_named_lut.h) maps POR, GOLD, CINE, V3, FUJI, MY, RA, FC, W+ and Y25. Y25 has internal value 13 and log value 37. When adding slots, review path lengths, counts, menu IDs and viewer numbering together.
- Follow card loading in [pro_card_load.c](../camera/payload/src/pro_card_load.c) and [gfxp_lut.inc](../camera/payload/src/gfxp_lut.inc). For native film scrolling, follow [pro_natcolor_convert.c](../camera/payload/src/pro_natcolor_convert.c) into [gfxp_film.inc](../camera/payload/src/gfxp_film.inc). For hardware color tables see [pro_hw_lut_rawconv.c](../camera/payload/src/pro_hw_lut_rawconv.c) and [gfxp_gate.inc](../camera/payload/src/gfxp_gate.inc).
- Start HDF, halation, bloom and date work at [gfxp_hdf_stage()](../camera/payload/src/gfxp_hdf.c) in firmware 2.13 Clarity stage 102. Fix clarity at −1, lock exposure and white balance and change one effect at a time in single-shot JPEG. For [#5](https://github.com/yupia1337-crypto/gfx100s-pro/issues/5), report the scrolling preview, the selection after OK and the pair of camera JPEGs separately.

<a id="touch"></a>
## 6　Touch shutter and the top LCD

**Touch shutter [#1](https://github.com/yupia1337-crypto/gfx100s-pro/issues/1)**　Follow [pro_display_touch_60hz.c](../camera/payload/src/pro_display_touch_60hz.c) into [gfxp_touch.inc](../camera/payload/src/gfxp_touch.inc). Read how `tc_guard()` samples the current screen, mode and keys. Then follow `tc_receive()` and `tc_key()` in [gfxp_touch.h](../camera/payload/src/gfxp_touch.h) for contact and shutter transitions. In 0.26.02, three presses reached T18 after 310, 390 and 410 ms. A useful next change would model normal release, contact change and cancellation as distinct synthetic inputs and identify the path in diagnostics. Check that one gesture produces at most one request.

**Top LCD [#4](https://github.com/yupia1337-crypto/gfx100s-pro/issues/4)**　[panel26.py](../gfx-pro/field2603/panel26.py) integrates the panel and [gfxp_panel.h](../camera/payload/src/gfxp_panel.h) handles the image. Trace the read, first submission, regular refresh and power-off handoff. A regular refresh was logged on 0.26.00, and the owner saw the wallpaper disappear at shutdown. Use the existing startup events and observations on each side of shutdown to locate the last submission while preserving card-write timing.

**Startup [#6](https://github.com/yupia1337-crypto/gfx100s-pro/issues/6)**　Time power-on, display illumination, usable live view, the first half-press and the first photo available in playback. Separate wall-clock or video measurements from event intervals below to locate delays in worker startup, image reads or first refresh.

<a id="video"></a>
## 7　Movies, Open Gate and autofocus

1. **Establish a baseline [#2](https://github.com/yupia1337-crypto/gfx100s-pro/issues/2).** Use the [movie walkthrough](USER.md#movie). Hold the card specification, slot, codec and bit rate constant. Record stock 4K 24p first, then repeat with the project card. Record start, timer progression and playback separately. Keep high frame rates in their own test.
2. **Locate three distinct controls [#3](https://github.com/yupia1337-crypto/gfx100s-pro/issues/3).** GP_VIDEO in I.Q. displays directions. `gallery.captions()` writes four localized captions. Actual row selection starts in MOVIE → MOVIE MODE, column one. Read the native request in [pro_menu_cancel.inc](../camera/payload/src/pro_menu_cancel.inc), then [gfxp_observe.c](../camera/payload/src/gfxp_observe.c) and the viewer’s movie decoder for subsequent state. Rows 5 and 6 on screen correspond to 4 and 5 in the log.
3. **Plan a mode change.** Inspect ra, fc, OG dual engine, F-Log2 C, 50/60p and AF in [MODULES](../tooling/environment.py) and read the [upstream mode notes](https://github.com/YuYue1208/gfx-cinema-firmware/tree/v14.4.0/gfx100s). A new mode needs matching sensor readout, dimensions, frame rate and encoder support. Track the upstream version and modules in build configuration, check layout and registrations in `resolve()`, then update menu, events and synthetic examples. Record the saved MOV dimensions, frame rate, duration and playback result. The OG clip is still an open item.
4. **AF5 [#7](https://github.com/yupia1337-crypto/gfx100s-pro/issues/7).** [focus.py](../gfx-pro/field26/focus.py) takes [focus.c](../gfx-pro/field2603/focus.c) and [focus.ld](../gfx-pro/field2603/focus.ld) from the current version and compiles them with R34 AF5. Read `tracker()` in [test_image.py](../gfx-pro/field2603/test_image.py), then time recovery after briefly obscuring a fixed subject. Include the lens, focus mode and occlusion duration.

<a id="logs"></a>
## 8　Read a camera session

See the [user guide](USER.md#help) for export steps. **BB** is the timeline in GFXBOX. **GP** contains photo records from GFXLOG and can be opened with BB from the same backup. Start with [synthetic examples](../gfx-pro/blackbox/writer/sample).

```text
version,origin,session,block,count,seq,tick10,kind,a,b,lost
```

Group by version, origin (CAMERA or SIM) and session. Order by seq, then check lost and missing blocks. Multiply the difference in tick10 between nearby events in one session by 10 for milliseconds. The shorthand below is `kind/a/b`. See the [column definitions](../camera/payload/src/gfxp_blackbox.h), [BB writer](../camera/payload/src/gfxp_blackbox_writer.inc), [GP writer](../camera/payload/src/gfxp_capture_writer.inc) and [viewer](../gfx-pro/blackbox/viewer/黑匣子.html).

| Event | Interpretation |
| --- | --- |
| `19/mode/1` → `8/2/8` → `8/3/18` | DOWN passed, then T08 and T18. Mode 2 is SHOT and 3 is DIRECT. Look for the shutter request `9/4/0` and a photo next. |
| `17/16/b` → `17/12/b` | First-column row request and subsequent movie settings. The first is zero-based. The second is a packed value decoded by the viewer. |
| `12/26/1…6` | First worker run, still live view ready, first half-press, wallpaper read start, read return, first regular panel submission. |
| `18/7/b` | A regular panel refresh returned zero. Compare the actual display before and after shutdown. |

**Worked example.** In 0.26.03 session 621, the log contains requests 4 and 5 while the owner saw 4K60. Later records from BB658–659 include `0 → 1 → 2 → 3 → 4 → 5 → 0` followed by `17/12/34226`, which decodes to ordinary UHD and recording rate code 6. Next, correlate the final OK press with the row on reopening, red timer and MOV from that session. See [field notes](../FIELD.md).

When adding an event, define version, fields and units. Update the C writer, viewer decoder and labels, synthetic inputs and export tests. Replay older examples for backward compatibility. Keep original photos and logs local.

<a id="tests"></a>
## 9　Choose tests for your change

**Viewer and panel pixels.** Run the two Node commands in [section 1](#tools). The [viewer test](../gfx-pro/blackbox/viewer/verify.cjs) runs the parser embedded in the HTML. The [pixel test](../gfx-pro/field2603/art/test-panel.cjs) covers monochrome rendering, inversion and layout.

**Photo analysis.** Create a development environment at the project root. Start at line two if .venv already exists. The analysis uses synthetic images by default.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r tests/requirements.txt
.\.venv\Scripts\python.exe -B -X utf8 gfx-pro/field18/analysis/analysis_check.py
```

**Touch state machine.** Use host Clang with a C library to compile [tests/touch.c](../tests/touch.c). Inputs begin after `tc_guard()` supplies its decision. Camera contact conditions still need field observations.

```powershell
clang -std=c11 tests/touch.c -o tests/touch.exe
if ($LASTEXITCODE -eq 0) { .\tests\touch.exe }
```

**ARM tests for the current build.** Complete the build, run the `$job` snippet in [section 3](#pipeline) in the same PowerShell session and confirm the directory belongs to this run. Use the .venv above.

```powershell
.\.venv\Scripts\python.exe -m pip install unicorn==2.1.4
foreach ($name in 'image','panel','startup') {
    .\.venv\Scripts\python.exe -B -X utf8 "gfx-pro/field2603/test_$name.py" --job $job.Name
    if ($LASTEXITCODE) { throw "Failed $name" }
}
```

[image](../gfx-pro/field2603/test_image.py) exercises compiled film and tracking logic, [panel](../gfx-pro/field2603/test_panel.py) exercises the top LCD path and [startup](../gfx-pro/field2603/test_startup.py) checks startup milestones and on-demand work. Historical comparisons such as `test_gallery.py`, `test_sky.py` and `test_view.py` also need previous jobs or local assets. List the scripts you ran, results and version in your report.

<a id="pr"></a>
## 10　Submit your first change

Pick an [issue](https://github.com/yupia1337-crypto/gfx100s-pro/issues) and describe the symptom and the result you can check. Work on a branch in your own fork. If you cloned the main project in section 1, click Fork on GitHub and replace YOUR-ACCOUNT below with your username. Skip this step if you already cloned your fork.

```powershell
git remote rename origin upstream
git remote add origin "https://github.com/YOUR-ACCOUNT/gfx100s-pro.git"
```

For the wallpaper example, inspect `git diff -- tooling/resources.py` first, then stage just the edited source. Substitute your own path and message for other tasks.

```powershell
git status --short
git add -- tooling/resources.py
git diff --cached --check
git diff --cached --stat
git commit -m "Move the wallpaper sun up 14 pixels"
git push -u origin HEAD
```

Open a pull request from your branch to this project’s main branch. Include the issue, code entry point, reproduction steps, test results and remaining camera observations. Add a small image or anonymized log excerpt. Credit borrowed code with its authors, source, license and your changes. See [credits](../CREDITS.md) and [contributing](../CONTRIBUTING.md). Keep the DAT, generated card packages, original logs and personal media local.
