"""L2 XAE automation and L4 XAE deployment (activate / login), through the PowerShell DTE worker."""
import contextlib, json, os, re, shutil, threading, time
from pathlib import Path
import common as c
from lib import crash, diag, fs, instance, loadcheck, offline, sessions, tcobj, winobs
from lib import xae_bridge
from lib.xae_bridge import BRIDGE

T_SHORT, T_OPEN, T_BUILD, T_DEPLOY = 60, 200, 280, 200
STATUS_S = 6              # xae_status answers within this time, whatever XAE does
SETTLE_S = 1             # scale of the waits after a runtime restart; the selftest sets 0


def shutdown():
    try:
        BRIDGE.stop(quit_xae=c.settings()['xae']['close_on_exit'])
    except Exception:
        pass


def _abs(rel, kinds):
    area, p, nrel = fs.resolve(rel, kinds=kinds)
    if area != 'workspace':
        raise c.ToolError('READ_ONLY', 'XAE 只打开工作区中的工程（XAE 会改写文件）：' + rel,
                          '先 project_checkout 检出，再 xae_open workspace/.../*.sln')
    return str(p), nrel


def _status():
    if not BRIDGE.alive():
        return {'started': False}
    return BRIDGE.call('status', timeout=T_SHORT)


def _build_info():
    b = c.STATE.get('build')
    if not b:
        return None
    return dict(b, stale=b['time'] < max(c.changed_at(b.get('solution')), c.STATE.get('xae_changed_at', 0)))


# ------------------------------------------------------------------ which XAE
#
# One XAE is used at a time. The choice is made here, from facts: the running object table (PID and
# open solution), the process list (PID, creation time, window) and the record of the XAE this
# service started or attached to before. The record survives a restart of the worker or service.
_start_lock = threading.Lock()
CORPSE_S = 60            # how long a crashed XAE may take to disappear; it does not when somebody has to close the message of Windows first
STARTING_S = 90          # a new XAE needs this long, at most, to publish itself


def _record_file():
    d = c.output_dir() / 'state'
    d.mkdir(exist_ok=True)
    return d / 'xae.json'


def _record():
    try:
        return json.loads(_record_file().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _loaded_at(rel):
    """Note when files went into XAE, so that a restarted service knows whether they changed since."""
    rec = _record()
    if rec:
        rec['loaded'] = {'solution': rel, 'at': time.time()}
        _write_record(rec)
    PLC_FILES.clear()
    try:
        PLC_FILES.update({fs.rel_of(str(p)): fs.text_of(p) for p in fs.walk(fs.resolve(rel)[1].parent) if p.suffix.lower() == '.plcproj'})
    except (OSError, c.ToolError):
        PLC_FILES.clear()


PLC_FILES = {}           # the .plcproj files as XAE has them loaded


def in_step(sln=None):
    """XAE has just saved and nothing waits to be taken over: after a restart of the service the project need not be loaded again."""
    sln = sln or c.STATE.get('solution')
    if sln and sln == c.STATE.get('solution') and not any(k.startswith('/'.join(sln.split('/')[:2]) + '/') for k in list(c.DIRTY)) and c.STATE.get('opened_at', 0) >= c.changed_at():
        _loaded_at(sln)


def _changed_since_load(rel):
    rec = _record() or {}
    old = rec.get('loaded') or {}
    name = rel.split('/')[1]
    if name in fs.links():
        # The person works in it too, and XAE has what they do there. Only what this service wrote behind XAE's back counts.
        from lib import history
        born = rec['created'] / 1e7 - 11644473600 if rec.get('created') else 0
        return history.last_change(name) > (old['at'] if old.get('solution') == rel else born)
    if old.get('solution') != rel:
        return True
    root = fs.resolve(rel)[1].parent
    return any(f.stat().st_mtime > old['at'] for f in fs.walk(root) if f.suffix.lower() in fs.TYPES | {'.vcxproj', '.filters'})


def _write_record(rec):
    tmp = _record_file().with_suffix('.tmp')
    tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, _record_file())


def _remember(pid, owned):
    row = winobs.find(pid) if pid else None
    old = _record() or {}
    rec = {'pid': pid, 'created': row['created'] if row else None, 'owned': bool(owned), 'time': time.strftime('%Y-%m-%d %H:%M:%S')}
    if old.get('pid') == pid and old.get('created') == rec['created'] and old.get('loaded'):
        rec['loaded'] = old['loaded']
    _write_record(rec)
    LAST['rec'] = rec
    winobs.keep(pid, rec['created'])


LAST = {}                # the XAE used last; unlike the record it is kept when that XAE has gone


def _is_dead(rec):
    """True when the process does not exist any more or Windows is already writing its crash report. Not known counts as alive."""
    return bool(rec and rec.get('pid')) and (winobs.same_process(rec['pid'], rec.get('created')) is False or winobs.crashing(rec['pid']))


def _abnormal(rec):
    """Windows writes no record of some crashes. The exit code tells them from a window that somebody closed (0) or a process that was ended (1)."""
    code = winobs.exit_code(rec['pid'], rec.get('created')) if rec and rec.get('pid') else None
    return {'signature': f'退出代码 0x{code:08X}', 'code': f'{code:08x}'} if code is not None and (code >= 0x80000000 or code in (3, 0x40000015)) else None


def _closed_by_person(rec):
    """It has gone, Windows knows how it ended, and that was no crash."""
    return bool(rec and rec.get('pid')) and winobs.exit_code(rec['pid'], rec.get('created')) is not None and not _abnormal(rec) and not (c.STATE.get('xae_crashed') or {}).get('signature')


def _replaceable(rec=None):
    """May a new XAE take the place of this one without asking? One that this service started: yes. One that the person had opened: only
    when it has crashed for certain; when the person closed it, it stays closed."""
    rec = rec or LAST.get('rec') or {}
    if _closed_by_person(rec):
        return False
    return bool(rec.get('owned') or rec.get('pid') and _is_dead(rec) and (c.STATE.get('xae_crashed') or {}).get('signature'))


def _lost(rec):
    """This XAE has gone. Crashed or closed: only a crash may be followed by a new one without asking."""
    died = crash.find(rec['pid'], created=rec.get('created')) or _abnormal(rec)
    diag.event('xae_crashed' if died else 'xae_closed_by_user', pid=rec['pid'], owned=rec.get('owned'))
    LAST['rec'] = rec
    _forget()
    c.STATE.update(build=None, solution=None, opened_at=0, xae_closed=not died, xae_crashed=died)


def _forget():
    try:
        _record_file().unlink()
    except OSError:
        pass


def managed_pids():
    r = _record()
    return {r['pid']} if r and r.get('pid') else set()


def _norm(p):
    return os.path.normcase(os.path.normpath(p or ''))


def _in_workspace(path):
    return bool(path) and any((_norm(path) + os.sep).startswith(r + os.sep) for r in map(_norm, _roots()))


def _roots():
    """The folders whose projects this service may open and close in XAE."""
    return [str(fs.AREAS['workspace'].resolve()), *(str(p) for p in fs.links().values())]


def _own_project(path):
    """The person's own project that may be changed in place."""
    return bool(path) and any((_norm(path) + os.sep).startswith(_norm(str(p)) + os.sep) for p in fs.links().values())


def _brief(i):
    return {k: i.get(k) for k in ('pid', 'solution', 'unsaved', 'readable', 'title', 'state') if i.get(k) is not None}


def _instances():
    """Running XAEs: ROT entries joined with the process list. listed=False: not reachable through COM."""
    snap, theirs = winobs.snapshot() or [], {o['pid'] for o in instance.others()}      # another service of this folder uses those
    dead = [w['pid'] for w in snap if winobs.crashing(w['pid'], 0)]           # a call into one of these would never come back
    rot = {int(i['pid']): dict(i, listed=True) for i in
           BRIDGE.call('instances', {'progids': c.settings()['xae']['progids'], 'skip': dead + sorted(p for p in theirs if p)}, timeout=T_SHORT).get('instances') or [] if int(i['pid']) not in dead and int(i['pid']) not in theirs}
    for w in snap:
        if w['pid'] in dead or w['pid'] in theirs:
            continue
        rot.setdefault(w['pid'], {'pid': w['pid'], 'listed': False, 'readable': False, 'solution': None})
        rot[w['pid']].update({k: w[k] for k in ('created', 'title', 'state', 'session')})
    return list(rot.values())


def choose(instances, record, want=None):
    """Pick the XAE to use. Returns (instance or None, reason). Raises when the choice is not unique.

    want is the solution about to be opened. An XAE with a project outside the workspace is the
    user's own work and is never picked.
    """
    ok = [i for i in instances if i.get('readable')]
    if want:
        same = [i for i in ok if _norm(i.get('solution')) == _norm(want)]
        if len(same) > 1:
            raise c.ToolError('XAE_AMBIGUOUS', '同一个工程在多个 XAE 中打开，已暂停写入', '请用户只保留一个，或用 xae_start(pid=…) 指定',
                              candidates=[_brief(i) for i in same])
        if same:
            return same[0], '已打开这个工程'
        # The person's own project stays open: another one is opened next to it, unless this service opened it itself.
        ok = [i for i in ok if not _own_project(i.get('solution')) or record and record.get('owned') and i['pid'] == record['pid']]
    if record:
        mine = next((i for i in ok if i['pid'] == record['pid'] and
                     (record.get('created') is None or i.get('created') in (None, record['created']))), None)
        if mine and (not mine.get('solution') or _in_workspace(mine['solution'])):
            return mine, '本服务之前使用的 XAE'
    for pool, why in (([i for i in ok if _in_workspace(i.get('solution'))], '正打开工作区工程'),
                      ([i for i in ok if not i.get('solution')], '空闲的 XAE')):
        if len(pool) == 1:
            return pool[0], why
        if len(pool) > 1:
            raise c.ToolError('XAE_AMBIGUOUS', f'有 {len(pool)} 个可用的 XAE，无法判断该用哪一个，已暂停写入',
                              '请用户关掉多余的，或用 xae_start(pid=…) 指定', candidates=[_brief(i) for i in pool])
    return None, '没有可复用的 XAE'


def _is_young(i):
    # created is a FILETIME (100 ns since 1601); Windows only.
    return bool(i.get('created')) and time.time() - (i['created'] / 1e7 - 11644473600) < STARTING_S


def _not_shared(want):
    """One project belongs to one service: two XAEs would overwrite each other's files."""
    for o in instance.others():
        if want and o['solution'] and _norm(str(fs.resolve(o['solution'], must_exist=False)[1])) == _norm(want):
            raise c.ToolError('XAE_OTHER_SESSION', f'第 {o["service"]} 个服务正在用这个工程，这里没有再打开它', '同一个工程只给一个服务用：在那个服务的会话里做，或让它先 xae_close')


def _find_existing(want, pid):
    _not_shared(want)
    deadline = time.monotonic() + STARTING_S
    while True:
        found = _instances()
        if pid:
            hit = next((i for i in found if i['pid'] == pid), None)
            if not hit or not hit.get('readable'):
                raise c.ToolError('XAE_NOT_RUNNING', f'PID {pid} 不是可连接的 XAE', '用 xae_status 查看', candidates=[_brief(i) for i in found])
            if hit.get('solution') and not _in_workspace(hit['solution']):
                raise c.ToolError('XAE_OTHER_PROJECT', '这个 XAE 正打开用户自己的工程，还没有允许直接修改', '用户要改这个工程：project_attach()，离线机上确认一次；只要副本时用 project_checkout', solution=hit['solution'])
            return hit, '用户指定'
        rec = _record()
        hit, why = choose(found, rec, want)
        if hit:
            return hit, why
        silent = [i for i in found if not i.get('readable')]
        young = [i for i in silent if _is_young(i)]
        if young and time.monotonic() < deadline:
            # An XAE is still starting. Opening another one now is how duplicates were made.
            with diag.span('wait_xae_starting'):
                time.sleep(1.0)
            continue
        name = os.path.splitext(os.path.basename(want))[0].lower() if want else None
        block = [i for i in silent if (rec and i['pid'] == rec['pid']) or i in young or i.get('listed')
                 or (name and (i.get('title') or '').lower().startswith(name))]
        if block:
            raise c.ToolError('XAE_UNREACHABLE', '已有 XAE 在运行但没有应答，所以没有再启动一个',
                              '常见原因：XAE 有对话框（用 xae_dialog 查看）、正忙，或以管理员身份运行而服务不是。请用户先处理；确实需要另开一个时用 xae_start(new=true)',
                              candidates=[_brief(i) for i in block])
        return None, why


def ensure_started(visible=None, ask=True, attach_only=False, want=None, explicit=False, pid=None, new=False):
    """Reuse a running XAE; create one only when none can be reused (asks the operator if configured).

    explicit: the user asked for XAE. Otherwise an XAE the user closed is not started again.
    """
    with BRIDGE.hold(), _start_lock:        # parallel requests wait and then share the same XAE
        return _ensure_started(visible, ask, attach_only, want, explicit, pid, new)


def _elsewhere(cur, want):
    """The person's own project is neither closed for another one nor opened a second time: True when another XAE has to be used."""
    if not want or _norm(cur) == _norm(want):
        return False
    if _own_project(cur) and not (_record() or {}).get('owned'):
        return True
    return _own_project(want) and any(_norm(i.get('solution')) == _norm(want) for i in _instances())


