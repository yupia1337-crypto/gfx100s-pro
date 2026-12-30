"""Local, RGB-only tools for the six GFX100S menu positions."""
import os
import re
from pathlib import Path
import sys
import tempfile
import time
import numpy as np
from PIL import Image, ImageOps
from scipy.ndimage import gaussian_filter

HOME = Path(__file__).resolve().parent
VENDOR = HOME / 'vendor'
BANK = HOME.parent / 'LUTS'
CARD = HOME.parent / 'camera-lut' / 'card'
sys.path.insert(0, str(VENDOR / 'fujilut'))
from vendor.sluty import core as fit
import transforms as ft

NAMES = ('Portra400', 'KodakGold200', 'Cinestill800T', 'Vision3_500T', 'FujiSuperia', 'MyStyle')
LABELS = ('Portra 400', 'Gold 200', 'CineStill 800T', 'Vision3 500T + 2383', 'Superia X-TRA 400', 'MyStyle')
SIZE = 33
GRID = fit.cube_grid(SIZE).astype(np.float32)
Image.MAX_IMAGE_PIXELS = 135_000_000

_NUMBER = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?')

def numbers(tokens, line):
    if any(len(t)>64 or not _NUMBER.fullmatch(t) for t in tokens):
        raise ValueError(f'第 {line} 行需要有限的十进制数。')
    return list(map(float, tokens))

def cube_source(path):
    """Read a single red-fastest RGB volume, before domain/transfer conversion."""
    path = Path(path)
    if path.stat().st_size > 24 * 1024**2:
        raise ValueError('LUT 文件过大，限 24 MiB。')
    n = None
    count = 0
    seen = set()
    domain = {'DOMAIN_MIN': [0., 0., 0.], 'DOMAIN_MAX': [1., 1., 1.]}
    with path.open(encoding='utf-8-sig') as f:
        for i, line in enumerate(f, 1):
            if len(line)>8192 or '\0' in line:
                raise ValueError(f'第 {i} 行过长或含非法字符。')
            tokens = line.partition('#')[0].strip().split()
            if not tokens:
                continue
            key = tokens[0].upper()
            if key.startswith('LUT_1D'):
                raise ValueError('不支持一维表或混合表，请先烘焙为单个 RGB 三维 LUT。')
            if key in ('TITLE','LUT_3D_SIZE','LUT_3D_INPUT_RANGE',*domain):
                if key in seen or count:
                    raise ValueError(f'第 {i} 行重复或错位的 {key}。')
                seen.add(key)
            if key == 'TITLE' and len(tokens)>1:
                continue
            if key == 'LUT_3D_SIZE' and len(tokens)==2 and re.fullmatch('[0-9]{1,3}',tokens[1]):
                n = int(tokens[1])
                if not 2 <= n <= 65:
                    raise ValueError('支持 2 到 65 阶的三维 .cube。')
                rows = np.empty((n**3,3),dtype=np.float64)
            elif key in domain and len(tokens) == 4:
                domain[key] = numbers(tokens[1:],i)
            elif key == 'LUT_3D_INPUT_RANGE' and len(tokens)==3:
                low, high = numbers(tokens[1:],i)
                domain = {'DOMAIN_MIN':[low]*3,'DOMAIN_MAX':[high]*3}
            elif n and len(tokens) == 3 and count < n**3:
                rows[count] = numbers(tokens,i)
                count += 1
            else:
                raise ValueError(f'第 {i} 行格式错误。请导出单个 RGB 3D LUT。')
    if 'LUT_3D_INPUT_RANGE' in seen and seen.intersection(domain):
        raise ValueError('不能混用 DOMAIN 和 LUT_3D_INPUT_RANGE。')
    if n is None or count != n**3:
        raise ValueError('LUT 节点数量错误。')
    lo, hi = np.array(domain['DOMAIN_MIN']), np.array(domain['DOMAIN_MAX'])
    if (not np.isfinite(rows).all() or not np.isfinite([lo,hi]).all()
            or np.max(abs(rows))>1e12 or np.max(np.abs([lo,hi]))>1e12 or np.any(hi-lo<1e-12)):
        raise ValueError('LUT 值域无效。')
    return rows, n, lo, hi

