# GFX100S 2.13 逆向研究与交接记录

[English](RESEARCH.md) · [首页](../README.zh-CN.md) · [开发手册](DEVELOPER.zh-CN.md) · [现场摘要](../FIELD.md) · [作者与来源](../CREDITS.md) · [一键解包与文件说明](UNPACK.zh-CN.md)

研究对象为第一代 GFX100S、原厂 2.13、公开源码 0.26.03。表中的“源码”指可在本仓库核对的实现，“模拟”指电脑重放，“实机”注明机主当时使用的版本。公开包使用生成的山景和示例 Y25，实机验收单独记录。

[离线重放](#replay) · [研究过程](#history) · [源码与功能映射](#map) · [事件解读](#events) · [接手任务](#tasks)

<a id="replay"></a>
## 1　先用三个例子跑通日志

下载源码并解压，在根目录打开终端，使用 Node.js 24。只需源码，例子在内存里生成标为 SIM 的数据，调用仓库的[实际解析器](../gfx-pro/blackbox/viewer/events.cjs)。[重放脚本](research/replay.cjs)采用历史事件顺序和示意时间，保留每页最多八行及页尾，跨页检查选行顺序。

```powershell
node docs/research/replay.cjs
node gfx-pro/blackbox/viewer/verify.cjs
```

第一条输出 13 条事件。依次看 OG10、OG12、原厂行 0、UHD，接着看 DIRECT 按下到 T18 的 310 ms，最后看壁纸 07 的选择与刷新。第二条运行查看器回归测试。想扩充样例，可在脚本末尾加一组 `replay(version, events)`，每条事件按 `[tick10, kind, a, b]` 排列。

<a id="history"></a>
## 2　研究过程与决定依据

| 阶段 | 当时观察到什么 | 后来怎样验证 |
| --- | --- | --- |
| 早期 Cinema 对照 | 早期评审读的是 [v9.2.1](https://github.com/YuYue1208/gfx-cinema-firmware/tree/v9.2.1/gfx100s)。分开整理 GFX100S 模拟器记录与 GFX100 的实拍结论。 | 公开构建选用 [v14.4.0](https://github.com/YuYue1208/gfx-cinema-firmware/tree/v14.4.0/gfx100s) 六个模块。每个模式分别查菜单、起录、保存和回放。 |
| 0.05.00 → 0.05.01 | 旧监看分支松开半按或重新开启覆盖层时曾显示旧帧。离线记录从 36 次异常降至双槽复测 0 次。 | 保留松开半按、关闭和重开覆盖层三个动作来查缓存更新。该结果属于历史电脑实验。 |
| 0.08.00 | 一次长时间闲置后启动黑屏，后来重新加载能见七行菜单。另有卡槽 1 仅见标记、缺 GP 的记录。 | 先确认本次开机有新记录，再核对原图所在卡槽、照片目录号和 GP。旧版 GP 缺唯一开机编号。 |
| R34 独立对照 | RA、FC 滚动正常。59.94p 失败，OG 改变取景范围但未起录。 | 用原厂普通 4K 建立基线，再单独改变帧率或画幅。 |
| 0.26.00 → 0.26.02 | 机主确认滚动预览和菜单触控。0.26.01 的 12 次 DIRECT 止于按下阶段，0.26.02 有三次进入后续步骤。 | 把按下、触点变化、快门请求和新文件分成四列。详见[原始时序摘要](../FIELD.md)。 |
| 0.26.03 | 新增录像第一列选行记录、壁纸 07–15。机主确认白底肩屏可用反色。 | 对齐菜单行号、界面状态和实拍文件。壁纸按编号关联，另查关机时的显示。 |

<a id="map"></a>
## 3　已核对的源码与功能映射

从[构建入口](../build.py)跟到 [resident.make](../gfx-pro/field2603/resident.py)。原厂 DAT 在电脑上由 [dat_unpack.py](../camera/packer/dat_unpack.py) 读入内存。[集成代码](../gfx-pro/field2603/integrate.py)将机型模块、应用与资源装配到同一轮输出。要查实现，先看 `kit/resident.json` 的功能组和 `integration.json` 的 modules、owners、registrations，再查对应源码。[构建产物索引](DEVELOPER.zh-CN.md#pipeline)

### I.Q. 第 4、5 页

[菜单装配](../camera/packer/menu_builder.py)保留原厂 24 项，再加两页各 8 项。按[页面定义](../camera/packer/gfxp_page.py)找文字，按[运行时菜单](../camera/payload/src/gfxp_native.inc)找分组和取值，按[确认和取消逻辑](../camera/payload/src/pro_menu_cancel.inc)查最终选择。表中十六进制数是菜单组编号。

| 页 / 行 | 选项与分组 | 下一处看什么 |
| --- | --- | --- |
| 4 / 1 | 触拍 `0x80D` | [触点采样](../camera/payload/src/gfxp_touch.inc) → [状态机](../camera/payload/src/gfxp_touch.h) |
| 4 / 2 | OG 指引 `0x81F` | 只读 GP_VIDEO。真正的行号来自 MOVIE 的摄像模式第一列。 |
| 4 / 3 | 自定义色表 | [名称与路径](../camera/payload/src/pro_named_lut.h) → [读表](../camera/payload/src/gfxp_lut.inc)。4–12 依次为 POR、GOLD、CINE、V3、FUJI、MY、RA、FC、W+。Y25 内部为 13，日志为 37。 |
| 4 / 4 | 柔光 `0x80E` | [gfxp_hdf_stage](../camera/payload/src/gfxp_hdf.c)，原厂清晰度阶段 102。 |
| 4 / 5 | 壁纸 `0x80F` | [肩屏](../camera/payload/src/gfxp_panel.h)，0 关、1 正色、2 反色。 |
| 4 / 6–8 | 诊断、强度 `0x82F`、预览 `0x82D` | [诊断](../camera/payload/src/gfxp_diag.inc)查状态，[胶片](../camera/payload/src/gfxp_film.inc)查索引、色彩矩阵和明度曲线。 |
| 5 / 1 | 去雾 `0x82E` | [gp_haze 与 gp_project_haze](../camera/payload/src/gfxp_lut.inc) |
| 5 / 2–4 | 图库、动效、仪表 `0x830–0x832` | [资源生成](../tooling/resources.py) → [肩屏接入](../gfx-pro/field2603/panel26.py)。 |
| 5 / 5–8 | 日期、红晕、泛光、效果状态 `0x833–0x836` | [照片处理](../camera/payload/src/gfxp_hdf.c)。最后一项 GP_REPORT 显示状态。 |

<a id="events"></a>
## 4　从事件反查行为

对照[事件定义](../camera/payload/src/gfxp_blackbox.h)、[采样](../camera/payload/src/gfxp_observe.c)、[写入](../camera/payload/src/gfxp_blackbox_writer.inc)和[查看器](../gfx-pro/blackbox/viewer/黑匣子.html)。下文沿用 `kind/a/b`。按版本、来源和开机批次分组，按 seq 排序，检查 lost 和缺页。同一批次相邻 tick10 的差乘 10 得到毫秒。

| kind | 用途 |
| --- | --- |
| 1–4 | 会话开始、应用活动、关机请求、退出阶段。物理熄屏时间另记。 |
| 5–7 | 菜单、滤镜、读表。对于分组提交 `5/8/b`，高位为组号，低 8 位为值。 |
| 8–12 | 对焦、快门、照片处理、保存通知、存储。`12/26/1…6` 依次为后台启动、取景就绪、首次半按、读壁纸开始、读取返回和首次常规提交。 |
| 13–16 | 空闲心跳、前页检查、GP 引用、页尾。用 15 的 a 和 tick10 查同一份备份的 GP。16 只结束本页。 |
| 17–19 | 录像、肩屏、触摸按下。见下面三个例子。 |

### A　为什么选过 OG，屏幕仍有 4K60

[gallery.captions](../gfx-pro/field2603/gallery.py)写四条说明文字。`17/16/b` 记录送入原厂流程的第一列请求，0–3 为原厂项，4 和 5 对应屏幕第 5、6 行 OG10、OG12。`17/12` 为界面设置采样，13 和 14 对应 S1 与 S2 按键时采样，15 对应录像界面切换。

会话 621 有 4、5 请求。另一次操作先打开 I.Q. 指引才切换 MOVIE。BB658–659 的行号为 `0 → 1 → 2 → 3 → 4 → 5 → 0`，随后出现 `17/12/34226`。这些记录分别保留，避免把不同操作拼成一次录制。

| b 的位，从 0 开始 | 34226 按 movieSettings 解读 |
| --- | --- |
| 0–1，2 | 2 为 UHD，2880 标记为 0。 |
| 3–5，6–8 | 录制、回放代码均为 6，表示 59.94 fps。 |
| 9–11，12–13 | 标称码率代码 2 为 100 Mbps，输出代码 0 为未知。 |
| 14，15 | MOVIE 开关位为 0，录像界面位为 1。需要对齐拨杆动作与采样时刻。 |

下一次只选一个 OG 档，确认后重进菜单，记下最后一行和下一次界面采样。若重进回到原厂行，先查选择保留。若已保留，再看计时与对应 MOV 的实际尺寸。当前记录无法定位回到 0 的原因。

### B　触拍在哪一步停下

0.26.02 的 DIRECT 两次和 SHOT 一次均有 `19/mode/1 → 8/2/8 → 8/3/18`，相隔 310、390、410 ms。该组缺 `9/4/0` 请求。重放采用第一段间隔。`tc_guard` 和后续触点比对共用 TD_TOUCH，T18 可对应触屏状态、手指数变化、触点变化等多条路径。当时记录缺少逐对关联的触点 ID。

先读 [tests/touch.c](../tests/touch.c) 中已有的按下、释放和取消，再给正常抬指、换触点和取消各做一条样例。DIRECT 可直接到 TC_READY，SHOT 可经过 TC_WAIT 和 TC_SEARCH。记录事件来源、阶段、请求次数、释放次数和最终照片数。主机测试从采样结果开始。

### C　按编号配对壁纸

`5/8/536582` 拆成组 `0x830` 和索引 6，即壁纸 07。`18/7/25` 的槽号为 `(25 >> 2) + 1 = 7`，显示模式为 `25 & 3 = 1`，表示正色刷新返回零。查看器的 wallName 沿用 07–09 的旧称“玲音”。公开版的 07 是山景，文件为 `GFXW07.BIN`。对比时记录槽号、版本和实际画面。

<a id="tasks"></a>
## 5　可以直接接手的任务

| 问题 | 当前缺口 | 第一次提交可以交什么 |
| --- | --- | --- |
| [#1 触拍](https://github.com/yupia1337-crypto/gfx100s-pro/issues/1) | T18 具体来源未知 | 三条触点样例与状态转移表，标记何时产生一次请求。 |
| [#2 普通 4K](https://github.com/yupia1337-crypto/gfx100s-pro/issues/2) | 曾有普通 4K 未起录 | 同卡槽、同编码、同码率下的原厂 24p 计时和可回放文件信息，再附项目版对照。 |
| [#3 OG](https://github.com/yupia1337-crypto/gfx100s-pro/issues/3) | 最后选中值和成片待关联 | 按 A 的顺序记录一档，附 MOV 宽高、帧率、时长。 |
| [#4 肩屏](https://github.com/yupia1337-crypto/gfx100s-pro/issues/4) | 关机后壁纸消失 | 按 C 核对最后刷新，列出关机请求、退出阶段和关机前后显示。 |
| [#5 颜色](https://github.com/yupia1337-crypto/gfx100s-pro/issues/5) | 预览、确认和 JPEG 仍需同条件对照 | 固定曝光和白平衡，关 → 单一滤镜 → 关，比较前后基准漂移和中间片。记录读表完成时间。 |
| [#6 启动](https://github.com/yupia1337-crypto/gfx100s-pro/issues/6) | 机主感觉慢，缺分段时长 | 用 12/26 事件分段，另列点亮、可取景和首张可回放照片的时间。 |
| [#7 AF5](https://github.com/yupia1337-crypto/gfx100s-pro/issues/7) | 短时遮挡后恢复待测 | 从 [tracker](../gfx-pro/field2603/test_image.py) 到 [focus.c](../gfx-pro/field2603/focus.c)，列出遮挡前后目标和恢复帧数。 |
| [#8 查看器](https://github.com/yupia1337-crypto/gfx100s-pro/issues/8) | 中文事件解释和历史壁纸名 | 给以上 13 行提供英文预期文案，保留事件码，按编号显示壁纸，覆盖旧版日志。 |

**回报格式**　复制下面一行到对应 Issue。缺的项目留空。X Webcam 2.1 联机时机身菜单曾被锁，滚动预览优先用机背画面。只分享脱敏片段。提交步骤见[开发手册](DEVELOPER.zh-CN.md#pr)。

> 版本和素材来源 / 实机或 SIM / 开机批次 / 操作顺序 / 预期 / 屏幕 / 事件码与时间 / 实际文件 / 下一次要分辨的问题
