"""Headless model/controller tests. No UI input, no webcam or card actions."""
from __future__ import annotations
import views_check as v
from pathlib import Path
import os,time,tempfile,unittest,threading
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QDate
import main,lab,walls,store,connect


class FakeFeed:
    def __init__(self):
        self.new=threading.Event()
        self.stop_flag=threading.Event()
    def start(self,push,status):
        self.push,self.status=push,status
        self.new.set()
        status({"status":"receiving","message":"TEST"})
        push(Image.new("RGB",(480,360),(120,130,100)),{"seq":1,"dropped":0,"usable":True})
        if not self.stop_flag.wait(15):raise TimeoutError("missing feed stop")
        return {"status":"stopped","message":"Stopped test source"}
    def stop(self):
        self.stop_flag.set()


class Pages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=main.QApplication.instance() or main.QApplication([])
        main.configure(cls.app)
        assert cls.app.platformName()=="offscreen"
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(prefix="gfx-qt-")
        self.addCleanup(self.t.cleanup)
        self.temp=Path(self.t.name)
        self.lib=store.Library(self.temp/"Library")
        self.w=main.Main(self.lib,testing=True)
        self.w.resize(1200,725)
        self.w.show()
        self.tick(.55)
    def tick(self,period=.23):
        v.wait(self.app,self.w,period)
    def tearDown(self):
        if "usb" in self.w.pages:self.w.pages["usb"].request_stop()
        self.tick(.15)
        self.assertFalse(self.w.jobs)
        self.w.close()
        self.app.processEvents()
    def until(self,condition,seconds=3):
        start=time.monotonic()
        while not condition():
            self.app.processEvents()
            time.sleep(.005)
            if time.monotonic()-start>seconds:raise AssertionError("page did not reach target state")
    def test_film_to_lab_to_family(self):
        f=self.w.switch("lut")
        self.tick(.45)
        self.assertEqual(len(f.rows),49)
        self.assertTrue(f.path)
        f.to_lab()
        self.tick(.5)
        p=self.w.get("lab")
        self.assertTrue(p.rendered is not None)
        self.assertEqual(Path(p.value().lut).name,"LOOK03.CUB")
        key="LOOK03.CUB"
        self.lib.set_film(key,self.lib.bytes("LUTS/Y01.CUB"),"自定义")
        f.changed(key)
        self.tick(.55)
        self.assertEqual(Path(p.value().lut),self.lib.drafts/"LUTS"/key)
        p.fill_recipe(lab.Recipe(style=3,manual="2026-01-01",glow=2,red=3))
        self.tick(.5)
        self.assertEqual(p.last_recipe,p.value())
        self.assertEqual(p.value().red,3)
        self.assertEqual(p.value().manual,"2026-01-01")
        self.assertEqual(p.value().lut,"")
        p.clear()
        self.tick(.43)
        self.assertEqual(p.value(),lab.Recipe())
    def test_wall_placement_animation_and_restart(self):
        p=self.w.switch("wall")
        self.assertEqual((p.slot,p.value()),(0,walls.Framing()))
        raw=p.raw
        p.set_value(walls.Framing(x=.85,y=.72,ratio=1.63))
        p.edit()
        self.tick()
        self.assertFalse(p.raw==raw)
        self.assertTrue(p.save())
        v1=p.raw
        p.load_slot(3)
        self.assertTrue(p.tick.isActive())
        p.load_slot(0)
        self.assertEqual(p.raw,v1)
        self.assertEqual(p.value(),walls.Framing(x=.85,y=.72,ratio=1.63))
        p.pick_profile(1)
        p.gauges.set(0)
        p.align.set(2)
        p.change_profile()
        p.fixed.setDate(QDate(2024,2,29))
        p.dates.set(1)
        p.change_date()
        self.assertTrue(p.save())
        configs,day=walls.parse_config(self.lib.bytes("GFXCFG.BIN"))
        self.assertEqual(day,"2024-02-29")
        self.assertEqual(configs[1][:2],(1,2))
        p.load_slot(5)
        frames=walls.unpack(p.raw)
        src=self.temp/"night.gif"
        frames[0].save(src,format="GIF",save_all=True,append_images=frames[1:],duration=700,loop=0)
        p.load_files([src])
        self.tick(.42)
        self.assertEqual(len(p.frames),4)
        self.assertEqual(p.motion.currentIndex(),2)
        self.assertTrue(p.tick.isActive())
        self.assertTrue(p.save())
        p.load_slot(0)
        self.assertFalse(p.tick.isActive())
        self.assertTrue(p.save())
        b=self.w.switch("boot")
        self.assertGreaterEqual(len(b.assets),3)
        b.load(lab.PACKAGE/"card")
        self.tick()
        self.assertEqual(b.info["current"],lab.VERSION)
        self.assertFalse(b.upgrade_btn.isEnabled() or b.write.isEnabled())
        self.assertFalse(self.w.busy("card"))
    def test_blank_level_recovers(self):
        p=self.w.switch("wall")
        p.load_slot(3)
        new=self.temp/"调节.png"
        f=Image.new("RGB",(560,255),"#353535")
        f.paste("#959595",(145,0,216,245))
        f.save(new)
        p.load_files([new])
        self.tick(.34)
        p.set_value(walls.Framing(threshold=210))
        p.edit()
        self.tick(.17)
        self.assertIsNone(p.raw)
        self.assertTrue(p.tx.isEnabled() and p.scale.isEnabled())
        p.set_value(walls.Framing(threshold=90))
        p.edit()
        self.tick()
        self.assertEqual(len(p.raw),8748)
    def test_camera_no_live_io(self):
        c=self.w.switch("usb")
        data={"devices":[],"wpd":{"message":"Test"},"webcam":{"available":True},
              "drives":[],"summary":"Camera test","warnings":[]}
        with patch.object(connect,"probe",return_value=data):
            c.detect()
            self.tick()
        self.assertFalse(c.drive.isEnabled())
        entry={"slot":2,"name":"A.JPG","kind":"JPG","size":106,"modified":"2026-12-28","folder":"101_FUJI"}
        c.accept_listing({"slots":[2],"media":[entry],"message":"Camera test","warnings":[]})
        self.assertEqual(c.items.rowCount(),1)
        c.engine=FakeFeed()
        c.select_page(1)
        c.start()
        self.until(lambda:c.captured is not None)
        self.assertTrue(self.w.busy("camera"))
        c.set_reference()
        self.assertIsNotNone(c.ref)
        c.engine.push(Image.new("RGB",(480,360),"#eeeeee"),{"seq":2,"dropped":0,"usable":False})
        self.until(lambda:c.captured is None)
        self.assertFalse(c.fix.isEnabled() or c.frame_export.isEnabled())
        c.engine.status({"status":"camera_warning","message":"test placeholder"})
        self.until(lambda:c.live_meta.text()=="test placeholder")
        c.engine.push(Image.new("RGB",(480,360),"#661144"),{"seq":3,"dropped":1,"usable":True})
        self.until(lambda:c.captured is not None)
        self.assertIn("通道差",c.clip.text())
        self.w.switch("media")
        self.tick()
        self.assertTrue(c.engine.stop_flag.is_set())
        self.assertIsNone(c.captured)
        self.assertFalse(self.w.busy("camera"))
    def test_history_to_media(self):
        p=self.w.switch("logs")
        p.load(lab.PRO/"history/field-0.22.00-692-700/GFXLOG")
        self.tick(.5)
        self.assertEqual(p.model.rowCount(),34)
        m=self.w.switch("media")
        q=self.temp/"still"
        q.mkdir()
        for k in range(3):
            f=Image.new("RGB",(764,572),f"#{k}1bb2f")
            f.save(q/f"DSCF{k:04}.JPG")
        m.load(q,"DSCF0001.JPG")
        self.tick(.65)
        self.assertEqual(m.file.name,"DSCF0001.JPG")
        self.assertIsNotNone(m.current_im)
        m.reference()
        empty=self.temp/"empty"
        empty.mkdir()
        m.load(empty)
        self.tick(.4)
        self.assertEqual(m.choose.rowCount(),0)
        self.assertIsNone(m.file)
        self.assertIsNone(m.current_im)


if __name__=="__main__":unittest.main()
