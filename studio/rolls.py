"""Private six-slot rolls. No filesystem paths from an archive are ever used."""
from dataclasses import dataclass
from datetime import datetime
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata

import numpy as np

import looks as L
import slot_store as store
from slot_store import names, card_write

FORMAT = 'GFXROLL 1'
MAX_SIZE = 6*1024*1024
MAX_META = 8192
ID = re.compile(r'roll-\d{8}-\d{6}-\d{6}', re.ASCII)
REV = re.compile(r'v([0-9]{8})\.gfxroll')
RUN = re.compile(r'run-\d{8}-\d{6}-\d{6}', re.ASCII)
ROW = r'(?:0\.[0-9]{6}|1\.000000)'
RGB = re.compile(fr'(?:{ROW} {ROW} {ROW}\n){{35937}}')
HEADER = 'LUT_3D_SIZE 33\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n'
if tuple(n+'.cube' for n in L.NAMES)!=names.FILES:
    raise RuntimeError('请使用配套的六槽工具。')


def title(value):
    if (type(value) is not str or not 1<=len(value)<=32 or value!=value.strip()
            or any(not c.isprintable() for c in value)):
        raise ValueError('胶卷名称和电脑别名限 1～32 个可见字符，首尾不留空格。')
    return ''.join(unicodedata.normalize('NFKC',value).casefold().split())


def meta(data):
    if type(data) is not dict or set(data)!={'format','title','aliases','credits','menu'} or data['format']!=FORMAT:
        raise ValueError('不支持的胶卷格式。')
    title(data['title'])
    names.validate(data['menu'])
    for item in data['menu']['slots']:
        if 'RAM' in item['long'].split():
            raise ValueError('机身长名请避开 RAM 状态词。')
    for field in ('aliases','credits'):
        if type(data[field]) is not list or len(data[field])!=6:
            raise ValueError('缺少六槽信息。')
    if len({title(alias) for alias in data['aliases']})!=6:
        raise ValueError('电脑别名重复，请按槽位区分。')
    owners={title(value):i for i,s in enumerate(data['menu']['slots']) for value in (s['short'],s['long'])}
    if any(owners.get(title(alias),i)!=i for i,alias in enumerate(data['aliases'])):
        raise ValueError('电脑别名与其他槽的机身名称或短码冲突。')
    if not all(type(c) is str and re.fullmatch('[ -~]{1,120}',c) for c in data['credits']):
        raise ValueError('来源信息损坏。')
    return data


def credit(text):
    return re.sub('[^ -~]','?',text)[:120] or 'GFX Color Studio'


def body(table):
    if (not isinstance(table,np.ndarray) or table.shape!=L.GRID.shape or
            not np.isfinite(table).all() or np.any((table<0)|(table>1))):
        raise ValueError('仅接受完整的 33³、0～1 颜色表。')
    buf=io.StringIO()
    np.savetxt(buf,np.maximum(table,0.),fmt='%.6f')
    return buf.getvalue()


def decode(text):
    if type(text) is not str or len(text)!=27*33**3 or not RGB.fullmatch(text):
        raise ValueError('胶卷数据损坏，需 33³ 完整 RGB 节点。')
    return np.fromstring(text,sep=' ',dtype=np.float32).reshape(L.GRID.shape)


@dataclass
class Roll:
    title: str
    aliases: list
    credits: list
    menu: dict
    tables: list

    def metadata(self):
        if len(self.tables)!=6:
            raise ValueError('需要六张色表。')
        return meta(dict(format=FORMAT,title=self.title,aliases=self.aliases,credits=self.credits,menu=self.menu))

    def put(self,i,table,source):
        self.tables[i]=decode(body(table))
        self.credits[i]=credit(source)

    def contents(self):
        return {file:body(table) for file,table in zip(names.FILES,self.tables,strict=True)}

    def pack(self):
        # First line allows a read-only library index without decoding six LUTs.
        head=json.dumps(self.metadata(),ensure_ascii=False,separators=(',',':'))
        result=('{"meta":'+head+',\n"tables":'+json.dumps(self.contents(),separators=(',',':'))+'}\n').encode('utf8')
        if len(result)>MAX_SIZE:
            raise ValueError('超出胶卷大小限制。')
        return result

    @classmethod
    def unpack(cls,raw):
        if not 0<len(raw)<=MAX_SIZE:
            raise ValueError('胶卷文件为空或超过 6 MiB。')
        try:
            data=json.loads(raw.decode('utf8'),object_pairs_hook=names.unique)
        except (RecursionError,ValueError) as e:
            raise ValueError('胶卷格式不完整或字段重复。') from e
        if type(data) is not dict or set(data)!={'meta','tables'} or type(data['tables']) is not dict:
            raise ValueError('胶卷结构错误。')
        d=meta(data['meta'])
        if set(data['tables'])!=set(names.FILES):
            raise ValueError('缺失或多余的色表。')
        return cls(d['title'],d['aliases'],d['credits'],d['menu'],[decode(data['tables'][f]) for f in names.FILES])

    @classmethod
    def factory(cls,label='新胶卷'):
        tables,credits=[],[]
        for f in names.FILES:
            p=L.BANK/f
            tables.append(L.read_cube(p))
            with p.open(encoding='utf-8-sig') as src:
                credits.append(credit(src.readline(512).strip().lstrip('# ')))
        return cls(label,list(L.LABELS),credits,names.defaults(),tables)


