# 一键解包原厂固件

[English](UNPACK.md) · [首页](../README.zh-CN.md) · [研究记录](RESEARCH.zh-CN.md) · [开发手册](DEVELOPER.zh-CN.md) · [制作 SD 卡包](BUILD.zh-CN.md)

**第一代 GFX100S · 原厂 2.13 · Windows 10/11 x64**。想复用之前研究中的原厂内存布局，从 `ram.bin` 开始。想单独看某个模块，打开 `regions.csv` 找到对应文件。整个过程在电脑上完成。

## 1　准备、运行、找到结果

1. [下载源码 ZIP](https://github.com/yupia1337-crypto/gfx100s-pro/archive/refs/heads/main.zip)，右键选“全部解压”。为工具和一轮输出预留约 300 MB。每次再解包会新增约 162 MB。
2. 从[富士官网](https://www.fujifilm-x.com/global/support/download/firmware/cameras/gfx100s/)下载第一代 GFX100S 的 2.13，将 `GXUP0004.DAT` 放到解压后的 `inputs` 文件夹。已经放过的可以直接复用。
3. 返回上一层，双击 **Unpack.cmd**。首次自动准备便携 Python 3.14.6，与 Build.cmd 共用缓存。解包只用 Python 标准库，后续可以离线运行。
4. 看到 **Unpacked / 解包完成**，打开这行显示的目录。先用 Excel 打开 `regions.csv`，或用 VS Code 打开 `manifest.json`。每轮使用独立目录。

```text
gfx100s-pro-main/
├── Unpack.cmd
├── inputs/GXUP0004.DAT
└── output/unpack/2.13/run-…/
    ├── ram.bin
    ├── header.bin
    ├── payload.bin
    ├── regions.csv
    ├── manifest.json
    └── regions/             (10 × .bin)
```

如果窗口提示检查固件，打开资源管理器的“查看 → 文件扩展名”，核对文件名和机型版本。首次下载中断会自动重试，网络恢复后也可以再次双击。已有完整 Python 3.10 或更高版本的开发者可直接运行 `python -B -X utf8 tools/unpack.py`。

## 2　五个主文件

| 文件 | 内容和用法 |
| --- | --- |
| `ram.bin` | 73,842,688 字节。按项目的原厂 RAM 布局重建，文件偏移对应 RAM 偏移。用于原厂基线、历史分析脚本和整段对照。运行期间才产生的状态要另看 BB 日志。 |
| `header.bin` | 628 字节。解码后容器的开头，供核对头部与主体的分界。 |
| `payload.bin` | 50,196,412 字节。解码后容器去掉头部的完整主体，保留原有间隙、压缩流和填充。按 payload_offset 读取。 |
| `regions.csv` | 一行一个分区。按名字、编码、位置和长度查看，中英文说明在末两列。 |
| `manifest.json` | 脚本用索引，含机型、版本、输入大小、各分区和 5 段 BSS 的起点与长度。BSS 是零初始化空间，按范围表示。 |

## 3　regions 下的十个文件

下面沿用[项目解包器](../camera/packer/dat_unpack.py)里的分区名。raw 表示从已解码容器直接取出，method4 表示经过解压。两类输出都能按原样在 ram.bin 对应区间找到。

| 文件 | 编码 | 展开字节数 | 研究用途 |
| --- | --- | ---: | --- |
| `loader-sync.bin` | raw | 262,144 | 加载与同步数据，核对内存镜像的起始布局。 |
| `section-table.bin` | raw | 1,024 | 原厂分区目录，用于和解包器的区域定义对照。 |
| `kernel0.bin` | raw | 112,224 | 内核段，配合 manifest 内同名 BSS 了解它的内存范围。 |
| `resources1.bin` | method4 | 6,797,480 | 第一组资源的展开内容，适合按已知资源位置切片。 |
| `resources2.bin` | raw | 671,421 | 第二组资源，可对照主体中的连续原始区域。 |
| `module3.bin` | raw | 149,888 | 模块 3，对照 module3 的加载范围与零初始化区。 |
| `module4.bin` | raw | 149,888 | 模块 4，与模块 3 长度相同，按各自的 ram_offset 区分。 |
| `section5.bin` | method4 | 8,389,100 | 第 5 段，按 section5 的实际长度读取，另查其 BSS。 |
| `section6.bin` | method4 | 10,248,192 | 第 6 段，用于单独查看该段内的数据和代码布局。 |
| `overlays.bin` | method4 | 10,981,376 | 覆盖段集合，按相对位置查看其中的数据。 |

这些名称描述分区边界。要找已确认的菜单、胶片、录像和肩屏功能，按[功能映射表](RESEARCH.zh-CN.md#map)里的源码和日志入口继续。

## 4　读表实例与复验

以 resources1 为例。`dat_offset` 对应原始 DAT 的位置，`payload_offset = dat_offset − 628`。在主体中，预留的 `slot_bytes` 是 3,538,944 字节，实际流 `stored_bytes` 占 3,493,331 字节。解压后的 `decoded_bytes` 为 6,797,480，从 `ram_offset` 1,966,080 开始。`max_decoded_bytes` 是布局容量上限。导出的分区文件只含实际展开内容。

从仓库根目录打开 PowerShell。第一行用于自动运行，第二行复验最新完成的导出。可以在第二行末尾追加带引号的 run 目录路径来指定旧作业。

```powershell
.\Unpack.cmd --no-pause
.\.tools\python-3.14.6\python.exe -B -X utf8 tests/test_unpack.py
```

[复验脚本](../tests/test_unpack.py)用头部和主体还原原始输入，逐段从主体重新读取、解压，与各分区文件及 RAM 切片对照，再核对 CSV、JSON 和 BSS。看到 `PASS` 即完成。[导出代码](../tools/unpack.py)复用 Yuting Xu 移植自 Jake Teton-Landis 的 fujimod 解包实现。[作者与来源](../CREDITS.md)

**其他研究文件从哪里来**　要得到带 GFX PRO 的 FFBOOT.BIN、FFINIT.BIN、ELF 和整合报告，运行 [Build.cmd](BUILD.zh-CN.md)。历史模拟环境的 64 MiB `nor-flash.bin` 和 `boot-rom.bin` 来自[模拟器发行包](https://github.com/moeKiwiSAMA/gfx100s-emulator/releases)。现场 BB、GP、照片和录像来自机身。原厂解包结果保存在本机 output 下。