def _ensure_started(visible, ask, attach_only, want, explicit, pid, new):
    cfg = c.settings()['xae']
    if BRIDGE.alive():
        st = BRIDGE.call('status', timeout=T_SHORT)
        if st.get('started') and st.get('pid') and _is_dead({'pid': st['pid']}):       # the reference outlived the process
            BRIDGE.kill()
            c.STATE.update(build=None, solution=None, opened_at=0)
            st = {}
        if st.get('started') and not new and (pid is None and not _elsewhere(st.get('solution'), want) or pid is not None and st.get('pid') == pid):
            return dict(st, reused=True)
        if st.get('started'):
            BRIDGE.stop()                   # another XAE was asked for; the current one stays open
            c.STATE.update(build=None, solution=None, opened_at=0)
    rec = _record()
    if rec and _is_dead(rec):
        _lost(rec)
    if not new:
        hit, why = _find_existing(want, pid)
        if hit:
            rec = _record()
            owned = bool(rec and rec['pid'] == hit['pid'] and rec.get('owned'))
            st = BRIDGE.call('start', {'progids': cfg['progids'], 'mode': 'attach', 'pid': hit['pid'], 'owned': owned}, timeout=T_OPEN)
            _remember(hit['pid'], owned)
            c.STATE['xae_closed'] = False
            diag.event('xae_attached', pid=hit['pid'], reason=why, owned=owned)
            c.log(f'复用已打开的 XAE（PID {hit["pid"]}，{why}）')
            return dict(st, reused=True, reason=why)
        if attach_only:
            raise c.ToolError('XAE_NOT_RUNNING', '没有可复用的 XAE', '用 xae_start 新建')
    if c.STATE.get('xae_closed') and not explicit:
        raise c.ToolError('XAE_CLOSED', 'XAE 已被关闭（可能是用户关的），没有自动重新打开', '用户同意后调用 xae_start 或 xae_open')
    again = c.STATE.get('xae_crashed') and _replaceable()      # its start was agreed to; a crash does not take that back
    if ask and cfg['confirm_start'] and not again:
        c.confirm('启动 XAE', '请求以自动化方式启动一个新的 TwinCAT XAE 窗口。\n不会自动激活配置或下载程序。')
    vis = cfg['visible'] if visible is None else visible
    diag.event('xae_launch_requested', visible=bool(vis))
    before = {r['pid'] for r in winobs.snapshot() or []}
    st = BRIDGE.call('start', {'progids': cfg['progids'], 'mode': 'new', 'visible': bool(vis), 'gentle': crash.gentle(),
                                'skip': [p for p in before if winobs.crashing(p, 0)]}, timeout=T_OPEN)
    if not st.get('pid'):                   # the window did not exist yet: the process that is new since the start is ours
        fresh = [r['pid'] for r in winobs.snapshot() or [] if r['pid'] not in before]
        st['pid'] = fresh[0] if len(fresh) == 1 else None
        if not st['pid']:
            st['pid_problem'] = '没有得到新 XAE 的进程号；窗口观察和对话框功能暂时不能用，用 xae_status 查看'
    if st.get('pid'):
        _remember(st['pid'], True)
    c.STATE.update(xae_closed=False, xae_crashed=None)
    row = winobs.find(st['pid']) if st.get('pid') else None
    # "Launch requested" and "window verified" are different facts; both are reported.
    st['window'] = row['state'] if row else ('visible' if st.get('window_visible') else 'unknown')
    st['window_verified'] = bool(row and row['visible']) if row else None
    diag.event('xae_launched', pid=st.get('pid'), window=st['window'], verified=st['window_verified'], problems=st.get('problems') or None)
    c.log(f'新建 XAE 实例（PID {st.get("pid")}，窗口 {st["window"]}）')
    return dict(st, reused=False)


# ------------------------------------------------------------------ open / bring edits in
def _tree_items(project_path, rel, info_by_file):
    """The parts of one PLC object as tree paths, for sync_text."""
    include = info_by_file.get(rel.lower())
    if include is None:
        return None
    obj = tcobj.parse(fs.load(rel)[0])
    base = '^'.join([project_path] + re.split(r'[\\/]', include)[:-1] + [obj['name']])
    items = [{'path': base, 'part': 'decl', 'text': obj['declaration']}]

    def impl(path, node):
        im = node.get('implementation')
        if im and im['lang'] not in ('ST', 'NONE'):
            return False                    # graphical code is never written as text
        if im and im['lang'] == 'ST':
            items.append({'path': path, 'part': 'impl', 'text': im['text']})
        return True
    if not impl(base, obj):
        return None
    for ch in obj['children']:
        p = '^'.join([base] + ([x for x in re.split(r'[\\/]', ch['folder']) if x] if ch.get('folder') else []) + [ch['name']])
        if ch['kind'] not in ('ACTION', 'TRANSITION'):
            items.append({'path': p, 'part': 'decl', 'text': ch['declaration']})
        if ch['kind'] == 'PROPERTY':
            for acc in ('get', 'set'):
                if acc in ch:
                    items.append({'path': p + '^' + acc.capitalize(), 'part': 'decl', 'text': ch[acc]['declaration']})
                    if not impl(p + '^' + acc.capitalize(), ch[acc]):
                        return None
        elif not impl(p, ch):
            return None
    return items


def _sync_in_place(status, rel_sln, dirty):
    """Take edited text over without closing the solution. True when every part was read back equal."""
    from tools.projects import find_plcproj
    from lib import plcproj
    plcs = [p for p in status.get('plcs') or [] if p.get('project_path')]
    if not plcs or not dirty or len(plcs) != len(status['plcs']):
        return False
    pps = sorted(PLC_FILES) if len(plcs) > 1 else [find_plcproj(rel_sln)]
    trees, files = {}, {}
    for pp in pps:
        inf = plcproj.info(fs.load(pp)[0])
        own = plcs[0] if len(plcs) == 1 else next((p for p in plcs if p['name'].lower() in ((inf['name'] or '').lower(), Path(pp).stem.lower())), None)
        if not own:
            continue
        trees[pp] = own['project_path']
        files[pp] = {fs.join(pp, x['include']).lower(): x['include'] for x in inf['compiles']}
    if len(set(trees.values())) != len(trees):
        return False
    new, gone = [], []
    for rel in [r for r, k in dirty.items() if k != 'text']:
        if not rel.lower().endswith('.plcproj'):
            continue                        # a new or removed object: named by its .plcproj
        d = plcproj.only_objects(PLC_FILES.get(rel), fs.load(rel)[0]) if rel in trees else None
        if d is None:
            return False                    # libraries, settings, pages: XAE has to load the project
        path = lambda inc: '^'.join([trees[rel]] + re.split(r'[\\/]', inc)[:-1] + [re.split(r'[\\/]', inc)[-1].rsplit('.', 1)[0]])
        new += [(fs.join(rel, i).lower(), path(i)) for i in d[0]]
        gone += [(fs.join(rel, i).lower(), path(i)) for i in d[1]]
    named = {r for r, _ in new + gone}
    if any(k != 'text' and not r.lower().endswith('.plcproj') and r.lower() not in named for r, k in dirty.items()):
        return False
    if named and not _plc_taken_over([p for _, p in new], [p for _, p in gone]):
        return False
    items = []
    for rel in dirty:
        if rel.lower().endswith('.plcproj') or rel.lower() in {r for r, _ in gone}:
            continue
        pp = next((x for x in files if rel.lower() in files[x]), None)
        part = _tree_items(trees[pp], rel, files[pp]) if pp else None
        if part is None:
            return False
        items += part
    if not items:
        return True
    try:
        r = BRIDGE.call('sync_text', {'items': items}, timeout=T_SHORT)
    except c.ToolError as e:
        if e.code in ('XAE_UNSAVED', 'XAE_BUSY', 'TIMEOUT', 'XAE_NOT_STARTED'):
            raise
        diag.event('sync_fallback', code=e.code)
        return False
    return bool(r.get('verified'))


PLC_RELOAD_S = 5.0       # XAE loads one PLC project again by itself in this time, or not at all


def _plc_taken_over(new, gone):
    """XAE sees that a .plcproj has changed on disk and can load that PLC again by itself, which is much quicker than the whole
    solution with its I/O. True when the new objects are in the tree and the removed ones are not. Once in vain is enough for this XAE."""
    pid = (_record() or {}).get('pid')
    if c.STATE.get('plc_reload_no') == pid or not PLC_RELOAD_S or not BRIDGE.call('docs', timeout=T_SHORT).get('autoload'):
        return False
    end = time.monotonic() + PLC_RELOAD_S
    while True:
        _watch('sync_text')
        try:
            r = {x['path']: x['found'] for x in BRIDGE.call('lookup', {'paths': new + gone}, timeout=T_SHORT)['items']}
        except c.ToolError as e:
            if e.code in ('TIMEOUT', 'XAE_NOT_STARTED', 'XAE_DIED', 'XAE_CLOSED'):
                raise
            r = {}
        if r and all(r[p] for p in new) and not any(r[p] for p in gone):
            return True
        if time.monotonic() > end:
            c.STATE['plc_reload_no'] = pid
            diag.event('sync_fallback', code='PLC_NOT_RELOADED')
            return False
        time.sleep(0.1)


def _sources_ready(files):
    """The compiler reads C++ files from disk. Only an unsaved copy in an XAE editor would win over it."""
    r = BRIDGE.call('docs', timeout=T_SHORT)
    mine = {_norm(str(fs.resolve(f, kinds=None)[1])) for f in files if fs.resolve(f, must_exist=False, kinds=None)[1].exists()}
    hit = [x for x in r.get('unsaved') or [] if _norm(x) in mine]
    if hit:
        raise c.ToolError('XAE_UNSAVED', 'XAE 中有未保存的 C++ 文件，和刚才的修改冲突：' + '; '.join(hit), '请用户在 XAE 中关闭这些文件（不保存），或告诉我以哪一份为准')
    return bool(r.get('autoload'))


def _failed_before(rel, stamp=None):
    """The same files have just failed to load: answer at once instead of waiting for the same end."""
    old = c.STATE.get('load_failed')
    if old and old['solution'] == rel and old['stamp'] == (stamp or loadcheck.newest(rel)):
        raise c.ToolError(old['code'], '这个工程刚才已经加载失败，之后文件没有修改过，没有再等一遍' if old['code'] == 'PROJECT_LOAD_FAILED' else
                          'XAE 刚才打开这个工程时反复崩溃，没有再试一遍', old['hint'], **old['extra'])


def _unsaved():
    return [str(x) for x in BRIDGE.call('docs', timeout=T_SHORT).get('unsaved') or []]


def _open_folder():
    """(folder, workspace path) of the solution XAE has open, when it is in the workspace."""
    sln = BRIDGE.call('status', timeout=T_SHORT).get('solution') or ''
    return (os.path.dirname(_norm(sln)), fs.rel_of(sln)) if _in_workspace(sln) else (None, None)


def _refuse_unsaved(names, why):
    raise c.ToolError('XAE_UNSAVED', why + '：' + '；'.join(names[:10]), '请用户在 XAE 中保存或关闭这些文件，再重试', files=names[:20])


def save_open_documents(rel=None):
    """Documents that are changed in XAE but not saved (a page counts as changed as soon as XAE has touched it) used to stop every
    load and every edit. They are saved into the working copy first: nothing is lost, and workspace_undo takes it back.
    Only a document whose file this service has changed as well is a real conflict: XAE is given a moment to take the file over
    by itself, then the person decides. -> the files that were saved."""
    un = _unsaved()
    if not un:
        return []
    folder, sln = _open_folder()
    outside = [x for x in un if not folder or not _norm(x).startswith(folder + os.sep)]
    if outside:
        _refuse_unsaved(outside, 'XAE 中有未保存的文件，而且不在工作区的工程里')
    sure = c.STATE.get('solution') == sln and c.STATE.get('opened_at')          # after a restart of the service only the times of the files are known
    at = 0 if sure else ((_record() or {}).get('loaded') or {}).get('at') or time.time()

    def ours(x):
        try:
            return fs.rel_of(x) in c.DIRTY or not sure and os.path.getmtime(x) > at
        except (OSError, c.ToolError):
            return False
    end = time.monotonic() + TAKE_OVER_S
    while any(ours(x) for x in un) and time.monotonic() < end:
        _watch('sync_text')                 # answers "changed outside, load again?" for files of this service
        time.sleep(0.1)
        un = _unsaved()
    both = [x for x in un if ours(x)]
    if both:
        _refuse_unsaved(both, '这些文件在 XAE 里改过没有保存，磁盘上也刚被改过，不能替用户决定留哪一份')
    if not un:
        return []
    from lib import history
    kept = history.guard(sln)
    r = BRIDGE.call('save_docs', {'files': un}, timeout=T_SHORT)
    if kept:
        history.settle(sln)
    if r.get('unsaved'):
        _refuse_unsaved([str(x) for x in r['unsaved']], 'XAE 没有把这些文件保存下来' + ('（' + '；'.join(r['problems'])[:300] + '）' if r.get('problems') else ''))
    c.STATE['xae_changed_at'] = time.time()
    in_step(sln)
    out = [fs.rel_of(x) for x in un]
    diag.event('open_documents_saved', count=len(out))
    c.log('已先保存 XAE 中没保存的文件：' + '、'.join(x.rsplit('/', 1)[-1] for x in out))
    return out


