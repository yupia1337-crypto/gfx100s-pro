"""Read a single bounded set of archived pages through the field22 decoders."""
from collections import Counter, defaultdict
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

PRO = Path(__file__).resolve().parents[2] / "gfx-pro"
_spec = spec_from_file_location("_manager23_field22", PRO/"field22/logs_reader.py")
reader = module_from_spec(_spec)
_spec.loader.exec_module(reader)
bb = reader._bb
legacy = reader._legacy
history = legacy._history
_FILM = {0: "扩展关闭", 32: "RA", 33: "FC", 34: "W+", 35: "USER.CUBE"}
_MENU = {0x451: "静态胶片", 0x454: "录像胶片", 0x80D: "触摸", 0x80E: "HDF",
         0x81F: "画幅", 0x82F: "滤镜强度"}
_LIMIT = {0x451: 37, 0x454: 37, 0x80D: 2, 0x80E: 3, 0x81F: 1, 0x82F: 4}
_SIMPLE = {1: "本轮日志开始", 2: "首次界面活动", 13: "后台心跳"}
LAB_MENU = {
    0x830: ("壁纸库", ("01", "02", "03", "04", "05", "06")),
    0x831: ("壁纸运动", ("静态", "0.5 fps", "1 fps", "2 fps", "柔雪", "轨道")),
    0x832: ("仪表", ("只显示图片", "简洁条", "经典仪表", "自定义 A", "自定义 B")),
    0x833: ("日期样式", ("关", "橙色点阵", "琥珀 LED", "白色印字", "竖向红字")),
    0x834: ("红晕", ("关", "弱", "标准", "强")),
    0x835: ("辉光", ("关", "弱", "标准", "强")),
}
FX_RESULTS = (
    ("FX RENDERED", "已执行渲染"), ("FX NO LIGHT", "无合适亮点"),
    ("FX STOCK ERROR", "原处理返回值或输出变化未通过检查，扩展已跳过"), ("FX UNSUPPORTED", "不支持"),
    ("FX BUSY", "忙"), ("FX NO WINDOW", "无处理窗口"), ("FX NO DATE", "无日期"),
    ("FX STOPPED", "已停止"),
    ("FX PARTIAL", "中途停止（0.23.00 也可能是光晕已写入但未画日期）"),
    ("FX DATE ONLY", "仅日期"),
    ("FX CHECK ORDER", "图像通道排列未通过初筛"),
    ("FX NO CHANGE", "已检出高光，影调未改变，未画日期"),
    ("FX DATE SKIP", "光晕已写入，未画日期"),
)
PROFILE = ("未读取", "成功", "缺失", "长度错", "格式错", "IO 错误", "忙")
DATES = ("无", "RTC", "手动", "EXIF")
FX_GATES = ("通过", "原图描述", "模糊图描述", "输出图描述", "图像区域重叠",
            "作业/标签", "作业模式", "清晰度", "取景状态", "驱动/布局",
            "单张标志、录像或关机", "表位置或重叠", "输入变化")
FX_IMAGES = ("原图", "模糊图", "输出图")
FX_DESCRIPTOR = ("通过", "空或未对齐描述符", "行距", "行宽", "高度",
                 "高地址段", "图像起点未对齐", "范围超限")
_STEPS = {
    3: ("关机请求", ("电源环 OFF", "关机标志置位", "进入关机模式前")),
    4: ("退出阶段", ("肩屏刷新入口", "刷新返回零", "刷新返回非零")),
    9: ("快门", ("半按画面", "快门画面", "返回取景", "触摸发出请求")),
}


def _event(topic, action, value, label, **fields):
    return dict(topic=topic, action=action, value=value, label=label, short=label, name=label, **fields)


