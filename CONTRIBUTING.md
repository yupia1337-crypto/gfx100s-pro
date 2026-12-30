# Contributing · 参与开发

[Developer manual](docs/DEVELOPER.md) · [中文开发手册](docs/DEVELOPER.zh-CN.md) · [Open tasks / 任务列表](FIELD.md) · [Issues](https://github.com/yupia1337-crypto/gfx100s-pro/issues) · [Authors / 署名](CREDITS.md)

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

This calls the real [state machine](camera/payload/src/gfxp_touch.h) with synthetic samples. It tests invalid taps, repeated contacts, cancellation, a single DIRECT press/release and SHOT focus confirmation. Inputs start after [tc_guard](camera/payload/src/gfxp_touch.inc) has supplied its decision. For T18, capture the contact and screen state as well.

测试用合成输入调用实际状态机，覆盖无效触点、重复事件、取消、直拍按下与释放，以及合焦确认。输入从 tc_guard 给出判断后开始。排查 T18 时还需记录触点和界面状态。

<a id="scope"></a>
## Source scope · 源码范围

- **Camera** · [Build on Windows](docs/BUILD.md) with your own 2.13 DAT and [Build.cmd](Build.cmd). Edit [camera/payload/src](camera/payload/src) directly. [build.py](build.py) compiles the current checkout. The image, panel and startup ARM checks use that output. Historical comparison tests reference previous builds and private camera archives.
- **机身** · 按[中文教程](docs/BUILD.zh-CN.md)放入自己的 2.13 固件并运行 [Build.cmd](Build.cmd)。直接修改 [camera/payload/src](camera/payload/src) 中的代码，构建器编译当前源码。镜像、肩屏和启动 ARM 测试使用新产物，历史对比用例另需旧作业和现场归档。
- **Desktop** · [Studio](studio) is Windows application source from a separate release series. It uses PySide6, a locally built image library, the [color dependencies](CREDITS.md), and Windows device services. The local card label is replaced with a demo value. The shoulder editor templates omit source pictures and layouts. Treat these files as code for review. The standalone log viewer works without Studio.
- **电脑端** · Studio 是独立版本的 Windows 应用源码，依赖 PySide6、本地编译的图像库、外部色彩工具与 Windows 设备服务。测试卡卷标已换成示例值。肩屏编辑器模板未附原图和本机布局。离线日志查看器可以独立运行。

## Evidence and privacy · 证据与隐私

1. Describe the expected and observed behavior, model, stock version, GFX PRO version and mode. Separate a simulation, camera observation, saved file and event trace.  
   写清预期、现象、机型、原厂版本、项目版本和模式。区分模拟、机身观察、成片和事件记录。
2. For a PR, link the issue, explain what changed and give the exact checks and any remaining failures. Preserve existing checks, author notices and data licenses.  
   PR 请关联 Issue，说明改动、实际检查和未解决项。保留原有判定条件、作者声明和数据许可。
3. Never upload camera firmware, boot files, full logs, serial numbers, GPS metadata or private photos. Use minimal redacted examples. Stop if the camera hangs or card activity becomes abnormal.  
   请勿上传固件、启动文件、完整日志、序列号、GPS 信息或私人照片。只附必要的脱敏片段。死机或异常写卡时请停止复现。
