# Contributing · 参与开发

[Open tasks / 任务列表](FIELD.md) · [Issues](https://github.com/yupia1337-crypto/gfx100s-pro/issues) · [Authors / 署名](CREDITS.md)

Pick one question. Leave a comment with the version, the part you want to investigate and what observation would change your conclusion. PRs, small reproductions, translations and anonymized measurements are welcome in English or Chinese.

请选一个问题，在 Issue 里写下版本、想查的环节和能改变判断的观察。欢迎提交小范围修复、复现用例、翻译或脱敏测量数据。中文和英文都可以。

## Offline checks · 离线检查

The [quick start](README.md#run-offline) runs the BB/GP reader, panel pixel tests and synthetic RGB analysis. Node.js 24 needs no npm installation. Python checks need NumPy and Pillow. Use the synthetic inputs by default. The optional archive checks depend on local photographs and are outside this distribution.

[快速开始](README.zh-CN.md#运行离线检查)包含日志、肩屏像素和合成 RGB 画面测试。Node.js 24 无需安装 npm 依赖，Python 脚本使用 NumPy 和 Pillow。默认运行合成用例，历史照片专项依赖未发布的本地样片。

<a id="touch-test"></a>
## Touch test · 触拍状态机

With Clang on a host with a C library, run from the repository root.  
在带 C 标准库的 Clang 环境中，从仓库根目录运行。

```sh
clang -std=c11 tests/touch.c -o tests/touch
./tests/touch
```

This calls the real [state machine](camera/payload/src/gfxp_touch.h) with synthetic samples. It tests rejected taps, repeated contacts, cancellation, a single DIRECT press/release and SHOT focus confirmation. It starts after [tc_guard](camera/payload/src/gfxp_touch.inc) has supplied its decision. A passing run cannot resolve T18 on the camera.

测试使用合成输入调用实际状态机，覆盖拒绝、重放、取消、直拍按下与释放，以及合焦确认。测试从收到 tc_guard 的判定开始。排查 T18 还需要区分上游各个拒绝条件。

<a id="scope"></a>
## Source scope · 源码范围

- **Camera** · [camera/](camera) is the assembled 0.26.03 application source with selected build helpers. Local changes to Yuting Xu’s base through 2026-12-30 cover native menus, color, recording diagnostics, focus, top LCD, touch and event logs. The [versioned scripts](gfx-pro/field2603) describe the local build and its regression fixtures. They expect a previous 0.26.02 job, official 2.13 input, generated headers, Cinema v14.4.0 modules, R34 AF5 sources, toolchains and local assets. The checkout does not reconstruct the SD image. The older scripts preserve their original paths for review.
- **机身** · 公开的是 0.26.03 装配后的应用源码和部分构建工具。基于 Yuting Xu 工程的修改截至 2026-12-30，涉及菜单、色彩、录像诊断、对焦、肩屏、触拍及事件记录。版本脚本和原有回归夹具依赖 0.26.02 作业、原厂 2.13 输入、生成头文件、Cinema v14.4.0 模块、R34 AF5 源码、工具链和本地素材。仓库未提供完整制卡环境。
- **Desktop** · [Studio](studio) is Windows application source from a separate release series. It uses PySide6, a locally built image library, the [color dependencies](CREDITS.md), and Windows device services. The local card label is replaced with a demo value. The shoulder editor templates omit source pictures and layouts. Treat these files as code for review. The standalone log viewer works without Studio.
- **电脑端** · Studio 是独立版本的 Windows 应用源码，依赖 PySide6、本地编译的图像库、外部色彩工具与 Windows 设备服务。测试卡卷标已换成示例值。肩屏编辑器模板未附原图和本机布局。离线日志查看器可以独立运行。

## Evidence and privacy · 证据与隐私

1. Describe the expected and observed behavior, model, stock version, GFX PRO version and mode. Separate a simulation, camera observation, saved file and event trace.  
   写清预期、现象、机型、原厂版本、项目版本和模式。区分模拟、机身观察、成片和事件记录。
2. For a PR, link the issue, explain what changed and give the exact checks and any remaining failures. Preserve existing checks, author notices and data licenses.  
   PR 请关联 Issue，说明改动、实际检查和未解决项。保留原有判定条件、作者声明和数据许可。
3. Never upload camera firmware, boot files, full logs, serial numbers, GPS metadata or private photos. Use minimal redacted examples. Stop if the camera hangs or card activity becomes abnormal.  
   请勿上传固件、启动文件、完整日志、序列号、GPS 信息或私人照片。只附必要的脱敏片段。死机或异常写卡时请停止复现。
