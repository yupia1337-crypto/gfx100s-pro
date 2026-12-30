"""Import an owner-copied GFXBOX via the versioned offline viewer."""
from pathlib import Path
import json,re,subprocess,shutil

PRO=Path(__file__).resolve().parent.parent

def archive(path):
    path=Path(path).absolute()
    if path.drive.lower()!=PRO.drive.lower() or '..' in path.parts:
        return None
    folder=path if path.name.upper()=='GFXBOX' else path/'GFXBOX'
    if any(p.is_symlink() or p.is_junction() for p in (*reversed(folder.parents),folder)):
        return None
    return folder if folder.is_dir() else None

def observe(folder):
    files=[]
    for path in folder.iterdir():
        if not re.fullmatch(r'BB[0-9]{6}\.CSV',path.name,re.I):continue
        if len(files)>=9999:raise ValueError('日志页数超过上限')
        if path.is_symlink() or path.is_junction() or not path.is_file():
            raise ValueError('需要原始日志文件')
        with path.open('rb') as stream:
            files.append((path.name,stream.read(1025).decode('ascii','replace')))
    if not files:return []
    node=shutil.which('node')
    if not node:raise RuntimeError('未找到 Node.js，可直接使用离线黑匣子查看器。')
    result=subprocess.run([node,PRO/'blackbox/viewer/events.cjs'],cwd=PRO,input=json.dumps(files),
                          capture_output=True,text=True,encoding='utf8',timeout=60)
    if result.returncode:raise ValueError(result.stderr.strip())
    return json.loads(result.stdout)
