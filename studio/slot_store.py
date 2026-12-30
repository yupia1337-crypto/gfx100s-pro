"""Stage only the chosen slot. Leave the original bank and old card package intact."""
import ctypes
from contextlib import ExitStack
import io
import os
from pathlib import Path
import re
import shutil
import tempfile
import time
import sys

import numpy as np
import looks as L
from card_guard import card_write

PRO = L.HOME.parent/'gfx-pro'
sys.path.insert(0, str(PRO))
from lut import names
OUTPUT = PRO/'import'/'LUTS'
STUDIO_VERSION = '1.04.01'
VERSION = '0.04.00'
CURRENT = PRO/'packages'/VERSION/'card'/'LUTS'
PREVIOUS = PRO/'packages'/'0.03.00'/'card'/'LUTS'
LEGACY = PRO/'card'/'LUTS'
HISTORY = PRO/'import'/'history'


def arm_suite(kit):
    version=kit.parent/'version.txt'
    if (kit.parent/'inputs/slots.json').exists() or (version.exists() and version.read_text('ascii').strip()>=names.SCHEMA):
        return PRO/'lut/arm_roll.py'
    return L.HOME.parent/'camera-lut/tests/arm_named.py'


def local_file(path, *, backup=False):
    path = Path(os.path.abspath(path))
    if os.name == 'nt':
        if (path.drive.startswith('\\') or ':' in str(path)[len(path.drive):]
                or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) != 3):
            raise ValueError('请在本地固定磁盘操作，勿选择实卡或网络目录。')
    if path.is_symlink() or path.is_junction() or path.resolve()!=path:
        raise ValueError('请直接选择本地文件。')
    path = path.resolve()
    if not backup:
        # Rechecked before replace as well as when the user picks a folder.
        # A copied bank outside this project can legitimately have the same name.
        if path.is_relative_to(PRO/'diagnostics'):
            raise ValueError('诊断目录的测试色表需保持原样。请选择标准卡包或工程外的本地副本。')
        if path.is_relative_to(PRO/'packages') and path not in packages() and path.parent not in packages():
            raise ValueError('实验包和未登记的发布目录仅供读取。请选择标准卡包或工程外的本地副本。')
        for project in (PRO,L.HOME.parent):
            if path.is_relative_to(project):
                parts = {part.casefold() for part in path.relative_to(project).parts}
                if parts & {'work','history','rollback','backups','backup','requests','personal','rolls'}:
                    raise ValueError('工程工作目录、胶卷库、个人包和备份仅供读取，请选择其他本地副本。')
        if path.is_relative_to(HISTORY.resolve()):
            raise ValueError('备份仅供读取，请选择其他本地副本。')
    if os.name == 'nt' and ctypes.windll.kernel32.GetDriveTypeW(path.anchor) != 3:
        raise ValueError('请选择本地固定磁盘。')
    for root in (L.BANK,L.CARD,L.HOME.parent/'v2.1.1',L.VENDOR):
        if path.is_relative_to(root.resolve()):
            raise ValueError('原预设、旧测试包和第三方数据保留。请选择新的本地位置。')
    return path


def sync_folder(folder):
    folder = Path(folder)
    if folder.name.lower() != 'luts':
        folder /= 'LUTS'
    folder = local_file(folder)
    if not folder.is_dir() or folder.name.lower() != 'luts':
        raise ValueError('请选择已有的本地 LUTS 目录或包含它的卡包目录。')
    return folder


def packages():
    return {CURRENT: CURRENT.parent.parent.name, PREVIOUS:PREVIOUS.parent.parent.name,
            PRO/'packages'/'0.02.02'/'card'/'LUTS':'0.02.02', LEGACY:'0.02.01'}


def published(report,version,card,pair):
    """Match build.validate_release markers. LUT files can change after publication."""
    required = {'PASS published file pair','PASS published menu tree and card inputs',
                'PASS published card dispatch A/B',f'PASS local publish {card}',
                *(f'{p.name} {p.stat().st_size} bytes' for p in pair)}
    manifests=[]
    with report.open(encoding='utf8') as lines:
        if lines.readline(64).strip()!='GFX PRO '+version:
            return False
        if not re.fullmatch(r'run-[0-9]{8}-[0-9]{6}-[0-9]{6}',lines.readline(96).strip()):
            return False
        for line in lines:
            if line.startswith('REQUEST '):
                return False
            if line.startswith('SLOTS '):
                manifests.append(names.parse(line[6:]))
            if line.startswith(('FFINIT.BIN ','FFBOOT.BIN ','PASS published ','PASS local publish ')):
                required.discard(line.strip())
    return not required and len(manifests)==int(version>=names.SCHEMA)


