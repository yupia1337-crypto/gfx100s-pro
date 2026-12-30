"""Run the original assertions with the candidate version and job root."""
import runpy, sys
from pathlib import Path

key=sys.argv.pop(1)
if key not in ('ui','film','video'):
    raise ValueError(key)
source=Path(__file__).resolve().parent.parent/'field26'/('test_'+key+'.py')
sys.path.insert(0,str(source.parent))
if key=='film':
    runpy.run_path(str(source),run_name='__main__')
else:
    test=source.read_text('utf8')
    if test.count("work/0.26.00")!=1:raise ValueError('job location changed')
    test=test.replace("work/0.26.00","work/0.26.01")
    if key=='ui':
        test=test.replace("DIAG 0.26.00","DIAG 0.26.01").replace("诊断 0.26.00","诊断 0.26.01")
    exec(compile(test,str(source),'exec'),{'__file__':str(source),'__name__':'__main__'})
