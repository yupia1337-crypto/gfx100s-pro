"""Check the full clinical lamp scene through the packaged camera application.
All frame buffers, clock values and services here are fixtures. No device I/O.
JPEG compression is on the host. SPDX-License-Identifier: GPL-2.0-only
"""
from pathlib import Path
import struct
import tempfile
import sys
import os
import json

os.environ["QT_QPA_PLATFORM"]="offscreen"
import numpy as np
from PIL import Image,ImageDraw,ImageFont
import lab,store,maintenance as mt,observe,optic_target,walls

sys.path.insert(0,str(lab.PRO/"field2301"))
import test_render as r

EX=lab.PRO/"field2301"/"examples"
W,H=11648,8736
OX,OY=(11664-W)//2,(8749-H)//2


def chart():
    # The same 12 lamps and coloured patches as the Camera Studio chart.
    src=np.asarray(optic_target.pattern().convert("YCbCr"))
    frame=np.empty((r.LINES,r.PITCH//4,4),dtype=np.uint8)
    frame[:]=(21,21,128,128)
    target=active(frame)
    x=(np.arange(W)*src.shape[1])//W
    for lo in range(0,H,256):
        end=min(lo+256,H)
        y=(np.arange(lo,end)*src.shape[0])//H
        pix=src[y[:,None],x]
        strip=target[lo:end]
        strip[:,:,0]=pix[:,::2,0]
        strip[:,:,1]=pix[:,1::2,0]
        strip[:,:,2:]=(pix[:,::2,1:].astype("u2")+pix[:,1::2,1:]+1)//2
    return frame


def active(frame):
    return frame[OY:OY+H,OX//2:(OX+W)//2]


def jpeg(frame,path):
    ycc=np.empty((H,W,3),dtype=np.uint8)
    pairs=active(frame)
    for c in (0,1):
        ycc[:,c::2,0]=pairs[:,:,c]
        ycc[:,c::2,1:]=pairs[:,:,2:]
    img=Image.frombytes("YCbCr",(W,H),ycc.tobytes())
    del ycc
    img.save(path,"JPEG",quality=95,subsampling=1)
    img.close()
    with Image.open(path) as im:
        assert im.size==(W,H)
        x,y=1189*W//1920,720*H//1440
        inset=im.crop((x-520,y-520,x+520,y+520)).resize((400,400),Image.Resampling.LANCZOS)
        stamp=im.crop((W-2530,H-1140,W-360,H-390)).resize((868,300),Image.Resampling.LANCZOS)
    return inset,stamp


class Scene(r.Stage):
    """Stream the complete padded 12288 x 9216 frame, including all split rows."""
    def open(self,owner,unused,low,high):
        g=self.g
        size,flags,ptr,handle=struct.unpack("<4I",g.get(g.reg(r.pc.f.SP),16))
        assert (owner,size,flags)==(21,r.BLOCK,0)
        assert self.active is None and len(self.calls)==1 and self.attempts<2*r.N
        offset=(self.attempts%r.N)*r.BLOCK
        assert high<<32|low==r.h.FRAMES[2]+offset
        self.window=slice(offset,min(offset+r.BLOCK,r.SIZE))
        self.first=self.attempts<r.N
        self.attempts+=1
        addr=r.DARK if self.first else r.WRITE
        payload=self.source[self.window].tobytes()
        g.put(addr,payload)
        self.active=(0x600+self.attempts,addr)
        self.cleaned=False
        g.u32(ptr,addr)
        g.u32(handle,self.active[0])
        return 0

    def close(self,handle,ptr,*unused):
        if not self.first:
            data=self.g.get(r.WRITE,self.window.stop-self.window.start)
            self.output[self.window]=np.frombuffer(data,dtype=np.uint8)
        return super().close(handle,ptr,*unused)

    def select(self,red,glow,style):
        g,f,d=self.g,r.pc.f,self.panel.disk
        d[r.CFG]=store.read(walls.BUNDLED,"GFXCFG.BIN")
        for group,value in ((0x834,red),(0x835,glow),(0x833,style)):
            if not value:continue
            child=self.child(group)
            g.u8(f.MODE,5)
            g.u8(f.OPEN,1)
            g.u32(f.LIST,child)
            g.u32(f.EVENT,f.OK)
            self.menu("opening",0)
            old=self.menu("get",group)
            self.menu("commit",group,old)
            g.u32(f.EVENT,0)
            assert self.menu("pred",group,value)==0 and self.menu("gate",1,group,value)==1
            self.menu("commit",group,value)
            g.u32(f.EVENT,f.OK)
            self.menu("commit",group,value)
            g.u32(f.LIST,g.w32(child+16))
            assert self.menu("get",group)==value
            self.menu("closing",0)
            g.u8(f.OPEN,0)
            g.u8(f.MODE,3)
            g.u32(f.LIST,0)
            g.u32(f.EVENT,0)
        assert tuple(g.call(g.sym["gfxp_lab_get"],i) for i in (3,4,5))==(style,red,glow)
        assert g.call(g.sym["gfxp_hdf_mode"])==0
        if style:
            until=d.now()+500
            d.worker(limit=1200,until=lambda: d.now()>=until and not (d.pending or d.open or d.wakes))
            d.check()
            assert not d.lost and not d.pending and not d.open and not d.frame
            assert d.opens.count(r.CFG)==1 and r.CFG not in d.creates
            assert g.call(g.sym["gfxp_wall_date_ready"])==1
            assert g.call(g.sym["gfxp_wall_date"])==0

    def expose(self,src,red,glow,style):
        g=self.g
        self.source=src.reshape(-1)
        buf=np.empty_like(src)
        self.output=buf.reshape(-1)
        self.select(red,glow,style)
        self.setup_frame(-1)
        self.result,self.calls,self.active,self.stop=0,[],None,None
        self.attempts=self.closes=self.clocks=0
        self.frame_writes.clear()
        self.gain_writes.clear()
        self.events.clear()
        g.u32(r.pc.STACK,r.h.POINTER)
        # Dense scene, separate instruction budget from the single lamp controls.
        ret=g.run(r.h.SITE,r.h.SITE+4,r.ARGS,limit=2_800_000_000)
        self.panel.disk.check()
        assert self.active is None and self.attempts==self.closes==2*r.N
        assert ret==0 and len(self.calls)==1 and self.calls[0][:2]==(r.ARGS,r.h.POINTER)
        assert not self.frame_writes and not self.gain_writes and not self.panel.writes
        assert self.events[0]==(3,red|(glow<<2)|(style<<4)) and self.events[-2]==(4,2),(self.events,self.status())
        assert self.status()==(2,20240229 if style else 0,0)
        assert self.clocks==int(bool(style))
        assert self.report()[0]=="FX RENDERED"
        return buf,self.report()


def prove(src,dst,red,bloom,stamp):
    changed=0
    for y in range(0,r.LINES,128):
        a,b=src[y:y+128],dst[y:y+128]
        delta=b.astype("i2")-a
        if not stamp:
            assert np.all(delta[:,:,:2]>=0)
            assert np.all(delta[:,:,2]<=0) and np.all(delta[:,:,3]>=0)
            bright=a[:,:,:2].max(axis=2)>=208
            assert not np.any(delta[bright])
            if not red:assert not np.any(delta[:,:,2:])
        changed+=int(np.count_nonzero(np.any(delta,axis=2)))
    assert 0<changed<r.SIZE//10
    for xx in (273,731,1189,1647):
        for yy in (283,720,1157):
            x,y=(OX+xx*W//1920)//2,OY+yy*H//1440
            assert np.array_equal(src[y,x],dst[y,x])
    assert np.array_equal(src[:64],dst[:64]) and np.array_equal(src[-64:],dst[-64:])
    assert np.array_equal(src[:,5912:],dst[:,5912:])
    return changed


def export_sheet(crops,sample,rows):
    out=Image.new("RGB",(1700,958),"#111720")
    p=ImageDraw.Draw(out)
    font=ImageFont.truetype("C:/Windows/Fonts/msyh.ttc",23)
    bold=ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc",34)
    p.text((25,24),"GFX PRO    /    0.23.01     ·     模拟相机渲染与 JPEG 回读",font=bold,fill="#FFFFFF")
    p.text((25,86),"同一灯点局部   ·   11648 × 8736 测试图   ·   机内程序在模拟环境执行，电脑编码   ·   非实拍",font=font,fill="#C1CCD7")
    for i,(name,im) in enumerate(zip(("关闭","Halation   强","Bloom   强","两项同时开启"),crops)):
        x=22+419*i
        out.paste(im,(x,155))
        p.text((x,573),name,font=bold,fill=("#FC9967" if i%2 else "#E6EFF8"))
        row=rows[i-1] if i else {"red_halo":0,"common_gain":0}
        p.text((x,631),f"红偏 {row['red_halo']:+.1f}   ·   共同增亮 {row['common_gain']:+.1f}",font=font,fill="#D9E2EB")
    out.paste(sample.resize((696,240),Image.Resampling.LANCZOS),(22,688))
    p.text((760,714),"拍摄日期    /    橘色点阵",font=bold,fill="#FCBC8C")
    p.text((760,777),"同一次模拟曝光的右下角。使用测试日期 2024.02.29。",font=font,fill="#FFFFFF")
    p.text((760,832),"上方为 12 个灯点周围相对远处的色差中位数，单位为 8 位码值。",font=font,fill="#C1CCD7")
    p.text((760,871),"采用 Y0 Y1 Cb Cr 排列。实际颜色、压缩与处理用时以机身为准。",font=font,fill="#C1CCD7")
    out.save(EX/"arm-scene.png")


def run():
    if not __debug__:raise RuntimeError("Run with assertions enabled")
    job=mt.release_job()
    EX.mkdir(parents=True,exist_ok=True)
    r.symbols(lab.PRO/"work"/lab.VERSION/job)
    rows=[]
    src=chart()
    with tempfile.TemporaryDirectory(dir=EX,prefix="scene-") as td:
        ref=Path(td)/"reference.jpg"
        crops=[jpeg(src,ref)[0]]
        for name,red,bloom,style,slot in (("red",3,0,0,"a"),("bloom",0,3,0,"b"),("both",3,3,1,"a")):
            print("Starting",name,slot,flush=True)
            with r.pc.machine(slot) as panel:
                stage=Scene(panel,slot)
                dst,status=stage.expose(src,red,bloom,style)
                changed=prove(src,dst,red,bloom,style)
                print(name,changed,status,flush=True)
            out=Path(td)/(name+".jpg")
            im,sample=jpeg(dst,out)
            crops.append(im)
            del dst
            rec=observe.compare(ref,out)
            info={k:rec[k] for k in ("red_halo","blue_halo","glow","common_gain","comparable","reasons")}
            info.update(mode=name,slot=slot.upper(),status=status,regions=len(rec["regions"]),changed_pairs=changed)
            print(info,flush=True)
            assert rec["comparable"] and len(rec["regions"])==12
            if red:assert rec["red_halo"]>10 and rec["blue_halo"]<0
            else:assert abs(rec["red_halo"])<1
            if bloom:assert rec["common_gain"]>2
            rows.append(info)
        assert rows[2]["common_gain"]>rows[0]["common_gain"]+2
        assert rows[2]["status"][1:] == ["DATE 20240229 A","H3 B3 D1 LAST01"]
        export_sheet(crops,sample,rows)
        record={"job":job,"model":"offline guest, synthetic 12-lamp chart; host JPEG 95 / 4:2:2",
                "active":[W,H],"frame":[r.PITCH//2,r.LINES],"packing":"Y0 Y1 Cb Cr","results":rows,
                "note":"Date from synthetic calendar. Does not measure camera rendering time or prove its pixel order."}
        dest=EX/"arm-scene.json"
        store.save_bytes(dest,store.json_data(record),replace=dest.exists())
        print("PASS ARM SCENE /",job,flush=True)


if __name__=="__main__":
    run()