TAKE_OVER_S = 4.0


def _load(path, rel, reload, force):
    """Load a solution in XAE. Two things can go wrong, and they are treated differently.

    XAE has crashed: its process is gone, nothing is left to close or to ask about. A new one is started at once and the solution is
    loaded gently, with as few automation calls as possible. Twice at most.
    XAE runs but the project did not load: once more without XAE's cache for this solution, then in a fresh XAE, only in place of
    one this service started and without unsaved files. When that fails too, say which files changed since it last worked."""
    with diag.span('check_files'):
        fixed = loadcheck.repair(rel)
        for f in fixed:
            c.DIRTY.pop(f, None)            # this load takes them over
        found = loadcheck.check(rel)
        stamp = loadcheck.newest(rel)
    stop = [i for i in found if i['blocks']]
    if stop:
        raise c.ToolError('PROJECT_FILE_BROKEN', '工程文件有问题，XAE 打不开，没有让 XAE 去试：' + '；'.join(f'{i["file"]} {i["problem"]}' for i in stop[:5]),
                          _undo_hint(rel), problems=found[:30], changed_since_last_load=(loadcheck.changed(rel) or [])[:40])
    if not force:
        _failed_before(rel, stamp)
    args = {'path': path, 'save_current': False, 'reload': reload, 'workspace_root': _roots()}
    moved, notes = [], []

    def do(how, **more):
        st = BRIDGE.call('open', dict(args, **more), timeout=T_OPEN + 60)
        if tries.rows:
            diag.event('project_load_recovered', solution=rel, how=how)
        return st

    def same_xae():
        args.update(reload=True, plain=True, wait_s=60)
        BRIDGE.call('close', {'save': False}, timeout=T_SHORT)
        moved.extend(_move_cache(rel))

    def fresh():
        args.update(reload=True, plain=True, wait_s=60)
        moved.extend(_move_cache(rel))
    tries = _Tries(rel, force)
    st = tries.run('当前 XAE', do, same_xae, fresh, notes)
    if st is None:
        ch = loadcheck.changed(rel)
        extra = dict(tries.extra(), problems=found[:30], changed_since_last_load=ch[:40] if ch is not None else None, moved_cache=moved, restart_xae=notes[-1] if notes else None)
        code, error, hint = tries.failure('打开工程', _undo_hint(rel, ch), files_unchanged=ch == [])
        c.STATE.update(solution=None, opened_at=0, build=None, load_failed={'solution': rel, 'stamp': stamp, 'code': code, 'hint': hint, 'extra': extra})
        raise c.ToolError(code, error, hint, **extra)
    c.STATE['load_failed'] = None
    if tries.rows:
        st['recovered'] = {'how': tries.how, 'before': [{k: x[k] for k in ('how', 'seconds', 'problem', 'crash') if x.get(k)} for x in tries.rows], 'moved_cache': moved}
    if found:
        st['file_problems'] = found[:30]
    if fixed:
        st['encoding_repaired'] = fixed
    return st


class _Tries:
    """One piece of work that XAE may not survive, tried again within limits. Never more than two crashes or three attempts in one call."""

    def __init__(self, solution, force=False):
        self.solution, self.rows, self.how = solution, [], None
        # Where the last calls have already ended in crashes, one more crash is enough to know.
        self.crashes = 1 if crash.history().get('given_up', 0) >= 2 and not force else 2

    def attempt(self, how, do, **more):
        t = time.time()
        try:
            r = do(how, **more)
        except c.ToolError as e:
            if e.code not in ('PROJECT_LOAD_FAILED', 'XAE_DIED') or e.code == 'XAE_DIED' and not _replaceable():
                raise                       # the person has closed it
            self.rows.append({'how': how, 'code': e.code, 'seconds': round(time.time() - t, 1), 'problem': e.error, 'detail': e.extra.get('detail'),
                              **({'crash': (e.extra.get('crash') or {}).get('signature') or '没有找到 Windows 崩溃记录'} if e.code == 'XAE_DIED' else {})})
            diag.event('project_load_failed', solution=self.solution, how=how, seconds=self.rows[-1]['seconds'], problem=e.error)
            return None
        self.how = how
        crash.ok()
        return r

    def died(self):
        return bool(self.rows) and self.rows[-1]['code'] == 'XAE_DIED'

    def run(self, how, do, same_xae, fresh, notes):
        """do(how, **more) is the work. same_xae() prepares another try in the running XAE, fresh() one in a new XAE."""
        gentle = crash.gentle()
        st = self.attempt(how + ('（慢速方式）' if gentle else ''), do, **({'plain': True} if gentle else {}))
        if st is not None or not c.settings()['xae'].get('auto_recover', True):
            return st
        c.log(f'{self.solution} 没有加载出来，正在自动恢复')
        if not self.died() and same_xae and BRIDGE.alive():
            try:
                same_xae()
                st = self.attempt('同一个 XAE 中关闭方案、移走缓存后再打开', do)
            except c.ToolError as e:
                if e.code != 'XAE_DIED':
                    raise
                self.rows.append({'how': '关闭没有加载成功的方案', 'code': e.code, 'seconds': 0, 'problem': e.error, 'crash': (e.extra.get('crash') or {}).get('signature')})
        while st is None and len(self.rows) < 3 and sum(r['code'] == 'XAE_DIED' for r in self.rows) < self.crashes:
            was = self.died()
            why = _new_xae()
            if why:
                notes.append(why)
                break
            fresh()
            st = self.attempt('XAE 崩溃，自动重开后用慢速方式再做' if was else '重新启动 XAE 后再打开', do)
        if st is None and any(r['code'] == 'XAE_DIED' for r in self.rows):
            crash.gave_up()
        return st

    def extra(self):
        out = {'tries': self.rows}
        if any(r['code'] == 'XAE_DIED' for r in self.rows):
            out['crashes'] = [r['crash'] for r in self.rows if r.get('crash')]
            out['repair'] = 'docs/XAE崩溃处理.md；离线机上双击 xae_crash_check.bat 收集版本、崩溃记录并逐步试出是哪一步崩溃'
        return out

    def failure(self, what, hint, files_unchanged=False):
        """(code, error, hint): a crash of XAE and a project that does not load are different findings."""
        dead = [r for r in self.rows if r['code'] == 'XAE_DIED']
        if not dead:
            return 'PROJECT_LOAD_FAILED', f'XAE 打开了方案，但 TwinCAT 工程加载失败（试了 {len(self.rows)} 次）', hint
        seen = next((r['crash'] for r in reversed(dead) if r.get('crash')), None)
        sure = files_unchanged or crash.in_new_project()
        return ('XAE_CRASHED', f'{what}时 XAE 自己崩溃了 {len(dead)} 次（{seen or "没有找到 Windows 崩溃记录"}）' + ('，已自动重开并换慢速方式再试过' if len(self.rows) > 1 else '') + '，仍然不行',
                ('工程文件可以排除：' + ('新建空工程时也崩溃过。' if crash.in_new_project() else '上次加载成功之后没有改过。') if sure
                 else '还不能确定是工程文件还是 XAE 的问题：用 tc_new_project 新建一个空工程，也崩溃就是 XAE 的问题。')
                + '不要反复重试。先看 xae_crash_log，再按 docs/XAE崩溃处理.md 处理；确实要再试时用 force=true')


def _undo_hint(rel, changed=None):
    ws = rel.split('/')[1]
    if changed == []:
        return '上次加载成功之后工程文件没有改过，所以多半是 XAE 本身的问题：看 tries 里 detail.output 的报错，请用户重启电脑或修复 TwinCAT XAE 安装后再试'
    return (('这些文件在上次加载成功之后改过，问题多半在其中：' + '、'.join(changed[:6]) + '。' if changed else '')
            + f'用 workspace_history(workspace="{ws}") 看最近的修改，workspace_undo(workspace="{ws}") 逐步撤销后再 xae_open')


def _new_xae():
    """A fresh XAE in place of the one this service started. Returns None, or why it was not done.

    After a crash nothing is left to close, so nobody is asked. A running one is closed only without unsaved files; with
    xae.auto_restart=false the person at the machine is asked first."""
    rec, last = _record(), LAST.get('rec')
    if not _replaceable(rec or last):
        return '这个 XAE 不是本服务启动的，没有替换它'
    if rec and not _is_dead(rec):
        cfg = c.settings()['xae']
        if not cfg.get('auto_restart', True):
            try:
                c.confirm('重新启动 XAE', 'TwinCAT 工程在当前 XAE 中加载失败。\n\n是否关闭这个由本服务启动的 XAE，再新开一个重试？\n有未保存内容时不会关闭。')
            except c.ToolError as e:
                return '没有重新启动 XAE：' + e.error
        with diag.span('close_broken_xae'):
            closed = BRIDGE.stop(quit_xae=True, owned=True, discard=True)
            end = time.monotonic() + 20
            gone = _is_dead(rec)
            while closed and not gone and time.monotonic() < end:
                time.sleep(0.5)
                gone = _is_dead(rec)
            if not gone:                    # never a second window next to one that is still in use
                c.STATE.update(build=None, solution=None, opened_at=0)
                diag.event('xae_replaced', pid=rec['pid'], closed=False)
                return '原来的 XAE 没有关掉（可能有未保存内容或对话框），没有再开新的；请用户手动关闭它，再调用 xae_open(force=true)'
    old = rec or last or {}
    with diag.span('wait_crash_report'):    # Windows may still be writing the dump; until then the dead process holds the files of the project
        end = time.monotonic() + CORPSE_S
        while old.get('pid') and winobs.same_process(old['pid'], old.get('created')) and time.monotonic() < end:
            diag.touch('等 Windows 写完崩溃报告')
            time.sleep(1)
    diag.event('xae_replaced', pid=old.get('pid'), closed=True)
    BRIDGE.kill()
    _forget()
    c.STATE.update(build=None, solution=None, opened_at=0)
    try:
        ensure_started(ask=False, explicit=True, new=True)
    except c.ToolError as e:
        return f'新的 XAE 没有启动成功：{e.code} {e.error}'
    return None


OFTEN, OFTEN_S = 5, 900   # that many crashes in this time: no more restarts by itself


def restart_after_crash():
    """For work that goes on by itself after a crash. True when a new XAE runs."""
    recent = [x for x in crash.history().get('crashes') or [] if time.time() - x['at'] < OFTEN_S]
    return bool(c.settings()['xae'].get('auto_recover', True) and c.STATE.get('xae_crashed') and _replaceable() and len(recent) < OFTEN and _new_xae() is None)


def _crash_of(e):
    return {'crash': (e.extra.get('crash') or {}).get('signature') or '没有找到 Windows 崩溃记录'}


def surviving(do):
    """Work that may simply be done again: when XAE crashes in it, a new XAE is started and the work is done once more."""
    try:
        return do()
    except c.ToolError as e:
        if e.code != 'XAE_DIED' or not restart_after_crash():
            raise
        first = _crash_of(e)
    diag.event('xae_reopened', reason='crash')
    c.log('XAE 崩溃了，已自动重开，接着做')
    r = do()
    if isinstance(r, dict):
        r['resumed_after_crash'] = first
    return r


# ------------------------------------------------------------------ around every tool that uses XAE
NO_PROJECT = {'xae_start', 'xae_status', 'xae_show', 'xae_dialog', 'xae_open', 'xae_close', 'xae_quit', 'xae_crash_log', 'tc_new_project', 'tc_routes',
              'plc_library_install', 'plc_libraries_installed', 'ads_write', 'coe_write', 'ethercat_set_state'}
AGAIN = {'xae_build', 'plc_check_all', 'plc_static_analysis', 'xae_save'}        # besides the tools that only read


def _back_to_mine(name, args):
    """Another session has its own project in XAE now: open the one of this session again before the tool looks at it."""
    row = sessions.current()
    if row and sessions.others() and name not in NO_PROJECT:
        BRIDGE.take()                       # first the turn, then the look: before that the other session may still change what is open
    now, mine = c.STATE.get('solution'), row and row.get('solution')
    if not mine or not now or mine == now or any(args.get(k) for k in ('project', 'solution', 'pid')):
        return None
    busy = sessions.others(now)
    if name in ('xae_close', 'xae_quit'):
        if busy and (name == 'xae_close' or args.get('close_xae')):
            raise c.ToolError('XAE_OTHER_SESSION', f'XAE 里现在开着的是{sessions.label(busy[0])}的工程 {now}，没有关闭', '本会话的工程已经不在 XAE 里，不用再关。用户明确要关掉另一个会话的工程时，在那个会话里关')
        return None
    if name in NO_PROJECT:
        return None
    try:
        path = _abs(mine, {'.sln'})[0]
    except c.ToolError:
        row['solution'] = None              # deleted or detached in the meantime
        return None
    ensure_started(want=path, explicit=True)
    ensure_open(mine)
    diag.event('session_project_back', solution=mine, instead_of=now)
    return now