def menu_names(folder):
    if folder in packages() and packages()[folder]>=names.SCHEMA:
        with (folder.parent.parent/'verification.txt').open(encoding='utf8') as lines:
            manifest, = [names.parse(line[6:]) for line in lines if line.startswith('SLOTS ')]
        return [item['long']+'  /  '+item['short'] for item in manifest['slots']]
    if folder in packages() or folder is None:
        return list(names.LONG)
    return ['自选 · 机身名待核对']*6


def package_status(folder):
    """Return ready, absent or blocked. Only absence permits a fallback."""
    try:
        version = packages()[folder]
        card = folder.parent
        report = card.parent/'verification.txt'
        root = card.parent
        if root.resolve() != root or os.path.lexists(root/'.stage-pending.json'):
            return 'blocked'
        if not os.path.lexists(card) and not os.path.lexists(report):
            return 'absent'
        if sync_folder(folder) != folder:
            return 'blocked'
        pair = {card/'FFINIT.BIN', card/'FFBOOT.BIN'}
        tables = {folder/(name+'.cube') for name in L.NAMES}
        if set(card.iterdir()) != pair | {folder} or set(folder.iterdir()) != tables:
            return 'blocked'
        if any(p.resolve() != p or not p.is_file() or not p.stat().st_size
               for p in pair | tables | {report}):
            return 'blocked'
        if published(report,version,card,pair):
            return 'ready'
    except (ValueError, OSError, RuntimeError):
        pass
    return 'blocked'


def default_folder():
    for folder in packages():
        state = package_status(folder)
        if state != 'absent':
            return folder if state == 'ready' else None
    return None


def target_label(folder):
    version = packages().get(folder)
    if not folder:
        return '无可用发布包'
    if version:
        return 'GFX PRO '+version+(' · 旧版' if version != VERSION else '')
    return '自选目录'


def checked_folder(folder):
    requested = Path(folder).absolute()
    if requested.name.lower() != 'luts':
        requested /= 'LUTS'
    sync = sync_folder(requested)
    if requested in packages() and sync != requested:
        raise ValueError('发布目录被重定向，请检查原目录。')
    if sync in packages() and package_status(sync) != 'ready':
        raise ValueError('发布包不完整、版本不符或发布中断。请保留恢复材料，暂停同步。')
    if sync in packages():
        for installed in packages():
            if os.path.lexists(installed.parent.parent/'.stage-pending.json'):
                raise ValueError('发布中断，暂停同步。请保留恢复材料。')
            if installed == sync:
                break
    elif sync.is_relative_to(PRO/'packages'):
        raise ValueError('请选择已验证的正式发布包或外部副本。')
    return sync


def export_path(path):
    path=local_file(path)
    if (path.parent.name.lower()=='luts' or path.is_relative_to(HISTORY.resolve())
            or path.is_relative_to(PRO/'packages')
            or any(path.is_relative_to(p.parent.resolve()) for p in packages())):
        raise ValueError('请在卡包、槽位和备份之外另存，或使用「保存到六槽」。')
    return path


# Initial path for existing callers. The UI rechecks on every automatic choice.
DEFAULT = default_folder() or CURRENT


def matches(path, table):
    """Skip only canonical camera data. The credit is a free ASCII comment."""
    try:
        with path.open('rb') as f:
            if not re.fullmatch(rb'# [ -~]{0,120}\n',f.readline(128)):
                return False
            if [f.readline(64) for _ in range(3)] != [
                    b'LUT_3D_SIZE 33\n', b'DOMAIN_MIN 0 0 0\n', b'DOMAIN_MAX 1 1 1\n']:
                return False
            expected=io.StringIO()
            np.savetxt(expected,table,fmt='%.6f')
            body=expected.getvalue().encode('ascii')
            return f.read(len(body)+1)==body
    except (ValueError, OSError):
        return False


