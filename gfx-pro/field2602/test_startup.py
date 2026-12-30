"""Packed ARM checks for the actual event producers, including pre-REC conditions."""
from resident import WORK, require
from test_panel import get

import argparse,struct,re

def test(job):
    g,s=get(job)
    def call(k,*args):return g.call(s[k],*args)
    def events():
        head=g.get(s['s_blackbox'])
        require(head<160,'journal length')
        return list(struct.iter_unpack('<4I',g.m.mem_read(s['bb_queue'],head*16)))
    def ui(tick,screen):
        g.word(0x5c104,tick)
        g.m.mem_write(0x1cc6424,struct.pack('<H',screen))
        call('gfxp_bb_ui',0x8044)
    opt=s['s_gfxp_values']
    require(call("gfxp_panel_mode")==1 and call("gfxp_lab_get",0)==0,"WALL01 positive")
    require([call("gfxp_lab_get",n) for n in range(6)]==[0,0,0,2,3,0],"boot effects")
    require(call("gfxp_touch_mode")==0 and call("gfxp_hdf_mode")==0,"unrelated options")
    require(call("wall_pending"),"automatic background load")
    g.put(opt+2,128)
    require(call("wall_pending"),"date independent of wall")
    g.put(opt+7,0)
    require(not call("wall_pending"),"explicit OFF ignored")
    g.put(opt+7,1)
    require(call('wall_pending'),'date must work with wallpaper OFF')
    g.put(opt+7,0)
    g.put(opt+2,1)
    require(call('wall_pending'),'active wallpaper ignored')
    g.put(opt+2,0)
    require(not call('wall_pending'),'OFF ignored')
    require(not events(),'unexpected startup activity')
    g.word(0x5c104,30)
    call('gfxp_boot26',1)
    call('gfxp_boot26',0)
    call('gfxp_boot26',7)
    ui(31,0x102)
    require(events()==[(30,12,26,1)],'inactive UI labelled ready')
    g.put(0x1cbfc98,3)
    ui(64,0x102)
    ui(65,0x102)
    ui(75,0x11c)
    ui(77,0x102)
    for i in [4,5,6,1,4,5,6]:
        g.word(0x5c104,100+i)
        call('gfxp_boot26',i)
    require([e for e in events() if e[1:3]==(12,26)]==
            [(t,12,26,i) for i,t in enumerate([30,64,75,104,105,106],1)],'timing marks')
    require((64,2,0,0) in events(),'ACTIVE')
    for choice in range(4):
        g.put(opt,choice)
        require(call('gfxp_diag_value',10)==(24+choice if choice else 100),'waiting code')
    for group,value in [(0x80d,3),(0x80d,4),(0x80f,3)]:
        call('gfxp_bb_menu',group,value,8)
    require([e[3] for e in events() if e[1:3]==(5,8)]==[0x80d03],'DIRECT journal range')
    for reason,t in [(1,160),(18,180)]:
        g.word(s['tc_down26'],(3<<8)|reason)
        ui(t,0x102)
        ui(t+1,0x102)
    require([e[3] for e in events() if e[1:3]==(19,3)]==[1,18],'DOWN mailbox')
    require(call('gfxp_wall_restore',2) and g.read(opt+2)==1,'WALL01 transfer')
    g.word(s['gfxp_wall_pref'],1)
    g.put(opt+2,128)
    require(call('gfxp_wall_restore',2) and not call('gfxp_panel_mode'),'explicit OFF superseded')
    print('ARM worker, REC, S1, panel and read milestones once, DIRECT and DOWN, off/active/date demand and preference')
    print('PASS STARTUP /',job.name)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--job',required=True)
    name=parser.parse_args().job
    require(re.fullmatch(r'run-\d{8}-\d{6}-\d{6}',name),'job')
    test(WORK/name)