def around(name, meta, fn, group, args):
    ours = group in ('automation', 'control')
    was = c.STATE.get('solution')
    changed = _back_to_mine(name, args) if ours else None
    sln = c.STATE.get('solution') or LAST.get('solution')

    def again():
        if sln and not c.STATE.get('solution') and name not in NO_PROJECT and not any(args.get(k) for k in ('project', 'solution', 'pid')):
            ensure_started(want=_abs(sln, {'.sln'})[0], explicit=True)
            ensure_open(sln)
        return fn(**args)
    try:
        r = fn(**args)
    except c.ToolError as e:
        if e.code != 'XAE_DIED' or not ours and name != 'plc_change' or e.extra.get('project'):
            raise
        if not restart_after_crash():
            raise
        diag.event('xae_reopened', reason='crash', tool_name=name)
        if ours and group != 'control' and (meta['annotations']['readOnlyHint'] or name in AGAIN):
            first = _crash_of(e)
            c.log(f'XAE 崩溃了，已自动重开，重新做 {name}')
            r = again()
            if isinstance(r, dict):
                r['resumed_after_crash'] = first
        else:
            # Whether the change was made is not known, so it is not made a second time. The project is opened again for the next step.
            try:
                if sln:
                    ensure_open(sln)
                e.extra.update(xae_reopened=True, project_open_again=bool(sln))
                e.hint = 'XAE 已自动重开' + ('，工程也重新打开了' if sln else '') + '。这一步做没做成还不知道：先读回来核对（xae_tree、xae_item_xml、tc_config），没有做成再调用一次'
            except c.ToolError as e2:
                e.extra.update(xae_reopened=False, reopen_problem=e2.error)
            raise e
    finally:
        if group == 'control':
            from tools import monitor
            monitor.forget()                    # a download gives the variables and types of the PLC new addresses
        now = c.STATE.get('solution')
        if BRIDGE.turn.mine() and now:
            sessions.remember(now)
    if name == 'xae_close':
        sessions.remember(None)
    if isinstance(r, dict):
        lost = sessions.others(was) if was and was != now else []
        if changed or lost:
            r['xae_shared'] = {'project_now': now, 'was_open': changed or was, 'note': '几个 AI 会话在共用一个 XAE，来回换工程每次都要重新加载。请用户再双击一次 start.bat，给另一个会话单独开一个服务'}
    return r


from transport import http_mcp
http_mcp.AROUND = around


def _move_cache(rel):
    """XAE's own cache of window and project state next to the solution. It is made again when the solution is opened."""
    root, out = fs.resolve(rel)[1].parent, []
    for p in [root / '.vs', *root.glob('*.suo')]:
        if p.exists() and not fs.linked(p):
            to = fs.AREAS['workspace'] / '_trash' / (time.strftime('%Y%m%d_%H%M%S') + '_xae_cache') / p.name
            try:
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(p), str(to))
                out.append(p.name)
            except OSError as e:
                c.log(f'{p.name} 没有移走：{type(e).__name__}')
    return out


def ensure_open(solution_rel, force=False):
    """Open the solution unless it is loaded. Edited code is taken over in place where possible."""
    path, rel = _abs(solution_rel, {'.sln'})
    from tools import visu
    wide = visu.unicode_for(rel)            # before the load: one load is enough
    st = BRIDGE.call('status', timeout=T_SHORT)
    if st.get('solution_open') and _elsewhere(st.get('solution'), path):
        ensure_started(want=path, explicit=True)
        st = BRIDGE.call('status', timeout=T_SHORT)
    same = st.get('solution_open') and _norm(st.get('solution')) == _norm(path)
    prefix = rel.rsplit('/', 1)[0].split('/')
    prefix = '/'.join(prefix[:2]) + '/'
    begun = time.time()                     # what is changed from here on is not in this load
    dirty = {k: v for k, v in list(c.DIRTY.items()) if k.startswith(prefix)}
    opened = c.STATE.get('solution') == rel and c.STATE.get('opened_at', 0)
    mode = 'none'
    saved = []
    if st.get('solution_open') and (not same or force or (c.STATE['opened_at'] < c.changed_at() if opened else dirty or _changed_since_load(rel))):
        saved = save_open_documents(rel)
    if not same:
        mode = 'open'
    elif force:
        mode = 'reload'
    elif opened and c.STATE['opened_at'] < c.changed_at() and (dirty or c.changed_at() > c.STATE['opened_at']):
        mode = 'reload'
        src = [k for k, v in dirty.items() if v == 'source']
        rest = {k: v for k, v in dirty.items() if v != 'source'}
        if dirty and c.settings()['xae'].get('inplace_edit', True) and (not src or _sources_ready(src)) and (not rest or _sync_in_place(st, rel, rest)):
            mode = 'in_place'
    elif not opened:
        # Open already when the service met it. Reload only if files changed after XAE took them over.
        mode = 'reload' if dirty or _changed_since_load(rel) else 'none'
    if mode == 'none' and st.get('project_loaded') is False:      # open, but its TwinCAT project never came up, or not yet
        mode = 'open'
    ANSWERED.clear()
    if mode in ('open', 'reload'):
        st = _load(path, rel, mode == 'reload', force)
        c.STATE['build'] = None
        c.log(f'XAE 加载 {rel}')
    if mode != 'none' or not opened:
        for k in dirty:
            c.DIRTY.pop(k, None)
        c.STATE.update(solution=rel, opened_at=begun)
        LAST['solution'] = rel
        _loaded_at(rel)
        loadcheck.loaded(rel)
    if mode != 'none':
        diag.event('solution_' + mode, solution=rel)
    return dict(st, solution_rel=rel, reloaded=mode in ('open', 'reload'), load_mode=mode, **({'saved_in_xae_first': saved} if saved else {}), **({'unicode_enabled': wide} if wide else {}), **({'reload_questions_answered': list(ANSWERED)} if ANSWERED else {}))


# ------------------------------------------------------------------ build
_SUMMARY = re.compile(r'(?m)^\s*(?:\d+>)?={5,}\s*(.*?)\s*={5,}\s*$')
_KINDS = (('succeeded', r'succeeded|成功|erfolgreich'), ('up_to_date', r'up-to-date|最新|aktuell'), ('failed', r'failed|失败|fehler|fehlgeschlagen'), ('skipped', r'skipped|跳过|übersprungen'))
_PLC_DONE = re.compile(r'(?im)^.*?(?:complete|完成|abgeschlossen|fertig)\S*\s*--\s*(\d+)\s*个?\s*(?:errors?|错误|fehler)\s*[,，、]\s*(\d+)\s*个?\s*(?:warnings?|警告|warnung\w*)')


def summary_of(text):
    """The closing line of a build, by its words: XAE writes four numbers or three ("成功或最新 2 个，失败 0 个，跳过 0 个"),
    in the language of the shell. Lines without a failed count (start time, duration) are not a summary."""
    best = None
    for m in _SUMMARY.finditer(text or ''):
        got = {}
        for part in re.split(r'[,，、;；]', re.sub(r'^[^:：\d]*[:：]', '', m[1])):
            n = re.findall(r'\d+', part)
            if len(n) != 1:
                continue
            kinds = [k for k, w in _KINDS if re.search('(?i)' + w, part)]
            if 'succeeded' in kinds:
                got['succeeded'] = int(n[0])
                if 'up_to_date' in kinds:
                    got['includes_up_to_date'] = True
            elif kinds:
                got[kinds[0]] = int(n[0])
        if 'succeeded' in got and 'failed' in got:
            best = dict({'up_to_date': 0, 'skipped': 0}, **got)
    return best


def plc_result(text):
    """What the PLC compiler itself reports: "Build complete -- 0 errors, 0 warnings : ready for download!"."""
    rows = [(int(m[1]), int(m[2])) for m in _PLC_DONE.finditer(text or '')]
    return {'errors': sum(r[0] for r in rows), 'warnings': sum(r[1] for r in rows), 'reports': len(rows)} if rows else None


def fingerprint(item):
    """Identity of a diagnostic without its line number, which moves with every edit."""
    code = re.match(r'\s*([A-Z]{1,3}\d{3,5})', item.get('text') or '')
    text = re.sub(r'\s+', ' ', item.get('text') or '').strip().lower()
    return '|'.join([(item.get('file') or '').replace('\\', '/').lower(), code[1] if code else '', text])


_ERR = re.compile(r'(?i)^(?:\d+>)?\s*(?:(?P<file>[^\s:][^()\n]*?\.\w{2,10})\s*\((?P<line>\d+)?[^)]*\)\s*:?\s*)?(?P<src>[^:\n]{0,160}?:\s*)??\b(?P<lvl>fatal error|error|错误|fehler|warning|警告|warnung)\b\s*(?P<code>[A-Z]{1,4}\d{3,5})?\s*[:：]\s*(?P<text>\S.*)$')
_CODE = re.compile(r'^\s*(?P<code>C\d{4})\s*[:：]\s*(?P<text>\S.*)$')


def output_items(text, limit=200):
    """Errors and warnings written in the build output, for a XAE whose error list cannot be read."""
    out, seen = [], set()
    for line in (text or '').splitlines():
        if len(line) > 4000 or line.lstrip().startswith(('=', '-')):
            continue
        m = _ERR.match(line) or _CODE.match(line)
        if not m:
            continue
        g = m.groupdict()
        warn = (g.get('lvl') or '').lower() in ('warning', '警告', 'warnung')
        body = ((g['code'] + ': ') if g.get('code') else '') + g['text'].strip()
        k = (warn, body, g.get('file'), g.get('line'))
        if k not in seen and len(out) < limit:
            seen.add(k)
            out.append({'level': 'warning' if warn else 'error', 'text': body, 'file': (g.get('file') or '').strip(), 'line': int(g.get('line') or 0), 'project': '', 'from': 'output'})
    return out


def add_output_errors(r, always=False):
    """The error list stays the first source. What only the output says is added when the list shows no error."""
    if (r.get('counts') or {}).get('error') or not (always or r.get('list_readable') is False):
        return r
    found = [i for i in output_items(r.get('output')) if i['level'] == 'error']
    if found:
        r['items'] = found + (r.get('items') or [])
        r['counts'] = dict(r.get('counts') or {}, error=len(found))
        r['total'] = (r.get('total') or 0) + len(found)
        r['errors_from'] = 'output'
    return r


def _task_problems():
    """PLC tasks that differ from the system tasks: the compiler refuses such a project."""
    from lib import tasksync
    from tools import plc
    try:
        sln = c.STATE.get('solution')
        return [] if not sln else tasksync.problems(*(lambda v: (v['project'], v['tasks']))(plc.plc_task_file(sln)))
    except c.ToolError:
        return []


def verdict(r):
    """SUCCESS / FAILED / NOT_RUN / UNKNOWN from this build's own evidence.

    An empty error list alone proves nothing: the project may have been skipped, or the list may be old.
    """
    errors = [i for i in r.get('items') or [] if i.get('level') == 'error']
    n = max(len(errors), (r.get('counts') or {}).get('error', 0))
    before = {fingerprint(i) for i in (r.get('before') or {}).get('items') or [] if i.get('level') == 'error'}
    s, plc = summary_of(r.get('output')), plc_result(r.get('output'))
    if s and plc:
        s['plc'] = plc
    if r.get('failed_projects') or (s and s['failed']):
        return 'FAILED', '编译输出或 XAE 报告有工程失败', s
    if plc and plc['errors']:
        return 'FAILED', f'PLC 编译器报告 {plc["errors"]} 个错误', s
    if s is None and plc and not n and r.get('list_readable') is not False and r.get('failed_projects') == 0:
        return 'SUCCESS', '没有读到汇总行，但 PLC 编译器报告 0 错误，XAE 报告没有工程失败，错误列表也没有错误', {'succeeded': None, 'failed': 0, 'up_to_date': None, 'skipped': None, 'plc': plc}
    if s is None:
        if n:
            return 'FAILED', f'错误列表有 {n} 个错误（没有读到编译输出）', s
        return 'UNKNOWN', '没有读到本次编译的输出汇总，不能证明已编译', s
    if s['succeeded'] + s['up_to_date'] == 0:
        return 'NOT_RUN', '没有任何工程被编译（全部跳过）', s
    if n:
        old = [i for i in errors if fingerprint(i) in before and not _reported(i, r.get('output'))]
        all_before = max(len(before), ((r.get('before') or {}).get('counts') or {}).get('error', 0))
        if errors and len(old) == len(errors) and n <= all_before:
            # They were there before this build, and nothing of it names them: leftovers, usually of an activation that failed.
            if s['succeeded'] or (plc and not plc['errors']):
                return 'SUCCESS', f'本次编译输出确认成功；错误列表里还有 {n} 条编译前就存在的旧错误，不是这次编译产生的，没有计入', s
            return 'UNKNOWN', '工程都是“最新”，这次没有真的编译；错误列表里只有编译前就存在的错误', s
        return 'FAILED', f'错误列表有 {n} 个错误', s
    if s['skipped']:
        return 'UNKNOWN', f'有 {s["skipped"]} 个工程被跳过，请确认其中不包含 PLC', s
    return 'SUCCESS', '本次编译输出确认成功，且没有错误', s