def decode_event(kind, a, b, bank=None):
    """Extend the existing field22 decoder without modifying the shared module."""
    if any(type(x) is not int or not 0 <= x <= bb.U32 for x in (kind, a, b)):
        raise ValueError("事件字段必须是无符号整数")
    if kind == 5 and 0x830 <= (b >> 8) <= 0x836:
        group, value = divmod(b, 256)
        if a != 8 or group not in LAB_MENU or value >= len(LAB_MENU[group][1]):
            raise ValueError("实验菜单存值阶段或选项越界")
        name, values = LAB_MENU[group]
        return _event("shoulder" if group <= 0x832 else "fx_menu", "RAM 存值", value,
                      name + " · " + values[value], group=group, setting=name)
    if (kind, a) in ((5, 9), (5, 10), (18, 10)):
        if not 1 <= b <= 108:
            raise ValueError("肩屏记忆值越界")
        motion, code = divmod(b-1, 18)
        slot, mode = divmod(code, 3)
        action = "开机恢复设置" if kind == 18 else "壁纸设置快照" if a == 9 else "确认壁纸设置"
        return _event("shoulder", action, b,
                      f"壁纸 {slot+1:02} · {('原厂','正色','反色')[mode]} · {LAB_MENU[0x831][1][motion]}",
                      slot=slot+1, polarity=mode, motion=motion)
    if kind == 18 and a == 11:
        if b > 1:
            raise ValueError("肩屏角标状态越界")
        return _event("shoulder", "肩屏诊断角标", b, "本次开启" if b else "已关闭")
    if kind == 18 and a == 7:
        slot, mode = divmod(b, 4)
        if slot > 5 or mode not in (1, 2):
            raise ValueError("关机壁纸准备记录越界")
        return _event("shoulder", "关机前准备", b,
                      f"壁纸 {slot+1:02} · {('正色','反色')[mode-1]} · 普通刷新返回零",
                      slot=slot+1, polarity=mode)
    if kind == 18 and a == 8:
        if not b:
            return _event("shoulder", "上次关机", b, "无可恢复的内存记录", retained=False)
        word = b
        session = (word >> 1) & 2047
        if word & 0x80000001 != 1 or session > 1024:
            raise ValueError("关机阶段记录越界")
        b = (word >> 11) & ~1
        steps = [f"S{session}" if session else "会话号未知"]
        names = ("电源信号", "刷新请求已受理", "刷新请求被拒绝", "矩形更新开始",
                 "矩形更新返回零", "矩形更新失败")
        steps.extend(name for i, name in enumerate(names, 1) if b & (1 << i))
        paths = ("初始化", "普通", "反转", "极性")
        for i, name in enumerate(paths):
            if b & (1 << (i+11)):
                steps.append(name + "缓存留图")
            elif b & (1 << (i+7)):
                steps.append(name + "刷新进入")
        for i, name in enumerate(("刷新失败", "壁纸不可用或已切换", "正色", "反色",
                                  "刷新期间进入关机"), 15):
            if b & (1 << i):
                steps.append(name)
        if len(steps) == 1:
            steps.append("未观察到关机阶段")
        return _event("shoulder", "上次关机 · 内存记录", word, " · ".join(steps),
                      retained=True, previous_session=session)
    if kind == 18 and a == 6:
        if b >= len(PROFILE):
            raise ValueError("配置读取状态越界")
        return _event("shoulder", "配置读取", b, PROFILE[b])
    if kind == 10 and a not in (1, 2):
        if a == 3 and 1 <= b <= 79:
            halo, bloom, style = b & 3, (b >> 2) & 3, b >> 4
            return _event("fx", "开始处理", b,
                          f"红晕 {halo} · 辉光 {bloom} · 日期 {LAB_MENU[0x833][1][style]}",
                          halation=halo, bloom=bloom, style=style)
        if a == 4 and 2 <= b <= 14:
            status, message = FX_RESULTS[b-2]
            return _event("fx", "处理结果", b, f"{status} · {message}", status=status)
        if a == 5 and b <= 65535:
            return _event("fx", "处理耗时", b, f"{b*10} ms", elapsed_ms=b*10)
        if a == 6 and b < len(DATES):
            return _event("fx", "日期来源", b, DATES[b], date_source=DATES[b])
        if a == 7:
            code = f"R{b:08X}"
            note = ("原处理返回零" if not b else "返回 1，请核对作业模式与处理结果" if b == 1
                    else "原处理返回非零，扩展已跳过")
            return _event("fx", "原处理返回值", b, f"{code} · {note}",
                          stock_return=b, return_code=code)
        if a == 8 and b < 1 << 24:
            reason = b & 255
            if reason >= len(FX_GATES):
                raise ValueError("成像检查原因越界")
            clarity = (b >> 8) & 255
            if clarity >= 128:
                clarity -= 256
            mode = b >> 16
            code = f"G{reason:02d}"
            # The producer checks mode before clarity. Earlier exits pad unread fields.
            clarity_read = reason == 0 or reason >= 7
            job_mode_read = reason == 0 or reason >= 6
            shown_clarity = clarity if clarity_read else "未读取"
            shown_mode = mode if job_mode_read else "未读取"
            return _event("fx", "前后置检查", b,
                          f"{code} {FX_GATES[reason]} · 清晰度 {shown_clarity} · 作业模式 {shown_mode}",
                          gate_code=code, reason=reason, reason_label=FX_GATES[reason],
                          clarity=clarity, job_mode=mode,
                          clarity_read=clarity_read, job_mode_read=job_mode_read)
        if a == 9 and b and not (b & ~0x070707):
            codes = [(b >> shift) & 255 for shift in (0, 8, 16)]
            detail = " · ".join(f"{name} {code} {FX_DESCRIPTOR[code]}"
                                 for name, code in zip(FX_IMAGES, codes))
            return _event("fx", "图像描述符检查", b, detail, descriptor_codes=codes)
        raise ValueError("成像处理阶段或数值越界")
    return reader.decode_event(kind, a, b, bank)


