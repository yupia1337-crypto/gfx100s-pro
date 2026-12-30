"""External looks normalized to the Studio sRGB grid. No camera I/O."""
from dataclasses import dataclass
from pathlib import Path
import re
import numpy as np
import looks as L

SPACES = ('sRGB', 'Rec.709 Gamma 2.4', '线性 sRGB')
FALLBACK = '请用「Lightroom 色卡」导出参考 TIFF，在 Lightroom 应用全局调色后以 16 位 sRGB TIFF 原尺寸导回。'


@dataclass
class Imported:
    table: np.ndarray
    credit: str
    report: str
    partial: bool = False


def from_cube(path, space='sRGB'):
    if space not in SPACES:
        raise ValueError('不支持该色域或传递函数。请先将输入与输出转换为 sRGB。')
    data, size, lo, hi = L.cube_source(path)
    points = L.GRID.astype(float)
    if space != 'sRGB':
        points = L.ft.srgb_to_linear(points)
        if space == SPACES[1]:
            points **= 1 / 2.4
    coords = (points-lo)/(hi-lo)
    outside = np.count_nonzero(((coords<0) | (coords>1)).any(axis=1))
    excess = np.count_nonzero(((data<0) | (data>1)).any(axis=1))
    table = L.fit.apply_lut(data, size, coords.clip(0, 1))
    if space != 'sRGB':
        if space == SPACES[1]:
            table **= 2.4
        table = L.ft.linear_to_srgb(table)
    report = [f'{size}³ · 输入与输出均按 {space} 解读，三线性采样到 sRGB 33³。',
              f'输入域 {lo} 至 {hi}。']
    if outside:
        report.append(f'有 {outside} 个目标节点超出输入域，使用边界值。')
    if excess:
        report.append(f'有 {excess} 个源节点超出 0～1，插值后限幅，可能损失细节。')
    if np.any(data.min(axis=0)>1) or np.any(data.max(axis=0)<0) or np.max(np.abs(data))>16:
        raise ValueError('输出范围异常。请核对色域并导出归一化 0～1 的三维表。')
    if np.max(np.ptp(table,axis=0)) < 1e-6:
        raise ValueError('在指定色彩空间和输入域内，输出退化为单色。请检查源表。')
    return Imported(table.clip(0, 1).astype('f'), 'Imported Cube - normalized to sRGB', '\n'.join(report))


CRS = '{http://ns.adobe.com/camera-raw-settings/1.0/}'
RDF = '{http://www.w3.org/1999/02/22-rdf-syntax-ns#}'
CURVE = 'ToneCurvePV2012'
CHANNELS = ('', 'Red', 'Green', 'Blue')
POINT_KEYS = {CURVE+c for c in CHANNELS}
REGIONS = ('ParametricShadows','ParametricDarks','ParametricLights','ParametricHighlights')
SPLITS = {'ParametricShadowSplit':25, 'ParametricMidtoneSplit':50, 'ParametricHighlightSplit':75}
PARAMETRIC = set(REGIONS) | SPLITS.keys()
HUES = ('Red', 'Orange', 'Yellow', 'Green', 'Aqua', 'Blue', 'Purple', 'Magenta')
ADJUST = ('HueAdjustment', 'SaturationAdjustment', 'LuminanceAdjustment')
MIXER = {prefix+h for prefix in ADJUST for h in HUES}
BASIC = {'Exposure2012', 'Contrast2012', 'Saturation', 'Vibrance', 'Whites2012',
         'Blacks2012', 'Highlights2012', 'Shadows2012'}
META = {'Version', 'ProcessVersion', 'Name', 'Group', 'Description', 'ShortName', 'SortName',
        'PresetType', 'UUID', 'Cluster', 'Copyright', 'ContactInfo', 'HasSettings', 'HasCrop',
        'RequiresRGBTables'}
ENABLE = {'EnableToneCurve', 'EnableColorAdjustments', 'EnableBasic'}
REQUIRED_FLAGS = {'HasSettings':True, 'RequiresRGBTables':False,
                  'SupportsNormalDynamicRange':True, 'SupportsColor':True,
                  'SupportsOutputReferred':True, 'ConvertToGrayscale':False,
                  'AutoTone':False, 'HDRMode':False}