def read_cube(path):
    data,n,lo,hi = cube_source(path)
    if n != SIZE or np.any(lo != 0) or np.any(hi != 1):
        data = fit.apply_lut(data,n,np.clip((GRID-lo)/(hi-lo),0,1))
    return np.clip(data,0,1).astype(np.float32)

def preset(name):
    if name not in NAMES:
        raise ValueError(name)
    if name == 'MyStyle':
        return GRID.copy()
    folder = 'Emulsion' if name == 'Vision3_500T' else 'GlassMeter'
    data = read_cube(VENDOR / folder / (name+'.cube'))
    if folder == 'Emulsion':
        # The original uses Rec.709 primaries, display gamma 2.4 on both sides.
        x = ft.srgb_to_linear(GRID)**(1/2.4)
        y = fit.apply_lut(data, SIZE, x)
        data = ft.linear_to_srgb(y**2.4)
    return np.clip(data,0,1).astype(np.float32)

def adjust(table, mix=100, red=0, blue=0, color=0, highlights=0, shadows=0):
    y = ft.apply_white_balance(table, red, blue)
    y = ft.apply_tone_curve(y, highlights, shadows)
    y = ft.apply_saturation(y, color)
    return np.clip(GRID + (y-GRID)*(mix/100),0,1).astype(np.float32)

def apply(table, rgb, xp4=False):
    # Approximate the XP4 table density without simulating the ISP or sensor.
    size=SIZE
    if xp4:
        size=16
        table=np.round(fit.apply_lut(table,SIZE,fit.cube_grid(size))*4095)/4095
    flat = rgb.reshape(-1,3)
    result = np.empty_like(flat, dtype=np.float32)
    for i in range(0,len(flat),100000):
        result[i:i+100000] = fit.apply_lut(table,size,flat[i:i+100000])
    return result.reshape(rgb.shape)

def halation(rgb):
    """GlassMeter §4.4, Gaussian sigma approximates the Core Image radius."""
    t = np.clip(rgb*4-2.8,0,1)
    glow = gaussian_filter(0.15*t*t*(3-2*t), (0.0078*min(rgb.shape[:2]),)*2+(0,))
    glow[...,1] = 0.1*glow[...,0]+0.2*glow[...,1]
    glow[...,2] *= 0.05
    return 1-(1-rgb)*(1-0.3*glow)

def write_cube(path, table, credit='MyStyle', backup=False):
    path = Path(path)
    if table.shape != GRID.shape or not np.isfinite(table).all():
        raise ValueError('导出数据不完整。')
    if path.suffix.lower() != '.cube':
        raise ValueError('请用 .cube 文件名。')
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', encoding='ascii', newline='\n',
                                     delete=False, suffix='.tmp') as out:
        tmp = Path(out.name)
        try:
            out.write('# '+re.sub(r'[^\x20-\x7e]', '?', credit)[:120]+'\n')
            out.write('LUT_3D_SIZE 33\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n')
            np.savetxt(out, np.clip(table,0,1), fmt='%.6f')
            out.flush()
            os.fsync(out.fileno())
        except Exception:
            out.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        read_cube(tmp)
        if backup and path.exists():
            import shutil
            dest = HOME/'history'/(path.stem+'-'+str(time.time_ns())+'.cube')
            dest.parent.mkdir(exist_ok=True)
            shutil.copyfile(path, dest)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)

def save_style(data,credit):
    """Save locally and refresh the matching slot of this workspace's test card."""
    write_cube(BANK/'MyStyle.cube', data, credit, backup=True)
    if (CARD/'LUTS').is_dir():
        try:
            write_cube(CARD/'LUTS'/'MyStyle.cube',data,credit,backup=True)
        except OSError as exc:
            raise RuntimeError('MyStyle 已保存到 LUTS。测试包同步失败，请检查目录权限。') from exc

def export_defaults(directory, replace_presets=False):
    directory = Path(directory)
    for name in NAMES:
        dest = directory/(name+'.cube')
        if dest.exists() and (name=='MyStyle' or not replace_presets):
            continue
        credit = 'GlassMeter by Glass Works (glass-works.ai) CC BY 4.0. Renamed, reformatted.'
        if name=='Vision3_500T':
            credit = 'Emulsion (c) 2026 Gabriel Hagui dos Santos, CC BY-SA 4.0. Adapted to sRGB.'
        if name=='MyStyle':
            credit = 'Identity - learn a style in GFX Color Studio to replace this slot.'
        write_cube(dest, preset(name), credit)