# field22 constructs a private module chain per file import. Its validated
# reader calls this hook only on complete pages and isolates unknown events.
legacy.decode_event = decode_event


def _time(tick):
    seconds, cs = divmod(tick, 100)
    minutes, sec = divmod(seconds, 60)
    hour, minute = divmod(minutes, 60)
    return f"{hour:02}:{minute:02}:{sec:02}.{cs:02}"


def _key(row):
    return row["origin"], row["session"], row["seq"]


def _filter(a, b):
    if a in (1, 3) and (b == 0 or 32 <= b <= (34 if a == 1 else 37)):
        return ("预览光标" if a == 1 else "扩展胶片",
                "未选扩展预览" if a == 1 and not b else _FILM.get(b, f"胶片 {b}"))
    if a in (4, 5) and b <= 6:
        return ("静态路由" if a == 4 else "取景路由", f"处理模式 {b}")
    if a in (6, 7) and 1 <= b <= 4:
        return ("已填颜色矩阵" if a == 6 else "已填色调曲线", f"模式 {b}")
    if a in (8, 9) and 1 <= b <= 7:
        return ("ID4 共享表" if a == 8 else "ID5 监看表",
                ("RA 缓存", "FC 缓存", "W+ 缓存", "卡表", "RA 发布", "FC 发布", "W+ 发布")[b-1])
    if 10 <= a <= 13:
        if a == 12:
            d = history.decode_note(b)
        elif a == 13:
            d = history._selector(b)
        else:
            d = history._preview.decode(a, b)
        if d:
            context = d.get("film") or d.get("target") or ""
            return ("试选诊断", f"{d['mode']} {d['level']}% {context} {d.get('label') or d.get('reason')}")


