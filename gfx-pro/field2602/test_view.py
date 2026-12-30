"""Live-view geometry cache. Reuse the pre-existing rendering and bounds tests."""
import _ctypes, argparse, sys, tempfile, re
from pathlib import Path
from resident import WORK, BASE, PRO, require
sys.path.insert(0,str(PRO))
from field25 import test_glow as glow

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--job',required=True)
    job=p.parse_args().job
    require(__debug__ and re.fullmatch(r'run-\d{8}-\d{6}-\d{6}',job),'test job')
    target=Path('src/payload/src/pro_live_assist.c')
    code=(WORK/job/target).read_text('utf8')
    prior=(BASE/target).read_text('utf8')
    require(code.replace(glow.section(code),'')==prior.replace(glow.section(prior),''),'other plane changes')
    with tempfile.TemporaryDirectory(dir=WORK/job) as temp:
        libs=[]
        try:
            for label,text in [('original',glow.SOURCE.read_text('utf8')),('prior',prior),('after',code)]:
                libs.append(glow.compile_core(Path(temp),text,label))
            for w,h in [(1024,768),(1280,960)]:
                glow.check(libs[0],libs[2],w,h)
                a,b=[glow.Screen(lib,w,h) for lib in libs[1:]]
                for x,y in ((w//4, h//4),(18,24),(w//3,h//3)):
                    a.blank(); b.blank()
                    a.spot(x,y); b.spot(x,y)
                    for style in ((3,3,4),(1,2,3),(0,2,0),(3,0,0)):
                        require(a.draw(*style)==b.draw(*style) and a.reads==b.reads,'output drift')
            first=glow.Screen(libs[-1],1024,768)
            first.spot(260,192)
            require(first.draw() and first.reads==6144,'warmup')
            for width in (1280,1024,1280):
                sample=glow.Screen(libs[-1],width,3*width//4)
                sample.tick=first.tick
                require(not sample.draw(dt=1) and sample.reads==6144,'stale highlights after size change')
                require(not sample.draw(dt=1) and not sample.reads,'unexpected repeat sampling')
                first=sample
        finally:
            for lib in libs:_ctypes.FreeLibrary(lib._handle)
    print('PASS VIEW /',job)
if __name__=='__main__':main()
