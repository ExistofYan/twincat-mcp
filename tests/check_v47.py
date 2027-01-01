"""Selftest part 19: project files that XAE saved in GBK, and documents left unsaved in XAE. Own questions E01-, U01-.
TCMCP_SELFTEST=check_v47 [TCMCP_IOQ=E06]. XAE is simulated: everything here is MOCK."""
import os
from pathlib import Path
import common as c
from check_v3 import Kit
from check_v45 import Rig
from check_v46 import mine
from fake_machine import On
from lib import fs, loadcheck
from tools import automation
from tools.automation import BRIDGE

Q = []
HAN = '机械臂关节一 联通 µ °'
XML = '<?xml version="1.0"?>\r\n<TcSmProject>\r\n<Name>机械臂</Name>\r\n<A>联通</A>\r\n</TcSmProject>\r\n'


def q(no, title):
    def deco(fn):
        Q.append((no, title, fn))
        return fn
    return deco


@q('E01', 'GBK 的工程文件：文字原样读出，再写就是 UTF-8')
def _(r, k):
    t, i = fs.decode(XML.encode('gbk'))
    return t == XML and i['encoding'] == 'utf-8' and i['was'] == 'gb18030'


@q('E02', '声明了 encoding="gb2312"：声明一起改成 utf-8')
def _(r, k):
    x = XML.replace('"1.0"?', '"1.0" encoding="gb2312"?')
    return fs.decode(x.encode('gbk'))[0] == x.replace('gb2312', 'utf-8')


@q('E03', '一部分行是 UTF-8、一部分是 GBK：两部分都读对')
def _(r, k):
    a, b = XML.split('<A>')
    return fs.decode(a.encode('gbk') + b'<A>' + b.encode('gbk').replace('联通'.encode('gbk'), '减速机'.encode()))[0] == XML.replace('联通', '减速机')


@q('E04', '正常的 UTF-8、带 BOM 的 UTF-8、UTF-16 不受影响；坏掉的 XML 和 C++ 源文件不去猜')
def _(r, k):
    ok = all(fs.decode(XML.encode(e))[0] == XML and 'was' not in fs.decode(XML.encode(e))[1] for e in ('utf-8', 'utf-8-sig', 'utf-16'))
    for bad in (XML.encode('gbk')[:-10], '// 注释\r\nint a;'.encode('gbk')):
        try:
            fs.decode(bad)
            return False
        except UnicodeError:
            pass
    return ok


def tsproj(r):
    return next(fs.resolve(r.sln)[1].parent.rglob('*.tsproj'))


def gbk(r):
    r.set(gbk=HAN.replace('µ ', ''))


@q('E05', 'XAE 保存成 GBK 以后重新打开：自动转回 UTF-8 再加载，中文不变，不报 PROJECT_FILE_BROKEN')
def _(r, k):
    r.open(boxes=[])
    gbk(r)
    s = k.call('xae_save')
    was = not fs.is_utf8(tsproj(r).read_bytes()) and len(s['not_utf8']) == 1
    x = k.call('xae_open', solution=r.sln, force=True)
    return was and x['encoding_repaired'] == s['not_utf8'] and '机械臂关节一 联通 °' in tsproj(r).read_bytes().decode('utf-8') and not c.DIRTY


@q('E06', '扫描并绑定，每一步 XAE 都存成 GBK：绑定成功，再绑一次、重新打开都正常')
def _(r, k):
    r.open()
    gbk(r)
    a = r.scan()
    b = r.bind()
    bad = not fs.is_utf8(tsproj(r).read_bytes())
    again = r.bind()
    x = k.call('xae_open', solution=r.sln, force=True)
    return a['box_count'] == 6 and bad and b['result'] == 'BOUND' and again['result'] in ('BOUND', 'NOTHING_TO_BIND') and x['solution_open'] and fs.is_utf8(tsproj(r).read_bytes())


@q('E07', '关闭工程后磁盘上就是 UTF-8；还能撤销')
def _(r, k):
    r.open(boxes=[])
    gbk(r)
    k.call('xae_save')
    x = k.call('xae_close')
    ok = len(x['encoding_repaired']) == 1 and fs.is_utf8(tsproj(r).read_bytes()) and not loadcheck.foreign(r.sln)
    return ok and any(s['tool'] == 'xae_close' for s in __import__('lib.history', fromlist=['x']).listing(r.sln.split('/')[1]))


# ------------------------------------------------------------------ unsaved documents
def other(r, text='GVL_X'):
    """A file of the PLC that is not the one the test edits, with a change that is only in XAE."""
    root = fs.resolve(r.sln)[1].parent
    p = next(x for x in sorted(root.rglob('*')) if x.suffix.lower() in ('.tcgvl', '.tcdut', '.tcvis'))
    return p, p.read_bytes().decode('utf-8-sig') + f'<!-- {text} -->'


def unsaved(k, p, text, **kw):
    import hashlib
    pid = k.desk.rows()[0]['pid']
    k.desk.change(pid, docs={str(p): dict({'text': text, 'sha': hashlib.sha256(p.read_bytes()).hexdigest()}, **kw)})
    return pid


def edit(r, k, n=3):
    main = next(x for x in fs.resolve(r.sln)[1].parent.rglob('MAIN.TcPOU'))
    k.call('plc_update_code', file=fs.rel_of(str(main)), implementation=f'nCycles := nCycles + {n};')
    return main


