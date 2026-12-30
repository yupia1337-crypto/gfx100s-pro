# GFX PRO illustrated camera guide

[简体中文](USER.zh-CN.md) · [Home](../README.md) · [Developer manual](DEVELOPER.md) · [Field notes](../FIELD.md)

**Original Fujifilm GFX100S · Body firmware 2.13 · GFX PRO 0.26.03**

Follow steps 1–4 to prepare a dedicated SD card, find **DIAG 0.26.03** on the camera and take your first pair of comparison shots. You can do this with File Explorer and the camera controls. The drawings illustrate the folders, controls and menus.

[1 Build](#build) · [2 Copy to SD](#card) · [3 Start the camera](#start) · [4 First photos](#photo) · [Menu reference](#menu) · [Movies](#movie) · [Return to stock](#return) · [Troubleshooting](#help)

> The public package has completed a PC build and readback. Its camera test is still open. The owner used film scrolling and menu touch on 0.26.00. Use a spare card, back up your photos and switch to your regular card for important shoots.

<a id="build"></a>
## 1　Download two files and build the card folder

- **Camera**　Charge the battery. With the camera off and a regular photo card inserted, hold **DISP/BACK** and turn the camera on. Read the **BODY** version and turn the camera off. This guide covers **2.13**. For other versions, check [Fujifilm’s model and firmware information](https://www.fujifilm-x.com/global/support/download/firmware/cameras/gfx100s/) first.
- **Computer**　Use 64-bit Windows 10 or 11 with a card reader and about 2 GB free on a local drive. The first run downloads about 795 MB of tools automatically. Subsequent builds can run offline in the same folder.
- **Card**　Use an empty exFAT SDXC card. Slide the tab on its side away from LOCK.

1. **[Download the project ZIP](https://github.com/yupia1337-crypto/gfx100s-pro/archive/refs/heads/main.zip)**. In Downloads, right-click the ZIP → **Extract All**. Choose a folder you can find again, such as `C:\GFX`. Open the extracted `gfx100s-pro-main` folder and locate **Build.cmd** and **inputs**.
2. Visit [Fujifilm’s GFX100S page](https://www.fujifilm-x.com/global/support/download/firmware/cameras/gfx100s/) to get **GXUP0004.DAT** for version **2.13**. Copy the file into **inputs** alongside README.md. The DAT stays on the computer.
3. Go back one level and double-click **Build.cmd**. Wait for **[5/5] Full image readback passed**. The **Output / 构建目录** line shows where to find the new **card** folder.

![Open inputs in the extracted folder, add GXUP0004.DAT, then return to Build.cmd](images/build-en.png)

To see full names in Explorer, turn on **View → File name extensions** or **View → Show → File name extensions**. If your 2.13 download is called `GXUP0004 (1).DAT`, rename it to `GXUP0004.DAT`. If the window closed, open **output → 0.26.03 → the new run-… folder → card**.

<a id="card"></a>
## 2　Copy everything inside card to the SD card

1. Insert the spare card in your reader. In **This PC**, identify it by capacity, right-click → **Properties** and look for **exFAT** next to File system. If you need to format the card, double-check the drive letter and back up first. Formatting erases the entire card.
2. Open the **card** folder from step 1. Press **Ctrl+A** to select everything, then **Ctrl+C** to copy. Open the SD drive under **This PC** and press **Ctrl+V**.
3. If your SD drive is **E:**, you should see `E:\FFBOOT.BIN` and `E:\FFINIT.BIN` at the top level alongside three folders and 15 wallpaper files. If you see `E:\card\FFINIT.BIN`, move the contents of card up one level.

![The contents of the PC card folder and the top level of the SD card match](images/card-en.png)

Wait for copying to finish. Right-click the SD drive → **Eject**. For future updates, back up photos and logs first, then prepare a fresh card with all the files from one build.

<a id="start"></a>
## 3　Start with two controls held down and find the new menu

1. With power off, disconnect USB, insert your dedicated card into **slot 1** and leave slot 2 empty. Set the still/movie switch to **STILL**.
2. Find **AFON** and the ridged **rear command dial** on the back. Hold AFON and **press the dial straight in** like a button.
3. Keep both pressed while switching power to **ON**. Release them when the display lights up. See [Fujifilm’s control diagram](https://fujifilm-dsc.com/en/manual/gfx100s/about_this_camera/parts/) and the [upstream startup notes](https://github.com/YuYue1208/gfx-cinema-firmware/tree/v14.4.0/gfx100s). If prompted to format, press **DISP/BACK** to exit, power down and check the card.
4. Press **MENU/OK** → **I.Q. IMAGE QUALITY SETTING**. Scroll past the three original pages. Look for **DIAG 0.26.03** on page **4**, row **6**. That is your first sign that GFX PRO has loaded.

![Hold AFON and press the rear dial in while turning the camera on](images/start-en.png)

**Language and touch**　Scroll to the last four items in DIAG. Choose **ENGLISH** or **ZH-CN** and press **MENU/OK**. A star marks the current choice. Choose **MENU TOUCH ON** to try touch navigation. These choices apply to this session. Start with the focus stick to move, **MENU/OK** to confirm and **DISP/BACK** to return.

<a id="photo"></a>
## 4　Take two photos you can compare

**Check the date and halation first.** This version starts with the amber LED date and HIGH halation selected. Turn both off in step 1 for a clean reference.

Set the camera down facing a colorful object near a window, such as a red cup beside green leaves. Use single shot, 4∶3 and FINE or FINE+RAW. Keep exposure and white balance fixed. Use the physical shutter button for both photos.

1. **Take a reference photo.** On I.Q. page 5, turn off DATE IMPRINT, HALATION and BLOOM. On page 4, turn off HDF and CUSTOM / YUPIA. Return to live view and take the first photo.
2. **Try GOLD.** On page 4, set LUT STRENGTH to **100%**, choose **GOLD** under CUSTOM / YUPIA and press **MENU/OK**. Observe live view. Reopen the same menu and note which item is selected. Take the second photo with the same framing.
3. **Compare.** Press playback, switch between the two pictures and zoom in on the cup, leaves and shadows. On a computer, open the two **JPG** files in DCIM. Note whether the preview changed, whether GOLD stayed selected and how the JPEGs differ.
4. **Reset.** Set CUSTOM / YUPIA to OFF. To try the camera’s own list, go to **I.Q. → FILM SIMULATION**, scroll from standard past SEPIA and look for RA and FC. Watch the image as you scroll, then press OK, reopen the list and take a picture.

<a id="menu"></a>
## The two new menu pages

![All sixteen I.Q. items with DIAG and WALL LIBRARY highlighted](images/menu-en.png)

| Page 4 | What to try |
| --- | --- |
| TOUCH SHUTTER | Try TEST first, then SHOT or DIRECT. See the touch notes below. |
| OG 4:3 GUIDE | Shows where to go. Choose the frame in [MOVIE MODE](#movie). |
| CUSTOM / YUPIA | Try GOLD. FILE LV targets the display. FILE ALL targets both display and stills. The public MY example is neutral and Y25 is a blue-sky example. |
| HDF | Set the camera’s CLARITY to **−1**. Take single JPEGs at OFF and LOW and compare the edges of highlights. |
| WALLPAPER | IMAGE shows normal tones, NEG. inverts them and OFF turns the wallpaper off. |
| DIAG | Find the version, language and menu touch controls. |
| LUT STRENGTH | Start at 100%. Try 50% or 75% for less, 125% or 150% for more. |
| PREVIEW | A previews tone, B previews tone and color. B120 and B300 delay updates. RESET returns to B at 100%. |

| Page 5 | What to try |
| --- | --- |
| DEHAZE | Compare 0 and +20 on a distant scene, or try AUTO. Range −100 to +100. |
| WALL LIBRARY | With IMAGE selected, switch from 01 to 07 and watch the top LCD. |
| WALL MOTION | The public package has 15 static landscapes. Start with STILL, then try SNOW or ORBIT. Frame rates are for animated assets. |
| DASHBOARD | OFF shows just the picture. BAR adds a strip, DIAL shows a dial. USER A and B are also available. |
| DATE IMPRINT | Choose DOT, amber LED, WHITE or vertical RED. Choose OFF for a clean photo. |
| HALATION | With CLARITY at −1, frame a lamp against a dark background. Compare OFF and LOW for red edges in the JPEG. |
| BLOOM | Turn HALATION off. Try OFF and LOW on the same lamp and compare the extent of the glow. |
| FX STATUS | Read the shot, date, effect levels, wallpaper and processing status. |

**Touch shooting is experimental.** Enable the camera’s touch screen, use the rear display, AF-S, single shot and 4∶3. TEST checks contact and focus only. SHOT attempts one exposure after focus. DIRECT attempts one at the current settings. Check playback for a new frame after each tap. If you only see a focus box, use the shutter button. Menu touch has its own switch.

<a id="movie"></a>
## Movie experiment　Record ordinary 4K first, then try Open Gate

1. [Start with your regular card](#return) and switch to **MOVIE**. In **MOVIE SETTING → MOVIE MODE**, try 3840×2160, 24p and 100 Mbps with MOV, H.264 and Long GOP. Start recording, look for the red timer advancing, stop after a few seconds and play the file. Note the working settings and slot. Use V60 or faster for 400 Mbps. [Fujifilm card guidance](https://fujifilm-dsc.com/en/manual/gfx100s/first_step/insert_card/)
2. [Start with the project card](#start), switch to **MOVIE** and repeat ordinary 4K with the same settings. If the timer stays still, record the message you see and share it in [#2](https://github.com/yupia1337-crypto/gfx100s-pro/issues/2).
3. To try the taller 4∶3 frame, open [MOVIE SETTING → MOVIE MODE](https://app.fujifilm-dsc.com/en/manual/gfx100s/menu_shooting/movie_setting/). Count from the top of **column one**. Look for **OG 4:3 10b** on row **5** or **OG 4:3 12b** on row **6**. Read the bottom caption, move right to select frame rate and bit rate, then press **MENU/OK**. Start with a low rate such as 23.98p if available. Try 59.94p separately.
4. Reopen the menu and note the selected row, top icon, whether the timer advanced and the MOV width, height and frame rate under **Properties → Details** on the PC. The owner still saw 4K60 after an OG selection attempt. Share your observations in [#3](https://github.com/yupia1337-crypto/gfx100s-pro/issues/3).

![In MOVIE MODE choose row 5 or 6 in column one, then select frame rate and bit rate](images/movie-en.png)

<a id="return"></a>
## Return to the regular camera menu

Wait for writing to finish, switch off and wait for the indicator to go out before removing the project card. Insert your everyday card. Switch to **ON** with your hands off AFON and the dial. Check the regular I.Q. menu and restore your preferred clarity, image quality and white balance. [Fujifilm’s card handling instructions](https://fujifilm-dsc.com/en/manual/gfx100s/first_step/insert_card/)

<a id="help"></a>
## Troubleshooting and feedback

| What you see | What to do next |
| --- | --- |
| No output folder | Check extraction, the DAT name in inputs, free space and the internet connection. Run Build.cmd again in the same folder. Copy the step number and final lines. See the [build guide](BUILD.md). |
| Only the regular menus | Check STILL, slot 1, exFAT and both BIN files at the top level. In figure 03, press the rear dial inward. |
| Grey menus or unresponsive touch | Exit X Webcam and disconnect USB. Use the buttons, then check the camera touch setting and MENU TOUCH in DIAG. |
| Inverted top display or wallpaper gone at power-off | Switch between IMAGE and NEG. Shutdown behavior is tracked in [#4](https://github.com/yupia1337-crypto/gfx100s-pro/issues/4). |
| Black screen, freeze or unusual sustained writing | Stop repeating the action. Keep power and the card in place during writes. Note the last step and indicator activity. Wait for a normal shutdown before removing the card. |

To help, comment on the [matching issue](https://github.com/yupia1337-crypto/gfx100s-pro/issues). Include your version, what you pressed, what you saw and what the camera saved. Cover personal details in photos and screen images.

To read events, copy **GFXBOX** and **GFXLOG** to the computer. In your extracted project open `gfx-pro → blackbox → viewer → 黑匣子.html`. Click **选择日志文件** (choose log files), select BB…CSV and GP…CSV from the same session and use **导出本批 TXT** (export this batch). Share just the lines around the action. Without a camera, click **查看模拟示例** (view simulated example) to explore the viewer.