def _reported(item, output):
    text = re.sub(r'^\s*[A-Z]{1,3}\d{3,5}\s*:\s*', '', item.get('text') or '').strip()
    return bool(text) and text in (output or '')


def refuse_cpp_events():
    """C++ projects can run any program while they build. Such a project is built by a person who has read the commands."""
    from lib import autofix
    if c.STATE.get('solution'):
        ev = autofix.cpp_events(fs.resolve(c.STATE['solution'])[1].parent)
        if ev:
            raise c.ToolError('CUSTOM_BUILD_EVENT', 'C++ 工程含自定义编译命令，编译时会在本机执行程序，已停止', '请工程师确认这些命令后在 XAE 中手动编译', events=ev[:20])


def do_build(clean=False, max_items=100, plcproj=None):
    refuse_cpp_events()
    started = time.time()
    args = {'clean': bool(clean), 'max': max_items}
    if plcproj:
        args.update(plcproj=str(fs.resolve(plcproj)[1]), config='Release|' + (BRIDGE.call('platform_get', timeout=T_SHORT)['platform'] or 'TwinCAT RT (x64)'))
    r = BRIDGE.call('build', args, timeout=T_BUILD)
    if not clean and verdict(r)[0] == 'UNKNOWN' and (summary_of(r.get('output')) or {}).get('up_to_date') and (r.get('counts') or {}).get('error'):
        # Nothing was compiled, so nothing proves that the errors left in the list are old: compile everything once.
        r = BRIDGE.call('build', dict(args, clean=True), timeout=T_BUILD)
        r['rebuilt'] = '工程显示“最新”而错误列表里有旧错误，已自动清理后重编一次'
    r = add_output_errors(r, always=verdict(r)[0] != 'SUCCESS')
    r['verdict'], r['verdict_reason'], r['summary'] = verdict(r)
    r['evidence'] = 'NATIVE_XAE' if BRIDGE_IS_REAL() else 'MOCK'
    cnt = r.get('counts') or {}
    left = cnt.get('error', 0) if r['verdict'] == 'SUCCESS' else 0      # old ones, by the verdict: they never lock the next step
    if left:
        r['ignored_old_errors'] = {'count': left, 'items': [i for i in r['items'] if i.get('level') == 'error'][:10]}
        r['items'] = [i for i in r['items'] if i.get('level') != 'error']
        cnt['error'] = 0
    before = {fingerprint(i) for i in (r.pop('before', None) or {}).get('items') or []}
    last = set((c.STATE.get('build') or {}).get('fingerprints') or ()) if (c.STATE.get('build') or {}).get('solution') == c.STATE.get('solution') else None
    r['success'] = r['verdict'] == 'SUCCESS'
    c.STATE['build'] = {'time': started, 'errors': cnt.get('error', 0), 'warnings': cnt.get('warning', 0), 'verdict': r['verdict'],
                        'failed_projects': r.get('failed_projects'), 'solution': c.STATE.get('solution')}
    r['seconds'] = round(time.time() - started, 1)
    for it in r.get('items') or []:
        # In the list before this build and not reported again by it. An item the output of this build names is never old.
        it['seen_before_build'] = fingerprint(it) in before and not _reported(it, r.get('output'))
        if last is not None:
            it['same_as_last_build'] = fingerprint(it) in last
    c.STATE['build']['fingerprints'] = sorted({fingerprint(i) for i in r.get('items') or []})
    local_files(r.get('items'))
    r['output'] = (r.get('output') or '')[-1500:]
    if r['verdict'] != 'SUCCESS':
        off = _task_problems()
        if off:
            r['task_differs'] = off
            r['next'] = 'PLC 任务和系统任务不一致：plc_task_file(project, task, cycle_ms, priority) 会把三处改成一致，再编译'
        if r['verdict'] == 'FAILED' and not (r.get('counts') or {}).get('error'):
            r['diagnosis'] = 'XAE 报告失败，但错误列表和输出中都没有错误文字：用 xae_output 看全部输出窗格'
        if any(re.search(r'无效的表达式配置|[Ii]nvalid expression', str(i.get('text'))) for i in r.get('items') or []):
            r['next'] = '画面里的说明文字写进了对话框标题，被当成表达式：plc_autofix(project, engine="offline") 几秒把全部画面的说明移到 tooltip，再编译一次'
    from tools import repair
    repair.remember_build(c.STATE.get('solution'), r['verdict'], r.get('items'))
    return r


def local_files(items):
    """Workspace paths instead of absolute ones, so that the next tool can take them."""
    for it in items or []:
        if it.get('file'):
            try:
                it['file'] = fs.rel_of(it['file'])
            except c.ToolError:
                pass


def BRIDGE_IS_REAL():
    from lib import xae_bridge
    return xae_bridge.COMMAND is None


def need_clean_build(solution_prefix=None):
    """The last build of the current sources must be a proven success."""
    b = _build_info()
    if not b or (solution_prefix and not (b.get('solution') or '').startswith(solution_prefix)) or \
            (not solution_prefix and b.get('solution') != c.STATE.get('solution')):
        raise c.ToolError('BUILD_REQUIRED', '当前解决方案还没有编译', '先 xae_build，0 错误后再继续')
    if b['errors'] or b.get('failed_projects') or b.get('verdict') == 'FAILED':
        raise c.ToolError('BUILD_FAILED', f'上次编译有 {b["errors"]} 个错误', '修正后重新 xae_build')
    if b['stale']:
        raise c.ToolError('BUILD_REQUIRED', '编译之后工作区又被修改过', 'xae_open 重新加载 → xae_build')
    if b.get('verdict') != 'SUCCESS':
        raise c.ToolError('BUILD_UNPROVEN', f'上次编译结果是 {b.get("verdict")}，不能当作成功', '查看 xae_build 的 verdict_reason；必要时 clean=true 重编')


def prestart():
    """Called once at service start. True opens XAE when none is open; "reuse" only connects to one that is already open."""
    only_reuse = c.settings()['xae'].get('prestart') == 'reuse'
    try:
        st = ensure_started(ask=False, explicit=True, attach_only=only_reuse)
        c.log('XAE 预启动完成' + ('（复用已打开的实例）' if st.get('reused') else ''))
    except c.ToolError as e:
        if only_reuse and e.code == 'XAE_NOT_RUNNING':
            c.log('没有已打开的 XAE；第一次用到 XAE 的工具会打开一个')
        else:
            c.log(f'XAE 预启动失败：{e.code} {e.error}')


# ------------------------------------------------------------------ L2
@c.tool('xae_start', '确保 XAE 自动化可用：优先复用离线机上已打开的 XAE（不会接管正在编辑其它工程的 XAE），没有才新建（新建时按设置弹窗确认）。重复调用不会重复打开。',
        params={'visible': c.B('新建时窗口是否可见，默认见 settings'),
                'attach': c.B('只复用已打开的 XAE，不新建，默认 false'),
                'pid': c.I('有多个 XAE 时指定要用哪一个（PID 见 xae_status 或错误中的 candidates）', 1),
                'new': c.B('用户明确要求另开一个时才用 true，默认 false')},
        group='automation', readonly=False)
def start(visible=None, attach=False, pid=None, new=False):
    return ensure_started(visible, ask=True, attach_only=attach, explicit=True, pid=pid, new=new)


@c.tool('xae_status', 'XAE 状态（不会启动 XAE，XAE 卡住时也能返回）：分层状态、正在控制的窗口和工程、所有 TcXaeShell 进程、上次编译、是否有操作卡住。排查 XAE 问题用它，不要用其它服务执行命令。',
        group='automation')
def status():
    """Never waits for XAE: the window is looked at from outside first, and the question to XAE has STATUS_S seconds. What was known before is given with its age."""
    st = {'started': False}
    w = BRIDGE.info()
    snap = winobs.observe(managed_pids())
    rec = _record()
    seen = c.STATE.get('status_seen')
    front = next((x for x in snap or [] if rec and x['pid'] == rec['pid']), None)
    held = 'XAE 有对话框在等人处理' if front and front['dialogs'] else 'XAE 窗口没有响应（正在忙或卡住）' if front and front['responsive'] is False else None
    if w['alive'] and not w.get('pending') and not w.get('running') and not held:
        try:
            st = BRIDGE.call('status', {'detail': True, 'budget': int(STATUS_S * 500)}, timeout=STATUS_S, queue=0.5)
            if st.pop('incomplete', None):
                held = 'XAE 没有及时应答（正在加载或编译）'
            else:
                c.STATE['status_seen'] = {'at': time.time(), 'pid': st.get('pid'), **{k: st[k] for k in ('solution_open', 'solution', 'project_loaded', 'plcs', 'target') if k in st}}
        except c.ToolError as e:
            st = {'started': None, 'status_error': e.code}
            held = 'XAE 没有及时应答' if e.code in ('TIMEOUT', 'XAE_BUSY') else None
    if held:
        st.update(started=None, not_answering=held, next='不用反复调用：有对话框就用 xae_dialog 看内容，正在加载或编译就等它完成')
        if seen and (not front or seen['pid'] == front['pid']):
            st['last_known'] = dict({k: v for k, v in seen.items() if k != 'at'}, seconds_ago=int(time.time() - seen['at']))
    pid = st.get('pid') or (rec['pid'] if rec else None)
    win = next((x for x in snap or [] if x['pid'] == pid), None)
    busy = held or w.get('running') or w.get('pending')
    yes = lambda v: 'unknown' if v is None else ('ok' if v else 'no')
    st['layers'] = {                         # independent facts: one being fine says nothing about the next
        'mcp_connected': 'ok', 'worker': yes(w['alive']),
        'xae_process': yes(None if snap is None or pid is None else bool(win)) if pid or snap is None else 'no',
        'window': win['state'] if win else ('unknown' if snap is None else 'no_window'),
        'dte_answers': 'busy' if busy else yes(st.get('started')),
        'solution_loaded': 'unknown' if busy else yes(bool(st.get('solution_open'))),
        'plc_reachable': 'unknown' if busy else yes(bool(st.get('plcs')))}
    if win:
        st['window'] = {k: win[k] for k in ('pid', 'state', 'title', 'visible', 'minimized', 'responsive', 'on_screen', 'dialogs')}
        if win['state'] == 'minimized':
            st['window']['hint'] = '窗口被最小化（用户操作），没有自动恢复；用户要求显示时调用 xae_show'
        if win['dialogs']:
            st['window']['hint'] = 'XAE 有对话框：用 xae_dialog 读取内容；需要选择的由用户在离线机处理'
    if st['layers']['xae_process'] == 'no' and st.get('started'):
        st.update(started=False, solution_open=False, plcs=[], xae_died=True, next='XAE 已退出：xae_start 会新开一个')
        st['layers'].update(dte_answers='no', solution_loaded='no', plc_reachable='no')
        BRIDGE.kill()
        _lost(rec or {'pid': pid})
    st['worker'] = w
    if BRIDGE.used_by():
        st['used_by'] = BRIDGE.used_by()
    if sessions.current():
        st['my_project'] = sessions.current()['solution']
    st['service'] = instance.NUMBER
    st['xae_processes'] = snap
    st['last_build'] = _build_info()
    st['workspace_changed_after_build'] = bool(st['last_build'] and st['last_build']['stale'])
    st['workspace_changed_after_open'] = c.STATE.get('opened_at', 0) < c.changed_at() if c.STATE.get('solution') else None
    return st


@c.tool('xae_show', '显示或恢复 XAE 窗口（从隐藏或最小化恢复，不抢占键盘焦点）。只在用户要求“显示/恢复 XAE 窗口”时使用。', group='automation', readonly=False)
def show():
    rec = _record()
    if not rec or winobs.same_process(rec['pid'], rec.get('created')) is False:
        raise c.ToolError('XAE_NOT_RUNNING', '本服务没有正在使用的 XAE', '用 xae_start 复用或启动')
    r = winobs.show(rec['pid'])
    if r['window'] == 'process_exited' and winobs.snapshot() is None:
        return dict(BRIDGE.call('show', timeout=T_SHORT), verified=None)
    return dict(r, pid=rec['pid'], verified=r['shown'])


@c.tool('xae_open', '在 XAE 中打开工作区里的 .sln。已经打开且文件没改过时直接返回，不会重复加载；force=true 强制重新加载。',
        ('solution',), params={'solution': c.S('workspace/ 下的 .sln'), 'force': c.B('强制重新加载，默认 false')},
        group='automation', readonly=False)
def open_solution(solution, force=False):
    path, rel = _abs(solution, {'.sln'})
    if not force and (c.STATE.get('load_failed') or {}).get('code') == 'XAE_CRASHED':
        _failed_before(rel)                 # not even a new XAE is started for it
    ensure_started(want=path, explicit=True)
    return ensure_open(solution, force)


