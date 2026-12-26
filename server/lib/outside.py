"""Writing to the folders the user has registered as project_roots (@name), outside the service's own folder.

Rules: only below a registered folder, never into the service itself, never over an existing file, always after the
user has said yes in a window on the PC. Nothing is deleted: what is removed goes to _tcmcp_trash in the same root.
"""
import os, re, shutil, time
from pathlib import Path
import common as c
from lib import fs

TRASH = '_tcmcp_trash'
ODD = re.compile(r'[~\x00-\x1f"*<>|?]')          # signs Windows refuses or reads in its own way


def allowed():
    if not c.settings()['writeback'].get('enabled', True):
        raise c.ToolError('WRITE_NOT_ALLOWED', '离线机设置禁止写到工程目录（writeback.enabled=false）')


def locate(rel, must_exist=True):
    """(area, checked path, normalised name) of a file or folder in any area, whatever its type."""
    area, p, name = fs.resolve(rel, must_exist=must_exist, kinds=None, allow_dir=True)
    if ODD.search(name):
        raise c.ToolError('PATH_NOT_ALLOWED', '名称中有不允许的字符：' + rel, '不要用 ~ " * < > | ? 和控制字符')
    return area, p, name


def writable(area, p, rel):
    if not area.startswith('@'):
        raise c.ToolError('READ_ONLY', '只能改动已登记的工程目录（@名称/…）：' + rel,
                          '在离线机 config/settings.json 的 project_roots 中登记目录并重启服务；工作副本里的对象用 plc_remove_object、plc_rename_object')
    me, at = c.ROOT.resolve(), p.resolve()
    if at.is_relative_to(me) or me.is_relative_to(at):
        raise c.ToolError('PATH_NOT_ALLOWED', '不能改动 MCP 服务自己的文件夹：' + rel, '把 project_roots 登记到工程所在的文件夹')


def folder(save_to):
    """Checks a target folder such as @d/Backup; it may not exist yet. A bare @d is the registered folder itself."""
    s = save_to.replace('\\', '/').strip('/')
    if s.startswith('@') and '/' not in s:
        area, p, rel = s, fs.base_of(s), s
        if fs.linked(p):
            raise c.ToolError('PATH_NOT_ALLOWED', s + ' 目录不能是链接')
    else:
        area, p, rel = locate(s, must_exist=False)
    writable_folder(area, p, rel)
    return p, rel


def writable_folder(area, p, rel):
    if not area.startswith('@'):
        writable(area, p, rel)
    if p.resolve().is_relative_to(c.ROOT.resolve()):
        raise c.ToolError('PATH_NOT_ALLOWED', '不能写入 MCP 服务自己的文件夹：' + rel)
    if TRASH in rel.lower().split('/'):
        raise c.ToolError('PATH_NOT_ALLOWED', '不能写入回收文件夹：' + rel)
    at = p
    while not at.exists():
        at = at.parent
    if not at.is_dir():
        raise c.ToolError('PATH_NOT_ALLOWED', '目标不是文件夹：' + rel)


def prepare(save_to, name):
    """Before an export: check the target and ask the user. Returns what deliver() needs, or None without save_to."""
    if not save_to:
        return None
    allowed()
    p, rel = folder(save_to)
    to = p / name
    if os.path.lexists(to):
        raise c.ToolError('OBJECT_EXISTS', f'目标已有同名文件：{rel}/{name}', '换一个 file_name 或 save_to；不会覆盖已有文件')
    c.confirm('保存到指定目录', f'将把导出的文件保存到：\n{to}')
    return to, rel + '/' + name


def deliver(source, goal):
    """Copy an exported file to its target. The original stays in the working copy."""
    if not goal:
        return {}
    to, rel = goal
    if not Path(source).is_file():
        return {'saved_to': None, 'save_error': '没有生成文件，因此没有复制'}
    try:
        to.parent.mkdir(parents=True, exist_ok=True)
        copy_file(source, to)
    except c.ToolError:
        raise
    except OSError as e:
        raise c.ToolError('WRITE_FAILED', '文件已导出，但复制到指定目录失败：' + str(e)[:200], '检查目录权限和磁盘空间', exported=str(source))
    return {'saved_to': rel, 'saved_path': str(to)}


def copy_file(source, to):
    """Copy that never overwrites and leaves no half-written file behind."""
    try:
        out = open(to, 'xb')
    except FileExistsError:
        raise c.ToolError('OBJECT_EXISTS', '目标已存在：' + str(to), '不会覆盖已有文件')
    try:
        with out, open(source, 'rb') as f:
            shutil.copyfileobj(f, out, 1 << 20)
        if os.path.getsize(source) != os.path.getsize(to):
            raise OSError('复制后的大小不一致：' + str(to))
        shutil.copystat(source, to)
    except BaseException:
        Path(to).unlink(missing_ok=True)
        raise


def trash_place(area, p):
    """A new place in the root's own trash that keeps the relative path."""
    base = fs.base_of(area)
    inner = p.relative_to(base)
    stamp = time.strftime('%Y%m%d_%H%M%S')
    n, box = 1, base / TRASH / stamp
    if (base / TRASH).exists() and fs.linked(base / TRASH):
        raise c.ToolError('PATH_NOT_ALLOWED', '回收文件夹不能是链接')
    while os.path.lexists(box / inner):
        n += 1
        box = base / TRASH / f'{stamp}_{n}'
    return box / inner
