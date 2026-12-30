"""Run with studio/.venv/Scripts/python.exe -B -X utf8 studio/manager23/test_observe.py."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

if __package__:
    from . import observe
else:
    import observe

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
HISTORY = ROOT/"gfx-pro/history"
S692 = HISTORY/"field-0.22.00-692-700/GFXLOG"
ARCHIVE = HISTORY/"sd-E-0.22.01-20261229-103849-291/previous/GFXLOG"
RAW = ROOT/"studio/samples/4495.RAF"


def page(events, origin="SIM"):
    rows = [(1, 0, 0), (14, 0, 0)] + events
    lines = ["version,origin,session,block,count,seq,tick10,kind,a,b,lost"]
    for seq, (kind, a, b) in enumerate(rows, 1):
        lines.append(f"0.09.00,{origin},1,1,{len(rows)},{seq},100,{kind},{a},{b},0")
    lines.append(f"0.09.00,{origin},1,1,{len(rows)},{len(rows)},100,16,0,0,0")
    return ("\r\n".join(lines)+"\r\n").encode("ascii")


def gp(origin="SIM"):
    return ("version,origin,sequence,dropped,tick10,folder,number,kind,route,lut,lut_source,"
            "film,touch,hdf,filename,write_lost\r\n"
            f"0.08.00,{origin},1,0,100,980,71,JPG,B,35,SD,0,0,0,_DSF0071.JPG,0\r\n").encode("ascii")


class LocalCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=HERE, prefix="observe_test_")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)


class Library(LocalCase):
    def test_version_provenance(self):
        p = self.dir/"card"
        p.mkdir()
        for name in ("FFBOOT.BIN", "FFINIT.BIN", "GFXWALL.BIN"):
            (p/name).write_bytes(b"fixture")
        (p/"LUTS").mkdir()
        (p/"LUTS/Y23.CUB").write_bytes(b"sample")
        (p/"GFXLOG").mkdir()
        (p/"GFXLOG/GP000001.CSV").write_bytes(gp())
        (p/"GFXLOG/ENABLE.TXT").write_bytes(b"GFXPRO-CAPTURE-0.08.00\n")
        info = observe.card_info(p)
        self.assertIsNone(info["version"])
        self.assertTrue(info["has_boot"] and info["has_wallpaper"] and info["has_logs"])
        self.assertEqual(info["lut_count"], 1)
        header = self.dir/"verification.txt"
        header.write_text("GFX PRO 0.22.01 | local field candidate\nFrozen parent 0.22.00\n")
        self.assertEqual(observe.card_info(self.dir)["version"], "0.22.01")
        (p/"version.txt").write_text("0.22.00\n")
        conflict = observe.card_info(p)
        self.assertIsNone(conflict["version"])
        self.assertIn("冲突", conflict["warnings"][0])

    def test_index_dcim_only(self):
        p = self.dir/"DCIM/980YUPIA"
        p.mkdir(parents=True)
        for name in ("a.jpg", "b.RAF", "c.MOV", "d.mP4", "ignore.CSV"):
            (p/name).write_bytes(b"index-only")
        (p/"empty.JPG").touch()
        (self.dir/"old.JPG").write_bytes(b"ignored")
        rows = observe.index_media(self.dir)
        self.assertEqual({r["kind"] for r in rows}, {"JPG", "RAF", "MOV", "MP4"})
        self.assertTrue(all(r["folder"] == "980YUPIA" for r in rows))
        self.assertEqual(len(observe.index_media(p, limit=2)), 2)
        with self.assertRaises(ValueError):
            observe.index_media(self.dir, limit=0)
        with self.assertRaises(ValueError):
            observe.index_media(p/"..")

    def test_import_conflict_and_interruption(self):
        destination = self.dir/"imports"
        destination.mkdir()
        one, two = self.dir/"a", self.dir/"b"
        one.mkdir()
        two.mkdir()
        (one/"test.MOV").write_bytes(b"movie")
        (two/"test.MOV").write_bytes(b"another movie")
        result = observe.import_media([one/"test.MOV", two/"test.MOV", one/"missing.JPG"], destination)
        self.assertEqual(len(result["copied"]), 1)
        self.assertEqual(len(result["skipped"]), 2)
        self.assertEqual((destination/"test.MOV").stat().st_size, 5)
        self.assertTrue((one/"test.MOV").is_file() and (two/"test.MOV").is_file())
        (one/"fail.MOV").write_bytes(b"movie")
        with patch.object(observe.shutil, "copyfileobj", side_effect=OSError("截断")):
            result = observe.import_media(one/"fail.MOV", destination)
        self.assertEqual(result["copied"], [])
        self.assertEqual([p.name for p in destination.iterdir()], ["test.MOV"])

    def test_report_publication_race(self):
        final = self.dir/"concurrent.txt"

        def race(stream):
            stream.write(b"new")
            final.write_bytes(b"already here")
        with self.assertRaises(FileExistsError):
            observe._publish(final, race)
        self.assertEqual(final.stat().st_size, 12)
        self.assertEqual(len(list(self.dir.iterdir())), 1)


class Timeline(LocalCase):
    def test_panel_confirmation_separate_from_resume(self):
        raw = page([(5, 9, 11), (5, 10, 65), (18, 10, 65)])
        report = observe.analyze_pages({"BB000001.CSV":raw})
        self.assertFalse(report["warnings"])
        snapshot, saved, restored = report["shoulder"]
        self.assertEqual([snapshot["action"], saved["action"], restored["action"]],
                         ["壁纸设置快照", "确认壁纸设置", "开机恢复设置"])
        self.assertEqual((saved["slot"], saved["polarity"], saved["motion"]), (4, 1, 3))
        for invalid in (0, 109):
            with self.assertRaises(ValueError):
                observe.decode_event(5, 10, invalid)

    def test_wall_preference(self):
        raw = page([(5, 9, 1), (18, 10, 66), (18, 11, 1), (5, 9, 108)])
        result = observe.analyze_pages({"BB000001.CSV":raw})
        self.assertFalse(result["warnings"])
        off, restored, mark, last = result["shoulder"]
        self.assertEqual((off["polarity"], mark["value"], last["motion"]), (0, 1, 5))
        self.assertEqual((restored["slot"], restored["polarity"], restored["motion"]), (4, 2, 3))
        self.assertIn("2 fps", restored["label"])
        self.assertIn(restored["label"], next(e["detail"] for e in result["timeline"] if e["a"] == 10))

    def test_processing_and_profile(self):
        raw = page([(5, 8, (0x834 << 8) | 2), (10, 3, 2 | (1 << 2) | (4 << 4)),
                    (10, 6, 3), (10, 4, 2), (10, 5, 576), (18, 6, 1)])
        pages = {"BB000001.CSV": raw}
        r = observe.analyze_pages(pages)
        self.assertFalse(r["partial"])
        self.assertEqual([e["seq"] for e in r["fx"]], [4, 5, 6, 7])
        begin, date, end, duration = r["fx"]
        self.assertEqual((begin["halation"], begin["bloom"], begin["style"]), (2, 1, 4))
        self.assertEqual((date["date_source"], end["status"], duration["elapsed_ms"]),
                         ("EXIF", "FX RENDERED", 5760))
        self.assertEqual(observe.shoulder(pages)[0]["label"], "成功")
        self.assertEqual(r["lab_menu"][0]["setting"], "红晕")
        self.assertTrue(all(row["origin"] == "SIM" for row in r["timeline"]))
        (self.dir/"BB000001.CSV").write_bytes(raw)
        self.assertEqual(observe.read_logs(self.dir)["timeline"], r["timeline"])
        report = self.dir/"fx.txt"
        observe.export_report(report, r)
        self.assertIn("FX RENDERED", report.read_text(encoding="utf8"))

    def test_poweroff_diagnostics(self):
        self.assertFalse(observe.decode_event(18, 8, 0)["retained"])
        self.assertIn("未观察", observe.decode_event(18, 8, 1)["label"])
        flags = 2 | 4 | 16 | 32 | 0x880 | (0x880 << 3) | (2 << 17)
        word = (flags << 11) | (706 << 1) | 1
        result = observe.analyze_pages({"BB000001.CSV":page([(18, 8, word), (18, 7, 22)])})
        self.assertFalse(result["warnings"])
        trace, ready = result["shoulder"]
        self.assertEqual(trace["previous_session"], 706)
        for tag in ("极性缓存留图", "初始化缓存留图", "反色", "刷新请求已受理"):
            self.assertIn(tag, trace["label"])
        self.assertEqual((ready["slot"],ready["polarity"]), (6,2))
        for a, b in ((7, 0),(7, 3),(7, 25),(8, 2),(8, 2051),(8, 0x80000001)):
            with self.assertRaises(ValueError):
                observe.decode_event(18, a, b)

    def test_menu_and_fx_bounds(self):
        for i, length in enumerate((6, 6, 5, 5, 4, 4)):
            group = 0x830+i
            for value in range(length):
                e = observe.decode_event(5, 8, group << 8 | value)
                self.assertEqual((e["group"], e["value"]), (group, value))
            for a, value in [(8, length), (8, 255), (3, 1), (4, 0), (5, 1), (6, 2)]:
                with self.assertRaises(ValueError):
                    observe.decode_event(5, a, group << 8 | value)
        with self.assertRaises(ValueError):
            observe.decode_event(5, 8, 0x836 << 8)
        for k, a, low, high in [(10, 3, 1, 79), (10, 4, 2, 14), (10, 5, 0, 65535),
                                (10, 6, 0, 3), (18, 6, 0, 6)]:
            for value in {low, high}:
                self.assertEqual(observe.decode_event(k, a, value)["value"], value)
            for value in (low-1, high+1, True, 0x100000000):
                with self.assertRaises(ValueError):
                    observe.decode_event(k, a, value)
        for value in range(1, 80):
            e = observe.decode_event(10, 3, value)
            self.assertEqual(e["halation"] + 4*e["bloom"] + 16*e["style"], value)
        self.assertEqual([observe.decode_event(10, 4, b)["status"] for b in range(2, 13)],
                         ["FX RENDERED", "FX NO LIGHT", "FX STOCK ERROR", "FX UNSUPPORTED",
                          "FX BUSY", "FX NO WINDOW", "FX NO DATE", "FX STOPPED", "FX PARTIAL",
                          "FX DATE ONLY", "FX CHECK ORDER"])

    def test_fx_patch_results_and_reports(self):
        raw = page([(10, 4, code) for code in (3, 10, 11, 12, 13, 14)])
        (self.dir/"BB000001.CSV").write_bytes(raw)
        result = observe.read_logs(self.dir)
        self.assertFalse(result["partial"])
        self.assertEqual([e["status"] for e in result["fx"]], [
            "FX NO LIGHT", "FX PARTIAL", "FX DATE ONLY", "FX CHECK ORDER",
            "FX NO CHANGE", "FX DATE SKIP"])
        self.assertEqual([e["value"] for e in result["fx"]], [3, 10, 11, 12, 13, 14])
        self.assertIn("0.23.00", result["fx"][1]["label"])
        self.assertIn("中途停止", result["fx"][1]["label"])
        self.assertEqual(result["timeline"][-2]["detail"], result["fx"][-2]["label"])
        self.assertEqual(result["timeline"][-1]["detail"], result["fx"][-1]["label"])
        for suffix in (".html", ".txt"):
            report = self.dir/("fx-patch"+suffix)
            observe.export_report(report, result)
            text = report.read_text("utf8")
            for expected in ("已检出高光，影调未改变，未画日期", "光晕已写入，未画日期",
                             "0.23.01 表示中途停止", "0.23.00 也可能只漏画日期", "实拍 JPEG"):
                self.assertIn(expected, text)

    def test_fx_diagnostic_page_and_reports(self):
        raw = page([(10, 3, 1), (10, 9, 0x070600), (10, 7, 0x800000AB),
                    (10, 8, 2), (10, 4, 4), (10, 5, 71)])
        (self.dir/"BB000001.CSV").write_bytes(raw)
        result = observe.read_logs(self.dir)
        self.assertFalse(result["partial"], result["warnings"])
        begin, desc, stock, gate, status, elapsed = result["fx"]
        self.assertEqual((begin["halation"], elapsed["elapsed_ms"]), (1, 710))
        self.assertEqual((stock["stock_return"], stock["return_code"]), (0x800000AB, "R800000AB"))
        self.assertEqual((gate["gate_code"], gate["clarity"], gate["job_mode"]), ("G02", 0, 0))
        self.assertFalse(gate["clarity_read"] or gate["job_mode_read"])
        self.assertEqual(desc["descriptor_codes"], [0, 6, 7])
        self.assertEqual(status["status"], "FX STOCK ERROR")
        self.assertEqual([r["detail"] for r in result["timeline"][2:]], [e["label"] for e in result["fx"]])
        for suffix in (".txt", ".html"):
            dest = self.dir/("diagnostic"+suffix)
            observe.export_report(dest, result)
            report = dest.read_text("utf8")
            for term in ("日志解析 0.23.06", "R800000AB", "G02 模糊图描述", "清晰度 未读取", "作业模式 未读取",
                         "原图 0 通过", "模糊图 6 图像起点未对齐", "输出图 7 范围超限",
                         "FX STOCK ERROR", "原处理返回非零，扩展已跳过", "实拍 JPEG"):
                self.assertIn(term, report)
            for term in ("原处理返回错误", "JPEG 失败", "清晰度 0", "作业模式 0"):
                self.assertNotIn(term, report)

    def test_expanded_journal_and_completed_mode_zero(self):
        for number in (1025, 9999):
            raw = page([(10, 7, 1), (10, 8, 0xff00), (10, 4, 2), (11, 10, 0x16)])
            raw = raw.replace(b",SIM,1,1,", f",SIM,{number},{number},".encode())
            raw = raw.replace(b",14,0,0,0", f",14,{number-1},4,0".encode())
            report = observe.analyze_pages({f"BB{number:06}.CSV": raw})
            self.assertEqual(report["bb_count"], 6)
            self.assertEqual(report["gp_count"], 0)
            self.assertEqual(report["fx"][1]["job_mode"], 0)
            self.assertEqual(report["fx"][2]["status"], "FX RENDERED")
            self.assertNotIn("已跳过", report["fx"][0]["label"])
            self.assertIn("主辅名称不一致", report["timeline"][-1]["detail"])
        bad = raw.replace(b",SIM,9999,9999,", b",SIM,10000,10000,")
        self.assertEqual(observe.analyze_pages({"BB010000.CSV": bad})["bb_count"], 0)

    def test_fx_unread_and_measured_zero(self):
        values = (5, 6, 0xC80006, 0x020007, 0x02FF00, 0x02FF0C)
        result = observe.analyze_pages({"BB000001.CSV": page([(10, 8, b) for b in values])})
        self.assertFalse(result["partial"], result["warnings"])
        self.assertEqual([event["b"] for event in result["fx"]], list(values))
        self.assertEqual([row["detail"] for row in result["timeline"][2:]], [
            "G05 作业/标签 · 清晰度 未读取 · 作业模式 未读取",
            "G06 作业模式 · 清晰度 未读取 · 作业模式 0",
            "G06 作业模式 · 清晰度 未读取 · 作业模式 200",
            "G07 清晰度 · 清晰度 0 · 作业模式 2",
            "G00 通过 · 清晰度 -1 · 作业模式 2",
            "G12 输入变化 · 清晰度 -1 · 作业模式 2",
        ])
        for suffix in (".txt", ".html"):
            dest = self.dir/("fx-read-state"+suffix)
            observe.export_report(dest, result)
            report = dest.read_text("utf8")
            for row in result["timeline"][2:]:
                self.assertIn(row["detail"], report)

    def test_fx_diagnostic_bounds(self):
        for value, code in ((0, "R00000000"), (1, "R00000001"), (15, "R0000000F"), (0xFFFFFFFF, "RFFFFFFFF")):
            d = observe.decode_event(10, 7, value)
            self.assertEqual((d["value"], d["return_code"]), (value, code))
            self.assertEqual("跳过" in d["label"], value > 1)
            if value == 1:
                self.assertIn("请核对作业模式与处理结果", d["label"])
        reasons = ("通过", "原图描述", "模糊图描述", "输出图描述", "图像区域重叠",
                   "作业/标签", "作业模式", "清晰度", "取景状态", "驱动/布局",
                   "单张标志、录像或关机", "表位置或重叠", "输入变化")
        for reason, name in enumerate(reasons):
            for clarity, mode in ((-128, 255), (-1, 128), (0, 0), (127, 1)):
                b = reason | ((clarity & 255) << 8) | (mode << 16)
                d = observe.decode_event(10, 8, b)
                self.assertEqual((d["gate_code"], d["reason_label"], d["clarity"], d["job_mode"]),
                                 (f"G{reason:02d}", name, clarity, mode))
                self.assertEqual(d["clarity_read"], reason not in (1, 2, 3, 4, 5, 6))
                self.assertEqual(d["job_mode_read"], reason not in (1, 2, 3, 4, 5))
        labels = ("通过", "空或未对齐描述符", "行距", "行宽", "高度",
                  "高地址段", "图像起点未对齐", "范围超限")
        for i, image in enumerate(("原图", "模糊图", "输出图")):
            for n in range(1, 8):
                codes = [0, 0, 0]
                codes[i] = n
                d = observe.decode_event(10, 9, n << (i*8))
                self.assertEqual(d["descriptor_codes"], codes)
                self.assertIn(f"{image} {n} {labels[n]}", d["label"])
        for a in (7, 8, 9):
            for b in (-1, True, 0x100000000):
                with self.assertRaises(ValueError):observe.decode_event(10, a, b)
        for a, b in ((8, 13), (8, 0x1000000), (9, 0), (9, 8), (9, 0x0800),
                     (9, 0x080000), (9, 0x1000001), (10, 1)):
            with self.assertRaises(ValueError):observe.decode_event(10, a, b)
        raw = page([(10, 7, 0xFFFFFFFF), (10, 8, 0x1000000), (10, 9, 0x080000), (10, 8, 0)])
        result = observe.analyze_pages({"BB000001.CSV": raw})
        self.assertTrue(result["partial"])
        self.assertEqual([e["value"] for e in result["fx"]], [0xFFFFFFFF, 0])
        self.assertEqual(sum("越界" in e["label"] for e in result["timeline"]), 2)

    def test_fx_patch_invalid_neighbours(self):
        raw = page([(10, 4, code) for code in (1, 13, 15, 14)])
        result = observe.analyze_pages({"BB000001.CSV": raw})
        self.assertTrue(result["partial"])
        self.assertEqual([e["value"] for e in result["fx"]], [13, 14])
        self.assertEqual([r["b"] for r in result["timeline"] if "越界" in r["label"]], [1, 15])
        self.assertEqual(observe.analyze_pages({"BB000001.CSV": raw[:-1]})["fx"], [])

    def test_old_hdf_and_mixed_invalid(self):
        raw = page([(10, 1, 1), (10, 2, 1), (10, 3, 80), (10, 5, 65536),
                    (18, 6, 7), (5, 8, (0x835 << 8) | 3)])
        r = observe.analyze_pages({"BB000001.CSV": raw})
        self.assertTrue(r["partial"])
        self.assertEqual(r["fx"], [])
        self.assertEqual(r["shoulder"], [])
        self.assertEqual(len(r["lab_menu"]), 1)
        self.assertEqual([row["label"] for row in r["timeline"][2:4]], ["HDF 入口", "HDF 返回"])
        self.assertEqual(sum("越界" in row["label"] for row in r["timeline"]), 3)
        damaged = observe.analyze_pages({"BB000001.CSV": raw[:-1]})
        self.assertTrue(damaged["partial"])
        self.assertEqual(damaged["events"], [])
        self.assertEqual(damaged["timeline"], [])

    def test_s692_real(self):
        shutil.copytree(S692, self.dir/"GFXLOG")
        d = observe.scan(self.dir)
        json.dumps(d, allow_nan=False)
        r = d["logs"]
        self.assertEqual((r["bb_count"], r["gp_count"]), (34, 0))
        self.assertEqual([t["seq"] for t in r["timeline"]], list(range(1, 35)))
        self.assertEqual(r["sessions"][0]["lost"], 0)
        self.assertTrue(all(e["origin"] == "CAMERA" and e["session"] == 692 for e in r["timeline"]))
        self.assertEqual([e["b"] for e in r["shoulder"] if e["kind"] == 18 and e["a"] == 5], [0, 0, 0])
        self.assertEqual([e["b"] for e in r["shoulder"] if e["kind"] == 18 and e["a"] == 2], [1, 2, 1])
        self.assertTrue(r["partial"])  # Archive starts at BB692; session itself is intact.
        path = self.dir/"timeline.txt"
        observe.export_report(path, d)
        self.assertIn("返回零", path.read_text("utf8"))

    def test_real_history_legacy_and_bad_pages(self):
        shutil.copytree(ARCHIVE, self.dir/"GFXLOG")
        r = observe.read_logs(self.dir/"GFXLOG")
        self.assertTrue(r["partial"])
        self.assertTrue(any("损坏" in w for w in r["warnings"]))
        self.assertGreater(len(r["observations"]), 0)
        self.assertEqual((r["bb_count"], r["gp_count"], r["gp_linked"]), (3289, 6, 6))
        photos = [e for e in r["timeline"] if e["source"] == "GP"]
        self.assertEqual([e["session"] for e in photos], [250, 250, 250, 302, 302, 302])
        self.assertEqual(photos[-1]["filename"], "_DSF0070.JPG")
        self.assertIn("W+", photos[-1]["detail"])
        json.dumps(r, ensure_ascii=False, allow_nan=False)

    def test_private_tables_and_ambiguous_gp(self):
        (self.dir/"BB000001.CSV").write_bytes(page([(7, 2, 52), (7, 2, 35), (15, 1, 0),
                                                    (17, 10, 0), (18, 1, 3)]))
        (self.dir/"GP000001.CSV").write_bytes(gp())
        r = observe.read_logs(self.dir)
        self.assertFalse(r["partial"])
        self.assertEqual(r["gp_linked"], 1)
        self.assertIn("Y23", r["timeline"][2]["detail"])
        self.assertIn("USER.CUBE", r["timeline"][3]["detail"])
        self.assertIn("Y23", r["timeline"][5]["detail"])
        self.assertIn("原调用已返回", r["timeline"][6]["label"])
        self.assertIn("长度错误", r["timeline"][7]["detail"])
        (self.dir/"GP000002.CSV").write_bytes(gp())
        self.assertEqual(observe.read_logs(self.dir)["gp_linked"], 0)
        (self.dir/"GP000002.CSV").write_bytes(gp("CAMERA"))
        r = observe.read_logs(self.dir)
        self.assertEqual(r["gp_linked"], 1)
        self.assertIsNone(r["timeline"][-1]["session"])

    def test_bad_rows_do_not_create_evidence(self):
        (self.dir/"BB000001.CSV").write_bytes(page([(18, 1, 9), (18, 3, 0)]))
        (self.dir/"BB000002.CSV").write_bytes(b"truncated")
        (self.dir/"GP000001.CSV").write_bytes(gp()[:-1])
        r = observe.read_logs(self.dir)
        self.assertEqual((len(r["shoulder"]), r["gp_count"]), (1, 0))
        self.assertEqual(r["shoulder"][0]["label"], "已请求")
        self.assertTrue(r["partial"])


class Comparisons(LocalCase):
    def setUp(self):
        super().setUp()
        y, x = np.indices((512, 768))
        lights = [(120, 100), (650, 150), (370, 300), (610, 400)]
        dist = np.minimum.reduce([np.hypot(x-cx, y-cy) for cx, cy in lights])
        self.ring = (np.exp(-(dist/11)**2)*(dist > 5))[..., None]
        self.rgb = np.repeat(np.where(dist <= 5, 240, 28+8*np.sin(x/35)+5*np.cos(y/17))[..., None], 3, axis=2)
        self.base = self.fixture("base.png", self.rgb)

    def fixture(self, name, rgb):
        p = self.dir/name
        Image.fromarray(rgb.clip(0, 255).astype("uint8")).save(p)
        return p

    def test_reference_and_global_tint(self):
        r = observe.compare(self.base, self.base)
        self.assertTrue(r["comparable"])
        for field in ("delta_e", "delta_e_p95", "hist_distance", "brightness_delta", "glow", "red_halo"):
            self.assertEqual(r[field], 0)
        self.assertEqual(len(r["hist_a"]), 256)
        self.assertEqual(sum(r["hist_b"]), 768*512)
        warm = self.fixture("warm.png", self.rgb + [8, 1, 1])
        c = observe.compare(self.base, warm)
        self.assertGreater(c["delta_e"], 3)
        self.assertAlmostEqual(c["brightness_delta"], 2.488, places=2)
        self.assertEqual((c["glow"], c["red_halo"]), (0., 0.))

    def test_local_red_and_gray_rings(self):
        red = self.fixture("red.png", self.rgb + self.ring*[50, 20, 18])
        r = observe.compare(self.base, red)
        self.assertEqual(len(r["regions"]), 4)
        self.assertGreater(r["red_halo"], 10)
        self.assertGreater(r["glow"], 8)
        white = self.fixture("white.png", self.rgb + self.ring*30)
        c = observe.compare(self.base, white, [0, 0, .4, .5])
        self.assertEqual(len(c["regions"]), 1)
        self.assertEqual(c["red_halo"], 0)
        self.assertGreater(c["glow"], 10)
        self.assertEqual(sum(c["hist_a"]), c["width"]*c["height"])

    def test_offset_and_missing_highlight(self):
        moved = self.fixture("moved.png", np.roll(self.rgb, 6, axis=1))
        r = observe.compare(self.base, moved)
        self.assertFalse(r["comparable"])
        self.assertIsNone(r["red_halo"])
        self.assertEqual(r["hist_distance"], 0)
        self.assertGreater(r["delta_e"], 0)
        self.assertIsNone(observe.compare(self.base, self.base, [.01, .65, .3, .95])["glow"])
        with self.assertRaises(ValueError):
            observe.compare(self.base, moved, (0, 0, 2, 1))
        with self.assertRaises(ValueError):
            observe.compare(self.base, self.fixture("crop.png", self.rgb[:300]))

    def test_local_offset_and_broken_image(self):
        data = self.rgb.copy()
        data[60:145, 80:160] = np.roll(data[60:145, 80:160], 3, axis=1)
        r = observe.compare(self.base, self.fixture("partial.png", data))
        self.assertTrue(r["comparable"])
        self.assertEqual(len(r["regions"]), 3)
        self.assertEqual(r["glow"], 0)
        invalid = self.dir/"bad.JPG"
        invalid.write_bytes(b"bad")
        with self.assertRaises(ValueError):
            observe.photo_info(invalid)

    def test_real_raf_and_embedded_jpeg(self):
        import rawpy
        copy = self.dir/"4495.RAF"
        shutil.copyfile(RAW, copy)
        meta = observe.photo_info(copy)
        self.assertEqual((meta["make"], meta["model"], meta["camera_firmware"]), ("FUJIFILM", "GFX100S", "1.00"))
        self.assertEqual((meta["iso"], meta["aperture"], meta["shutter"]), ("100", "f/4", "1/170 s"))
        self.assertTrue(meta["raw_preview"])
        self.assertEqual(meta["preview_size"], [4000, 3000])
        with rawpy.imread(str(copy)) as raw:
            photo = self.dir/"4495.JPG"
            photo.write_bytes(raw.extract_thumb().data)
        self.assertEqual(observe.photo_info(photo)["lens"], "GF45mmF2.8 R WR")
        measurement = observe.compare(copy, photo)
        self.assertEqual(measurement["delta_e"], 0)
        self.assertFalse(measurement["comparable"])
        self.assertEqual(len(observe.index_media(self.dir)), 3)
        json.dumps(measurement, allow_nan=False)

    def test_html_and_escaped_text(self):
        data = observe.scan(self.dir)
        data["comparison"] = observe.compare(self.base, self.base)
        data["photo"] = observe.photo_info(self.base)
        data["warnings"].append("<script>demo</script>")
        filename = self.dir/"报告.html"
        self.assertEqual(observe.export_report(filename, data), str(filename))
        text = filename.read_text("utf8")
        self.assertIn("平均色差", text)
        self.assertIn("亮度分布对照", text)
        self.assertNotIn("<script>", text)
        self.assertIn("&lt;script&gt;", text)
        with self.assertRaises(FileExistsError):
            observe.export_report(filename, data)
        with self.assertRaises(ValueError):
            observe.export_report(self.dir/"bad.JPG", data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
