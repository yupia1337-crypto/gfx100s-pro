"""Chinese, static, self-contained reports over completed manager snapshots."""
from datetime import datetime
from html import escape
from pathlib import Path


_STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f2f3ef;color:#202824;font:15px/1.7 "Segoe UI","Microsoft YaHei UI",sans-serif}
main{margin:auto;max-width:1120px;padding:28px clamp(12px,4vw,42px) 64px}
header{padding:22px 26px;background:#182925;color:#fff;border-top:5px solid #ba4738}
header small{color:#cee0d5;letter-spacing:.07em}h1{margin:8px 0;font-size:28px}h2{margin:28px 0 8px;font-size:20px}
p,td{overflow-wrap:anywhere}p{margin:8px 0}aside{border-left:3px solid #ae452a;background:#fff8eb;padding:8px 15px;margin:9px 0}
.grid{overflow:auto}table{width:100%;border-collapse:collapse;background:white}
th,td{padding:8px 11px;text-align:left;border-bottom:1px solid #dfe4df;font-variant-numeric:tabular-nums}
th{background:#dde6e0;white-space:nowrap}tr:nth-child(even){background:#f9faf8}
td:first-child{color:#165748;font-weight:600}figure{background:#fff;padding:15px;margin:12px 0}
svg{display:block;width:100%;max-height:230px}figcaption{font-size:13px;color:#46544d}
@media print{body{background:white;font-size:10pt}main{padding:0}header,header small{background:white;color:#111}
.grid{overflow:visible}tr,figure,aside{break-inside:avoid}h2{break-after:avoid}}
"""


def _show(value):
    if value is None or value == "":
        return "未取得"
    if type(value) is bool:
        return "是" if value else "否"
    return " ".join(str(value).split())


def _hist(chart):
    hist = chart["hist_a"], chart["hist_b"]
    if not all(len(line) == 256 for line in hist):
        raise ValueError("直方图需要 256 档")
    peak = max(max(line) for line in hist) or 1
    lines = []
    for line, color in zip(hist, ("#08736b", "#c1472e")):
        coords = " ".join(f"{i*3},{162-156*n/peak:.2f}" for i, n in enumerate(line))
        lines.append(f'<polyline points="{coords}" stroke="{color}" fill="none" stroke-width="2"/>')
    return ('<figure><svg role="img" aria-label="亮度分布对照" viewBox="0 0 765 190">'
            '<path d="M0 6H765M0 84H765M0 162H765" stroke="#dce3de"/>'
            + "".join(lines) +
            '<g font-size="14" fill="#46544d"><text y="183">0</text><text x="372" y="183">128</text>'
            '<text x="737" y="183">255</text></g></svg><figcaption>'
            '亮度直方图 · <b style="color:#08736b">绿色为基准</b>　'
            '<b style="color:#c1472e">橙色为对照</b>　同一纵轴，最高档计数 '
            + str(int(peak)) + '</figcaption></figure>')


def render(data, web):
    if not isinstance(data, dict):
        raise ValueError("请提供管理器返回的报告数据")
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    title = "GFX PRO 相机与影像报告"
    header = "MANAGER　/　日志解析 0.23.06–0.23.07　/　本机分析　/　" + now
    doc = []
    if web:
        doc.append('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
                   '<meta name="viewport" content="width=device-width,initial-scale=1">'
                   '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
                   'style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
                   f'<title>{title}</title><style>{_STYLE}</style></head><body><main>'
                   f'<header><small>{header}</small><h1>{title}</h1></header>')
    else:
        doc.append(f"# {title}\n{header}")

    def text(s, tag="p"):
        doc.append(f"<{tag}>{escape(_show(s))}</{tag}>" if web else
                   ("\n## " if tag == "h2" else "· " if tag == "aside" else "") + _show(s))

    def table(cols, rows):
        if web:
            doc.append('<div class="grid"><table><thead><tr>' +
                       "".join(f"<th>{escape(c)}</th>" for c in cols) + "</tr></thead><tbody>")
            for row in rows:
                doc.append("<tr>" + "".join(f"<td>{escape(_show(v))}</td>" for v in row) + "</tr>")
            doc.append("</tbody></table></div>")
        else:
            doc.append("　|　".join(cols))
            doc.extend("　|　".join(_show(v) for v in row) for row in rows)

    card = data.get("card", data if "has_boot" in data else {})
    photo = data.get("photo", data if "exif" in data else {})
    pair = data.get("comparison", data if "delta_e" in data else {})
    logs = data.get("logs", data if "timeline" in data else {})
    media = data.get("media", [])
    if card:
        text("版本和目录", "h2")
        source = "、".join(Path(k).name for k in card.get("declarations", {}))
        table(("版本声明", "记录来源", "双文件齐备", "色表文件", "肩屏图", "日志目录"),
              [(card["version"] or "未知", source, card["has_boot"], card["lut_count"],
                card["has_wallpaper"], card["has_logs"])])
        text("目录与版本声明仅反映所选副本，当前机身加载情况需单独确认。")
    if photo:
        text("照片信息", "h2")
        text(f"{photo['name']}　{photo['width']} × {photo['height']}")
        if photo["exif"]:
            table(("参数", "值"), photo["exif"].items())
    if pair:
        text("同场景成像对照", "h2")
        text(f"基准 {Path(pair['reference']).name}　→　对照 {Path(pair['candidate']).name}")
        text(pair["summary"])
        text(f"网格 {pair['width']} × {pair['height']}　归一化区域 {pair['roi']}")
        table(("指标", "数值", "口径"), [
            ("平均色差", pair["delta_e"], "sRGB 转 Lab，D65 下逐点 ΔE76 均值"),
            ("色差 P95", pair["delta_e_p95"], "逐点色差第 95 百分位"),
            ("基准亮度", pair["brightness_a"], "亮度码值 0 至 255"),
            ("对照亮度", pair["brightness_b"], "亮度码值 0 至 255"),
            ("亮度差", pair["brightness_delta"], "对照减基准"),
            ("直方图距离", pair["hist_distance"], "归一化总变差，0 为分布相同，最大 1"),
            ("局部红晕", pair["red_halo"], "红色相对绿蓝均值的邻域变化"),
            ("蓝色偏移", pair.get("blue_halo"), "蓝色相对红绿均值的邻域变化"),
            ("共同增亮", pair.get("common_gain"), "每个像素三通道变化最小值的环间差"),
            ("局部辉光", pair["glow"], "亮点周边相对外圈的亮度变化")])
        if web:
            doc.append(_hist(pair))
        if pair["regions"]:
            if pair.get("optical_hint"):text(pair["optical_hint"])
            text("在基准图定位孤立亮点。每处比较近环和外环的差，取八方向中位数，再取各亮点中位数。")
            table(("网格 x", "网格 y", "内圈半径", "环宽", "红晕变化", "蓝色偏移", "亮度变化", "共同增亮"),
                  ([r.get(k) for k in ("x", "y", "radius", "ring_width", "red_halo", "blue_halo", "glow","common_gain")]
                   for r in pair["regions"]))
    notes = dict.fromkeys(w for section in (data, card, photo, pair, logs) for w in section.get("warnings", []))
    if notes:
        text("判读提示", "h2")
        for item in notes:
            text(item, "aside")
    if logs:
        text("事件时间线", "h2")
        text(f"BB {logs['bb_count']} 条　GP {logs['gp_count']} 条　候选关联 {logs['gp_linked']} 条　肩屏 {len(logs['shoulder'])} 条")
        text("时间为开机相对计时。无唯一引用的 GP 单列在末尾。SIM 为模拟数据。"
             "录像调用需另看成片。" + logs["shoulder_note"])
        if logs.get("fx") or logs.get("lab_menu"):
            text(logs["fx_note"])
            if any(e.get("a") == 4 and e.get("b") == 10 for e in logs.get("fx", ())):
                text("结果码 10 在 0.23.01 表示中途停止。0.23.00 也可能只漏画日期。"
                     "请结合当次运行版本及实拍 JPEG 判读。", "aside")
        if logs["timeline"]:
            table(("来源", "会话", "时间", "页码及序号", "事件", "说明"),
                  ((r["origin"], r["session"], r["time"], f"{r['page']} #{r['seq']}",
                    r["label"], r["detail"]) for r in logs["timeline"]))
    if media:
        text(f"影像索引 · {len(media)} 项", "h2")
        table(("目录", "文件", "格式", "字节", "修改时间"),
              ((r["folder"], r["name"], r["kind"], r["size"], r["modified"]) for r in media))
    if "copied" in data:
        text("本机导入", "h2")
        table(("结果", "文件"), ((label, Path(p).name) for label, key in
              (("已复制", "copied"), ("跳过", "skipped")) for p in data[key]))
    if web:
        doc.append("</main></body></html>")
    return "\n".join(doc) + "\n"
