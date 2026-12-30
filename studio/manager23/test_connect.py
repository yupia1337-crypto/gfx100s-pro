"""Offline adapters only. No PnP, COM, device listing or FFmpeg launch."""
from io import BytesIO
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

if __package__:
    from . import connect
else:
    import connect

HERE = Path(__file__).resolve().parent


class Folder:
    IsFolder = True
    IsFileSystem = False

    def __init__(self, name, *children):
        self.Name = name
        self.children = list(children)
        self.GetFolder = self
        self.Count = len(self.children)

    def NameSpace(self, number):
        if number != 17:
            raise AssertionError(number)
        return self

    def Items(self):
        return self

    def Item(self, n):
        return self.children[n]


class Media:
    IsFolder = False

    def __init__(self, name, content):
        self.Name = name.rsplit(".", 1)[0]
        self.real = name
        self.content = content
        self.ModifyDate = "2026-12-29T11:09:22"
        self.Size = len(content)

    def ExtendedProperty(self, k):
        return {"System.FileName": self.real, "System.Size": self.Size}.get(k)


class Stream(BytesIO):
    Read = BytesIO.read


def slot(n, *photos):
    return Folder(f"SLOT {n}", Folder("DCIM", Folder("980YUPIA", *photos)),
                  Folder("GFXLOG", Media("GP000001.CSV", b"fake")))


def camera(*slots):
    return Folder("FUJIFILM GFX100S", Folder("External Memory", *slots))


def pc(*devices):
    return Folder("PC", Folder("Phone"), Folder("GFX100S II"), *devices)


def jpeg():
    stream = BytesIO()
    Image.new("RGB", (64, 64), (16, 32, 48)).save(stream, format="JPEG")
    return stream.getvalue()


class Offline(unittest.TestCase):
    def setUp(self):
        # Importing the module or running a test must never probe a real device.
        self.enterContext(patch.object(connect.subprocess, "Popen", side_effect=AssertionError("unexpected launch")))
        self.enterContext(patch.object(connect, "_worker", side_effect=AssertionError("unexpected COM")))
        self.enterContext(patch.object(connect, "_removable", side_effect=AssertionError("unexpected drive query")))


class Discovery(Offline):
    def test_failed_windows_service(self):
        endpoint = connect._live._parse_listing('[in#0 @ 123] "Webcam" (video)')
        with patch.object(connect, "_call", side_effect=OSError("未取得设备列表")), patch.object(
                connect._live, "probe", return_value=endpoint):
            r = connect.probe()
        self.assertFalse(r["connected"])
        self.assertFalse(r["webcam"]["available"])
        self.assertEqual(r["wpd"]["status"], "unavailable")
        self.assertIn("未取得设备列表", r["warnings"])

    def test_virtual_webcam_only(self):
        endpoint = connect._live._parse_listing('[in#0 @ 123] "FUJIFILM X Webcam 2" (video)')
        hardware = dict(devices=[], drives=[], warnings=[], wpd=connect._wpd_summary([]))
        with patch.object(connect, "_call", return_value=hardware), patch.object(connect._live, "probe", return_value=endpoint):
            r = connect.probe()
        self.assertFalse(r["connected"])
        self.assertTrue(r["webcam"]["available"])
        self.assertFalse(r["wpd"]["available"])
        self.assertIn("尚未打开", r["summary"])

    def test_usb_summary_excludes_other_and_virtual(self):
        nodes = [SimpleNamespace(Name=name, Status="OK", PNPDeviceID=path) for name, path in [
            ("GFX100S", r"USB\test\001"), ("FUJIFILM X Webcam 2", r"ROOT\test"),
            ("FUJIFILM X Webcam", r"USB\test"), ("Webcam", r"USB\other")]]
        self.assertEqual(connect._physical(nodes), [dict(name="GFX100S", kind="USB", status="OK")])
        summary = connect._wpd_summary(connect._cameras(pc(camera(slot(2)))))
        self.assertEqual(summary["devices"], ["FUJIFILM GFX100S"])
        self.assertTrue(summary["available"])

    def test_no_camera_multiple_and_missing_slots(self):
        self.assertEqual(connect._browse(pc())["status"], "no_device")
        self.assertEqual(connect._browse(pc(camera(), camera()))["status"], "ambiguous")
        with self.assertRaises(OSError):
            connect._browse(pc(camera()))
        empty = connect._browse(pc(camera(slot(2))))
        self.assertEqual((empty["status"], empty["slots"]), ("empty", ["2"]))
        with patch.object(connect, "_call", side_effect=OSError("操作超时")):
            self.assertEqual(connect.list_media()["status"], "unavailable")


