"""Run baseline routing tests and verify the compact resident catalog in both languages."""
import runpy, sys
from pathlib import Path

key=sys.argv.pop(1)
if key not in ('ui','film','video'):
    raise ValueError(key)
source=Path(__file__).resolve().parent.parent/'field26'/('test_'+key+'.py')
sys.path.insert(0,str(source.parent))
if key=='film':
    print("0.26.00 upstream dispatcher baseline only. See SKY and IMAGE for candidate checks.",flush=True)
    runpy.run_path(str(source),run_name='__main__')
else:
    test=source.read_text('utf8')
    if test.count("work/0.26.00")!=1:raise ValueError('job location changed')
    test=test.replace("work/0.26.00","work/0.26.03")
    if key=='ui':
        test=test.replace("DIAG 0.26.00","DIAG 0.26.03").replace("诊断 0.26.00","诊断 0.26.03")
        from gallery import NEW
        test=test.replace('    assert page._ui25_names == targets',"""    if not unit:
        for label in ('MOVIE GUIDE','MOVIE MODE > 4K','MOVIE MODE > OG'): del targets[label]
        targets.update("""+repr(NEW)+""")
    assert page._ui25_names == targets""")
        test=test.replace('    sample(fx+48,"WALL06  READY","壁纸06 就绪")','    sample(fx+48,"WALL06  READY","壁纸06 就绪")\n    sample(fx+48,"WALL15  READY","壁纸15 就绪")')
        start=test.index('    for i in range(1,40):',test.index('def candidate('))
        stop=test.index('    render(u,page)',start)
        test=test[:start]+'''    choices=[]
    for n in range(67):
        key=old.read(u.cpu,a+8*n)
        if key==0x7ffffffe:break
        if 13<=key<=51:choices.append((key,n))
    else:raise ValueError("Unterminated CUSTOM")
    (key,n),=choices
    assert key==13
    short,ptr=(old.read(u.cpu,b+n*48+i) for i in (4,8))
    assert all(pool<=v<pool+8448 for v in (short,ptr))
    for on,off,label in (("ON","OFF","Y25 SKY BLOCKS"),("开","关","Y25 蓝天建筑")):
        language(u,on,off)
        assert old.text_at(u,short)=="Y25"
        assert old.text_at(u,ptr)==label
    u=make()
''' +test[stop:]
        test=test.replace('Resident I.Q., Y01..39,','Resident I.Q., Y25 SKY BLOCKS,')
    exec(compile(test,str(source),'exec'),{'__file__':str(source),'__name__':'__main__'})
