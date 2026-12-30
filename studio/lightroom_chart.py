"""Lightroom round-trip. Sample each of 33³ colors directly in the rendered TIFF."""
from io import BytesIO
from pathlib import Path
import os
import tempfile

import numpy as np
from PIL import ImageCms
import tifffile

import looks as L
from import_looks import Imported

PATCH = 4
SIDE = 6 * L.SIZE * PATCH
REPEAT = [0, 16, 32]


def write(path):
    path = Path(path)
    if path.suffix.lower() not in ('.tif', '.tiff'):
        raise ValueError('请选择 TIFF 文件名。')
    if path.exists():
        raise ValueError('请为中性色卡选择新文件名，保留旧文件。')
    tiles = L.GRID.reshape(33,33,33,3)
    # Mirrored repeats detect rotation, accidental resizes and spatial edits.
    tiles = np.concatenate([tiles, tiles[REPEAT,:,::-1]])
    grid = tiles.reshape(6,6,33,33,3).transpose(0,2,1,3,4).reshape(198,198,3)
    pixels = np.repeat(np.repeat(grid,PATCH,axis=0),PATCH,axis=1)
    profile = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix='.tmp') as stream:
        tmp = Path(stream.name)
    try:
        tifffile.imwrite(tmp, np.rint(pixels*65535).astype('uint16'),
                         photometric='rgb', iccprofile=profile, metadata=None)
        os.rename(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def read(path):
    path = Path(path)
    if path.suffix.lower() not in ('.tif','.tiff') or path.stat().st_size>32*1024**2:
        raise ValueError('需要 32 MiB 内的 TIFF 色卡。')
    with tifffile.TiffFile(path) as tif:
        page = tif.pages[0]
        if (len(tif.pages)!=1 or page.shape!=(SIDE,SIDE,3) or page.dtype!=np.uint16
                or page.photometric!=2 or page.planarconfig!=1
                or page.tags.valueof('Orientation',1)!=1):
            raise ValueError(f'需要原方向 {SIDE} × {SIDE}、单层 16 位 RGB TIFF。请关闭裁切与缩放。')
        profile = page.tags.valueof(34675)
        if not profile:
            raise ValueError('请嵌入 sRGB ICC 配置文件。')
        desc = ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(BytesIO(profile)))
        if 'srgb' not in desc.lower() or 'linear' in desc.lower():
            raise ValueError('请将色卡导出为标准 sRGB，检查 ICC 配置文件。')
        pixels = page.asarray().astype('f')/65535
    blocks = pixels.reshape(198,PATCH,198,PATCH,3)[:,1:3,:,1:3]
    if np.max(np.ptp(blocks,axis=(1,3)))>0.012:
        raise ValueError('色块内部不均匀。请关闭颗粒、锐化、缩放等处理。')
    samples = blocks.mean(axis=(1,3))
    tiles = samples.reshape(6,33,6,33,3).transpose(0,2,1,3,4).reshape(36,33,33,3)
    delta = np.abs(tiles[REPEAT]-tiles[33:,:,::-1]).max()
    if delta>0.012:
        raise ValueError('重复色块不一致。请检查色卡方向，关闭暗角、局部或自适应调整。')
    table = tiles[:33].reshape(-1,3)
    if np.ptp(table,axis=0).max()<.01:
        raise ValueError('色卡几乎无变化，请核对曝光。')
    report = f'Lightroom 色卡 · 33³ sRGB 实测采样。重复色块最大通道差 {delta:.5f}。'
    if np.max(abs(table-L.GRID))<.001:
        report += '\n接近中性。请确认已应用预设并选中 Lightroom 的导出文件。'
    report += '\n仅保留逐像素全局调色。请用同一张照片对照 Lightroom 导出结果。'
    return Imported(table, 'Lightroom chart - rendered sRGB', report)

