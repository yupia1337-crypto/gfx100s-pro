"""Local reference/candidate measurements on a shared spatial grid."""
from contextlib import contextmanager
from io import BytesIO
import math
import re
import warnings

import numpy as np
from PIL import Image, ImageCms, ImageOps

LIMIT = 120_000_000
SIDE = 1280
_Y = np.array([.2126, .7152, .0722], dtype=np.float32)
_XYZ = np.array([[.4124564, .3575761, .1804375],
                 [.2126729, .7151522, .0721750],
                 [.0193339, .1191920, .9503041]], dtype=np.float32)
_WHITE = np.array([.95047, 1., 1.08883], dtype=np.float32)
_RAW = (".raf", ".dng")
_FORMATS = ("JPEG", "TIFF", "PNG")


def _bounds(w, h):
    if min(w, h) < 1 or max(w, h) > 65535 or w*h > LIMIT:
        raise ValueError("照片尺寸超出支持范围，最多 1.2 亿像素")


@contextmanager
def _image(path):
    if not path.is_file():
        raise ValueError("请选择可读取的本机照片")
    data, size = path, None
    if path.suffix.lower() in _RAW:
        try:
            import rawpy
        except ImportError as exc:
            raise ValueError("请使用 Studio 自带环境读取 RAW 内嵌预览") from exc
        try:
            with rawpy.imread(str(path)) as raw:
                size = (raw.sizes.width, raw.sizes.height)
                _bounds(*size)
                thumb = raw.extract_thumb()
            if thumb.format != rawpy.ThumbFormat.JPEG:
                raise ValueError("此 RAW 未提供 JPEG 预览，请选择同次拍摄的 JPEG")
            data = BytesIO(thumb.data)
        except rawpy.LibRawError as exc:
            raise ValueError("无法读取 RAW 内嵌预览，请选择同次拍摄的 JPEG") from exc
    # A GFX100S full-size JPEG exceeds Pillow's generic warning threshold.
    # Bound decoded dimensions before any pixel load; retain Pillow's hard error.
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            image = Image.open(data, formats=_FORMATS)
    except Image.DecompressionBombError as exc:
        raise ValueError("照片超出安全尺寸") from exc
    except (Image.UnidentifiedImageError, SyntaxError, KeyError) as exc:
        raise ValueError("照片格式不支持或内容不完整，请选择可读取的 JPEG、PNG、TIFF 或 RAW 预览") from exc
    with image:
        _bounds(*image.size)
        yield image, size


def _text(s):
    if s is None:
        return ""
    if isinstance(s, bytes):
        s = s.decode("utf8", "replace")
    return " ".join(str(s).split("\x00", 1)[0].split())[:180]


def _metadata(im, raw_size, path):
    notes = []
    try:
        top = im.getexif()
        extra = top.get_ifd(0x8769)
    except (ValueError, SyntaxError, OSError, TypeError, IndexError, OverflowError):
        top, extra = {}, {}
        notes.append("EXIF 部分字段无效")

    def get(tag):
        return extra.get(tag, top.get(tag))

    def number(tag):
        try:
            x = float(get(tag))
            return x if math.isfinite(x) and 0 <= x <= 1e8 else None
        except (TypeError, ValueError, ZeroDivisionError, OverflowError):
            return None

    shutter, aperture, iso, focal = map(number, (33434, 33437, 34855, 37386))
    orientation = number(274)
    if orientation not in range(1, 9):
        orientation = None
    duration = ""
    if shutter:
        duration = f"{shutter:g} s"
        if shutter < 1 and 0 < 1/shutter <= 1e7:
            den = round(1/shutter)
            if abs(den*shutter - 1) < .005:
                duration = f"1/{den} s"
    w, h = raw_size or im.size
    wb = number(41987)
    cs = number(40961)
    if raw_size:
        notes.append("RAW 尺寸取自解码器，参数和对比使用内嵌 JPEG 预览，非完整 RAW 显影。")
    info = dict(path=str(path), name=path.name, width=w, height=h, make=_text(get(271)),
                model=_text(get(272)), lens=_text(get(42036)),
                datetime=_text(get(36867) or get(36868) or get(306)),
                iso=f"{iso:g}" if iso else "", aperture=f"f/{aperture:g}" if aperture else "",
                shutter=duration, focal=f"{focal:g} mm" if focal else "",
                orientation=int(orientation) if orientation else "",
                white_balance={0: "自动", 1: "手动"}.get(wb, ""),
                color_space={1: "sRGB", 2: "Adobe RGB", 65535: "未标定"}.get(cs, ""),
                preview_size=list(im.size), raw_preview=bool(raw_size), warnings=notes)
    declaration = re.fullmatch(r"Digital Camera (.+) Ver([0-9]+\.[0-9]{2})", _text(get(305)))
    info["camera_firmware"] = (declaration[2] if declaration and info["make"] == "FUJIFILM"
                               and declaration[1] == info["model"] else "")
    fields = {"make": "厂商", "model": "机身", "camera_firmware": "拍摄时原厂版本",
              "lens": "镜头", "datetime": "拍摄时间",
              "iso": "ISO", "aperture": "光圈", "shutter": "快门", "focal": "焦距",
              "white_balance": "白平衡模式", "color_space": "色彩空间", "orientation": "方向"}
    info["exif"] = {name: info[key] for key, name in fields.items() if info[key] != ""}
    if not info["exif"]:
        notes.append("未读到相机 EXIF")
    return info


