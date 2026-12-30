"""Produce documented, reproducible optical and imprint comparisons. GPL-2.0-only."""
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import numpy as np

from lab import Recipe, develop, FIELD, STYLES, VERSION
from target import night


def board(folder):
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    faces=[ImageFont.truetype("C:/Windows/Fonts/msyh.ttc",k) for k in (22,16,14)]
    inp=night()
    table=Image.new("RGB",(1344,936),(19,22,27))
    d=ImageDraw.Draw(table)
    titles=("原图","红晕  ·  强","辉光  ·  强","红晕 + 辉光  ·  强")
    notes=("对照","Halation","Bloom","Halation + Bloom")
    metrics=[]
    for k,(r,b) in enumerate(((0,0),(3,0),(0,3),(3,3))):
        out,details=develop(inp,Recipe(red=r,glow=b))
        a=np.asarray(out).astype(np.int16)-np.asarray(inp)
        assert (k!=0)==bool(np.any(a))
        assert np.all(a[275:287,752:766]==0)
        assert np.all(a[66:74,750:767]==0)
        delta=a[293:309,753:767].mean(axis=(0,1))
        if r: assert delta[0]>delta[1]+13
        if not r and b: assert np.ptp(delta)<=1
        if b: assert a[326:342,753:767,1].mean()>2
        else: assert a[326:342,753:767,1].mean()<2
        metrics.append(f"{notes[k]} ΔRGB inner  {delta.round(1)}   pairs {details['pairs']}")
        x,y=24+(k%2)*656,12+(k//2)*436
        d.text((x,y+3),titles[k],font=faces[0],fill="#eeeeef")
        d.text((x+639,y+12),notes[k],font=faces[1],fill="#c2c8d2",anchor="ra")
        patch=out.crop((300,134,1228,682)).resize((640,378),Image.Resampling.LANCZOS)
        table.paste(patch,(x,y+43))
    d.text((24,896),f"GFX  /  {VERSION}       电脑渲染  ·  合成光源  ·  同一曝光  ·  关闭色表与日期戳",
           font=faces[1],fill="#b9c3cc")
    table.save(folder/"optics.png")
    date_sheet=Image.new("RGB",table.size,(19,22,27))
    d=ImageDraw.Draw(date_sheet)
    for k in range(4):
        a,stats=develop(inp,Recipe(style=k+1),"2026-12-29")
        assert stats['marks']>0
        x,y=24+(k%2)*656,12+(k//2)*436
        d.text((x,y+3),STYLES[k+1],font=faces[0],fill="#eeeeef")
        d.text((x+639,y+12),("ORANGE DOT","AMBER LED","WHITE PRINT","VERTICAL RED")[k],
               font=faces[1],fill="#c2c8d2",anchor="ra")
        crop=a.crop((a.width-640,a.height-378,a.width,a.height))
        date_sheet.paste(crop,(x,y+43))
    d.text((24,896),f"GFX  /  {VERSION}       电脑渲染  ·  合成样片右下角  ·  同一拍摄日期",
           font=faces[1],fill="#b9c3cc")
    date_sheet.save(folder/"dates.png")
    (folder/"bench.txt").write_text("\n".join(metrics)+"\nChecked white source, near spill and distant shadow.\n","utf8")
    print(*metrics,sep="\n")


if __name__=="__main__":
    board(FIELD/"examples")