@q('U01', '画面在 XAE 里没保存，同时改了程序：先存好画面再编译，两边的修改都在，不重新打开工程')
def _(r, k):
    r.open(boxes=[])
    k.call('xae_build')
    p, t = other(r)
    unsaved(k, p, t)
    main, n = edit(r, k), k.n('opens')
    x = k.call('xae_build')
    return x['success'] and x['load_mode'] == 'in_place' and x['saved_in_xae_first'] == [fs.rel_of(str(p))] and p.read_bytes() == t.encode() and 'nCycles + 3' in main.read_text(encoding='utf-8-sig') and k.n('opens') == n


@q('U02', '同样的情况要重新加载工程：也先存好，不返回 XAE_UNSAVED')
def _(r, k):
    r.open(boxes=[])
    p, t = other(r)
    unsaved(k, p, t)
    x = k.call('xae_open', solution=r.sln, force=True)
    return x['reloaded'] and p.read_bytes() == t.encode()


@q('U03', '没保存的正是刚在磁盘上改过的文件：XAE 自己重新载入就继续')
def _(r, k):
    r.open(boxes=[])
    main = next(x for x in fs.resolve(r.sln)[1].parent.rglob('MAIN.TcPOU'))
    unsaved(k, main, 'OLD', auto=True)
    edit(r, k, 4)
    return k.call('xae_build')['success'] and 'nCycles + 4' in main.read_text(encoding='utf-8-sig')


@q('U04', '两边都改了同一个文件，XAE 也没有重新载入：停下问人，两份都不动')
def _(r, k):
    r.open(boxes=[])
    main = next(x for x in fs.resolve(r.sln)[1].parent.rglob('MAIN.TcPOU'))
    pid = unsaved(k, main, 'MINE')
    edit(r, k, 5)
    old, automation.TAKE_OVER_S = automation.TAKE_OVER_S, 0.3
    try:
        e = k.err('xae_build')
    finally:
        automation.TAKE_OVER_S = old
    row = next(x for x in k.desk.rows() if x['pid'] == pid)
    return e['code'] == 'XAE_UNSAVED' and 'MAIN.TcPOU' in e['error'] and 'nCycles + 5' in main.read_text(encoding='utf-8-sig') and row['docs'][str(main)]['text'] == 'MINE'


@q('U05', 'xae_close(save=false)：能关闭；磁盘上的文件不变，XAE 里没保存的那份另存')
def _(r, k):
    r.open(boxes=[])
    p, t = other(r, 'NOT SAVED')
    old = p.read_bytes()
    unsaved(k, p, t)
    x = k.call('xae_close', save=False)
    kept = x['unsaved_kept_in']
    f = fs.AREAS['workspace'] / kept[0].split('/', 1)[1]
    return x['closed'] and p.read_bytes() == old and len(kept) == 1 and '/_trash/' in kept[0] and f.read_bytes() == t.encode()


@q('U06', 'XAE 没有交出内容：不关闭，不丢')
def _(r, k):
    r.open(boxes=[])
    p, t = other(r)
    pid = unsaved(k, p, t)
    k.desk.change(pid, stubborn=True)
    try:
        return k.err('xae_close', save=False)['code'] == 'XAE_UNSAVED' and k.err('xae_open', solution=r.sln, force=True)['code'] == 'XAE_UNSAVED' and k.desk.rows()[0]['docs']
    finally:
        k.desk.change(pid, stubborn=False, docs={})


@q('U07', '先存好的画面可以用 workspace_undo 撤销')
def _(r, k):
    r.open(boxes=[])
    p, t = other(r)
    old = p.read_bytes()
    unsaved(k, p, t)
    k.call('xae_open', solution=r.sln, force=True)
    k.call('workspace_undo', workspace='/'.join(r.sln.split('/')[:2]))
    return p.read_bytes() == old


@q('U08', '重新启动服务以后：XAE 自己保存过的工程不用重新打开')
def _(r, k):
    r.open()
    r.scan()
    n = k.n('opens')
    k.restart_service()
    x = k.call('xae_open', solution=r.sln)
    return x['load_mode'] == 'none' and k.n('opens') == n + 1            # the stand-in counts the connection as one


@q('U09', '激活用户自己打开的工程：不发出保存命令；工程文件是 GBK 也能激活，文件不动')
def _(r, k):
    d, = mine(r, k)
    p = next(d.rglob('*.tsproj'))
    p.write_bytes(p.read_text(encoding='utf-8-sig').replace('</TcSmProject>', '<!-- 机械臂 --></TcSmProject>').encode('gbk'))
    was, ops = p.read_bytes(), []
    with On():
        call = BRIDGE.call
        BRIDGE.call = lambda op, *a, **kw: (ops.append(op), call(op, *a, **kw))[1]
        try:
            x = k.call('xae_activate')
        finally:
            BRIDGE.call = call
    return x['success'] and 'activate' in ops and not {'save', 'save_docs', 'close', 'build', 'sync_text'} & set(ops) and p.read_bytes() == was


def run(t, s):
    k = Kit(t, s)
    t.section(f'v4.7 GBK 工程文件、XAE 中未保存的文件：自出 {len(Q)} 题（模拟）')
    only = {x for x in os.environ.get('TCMCP_IOQ', '').split(',') if x}
    r = Rig(k)
    try:
        for no, title, fn in Q:
            if only and no not in only:
                continue
            try:
                good = fn(r, k)
            except Exception as e:
                good, title = False, f'{title}：{type(e).__name__} {str(e)[:900]}'
            if not good and os.environ.get('TCMCP_KEEP_GOING'):
                print('  BAD', no, title)
                continue
            k.ok(good, f'{no} {title}')
    finally:
        k.t.ANSWER['yes'] = True
        c.RUN_SESSION = c.CONTROL = False
        k.fresh(3)