def photo_info(path):
    with _image(path) as (im, raw_size):
        return _metadata(im, raw_size, path)


def _sample(path):
    with _image(path) as (im, raw_size):
        info = _metadata(im, raw_size, path)
        size = im.size[::-1] if info["orientation"] in (5, 6, 7, 8) else im.size
        icc = im.info.get("icc_profile")
        im.thumbnail((SIDE, SIDE), Image.Resampling.LANCZOS, reducing_gap=2)
        im = ImageOps.exif_transpose(im)
        if "A" in im.getbands() or "transparency" in im.info:
            rgba = im.convert("RGBA")
            if rgba.getchannel("A").getextrema()[0] < 255:
                raise ValueError("请用已合成到相同背景的照片对比")
        if icc:
            if len(icc) > 4*1024*1024:
                raise ValueError("嵌入色彩配置过大")
            try:
                im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(BytesIO(icc)),
                                               ImageCms.createProfile("sRGB"), outputMode="RGB")
            except (ImageCms.PyCMSError, OSError, ValueError) as exc:
                raise ValueError("色彩配置无法转换，请使用 sRGB 照片") from exc
        elif info["color_space"] == "Adobe RGB" or im.mode in ("LAB", "CMYK", "I", "F", "I;16"):
            raise ValueError("缺少可用的色彩配置，请使用 sRGB 照片")
        elif info["color_space"] != "sRGB":
            info["warnings"].append("缺少可靠色彩配置，按 sRGB 估算")
        return im.convert("RGB"), info, size


def _lab(rgb):
    x = rgb / 255
    linear = np.where(x <= .04045, x/12.92, ((x+.055)/1.055)**2.4)
    xyz = linear @ _XYZ.T / _WHITE
    d = 6/29
    f = np.where(xyz > d**3, np.cbrt(xyz), xyz/(3*d*d)+4/29)
    return np.stack((116*f[:, :, 1]-16, 500*(f[:, :, 0]-f[:, :, 1]),
                     200*(f[:, :, 1]-f[:, :, 2])), axis=2)


def _corr(a, b):
    a, b = a-a.mean(), b-b.mean()
    norm = math.sqrt(float((a*a).mean())*float((b*b).mean()))
    return float((a*b).mean())/norm if norm > 1e-8 else 0.


def _alignment(a, b):
    """Compare luminance and edge alignment; color grading may change global contrast."""
    def grad(y):
        return np.hypot(y[2:, 1:-1]-y[:-2, 1:-1], y[1:-1, 2:]-y[1:-1, :-2])
    g1, g2 = grad(a), grad(b)
    light, edges = _corr(a, b), _corr(g1, g2)
    shifted = max(_corr(g1[2:-2, 2:-2], g2[2+dy:g2.shape[0]-2+dy, 2+dx:g2.shape[1]-2+dx])
                  for dx, dy in ((0, -2), (0, 2), (-2, 0), (2, 0)))
    reasons = []
    if min(a.std(), b.std()) < 2 or min(g1.std(), g2.std()) < .35:
        reasons.append("画面细节不足，难以确认位置一致")
    elif light < .84 or edges < .52 or shifted > edges + .06:
        reasons.append("构图、焦点或局部位置可能不同，未通过对齐检查")
    return round(light, 4), round(edges, 4), reasons