def _describe(row, enriched):
    k, a, b = row["kind"], row["a"], row["b"]
    if enriched:
        group = {"shoulder": "肩屏", "fx_menu": "成像菜单", "fx": "成像"}.get(enriched.get("topic"), "滤镜")
        return f"{group} · {enriched['action']}", enriched["label"]
    if k in _SIMPLE and not a and not b:
        return _SIMPLE[k], ""
    if k in _STEPS:
        label, values = _STEPS[k]
        if 1 <= a <= len(values) and not b:
            return label, values[a-1]
    if k == 5:
        if a in (1, 2) and not b:
            return "菜单", "打开" if a == 1 else "关闭"
        if a == 7 and 1 <= b <= 3:
            return "取消恢复", ("主列表", "Fn", "Q 菜单")[b-1]
        group, value = divmod(b, 256)
        if a in reader.MENU and group in _MENU and value <= _LIMIT[group]:
            choice = f"{50+25*value}%" if group == 0x82F else str(value)
            return _MENU[group], f"{reader.MENU[a]} · {choice}"
    if k == 6:
        return _filter(a, b)
    if k == 8:
        if a == 1 and b <= 2:
            return "对焦状态", ("无", "搜索", "锁定")[b]
        if a == 2 and 1 <= b <= 11:
            return "触摸", ("轻触", "搜索", "未证实", "取消", "超时", "过期", "重复", "被保护条件拦截",
                          "匹配", "已发请求", "仅观察")[b-1]
    if k == 10:
        if a == 1 and 1 <= b <= 3:
            return "HDF 入口", ("弱", "标准", "强")[b-1]
        if a == 2 and 1 <= b <= 7:
            return "HDF 返回", ("已送达并恢复", "负清晰度", "不支持", "无窗口", "忙", "增益异常", "窗口变化")[b-1]
    if k == 11:
        if 1 <= a <= 5 and b in (1, 2):
            return ("拍摄保存", ("提交", "返回成功", "返回拒绝", "介质出错", "状态缺失")[a-1]
                    + (" JPG" if b == 1 else " RAF"))
        if a == 6 and 1 <= b <= 18:
            return "GP 筛选", f"W{b:02}"
        if a == 7 and 1 <= b <= 3:
            return "保存任务", ("0 → 0", "0 → 2", "2 → 0")[b-1]
        if a == 8 and b in (50, 75, 100, 125, 150):
            return "保存时滤镜强度", f"{b}%"
        if a == 9 and 1 <= b <= 7:
            return "GP 归属", history._preview.GP_REASONS[b]
        if a == 10 and 0 <= b < 48 and 1 <= b % 16 <= 8:
            reason = ("", "文件路径未填", "路径格式", "名称字符", "目录或文件号",
                      "辅助名称长度", "主辅名称不一致", "扩展名", "存储路由")[b % 16]
            return "保存应答 · 文件待核对", f"分量 {b >> 4} · {reason} · 未登记 GP"
    if k == 12:
        if 1 <= a <= 4 and not b:
            return "存储", ("GP 队列拒收", "DCF 无法识别", "路径不支持", "前端忙")[a-1]
        if a == 5 and b in (0, 1, 2, 3, bb.U32):
            return "首个成功组件", {0: "A", 1: "B", 2: "镜像", 3: "分流"}.get(b, "未知")
    if k == 14 and b <= 4:
        return "前次块检查", f"块 {a} · " + ("未见", "仅见活动", "关机请求", "退出阶段", "未知或缺损")[b]
    if k == 15 and a and not b:
        return "GP 已入队", f"序号 {a}，写入结果另查"
    if k == 17:
        d = bb.decode_video(a, b)
        if d:
            return "录像 · " + d["label"], d["detail"]


def _snapshot(directory, is_file):
    pages = {}
    for path in directory.iterdir():
        if not (legacy._GP.fullmatch(path.name) or bb.FILENAME.fullmatch(path.name)):
            continue
        if len(pages) >= 8192 + bb.MAX_BLOCK:
            raise ValueError("GFXLOG 页数超出支持范围")
        pages[path.name] = b""
        try:
            if is_file(path):
                with path.open("rb") as stream:
                    pages[path.name] = stream.read(bb.MAX_PAGE + 1)
        except OSError:
            pass  # Existing decoders flag unreadable or truncated pages.
    return pages


