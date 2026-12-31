# GFX PRO 开发手册

[English](DEVELOPER.md) · [项目首页](../README.zh-CN.md) · [图文使用教程](USER.zh-CN.md) · [环境与构建](BUILD.zh-CN.md) · [现场记录](../FIELD.md) · [逆向研究与功能映射](RESEARCH.zh-CN.md) · [一键解包与文件说明](UNPACK.zh-CN.md)

**0.26.03 · 第一代 GFX100S · 原厂 2.13 · Windows x64**

[1 环境](#tools) · [2 第一次修改](#lab) · [3 构建流程](#pipeline) · [4 菜单](#menu) · [5 颜色与照片](#color) · [6 触拍与肩屏](#touch) · [7 录像与对焦](#video) · [8 日志](#logs) · [9 测试](#tests) · [10 提交](#pr)

| 想做什么 | 第一处打开的文件 | 第一次可检查的结果 |
| --- | --- | --- |
| 没有机身，想修查看器 | [黑匣子.html](../gfx-pro/blackbox/viewer/黑匣子.html) | 模拟事件能显示、能导出 |
| 熟悉编译流程 | [resources.py](../tooling/resources.py) | 肩屏图里的太阳上移 14 像素 |
| 改菜单文案或增加选项 | [gfxp_page.py](../camera/packer/gfxp_page.py) | 第 5 页壁纸 07 的中英文名称 |
| 调滤镜或改照片处理 | [MyStyle.cube](../resources/looks/MyStyle.cube) 或 [gfxp_hdf.c](../camera/payload/src/gfxp_hdf.c) | 新卡包中的 MY 色表或一对机内 JPEG |
| 查触拍、有取景没成片 | [gfxp_touch.inc](../camera/payload/src/gfxp_touch.inc) 或 [pro_menu_cancel.inc](../camera/payload/src/pro_menu_cancel.inc) | 同一次开机的按下、选行、请求与保存顺序 |

<a id="tools"></a>
## 1　把工程跑起来

用 Git、PowerShell 和 VS Code 打开仓库根目录，下面命令都从这里运行。做查看器或像素测试只需要 Node.js 24，直接跑脚本即可。下载 ZIP 的读者可以直接在已解压目录运行最后两行。

```powershell
git clone https://github.com/yupia1337-crypto/gfx100s-pro.git
Set-Location gfx100s-pro
git switch -c docs-or-feature
node gfx-pro/blackbox/viewer/verify.cjs
node gfx-pro/field2603/art/test-panel.cjs
```

打开本地 `gfx-pro/blackbox/viewer/黑匣子.html`，点「查看模拟示例」。看会话、时间线和导出内容。第一次贡献可从 [#8 英文查看器](https://github.com/yupia1337-crypto/gfx100s-pro/issues/8) 开始，给一类事件加英文文案，保留原始数字和中文显示，再在 [verify.cjs](../gfx-pro/blackbox/viewer/verify.cjs) 加对应样例。

**机身构建**　将自己从[富士](https://www.fujifilm-x.com/global/support/download/firmware/cameras/gfx100s/)下载的 2.13 放到 `inputs/GXUP0004.DAT`。Windows 10/11 x64 本地 NTFS 磁盘预留约 2 GB，首次联网下载约 795 MB。运行 [Build.cmd](../Build.cmd) 后可复用缓存。使用已有 NDK 时，先执行 `$env:GFX_NDK = 'C:\tools\android-ndk-r27d'`，指向含 source.properties 的目录。

| 环境 | 用途 | 在哪里 |
| --- | --- | --- |
| Windows curl、tar，内嵌 Python 3.14.6 | 准备工具、执行 Python 构建 | `.tools/`，自动准备 |
| Android NDK r27d，Clang、LLD、LLVM | 编译 ARMv7 机身代码 | `.tools/` 或 GFX_NDK |
| [GFX Cinema v14.4.0](https://github.com/YuYue1208/gfx-cinema-firmware/tree/v14.4.0/gfx100s) | 机型配置、六个模块、加载及打包资源 | `gfx-pro/field25/cinema/vendor/gfx100s/`，自动准备 |
| 完整 Python 3.14、NumPy、Pillow、Unicorn | 画面分析和 ARM 测试 | [第 9 节](#tests)单独建 .venv |
| 桌面 Clang 和 C 标准库 | 在电脑上直接运行触拍状态机 | 按需安装，目标为本机 |

[Studio](../studio) 是独立的 Windows 桌面应用源码，依赖 PySide6、本地图像库和设备服务。机身制作和浏览器查看器都可独立使用。[桌面依赖及素材范围](../CONTRIBUTING.md#scope)

<a id="lab"></a>
## 2　第一次修改，把肩屏太阳上移 14 像素

**先保留原图。** 放好 DAT，执行下面三行。最后一条会为每个完成的构建生成 `wallpaper.bmp`，并打印路径。打开本轮的图片。

```powershell
.\Build.cmd --no-pause
if ($LASTEXITCODE) { throw "Build failed" }
.\.tools\python-3.14.6\python.exe tools\preview.py
```

打开 [tooling/resources.py](../tooling/resources.py)，搜索 `def landscape(n)`。定位到太阳的圆形判断，保留半径和横坐标，只改纵坐标。

```diff
-            disk = (x-cx)**2 + (y-66)**2 < (26+n%5)**2
+            disk = (x-cx)**2 + (y-52)**2 < (26+n%5)**2
```

保存后再次运行上面三行。打开相邻两次输出的 BMP，比较第 01 张山景。每次构建创建独立目录，初始图片还在原处。

![从两次构建中的 GFXWALL.BIN 还原的实际像素，太阳上移 14 像素](images/change-zh.png)

图中两块屏幕内容来自两次构建的 `card/GFXWALL.BIN`。[preview.py](../tools/preview.py) 跳过 8 字节头，按 304×230 单色图解码，调整从右下开始的像素顺序。想撤销练习，把 52 改回 66，再生成一次即可。若两图一样，先核对两个 run 目录及正在编辑的仓库位置。

<a id="pipeline"></a>
## 3　从源码追到输出

![从工具准备、编译机身、合并模块、生成素材到打包回读的五个阶段](images/pipeline-zh.png)

1. [Build.cmd](../Build.cmd) 启动 [build.py](../build.py)。[environment.py](../tooling/environment.py) 的 `prepare_ndk()`、`prepare_cinema()` 管理下载与缓存。`MODULES` 是实际加载的模块清单。
2. [run_release.py](../gfx-pro/field18/run_release.py) 调用 [integrate.main()](../gfx-pro/field2603/integrate.py)，向 `output/history/experiments.sqlite3` 写入开始和结果。[resident.py](../gfx-pro/field2603/resident.py) 的 `new()` 创建 run 目录，`make()` 从本次检出的 [camera/patch.py](../camera/patch.py) 开始，启用 core、menus、hwlut、card_files、gfxp_hdf、gfxp_capture。可从 [features.py](../camera/features.py) 追到 [build_payload.py](../camera/packer/build_payload.py)。
3. [integrate.py](../gfx-pro/field2603/integrate.py) 中 `vendor()` 读取机型和上游模块，`resolve()` 按 [layout.py](../gfx-pro/field26/layout.py) 整合应用、AF5、肩屏和胶片数据。遇到同一区域被多个模块使用，先看报告的 `owners` 和 `reserves`，再回到各自的注册代码。
4. `assemble()` 调用 [gallery.captions()](../gfx-pro/field2603/gallery.py) 写录像说明，再调用 [resources.populate()](../tooling/resources.py) 生成卡目录、壁纸、色表及日志标记。
5. [pack.emit()](../gfx-pro/field26/pack.py) 打包，[readback.py](../gfx-pro/field25/cinema/readback.py) 参与回读。完成后生成 `integration.json`。在 PowerShell 找到最新完成的作业，后文复用 `$job`。

```powershell
$job = Get-ChildItem output\0.26.03 -Directory |
    Where-Object { Test-Path (Join-Path $_.FullName 'integration.json') } |
    Sort-Object Name -Descending | Select-Object -First 1
$job.FullName
Get-Content (Join-Path $job.FullName 'integration.json') -Raw |
    ConvertFrom-Json | Select-Object version, application, modules, registrations, hardware
Get-ChildItem (Join-Path $job.FullName 'card') -Recurse -File | Measure-Object
```

| 作业内路径 | 查什么 |
| --- | --- |
| `kit/resident.json`、`kit/_build/gfx100s_pro_slot_a.elf` | 功能组、应用编译结果、符号 |
| `af5/focus.elf` | 对焦模块的编译结果 |
| `integration.json` | 版本、模块、注册数、区域归属、打包结果。hardware 初始值为 PENDING，现场结果另记 |
| `card/` | 这次一起生成的两个启动 BIN、15 幅山景、17 个 LUT 文件和两个日志标记，共 36 个文件，另有空目录 GFXBOX |

[构建教程](BUILD.zh-CN.md)列出了完整目录树。排错时从第一个报错的阶段开始。下载阶段核对网络和 NDK 根目录，编译阶段查看最早的文件名和行号，合并阶段查模块与注册归属，回读阶段保存本轮目录和终端末尾输出。正式改动落在源码里，缓存和输出会重新生成。

<a id="menu"></a>
## 4　改菜单和中英文

**先做一个双语改名。** 在 [gfxp_page.py](../camera/packer/gfxp_page.py) 的 `LAB` 里把 `07 RIDGE 07` 改为 `07 PEAK 07`，同步更新 `_ui25_names` 的英文键和中文值，例如 `07 山峰 07`。保留编号 07。同步维护 [gallery.py](../gfx-pro/field2603/gallery.py) 的 `SLOTS` 对照表。公开构建直接编译现有相机源码，整合时只调用这个脚本的 `captions()`。只改历史生成脚本会看不到改名效果。

**追一次选项提交。**

1. [menu_builder.py](../camera/packer/menu_builder.py) 的 `build_menu_arena()` 在 24 个原厂项后接入 16 项，每页 8 行。[gfxp_page.install()](../camera/packer/gfxp_page.py) 负责布局和文案。前五行依次是 touch、video、lut、hdf、shoulder。诊断、强度、预览、去雾和 LAB 组成余下各行。
2. [pro_native_menus.c](../camera/payload/src/pro_native_menus.c) 引入 [gfxp_native.inc](../camera/payload/src/gfxp_native.inc)。从分组号找到枚举、`k_gp_counts`、取值和 `gp_store()`。GP_VIDEO 是说明，GP_REPORT 是状态显示。原厂取消与确认逻辑见 [pro_menu_cancel.inc](../camera/payload/src/pro_menu_cancel.inc)。
3. 想加功能可先在现有可写组加一个选项。一起更新选项表、双语词典、C 端计数、读写分支和实际使用该值的模块。新增整行还要协调 16 行容量、分组编号、菜单内存和翻页。日志里有该值时，同步写入器和查看器。
4. 运行构建和相关 ARM 测试。上机分别查中英文长度、末项可达、BACK 取消、OK 保存、重进菜单与实际效果。改名练习应看到 07 仍选原图，06 和 08 仍能选中。

<a id="color"></a>
## 5　换一张色表，追踪预览和成片

**替换 MY**　用自己的 16×16×16 三维 LUT 替换 [resources/looks/MyStyle.cube](../resources/looks/MyStyle.cube)。沿用文件头和每行三个归一化 RGB 数值，0 到 1，红通道最快、绿其次、蓝最慢，共 4096 行数据。先用轻微色偏，便于和中性示例比较。重新构建，在 `card/LUTS` 核对 MyStyle.cube 和 LOOK06.CUB。选 MY、100%，按[双片对照](USER.zh-CN.md#photo)观察。

- [resources.py](../tooling/resources.py) 的 `SLOTS` 给六张表生成 LOOK01–06 别名，`sky()` 生成公开的 Y25.CUB。[pro_named_lut.h](../camera/payload/src/pro_named_lut.h) 维护 POR、GOLD、CINE、V3、FUJI、MY、RA、FC、W+ 以及 Y25。Y25 内部值 13，写入日志时为 37。扩槽时一起检查路径长度、表项总数、菜单和查看器编号。
- [pro_card_load.c](../camera/payload/src/pro_card_load.c) 和 [gfxp_lut.inc](../camera/payload/src/gfxp_lut.inc) 负责卡上色表。追原厂胶片滚动时，从 [pro_natcolor_convert.c](../camera/payload/src/pro_natcolor_convert.c) 进入 [gfxp_film.inc](../camera/payload/src/gfxp_film.inc)。追硬件色表时看 [pro_hw_lut_rawconv.c](../camera/payload/src/pro_hw_lut_rawconv.c) 与 [gfxp_gate.inc](../camera/payload/src/gfxp_gate.inc)。
- 柔光、红晕、泛光和日期从 [gfxp_hdf_stage()](../camera/payload/src/gfxp_hdf.c) 入手，位于原厂 2.13 清晰度处理第 102 阶段。固定清晰度 −1、曝光、白平衡、单张 JPEG，一次改一项。给 [#5](https://github.com/yupia1337-crypto/gfx100s-pro/issues/5) 分别记录滚动时的画面、按 OK 后的选项和相机保存的两张 JPEG。

<a id="touch"></a>
## 6　触拍和肩屏

**触拍 [#1](https://github.com/yupia1337-crypto/gfx100s-pro/issues/1)**　从 [pro_display_touch_60hz.c](../camera/payload/src/pro_display_touch_60hz.c) 进入 [gfxp_touch.inc](../camera/payload/src/gfxp_touch.inc)。先读 `tc_guard()` 如何采样当前界面、模式和按键，再读 [gfxp_touch.h](../camera/payload/src/gfxp_touch.h) 中 `tc_receive()`、`tc_key()` 如何处理触点和快门。0.26.02 三次按下后分别过了 310、390、410 ms 到 T18。下一项可做的改动是给正常抬指、触点变化和取消各写一条可区分的合成输入，再让诊断指出走了哪条路径。用现有测试确认一次手势最多产生一次请求。

**肩屏 [#4](https://github.com/yupia1337-crypto/gfx100s-pro/issues/4)**　[panel26.py](../gfx-pro/field2603/panel26.py) 负责接入，[gfxp_panel.h](../camera/payload/src/gfxp_panel.h) 管理画面。先检查读取、第一个提交、常规刷新和关机交接的先后。0.26.00 有普通刷新记录，机主观察到关机后壁纸消失。用现有开机事件和关机前后屏幕观察追踪最后一次提交，保持关机阶段的写卡时序。

**启动 [#6](https://github.com/yupia1337-crypto/gfx100s-pro/issues/6)**　记录电源开启、屏幕点亮、取景可用、首次半按和第一张可回放照片。把墙上时钟或视频时间与下文的事件间隔分列，定位等待发生在后台启动、读图还是首次刷新。

<a id="video"></a>
## 7　录像、Open Gate 和自动对焦

1. **先取得基线 [#2](https://github.com/yupia1337-crypto/gfx100s-pro/issues/2)**　按[录像图解](USER.zh-CN.md#movie)，固定卡、卡槽、编码和码率，先用普通卡拍 4K 24p，再换项目卡复测。分开记录起录、计时和可播放文件。高帧率单列。
2. **分清三个入口 [#3](https://github.com/yupia1337-crypto/gfx100s-pro/issues/3)**　I.Q. 的 GP_VIDEO 显示指引，`gallery.captions()` 写入四条双语说明，真正选行从 MOVIE → 摄像模式第一列开始。沿 [pro_menu_cancel.inc](../camera/payload/src/pro_menu_cancel.inc) 找原厂请求，结合 [gfxp_observe.c](../camera/payload/src/gfxp_observe.c) 与查看器的录像解码看后续状态。机身第 5、6 行对应日志 4、5。
3. **准备新模式**　先看 [MODULES](../tooling/environment.py) 的 ra、fc、OG 双引擎、F-Log2 C、50/60p、AF，再读 [上游模式资料](https://github.com/YuYue1208/gfx-cinema-firmware/tree/v14.4.0/gfx100s)。新模式需有相应的传感器读出、尺寸、帧率和编码支持。把所用上游版本与模块列入构建配置，在 `resolve()` 核对布局和注册关系，更新菜单、事件定义及模拟样例。最后记录真实 MOV 的宽高、帧率、时长和回放结果。当前 OG 仍缺这份成片。
4. **AF5 [#7](https://github.com/yupia1337-crypto/gfx100s-pro/issues/7)**　[focus.py](../gfx-pro/field26/focus.py) 从当前版本目录取 [focus.c](../gfx-pro/field2603/focus.c) 和 [focus.ld](../gfx-pro/field2603/focus.ld)，与 R34 的 AF5 源码一起编译。先看 [test_image.py](../gfx-pro/field2603/test_image.py) 的 `tracker()`，再比较固定主体被短暂遮挡前后的追踪恢复时间。写明镜头、对焦模式和遮挡长度。

<a id="logs"></a>
## 8　读懂一次开机的记录

[用户教程](USER.zh-CN.md#help)介绍如何导出。**BB** 是事件时间线，来自 GFXBOX。**GP** 是 GFXLOG 的照片记录，可与同一份备份的 BB 一起打开。先用 [模拟数据](../gfx-pro/blackbox/writer/sample) 理解格式。

```text
version,origin,session,block,count,seq,tick10,kind,a,b,lost
```

按版本、来源 CAMERA 或 SIM、会话分组，按 seq 理顺顺序，检查 lost 和缺页。同次开机相邻事件的 tick10 差乘以 10 得到毫秒。下面三段数字依次为 `kind/a/b`。对应 [列定义](../camera/payload/src/gfxp_blackbox.h)、[BB 写入](../camera/payload/src/gfxp_blackbox_writer.inc)、[GP 写入](../camera/payload/src/gfxp_capture_writer.inc)和[查看器](../gfx-pro/blackbox/viewer/黑匣子.html)。

| 事件 | 怎么读 |
| --- | --- |
| `19/mode/1` → `8/2/8` → `8/3/18` | 按下通过，接着是 T08、T18。mode 2 是 SHOT，3 是 DIRECT。继续找 `9/4/0` 快门请求和照片。 |
| `17/16/b` → `17/12/b` | 第一列行号请求和后续录像状态。前者从 0 开始，后者是组合值，按查看器解码。 |
| `12/26/1…6` | 后台首次运行、静态取景就绪、首次半按、开始读壁纸、读取返回、肩屏首次常规提交。 |
| `18/7/b` | 肩屏普通刷新返回零，对照关机前后的实际显示。 |

**读例**　0.26.03 会话 621 有行号 4 和 5，机主仍见 4K60。后续 BB658–659 记录里出现 `0 → 1 → 2 → 3 → 4 → 5 → 0`，随后 `17/12/34226` 解出普通 UHD、帧率代码 6。下次要把最后一次 OK、重进菜单的行号、红色计时和同次保存的 MOV 对上。详见[现场记录](../FIELD.md)。

新增事件时，先定义版本、字段和单位，更新 C 写入、查看器解析与文案、模拟输入和导出测试。用旧版样例验证旧日志仍能读，原始照片和日志留在本机。

<a id="tests"></a>
## 9　按修改范围运行测试

**查看器、肩屏像素**　使用[第 1 节](#tools)两条 Node 命令。[查看器测试](../gfx-pro/blackbox/viewer/verify.cjs) 运行 HTML 中实际的解析脚本。[像素测试](../gfx-pro/field2603/art/test-panel.cjs) 覆盖单色渲染、反色和数据布局。

**照片分析**　在仓库根目录创建开发环境。已有 .venv 时从第二行开始。分析脚本默认使用合成画面。

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r tests/requirements.txt
.\.venv\Scripts\python.exe -B -X utf8 gfx-pro/field18/analysis/analysis_check.py
```

**触拍状态机**　使用带 C 标准库的本机 Clang 编译 [tests/touch.c](../tests/touch.c)。输入从 `tc_guard()` 给出判断后开始，实机触点条件还需现场记录。

```powershell
clang -std=c11 tests/touch.c -o tests/touch.exe
if ($LASTEXITCODE -eq 0) { .\tests\touch.exe }
```

**当前构建的 ARM 测试**　先完成构建，在同一个 PowerShell 窗口运行[第 3 节](#pipeline)的 `$job` 片段，确认目录就是本轮，再使用上面的 .venv。

```powershell
.\.venv\Scripts\python.exe -m pip install unicorn==2.1.4
foreach ($name in 'image','panel','startup') {
    .\.venv\Scripts\python.exe -B -X utf8 "gfx-pro/field2603/test_$name.py" --job $job.Name
    if ($LASTEXITCODE) { throw "Failed $name" }
}
```

[image](../gfx-pro/field2603/test_image.py) 检查镜像中的胶片和跟踪逻辑，[panel](../gfx-pro/field2603/test_panel.py) 检查肩屏路径，[startup](../gfx-pro/field2603/test_startup.py) 检查启动事件和按需工作。`test_gallery.py`、`test_sky.py`、`test_view.py` 等历史对比脚本还需要旧作业或本地素材。报告中列出实际运行的脚本、结果和所用版本。

<a id="pr"></a>
## 10　提交第一项改动

到[任务列表](https://github.com/yupia1337-crypto/gfx100s-pro/issues)留言，写出要解决的现象和可检查的结果。使用自己的 GitHub 分支。若从第 1 节克隆了主库且准备提交到个人 Fork，先在 GitHub 点 Fork，再将下方 YOUR-ACCOUNT 换成自己的账号。已从个人 Fork 克隆的读者跳过这一步。

```powershell
git remote rename origin upstream
git remote add origin "https://github.com/YOUR-ACCOUNT/gfx100s-pro.git"
```

以肩屏练习为例，先看 `git diff -- tooling/resources.py`，再只提交这次编辑的源文件。做其他任务时改成对应路径和说明。

```powershell
git status --short
git add -- tooling/resources.py
git diff --cached --check
git diff --cached --stat
git commit -m "Move the wallpaper sun up 14 pixels"
git push -u origin HEAD
```

从个人分支向本项目 main 发起 Pull Request，写明所关联的问题、改动入口、复现步骤、运行过的测试和仍缺的机身观察。附上小图或脱敏日志片段。保留引入代码的作者、原项目、许可和改动范围，见[作者与来源](../CREDITS.md)及[贡献指南](../CONTRIBUTING.md)。DAT、卡包、原始日志和个人素材留在本地。