def internal(path):
    path=Path(path).absolute()
    if store.local_file(path,backup=True)!=path or not path.is_relative_to(store.PRO):
        raise ValueError('请使用本机工程内的独立目录。')
    return path


def plain(path):
    path=Path(path).absolute()
    if (store.local_file(path,backup=True)!=path or not path.is_file() or path.stat().st_nlink!=1):
        raise ValueError('请选择独立的本地文件。')
    return path


def load(path):
    path=plain(path)
    if path.suffix.lower()!='.gfxroll':
        raise ValueError('请选择 .gfxroll 胶卷文件。')
    with path.open('rb') as f:
        return Roll.unpack(f.read(MAX_SIZE+1))


def save_new(path,roll):
    """Write, flush and parse the staged data before making it visible."""
    if os.path.lexists(path):
        raise ValueError('该文件已存在，请使用新名称。')
    raw=roll.pack()
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,suffix='.part') as f:
        tmp=Path(f.name)
    try:
        with tmp.open('wb') as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        with plain(tmp).open('rb') as f:
            reopened=f.read(MAX_SIZE+1)
        Roll.unpack(reopened)
        if raw!=reopened or store.local_file(path,backup=True)!=path:
            raise ValueError('写入不完整或路径发生变化。')
        if os.name=='nt':
            tmp.rename(path)  # Windows rename fails if destination already exists.
        else:
            os.link(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def export(path,roll):
    path=store.export_path(path)
    if path.suffix.lower()!='.gfxroll' or not path.parent.is_dir():
        raise ValueError('请在已有目录中使用新的 .gfxroll 文件名。')
    return save_new(path,roll)


def stamp(prefix):
    return datetime.now().strftime(prefix+'-%Y%m%d-%H%M%S-%f')


def library():
    return internal(store.PRO/'import/rolls')


def folder(key):
    if not ID.fullmatch(key):
        raise ValueError('胶卷编号无效。')
    return internal(library()/key)


def versions(key):
    return sorted((int(m[1]) for p in folder(key).iterdir() if (m:=REV.fullmatch(p.name))), reverse=True)


def revision(key,v):
    if type(v) is not int or not 1<=v<=99999999:
        raise ValueError('胶卷版本号无效。')
    return internal(folder(key)/f'v{v:08d}.gfxroll')


def index():
    root=library()
    if not root.exists():
        return []
    rows=[]
    for d in sorted(root.iterdir(),reverse=True):
        if not ID.fullmatch(d.name):
            continue
        version=0
        try:
            vs=versions(d.name)
            if not vs:  # interrupted first write, no user snapshot yet
                continue
            version=vs[0]
            with plain(revision(d.name,version)).open('rb') as f:
                line=f.readline(MAX_META)
            if not line.startswith(b'{"meta":') or not line.endswith(b',\n'):
                raise ValueError('无效的索引')
            label=meta(json.loads(line[8:-2].decode('utf8'),object_pairs_hook=names.unique))['title']
        except (OSError,ValueError,RecursionError):
            label=None
        rows.append((d.name,version,label))
    return rows


def save(roll,key=None,head=None):
    roll.metadata()
    root=library()
    root.mkdir(parents=True,exist_ok=True)
    with card_write(root):
        if any(k!=key and label and title(label)==title(roll.title) for k,_,label in index()):
            raise ValueError('已存在同名胶卷，请更换名称。')
        if key is None:
            key=stamp('roll')
            folder(key).mkdir()
            head=0
        elif not head or versions(key)[:1]!=[head]:
            raise ValueError('胶卷已被另一窗口更新，请另存为副本或重新打开。')
        save_new(revision(key,head+1),roll)
        return key,head+1


def restore(key,head,prior):
    if prior>=head:
        raise ValueError('请选择较早的历史版本。')
    return save(load(revision(key,prior)),key,head)


def cubes(roll):
    roll.metadata()
    return {file:('# '+c+'\n'+HEADER+rgb).encode('ascii')
            for (file,rgb),c in zip(roll.contents().items(),roll.credits,strict=True)}


def write_bank(path,files):
    path.mkdir()
    for name in names.FILES:
        dest=path/name
        with dest.open('xb') as out:
            out.write(files[name])
            out.flush()
            os.fsync(out.fileno())
        if plain(dest).read_bytes()!=files[name]:
            raise ValueError('六槽输出不完整。')


def tables_only(roll):
    root=internal(store.PRO/'import/tables')
    root.mkdir(parents=True,exist_ok=True)
    dest=internal(root/stamp('run'))
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage=Path(tmp)/'ready'
        stage.mkdir()
        write_bank(stage/'LUTS',cubes(roll))
        stage.rename(dest)
    return dest/'LUTS'


def prepare(roll):
    files=cubes(roll)
    name=stamp('run')
    request=internal(store.PRO/'requests'/store.VERSION/name)
    result=internal(store.PRO/'personal'/store.VERSION/name)
    if os.path.lexists(result):
        raise ValueError('已有同名个人卡包，请重试。')
    request.mkdir(parents=True)
    with card_write(request):
        write_bank(request/'LUTS',files)
        # The manifest is the last file: partial snapshots are not buildable.
        manifest=request/'slots.json'
        with manifest.open('x',encoding='ascii') as f:
            json.dump(roll.menu,f,separators=(',',':'))
            f.flush()
            os.fsync(f.fileno())
        if names.parse(plain(manifest).read_text('ascii'))!=roll.menu:
            raise ValueError('快照不完整。')
    return name


def verify_personal(name,roll):
    if not RUN.fullmatch(name):
        raise ValueError('无效任务名。')
    root=internal(store.PRO/'personal'/store.VERSION/name)
    card=internal(root/'card')
    bank=internal(card/'LUTS')
    if ({p.name for p in root.iterdir()}!={'card','slots.json','verification.txt'}
            or {p.name for p in card.iterdir()}!={'FFINIT.BIN','FFBOOT.BIN','LUTS'}
            or {p.name for p in bank.iterdir()}!=set(names.FILES)):
        raise ValueError('个人包布局不完整。')
    with plain(root/'slots.json').open(encoding='ascii') as src:
        data=names.parse(src.read(4097))
    if data!=roll.menu:
        raise ValueError('生成结果名称与胶卷不符。')
    with plain(root/'verification.txt').open(encoding='utf8') as src:
        if src.readline(64).strip()!='GFX PRO '+store.VERSION or not RUN.fullmatch(src.readline(96).strip()):
            raise ValueError('生成记录版本不符。')
        lines=[]
        pair=[]
        for s in src:
            if s.startswith(('SLOTS ','REQUEST ','PASS personal ')):lines.append(s.strip())
            if s.startswith(('FFINIT.BIN ','FFBOOT.BIN ')) and s.rstrip().endswith(' bytes'):
                pair.append(s.strip())
    if (len(lines)!=6 or lines[0]!='REQUEST '+name or not lines[1].startswith('SLOTS ')
            or names.parse(lines[1][6:])!=roll.menu or lines[2:]!=[
                'PASS personal file pair','PASS personal menu tree and card inputs',
                'PASS personal card dispatch A/B',f'PASS personal export {card}']):
        raise ValueError('生成记录或任务名不匹配。')
    for f in ('FFINIT.BIN','FFBOOT.BIN'):
        length=plain(card/f).stat().st_size
        if not length or pair.count(f'{f} {length} bytes')!=1:
            raise ValueError('个人包启动文件长度与记录不符。')
    for file,raw in cubes(roll).items():
        p=plain(bank/file)
        if p.stat().st_size!=len(raw) or p.read_bytes()!=raw:
            raise ValueError('个人包色表与胶卷不符。')
    return card


def build(roll):
    name=prepare(roll)
    python=Path(sys.executable).with_name('python.exe') if os.name=='nt' else Path(sys.executable)
    command=[str(python),'-B','-X','utf8',str(internal(store.PRO/'build.py')),'personal','--request',name]
    status=subprocess.run(command,cwd=store.PRO,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if status.returncode:
        raise RuntimeError(f'个人卡包生成或验证失败，任务 {name}。请保留请求，检查本地构建工具和可用空间。')
    return verify_personal(name,roll)

