# GFX PRO · 富士 GFX100S

[English](README.md) · **简体中文** · [实测记录](FIELD.md) · [参与协作](https://github.com/yupia1337-crypto/gfx100s-pro/issues) · [作者与来源](CREDITS.md)

这是为**第一代富士 GFX100S、原厂固件 2.13** 开发的独立项目。机身端把胶片滚动预览、自定义色表、触摸操作、肩屏显示和实验性录像模式放进同一套菜单。电脑端用来对照取景画面、机身事件和实际保存的照片或视频。

**0.26.03 · 实验版源码**  
本机构建和离线检查通过，已写入测试卡，机身效果待验收。机主在 **0.26.00** 确认胶片滚动预览和菜单触控可用，同版触屏快门、关机后肩屏留图失败。

仓库提供可编辑源码和离线测试。原厂固件、启动文件、私人照片、个人预设和部署归档未公开。相机构建还依赖外部模块和历次本机构建目录。新克隆可运行下方离线检查，目前没有可直接装机的发行包。项目与富士官方无隶属关系，适用机型仅限初代 GFX100S。

## 最需要帮忙的地方

| 功能 | 已知情况 | 欢迎参与 |
| --- | --- | --- |
| [触屏快门](https://github.com/yupia1337-crypto/gfx100s-pro/issues/1) | 0.26.02 有三次按下通过初筛，随后都报 T18。 | 区分正常抬指、触点变化和手势取消。 |
| [普通 4K](https://github.com/yupia1337-crypto/gfx100s-pro/issues/2) 与 [Open Gate](https://github.com/yupia1337-crypto/gfx100s-pro/issues/3) | 原厂普通 4K 也曾未起录。I.Q. 中的指引只显示说明。 | 先确认一段可用的原厂短片，再分开核对原厂菜单选中、正计时和 MOV 成片。 |
| [关机肩屏](https://github.com/yupia1337-crypto/gfx100s-pro/issues/4) | 有普通刷新记录，机主观察到关机后壁纸消失。 | 检查最后一次屏幕提交，保留关机阶段停止写卡的约束。 |
| [照片效果](https://github.com/yupia1337-crypto/gfx100s-pro/issues/5) | 旧版滚动预览已通过。 | 用固定场景对照取景、确认后保留和机内 JPEG。 |

也欢迎参与[启动耗时分析](https://github.com/yupia1337-crypto/gfx100s-pro/issues/6)、[AF5 对焦复核](https://github.com/yupia1337-crypto/gfx100s-pro/issues/7)和[查看器英文适配](https://github.com/yupia1337-crypto/gfx100s-pro/issues/8)。**没有相机也能参与。** 查看器附带模拟数据，欢迎用中文或英文在 Issue 留言认领，或者直接提交一项小改动。[贡献指南](CONTRIBUTING.md)

## 运行离线检查

在仓库根目录运行。前两条只需 Node.js 24，后两条建议在 Python 虚拟环境中运行。

```sh
node gfx-pro/blackbox/viewer/verify.cjs
node gfx-pro/field2603/art/test-panel.cjs
python -m pip install -r tests/requirements.txt
python -B -X utf8 gfx-pro/field18/analysis/analysis_check.py
```

下载后在本地打开[黑匣子查看器](gfx-pro/blackbox/viewer/黑匣子.html)，可用[模拟样例](gfx-pro/blackbox/writer/sample)查看事件。另有直接调用触拍状态机的[电脑端 C 测试](CONTRIBUTING.md#touch-test)。

## 源码入口

- [机身应用](camera/payload/src)来自 0.26.03 的装配源码，可从[触拍](camera/payload/src/gfxp_touch.inc)、[色表](camera/payload/src/gfxp_lut.inc)、[光效](camera/payload/src/gfxp_hdf.c)和[肩屏](camera/payload/src/gfxp_panel.h)开始阅读。
- [整合代码](gfx-pro/field2603)与[基础布局](gfx-pro/field26)说明各功能如何组合。源码树包含部分未启用模块。
- [GFX Camera Studio](studio/manager23)、[颜色工具](studio)和[取景分析](gfx-pro/field18/analysis)分别保留了桌面端实现。[源码依赖](CONTRIBUTING.md#scope)

## 致谢

感谢 [Yuting Xu](https://github.com/YutingXu/GFX100SFirmwarePatch) · [YuYue1208](https://github.com/YuYue1208/gfx-cinema-firmware) · [xlxsui / liweijin](https://github.com/xlxsui/gfx100s-firmware) · [Jake Teton-Landis & OpenFugaku](https://github.com/openfugaku/openfugaku-tools) 提供的基础工作，也感谢记录真机表现的开发者。[完整作者名单、借鉴范围与数据许可](CREDITS.md) · [GPL-2.0-only](LICENSE)

实验性机身程序存在死机或丢片风险。请保留原始素材备份。如遇黑屏、卡死或异常写卡，请停止复现并保留现场。