def _highlights(y, other, red_delta, blue_delta, neutral):
    """Baseline-only point sources, measuring each near ring against its outer control."""
    h, w = y.shape
    unit = max(3, round(min(h, w)/100))
    tile = 3*unit
    ny, nx = h//tile, w//tile
    grid = y[:ny*tile, :nx*tile].reshape(ny, tile, nx, tile).max(axis=(1, 3))
    winners = np.argwhere(grid >= 190)
    if not len(winners):
        return []
    winners = winners[np.argsort(-grid[tuple(winners.T)], kind="stable")[:384]]
    result = []
    delta = other-y
    z = np.arange(-6*unit, 6*unit+1)
    dy, dx = np.meshgrid(z, z, indexing="ij")
    radius = np.hypot(dx, dy)
    angle = np.arctan2(dy, dx)*4/np.pi
    sectors = np.floor(angle).astype(int) % 8
    for gy, gx in winners:
        peak = grid[gy, gx]
        ys, xs = int(gy)*tile, int(gx)*tile
        i, j = np.unravel_index(y[ys:ys+tile, xs:xs+tile].argmax(), (tile, tile))
        cy, cx = int(ys+i), int(xs+j)
        if min(cx, cy, w-1-cx, h-1-cy) < 6*unit:
            continue
        patch = np.s_[cy-6*unit:cy+6*unit+1, cx-6*unit:cx+6*unit+1]
        core = y[patch] >= peak*.82
        if core.sum() < 3:
            continue
        # Exclude large specular fields, clusters and off-centre peaks.
        cy += round(float(dy[core].mean()))
        cx += round(float(dx[core].mean()))
        if min(cx, cy, w-1-cx, h-1-cy) < 6*unit:
            continue
        if any((cx-r["x"])**2 + (cy-r["y"])**2 < (9*unit)**2 for r in result):
            continue
        patch = np.s_[cy-6*unit:cy+6*unit+1, cx-6*unit:cx+6*unit+1]
        ref, alt = y[patch], other[patch]
        core = ref >= peak*.82
        if not core.any() or radius[core].max() > 2.5*unit:
            continue
        r = int(np.ceil(radius[core].max()))+1
        near = (radius >= r) & (radius < r+unit)
        far = (radius >= r+2*unit) & (radius < r+3*unit)
        if (np.percentile(ref[near | far], 90) > peak*.65
                or ref[far].std() > 32 or alt[core].mean() < .55*peak):
            continue
        # Local movement can hide inside a good whole-frame alignment score.
        alt_core = alt >= alt.max()*.82
        if (np.hypot(dy[alt_core].mean(), dx[alt_core].mean()) > max(1.25, .3*unit)
                or radius[alt_core].max() > r+unit):
            continue
        # A one-sided edge or displaced point should not read like an all-around halo.
        def contrast(img):
            patch_values = img[patch]
            diffs = [float(np.median(patch_values[near & (sectors == i)])) -
                     float(np.median(patch_values[far & (sectors == i)])) for i in range(8)]
            return round(float(np.median(diffs)), 3)
        result.append(dict(x=cx, y=cy, radius=r, ring_width=unit, peak=round(float(peak), 2),
                           red_halo=contrast(red_delta), glow=contrast(delta),
                           blue_halo=contrast(blue_delta), common_gain=contrast(neutral)))
        if len(result) >= 24:
            break
    return result


