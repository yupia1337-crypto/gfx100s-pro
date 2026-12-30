# Authors and sources · 作者与来源

[English](README.md) · [简体中文](README.zh-CN.md)

**GFX PRO · [yupia1337-crypto](https://github.com/yupia1337-crypto)**  
Integration and modifications through 2026-12-30 include the GFX PRO menu, color controls, touch shutter, top LCD handling, BB/GP logging, desktop tools and tests. The people listed below authored or inspired the work indicated. They do not endorse this build.

本项目截至 2026-12-30 的整合与修改包括 GFX PRO 菜单、色彩控制、触拍、肩屏显示、BB/GP 日志、电脑工具和测试。下列署名按实际来源区分，未代表原作者为本版背书。

## Camera code · 机身代码

| Author and project / 原作者与项目 | Contribution / 借鉴范围 |
| --- | --- |
| **Yuting Xu** · [YutingXu/GFX100SFirmwarePatch](https://github.com/YutingXu/GFX100SFirmwarePatch) | Base of the [camera application](camera/payload/src) and Python assembly helpers. Native menus, image processing, LUTs and card I/O. GFX PRO extends these paths. See the original [NOTICE](camera/NOTICE.md). 机身应用与装配工具基础，包括原生菜单、图像处理、色表和读卡。 |
| **YuYue1208** · [GFX Cinema v14.4.0](https://github.com/YuYue1208/gfx-cinema-firmware/tree/v14.4.0/gfx100s) | The local integration uses RA/FC, dual-engine video, F-Log2C, high-rate and AF fusion modules. See the [module list](gfx-pro/field2603/integrate.py). 本地装配采用以上模块和打包接口，仓库未分发其二进制模块。 |
| **xlxsui / liweijin** · [gfx100s-firmware](https://github.com/xlxsui/gfx100s-firmware) · [fuji-xp4-face](https://github.com/xlxsui/fuji-xp4-face) | R34 comparison build and AF5 RC4 used through the [focus adapter](gfx-pro/field2603/focus.c). Earlier eye-search work is also credited in Yuting Xu’s notice. R34 对照版本、AF5 对接和上游眼部搜索研究。 |
| **Jake Teton-Landis, byxk, fr0styx and contributors** · [fujimod](https://github.com/justjake/fujimod) / [OpenFugaku](https://github.com/openfugaku/openfugaku-tools) | Loader, early indicator, fast card reading and firmware format work inherited through the upstream projects. 上游沿用的加载、指示灯、快速读卡和格式处理工作。 |
| **johnborillo and xt3-cfw contributors** · [xt3-cfw](https://github.com/johnborillo/xt3-cfw) | Earlier fast-read design credited by fujimod and Yuting Xu. The MIT notice is retained [here](camera/NOTICE.md#xt3-cfw). 上游快速读卡设计来源，保留 MIT 声明。 |

## Research and earlier comparisons · 研究与历史对照

- R34 credits [DearShokaku](https://github.com/xlxsui/gfx100s-firmware/pull/1) for video readout and buffers, [irves3h](https://github.com/xlxsui/fuji-xp4-face/pull/2) for grid search, and [joker08267](https://github.com/xlxsui/gfx100s-firmware/pull/5) for crop and R2 Lite. R34 分别致谢以上作者的录像读出与缓冲、网格搜索、数码裁切与 R2 Lite 工作。
- [joker08267/gfx100s-v21-all-in-one](https://github.com/joker08267/gfx100s-v21-all-in-one) and [lens adapter edition](https://github.com/joker08267/gfx100s-lens-adapter-edition) were earlier reference builds. [kevin-hoomes/GFX100S-3000LUT](https://github.com/kevin-hoomes/GFX100S-3000LUT) was a reference for card LUT organization. 早期整合版、转接版和多目录色表方案用于对照。
- [moeKiwiSAMA/gfx100s-emulator](https://github.com/moeKiwiSAMA/gfx100s-emulator), [OCF archive](https://github.com/ocf-archive/fujifilm-gfx100s-firmware-tools) and [iampaulc/open-camera-firmware](https://github.com/iampaulc/open-camera-firmware) informed offline checks and research. 模拟器与归档资料帮助核对机身行为和版本标注。

## Color and desktop tools · 色彩与桌面工具

**Film simulations from GlassMeter by Glass Works (glass-works.ai)** · [TrondW/glassmeter-film-looks](https://github.com/TrondW/glassmeter-film-looks) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) · [license text](licenses/GlassMeter.txt). The Portra 400, Gold 200, CineStill 800T and Superia X-TRA 400 looks were renamed, reformatted, resampled and packed as 16³ RGB8 tables (indices 0, 1, 2 and 4). Section 4.4 also informed the desktop halation approximation. 四款风格经过改名、格式调整、重采样和压缩，桌面红晕算法参考该项目第 4.4 节。

**Gabriel Hagui dos Santos © 2026** · [GHagui/emulsion-luts](https://github.com/GHagui/emulsion-luts) · [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) · [LUT notice](licenses/Emulsion.md). Vision3 500T + 2383 was converted from Rec.709 gamma 2.4 to sRGB, renamed, resampled and packed as RGB8 (index 3). This adapted LUT remains CC BY-SA 4.0. 第四张色表经过色域与传递曲线转换、改名、重采样和压缩，改编数据沿用相同许可。

The five arrays in [gfxp_ram_tables.inc](camera/payload/src/gfxp_ram_tables.inc) retain those data licenses. See [generation code](gfx-pro/lut/overlay.py). 以上数据许可适用于五组色表，程序代码与数据分开授权。

[Studio](studio/looks.py) uses **rmanalan’s [sLUTy](https://github.com/rmanalan/sluty)** for color fitting and interpolation and **sohan-shingade’s [FujiLUT](https://github.com/sohan-shingade/fujiLUT)** for tone, saturation and white balance. 电脑端用这两个项目进行色彩拟合、插值和调色，外部依赖源码未打包。

## Windows build · Windows 构建

- [Camera builder](camera/patch.py) adapted from Yuting Xu’s build scripts for the resident application. [Menu tracing](camera/tools/trace_menu_text.py) and loader input checks retain the upstream implementation. 机身编译入口沿用 Yuting Xu 的实现，保留菜单检查和加载资源检查。
- [Cinema build library](gfx-pro/field25/cinema/src/gfx_sd) from YuYue1208 v14.4.0, [GPL v2](gfx-pro/field25/cinema/LICENSE). See the [FujiMod license](gfx-pro/field25/cinema/FUJIMOD-LICENSE). 首次构建从上游下载配套数据。
- [AF5 source and embedded parameters](gfx-pro/field25/r34/gfx100s-firmware-main/src/face_detection/af5) and the ELF reader are from xlxsui R34, including the R2 Lite work credited above. [License](gfx-pro/field25/r34/gfx100s-firmware-main/LICENSE). AF5 源码、内嵌参数和 ELF 读取函数保留上游许可。
- [Public resources](tooling/resources.py) generate new top LCD scenes and a sample Y25 look. [Card tables](resources/looks) are project grades from the 0.12.00–0.23.08 series. 公开版使用本项目生成的山景、Y25 示例及历版调色表。

## Notices · 许可说明

GFX PRO camera code and its derivatives use [GPL-2.0-only](LICENSE). Keep existing file headers and the [upstream notice](camera/NOTICE.md), including its notes on fonts and model provenance. The upstream notice describes the original project and its own build inputs. Fujifilm firmware, full subject models and private gallery images stay outside the repository. Product and film names belong to their respective owners.

机身代码及其衍生实现沿用 GPL-2.0-only。请保留文件头、上游声明和其中的字形及模型来源说明。上游说明中的构建输入对应原项目。原厂固件、独立主体识别模型和个人图库保留在仓库外。产品与胶片名称归各自权利人所有。

If a credit is missing or inaccurate, please [open an issue](https://github.com/yupia1337-crypto/gfx100s-pro/issues/new) with the source and relevant file. 如有署名遗漏或归属不准确，请附上来源及对应文件。
