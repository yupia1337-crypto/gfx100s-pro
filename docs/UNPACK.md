# Unpack the stock firmware in one click

[简体中文](UNPACK.zh-CN.md) · [Home](../README.md) · [Research](RESEARCH.md) · [Developer manual](DEVELOPER.md) · [Build an SD package](BUILD.md)

**Original GFX100S · Fujifilm 2.13 · Windows 10/11 x64**. Start with `ram.bin` to use the stock memory layout from earlier research. For an individual module, look up its filename in `regions.csv`. Everything runs locally on the PC.

## 1　Prepare, run and find the result

1. [Download the source ZIP](https://github.com/yupia1337-crypto/gfx100s-pro/archive/refs/heads/main.zip) and choose **Extract All**. Allow about 300 MB for the tools and first export. Each additional run adds about 162 MB.
2. Get firmware 2.13 for the original GFX100S from [Fujifilm](https://www.fujifilm-x.com/global/support/download/firmware/cameras/gfx100s/). Put `GXUP0004.DAT` in the extracted `inputs` folder. You can reuse the copy from a previous build.
3. Go back one level and double-click **Unpack.cmd**. The first run prepares portable Python 3.14.6 and shares the cache with Build.cmd. Unpacking uses the standard library alone. Subsequent runs work offline.
4. Open the directory printed after **Unpacked / 解包完成**. Start with `regions.csv` in Excel or `manifest.json` in VS Code. Each run gets a new directory.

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

If asked to check the firmware, enable **File name extensions** in Explorer and check the model, version and filename. The first download retries automatically. You can also double-click again when connectivity returns. With an existing Python 3.10 or later, run `python -B -X utf8 tools/unpack.py` directly.

## 2　Five main files

| File | Contents and use |
| --- | --- |
| `ram.bin` | 73,842,688 bytes. Stock RAM reconstructed in the project’s layout. File offsets correspond to RAM offsets. Use it for baseline comparisons and earlier analysis scripts. BB logs capture runtime observations. |
| `header.bin` | 628 bytes. The beginning of the decoded container, useful for locating the payload boundary. |
| `payload.bin` | 50,196,412 bytes. The decoded body after the header, including gaps, compressed streams and padding. Read at payload_offset. |
| `regions.csv` | One row per region. Inspect names, encodings, positions and sizes. The last two columns explain each row in English and Chinese. |
| `manifest.json` | Machine-readable model, version, input size, regions and five BSS ranges. Zero-initialized storage is represented by its start and length. |

## 3　The ten files in regions

Names follow the [project decoder](../camera/packer/dat_unpack.py). Raw regions come straight from the decoded container. Method4 regions are decompressed. Both types match the corresponding ranges in ram.bin.

| File | Encoding | Decoded bytes | Research use |
| --- | --- | ---: | --- |
| `loader-sync.bin` | raw | 262,144 | Loader and synchronization data at the beginning of the memory image. |
| `section-table.bin` | raw | 1,024 | Stock section directory for comparison with the decoder’s region definitions. |
| `kernel0.bin` | raw | 112,224 | Kernel segment. Pair with the kernel0 BSS entry to study its memory footprint. |
| `resources1.bin` | method4 | 6,797,480 | First resource bank, expanded for slicing at known resource offsets. |
| `resources2.bin` | raw | 671,421 | Second resource bank for comparison with its contiguous payload range. |
| `module3.bin` | raw | 149,888 | Module 3. Pair with the module3 load range and zero-initialized area. |
| `module4.bin` | raw | 149,888 | Module 4. Same length as module 3, with its own ram_offset. |
| `section5.bin` | method4 | 8,389,100 | Section 5. Use its actual decoded length and consult its BSS separately. |
| `section6.bin` | method4 | 10,248,192 | Section 6 for studying the layout of data and code within this region. |
| `overlays.bin` | method4 | 10,981,376 | Overlay bank for examining data at offsets relative to this region. |

These names describe region boundaries. For menu, film, movie and panel behavior, follow the source and log references in the [feature map](RESEARCH.md#map).

## 4　Read the index and verify the export

For resources1, `dat_offset` is the position in the original DAT and `payload_offset = dat_offset − 628`. The reserved `slot_bytes` is 3,538,944 bytes and the stream uses 3,493,331 `stored_bytes`. After decompression, 6,797,480 `decoded_bytes` begin at `ram_offset` 1,966,080. The layout capacity is `max_decoded_bytes`. Each region file contains only its actual decoded content.

In PowerShell at the repository root, the first command runs unattended. The second checks the latest completed export. Append a quoted run directory to the second line to check a specific job.

```powershell
.\Unpack.cmd --no-pause
.\.tools\python-3.14.6\python.exe -B -X utf8 tests/test_unpack.py
```

The [verification script](../tests/test_unpack.py) reconstructs the original input from header and payload, reads and expands the regions separately, compares each to its file and RAM slice, then checks CSV, JSON and BSS. Look for `PASS`. The [exporter](../tools/unpack.py) reuses Yuting Xu’s port of the fujimod decoder by Jake Teton-Landis. [Credits](../CREDITS.md)

**Where the other files come from**　Run [Build.cmd](BUILD.md) for GFX PRO FFBOOT.BIN, FFINIT.BIN, ELF files and integration reports. The historical 64 MiB `nor-flash.bin` and `boot-rom.bin` came from the [emulator distribution](https://github.com/moeKiwiSAMA/gfx100s-emulator/releases). Field BB, GP, photos and clips come from the camera. Stock exports stay in your local output directory.