def compare(reference, candidate, roi=None):
    first, ia, sa = _sample(reference)
    second, ib, sb = _sample(candidate)
    flags = []
    if abs((sa[0]*sb[1])/(sb[0]*sa[1])-1) > .002:
        raise ValueError("画幅比例不同，请先选择相同取景范围的两张照片")
    if sa != sb:
        flags.append("尺寸不同，按共同网格缩小后测量")
    if ia["raw_preview"] != ib["raw_preview"]:
        flags.append("RAW 内嵌预览和独立照片处理路径不同")
    for key, name in (("model", "机身"), ("lens", "镜头"), ("iso", "ISO"),
                      ("aperture", "光圈"), ("shutter", "快门"), ("focal", "焦距"),
                      ("white_balance", "白平衡模式")):
        if ia[key] and ib[key] and ia[key] != ib[key]:
            flags.append(f"{name}不同")
    notes = list(dict.fromkeys(ia["warnings"] + ib["warnings"]))
    if any(not frame[tag] for tag in ("iso", "aperture", "shutter") for frame in (ia, ib)):
        notes.append("曝光参数不完整，请另行核对")
    width, height = min(first.width, second.width), min(first.height, second.height)
    roi = [0., 0., 1., 1.] if roi is None else list(map(float, roi))
    if len(roi) != 4 or not (0 <= roi[0] < roi[2] <= 1 and 0 <= roi[1] < roi[3] <= 1):
        raise ValueError("局部区域需为 0 到 1 范围的左、上、右、下坐标")
    box = tuple(round(p*n) for p, n in zip(roi, (width, height, width, height)))
    if min(box[2]-box[0], box[3]-box[1]) < 48:
        raise ValueError("比较区域过小，采样后每边至少需要 48 像素")

    def pixels(im):
        if im.size != (width, height):
            im = im.resize((width, height), Image.Resampling.LANCZOS)
        return np.array(im.crop(box), dtype=np.float32)
    a, b = pixels(first), pixels(second)
    y1, y2 = a @ _Y, b @ _Y
    light, edge, alignment = _alignment(y1, y2)
    flags.extend(alignment)
    if abs(float(y2.mean()-y1.mean())) > 35:
        flags.append("整体亮度差较大，请排除曝光变化")
    histogram = [np.bincount(y.round().astype(np.uint8).ravel(), minlength=256) for y in (y1, y2)]
    tv = np.abs(histogram[1]-histogram[0]).sum()/(2*y1.size)
    difference = _lab(b)-_lab(a)
    de = np.sqrt(np.sum(difference*difference, axis=2))
    mean, p95 = round(float(de.mean()), 3), round(float(np.percentile(de, 95)), 3)
    diff=b-a
    red_delta = diff @ np.array([1, -.5, -.5], dtype=np.float32)
    blue_delta = diff @ np.array([-.5, -.5, 1], dtype=np.float32)
    regions = [] if flags else _highlights(y1, y2, red_delta,blue_delta,diff.min(axis=-1))
    def med(name):
        return round(float(np.median([r[name] for r in regions])),3) if regions else None
    hint="亮点不足，建议拍摄光效测试图"
    if len(regions)>=3:
        red,blue=med("red_halo"),med("blue_halo")
        if blue>4 and blue>red+4:
            hint="亮点外围蓝色增强，请复核色度顺序和白平衡"
        elif red>4 and red>blue+4:
            hint="亮点外围红色增强"
        else:
            hint="未见明显的局部红蓝偏移"
        hint+=f"，三通道共同变化 {med('common_gain'):+.1f}"
    if not regions:
        notes.append("对照条件不足或无可用孤立亮点，局部指标留空。")
    elif len(regions) < 3:
        notes.append("可用亮点少于 3 处，建议目视复核。")
    else:
        notes.append("局部颜色提示使用 4 级码值差，仅辅助目视对比。红晕也会提高亮度，请单独开启辉光做对照。")
    notes.append("自动对齐检查无法排除轻微位移、光源变化或白平衡漂移。局部变化不能单独证明滤镜生效。")
    delta = round(float(y2.mean()-y1.mean()), 3)
    summary = ("仅供参考" if flags else "可作空间对照") + f" · 平均 ΔE76 {mean:.2f} · 亮度 {delta:+.2f} · 亮点 {len(regions)} 处"
    return dict(reference=str(reference), candidate=str(candidate), roi=roi,
                width=y1.shape[1], height=y1.shape[0], comparable=not flags, reasons=flags,
                delta_e=mean, delta_e_p95=p95, brightness_a=round(float(y1.mean()), 3),
                brightness_b=round(float(y2.mean()), 3), brightness_delta=delta,
                hist_a=histogram[0].tolist(), hist_b=histogram[1].tolist(),
                hist_distance=round(float(tv), 6), luma_correlation=light, edge_correlation=edge,
                red_halo=med("red_halo"), blue_halo=med("blue_halo"), glow=med("glow"),
                common_gain=med("common_gain"),optical_hint=hint,
                regions=regions, summary=summary, warnings=flags + notes)