def _gp_title(row):
    item = row["look"]
    look = item["label"] if item else "滤镜未知"
    film = row["film"]
    if film:
        look = _FILM.get(film, f"胶片 {film}")
    name = row["filename"] or f"{row['kind']} · 文件名未知"
    return f"{name} · {row['route'] or '路由未知'} · {look} · {row['lut_source'] or '来源未知'}"


def read(directory, is_file):
    return analyze_pages(_snapshot(directory, is_file))


def analyze_pages(pages, bank=None):
    """Decode one local snapshot, excluding damaged pages and conflicting sequences."""
    if len(pages) > 8192 + bb.MAX_BLOCK:
        raise ValueError("GFXLOG 页数超出支持范围")
    report = reader.analyze_pages(pages, bank)
    video = bb.analyze_pages(pages)
    warnings = report["warnings"]
    rows = []
    bad = set(video["bad_blocks"])
    if video["sessions"]:
        for name, raw in pages.items():
            match = bb.FILENAME.fullmatch(name)
            if match and int(match[1]) not in bad:
                rows.extend(dict(r, page=name) for r in bb._page(int(match[1]), raw))
    counts = Counter(map(_key, rows))
    report["events"] = [e for e in report["events"] if counts[_key(e)] == 1]
    report["shoulder"] = [e for e in report["events"] if e.get("topic") == "shoulder"]
    report["fx"] = [e for e in report["events"] if e.get("topic") == "fx"]
    report["lab_menu"] = [e for e in report["events"] if e.get("group") in LAB_MENU]
    report["fx_note"] = ("处理结果记录机内调用阶段，影调、光晕和日期效果均以机主实拍 JPEG 为准。"
                         "仅自定义仪表或日期功能可能触发配置读取。")
    enriched = {_key(e): e for e in report["events"]}
    links = defaultdict(list)
    timeline = []
    unknown = 0
    for row in sorted(rows, key=lambda r: (r["origin"], r["session"], r["block"], r["seq"])):
        if counts[_key(row)] != 1:
            continue
        parts = _describe(row, enriched.get(_key(row)))
        if not parts:
            unknown += 1
            parts = ("未识别或越界", f"{row['kind']}/{row['a']}/{row['b']}，保留原值")
        label, detail = parts
        timeline.append(dict(row, source="BB", time=_time(row["tick10"]), label=label, detail=detail))
        if row["kind"] == 15 and row["a"] and not row["b"]:
            links[row["origin"], row["a"], row["tick10"]].append(row)
    bb_count = len(timeline)
    if unknown:
        warnings.append(f"有 {unknown} 条 BB 未识别或越界，未作结论")
    captures = report["captures"]
    gp_keys = [(r["origin"], r["sequence"], r["tick10"]) for r in captures]
    repetitions = Counter(gp_keys)
    paired = {}
    unmatched = []
    for key, row in zip(gp_keys, captures):
        matches = links.get(key, ())
        ref = matches[0] if repetitions[key] == len(matches) == 1 else None
        label = "拍摄 · 候选关联" if ref else "拍摄 · 未关联"
        entry = dict(origin=row["origin"], session=ref["session"] if ref else None,
                     seq=row["sequence"], tick10=row["tick10"], time=_time(row["tick10"]),
                     source="GP", page=row["page"], kind=row["kind"], a=None, b=None,
                     label=label, detail=_gp_title(row), filename=row["filename"])
        if ref:
            paired[_key(ref)] = entry
        else:
            unmatched.append(entry)
    combined = []
    for event in timeline:
        combined.append(event)
        gp = paired.get(_key(event))
        if gp:
            combined.append(gp)
    combined.extend(unmatched)
    report.update(timeline=combined, bb_count=bb_count, gp_count=len(captures),
                  sessions=video["sessions"], gp_linked=len(paired), partial=bool(warnings))
    return report


def shoulder(pages):
    return analyze_pages(pages)["shoulder"]
