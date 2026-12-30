"""Render the offline guide using the actual desktop optics engine and panel resources."""
from pathlib import Path
import io,base64
import os,re
os.environ["QT_QPA_PLATFORM"]="offscreen"
from PIL import Image
import lab,store,walls,optic_target,target

HERE=Path(__file__).resolve().parent
ASSETS=lab.FIELD/"examples"
EX=lab.PRO/"field2301"/"examples"


def data(raw,ext="png"):
    return "data:image/"+ext+";base64,"+base64.b64encode(raw).decode("ascii")


def pack(im,kind="PNG"):
    b=io.BytesIO()
    im.save(b,kind,optimize=True)
    return data(b.getvalue(),kind.lower())


def album(movie=True):
    items=[]
    for i,name in enumerate(walls.STILLS):
        frames=walls.unpack((walls.BUNDLED/name).read_bytes())
        if movie and len(frames)>1:
            b=io.BytesIO()
            frames[0].save(b,"GIF",save_all=True,append_images=frames[1:],duration=500,loop=0,disposal=2)
            tag=data(b.getvalue(),"gif")
            (EX/("WALL%02d.gif"%(i+1))).write_bytes(b.getvalue())
        else:
            tag=pack(frames[0])
        items.append('<figure style="margin:0"><img style="image-rendering:pixelated" src="'+tag+'" alt="'+walls.NAMES[i]+
                     f'"><figcaption>{i+1:02}　{walls.NAMES[i]}</figcaption></figure>')
    return '<div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px">'+"".join(items)+"</div>"


def build():
    EX.mkdir(parents=True,exist_ok=True)
    night=target.night()
    placeholders={"album":album(),"target":pack(optic_target.pattern()),
                  "arm":data((EX/"arm-scene.png").read_bytes())}
    target_path=EX/"lamp-chart.png"
    store.save_bytes(target_path,base64.b64decode(placeholders["target"].split(",",1)[1]),
                     replace=target_path.exists())
    for k,red,glow in (("base",0,0),("red",3,0),("bloom",0,3),("both",3,3)):
        pic,stats=lab.develop(night,lab.Recipe(red=red,glow=glow))
        assert stats["changed"]==bool(red or glow)
        placeholders[k]=pack(pic)
    for name,path in (("lab","Studio/lab-1366.png"),("dates","dates.png"),("wall","Studio/wall-1366.png")):
        placeholders[name]=data((ASSETS/path).read_bytes())
    html=(HERE/"guide_template.html").read_text("utf8")
    for key,value in placeholders.items():
        marker="@@"+key+"@@"
        if html.count(marker)!=1:raise ValueError(key)
        html=html.replace(marker,value)
    assert "@@" not in html and 'src="http' not in html
    path=HERE/"使用说明.html"
    store.save_bytes(path,html.encode("utf8"),replace=path.exists())
    print(path.name,round(path.stat().st_size/1048576,2),"MiB")

if __name__=="__main__":build()