class Transfer(Offline):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory(dir=HERE, prefix="connect_fixture_")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root/"导入"
        self.picture = Media("_DSF0071.JPG", jpeg())
        self.raw = Media("_DSF0071.RAF", b"raw")
        self.video = Media("DSCF0072.MOV", b"video")
        self.other = Media("_DSF0071.JPG", jpeg())
        self.shell = pc(camera(slot(1, self.other, Media("extra.bin", b"x")),
                               slot(2, self.picture, self.raw, self.video, Media("../hidden.JPG", jpeg()))))
        self.opens = []

        def call(action, timeout, **request):
            if action == "list":
                return connect._browse(self.shell)
            self.assertEqual(action, "receive")
            return connect._receive(self.shell, **request)

        def stream(item):
            self.opens.append(item)
            return Stream(item.content)

        self.enterContext(patch.object(connect, "_call", side_effect=call))
        self.enterContext(patch.object(connect._shell, "open_stream", side_effect=stream))
        self.enterContext(patch.object(connect._shell, "shell_copy", side_effect=AssertionError("unexpected copy")))
        self.listing = connect.list_media()
        self.assertFalse(self.opens)

    def selected(self, slot, kind):
        return next(row for row in self.listing["media"] if row["slot"] == slot and row["kind"] == kind)

    def test_only_selected_two_slots_and_video(self):
        self.assertEqual(self.listing["slots"], ["1", "2"])
        self.assertEqual(len(self.listing["media"]), 4)
        selected = [self.selected("2", k) for k in ("JPG", "MOV")]
        progress = []
        result = connect.import_selected(selected, self.output, on_progress=progress.append)
        self.assertEqual(self.opens, [self.picture, self.video])
        self.assertEqual([Path(p).name for p in result["copied"]], ["_DSF0071.JPG", "DSCF0072.MOV"])
        self.assertEqual([d["done"] for d in progress], [1, 2])
        self.assertEqual(len(list(self.output.iterdir())), 2)
        self.assertEqual(self.picture.Size, (self.output/"_DSF0071.JPG").stat().st_size)
        self.assertFalse(result["warnings"])
        self.assertFalse(result["cancelled"])

    def test_name_collision_and_second_attempt(self):
        rows = [self.selected(n, "JPG") for n in ("1", "2")]
        result = connect.import_selected(rows, self.output)
        self.assertEqual((len(result["copied"]), len(result["skipped"])), (1, 1))
        self.opens.clear()
        retry = connect.import_selected(rows, self.output)
        self.assertEqual(len(retry["skipped"]), 2)
        self.assertEqual(self.opens, [])

    def test_change_before_transfer_and_short_read(self):
        self.picture.ModifyDate = "2026-12-29T12:50:00"
        self.raw.content = b""
        result = connect.import_selected([self.selected("2", "JPG"), self.selected("2", "RAF")], self.output)
        self.assertEqual(result["copied"], [])
        self.assertEqual(self.opens, [self.raw])
        self.assertEqual(len(result["skipped"]), 2)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_stale_device_and_invalid_selection(self):
        row = self.selected("2", "JPG")
        self.shell = pc()
        result = connect.import_selected([row, dict(row, name="../other"), dict(row, slot="1")], self.output)
        self.assertEqual(len(result["skipped"]), 3)
        self.assertFalse(self.opens)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_damaged_jpeg_and_large_movie(self):
        self.picture.content = b"a"*self.picture.Size
        self.video.Size = 5*1024**3
        self.listing = connect.list_media()
        self.assertEqual(self.selected("2", "MOV")["size"], self.video.Size)
        result = connect.import_selected([self.selected("2", "JPG")], self.output)
        self.assertEqual(len(result["skipped"]), 1)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_cancel_and_local_index(self):
        stop = threading.Event()
        stop.set()
        result = connect.import_selected([self.selected("2","RAF")], self.output, stop_event=stop)
        self.assertTrue(result["cancelled"])
        self.assertFalse(self.opens)
        self.assertFalse(self.output.exists())
        local = self.root/"photo.jpg"
        local.write_bytes(jpeg())
        rows = connect._backend().index_media(self.root)
        result = connect.import_selected(rows, self.output)
        self.assertTrue(result["copied"])
        local.write_bytes(b"in progress")
        self.assertTrue(connect.import_selected(rows, self.root/"second")["skipped"])

    def test_cancel_after_first_copy(self):
        stop = threading.Event()
        result = connect.import_selected([self.selected("2", k) for k in ("JPG", "MOV")], self.output,
                                         on_progress=lambda _: stop.set(), stop_event=stop)
        self.assertTrue(result["cancelled"])
        self.assertEqual(result["remaining"], 1)
        self.assertEqual([p.name for p in self.output.iterdir()], ["_DSF0071.JPG"])