@c.tool('xae_build', '编译当前解决方案（含 PLC），返回错误/警告列表。工作区文件在打开后被修改过时会先自动重新加载。部署前必须 0 错误。',
        params={'solution': c.S('要编译的 workspace/ 下的 .sln，还没打开时先打开；默认本会话的工程'), 'clean': c.B('先清理再编译，默认 false'), 'clean_only': c.B('只清理生成的文件，不编译，默认 false'), 'max_items': c.I('最多返回条目，默认 100', 1, 500),
                'plc': c.S('只编译这个 PLC 工程（名称），多个 PLC 时省时间；默认编译整个方案', 63), 'force': c.B('没有修改过也重新编译，默认 false。要全部重编用 clean=true')},
        group='automation', readonly=False)
def build(clean=False, max_items=100, clean_only=False, plc=None, force=False, solution=None):
    if solution:
        path, rel = _abs(solution, {'.sln'})
        if c.STATE.get('solution') != rel:
            ensure_started(want=path, explicit=True)
            ensure_open(rel)
    if clean_only:
        BRIDGE.call('clean', timeout=T_BUILD)
        c.STATE['build'] = None
        return {'cleaned': True, 'built': False, 'next': 'xae_build 重新编译；清理之后上次编译结果作废'}
    b = _build_info()
    only = None
    if plc:
        only = _plc_file(plc)
    if b and not clean and not force and not only and not b['stale'] and b.get('solution') == c.STATE.get('solution') and \
            b.get('verdict') == 'FAILED' and c.STATE.get('opened_at', 0) >= c.changed_at():
        raise c.ToolError('NO_CHANGES', f'上次编译有 {b["errors"]} 个错误，之后没有任何修改，再编译结果相同',
                          '先修改代码（plc_change / plc_update_code）再编译；确实要重编时用 clean=true')
    mode, wide, op = 'none', [], {}
    if c.STATE.get('solution'):
        from tools import visu
        wide = visu.unicode_for(c.STATE['solution'])
    if c.STATE.get('solution') and c.STATE.get('opened_at', 0) < c.changed_at():
        op = ensure_open(c.STATE['solution'])
        mode = op['load_mode']
    r = do_build(clean or bool(wide), max_items, only)
    if wide:
        r['unicode_enabled'] = wide
        r['unicode_note'] = '画面有中文，已启用 Unicode 并清理重编。要重新激活并下载后中文才正常；只做在线修改不会生效'
    if only and r.get('built_whole_solution'):
        only = None
        r['note'] = '这台 XAE 不能单独编译一个 PLC，已改为编译整个方案'
    if only:
        r['only'] = only
        c.STATE['build'] = None          # one PLC of the solution proves nothing about the others
    r['reloaded_before_build'] = mode in ('open', 'reload')
    r['load_mode'] = mode
    if op.get('saved_in_xae_first'):
        r['saved_in_xae_first'] = op['saved_in_xae_first']
    return r


def plc_projects(sln):
    d = fs.resolve(sln)[1].parent
    return sorted(fs.rel_of(p) for p in d.rglob('*.plcproj') if not fs.linked(p) and not any(x.startswith(('_', '.')) for x in p.relative_to(d).parts))


def _plc_file(name):
    """The .plcproj of one PLC of the open solution."""
    if not c.STATE.get('solution'):
        raise c.ToolError('NO_SOLUTION', '还没有打开方案', '先 xae_open')
    d = fs.resolve(c.STATE['solution'])[1].parent
    rows = {p.stem: p for p in d.rglob('*.plcproj') if not fs.linked(p) and not any(x.startswith(('_', '.')) for x in p.relative_to(d).parts)}
    hit = [p for k, p in rows.items() if k.lower() == name.lower()]
    if len(hit) != 1:
        raise c.ToolError('OBJECT_NOT_FOUND', '没有这个 PLC 工程：' + name, '', candidates=sorted(rows))
    return fs.rel_of(hit[0])


# ------------------------------------------------------------------ dialogs
def _open_dialogs():
    """Short form for error answers."""
    rec = _record()
    rows = winobs.dialogs(rec['pid']) if rec and rec.get('pid') else None
    return [{'title': d['title'], 'text': d['text'], 'buttons': [b['text'] for b in d['buttons']], **({} if d.get('blocks', True) else {'blocks': False})} for d in rows or []]


xae_bridge.DIALOGS = _open_dialogs
ANSWERED = []            # reload questions answered since the last ensure_open


def _watch(op):
    """XAE asks "changed outside, load again?" after this service changed project files. The files are the ones to keep and nothing
    is lost, so the question is answered with yes, in the user's XAE too. Every other question stays with the user."""
    if not c.settings()['xae'].get('auto_reload', True) or not (c.STATE.get('solution') or op == 'open') or not (op == 'open' or c.DIRTY):
        return False
    rec = _record()
    if not rec or not rec.get('pid'):
        return False
    done = False
    for d in winobs.dialogs(rec['pid']) or []:
        b = winobs.reload_button(d)
        if b and winobs.press(d, b)['closed']:
            ANSWERED.append({'title': d['title'], 'text': d['text'][:3], 'pressed': b['text']})
            diag.event('reload_answered', title=d['title'], button=b['text'])
            c.log(f'文件在外部修改后的重新加载询问：已选 {b["text"]}')
            done = True
    return done


xae_bridge.WATCH = _watch


def _gone():
    """True when the process of the XAE in use no longer exists. Not known counts as alive."""
    rec = _record()
    if not rec or not _is_dead(rec):
        return False
    _lost(rec)
    return True


xae_bridge.GONE = _gone
_RPC = re.compile(r'(?i)0x800706B[AE]|0x80010108|RPC server is unavailable|remote procedure call failed|RPC 服务器不可用|远程过程调用失败|对象已与其客户端断开连接|disconnected from its clients')


def _died(op, e, args):
    """An error of a worker call. When XAE has crashed, whatever the call reported is only a consequence: say so, with the record
    that Windows made of the crash. Returns True when the connection is of no use any more."""
    last = LAST.get('rec')
    if e.code in ('XAE_CLOSED', 'XAE_NOT_STARTED'):     # nothing was running: closed by the user, unless Windows says otherwise
        if last and LAST.get('told') == (last.get('pid'), last.get('created')):
            return False                    # this crash has been reported already
        found = crash.find(last['pid'], created=last.get('created')) or _abnormal(last) if last and last.get('pid') else None
        if not found:
            return False
    elif e.code == 'XAE_DIED' or e.code in ('XAE_FAILED', 'PROJECT_LOAD_FAILED') and (_RPC.search(e.error or '') or _gone()):
        found = (_abnormal(last) or crash.wait(last['pid'], last.get('created'))) if last and last.get('pid') else None
        if found and not found.get('module'):       # the record of Windows says more than the exit code
            found = crash.find(last['pid'], created=last.get('created')) or found
    else:
        return False
    if e.code != 'XAE_DIED':
        e.extra['reported_as'] = {'code': e.code, 'error': e.error}
    e.code = 'XAE_DIED'
    e.error = f'XAE 在执行 {op} 时崩溃' + (f'：{found["signature"]}' if found else '或退出，Windows 事件日志里没有找到崩溃记录')
    e.hint = '磁盘上的工程文件不受影响，XAE 里没有保存的内容已丢失。xae_open 会自动重开 XAE；连续两次就停止重试，看 xae_crash_log'
    if found:
        e.extra['crash'] = {k: found[k] for k in ('time', 'module', 'module_version', 'module_built', 'code', 'offset', 'signature') if found.get(k)}
    LAST['told'] = (last.get('pid'), last.get('created')) if last else None
    c.STATE['xae_crashed'] = found          # not the one of an earlier XAE
    if not found and _closed_by_person(last):
        e.error, e.hint = f'XAE 在执行 {op} 时被关闭了（正常退出，不是崩溃），没有自动重开', '问用户是不是有意关的；同意重开时用 xae_start，再 xae_open'
        _forget()
        c.STATE.update(build=None, solution=None, opened_at=0, xae_closed=True, xae_crashed=None)
        diag.event('xae_closed_by_user', op_name=op)
        return True
    crash.note(op, found, (args or {}).get('plain'), c.STATE.get('solution'))
    _forget()
    c.STATE.update(build=None, solution=None, opened_at=0, xae_closed=False, xae_crashed=found or {'signature': None})
    diag.event('xae_died', op_name=op, crash=found['signature'] if found else None)
    c.log(f'XAE 崩溃：{op}，{found["signature"] if found else "没有崩溃记录"}')
    return True


xae_bridge.DIED = _died


@c.tool('xae_dialog', '读取 XAE 当前弹出的对话框：标题、文字、按钮（XAE 卡住时也能用，不抢焦点）。press 按下一个按钮，只允许：对话框唯一的“确定/关闭”，或“取消”；'
        '并且只在本服务启动的 XAE 中。例外：“文件已在外部修改，是否重新加载”的“是”在用户打开的 XAE 中也可以按，平时会自动按下（settings 的 xae.auto_reload）。新建对象的向导（C++、驱动等）里可以按 上一步/下一步/完成/取消，用 text 先填输入框；内容读不出来的向导用 action="close" 关掉。其它是/否、保存、激活、下载、重启、授权、安全等选择一律由用户在离线机决定。',
        params={'action': c.S('read（默认）、press，或 close：关掉向导，等于点右上角的 ×，向导不会创建任何东西', enum=('read', 'press', 'close')), 'button': c.S('press：按钮文字，如 确定、取消', 60),
                'text': c.A(c.S('输入框内容', 200, min_len=0), 'press：按之前先按顺序填进向导的输入框，null 或不给表示不改', 10),
                'title': c.S('press：有多个对话框时指定标题', 200), 'pid': c.I('XAE 进程号，默认本服务正在使用的那个', 1)},
        group='automation', readonly=False)
def dialog(action='read', button=None, title=None, pid=None, text=None):
    rec = _record()
    if winobs.snapshot() is None:
        raise c.ToolError('UNSUPPORTED', '这里无法观察窗口', '只能在运行 XAE 的 Windows 桌面上使用')
    pid = pid or (rec['pid'] if rec else None)
    if not pid:
        raise c.ToolError('XAE_NOT_RUNNING', '本服务没有正在使用的 XAE', '用 xae_status 查看进程，再给出 pid')
    if not winobs.find(pid):
        raise c.ToolError('XAE_NOT_RUNNING', f'没有 PID 为 {pid} 的 XAE')
    rows = winobs.dialogs(pid)
    own = bool(rec and rec['pid'] == pid and rec.get('owned') and winobs.same_process(pid, rec.get('created')) is not False)

    def shown(d):
        out = {k: d[k] for k in ('title', 'text', 'readable')}
        yes = winobs.reload_button(d) if c.STATE.get('solution') else None
        out['buttons'] = [{'text': b['text'], **({'press_allowed': True, 'reason': '只是重新加载磁盘上的工作区文件'} if yes is b else {'press_allowed': own and not b['not_allowed'],
                           **({'reason': b['not_allowed'] or '不是本服务启动的 XAE'} if not own or b['not_allowed'] else {})})} for b in d['buttons']]
        if winobs.wizard(d):
            out['wizard'] = True
            out['inputs'] = [x['text'] for x in d.get('inputs') or []]
        if not d['readable']:
            out['note'] = '这个窗口的内容不能从外部读取，请用户到离线机查看' + ('；不需要它时 xae_dialog(action="close")' if winobs.wizard(d) and own else '')
        return out
    if action == 'read':
        return {'pid': pid, 'started_by_service': own, 'dialogs': [shown(d) for d in rows]}
    if action == 'close' or text:
        one = [d for d in rows if (not title or d['title'] == title) and winobs.wizard(d)]
        if not own:
            raise c.ToolError('NOT_ALLOWED', '这个 XAE 是用户打开的，本服务不动其中的窗口', '请用户在离线机处理', dialogs=[shown(d) for d in rows])
        if len(one) != 1:
            raise c.ToolError('AMBIGUOUS' if one else 'NOT_ALLOWED', '有多个向导，用 title 指定' if one else '现在没有打开的向导；close 和 text 只用于新建对象的向导', '用 action="read" 查看', dialogs=[shown(d) for d in rows])
        if action == 'close':
            r = winobs.close(one[0])
            if not r['closed']:
                raise c.ToolError('NOT_APPLIED', '向导没有关闭', '请用户在离线机处理', dialogs=[shown(one[0])])
            return {'pid': pid, 'closed': True, 'dialog': one[0]['title'], 'remaining': [shown(x) for x in winobs.dialogs(pid) or []]}
        if len(text) > len(one[0].get('inputs') or []):
            raise c.ToolError('INVALID_ARGS', f'向导只有 {len(one[0].get("inputs") or [])} 个输入框')
    if not button:
        raise c.ToolError('INVALID_ARGS', 'press 需要 button')
    reload = [(d, b) for d in rows if c.STATE.get('solution') and (not title or d['title'] == title) for b in [winobs.reload_button(d)] if b and winobs.label(b['text']) == winobs.label(button)]
    if not own and not reload:
        raise c.ToolError('NOT_ALLOWED', '这个 XAE 是用户打开的，本服务不按其中的按钮', '请用户在离线机处理对话框', dialogs=[shown(d) for d in rows])
    hits = [(d, b) for d in rows if not title or d['title'] == title for b in d['buttons'] if winobs.label(b['text']) == winobs.label(button)]
    if len(hits) != 1:
        raise c.ToolError('AMBIGUOUS' if hits else 'OBJECT_NOT_FOUND', f'找到 {len(hits)} 个“{button}”按钮', '用 action="read" 查看；多个对话框时给出 title', dialogs=[shown(d) for d in rows])
    d, b = hits[0]
    if b['not_allowed'] and not any(b is x for _, x in reload):
        raise c.ToolError('NOT_ALLOWED', f'没有按“{b["text"]}”：{b["not_allowed"]}', '请用户在离线机处理这个对话框', dialogs=[shown(d)])
    if text:
        winobs.fill(d, text)
    r = winobs.press(d, b)
    if winobs.wizard(d) and r['sent'] and not r['closed']:             # Next: the same window shows its next page
        return {'pid': pid, 'pressed': b['text'], 'dialog': d['title'], 'closed': False, 'now': [shown(x) for x in winobs.dialogs(pid) or []]}
    c.log(f'对话框“{d["title"]}”按下 {b["text"]}，{"已关闭" if r["closed"] else "没有关闭"}')
    if not r['closed']:
        raise c.ToolError('NOT_APPLIED', '已发送按键，但对话框没有关闭' if r['sent'] else 'Windows 不允许向这个窗口发送消息（XAE 可能以管理员身份运行）', '请用户在离线机处理', dialogs=[shown(d)])
    return {'pid': pid, 'pressed': b['text'], 'dialog': d['title'], 'text': d['text'], 'closed': True, 'remaining': [shown(x) for x in winobs.dialogs(pid) or []]}


