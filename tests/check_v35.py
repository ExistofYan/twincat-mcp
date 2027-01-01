"""Selftest part 7: what version 3.5 added - files in the registered folders, saving exports there, opening archives.
XAE is simulated: the exported files here are placeholders, only the handling around them is tested."""
import os, shutil, stat, zipfile
from pathlib import Path
import common as c
from lib import fs, outside
from tools import engineering, fast, files as file_tools, mapping, workspace      # noqa: F401  registers what this part calls
from check_v3 import Kit



def ext():
    return fs.roots()['@ext']


def names(at):
    return sorted(p.relative_to(at).as_posix() for p in at.rglob('*'))


def files(k):
    k.t.section('v3.5 登记目录内的文件操作')
    e = ext()
    k.t.ANSWER['yes'] = True
    m = lambda action, *items, **kw: k.call('file_manage', action=action, items=list(items), **kw)
    bad = lambda action, item, **kw: k.err('file_manage', action=action, items=[item], **kw)['code']
    n = len(k.t.POPUPS)
    plan = m('mkdir', {'path': '@ext/Out/A'}, dry_run=True)
    k.ok(plan['dry_run'] and not (e / 'Out').exists() and len(k.t.POPUPS) == n, 'dry_run changes nothing and asks nothing')
    m('mkdir', {'path': '@ext/Out/A'})
    k.ok((e / 'Out/A').is_dir() and len(k.t.POPUPS) == n + 1, 'mkdir with one confirmation')
    (e / 'Out/a.pdf').write_bytes(b'one'); (e / 'Out/b.txt').write_bytes(b'two')
    r = m('copy', {'path': '@ext/Out/a.pdf', 'to': '@ext/Out/A/'}, {'path': '@ext/Out/b.txt', 'to': '@ext/Out/A/c.txt'})
    k.ok(r['count'] == 2 and (e / 'Out/A/a.pdf').read_bytes() == b'one' and (e / 'Out/A/c.txt').read_bytes() == b'two' and len(k.t.POPUPS) == n + 2,
         'copy into a folder and to a new name; one confirmation for all')
    k.ok(bad('copy', {'path': '@ext/Out/b.txt', 'to': '@ext/Out/A/a.pdf'}) == 'OBJECT_EXISTS' and (e / 'Out/A/a.pdf').read_bytes() == b'one', 'an existing file is never overwritten')
    m('move', {'path': '@ext/Out/b.txt', 'to': '@ext/Out/说明 1.txt'})
    k.ok(not (e / 'Out/b.txt').exists() and (e / 'Out/说明 1.txt').read_bytes() == b'two', 'rename, with Chinese and a space')
    m('move', {'path': '@ext/Out/A', 'to': '@ext/Moved/A'})
    k.ok(names(e / 'Moved') == ['A', 'A/a.pdf', 'A/c.txt'] and not (e / 'Out/A').exists(), 'move a folder into a new folder')
    r = m('trash', {'path': '@ext/Moved/A'})
    place = r['done'][0]['moved_to']
    k.ok(place.startswith('@ext/_tcmcp_trash/') and place.endswith('/Moved/A') and not (e / 'Moved/A').exists(), 'trash keeps the relative path')
    k.ok(bad('trash', {'path': place}) == 'PATH_NOT_ALLOWED' and bad('mkdir', {'path': '@ext/_tcmcp_trash/x'}) == 'PATH_NOT_ALLOWED', 'the trash is not emptied or written to by the service')
    m('move', {'path': place, 'to': '@ext/Moved/A'})
    k.ok((e / 'Moved/A/a.pdf').read_bytes() == b'one', 'and it can be moved back')
    k.t.ANSWER['yes'] = False
    k.ok(bad('trash', {'path': '@ext/Moved/A'}) == 'NOT_CONFIRMED' and (e / 'Moved/A/a.pdf').exists(), 'no on the PC: nothing happens')
    k.t.ANSWER['yes'] = True

    k.t.section('v3.5 文件操作的拒绝条件')
    n = len(k.t.POPUPS)
    for p in ('@ext/../x', '@ext/a/../../x', 'C:/x', '@ext/C:/x', '/etc/passwd', '@ext/CON', '@ext/x.', '@ext/a?b', '@nope/x', '@ext/a\nb'):
        k.ok(bad('mkdir', {'path': p}) in ('PATH_NOT_ALLOWED', 'INVALID_ARGS', 'READ_ONLY'), 'refused: ' + repr(p))
    k.ok(bad('trash', {'path': 'projects/DemoMachine'}) == 'READ_ONLY' and bad('move', {'path': 'workspace/x', 'to': '@ext/x'}) in ('READ_ONLY', 'FILE_NOT_FOUND'),
         'projects/ and workspace/ are not moved or trashed')
    k.ok(bad('copy', {'path': '@ext/Out/a.pdf', 'to': 'workspace/x.pdf'}) in ('READ_ONLY', 'PATH_NOT_ALLOWED', 'INVALID_ARGS') and bad('trash', {'path': '@ext'}) == 'PATH_NOT_ALLOWED', 'no copy beside the working copies, no trashing of a root')
    k.ok(bad('move', {'path': '@ext/Moved', 'to': '@ext/Moved/A/B'}) == 'INVALID_ARGS', 'a folder cannot go into itself')
    plc = next(p for p in (e / 'Line1').rglob('MAIN.TcPOU'))
    rel = '@ext/' + plc.relative_to(e).as_posix()
    k.ok(bad('trash', {'path': rel}) == 'PROJECT_FILE' and bad('move', {'path': '@ext/Line1/DemoMachine', 'to': '@ext/D2'}) == 'PROJECT_FILE' and plc.exists(), 'parts of a project are protected')
    k.ok(m('move', {'path': '@ext/Line1', 'to': '@ext/Line1b'}, dry_run=True)['plan'][0]['to'] == '@ext/Line1b', 'a whole project may move')
    twice = k.err('file_manage', action='trash', items=[{'path': '@ext/Moved'}, {'path': '@ext/Moved/A'}])
    k.ok(twice['code'] == 'INVALID_ARGS' and (e / 'Moved/A').exists(), 'overlapping items are refused')
    made = 0
    outside_dir = e.parent / 'v35outside'; outside_dir.mkdir()
    (outside_dir / 's.txt').write_text('s')
    try:
        os.symlink(outside_dir, e / 'Moved/lnk', target_is_directory=True); made = 1
    except OSError:
        pass
    if made:
        k.ok(bad('mkdir', {'path': '@ext/Moved/lnk/x'}) == 'PATH_NOT_ALLOWED' and bad('copy', {'path': '@ext/Moved', 'to': '@ext/M2'}) == 'PATH_NOT_ALLOWED'
             and names(outside_dir) == ['s.txt'] and not (e / 'M2').exists(), 'links are not followed')
        (e / 'Moved/lnk').unlink()
    roots = c.settings()['project_roots']
    roots['me'] = str(c.ROOT); roots['up'] = str(c.ROOT.parent)
    k.ok(bad('move', {'path': '@me/config', 'to': '@me/config2'}) == 'PATH_NOT_ALLOWED' and bad('copy', {'path': '@ext/Out/a.pdf', 'to': '@me/server/a.pdf'}) == 'PATH_NOT_ALLOWED'
         and bad('mkdir', {'path': '@up/' + c.ROOT.name + '/x'}) == 'PATH_NOT_ALLOWED' and bad('trash', {'path': '@up/' + c.ROOT.name}) == 'PATH_NOT_ALLOWED', 'the service folder itself is out of reach')
    del roots['me'], roots['up']
    c.settings()['writeback']['enabled'] = False
    k.ok(bad('mkdir', {'path': '@ext/N'}) == 'WRITE_NOT_ALLOWED', 'writeback.enabled=false stops it too')
    c.settings()['writeback']['enabled'] = True
    k.ok(len(k.t.POPUPS) == n, 'a refused call never shows a window')

    k.t.section('v3.5 跨目录移动与中途失败')
    other = e.parent / 'ext2'; other.mkdir(); roots['two'] = str(other)
    r = m('move', {'path': '@ext/Moved/A', 'to': '@two/A'})
    k.ok((other / 'A/a.pdf').read_bytes() == b'one' and not (e / 'Moved/A').exists() and r['done'][0]['original_in_trash'].startswith('@ext/_tcmcp_trash/'), 'between two roots: copied, original kept in the trash')
    real, calls = outside.copy_file, []

    def broken(a, b):
        calls.append(a)
        if len(calls) == 2:
            raise PermissionError('in use')
        return real(a, b)
    outside.copy_file = broken
    try:
        r = k.err('file_manage', action='copy', items=[{'path': '@two/A/' + x, 'to': '@two/B/' + x} for x in ('a.pdf', 'c.txt')])
    finally:
        outside.copy_file = real
    k.ok(r['code'] == 'FILE_LOCKED' and len(r['done']) == 1 and r['failed']['path'] == '@two/A/c.txt' and r['not_started'] == 0, 'a failure tells what is done and what is not')
    r = k.call('file_list', path='@two', recursive=True)
    k.ok([x['path'] for x in r['items']] == ['@two/A', '@two/B', '@two/A/a.pdf', '@two/A/c.txt', '@two/B/a.pdf'], 'file_list shows every type')
    k.ok(k.call('file_list', path='@two', recursive=True, max_items=2)['truncated'] and k.err('file_list', path='@two/none')['code'] == 'FILE_NOT_FOUND', 'file_list limit and missing folder')
    del roots['two']


