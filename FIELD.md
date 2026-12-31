# Field notes · 实测记录

[English](README.md) · [简体中文](README.zh-CN.md) · [Contribute / 贡献](CONTRIBUTING.md) · [Read the logs](docs/DEVELOPER.md#logs) · [日志解读](docs/DEVELOPER.zh-CN.md#logs) · [Research](docs/RESEARCH.md) · [逆向研究](docs/RESEARCH.zh-CN.md)

**2026-12-30** · First-generation GFX100S · Fujifilm 2.13

| Version | Evidence | 记录 |
| --- | --- | --- |
| R34 | Separate comparison build. RA and FC scrolled correctly. 59.94p failed. Open Gate changed framing but did not start recording. | 独立对照版。RA、FC 滚动正常，59.94p 失败。Open Gate 取景变宽，未起录。 |
| 0.26.00 | Owner confirmed film scrolling and menu touch. Touch shutter failed. Wallpaper did not survive shutdown. Startup felt slow, with no timing. | 机主确认滚动预览与菜单触控可用。触拍失败，关机壁纸未保留。开机慢，未计时。 |
| 0.26.01 | All 12 DIRECT presses failed the first check. The owner did not see P7C. | 12 次直拍按下均未通过初筛。机主未见 P7C，缺同时开启角标的证据。 |
| 0.26.02 | Three presses passed. The guide showed 4K after an OG selection attempt. No native selection or saved clip was established. | 三次按下通过。机主在录像指引尝试选择 OG 后仍见 4K，缺原厂摄像模式选行和文件证据。 |
| 0.26.03 | Offline build, eleven test stages and local card deployment recorded. Added native movie row requests and wallpaper slots 07–15. Motion assets 08–15 deployed separately. Session 621 shows OG row requests 4 and 5. The owner still saw 4K60. The saved stream remains unverified. | 本机构建、11 类检查和写卡有记录。新增原厂录像选行记录和 07–15 壁纸，08–15 动效另行写入。会话 621 有第 4、5 号请求，机主仍见 4K60 标识，成片待确认。 |
| 0.26.03 · BB658–659 | Later logs include first-column requests `0 → 1 → 2 → 3 → 4 → 5 → 0`. A subsequent `17/12/34226` reports ordinary UHD and recording rate code 6. The matching MOV remains open. | 后续日志出现第一列请求 `0 → 1 → 2 → 3 → 4 → 5 → 0`。随后 `17/12/34226` 显示普通 UHD、录制帧率代码 6，待核对同次 MOV。 |

The later report of opening the I.Q. guide before switching to MOVIE concerns a separate attempt. The public build uses generated static landscapes and a sample Y25 profile. Its camera results are tracked separately.

机主后来补充的先点 I.Q. 指引、再切 MOVIE 是另一次操作。公开构建使用程序生成的静态山景和示例 Y25，实机结果单独记录。

## Touch sequence · 触拍顺序

A summary of three sequences from one 0.26.02 session. Times are relative to the recorded DOWN. The records establish order, without a unique contact ID for each pair.  
下表取自 0.26.02 同次开机。时间相对按下记录计算。日志可确认先后顺序，缺少逐对关联的唯一触点编号。

| Mode / 模式 | DOWN | Events / 后续事件 | Elapsed / 间隔 |
| --- | --- | --- | --- |
| DIRECT | 19/3/1 | 8/2/8 → 8/3/18 | 310 ms |
| DIRECT | 19/3/1 | 8/2/8 → 8/3/18 | 390 ms |
| SHOT | 19/2/1 | 8/2/8 → 8/3/18 | 410 ms |

No touch S2 request (9/4/0) appeared in this set. T18 combines multiple checks. See [the guard](camera/payload/src/gfxp_touch.inc) and [the state machine](camera/payload/src/gfxp_touch.h). The cause remains open.  
该组未见触拍 S2 请求（9/4/0）。T18 涵盖多个条件，具体原因待查。

## Open tasks · 待解决与待验证

| Issue | English | 中文 |
| --- | --- | --- |
| [#1](https://github.com/yupia1337-crypto/gfx100s-pro/issues/1) | Touch shutter stops at T18 after DOWN passes | 触拍按下通过后停在 T18 |
| [#2](https://github.com/yupia1337-crypto/gfx100s-pro/issues/2) | Establish a stock 4K baseline before testing 59.94p | 先确认原厂普通 4K，再查高帧率 |
| [#3](https://github.com/yupia1337-crypto/gfx100s-pro/issues/3) | Trace Open Gate selection through the saved MOV | 核对 4∶3 选中、起录与成片 |
| [#4](https://github.com/yupia1337-crypto/gfx100s-pro/issues/4) | Top LCD loses the wallpaper at shutdown | 关机后肩屏壁纸未保留 |
| [#5](https://github.com/yupia1337-crypto/gfx100s-pro/issues/5) | Compare film preview and saved JPEG effects | 核对胶片预览与直出效果 |
| [#6](https://github.com/yupia1337-crypto/gfx100s-pro/issues/6) | Measure startup and first usable frame | 区分点亮与可拍时间 |
| [#7](https://github.com/yupia1337-crypto/gfx100s-pro/issues/7) | Check AF5 recovery after a brief occlusion | 核对 AF5 短时遮挡后的恢复 |
| [#8](https://github.com/yupia1337-crypto/gfx100s-pro/issues/8) | Add English event descriptions to the offline viewer | 给离线查看器补英文事件说明 |

**Evidence limits** · The USB webcam connection used here locked the camera menu. For scrolling observations, prefer existing rear-screen evidence. Keep preview, confirmation, saved files and PC renders separate. No raw logs or owner media are published.

**取证条件** · 此前 X Webcam 2.1 联机会锁定机身菜单。核对滚动时优先使用已有的机背画面。取景、确认、保存文件和电脑渲染分开判断。仓库只保留摘要与模拟样例。
