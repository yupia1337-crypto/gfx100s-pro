# 在 Windows 上一键构建 GFX PRO

[English](BUILD.md) · [项目首页](../README.zh-CN.md) · [参与开发](../CONTRIBUTING.md) · [图文使用教程](USER.zh-CN.md) · [开发手册](DEVELOPER.zh-CN.md) · [一键解包与文件说明](UNPACK.zh-CN.md)

**富士初代 GFX100S · 原厂固件 2.13 · GFX PRO 0.26.03**

## 第一次构建

1. 在 Windows 10 或 11 的 64 位电脑上[下载源码 ZIP](https://github.com/yupia1337-crypto/gfx100s-pro/archive/refs/heads/main.zip)，解压到本机 NTFS 磁盘，预留约 2 GB 空间。
2. 打开[富士 GFX100S 官方固件页](https://www.fujifilm-x.com/global/support/download/firmware/cameras/gfx100s/)，下载 **2.13** 版原厂固件 **GXUP0004.DAT**，放入解压后的 **inputs** 文件夹。
3. 双击 **Build.cmd**，等待下载和编译完成。看到 **完整回读通过** 后，窗口末尾的「构建目录」指向本次生成的 **card** 目录。

```text
gfx100s-pro-main/
├── Build.cmd
├── inputs/
│   └── GXUP0004.DAT
├── camera/
└── gfx-pro/
```

首次运行下载约 795 MB。脚本使用 Windows 自带的 curl 和 tar 准备便携版 Python，再下载 LLVM 和相机模块。原厂固件始终在本机处理。后续构建复用缓存，可以离线运行。构建结果保存在电脑里，全程无需连接相机或插卡。

## 在哪里找构建结果

```text
output/0.26.03/run-<date>-<time>-<id>/
├── card/
│   ├── FFBOOT.BIN
│   ├── FFINIT.BIN
│   ├── GFXWALL.BIN, GFXW02.BIN … GFXW15.BIN
│   ├── LUTS/
│   ├── GFXLOG/
│   └── GFXBOX/
├── integration.json
├── kit/
└── af5/
```

请将同一次生成的 **FFBOOT.BIN**、**FFINIT.BIN** 和配套资源放在一起。公开版提供 17 个色表文件、15 张程序生成的山景肩屏图和两个日志标记文件。Y25 槽使用蓝天调色示例，机主的私人预设和原图库保留在本地。

每次运行都会创建新目录。**integration.json** 记录六个 Cinema 模块、应用注册信息和打包回读结果。**hardware** 字段单独记录实机验收状态。开发者可以在 **kit** 和 **af5** 查看中间产物。

## 开发工具

| 工具 | 用途 | 如何准备 |
| --- | --- | --- |
| [Python 3.14.6 便携版 x64](https://www.python.org/ftp/python/3.14.6/) | 构建脚本、菜单和镜像装配 | 自动下载到 `.tools/` |
| [Windows Android NDK r27d](https://github.com/android/ndk/wiki/Unsupported-Downloads#r27d) | 用 Clang、LLD 和 LLVM 编译相机 ARMv7 程序 | 自动下载到 `.tools/` |
| [GFX Cinema v14.4.0](https://github.com/YuYue1208/gfx-cinema-firmware/tree/v14.4.0/gfx100s) | 机型配置、录像、对焦、色彩和打包资源 | 自动下载到 `gfx-pro/field25/cinema/vendor/` |
| VS Code 或其他编辑器 | 修改 Python、C 源码 | 按需安装 |
| Git 和 Node.js 24 | 提交改动、测试离线查看器 | 按需安装 |

习惯用 PowerShell 的开发者，可以在解压目录运行下面的命令，结束后自动退出。

```powershell
.\Build.cmd --no-pause
```

已有 Windows NDK r27d 时，可先设置 `$env:GFX_NDK = 'C:\tools\android-ndk-r27d'`，把路径改为含有 `source.properties` 的 NDK 根目录。

## 第一次改代码，从哪里开始

先试一个在电脑上就能看到结果的改动。打开 [tooling/resources.py](../tooling/resources.py) 的 `landscape()`，将太阳中心的 `y-66` 改为 `y-52`，再构建一次。用[肩屏预览脚本](../tools/preview.py)将每一轮的 **card/GFXWALL.BIN** 转为同轮 integration.json 旁的 **wallpaper.bmp**，对比两轮图片，太阳会向上移动 14 个像素。脚本使用构建时已下载的 Python。

```powershell
.\.tools\python-3.14.6\python.exe tools\preview.py
```

| 想做什么 | 从这里读起 |
| --- | --- |
| 修改菜单文字 | [菜单定义](../camera/packer/gfxp_page.py)和[原生界面](../camera/payload/src/gfxp_native.inc) |
| 排查触屏快门 | [触拍条件](../camera/payload/src/gfxp_touch.inc)和[触拍状态机](../camera/payload/src/gfxp_touch.h) |
| 修改色彩 | [源色表](../resources/looks)和[色表选择](../camera/payload/src/gfxp_lut.inc) |
| 了解构建流程 | [启动入口](../build.py) → [编译](../gfx-pro/field2603/resident.py) → [合并](../gfx-pro/field2603/integrate.py) → [打包与回读](../gfx-pro/field26/pack.py) |
| 看懂日志 | [离线查看器](../gfx-pro/blackbox/viewer/黑匣子.html)和[模拟样例](../gfx-pro/blackbox/writer/sample) |

## 可选的 ARM 测试

如果电脑已安装常规版 Python 3.14，可在 PowerShell 运行下方命令，用 Unicorn 对最新完成的构建执行镜像、肩屏和启动测试。一键构建使用独立的便携版 Python。

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install unicorn==2.1.4
$job = Get-ChildItem output\0.26.03 -Directory |
    Where-Object { Test-Path (Join-Path $_.FullName 'integration.json') } |
    Sort-Object Name -Descending | Select-Object -First 1
foreach ($name in 'image','panel','startup') {
    .\.venv\Scripts\python.exe -B -X utf8 "gfx-pro/field2603/test_$name.py" --job $job.Name
    if ($LASTEXITCODE) { break }
}
```

实机仍需验证的内容见[现场记录](../FIELD.md)。提交改动时请附源码和测试结果，原厂 DAT 和生成的启动文件留在本地。