def archives(k):
    k.t.section('v3.5 打开归档')
    e = ext()

    def make(name, entries):
        with zipfile.ZipFile(e / name, 'w', zipfile.ZIP_DEFLATED) as z:
            for n, data in entries:
                z.writestr(n, data)
        return '@ext/' + name
    src = c.ROOT / 'projects/DemoMachine'
    all_files = [(f.relative_to(src).as_posix(), f.read_bytes()) for f in sorted(src.rglob('*')) if f.is_file()]
    r = k.call('project_open_archive', file=make('Line.tnzip', all_files), name='v35a')
    k.ok(r['files'] == len(all_files) and r['solutions'] == ['workspace/v35a/DemoMachine.sln'], '.tnzip becomes a working copy')
    k.ok(all((fs.AREAS['workspace'] / 'v35a' / n).read_bytes() == d for n, d in all_files), 'every file is identical')
    k.ok(k.call('plc_overview', project=r['solutions'][0]) and k.err('project_open_archive', file='@ext/Line.tnzip', name='v35a')['code'] == 'OBJECT_EXISTS', 'readable; an existing copy is kept')
    rest = make('Line.tszip', [(n.split('/', 1)[1], d) for n, d in all_files if '/' in n])
    r = k.call('project_open_archive', file=rest, name='v35b')
    k.ok(r['solutions'] == [] and 'make_sln' in r['next'], '.tszip without a solution says so')
    r = k.call('project_open_archive', file=rest, name='v35c', make_sln=True)
    k.ok(r['solutions'] == ['workspace/v35c/DemoMachine.sln'] and k.call('plc_overview', project=r['solutions'][0]) and 'sln_generated' in r, 'a solution is made on request and marked')
    bad = lambda n, ent: k.err('project_open_archive', file=make(n, ent), name='v35x')['code']
    for i, n in enumerate(('../evil.sln', '/evil.sln', 'C:/evil.sln', 'a/../../evil.sln', 'NUL.sln', 'a\\..\\evil.sln')):
        k.ok(bad(f'bad{i}.zip', [(n, b'x'), ('ok.sln', b'x')]) == 'UNSAFE_ARCHIVE', 'refused entry: ' + n)
    k.ok(bad('dup.zip', [('A.sln', b'x'), ('a.sln', b'y')]) == 'UNSAFE_ARCHIVE' and bad('none.zip', [('a.txt', b'x')]) == 'NOT_A_PROJECT', 'names that differ only in case; no project')
    ln = zipfile.ZipInfo('l.sln'); ln.external_attr = (stat.S_IFLNK | 0o777) << 16; ln.create_system = 3
    k.ok(bad('ln.zip', [(ln, b'/etc')]) == 'UNSAFE_ARCHIVE', 'a link inside')
    lim = c.settings()['limits']; old = lim['checkout_max_mib']; lim['checkout_max_mib'] = 1
    k.ok(bad('bomb.zip', [('a.sln', b'\0' * (2 << 20))]) == 'FILE_TOO_LARGE', 'too large when unpacked')
    lim['checkout_max_mib'] = old
    (e / 'not.tnzip').write_bytes(b'something else')
    k.ok(k.err('project_open_archive', file='@ext/not.tnzip', name='v35x')['code'] == 'UNSUPPORTED', 'not a ZIP')
    left = [p.name for p in fs.AREAS['workspace'].iterdir() if p.name.startswith(('v35x', '_unpack'))]
    k.ok(not left and not (e.parent / 'evil.sln').exists(), 'nothing is left behind after a refusal')