@c.tool('xae_errors', '读取 XAE 错误列表。先列错误，再列警告和消息，所以条目多时错误不会被截掉；level 只看一种，text 按文字过滤。同时返回系统管理器的最近消息。',
        params={'max_items': c.I('最多条目，默认 100', 1, 500), 'level': c.S('只看这一种', enum=('error', 'warning', 'message')), 'text': c.S('只看含有这段文字的条目（说明、文件名），不分大小写', 200)},
        group='automation')
def errors(max_items=100, level='', text=''):
    r = BRIDGE.call('errors', {'max': max_items, 'level': level, 'text': text}, timeout=T_SHORT)
    if r.get('list_readable') is False:
        r['note'] = '没有读到错误列表（不表示没有错误）：' + (r.get('list_problem') or '')
    if level in ('', 'error') and not text:
        add_output_errors(r)
    r['output'] = (r.get('output') or '')[-1500:]
    local_files(r.get('items'))
    return r


@c.tool('xae_clear_errors', '清空 XAE 的错误列表（等于按错误列表里的“清除”）。激活或加载失败留下的旧错误不会自己消失；xae_build 编译前会自动清空，并且旧错误不影响编译结论，所以平时不用单独调用。'
        '只清显示，不改工程，也不解决错误的原因；返回被清掉的错误。', group='automation', readonly=False)
def clear_errors():
    r = BRIDGE.call('clear_errors', timeout=T_SHORT)
    out = {'cleared': r['cleared'], 'before': r['before'], 'left': r['left'], 'removed_errors': r.get('errors') or []}
    if not r['cleared']:
        out['note'] = '没有清空：' + (r.get('problem') or 'XAE 执行了命令，但列表没有变空') + '。不影响继续：xae_build 会把编译前就有的旧错误分开，不计入结论'
    local_files(out['removed_errors'])
    return out


@c.tool('xae_output', '读取 XAE 输出窗口的全部窗格（生成、TwinCAT 等）的文字。编译失败但错误列表看不出原因，或加载工程失败时用它。',
        params={'pane': c.S('只读这个窗格的名称，如 Build、生成', 80), 'filter': c.S('只要含有这段文字的行，不分大小写', 200), 'max_chars': c.I('每个窗格最多字符（取末尾），默认 6000', 200, 100000)}, group='automation')
def output(pane=None, filter=None, max_chars=6000):
    r = BRIDGE.call('output', timeout=T_SHORT)
    rows = [p for p in r['panes'] if not pane or p['name'].lower() == pane.lower() or p.get('build') and pane.lower() in ('build', '生成')]
    if pane and not rows:
        raise c.ToolError('OBJECT_NOT_FOUND', '没有这个窗格：' + pane, '', candidates=[p['name'] for p in r['panes']])
    for p in rows:
        t = p['text']
        if filter:
            t = '\n'.join(l for l in t.splitlines() if filter.lower() in l.lower())
        p['truncated'] = len(t) > max_chars
        p['text'] = t[-max_chars:]
        p['problems'] = output_items(p['text'], 50)
    # Panes that nobody has opened yet (source control, Git, debugging …) have no text document: XAE answers E_FAIL. That is not an error of the project.
    closed = [p['name'] for p in rows if p.get('problem') and not p['text']]
    rows = [p for p in rows if not (p.get('problem') and not p['text'])] if not pane else rows
    if pane and closed:
        return {'panes': rows, 'note': f'窗格“{closed[0]}”还没有打开过，XAE 不给出内容；在 XAE 的输出窗口里选一次它就能读'}
    return {'panes': rows, **({'not_opened_yet': closed} if closed else {}), **({} if rows or pane else {'note': '没有读到输出窗口：' + (r.get('problem') or '')})}


@c.tool('xae_tree', '浏览 TwinCAT 工程树（System Manager）。根节点：TIPC(PLC) TIID(IO 设备) TIRC(实时) TIRT(任务) TINC(NC) TIRR(路由)。PLC Instance 下的过程映像 XAE 要展开才填充，本工具会直接按路径查找，找到的标 child_source=lookup。',
        params={'path': c.S('树路径，如 TIPC 或 TIID^Device 1 (EtherCAT)，默认 TIPC', 240),
                'depth': c.I('展开层数 0-4，默认 1', 0, 4), 'max_nodes': c.I('最多节点，默认 300', 1, 1000),
                'refresh': c.B('先保存并重新加载方案再读：编译后看不到新变量时用，默认 false'),
                'paths': c.A(c.S('树路径', 400), '一次核对多个路径是否存在，不存在的给出最接近的路径；给出时不用 path、depth', 200)},
        group='automation')
def tree(path='TIPC', depth=1, max_nodes=300, paths=None, refresh=False):
    if refresh:
        if not c.STATE.get('solution'):
            raise c.ToolError('NO_SOLUTION', '还没有打开方案', '先 xae_open')
        save()
        ensure_open(c.STATE['solution'], force=True)
    if paths:
        from tools import mapping
        rows, wrong = [], 0
        there = mapping.exists(paths)                # one request for all
        for p in dict.fromkeys(paths):
            if there[p]:
                rows.append({'path': p, 'found': True})
                continue
            wrong += 1
            near = mapping.suggest(p) if wrong <= 20 else None        # looking for near paths takes several reads each
            rows.append({'path': p, 'found': False, **({'exists_up_to': near['exists_up_to'], 'did_you_mean': near['did_you_mean'][:5]} if near else {})})
        return {'paths': rows, 'found': sum(r['found'] for r in rows), 'not_found': [r['path'] for r in rows if not r['found']]}
    return BRIDGE.call('tree', {'path': path, 'depth': depth, 'max': max_nodes}, timeout=T_SHORT)


@c.tool('xae_item_xml', '导出工程树节点的 XML 描述（只读，用于查看 IO/任务/PLC 设置细节）。',
        ('path',), params={'path': c.S('树路径，如 TIRT^PlcTask', 240), 'max_chars': c.I('最多字符，默认 60000', 1000, 200000)},
        group='automation')
def item_xml(path, max_chars=60000):
    return BRIDGE.call('xml', {'path': path, 'max': max_chars}, timeout=T_SHORT)


@c.tool('xae_save', '保存 XAE 中当前解决方案的全部修改（只会写工作区）。', group='automation', readonly=False)
def save():
    r = BRIDGE.call('save', timeout=T_SHORT)
    sln = _open_folder()[1]
    in_step(sln)
    bad = loadcheck.foreign(sln) if sln else []
    if bad:
        r['not_utf8'] = bad
        r['note'] = 'XAE 把这些文件存成了 GBK。不影响继续用：读取时自动识别，下次由本服务打开或关闭工程时转回 UTF-8'
    return r


@c.tool('xae_close', '关闭 XAE 中的当前解决方案（XAE 窗口保留）。', params={'save': c.B('true 保存后关闭；false（默认）不保存就关闭，XAE 里没保存的内容另存到 workspace/_trash，不会丢')},
        group='automation', readonly=False)
def close(save=False):
    sln = _open_folder()[1] if BRIDGE.alive() and _status().get('solution_open') else None
    un = [] if save or not sln else _unsaved()
    was = {}
    if un:
        folder = _open_folder()[0]
        outside = [x for x in un if not _norm(x).startswith(folder + os.sep)]
        if outside:
            _refuse_unsaved(outside, 'XAE 中有未保存的文件，而且不在工作区的工程里')
        was = {x: Path(x).read_bytes() for x in un}
        left = BRIDGE.call('save_docs', {'files': un}, timeout=T_SHORT).get('unsaved')
        if left:
            _refuse_unsaved([str(x) for x in left], 'XAE 没有交出这些文件里没保存的内容，没有关闭')
    try:
        r = BRIDGE.call('close', {'save': bool(save)}, timeout=T_SHORT)
    finally:
        kept = _put_back(sln, was)
    c.STATE.update(build=None, solution=None, opened_at=0)
    if sln:
        fixed = loadcheck.repair(sln)
        if fixed:
            r['encoding_repaired'] = fixed
    if kept:
        r['unsaved_kept_in'] = kept
    return r


def _put_back(sln, was):
    """Closing without saving: the files get their old content again; what XAE had in them goes to the trash folder."""
    kept = []
    if not was:
        return kept
    root = fs.AREAS['workspace']
    to = root / '_trash' / (time.strftime('%Y%m%d_%H%M%S') + '_unsaved')
    for x, old in was.items():
        p = Path(x)
        new = p.read_bytes()
        if new == old:
            continue
        q = to.joinpath(*fs.split(fs.rel_of(p))[1])
        q.parent.mkdir(parents=True, exist_ok=True)
        q.write_bytes(new)
        tmp = p.with_name('.tcmcp-' + p.name)
        tmp.write_bytes(old)
        os.replace(tmp, p)
        kept.append('workspace/' + q.relative_to(root).as_posix())
    return kept


@c.tool('xae_quit', '断开和 XAE 的连接，不关闭 XAE 窗口（要关窗口请用户自己关）；下次 xae_start 会直接复用。只有用户明确要求关闭 XAE、且离线机 settings 允许（xae.allow_close）时，close_xae=true 才会关闭由本服务打开的 XAE。',
        params={'close_xae': c.B('同时关闭 XAE，默认 false')}, group='automation', readonly=False)
def quit(close_xae=False):
    allowed = bool(close_xae and c.settings()['xae'].get('allow_close'))
    rec = _record()
    closed = BRIDGE.stop(quit_xae=allowed, owned=bool(rec and rec.get('owned')))
    if closed:
        _forget()
    c.STATE.update(build=None, solution=None, opened_at=0)
    out = {'disconnected': True, 'xae_closed': closed, **({} if closed else {'note': '只断开了连接，XAE 窗口还开着'})}
    if close_xae and not allowed:
        out['note'] = '离线机设置不允许远程关闭 XAE（xae.allow_close=false），XAE 保持打开'
    return out


def _local_netid():
    try:
        from tools import monitor
        return monitor.client().local_netid()
    except c.ToolError:
        return None


def _resolve_target(netid):
    allowed = c.settings()['control']['allowed_targets']
    local = _local_netid()
    if netid.lower() == 'local':
        if not local:
            raise c.ToolError('ADS_UNAVAILABLE', '无法读取本机 AMS NetId', '确认 TwinCAT 已安装、TcAdsDll 可用（twincat_environment）')
        return local
    if netid in allowed or ('local' in allowed and offline.is_local(netid, local)):
        return netid
    raise c.ToolError('TARGET_NOT_ALLOWED', f'目标 {netid} 不在允许列表中',
                      'settings.json 的 control.allowed_targets 默认只允许本机（local）')


@c.tool('xae_set_target', '设置工程的目标系统 NetId。netid="local" 表示本机运行时；其它 NetId 需在 settings.json 的 control.allowed_targets 中。',
        ('netid',), params={'netid': c.S('local 或 AMS NetId（如 5.1.2.3.1.1）', 40, pattern=r'(?i)local|\d{1,3}(\.\d{1,3}){5}')},
        group='automation', readonly=False)
def set_target(netid):
    target = _resolve_target(netid)
    return BRIDGE.call('target_set', {'netid': target}, timeout=T_SHORT)


# ------------------------------------------------------------------ L4
def _gate(own=None):
    st = BRIDGE.call('status', timeout=T_SHORT) if BRIDGE.alive() else {}
    if not st.get('solution_open'):
        raise c.ToolError('NO_SOLUTION', '没有打开的解决方案', '先 xae_open')
    target = st.get('target') or ''
    allowed = c.settings()['control']['allowed_targets']
    local = _local_netid()
    ok = target in allowed or ('local' in allowed and offline.is_local(target, local))
    if not ok:
        raise c.ToolError('TARGET_NOT_ALLOWED', f'工程目标 {target or "未知"} 不是允许的目标（本机 {local or "未知"}）',
                          '用 xae_set_target(netid="local") 改为本机，或在 settings.json 的 control.allowed_targets 中添加')
    offline.only_local(target, local)
    if c.settings()['control']['require_clean_build'] and not own:
        need_clean_build()
    return st