def paths(name, folder=None, source=None, *, local=True, table=None):
    if name not in L.NAMES:
        raise ValueError('未知槽位。')
    folders = [OUTPUT] if local else []
    if folder is not None:
        sync = checked_folder(folder)
        if sync == OUTPUT.resolve():
            raise ValueError('本地输出和同步目录相同，请关闭同步。')
        folders.append(sync)
    if not folders:
        raise ValueError('请选择本地输出或同步目录。')
    targets = []
    for parent in folders:
        dest = local_file(parent/(name+'.cube'))
        if source and dest == Path(source).resolve() and not (
                table is not None and len(folders)>1 and matches(dest,table)):
            raise ValueError('目标是本次导入的原文件，请更换槽位或目录。')
        if dest in targets:
            raise ValueError('本地输出和同步目录相同，请关闭同步。')
        if dest.exists() and not dest.is_file():
            raise ValueError('槽位文件名被目录占用。')
        targets.append(dest)
    return targets


def _stage(dest):
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False, suffix='.cube') as f:
        return Path(f.name)


def save(name, table, credit, folder=None, source=None, *, automatic=False, local=True, changes=False):
    """Prepare all backups first. On failure undo replacements in reverse order."""
    if table.shape != L.GRID.shape or not np.isfinite(table).all() or np.any((table<0)|(table>1)):
        raise ValueError('色表节点不完整或超出 0～1。')
    targets = paths(name, folder, source, local=local, table=table)
    sync = targets[-1].parent if folder is not None else None
    with ExitStack() as locks:
        shared = sync in packages() or sync == DEFAULT
        # First-stage publication takes the new version lock before the
        # baseline lock. Cover the gap if this dialog selected a fallback.
        if sync in packages():
            for candidate in packages():
                if candidate == sync:
                    break
                root = candidate.parent.parent
                if package_status(candidate) == 'absent' and (root/'.gfx-card.lock').exists():
                    locks.enter_context(card_write(root))
        if shared:
            locks.enter_context(card_write(sync.parent.parent))
        # Concurrent local-only and package saves also share output and backups.
        base = local_file(OUTPUT.parent)
        base.mkdir(parents=True,exist_ok=True)
        if not shared or sync.parent.parent != base:
            locks.enter_context(card_write(base))
        if targets != paths(name, folder, source, local=local, table=table):
            raise RuntimeError('目标已变更，请重新选择。')
        if automatic and sync is not None and sync != default_folder():
            raise RuntimeError('GFX PRO 发布目录已变化，请重新核对同步目录。')
        if automatic and sync in packages() and sync != CURRENT:
            raise RuntimeError('旧版只供手选。请使用「选择卡包或 LUTS」明确指定旧版目录。')
        changed = [p for p in targets if not matches(p,table)]
        if source and Path(source).resolve() in changed:
            raise ValueError('不能覆盖本次导入的原文件。')
        batch = _commit(name, table, credit, changed)
        return (changed if changes else targets), batch


def _commit(name, table, credit, targets):
    batch = local_file(HISTORY/(name+'-'+str(time.time_ns())),backup=True)
    staged, backups, committed = {}, {}, []
    try:
        for i,dest in enumerate(targets):
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = staged[dest] = _stage(dest)
            if not i:
                L.write_cube(tmp, table, credit)
            else:
                shutil.copyfile(staged[targets[0]],tmp)
                L.read_cube(tmp)
            if dest.exists():
                batch.mkdir(parents=True, exist_ok=True)
                backup = batch/(('local-' if dest.parent==OUTPUT.resolve() else 'sync-')+dest.name)
                shutil.copyfile(dest, backup)
                backups[dest] = backup
        for dest,tmp in staged.items():
            if local_file(dest) != dest or local_file(tmp) != tmp:
                raise ValueError('写入路径发生变化，请检查目标。')
            os.replace(tmp,dest)
            committed.append(dest)
    except Exception as error:
        for dest in reversed(committed):
            try:
                if dest in backups:
                    tmp = staged[dest] = _stage(dest)
                    shutil.copyfile(backups[dest],tmp)
                    os.replace(tmp,dest)
                else:
                    dest.unlink(missing_ok=True)
            except OSError as restore_error:
                raise RuntimeError(f'保存失败且回退未完成。请检查 {dest} 和备份目录 {batch}。') from restore_error
        raise RuntimeError(f'保存失败，原槽位已保留。{error}') from error
    finally:
        for tmp in staged.values():
            tmp.unlink(missing_ok=True)
    return batch if backups else None