def saving(k):
    k.t.section('v3.5 导出到指定目录（XAE 为模拟）')
    e = ext()
    k.fresh(2)
    k.t.ANSWER['yes'] = True
    ws = k.call('project_checkout', source='projects/DemoMachine', name='v35s')['workspace']
    k.call('xae_open', solution=ws + '/DemoMachine.sln')
    plc = k.call('xae_tree', path='TIPC')
    root = 'TIPC^' + (plc['items'][0]['name'] if plc.get('items') else 'PLC1')
    jobs = [('plc_save_library', {}, 'x.library'), ('plc_save_library', {'compiled': True}, 'x.compiled-library'), ('tc_save_archive', {}, 'x.tszip'),
            ('plc_export_plcopen', {}, 'x.xml'), ('xae_export_item', {'path': root}, 'x.tpzip')]
    for tool, kw, name in jobs:
        r = k.call(tool, file_name='x', save_to='@ext/库 备份', **kw)
        f = e / '库 备份' / name
        k.ok(r['saved_to'] == '@ext/库 备份/' + name and f.is_file() and f.read_bytes() == (fs.AREAS['workspace'] / 'v35s/_export' / name).read_bytes(), f'{tool} -> {name}')
    r = k.call('xae_mapping_file', action='export', file_name='map', save_to='@ext')
    k.ok(r['saved_to'] == '@ext/map.xml' and (e / 'map.xml').is_file(), 'mapping file straight into the root')
    r = k.call('workspace_export', workspace=ws, save_to='@ext/Zip')
    k.ok(zipfile.is_zipfile(r['saved_path']), 'workspace_export')
    k.ok(k.err('tc_save_archive', file_name='x', save_to='@ext/库 备份')['code'] == 'OBJECT_EXISTS', 'no overwriting')
    k.ok(k.err('tc_save_archive', file_name='y', save_to='workspace/v35s')['code'] == 'READ_ONLY' and k.err('tc_save_archive', file_name='y', save_to='D:/x')['code'] == 'PATH_NOT_ALLOWED', 'only registered folders')
    k.t.ANSWER['yes'] = False
    k.ok(k.err('tc_save_archive', file_name='z', save_to='@ext/Zip')['code'] == 'NOT_CONFIRMED' and not (e / 'Zip/z.tszip').exists() and not (fs.AREAS['workspace'] / 'v35s/_export/z.tszip').exists(), 'no: nothing exported, nothing saved')
    k.t.ANSWER['yes'] = True
    r = k.call('tc_save_archive', file_name='z')
    k.ok('saved_to' not in r and r['exists'], 'without save_to as before')


def run(t, s):
    k = Kit(t, s)
    k.fresh(1)
    files(k)
    archives(k)
    saving(k)