@contextlib.contextmanager
def open_project(pid=None):
    """What the run commands act on: the project that is open in XAE now, like the buttons of XAE.

    Yields None for a workspace project (the usual way, with its build), or the path of the person's own project outside the
    workspace. That one is borrowed for a single command: nothing else of this service can reach it, and XAE is let go afterwards.
    """
    if c.STATE.get('solution') and pid is None:
        yield None
        return
    row = open_row(pid)
    if _in_workspace(row['solution']):
        ensure_started(ask=False, explicit=True, pid=row['pid'])
        ensure_open(fs.rel_of(row['solution']))
        yield None
        return
    BRIDGE.take()
    old = _record()
    with _start_lock:
        if BRIDGE.alive():
            BRIDGE.stop()                   # the XAE used so far stays open
        c.STATE.update(build=None, solution=None, opened_at=0)
        BRIDGE.only = threading.get_ident()
    try:
        BRIDGE.call('start', {'progids': c.settings()['xae']['progids'], 'mode': 'attach', 'pid': row['pid'], 'owned': False}, timeout=T_OPEN)
        _remember(row['pid'], False)
        diag.event('open_project_borrowed', pid=row['pid'])
        yield row['solution']
    finally:
        BRIDGE.stop()
        BRIDGE.only = None
        if old:
            _write_record(old)
        else:
            _record_file().unlink(missing_ok=True)


def open_row(pid=None):
    """The one XAE that has a project open."""
    with _start_lock:
        found = _instances()
    rows = [i for i in found if i.get('readable') and i.get('solution') and (pid is None or i['pid'] == pid)]
    if not rows:
        hidden = [_brief(i) for i in found if not i.get('readable')]
        raise c.ToolError('NO_SOLUTION', 'XAE 里没有打开的工程' if not hidden else 'XAE 在运行，但读不到它打开的工程',
                          '先在 XAE 里打开工程，或用 xae_open 打开工作区里的工程' if not hidden else 'XAE 以管理员身份运行而服务不是时读不到：两个用同样的方式启动；XAE 停在对话框上时先处理对话框',
                          **({'candidates': hidden} if hidden else {}))
    if len(rows) > 1:
        raise c.ToolError('XAE_AMBIGUOUS', f'有 {len(rows)} 个 XAE 打开着工程，不知道要用哪一个', '把路径给用户选，再带上 pid=…', candidates=[_brief(i) for i in rows])
    return rows[0]


def build_if_needed():
    """A run command needs a build without errors of the present sources: make it, instead of sending the caller back for it."""
    b = _build_info()
    if b and not b['stale'] and b.get('solution') == c.STATE.get('solution') and c.STATE.get('opened_at', 0) >= c.changed_at():
        return None
    ensure_open(c.STATE['solution'])
    r = do_build(max_items=30)
    if not r['success']:
        raise c.ToolError('BUILD_FAILED', f'编译结果 {r["verdict"]}（{r["verdict_reason"]}），没有激活，也没有下载', '先修正错误', build=r)
    return r


PID = c.I('有几个 XAE 都打开着工程时，指定用哪一个（PID 见 candidates 或 xae_status）', 1)
def attached(rel, pid):
    """XAE has this project of the person open. It is used as it is: not loaded again."""
    ensure_started(ask=False, explicit=True, pid=pid)
    st = BRIDGE.call('status', timeout=T_SHORT)
    if st.get('solution_open') and st.get('project_loaded') is not False and _norm(st.get('solution')) == _norm(str(fs.resolve(rel)[1])):
        c.STATE.update(solution=rel, opened_at=time.time(), build=None)
        _loaded_at(rel)
        loadcheck.loaded(rel)
        return True
    return False


OWN = '\n这是您在 XAE 里打开的工程本身，不是副本；程序内容不改。'
REAL = '\n接着真实电机时，先确认断使能后关节不会掉落，周围没有人。'


def _plc_state():
    try:
        from tools import monitor
        return monitor.status(851)
    except c.ToolError as e:
        return {'unavailable': e.error}


def bring_up(plcs, boot, run, only=None, own=None):
    """Activate, restart, wait for Run, get the PLC running and prove it. One confirmation has been given before."""
    from tools import bringup as bu
    cl, problem = bu.ads_ready()
    ports = bu.plc_ports(own or (c.STATE.get('solution') and str(fs.resolve(c.STATE['solution'])[1])) or None, [p['name'] for p in plcs])
    paths = {p['name']: p.get('project_path') for p in plcs}
    steps = bu.Steps()
    was = bu.before(cl) if cl else None
    ask = xae_bridge.question(blocking=True)
    if ask:                                  # a question from before: the activation would only wait behind it
        raise c.ToolError('XAE_DIALOG', f'XAE 上已经开着对话框“{ask["title"]}”，没有开始激活：' + ' '.join(ask['text'])[:400], '请用户在离线机处理这个对话框，再激活', dialogs=[ask])
    try:
        act = BRIDGE.call('activate', {'boot': bool(boot), 'autostart': bool(run), **({'strict': True} if own else {})}, timeout=T_DEPLOY)
    except c.ToolError as e:
        text = bu.messages() if e.code not in ('TIMEOUT', 'XAE_DIALOG') else ''
        why = bu.cause_of(e.error + '\n' + text)
        if why:
            raise c.ToolError(e.code, e.error, why['next'], cause=why, **{**e.extra, **({'messages': text[:1500]} if text else {})})
        if e.code == 'TIMEOUT':
            raise c.ToolError('TIMEOUT', e.error, 'XAE 可能停在对话框上（许可证、是否重启）：请到离线机处理，再用 tc_run_state 看结果，不要马上重复激活')
        raise
    warn = act.get('warnings') or []
    steps.add('激活配置并重启 TwinCAT', '已发出' + (f'，{len(warn)} 条警告' if warn else ''))
    base = {'activated': bool(act.get('activated')), 'warnings': warn}
    if not cl:
        time.sleep(3 * SETTLE_S)
        on = BRIDGE.call('status', timeout=T_SHORT).get('twincat_started')
        return dict(base, **bu.answer('UNKNOWN', [], {True: 'RUN（XAE 报告）', False: '未运行（XAE 报告）'}.get(on, '未知'), steps), problem=problem.error)

    def login(name):
        if not paths.get(name):
            raise c.ToolError('OBJECT_NOT_FOUND', '找不到 PLC 工程节点（* Project）')
        try:
            BRIDGE.call('login', {'project_path': paths[name], 'start': True}, timeout=T_DEPLOY)
        finally:
            try:
                BRIDGE.call('logout', {'project_path': paths[name]}, timeout=T_SHORT)       # online, the project could not be edited or loaded again
            except c.ToolError:
                pass
    # Without a new boot project the target starts what was stored there before: download then, whatever runs already.
    return dict(base, **bu.settle(was, ports, steps, run, login, fresh=bool(run and ports and (not boot or warn)), wanted=[only] if only else None))


@c.tool('xae_activate', '【运行控制】和 XAE 的激活按钮一样：激活 XAE 里正打开的工程（工作区里的会自动编译；用户自己打开的工程也可以，不需要副本）→ 重启 TwinCAT 到 Run → 启动 PLC → 用任务周期计数证明程序在执行；没有运行起来时给出原因（许可证、实时时钟、程序异常等）和下一步。run_plc=false 只激活和重启。要求：已 0 错误编译、目标为本机；离线机弹窗确认一次。正在运行的 PLC 会停止。没有编译过用 plc_deploy。',
        params={'boot_project': c.B('同时生成引导项目，默认 true；run_plc=true 时设为自启动'), 'run_plc': c.B('激活后让 PLC 运行，默认 true'), 'pid': PID}, group='control', readonly=False, destructive=True)
def activate(boot_project=True, run_plc=True, pid=None):
    with open_project(pid) as own:
        if not own:
            build_if_needed()
        st = _gate(own)
        plcs = st.get('plcs') or []
        cards = _cards_ok(st)
        c.confirm('激活配置', f'将在目标 {st.get("target")} 上【激活配置并重启 TwinCAT】' + ('，然后【运行 PLC】。\n' if run_plc and plcs else '。\n') +
                  f'解决方案：{st.get("solution")}\nPLC：{", ".join(p.get("name", "") for p in plcs) or "无"}\n'
                  f'引导项目：{("生成并自启动" if run_plc else "生成，不自启动") if boot_project else "不生成"}\n'
                  + ''.join('注意：' + x + '\n' for x in cards) + '正在运行的 PLC 程序和轴会停止，IO 输出可能变化。' + REAL + (OWN if own else ''))
        return dict(bring_up(plcs, boot_project, run_plc, own=own), project=own or c.STATE['solution'], runtime=_plc_state())


def _cards_ok(st):
    from tools import ioscan
    return ioscan.before_activation(offline.is_local(st.get('target') or '', _local_netid()))


def _plc_path(plc):
    st = BRIDGE.call('status', timeout=T_SHORT)
    plcs = st.get('plcs') or []
    if not plcs:
        raise c.ToolError('NOT_A_PROJECT', '工程中没有 PLC')
    if plc:
        p = next((x for x in plcs if x.get('name', '').lower() == plc.lower()), None)
        if not p:
            raise c.ToolError('OBJECT_NOT_FOUND', '没有 PLC ' + plc, '可用：' + ', '.join(x.get('name', '') for x in plcs))
    elif len(plcs) > 1:
        raise c.ToolError('AMBIGUOUS', '有多个 PLC，请指定 plc', candidates=[x.get('name') for x in plcs])
    else:
        p = plcs[0]
    if not p.get('project_path'):
        raise c.ToolError('OBJECT_NOT_FOUND', '找不到 PLC 工程节点（* Project）')
    return p


@c.tool('xae_plc_login', '【运行控制】登录 PLC 并下载当前程序，start=true 时随后启动，并用 ADS 读回证明在运行。要求：已 0 错误编译、目标为本机、TwinCAT 在 Run 模式（不在 Run 时直接返回 NOT_RUN 和原因，不发出命令）；离线机弹窗确认。',
        params={'plc': c.S('PLC 名称（多个 PLC 时必填）', 63), 'start': c.B('下载后启动 PLC，默认 true'), 'pid': PID},
        group='control', readonly=False, destructive=True)
def login(plc=None, start=True, pid=None):
    with open_project(pid) as own:
        if not own:
            build_if_needed()
        return _login(plc, start, own)


def _login(plc, start, own):
    st = _gate(own)
    p = _plc_path(plc)
    from tools import bringup as bu
    cl, problem = bu.ads_ready()
    port = bu.plc_ports(st.get('solution'), [x['name'] for x in st.get('plcs') or []]).get(p['name'], 851)
    if cl:
        bu.need_run(cl, '登录 PLC')
    ask = xae_bridge.question(blocking=True)
    if ask:
        raise c.ToolError('XAE_DIALOG', f'XAE 上已经开着对话框“{ask["title"]}”，没有开始登录：' + ' '.join(ask['text'])[:400], '请用户在离线机处理这个对话框，再登录', dialogs=[ask])
    c.confirm('登录并下载', f'将登录 PLC【{p["name"]}】（目标 {st.get("target")}）并下载当前程序'
                         + ('，然后【启动】PLC。' if start else '，下载后保持停止。')
                         + '\n如果程序有改动，PLC 会停止并重新初始化变量。' + REAL + (OWN if own else ''))
    send = lambda name=None: BRIDGE.call('login', {'project_path': p['project_path'], 'start': bool(start)}, timeout=T_DEPLOY)
    if not cl:
        r = send()
        return dict(r, **bu.answer('UNKNOWN', [], None, []), problem=problem.error)
    steps, done = bu.Steps(), {}
    if start:
        row = bu.start_one(cl, p['name'], port, steps, lambda name: done.update(send()), fresh=True)
    else:
        try:
            done.update(send())
            row = {'plc': p['name'], 'port': port, 'state': bu.wait_plc(cl, port, {'STOP', 'RUN'}, bu.T['plc'])}
            row['verdict'] = 'PLC_NOT_LOADED' if row['state'] == 'UNREACHABLE' else 'RUNNING' if row['state'] == 'RUN' else 'READY'
        except c.ToolError as e:
            row = {'plc': p['name'], 'port': port, 'state': cl.state(port)['state'], 'verdict': 'DOWNLOAD_FAILED', 'code': e.code, 'error': e.error,
                   **({'dialogs': e.extra['dialogs']} if e.extra.get('dialogs') else {})}
    return dict({'login': bool(done.get('login')), 'plc': p['project_path'], 'start': bool(start)}, **bu.answer(row['verdict'], [row], 'RUN', steps))


@c.tool('xae_plc_logout', '【运行控制】从 PLC 注销（不影响 PLC 运行状态）。', params={'plc': c.S('PLC 名称', 63)},
        group='control', readonly=False)
def logout(plc=None):
    p = _plc_path(plc)
    return BRIDGE.call('logout', {'project_path': p['project_path']}, timeout=T_SHORT)
