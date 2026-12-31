# GFX100S 2.13 reverse engineering notes and handoff

[简体中文](RESEARCH.zh-CN.md) · [Home](../README.md) · [Developer manual](DEVELOPER.md) · [Field notes](../FIELD.md) · [Credits](../CREDITS.md) · [Unpack and explore the files](UNPACK.md)

This guide covers the original GFX100S, Fujifilm 2.13 and public source 0.26.03. Source findings refer to this checkout. Replay findings come from the PC. Camera observations carry the owner’s build version. The public package uses generated landscapes and a sample Y25, with camera acceptance tracked separately.

[Offline replay](#replay) · [Research history](#history) · [Source and feature map](#map) · [Event decoding](#events) · [Open work](#tasks)

<a id="replay"></a>
## 1　Replay three examples

Extract the source and open a terminal at the repository root with Node.js 24. The [replay script](research/replay.cjs) generates SIM data in memory using historical event patterns and illustrative times. It calls the [shipped decoder](../gfx-pro/blackbox/viewer/events.cjs) and exercises row order across pages with up to eight events and a footer each. Only the source is needed.

```powershell
node docs/research/replay.cjs
node gfx-pro/blackbox/viewer/verify.cjs
```

The first command prints 13 events. Find OG10, OG12, stock row 0 and UHD, then a 310 ms gap between DIRECT and T18, and finally the WALL07 selection and refresh. The decoder currently prints Chinese descriptions. The second command runs the viewer regression suite. To extend the examples, append a `replay(version, events)` call with each event in `[tick10, kind, a, b]` order.

<a id="history"></a>
## 2　Research history and decisions

| Stage | Observation | Follow-up method |
| --- | --- | --- |
| Cinema comparison | The early review used [v9.2.1](https://github.com/YuYue1208/gfx-cinema-firmware/tree/v9.2.1/gfx100s) and separated GFX100S emulator results from GFX100 footage. | The public build selects six [v14.4.0](https://github.com/YuYue1208/gfx-cinema-firmware/tree/v14.4.0/gfx100s) modules. Check menu selection, record start, saving and playback individually. |
| 0.05.00 → 0.05.01 | The old monitor could show a stale frame after releasing half-press or reopening an overlay. Desktop testing went from 36 anomalies to zero in the two-slot retest. | Include half-press release, disabling and reopening an overlay in cache tests. This finding belongs to the historical desktop experiment. |
| 0.08.00 | A start after a long idle period gave a black screen. A later load showed seven menu rows. Slot 1 also had a marker without a GP file. | Check for fresh session data first. Match the photo slot, directory number and GP file. Early GP data lacked a unique boot ID. |
| Separate R34 trial | RA and FC scrolled. 59.94p failed. OG changed framing but recording did not start. | Establish ordinary stock 4K first. Change frame rate and frame shape in separate trials. |
| 0.26.00 → 0.26.02 | The owner confirmed scrolling and menu touch. Twelve DIRECT attempts stopped at DOWN in 0.26.01. Three reached later stages in 0.26.02. | Track DOWN, contact changes, shutter requests and new files separately. See [timing notes](../FIELD.md). |
| 0.26.03 | Movie column-one requests and wallpaper slots 07–15 became observable. The owner found inversion usable on a white top LCD. | Correlate row requests, UI settings and saved files. Track wallpapers by number and check shutdown separately. |

<a id="map"></a>
## 3　Verified source and feature map

Follow [build.py](../build.py) to [resident.make](../gfx-pro/field2603/resident.py). [dat_unpack.py](../camera/packer/dat_unpack.py) reads the owner-supplied DAT into memory on the PC. [Integration](../gfx-pro/field2603/integrate.py) combines the camera modules, application and assets in one run. Start with feature groups in `kit/resident.json` and modules, owners and registrations in `integration.json`. [Output index](DEVELOPER.md#pipeline)

### I.Q. pages 4 and 5

[Menu assembly](../camera/packer/menu_builder.py) keeps 24 stock entries and adds two pages of eight. Find labels in [page definitions](../camera/packer/gfxp_page.py), groups and values in the [runtime menu](../camera/payload/src/gfxp_native.inc), then follow [confirmation and cancellation](../camera/payload/src/pro_menu_cancel.inc). Hex values below are menu group IDs.

| Page / row | Control and group | Follow next |
| --- | --- | --- |
| 4 / 1 | Touch shutter `0x80D` | [Contact sampling](../camera/payload/src/gfxp_touch.inc) → [state machine](../camera/payload/src/gfxp_touch.h) |
| 4 / 2 | OG guide `0x81F` | Read-only GP_VIDEO. The row request comes from column one in MOVIE MODE. |
| 4 / 3 | Custom LUT | [Names and paths](../camera/payload/src/pro_named_lut.h) → [loading](../camera/payload/src/gfxp_lut.inc). Slots 4–12 are POR, GOLD, CINE, V3, FUJI, MY, RA, FC and W+. Y25 is 13 internally and 37 in logs. |
| 4 / 4 | HDF `0x80E` | [gfxp_hdf_stage](../camera/payload/src/gfxp_hdf.c) at Clarity stage 102. |
| 4 / 5 | Wallpaper `0x80F` | [Panel](../camera/payload/src/gfxp_panel.h), 0 off, 1 positive, 2 inverted. |
| 4 / 6–8 | DIAG, strength `0x82F`, preview `0x82D` | [Diagnostics](../camera/payload/src/gfxp_diag.inc) report state. [Film code](../camera/payload/src/gfxp_film.inc) covers indexing, color matrix and tone curve. |
| 5 / 1 | Dehaze `0x82E` | [gp_haze and gp_project_haze](../camera/payload/src/gfxp_lut.inc) |
| 5 / 2–4 | Library, motion, dashboard `0x830–0x832` | [Asset generation](../tooling/resources.py) → [panel integration](../gfx-pro/field2603/panel26.py). |
| 5 / 5–8 | Date, halation, bloom, FX status `0x833–0x836` | [Photo processing](../camera/payload/src/gfxp_hdf.c). GP_REPORT displays status in the last row. |

<a id="events"></a>
## 4　Trace behavior from events

Compare the [event definitions](../camera/payload/src/gfxp_blackbox.h), [observer](../camera/payload/src/gfxp_observe.c), [writer](../camera/payload/src/gfxp_blackbox_writer.inc) and [viewer](../gfx-pro/blackbox/viewer/黑匣子.html). Triples use `kind/a/b`. Group by version, origin and session. Order by seq and check lost and missing pages. Multiply nearby tick10 differences within one session by 10 for milliseconds.

| kind | Meaning |
| --- | --- |
| 1–4 | Session start, application activity, power request, exit stage. Time the physical display separately. |
| 5–7 | Menu, filter, LUT. For grouped commits `5/8/b` the upper bits hold the group and the low byte holds its value. |
| 8–12 | Focus, shutter, processing, save notification, storage. `12/26/1…6` record worker start, live view ready, first half-press, wallpaper read start, read return and first regular submission. |
| 13–16 | Idle heartbeat, prior block check, GP reference, page footer. Use a and tick10 of kind 15 to find GP in the same backup. Kind 16 ends a page. |
| 17–19 | Movie, top LCD and touch DOWN. See the examples below. |

### A　Why 4K60 can remain visible after an OG request

[gallery.captions](../gfx-pro/field2603/gallery.py) writes four caption strings. `17/16/b` records a first-column request to the stock flow. Values 0–3 are stock and 4–5 refer to on-screen rows 5–6, OG10 and OG12. `17/12` samples UI settings. Subtypes 13 and 14 sample at S1 and S2 key events, and 15 captures a movie screen transition.

Session 621 contains requests 4 and 5. In a separate attempt the owner opened the I.Q. guide before switching to MOVIE. BB658–659 shows `0 → 1 → 2 → 3 → 4 → 5 → 0` followed by `17/12/34226`. Keep these attempts separate when reconstructing the sequence.

| Bits of b, starting at 0 | How movieSettings decodes 34226 |
| --- | --- |
| 0–1, 2 | 2 means UHD. The 2880 flag is clear. |
| 3–5, 6–8 | Recording and playback codes are both 6, meaning 59.94 fps. |
| 9–11, 12–13 | Nominal rate code 2 means 100 Mbps. Output code 0 is unknown. |
| 14, 15 | The MOVIE switch field is clear while the movie UI field is set. Align switch movement with the sample time. |

For the next comparison choose a single OG mode, confirm and reopen. Match the final row to the next UI sample. If the row reverts, investigate selection persistence first. If it stays, check timer progression and the actual MOV dimensions. The reason for the return to 0 remains open.

### B　Where touch shooting stops

Two DIRECT attempts and one SHOT attempt in 0.26.02 show `19/mode/1 → 8/2/8 → 8/3/18` at 310, 390 and 410 ms. No `9/4/0` request appears in this group. Replay uses the first interval. Both `tc_guard` and later contact comparisons report TD_TOUCH. T18 covers screen touch state, finger count and contact changes. Individual contact IDs were unavailable for pairing these observations.

Start with press, release and cancellation in [tests/touch.c](../tests/touch.c). Add distinct examples for normal lift, changed contact and cancellation. DIRECT can reach TC_READY directly. SHOT can pass through TC_WAIT and TC_SEARCH. Record source, phase, request count, release count and final photo count. Host tests start at the sampled decision.

### C　Match wallpaper by slot

`5/8/536582` splits into group `0x830` and index 6, wallpaper 07. In `18/7/25` the slot is `(25 >> 2) + 1 = 7` and the mode is `25 & 3 = 1`. A positive refresh returned zero. The viewer’s wallName retains the historical label “玲音” for 07–09. Public slot 07 is a landscape in `GFXW07.BIN`. Record the slot, build and actual display.

<a id="tasks"></a>
## 5　Work ready to pick up

| Issue | Current gap | Useful first contribution |
| --- | --- | --- |
| [#1 Touch](https://github.com/yupia1337-crypto/gfx100s-pro/issues/1) | T18 source unknown | Three contact examples and a transition table identifying when one request occurs. |
| [#2 Ordinary 4K](https://github.com/yupia1337-crypto/gfx100s-pro/issues/2) | Recording once failed to start | Stock 24p timer and playable file details, then project results with the same slot, codec and bit rate. |
| [#3 OG](https://github.com/yupia1337-crypto/gfx100s-pro/issues/3) | Final selection and file remain unpaired | One mode following A, with MOV dimensions, frame rate and duration. |
| [#4 LCD](https://github.com/yupia1337-crypto/gfx100s-pro/issues/4) | Wallpaper disappeared at shutdown | Match the last refresh as in C, then list power request, exit stage and display before and after shutdown. |
| [#5 Color](https://github.com/yupia1337-crypto/gfx100s-pro/issues/5) | Preview, confirmation and JPEG need a matched set | Lock exposure and white balance. Compare OFF → one look → OFF for baseline drift and effect. Note LUT completion time. |
| [#6 Startup](https://github.com/yupia1337-crypto/gfx100s-pro/issues/6) | Slow start reported without timings | Split the 12/26 milestones and separately time display light, usable view and first playable photo. |
| [#7 AF5](https://github.com/yupia1337-crypto/gfx100s-pro/issues/7) | Recovery after occlusion remains open | Follow [tracker](../gfx-pro/field2603/test_image.py) to [focus.c](../gfx-pro/field2603/focus.c), record target and recovery frames across a brief occlusion. |
| [#8 Viewer](https://github.com/yupia1337-crypto/gfx100s-pro/issues/8) | Chinese descriptions and historical names | Provide expected English labels for the 13 rows above, preserve event codes, show slot numbers and cover historical logs. |

**Report format**　Copy the line below into the relevant issue. Leave missing fields blank. X Webcam 2.1 locked the camera menu in an earlier trial, so use rear-screen observations for scrolling. Share anonymized excerpts. [Pull request steps](DEVELOPER.md#pr)

> Version and assets / camera or SIM / session / steps / expected / screen / timed codes / saved file / next question