def _fields(path):
    from defusedxml import ElementTree as xml
    from defusedxml.common import DefusedXmlException
    with Path(path).open('rb') as f:
        raw = f.read(2*1024**2 + 1)
    if len(raw)>2*1024**2:
        raise ValueError('XMP 超过 2 MiB。'+FALLBACK)
    try:
        root = xml.fromstring(raw, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except (xml.ParseError, DefusedXmlException, LookupError, ValueError) as exc:
        raise ValueError('XMP 解析失败。拒绝 DTD、实体、外部引用或损坏的 XML。') from exc
    if any(e.tag.startswith('{http://www.w3.org/2001/XInclude}') for e in root.iter()):
        raise ValueError('拒绝 XML 外部包含。')
    # Never promote adjustments in a mask, nested Look, history or snapshot.
    if root.tag == RDF+'RDF':
        rdf = root
    elif (root.tag in ('{adobe:ns:meta/}xmpmeta','{adobe:ns:meta/}xapmeta')
          and len(root)==1 and root[0].tag==RDF+'RDF'):
        rdf = root[0]
    else:
        raise ValueError('需要单一标准 XMP / RDF 文档。')
    fields = {}
    for desc in rdf:
        if desc.tag!=RDF+'Description':
            raise ValueError('XMP 顶层仅支持 RDF Description。')
        before = len(fields)
        for tag, value in [*desc.attrib.items(), *((e.tag, e) for e in desc)]:
            if tag.startswith(CRS):
                key = tag[len(CRS):]
                if key in fields:
                    raise ValueError('XMP 同一设置出现多次，请仅导出一个预设。')
                fields[key] = value
        if before and len(fields)!=before:
            raise ValueError('发现多组 Camera Raw 设置，请单独导出一个预设。')
    if not fields:
        raise ValueError('未找到顶层 Camera Raw 调色参数。'+FALLBACK)
    return fields


def _scalar(value):
    if not isinstance(value, str):
        if len(value) or value.attrib:
            raise ValueError('预设参数结构错误。')
        value = value.text or ''
    return value.strip()


def _flag(key, value):
    text = _scalar(value).lower()
    if text not in ('true','false','1','0'):
        raise ValueError(f'{key} 需要布尔值。')
    return text in ('true','1')


def _check_preset(fields):
    if _scalar(fields.get('PresetType','Normal')).lower()!='normal':
        raise ValueError('仅支持普通调色预设，跳过创意配置文件、Look 和其他类型。'+FALLBACK)
    for key, expected in REQUIRED_FLAGS.items():
        if key in fields and _flag(key,fields[key])!=expected:
            raise ValueError(f'{key} 与静态 sRGB 彩色表不兼容。'+FALLBACK)
    if any(k.startswith(('Table_','RGBTable','LookTable')) for k in fields):
        raise ValueError('此 XMP 依赖内嵌调色表。'+FALLBACK)


def _curve(value):
    if (isinstance(value, str) or len(value)!=1 or value[0].tag!=RDF+'Seq'
            or any((part or '').strip() for part in (value.text,value[0].text,value[0].tail))):
        raise ValueError('点曲线须为 RDF Seq。')
    seq = value[0]
    if not 2 <= len(seq) <= 256:
        raise ValueError('点曲线需要 2～256 个节点。')
    points = []
    for item in seq:
        pair = (item.text or '').strip().split(',')
        if (item.tag!=RDF+'li' or len(item) or (item.tail or '').strip() or len(pair)!=2
                or any(not re.fullmatch('[0-9]{1,3}', p.strip()) for p in pair)):
            raise ValueError('曲线节点需要两个整数。')
        x, y = map(int, pair)
        if max(x,y)>255 or (points and x<=points[-1][0]):
            raise ValueError('曲线须在 0～255 内，横坐标严格递增。')
        points.append((x, y))
    return np.asarray(points, dtype=float).T/255


def _params(fields):
    _check_preset(fields)
    params, curves, ignored = {}, {}, []
    disabled = set()
    for key, value in fields.items():
        if key in POINT_KEYS:
            curves[key] = _curve(value)
            continue
        if key in ENABLE:
            if not _flag(key,value):
                disabled.add(key)
        elif key in BASIC | MIXER | PARAMETRIC:
            value = _scalar(value)
            limit = 5 if key=='Exposure2012' else 100
            if len(value)>32 or not L._NUMBER.fullmatch(value) or not -limit<=float(value)<=limit:
                raise ValueError(f'{key} 超出有效范围 ±{limit} 或非有限数。')
            params[key] = float(value)
        elif key=='ToneCurveName2012' and (CURVE in fields or _scalar(value).lower()=='linear'):
            continue
        elif key not in META and key not in REQUIRED_FLAGS and not key.startswith('Supports'):
            if isinstance(value,str) and value.strip().lower() in ('','0','false','0.0','0.00'):
                continue
            # Only report property names. Never embed values or profile identifiers.
            ignored.append(key if re.fullmatch('[A-Za-z]{1,48}[0-9]{0,4}', key) else '其他设置')
    if 'EnableToneCurve' in disabled:
        curves.clear()
        params = {k:v for k,v in params.items() if k not in PARAMETRIC}
    if 'EnableBasic' in disabled:
        params = {k:v for k,v in params.items() if k not in BASIC}
    if 'EnableColorAdjustments' in disabled:
        params = {k:v for k,v in params.items() if k not in MIXER}
    ignored.extend(sorted(disabled))
    boundaries = [0, *(params.get(k,v) for k,v in SPLITS.items()), 100]
    if any(b-a<1 for a,b in zip(boundaries,boundaries[1:])):
        raise ValueError('参数曲线三个分界点须在 1～99 内递增，至少相隔 1。')
    active = [k for k,v in params.items() if v and k not in SPLITS] + [
        k for k,(x,y) in curves.items() if not np.array_equal(x,y) or x[0]!=0 or x[-1]!=1]
    if not active:
        skipped = '跳过 '+'、'.join(ignored[:6])+'。' if ignored else ''
        raise ValueError('未发现可用的非中性全局调色。'+skipped+FALLBACK)
    return params, curves, active, sorted(set(ignored))


def _grade(params, curves):
    # Deliberately simple approximation on rendered sRGB, not an ACR process version.
    def scale(key):
        return params.get(key, 0)/100

    rgb = L.GRID.astype(float)
    if params.get('Exposure2012'):
        rgb = L.ft.linear_to_srgb(L.ft.srgb_to_linear(rgb)*2**params['Exposure2012'])
    y = rgb.clip(0,1)
    rgb += (y-.5)*scale('Contrast2012')*4*y*(1-y)
    rgb += 2*y*(1-y)*(scale('Highlights2012')*y+scale('Shadows2012')*(1-y))
    rgb += .25*(scale('Whites2012')*y**3 + scale('Blacks2012')*(1-y)**3)
    clipped = np.count_nonzero(((rgb < -1e-7)|(rgb > 1+1e-7)).any(axis=1))
    rgb = rgb.clip(0,1)
    if any(params.get(k) for k in REGIONS):
        from scipy.interpolate import PchipInterpolator
        bounds = np.array([0, *(params.get(k,v) for k,v in SPLITS.items()), 100])/100
        centers = (bounds[1:]+bounds[:-1])/2
        # At ±100 each anchor moves 45% of its own interval, staying ordered.
        offsets = .45*np.diff(bounds)*np.array([scale(k) for k in REGIONS])
        mapping = PchipInterpolator(np.r_[0, centers, 1], np.r_[0, centers+offsets, 1])
        rgb = mapping(rgb)
    if CURVE in curves:
        rgb = np.interp(rgb, *curves[CURVE])
    for index, name in enumerate(CHANNELS[1:]):
        if CURVE+name in curves:
            rgb[:,index] = np.interp(rgb[:,index], *curves[CURVE+name])
    if params.keys() & MIXER or scale('Saturation') or scale('Vibrance'):
        hsl = L.ft.rgb_to_hsl(rgb)
        hue, sat, lum = hsl.T
        dh, ds, dl = (np.interp(hue, [0,30,60,120,180,240,280,320],
                                [scale(p+h) for h in HUES], period=360) for p in ADJUST)
        hue[:] = (hue + 30*dh) % 360
        lum[:] += dl*sat*np.minimum(lum, 1-lum)*.5
        sat[:] = np.clip(sat*(1+ds)*(1+scale('Saturation'))*(1+scale('Vibrance')*(1-sat)),0,1)
        rgb = L.ft.hsl_to_rgb(hsl)
    return rgb.clip(0,1).astype('f'), clipped


def from_xmp(path):
    params, curves, active, ignored = _params(_fields(path))
    table, clipped = _grade(params, curves)
    if (not np.isfinite(table).all() or np.max(abs(table-L.GRID))<.5/4095
            or np.max(np.ptp(table,axis=0))<.5/4095):
        raise ValueError('没有可辨识的全局变化。'+FALLBACK)
    status = '部分近似，存在未应用设置' if ignored else '全局参数近似'
    report = [f'Lightroom {status} · sRGB 33³。结果会与 Adobe 渲染有差异。',
              '采用 '+ '、'.join(active), f'曝光与明暗处理限幅 {clipped} 个节点。']
    if any(params.get(k) for k in REGIONS):
        splits=' / '.join(f'{params.get(k,v):g}' for k,v in SPLITS.items())
        report.append('参数曲线分界点（%） '+splits+'，采用单调插值。')
    if ignored:
        ignored.sort(key=lambda k: not k.startswith(('Look','CameraProfile','WhiteBalance','Mask','ColorGrade','ToneCurve')))
        report.append('忽略或关闭 '+ '、'.join(ignored[:30]) + (f' 等 {len(ignored)} 项' if len(ignored)>30 else ''))
    report.extend(['跳过配置文件、白平衡、局部蒙版、纹理、颗粒等。', FALLBACK])
    credit='Lightroom XMP partial approximation - sRGB' if ignored else 'Lightroom XMP approximation - sRGB'
    return Imported(table, credit, '\n'.join(report), bool(ignored))


def load(path, space='sRGB'):
    path = Path(path)
    if not path.is_file():
        raise ValueError('请选择普通调色文件。')
    suffix = path.suffix.lower()
    if suffix == '.cube':
        try:
            return from_cube(path, space)
        except UnicodeDecodeError as exc:
            raise ValueError('CUBE 必须是 UTF-8 或 ASCII 文本，请核对文件实际格式。') from exc
    if suffix == '.xmp':
        return from_xmp(path)
    raise ValueError('请选择 .cube 或 Lightroom .xmp 文件。')

