"""Camera Studio tests use only temporary destinations and controlled input."""
import os
os.environ["QT_QPA_PLATFORM"]="offscreen"
import unittest
from unittest.mock import patch
import time
import tempfile
import threading
from pathlib import Path
import shutil
import numpy as np
from PIL import Image, ImageDraw
import lab,store,target,walls
import maintenance as mt
import darkroom,design,collection


class Local(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory(prefix="gfx23-tests-")
        self.addCleanup(t.cleanup)
        self.temp=Path(t.name)
        self.lib=store.Library(self.temp/"资料")
    def base(self,w=1101,h=775):
        pic=Image.new("RGB",(w,h),(35,35,35))
        draw=ImageDraw.Draw(pic)
        draw.ellipse((w//2-31,h//2-31,w//2+31,h//2+31),fill=(251,251,251))
        return pic
    def jpeg(self):
        f=self.temp/"机内样片.jpg"
        tags=Image.Exif()
        tags[274]=6
        tags[271]="FUJIFILM"
        tags[34665]={36867:"2024:02:29 12:34:56",34855:320}
        self.base().save(f,exif=tags,quality=98)
        return f


class Optics(Local):
    def test_held_core_and_far_shadow(self):
        scene=target.night()
        inp=np.asarray(scene).astype("int16")
        for h,b in ((1,0),(2,0),(3,0),(0,1),(0,2),(0,3),(3,3)):
            pic,s=lab.develop(scene,lab.Recipe(red=h,glow=b))
            self.assertTrue(s["changed"] and s["light"] and s["pairs"])
            d=np.asarray(pic)-inp
            self.assertFalse(np.any(d[275:287,752:766]))
            self.assertFalse(np.any(d[66:74,750:767]))
            inside=d[293:309,753:767].mean(axis=(0,1))
            if h:self.assertGreater(inside[0],inside[1]+4)
            else:self.assertLessEqual(np.ptp(inside),1)
            if b:self.assertGreater(inside[2],5)
            if h+b==1:prior=inside[0]
            if h+b in (2,3):
                self.assertGreater(inside[0],prior)
                prior=inside[0]
    def test_white_and_dark_are_protected(self):
        for v in (0,30,255):
            pic=Image.new("RGB",(603,450),(v,v,v))
            edited,meta=lab.develop(pic,lab.Recipe(red=3,glow=3))
            self.assertTrue(np.array_equal(edited,pic))
            self.assertEqual(meta["light"],v==255)
            self.assertFalse(meta["changed"])
            self.assertEqual(meta["pairs"],0)
    def test_styles_odd_width_rotation_and_original_date(self):
        f=self.jpeg()
        before=f.read_bytes()
        pic,day,_=lab.open_photo(f,0)
        self.assertEqual(day,"2024-02-29")
        self.assertEqual(pic.size,(775,1101))
        versions=[]
        for k in range(1,5):
            r=lab.Recipe(style=k,red=2,glow=2)
            target=self.temp/f"印相{k}.jpg"
            _,s=lab.export_jpeg(f,target,r)
            self.assertTrue(s["marks"] and s["changed"])
            self.assertEqual(s["date"],day)
            with Image.open(target) as img:
                img.load()
                self.assertEqual(img.size,pic.size)
                tags=img.getexif()
                self.assertEqual(tags[274],1)
                self.assertEqual(tags.get_ifd(34665)[36867],"2024:02:29 12:34:56")
                self.assertEqual(tags.get_ifd(34665)[34855],320)
                self.assertEqual(tags[271],"FUJIFILM")
                for old in versions:self.assertFalse(np.array_equal(img,old))
                versions.append(np.array(img))
            with self.assertRaises(ValueError):lab.export_jpeg(f,target,r)
        self.assertEqual(before,f.read_bytes())
        with self.assertRaises(ValueError):lab.export_jpeg(f,f,lab.Recipe())
        (self.temp/"DCIM").mkdir()
        with self.assertRaises(ValueError):lab.export_jpeg(f,self.temp/"DCIM/out.jpg",lab.Recipe())
    def test_date_manual_versus_exif(self):
        p=self.base()
        with self.assertRaises(ValueError):lab.develop(p,lab.Recipe(style=1))
        for bad in ("2025-02-29","1998-11-04","2100-01-01"):
            with self.assertRaises(ValueError):lab.develop(p,lab.Recipe(style=2,manual=bad))
        _,m=lab.develop(p,lab.Recipe(style=3,manual="2024-12-31"),"2026-01-01")
        self.assertEqual(m["date"],"2024-12-31")
        self.assertFalse(m["changed"])
        self.assertTrue(m["marks"]>0 and m["pairs"]>0)
        with self.assertRaises(ValueError):lab.develop(self.base(32,16),lab.Recipe(style=1,manual="2024-01-01"))
    def test_dehaze_and_recipe(self):
        data=self.base(942,706)
        dark=lab.film(data,lab.Recipe(haze=60))
        pale=lab.film(data,lab.Recipe(haze=-60))
        self.assertGreater(np.asarray(pale)[9,9].mean(),np.asarray(dark)[9,9].mean())
        p=self.temp/"工作中.cub"
        p.write_bytes(self.lib.bytes("LUTS/Y09.CUB"))
        saved=self.lib.remember("夜景  / 红晕",lab.Recipe(lut=str(p),strength=125,red=3,haze=-40,glow=1))
        name,r=self.lib.recall(saved)
        before=lab.table(r)
        self.assertEqual(r.red,3)
        self.assertEqual(r.glow,1)
        p.write_bytes(self.lib.bytes("LUTS/Y04.CUB"))
        self.assertFalse(np.array_equal(lab.table(lab.Recipe(lut=str(p))),lab.table(lab.Recipe(lut=r.lut))))
        self.assertTrue(np.array_equal(before,lab.table(self.lib.recall(saved)[1])))
    def test_cancel_recovery_and_collisions(self):
        f=self.jpeg()
        progress=[]
        end=threading.Event()
        def mark(msg):
            progress.append(msg)
            if len(progress)==2:end.set()
        dst,n,e,left=darkroom.batch_export([f,f,f],self.temp,lab.Recipe(style=1),end,mark)
        self.assertEqual((n,e,left),(2,0,1))
        self.assertEqual(len(list(dst.glob("*.jpg"))),2)
        self.assertIn("未处理 1", (dst/"导出记录.txt").read_text("utf-8-sig"))
        end.clear()
        dst,n,e,left=darkroom.batch_export([self.temp/"missing.jpg",f],self.temp,lab.Recipe(),end,lambda *_:None)
        self.assertEqual((n,e,left),(1,1,0))


class Panel(Local):
    def test_custom_01_exact(self):
        src=walls.read_input(walls.SOURCE)
        self.assertEqual(walls.Framing().placement(*src[0].size),(0,-22,304,274))
        data=walls.compile_paths([walls.SOURCE],walls.Framing())
        self.assertEqual(data,self.lib.bytes(walls.STILLS[0]))
        self.assertEqual(walls.Framing().threshold,134)
        self.assertFalse(walls.Framing().dither)
        a=walls.compile_file(src,walls.Framing(y=0))
        b=walls.compile_file(src,walls.Framing(y=1))
        self.assertNotEqual(a,b)
        for p in (a,b):self.assertEqual(walls.unpack(p)[0].size,(304,230))
        for x in (0,.5,1):
            f=walls.Framing(ratio=2.,x=x)
            self.assertEqual(f.placement(*src[0].size)[0],-round(304*x))
    def test_six_sources(self):
        kinds=[]
        for k in walls.STILLS:
            frames=walls.unpack(self.lib.bytes(k))
            kinds.append(len(frames))
            for i in range(6):
                for profile in (None,(1,0,75),(2,2,255)):
                    v=walls.preview(frames,i,3,profile)
                    self.assertEqual(v.size,(304,230))
        self.assertEqual(kinds,[1,1,1,4,1,4])
    def test_anim_and_four_frames(self):
        pics=[self.base(504,380).crop((i,0,i+386,351)) for i in (0,22,44,66)]
        names=[]
        for i,p in enumerate(pics):
            f=self.temp/f"fr{i}.png"
            p.save(f)
            names.append(f)
        gif=self.temp/"moon.gif"
        pics[0].save(gif,save_all=True,append_images=pics[1:],duration=450,loop=0)
        for files in (names,[gif]):
            d=walls.compile_paths(files,walls.Framing())
            self.assertEqual(d[:8],b"GFXANIM1")
            frames=walls.unpack(d)
            self.assertEqual(len(frames),4)
            self.assertFalse(np.array_equal(frames[0],frames[3]))
        with self.assertRaises(ValueError):design.source_set(names[:3])
        with self.assertRaises(ValueError):walls.unpack(b"GFXWALL1"+bytes(8740))
    def test_dials_and_date(self):
        p=[(2,1,255),(1,2,161)]
        data=walls.config_bytes(p,"2024-02-29")
        self.assertEqual(walls.parse_config(data),(p,"2024-02-29"))
        for bad in (data+b"\x00",data[:12]+b"\0"*4+data[16:],data[:-1],data[:16]+b"\0"*4+data[-4:]):
            with self.assertRaises(ValueError):walls.parse_config(bad)
        with self.assertRaises(ValueError):walls.config_bytes([(1,2,0)]*2)


class Vault(Local):
    def test_resource_count_and_colour_alias(self):
        self.assertEqual(mt.group(self.lib,0),())
        self.assertEqual(len(store.ASSETS),62)
        f="LOOK02.CUB"
        before=self.lib.bytes("LUTS/"+f)
        trial=self.lib.bytes("LUTS/RA.CUB")
        test=self.lib.bytes("LUTS/Y01.CUB")
        self.lib.set_film(f,trial,"客户覆写")
        self.lib.set_film(f,test,"新版本")
        h=mt.list_copies(self.lib)
        self.assertEqual(len(h),2)
        self.assertEqual(self.lib.bytes("LUTS/"+store.ALIAS[f]),test)
        self.assertEqual(len(mt.group(self.lib,2)),2)
        self.assertFalse(mt.group(self.lib,1))
        self.lib.restore_to_drafts(h[0][0])
        self.assertEqual(self.lib.captions()[f],"客户覆写")
        self.assertEqual(self.lib.bytes("LUTS/"+f),trial)
        self.lib.restore_to_drafts(h[1][0])
        self.assertNotIn(f,self.lib.captions())
        self.assertEqual(self.lib.bytes("LUTS/"+store.ALIAS[f]),before)
        folder=self.lib.export(self.temp)
        self.assertEqual(set(store.ASSETS),{p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()})
        for k in store.ASSETS:self.assertEqual(store.read(folder,k),self.lib.bytes(k))
    def test_rollbacks_are_lossless(self):
        card=self.temp/"模拟卡"
        card.mkdir()
        (card/"GFXLOG").mkdir()
        csv=card/"GFXLOG"/"BB000099.CSV"
        csv.write_text("retained","utf8")
        photos=card/"DCIM"
        photos.mkdir()
        photo=photos/"test.jpg"
        self.base().save(photo)
        prev=photo.read_bytes()
        keys=walls.STILLS[:3]
        for n,key in enumerate(keys):
            (card/key).write_bytes(self.lib.bytes(walls.STILLS[n+3]))
        original=[(card/v).read_bytes() for v in keys]
        save=store.save_bytes
        fault=[False]
        def drop(p,d,**kw):
            if Path(p)==card/keys[1] and not fault[0]:
                fault[0]=True
                # Simulate an OS error returned after publishing a file.
                save(p,d,**kw)
                raise OSError("interrupted after publish")
            return save(p,d,**kw)
        with patch.object(store,"_drive",return_value=card):
            with patch.object(store,"save_bytes",side_effect=drop):
                with self.assertRaisesRegex(OSError,"已恢复"):store.sync(self.lib,card,keys)
            self.assertTrue(fault[0])
            self.assertEqual(original,[(card/v).read_bytes() for v in keys])
            copy,changes=store.sync(self.lib,card,keys)
            self.assertEqual(changes,list(keys))
            self.assertEqual([self.lib.bytes(k) for k in keys],[(card/v).read_bytes() for v in keys])
            self.assertEqual(store.sync(self.lib,card,keys),(None,[]))
            store.sync(self.lib,card,keys,source=copy)
            self.assertEqual(original,[(card/v).read_bytes() for v in keys])
            with self.assertRaises(ValueError):store.sync(self.lib,card,["LUTS/LOOK01.CUB"])
        self.assertEqual(csv.read_text("utf8"),"retained")
        self.assertEqual(photo.read_bytes(),prev)
    def test_card_removed_while_writing_keeps_recovery(self):
        card=self.temp/"fixture"
        card.mkdir()
        keys=walls.STILLS[:2]
        initial={k:self.lib.bytes(walls.STILLS[3+i]) for i,k in enumerate(keys)}
        for k,data in initial.items():(card/k).write_bytes(data)
        def verify():
            if (card/keys[0]).read_bytes()!=initial[keys[0]]:
                raise OSError("media missing")
        data={k:self.lib.bytes(k) for k in keys}
        with self.assertRaisesRegex(OSError,"请保留介质"):
            store._replace(self.lib,card,data,"card",identity=verify)
        snap=mt.list_copies(self.lib)
        self.assertEqual(len(snap),1)
        self.assertEqual(self.lib.retrieve(snap[0][0]),initial)
    def test_reject_invalid_source_and_metadata(self):
        value=self.lib.bytes("LUTS/LOOK05.CUB")
        with self.assertRaises(ValueError):store.valid_cube(value[:110])
        with self.assertRaises(ValueError):store.valid_cube(b"DOMAIN_MIN 0 0 0\nDOMAIN_MIN 0 0 0\n"+value)
        with self.assertRaises(ValueError):store.valid_cube(value+b"\n1 0 0\n")
        with self.assertRaises(ValueError):store.validate("GFXWALL.BIN",b"GFXWALL1"+b"\xff"*8740)
        for n in ("LUTS/../../out.cub","../GFXCFG.BIN","FFINIT.BIN","DCIM/x.JPG","GFXLOG/Enable.txt"):
            with self.assertRaises(ValueError):self.lib.store(n,b"")
        with self.assertRaises(ValueError):store._drive(self.temp)
        with self.assertRaises(ValueError):mt.run_pipeline(self.lib,"deploy",self.temp)
        with self.assertRaises(ValueError):mt.run_pipeline(self.lib,"rollback",self.temp,"invalid")
        with self.assertRaises(ValueError):mt.run_pipeline(self.lib,"deploy --force",self.temp)
        self.assertEqual(mt.release_job(),store.JOB_FILE.read_text("utf8").strip())
    def test_panel_patch_and_rollback_record(self):
        release=self.temp/"0.23.02"
        d=self.temp/"card"
        name="sd-E-0.23.02-20261229-143323-636"
        ref=self.temp/"history"/name
        live=d/"GFXBACK"/"D2302-20261229-143323-636"
        job="run-20261229-143323-636863"
        for folder in (ref/"previous",live/"OLD",release/"card"):
            folder.mkdir(parents=True)
        for n in ("FFINIT.BIN","FFBOOT.BIN"):
            for folder in (ref/"previous",live/"OLD"):
                shutil.copyfile(lab.PACKAGE/"card"/n,folder/n)
            for folder in (d,release/"card"):
                (folder/n).write_bytes(("fixture "+n).encode("ascii"))
        for folder in (ref,live):
            (folder/"session.txt").write_text(f"0.23.01 -> 0.23.02\n{job}\n{name}\n","utf8")
        with patch.object(mt,"HISTORY",ref.parent), patch.object(store,"PANEL_PATCH",release):
            self.assertEqual(store.find_version(d),"0.23.02")
            self.assertEqual(mt.rollback_choices(d),[name])
            self.assertEqual(mt.patch_job(d,name),job)
            (live/"OLD"/"FFINIT.BIN").write_bytes(b"bad")
            self.assertFalse(mt.rollback_choices(d))
            (d/"FFBOOT.BIN").write_bytes(b"broken")
            self.assertFalse(store.find_version(d))

    def test_wall_patch_rollback_uses_matching_receipts(self):
        card=self.temp/"fixture"
        prior=self.temp/"0.23.02"
        current=self.temp/"0.23.03"
        stamp="20261230-121122-010"
        name="sd-E-0.23.03-"+stamp
        job="run-20261230-120101-100000"
        ref=self.temp/"history"/name
        live=card/"GFXBACK"/("D2303-"+stamp)
        text=f"0.23.02 -> 0.23.03\n{job}\n{name}\n"
        names=("FFINIT.BIN","FFBOOT.BIN")
        for directory in (ref/"previous",live/"OLD",prior/"card",current/"card"):
            directory.mkdir(parents=True)
        for n in names:
            for folder in (ref/"previous",live/"OLD",prior/"card"):
                (folder/n).write_bytes(("old "+n).encode("ascii"))
            for folder in (card,current/"card"):
                (folder/n).write_bytes(("new "+n).encode("ascii"))
        for folder in (ref,live):(folder/"session.txt").write_text(text,"utf8")
        receipt=ref/"rollback-20261230-140000-000.txt"
        def runner(cmd,**kwargs):
            self.assertEqual(cmd[-7:],["--field2303","--job",job,"--rollback","E","--backup",name])
            for n in names:shutil.copyfile(ref/"previous"/n,card/n)
            receipt.write_text(text+"Restored 0.23.02 pair.\n","utf8")
            return mt.subprocess.CompletedProcess(cmd,0,"PASS PIPELINE / "+job+"\n","")
        with (patch.object(mt,"HISTORY",ref.parent),patch.object(store,"PANEL_PATCH",prior),
              patch.object(store,"WALL_PATCH",current),patch.object(mt.subprocess,"run",side_effect=runner) as run,
              patch.object(mt,"Path",side_effect=lambda p:card if p=="E:/" else Path(p))):
            self.assertEqual(store.find_version(card),"0.23.03")
            self.assertEqual(mt.rollback_target("0.23.03"),"0.23.02")
            self.assertEqual(mt.rollback_target("0.23.02"),"0.23.01")
            self.assertEqual(mt.rollback_choices(card),[name])
            self.assertEqual(mt.patch_job(card,name),job)
            for bad in (text.replace("0.23.02","0.23.01"),text.replace(job,"invalid"),text.replace(name,name+"1")):
                for folder in (ref,live):(folder/"session.txt").write_text(bad,"utf8")
                self.assertFalse(mt.rollback_choices(card))
            (ref/"session.txt").write_text(text,"utf8")
            self.assertFalse(mt.rollback_choices(card))
            (live/"session.txt").write_text(text,"utf8")
            for folder in (ref/"previous",live/"OLD"):
                (folder/names[0]).write_bytes(b"other")
            self.assertFalse(mt.rollback_choices(card))
            for folder in (ref/"previous",live/"OLD"):
                shutil.copyfile(prior/"card"/names[0],folder/names[0])
            receipt.write_text(text,"utf8")
            with self.assertRaises(ValueError):mt.run_pipeline(self.lib,"rollback",card,name)
            receipt.unlink()
            shutil.copyfile(prior/"card"/names[0],card/names[0])
            self.assertFalse(store.find_version(card))
            with self.assertRaises(ValueError):mt.run_pipeline(self.lib,"rollback",card,name)
            shutil.copyfile(current/"card"/names[0],card/names[0])
            run.assert_not_called()
            msg,dest=mt.run_pipeline(self.lib,"rollback",card,name)
            run.assert_called_once()
            self.assertIn("0.23.02",msg)
            self.assertEqual(dest,receipt)
            self.assertEqual(store.find_version(card),"0.23.02")
            self.assertFalse(mt.rollback_choices(card))

    def test_menu_patch_rollback_one_version_at_a_time(self):
        self._patch_rollback("0.23.02","0.23.03","0.23.04","2303","2304")

    def test_display_patch_rollback_one_version_at_a_time(self):
        self._patch_rollback("0.23.03","0.23.04","0.23.05","2304","2305")

    def test_fx_patch_on_f_skips_local_display_build(self):
        self._patch_rollback("0.23.03","0.23.04","0.23.06","2304","2306","F")

    def _patch_rollback(self,older_version,prior_version,version,old_code,code,drive="E"):
        card=self.temp/"fixture"
        history=self.temp/"history"
        older,prior,current=(self.temp/v for v in (older_version,prior_version,version))
        pair=("FFINIT.BIN","FFBOOT.BIN")
        for package in (older,prior,current):
            (package/"card").mkdir(parents=True)
            for file in pair:
                (package/"card"/file).write_text(package.name+" "+file,"ascii")
        shutil.copytree(current/"card",card)
        stamp="20261230-163322-001"
        def record(prior,current,code,job,letter="E"):
            name=f"sd-{letter}-{current.name}-{stamp}"
            ref=history/name
            mirror=card/"GFXBACK"/("D"+code+"-"+stamp)
            text=f"{prior.name} -> {current.name}\n{job}\n{name}\n"
            for dest in (ref/"previous",mirror/"OLD"):
                shutil.copytree(prior/"card",dest)
                (dest.parent/"session.txt").write_text(text,"utf8")
            return name,ref,mirror,text
        old,*_=record(older,prior,old_code,"run-20261230-153300-100000")
        job="run-20261230-163300-100000"
        name,ref,mirror,text=record(prior,current,code,job,drive)
        receipt=ref/"rollback-20261230-170000-000.txt"
        (card/"GFXLOG").mkdir()
        log=card/"GFXLOG"/"BB000888.CSV"
        log.write_text("retained","ascii")
        def runner(cmd,**kwargs):
            self.assertEqual(cmd[-7:],["--field"+code,"--job",job,"--rollback",drive,"--backup",name])
            for file in pair:shutil.copyfile(ref/"previous"/file,card/file)
            receipt.write_text(text+f"Restored {prior_version} pair.\n","utf8")
            return mt.subprocess.CompletedProcess(cmd,0,"PASS PIPELINE / "+job+"\n","")
        with (patch.object(mt,"HISTORY",history),patch.object(store,"PANEL_PATCH",self.temp/"0.23.02"),
              patch.object(store,"WALL_PATCH",self.temp/"0.23.03"),patch.object(store,"MENU_PATCH",self.temp/"0.23.04"),
              patch.object(store,"DISPLAY_PATCH",self.temp/"0.23.05"),patch.object(store,"FX_PATCH",self.temp/"0.23.06"),
              patch.object(mt.subprocess,"run",side_effect=runner) as run,
              patch.object(mt,"Path",side_effect=lambda p:card if p==drive+":/" else Path(p))):
            self.assertEqual(store.find_version(card),version)
            self.assertEqual(mt.rollback_target(version),prior_version)
            self.assertEqual(mt.rollback_choices(card),[name])
            info=mt.inventory(card)
            self.assertEqual((info["current"],info["logs"],info["choices"]),(version,1,[name]))
            self.assertTrue(info["has_boot"] and info["rollback_root"])
            self.assertEqual((info["e"],info["f"],info["rollback_drive"]),(drive=="E",drive=="F",drive))
            other="F" if drive=="E" else "E"
            wrong=name.replace("sd-"+drive+"-","sd-"+other+"-")
            self.assertIsNone(mt.PATCH_ISSUE.fullmatch(wrong))
            with self.assertRaises(ValueError):mt.run_pipeline(self.lib,"rollback",card,wrong)
            with patch.object(mt,"Path",side_effect=lambda p:card if p==other+":/" else Path(p)):
                self.assertFalse(mt.inventory(card)["choices"])
                with self.assertRaises(ValueError):mt.run_pipeline(self.lib,"rollback",card,name)
            if drive=="F":
                for action in ("preflight","deploy"):
                    with self.assertRaises(ValueError):mt.run_pipeline(self.lib,action,card)
                (current/"verification.txt").write_text(f"GFX PRO {version}\n","utf8")
                package_info=mt.inventory(current)
                self.assertEqual((package_info["root"],package_info["current"]),(current/"card",version))
                self.assertFalse(package_info["rollback_root"] or package_info["choices"])
                for folder in (ref/"previous",mirror/"OLD"):
                    (folder/pair[1]).write_text("0.23.05 "+pair[1],"ascii")
                self.assertFalse(mt.inventory(card)["choices"])
                for folder in (ref/"previous",mirror/"OLD"):
                    shutil.copyfile(prior/"card"/pair[1],folder/pair[1])
                for folder in (ref,mirror):
                    (folder/"session.txt").write_text(text.replace(prior_version,"0.23.05"),"utf8")
                self.assertFalse(mt.rollback_choices(card))
            with self.assertRaises(ValueError):mt.run_pipeline(self.lib,"rollback",card,old)
            for folder in (ref,mirror):
                (folder/"session.txt").write_text(text.replace(prior_version,older_version),"utf8")
            self.assertFalse(mt.rollback_choices(card))
            (ref/"session.txt").write_text(text,"utf8")
            self.assertFalse(mt.rollback_choices(card))
            (mirror/"session.txt").write_text(text,"utf8")
            for folder in (ref/"previous",mirror/"OLD"):
                shutil.copyfile(older/"card"/pair[0],folder/pair[0])
            self.assertFalse(mt.rollback_choices(card))
            for folder in (ref/"previous",mirror/"OLD"):
                shutil.copyfile(prior/"card"/pair[0],folder/pair[0])
            shutil.copyfile(prior/"card"/pair[1],card/pair[1])
            self.assertFalse(store.find_version(card))
            with self.assertRaises(ValueError):mt.run_pipeline(self.lib,"rollback",card,name)
            shutil.copyfile(current/"card"/pair[1],card/pair[1])
            run.assert_not_called()
            msg,dest=mt.run_pipeline(self.lib,"rollback",card,name)
            run.assert_called_once()
            self.assertIn(prior_version,msg)
            self.assertEqual(dest,receipt)
            self.assertEqual(store.find_version(card),prior_version)
            self.assertEqual(log.read_text("ascii"),"retained")
            self.assertEqual(mt.inventory(card)["choices"],[old] if drive=="E" else [])
            if drive=="F":
                with patch.object(mt,"Path",side_effect=lambda p:card if p=="E:/" else Path(p)):
                    self.assertEqual(mt.inventory(card)["choices"],[old])
            with self.assertRaises(ValueError):mt.run_pipeline(self.lib,"rollback",card,name)
            run.assert_called_once()

    def test_patch_resources_require_same_version(self):
        card=self.temp/"fixture"
        prior=self.temp/"0.23.02"
        current=self.temp/"0.23.03"
        menu=self.temp/"0.23.04"
        display=self.temp/"0.23.05"
        fx=self.temp/"0.23.06"
        card.mkdir()
        for release in (prior,current,menu,display,fx):
            (release/"card").mkdir(parents=True)
            for n in ("FFINIT.BIN","FFBOOT.BIN"):
                (release/"card"/n).write_text(release.name+n,"ascii")
        for key in store.ASSETS:
            (card/key).parent.mkdir(exist_ok=True)
            (card/key).write_bytes(self.lib.bytes(key))
        key=walls.STILLS[0]
        alt=self.lib.bytes(walls.STILLS[3])
        with (patch.object(store,"PANEL_PATCH",prior),patch.object(store,"WALL_PATCH",current),
              patch.object(store,"MENU_PATCH",menu),patch.object(store,"DISPLAY_PATCH",display),
              patch.object(store,"FX_PATCH",fx),
              patch.object(store,"_drive",return_value=card)):
            for release,other in ((prior,current),(current,prior),(menu,current),(display,menu),(fx,menu)):
                for n in ("FFINIT.BIN","FFBOOT.BIN"):
                    shutil.copyfile(release/"card"/n,card/n)
                self.assertIn(release.name,store.RESOURCE_VERSIONS)
                self.assertEqual(store.find_version(card),release.name)
                (card/key).write_bytes(alt)
                with self.assertRaisesRegex(ValueError,"版本已变化"):
                    store.sync(self.lib,card,[key],expected_version=other.name)
                self.assertEqual((card/key).read_bytes(),alt)
                saved=self.lib.retrieve(store.backup(self.lib,card))
                self.assertEqual(set(saved),set(store.ASSETS))
                self.assertEqual(saved[key],alt)
                snap,changed=store.sync(self.lib,card,[key],expected_version=release.name)
                self.assertEqual(changed,[key])
                self.assertEqual(self.lib.retrieve(snap)[key],alt)
                self.assertEqual((card/key).read_bytes(),self.lib.bytes(key))
                self.assertEqual(store.find_version(card),release.name)

    def test_boot_pair_and_transaction_in_sandbox(self):
        d=self.temp/"fixture"
        d.mkdir()
        for p in (lab.PRIOR,lab.PACKAGE):
            for b in ("FFBOOT.BIN","FFINIT.BIN"):
                shutil.copyfile(p/"card"/b,d/b)
            self.assertEqual(store.find_version(d),p.name)
        (d/"FFINIT.BIN").write_bytes(b"broken")
        self.assertFalse(store.find_version(d))
        name="sd-E-0.23.01-20261230-142233-311"
        ref=self.temp/"history"/name
        live=d/"GFXBACK"/"D2301-20261230-142233-311"
        (ref/"previous").mkdir(parents=True)
        live.mkdir(parents=True)
        text=f"0.22.01 -> 0.23.01\n{mt.release_job()}\n{name}\n"
        for folder in (ref,live):(folder/"session.txt").write_text(text,"utf8")
        with patch.object(mt,"HISTORY",ref.parent):
            self.assertEqual(mt.rollback_choices(d),[name])
            (live/"session.txt").write_text("wrong\n","utf8")
            self.assertFalse(mt.rollback_choices(d))
    def test_external_cube_always_reloaded(self):
        f=self.temp/"手动调色.cube"
        f.write_bytes(self.lib.bytes("LUTS/Y01.CUB"))
        r=lab.Recipe(lut=str(f))
        v=lab.table(r)
        f.write_bytes(self.lib.bytes("LUTS/Y02.CUB"))
        self.assertFalse(np.array_equal(v,lab.table(r)))
        data,_,_=store.convert(f)
        self.assertEqual(len(data.splitlines()),4100)
        store.valid_cube(data)
    def test_real_library(self):
        paths=[self.lib.file(store.exact_key(n)) for n in store.SLOTS]
        b=collection.make_icons(paths,self.base())
        self.assertEqual(len(b),49)
        self.assertTrue(all(p and p.size==(84,56) for p in b))
        for k in range(-100,101,20):
            table=lab.table(lab.Recipe(lut=str(paths[2]),haze=k))
            self.assertEqual(table.shape,(4096,3))
            self.assertTrue(np.isfinite(table).all() and table.min()>=0 and table.max()<=1)


if __name__=="__main__":unittest.main()