def read_photo(path, limit=1440):
    """Returns sRGB float pixels. Use matched sRGB exports for supervised pairs."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == '.raf':
        import rawpy
        with rawpy.imread(str(path)) as raw:
            a = raw.postprocess(use_camera_wb=True, no_auto_bright=True, half_size=True,
                                output_color=rawpy.ColorSpace.sRGB, output_bps=16,
                                gamma=(2.4,12.92))
    elif ext in ('.tiff','.tif'):
        import tifffile
        with tifffile.TiffFile(path) as tif:
            page = tif.pages[0]
            if page.imagewidth*page.imagelength>135_000_000 or page.samplesperpixel not in (3,4) or page.photometric != 2:
                raise ValueError('请导出 RGB TIFF，最大 135MP。')
            if page.tags.get('Orientation') and page.tags['Orientation'].value!=1:
                raise ValueError('请在导出 TIFF 时应用方向旋转。')
            a = page.asarray()
            if page.planarconfig == 2:
                a = a.transpose(1,2,0)
    else:
        with Image.open(path) as img:
            if img.width*img.height>135_000_000:
                raise ValueError('图片过大，最大 135MP。')
            if img.mode == 'CMYK':
                raise ValueError('请先转换成 sRGB。')
            img.thumbnail((limit,limit),Image.Resampling.LANCZOS)
            return np.asarray(ImageOps.exif_transpose(img).convert('RGB'),dtype=np.float32)/255
    if a.ndim!=3 or a.shape[2]<3 or a.dtype.kind not in 'uf':
        raise ValueError('请使用 RGB 8 位、16 位或浮点图像。')
    h,w=a.shape[:2]
    ratio=min(1.0,limit/max(h,w))
    size=(max(1,round(w*ratio)), max(1,round(h*ratio)))
    # Keep the 16-bit input until after area downsampling.
    denom=float(np.iinfo(a.dtype).max) if a.dtype.kind=='u' else 1.
    channels=[]
    for ch in range(3):
        chan=Image.fromarray(a[...,ch].astype(np.float32)).resize(size,Image.Resampling.BOX)
        channels.append(np.asarray(chan)/denom)
    data=np.stack(channels,axis=2).astype(np.float32)
    if not np.isfinite(data).all():
        raise ValueError('存在非有限像素。')
    return np.clip(data,0,1)

def learn(pairs):
    if not pairs:
        raise ValueError('请选择调色前后的同一画面。')
    sums = (None, None, None)
    for before,after in pairs:
        if Path(before).resolve()==Path(after).resolve():
            raise ValueError('前后文件相同，请选择调色后的导出文件。')
        src,dst = read_photo(before), read_photo(after)
        if src.shape != dst.shape:
            raise ValueError('两张图的比例或方向不同。请使用同一 RAF 的两份同尺寸导出，关闭裁切和镜头校正差异。')
        # Check coarse gradient correspondence to catch wrong pairs.
        def edges(im):
            gray=im.mean(2)
            return np.concatenate([np.diff(gray, axis=k).ravel() for k in (0,1)])
        ea,eb=edges(src),edges(dst)
        if len(ea)<64 or ea.std()<1e-5 or eb.std()<1e-5 or np.corrcoef(ea,eb)[0,1]<0.30:
            raise ValueError('图像未对齐或细节不足，请改用同一张 RAF 的两份匹配导出。')
        sums = fit.accumulate_cells(src.reshape(-1,3),dst.reshape(-1,3),SIZE,*sums)
    counts,colors,_ = sums
    used=int(np.count_nonzero(counts))
    if used<24 or np.linalg.matrix_rank(colors[counts>0]/counts[counts>0,None]-0.5)<3:
        raise ValueError('色彩覆盖不足，请补充彩色照片。')
    try:
        table=fit.fit_lut(*sums, SIZE, max_anchors=1400, verbose=False)
    except np.linalg.LinAlgError as exc:
        raise ValueError('拟合不稳定，请加入不同色彩的照片。') from exc
    if not np.isfinite(table).all():
        raise ValueError('拟合结果无效。')
    return table,used

if __name__=='__main__':
    export_defaults(BANK)