def frame(seq, **extra):
    image = Image.new("RGB", (16, 16))
    meta = dict(origin="USB", seq=seq, device="FUJIFILM X Webcam 2", dropped=0,
                freeze_candidate=False, camera_warning=False, standby=False)
    image.info["gfx_live"] = dict(meta, **extra)
    return image


class Live(Offline):
    def test_drop_placeholders_and_release_on_disconnect(self):
        view, frames, states, closed = connect.LiveView(), [], [], []

        def stream(source, timeout, stop_event, on_status):
            self.assertTrue(view.running)
            self.assertEqual(source, "usb")
            on_status(dict(status="opening", message="打开"))
            try:
                yield frame(1, standby=True)
                yield frame(2, standby=True, camera_warning=True)
                yield frame(3)
                yield frame(4, freeze_candidate=True)
                raise connect._live.SourceError("disconnected", "掉线")
            finally:
                closed.append(True)

        with patch.object(connect._live, "frames", stream):
            end = view.start(lambda _, meta: frames.append(meta), states.append)
        self.assertEqual([s["status"] for s in states],
                         ["opening","standby","camera_warning","receiving","freeze_candidate","disconnected"])
        self.assertEqual([f["seq"] for f in frames], [3, 4])
        self.assertEqual([f["usable"] for f in frames], [True, False])
        self.assertEqual((end["received"], end["delivered"]), (4, 2))
        self.assertFalse(view.running)
        self.assertEqual(closed, [True])

    def test_stop_from_another_thread_and_exclusive_access(self):
        view, started, closed, replies = connect.LiveView(), threading.Event(), threading.Event(), []

        def stream(source, timeout, stop_event, on_status):
            try:
                started.set()
                stop_event.wait(3)
                yield frame(1)
            finally:
                closed.set()

        def run():
            replies.append(view.start(lambda *_: None, lambda _: None))

        with patch.object(connect._live, "frames", stream):
            worker = threading.Thread(target=run)
            worker.start()
            self.assertTrue(started.wait(2))
            try:
                self.assertTrue(view.running)
                self.assertEqual(connect.list_media()["status"], "busy")
                with self.assertRaises(RuntimeError):
                    view.start(lambda *_: None, lambda _: None)
            finally:
                view.stop()
                worker.join(4)
        self.assertTrue(closed.is_set())
        self.assertFalse(view.running)
        self.assertEqual(replies[0]["status"], "stopped")

    def test_timeout_and_recovery_after_callback_exception(self):
        view = connect.LiveView()
        def stream(*args, **kw):
            yield frame(1)
            raise connect._live.SourceError("timeout", "等待超时")
        def fail(*args):
            raise RuntimeError("模拟回调失败")
        with patch.object(connect._live, "frames", stream):
            with self.assertRaisesRegex(RuntimeError, "模拟回调失败"):
                view.start(fail, lambda _: None)
            self.assertFalse(view.running)
            result = view.start(lambda *_: None, lambda _: None)
        self.assertEqual(result["status"], "timeout")
        self.assertFalse(view.running)


if __name__ == "__main__":
    unittest.main(verbosity=2)
