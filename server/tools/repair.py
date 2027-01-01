"""Compile, repair and re-test in one call, plus the offline scan-by-scan test (MOCK)."""
import difflib, hashlib, json, time, uuid
import common as c
from lib import ads, autofix, diag, fs, history, lint, plcproj, quickfix, stexec, stsim, tcobj, xae_bridge
from tools import automation, workspace
from tools.projects import find_plcproj

SAMPLE = 10


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


# ------------------------------------------------------------------ last version that compiled
def _good_file(root):
    d = c.output_dir() / 'state' / 'good'
    d.mkdir(parents=True, exist_ok=True)
    return d / (root.split('/', 1)[1] + '.json')


def remember_build(sln, verdict, items):
    """After every build: the sources of the last success, and what the untouched copy reported."""
    if not sln or not sln.startswith('workspace/'):
        return
    root = '/'.join(sln.split('/')[:2])
    f = _good_file(root)
    try:
        old = json.loads(f.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        old = {}
    if verdict == 'SUCCESS':
        try:
            _, _, texts = autofix.load(sln)
        except (c.ToolError, stsim.Unsupported):
            return
        old.update(good=texts, good_at=time.strftime('%Y-%m-%d %H:%M:%S'))
    if not old.get('baseline') and not history.listing(root.split('/', 1)[1]):
        old['baseline'] = {'verdict': verdict, 'errors': [automation.fingerprint(i) for i in items or [] if i.get('level') == 'error'],
                           'at': time.strftime('%Y-%m-%d %H:%M:%S')}
    f.write_text(json.dumps(old, ensure_ascii=False), encoding='utf-8')


def last_good(project, cp):
    """(model of the last compiled sources or of the original, where it came from, baseline record)"""
    try:
        rec = json.loads(_good_file(cp.root).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        rec = {}
    if rec.get('good'):
        try:
            return autofix.load(project, rec['good'])[0], '上次编译通过的版本 ' + rec['good_at'], rec.get('baseline')
        except (c.ToolError, stsim.Unsupported):
            pass
    src = cp.original(cp.project)
    if src:
        try:
            m, pp, texts = autofix.load(src)
            return m, '原工程（未证明可编译）', rec.get('baseline')
        except (c.ToolError, stsim.Unsupported):
            pass
    return None, '无', rec.get('baseline')


# ------------------------------------------------------------------ before the first compile
def common_fixes(project):
    """Mistakes that need no compile to be found and have one repair, in all files at once. Returns [{rule, file, count, reason}]."""
    from tools import visu as pages
    rows = [{'rule': 'visu_title', 'file': f, 'count': len(t), 'reason': '说明文字从输入框的对话框标题移到控件的 tooltip，标题留空：' + '、'.join(t[:4]) + (' 等' if len(t) > 4 else '')}
            for f, t in pages.titles_to_tooltips(project).items()]
    _, pp, texts = autofix.load(project)
    texts = [(f, t) for f, t in texts.items() if f != pp]
    for i, (f, t) in enumerate(texts):
        new, found = quickfix.source(t)
        if found:
            fs.save(f, new, fs.load(f, meta=True)[2])
            texts[i] = (f, new)
            rows.append({'rule': 'full_width', 'file': f, 'count': len(found), 'reason': '代码里的' + '、'.join(sorted({w for _, w in found})) + ' 改成半角（注释和字符串不动），行 ' + '、'.join(str(n) for n in sorted({n for n, _ in found})[:10])})
    for f, new in quickfix.fresh_ids(texts, tcobj.guid).items():
        fs.save(f, new, fs.load(f, meta=True)[2])
        rows.append({'rule': 'same_id', 'file': f, 'count': 1, 'reason': '对象编号和另一个文件相同（在 XAE 之外复制的文件），换了新编号'})
    if rows:
        workspace.touched()
    return rows


# ------------------------------------------------------------------ one compile
def _compile(cp, engine, transient):
    """Compile once. Returns {verdict, verdict_reason, items, evidence, seconds}."""
    t = time.monotonic()
    if engine == 'offline':
        m, _, _ = autofix.load(cp.project)
        items = [{'level': 'error', 'text': d['code'] + ': ' + d['message'], 'file': d['file'], 'line': d['line']} for d in m.compile()]
        gaps = m.unchecked()
        v = 'FAILED' if items else ('UNKNOWN' if gaps else 'SUCCESS')
        return {'verdict': v, 'verdict_reason': '离线检查器的结果，不是 TwinCAT 编译' + (f'；{len(gaps)} 个对象无法检查' if gaps else ''), 'items': items,
                'evidence': 'MOCK', 'seconds': round(time.monotonic() - t, 2), 'unchecked': gaps}
    sln = cp.solution()
    for attempt in range(3):
        try:
            def run():
                automation.ensure_started(want=str(fs.resolve(sln)[1]))
                op = automation.ensure_open(sln)
                return dict(automation.do_build(), load_mode=op['load_mode'])
            return automation.surviving(run)
        except c.ToolError as e:
            # Compiling again changes nothing on any device, so a lost answer may be asked for again, but only
            # after reattaching to the same XAE; a busy XAE gets two more chances and is never clicked away.
            transient.append({'code': e.code, 'message': e.error, 'attempt': attempt + 1})
            diag.event('autofix_transient', code=e.code, attempt=attempt + 1)
            if attempt == 2 or not (e.code in ('XAE_BUSY', 'XAE_NOT_STARTED') or e.code == 'XAE_FAILED' and e.extra.get('outcome_unknown')):
                raise
            time.sleep(2 * automation.SETTLE_S * (attempt + 1))


def _errors(r):
    seen, out = set(), []
    for i in r.get('items') or []:
        if i.get('level') == 'error':
            k = automation.fingerprint(i)
            if k not in seen:
                seen.add(k)
                out.append(dict({x: i.get(x) for x in ('text', 'file', 'line')}, fingerprint=k, seen_before_build=i.get('seen_before_build')))
    return out


@c.tool('plc_autofix', '编译并自动纠错：先保存基线，一次改好不用编译就能确定的通病（画面“无效的表达式配置”：写在对话框标题里的说明移到 tooltip；代码里的全角标点；重复的对象编号），再真实编译，只对“唯一确定”的错误做最小修改（拼写、缺前缀、缺分号、恢复被删的声明/类型、无损转换），再编译和复测；同一错误最多 3 轮。意图不唯一、会丢失数据或逻辑测试不通过时停止并列出选项。返回差异、每轮原始错误和报告。只改工作副本。',
        ('project',), params={'project': c.S('projects 或 workspace 中的 .sln/.plcproj'),
                              'test': c.S('st_test 的测试文件；编译通过后运行。测试文件会被冻结，绝不修改'),
                              'max_rounds': c.I('最多几轮修改，默认 3', 1, 3), 'budget_s': c.I('总时间上限（秒），默认 600', 10, 3600),
                              'engine': c.S('xae（默认，真实编译）或 offline（没有 XAE 时用离线检查器，结果标为 MOCK）', enum=('xae', 'offline')),
                              'allow_library': c.B('允许添加缺少的 Beckhoff 标准库引用，默认 false')},
        group='workspace', readonly=False)
def autofix_tool(project, test=None, max_rounds=3, budget_s=600, engine='xae', allow_library=False):
    from tools.fast import Copy
    cp = Copy(project)
    if engine == 'xae' and c.LEVEL < 2:
        raise c.ToolError('LEVEL_TOO_LOW', '服务级别低于 2，不能使用 XAE 编译', '以级别 2 以上启动服务，或用 engine="offline"（结果不是 TwinCAT 编译）')
    t0 = time.monotonic()
    model, pp, start = autofix.load(cp.project)
    others = {}
    for rel in (cp.solution(), find_tsproj(cp.solution())):
        if rel:
            others[rel] = fs.load(rel)[0]
    ev = autofix.build_events({pp: start[pp], **others})
    if ev:
        raise c.ToolError('CUSTOM_BUILD_EVENT', '工程含自定义编译命令，编译时会在本机执行程序，自动纠错已停止', '请工程师确认这些命令后手动编译', events=ev)
    frozen = None
    if test:
        frozen = load_test(test)[1]
    good, good_from, baseline = last_good(cp.project, cp)
    common = common_fixes(cp.project)
    if common:
        model, pp, _ = autofix.load(cp.project)
    rid = time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:4]
    rounds, transient, tried = [], [], {}
    mine = autofix.load(cp.project)[2] if common else dict(start)               # what this run believes is on disk
    status, why, stops = 'STOPPED', '', []
    tests = None
    n = 0
    while True:
        try:
            r = _compile(cp, engine, transient)
        except c.ToolError as e:
            status, why = 'BLOCKED', f'{e.code}：{e.error}'
            stops = [{'why': why, 'options': [e.hint or '查看 xae_status 和 why_slow']}]
            break
        errs = _errors(r)
        rec = {'round': n, 'verdict': r['verdict'], 'reason': r['verdict_reason'], 'evidence': r['evidence'], 'seconds': r.get('seconds'),
               'load_mode': r.get('load_mode'), 'errors': errs, 'fixes': []}
        rounds.append(rec)
        if r['verdict'] == 'SUCCESS':
            status, why = 'FIXED' if n or common else 'CLEAN', r['verdict_reason']
            break
        if r['verdict'] != 'FAILED':
            status, why = r['verdict'], r['verdict_reason']
            stops = [{'why': why, 'options': ['clean 重编一次并核对输出窗口', '确认 PLC 工程没有被跳过']}]
            break
        if n and {e['fingerprint'] for e in errs} - {e['fingerprint'] for e in rounds[-2]['errors']} and len(errs) > len(rounds[-2]['errors']):
            _restore(rounds[-2]['before'], mine)
            rec['rolled_back'] = True
            status, why = 'STOPPED', '上一轮修改带来了更多错误，已撤回该轮修改'
            break
        if n >= max_rounds:
            why = f'已达到 {max_rounds} 轮上限'
            break
        if time.monotonic() - t0 > budget_s:
            why = f'已达到时间上限 {budget_s} 秒'
            break
        drift = [f for f, t in mine.items() if sha(fs.load(f)[0]) != sha(t)]
        if drift:
            status, why = 'CONFLICT', '文件在自动纠错期间被别人修改：' + '、'.join(drift)
            stops = [{'why': why, 'options': ['保留人工修改：重新运行 plc_autofix', '用 workspace_history 查看各步修改']}]
            break
        model, pp, mine = autofix.load(cp.project)
        judge = autofix.Judge(model, good, allow_library)
        plans, stops = [], []
        syntax_first = [e for e in errs if autofix.classify(e['text'])[0] == 'syntax']
        for e in syntax_first or errs:
            if tried.get(e['fingerprint'], 0) >= 1:
                stops.append({'error': e['text'], 'file': e['file'], 'line': e['line'], 'why': '修改后同一错误仍然出现，说明判断不对', 'options': ['人工检查，不再重复同样的修改']})
                continue
            p = judge.propose(e)
            if p['action'] == 'stop':
                stops.append({'error': e['text'], 'file': e['file'], 'line': e['line'], **{k: p[k] for k in ('kind', 'why', 'options')}})
            else:
                p['fingerprint'] = e['fingerprint']
                plans.append(p)
        if not plans:
            why = '剩余错误没有唯一确定的修法，需要人来决定'
            break
        rec['before'] = {}
        done = set()
        for p in plans:
            tried[p['fingerprint']] = tried.get(p['fingerprint'], 0) + 1
            spot = (p.get('file'), p.get('object'), p.get('part')) if p['action'] == 'edit' else ('library', p['library'])
            if spot in done:                 # one edit per code part and round: the next proposal must see the new text
                tried[p['fingerprint']] -= 1
                continue
            done.add(spot)
            if p['action'] == 'library':
                rec['before'][pp] = mine[pp]
                workspace.library(pp, 'add', p['library'])
                mine[pp] = fs.load(pp)[0]
            else:
                rec['before'].setdefault(p['file'], mine[p['file']])
                kw = {'declaration' if p['part'] == 'decl' else 'implementation': p['new']}
                workspace.update_code(p['file'], member=p['member'], accessor=p['accessor'], **kw)
                mine[p['file']] = fs.load(p['file'])[0]
            rec['fixes'].append({k: p[k] for k in ('rule', 'reason', 'file', 'object')})
        n += 1
    if status in ('FIXED', 'CLEAN') and test:
        if load_test(test)[1] != frozen:
            status, why = 'CONFLICT', '测试文件在运行期间被改动，结果无效'
        else:
            tests = run_tests(cp.project, test)
            if tests['result'] != 'PASS':
                status, why = 'LOGIC_FAILED' if tests['result'] == 'FAIL' else 'TEST_NOT_RUN', '编译通过，但冻结的测试没有通过；逻辑错误不自动修改'
                stops = [{'why': why, 'options': ['对照失败的数值检查业务规则', '确认是代码错还是需求变了；需求变化要由人修改测试']}]
    for rec in rounds:
        rec.pop('before', None)
    final = autofix.load(cp.project)[2]
    diff = ''.join(''.join(difflib.unified_diff(start.get(f, '').replace('\r\n', '\n').splitlines(True), final[f].replace('\r\n', '\n').splitlines(True), 'before/' + f, 'after/' + f))
                   for f in final if start.get(f) != final[f])
    out = {'id': rid, 'status': status, 'reason': why, 'workspace': cp.root, 'project': cp.project, **({'common_fixes': common} if common else {}), 'rounds': rounds,
           'evidence': rounds[-1]['evidence'] if rounds else 'NOT_RUN', 'baseline': baseline or 'NOT_RUN（未修改的副本没有单独编译过）', 'last_good': good_from,
           'transient': transient, 'stopped_on': stops, 'tests': tests, 'test_file_sha256': frozen, 'seconds': round(time.monotonic() - t0, 1),
           'changed_files': sorted({f for f in final if start.get(f) != final[f]} | {r['file'] for r in common})}
    out['report'] = _report(rid, out, diff)
    out['diff'] = diff[:8000]
    return out


def find_tsproj(sln):
    from tools.analysis import _tsproj
    try:
        return _tsproj(sln)
    except c.ToolError:
        return None


def _restore(before, mine):
    for f, text in before.items():
        info = fs.load(f, meta=True)[2]
        fs.save(f, text, info)
        mine[f] = fs.load(f)[0]
    workspace.touched()


def _report(rid, r, diff):
    d = c.output_dir() / 'reports' / ('autofix_' + rid)
    d.mkdir(parents=True, exist_ok=True)
    (d / 'report.json').write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    (d / 'changes.diff').write_text(diff, encoding='utf-8')
    L = ['# 自动编译纠错报告 ' + rid, '', f'- 工程：{r["project"]}', f'- 结论：**{r["status"]}**，{r["reason"]}', f'- 证据类型：{r["evidence"]}' +
         ('（离线检查器/模拟，不是 TwinCAT 编译）' if r['evidence'] == 'MOCK' else ''), f'- 用时：{r["seconds"]} 秒', f'- 对照基准：{r["last_good"]}', '']
    if r.get('common_fixes'):
        L += ['## 编译前一次改好', ''] + [f'- {x["file"]}：{x["count"]} 处，{x["reason"]}' for x in r['common_fixes']] + ['']
    for x in r['rounds']:
        L += [f'## 第 {x["round"]} 次编译：{x["verdict"]}', '', x['reason'], '']
        L += [f'- 原始错误：`{e["text"]}`（{e["file"]} 第 {e["line"]} 行）' for e in x['errors']]
        L += [f'- 修改（{f["rule"]}）：{f["reason"]}，{f["file"]}' for f in x['fixes']] + ['']
    if r['stopped_on']:
        L += ['## 需要您决定', '']
        for s in r['stopped_on']:
            L += [f'- {s.get("error", "")} {s["why"]}'] + [f'  - 选项：{o}' for o in s['options']]
        L += ['']
    if r['tests']:
        L += ['## 复测', '', f'结果：{r["tests"]["result"]}（{r["tests"]["evidence"]}）', '', '| 用例 | 结果 | 说明 |', '|---|---|---|']
        L += [f'| {x["id"]} {x.get("title", "")} | {x["result"]} | {"; ".join(x["failures"])[:300]} |' for x in r['tests']['cases']] + ['']
    L += ['## 差异', '', '```diff', diff[:20000], '```', '']
    (d / 'report.md').write_text('\n'.join(L), encoding='utf-8')
    return 'output/reports/' + d.name + '/report.md'


# ------------------------------------------------------------------ scan-by-scan test
def load_test(rel):
    _, p, nrel = fs.resolve(rel, kinds={'.json'})
    data = p.read_bytes()
    try:
        spec = json.loads(data.decode('utf-8-sig'))
        assert isinstance(spec['cases'], list) and spec['cases']
    except (ValueError, KeyError, AssertionError, UnicodeError, TypeError):
        raise c.ToolError('PARSE_ERROR', '测试文件格式不对：' + nrel, '需要 {"fb": "FB_X", "cycle_ms": 10, "cases": [{"id": "01", "steps": [{"set": {}, "cycles": 1, "expect": {}}]}]}')
    return spec, hashlib.sha256(data).hexdigest()


class Trace:
    """Values of chosen variables in every simulated cycle."""
    MAX = 400000

    def __init__(self, names):
        self.names, self.rows = names, []

    def take(self, sim, inst, case):
        if len(self.rows) * len(self.names) >= self.MAX:
            raise c.ToolError('LIMIT', '记录的数据太多', '减少 record 的变量或测试的周期数')
        row = [sim.now / 1000, case]
        for n in self.names:
            v = _get(sim, inst, n)
            row.append(int(v) if isinstance(v, bool) else v)
        self.rows.append(row)


def _path(sim, inst, name):
    """(container, last part). Without a block, a name starts with a program or GVL; a bare name belongs to the tested program."""
    parts = name.replace(']', '').replace('[', '.').split('.')
    try:
        if inst is None:
            home = sim.globals.get(str(getattr(sim, 'home', '')).upper())
            if home is not None and (parts[0].upper() not in sim.globals or len(parts) == 1):
                inst = home
            else:
                inst, parts = sim.globals[parts[0].upper()], parts[1:]
        box = inst
        for p in parts[:-1]:
            box = box['v'][int(p) - box['lo']] if isinstance(box, dict) else box.v[p.upper()]
        box['v'][int(parts[-1]) - box['lo']] if isinstance(box, dict) else box.v[parts[-1].upper()]
    except (KeyError, IndexError, ValueError, AttributeError, TypeError):
        raise ValueError(f'没有这个变量：{name}') from None
    return box, parts[-1]


def _get(sim, inst, name):
    box, k = _path(sim, inst, name)
    return box['v'][int(k) - box['lo']] if isinstance(box, dict) else box.v[k.upper()]


def _moment(t, val):
    """'T#1s500ms' or 'DT#2026-12-31-23:59:59' as the simulator stores it (milliseconds); other text comes back unchanged."""
    if t and t[0] == 'b' and '#' in val:
        if t[1] in ('TIME', 'LTIME'):
            return ads.parse_time(val)
        if t[1] in stexec.DATES:
            return stsim.parse_date(val)[0]
    return val


def _set(sim, inst, name, val):
    box, k = _path(sim, inst, name)
    if val in ('NaN', 'Infinity', '-Infinity') and (box['t'] if isinstance(box, dict) else box.t[k.upper()])[1:2] in (('LREAL',), ('REAL',)):
        val = float(val)                      # JSON has no such numbers
    t = box['t'] if isinstance(box, dict) else box.t[k.upper()]
    if t and t[0] == 'enum' and isinstance(val, str):
        members = sim.p.enum(t[1])
        if val.split('.')[-1].upper() not in members:
            raise ValueError(f'{name} 没有枚举值 {val}')
        val = members[val.split('.')[-1].upper()]
    if t and t[0] == 'b' and isinstance(val, str) and t[1] != 'STRING':
        val = _moment(t, val)
        if isinstance(val, str):
            raise ValueError(f'{name} 是 {t[1]}，不能设为文字 {val!r}')
    if isinstance(box, dict):
        box['v'][int(k) - box['lo']] = stsim.wrap(val, box['t'])
    else:
        box.v[k.upper()] = stsim.wrap(val, box.t[k.upper()])


def _enum(model, t, v):
    if t and t[0] == 'enum' and isinstance(v, int):
        return next((n for n, x in model.top(t[1]).header['members'] if x == v), v)
    return v


def coverage(model, sim, only=None):
    """Which statements ran: per object the share and the lines that never ran. `only`: one object and its members."""
    rows, missed, all_, ran = [], [], 0, 0
    seen = {k[0].split('.')[0].upper() for k in sim.lines}
    for u in model.units.values():
        if u.skip or not u.code or (u.obj.upper() != only.upper() if only else u.obj.upper() not in seen):
            continue
        want = [s for s in lint.statements(u.code) if s[0] not in ('label', 'empty')]        # every level: also what stands in CASE, IF and loops
        got = sum(1 for s in want if sim.lines.get((u.label, s[1], id(s))))
        if not want:
            continue
        all_, ran = all_ + len(want), ran + got
        rows.append({'object': u.label, 'percent': int(100 * got / len(want)), 'statements': len(want), 'executed': got})        # rounded down: 100 means all
        if got < len(want):
            missed.append({'object': u.label, 'lines': sorted({s[1] for s in want if not sim.lines.get((u.label, s[1], id(s)))})[:60]})
    return {'percent': int(100 * ran / all_) if all_ else None, 'statements': all_, 'executed': ran, 'objects': rows[:60], 'missed': missed[:60]}


def run_tests(project, test, cover=False, spec=None, trace=None):
    spec, digest = (spec, hashlib.sha256(json.dumps(spec, ensure_ascii=False, sort_keys=True).encode()).hexdigest()) if spec else load_test(test)
    model, _, texts = autofix.load(project)
    out = {'result': 'PASS', 'evidence': 'MOCK', 'note': '用离线模拟器逐周期执行工程里的真实 ST 源码；不是 TwinCAT 运行时', 'test_sha256': digest, 'cases': []}
    bad = model.compile()
    if bad:
        return dict(out, result='NOT_RUN', note='源码有错误，未运行测试', errors=[f'{d["file"]}:{d["line"]} {d["message"]}' for d in bad[:10]])
    cycle = spec.get('cycle_ms', 10)
    tasks = spec.get('tasks')
    sim, inst, count = None, None, 0
    for case in spec['cases']:
        row = {'id': str(case.get('id', len(out['cases']) + 1)), 'title': case.get('title', ''), 'result': 'PASS', 'failures': []}
        out['cases'].append(row)
        try:
            if sim is None or not case.get('continue'):
                insts = {}
                if sim is None:
                    sim = stsim.Sim(model, coverage=cover)
                    sim.home = '' if spec.get('fb') or tasks else spec.get('program', 'MAIN')
                else:
                    sim.reset()                       # translate the source once for all cases
            for i, s in enumerate(case['steps'], 1):
                name = s.get('instance', 'default')
                if spec.get('fb') and name not in insts:
                    insts[name] = sim.default(('fb', spec['fb'].upper()))
                inst = insts.get(name)
                for k, v in (s.get('set') or {}).items():
                    _set(sim, inst, k, v)
                for _ in range(s.get('cycles', 1)):
                    for k, v in (s.get('stuck') or {}).items():
                        _set(sim, inst, k, v)
                    if inst is not None:
                        sim.run_fb(inst, cycle)
                        sim.now += cycle
                    elif tasks:                       # one after the other: a real controller can interrupt the slow task at any line
                        sim.task(cycle)
                        for t in tasks:
                            if count % t.get('every', 1) == t.get('phase', 0):
                                sim.steps = 0
                                sim.guard(sim.call_inst, sim.globals[t['program'].upper()])
                        sim.now += cycle
                    else:
                        sim.scan([spec.get('program', 'MAIN')], cycle)
                    count += 1
                    if trace:
                        trace.take(sim, inst, row['id'])
                for k, want in (s.get('expect') or {}).items():
                    got = _get(sim, inst, k)
                    box, last = _path(sim, inst, k)
                    if isinstance(want, str) and not isinstance(got, str):
                        kind = box.t.get(last.upper()) if not isinstance(box, dict) else box['t']
                        got = _enum(model, kind, got)
                        want = want.split('.')[-1] if isinstance(got, str) else _moment(kind, want)
                    ok = abs(got - want) <= s.get('tolerance', 1e-9) if isinstance(want, float) and not isinstance(got, (bool, str)) else got == want
                    if not ok:
                        row['failures'].append(f'第 {i} 步 {k}：期望 {want}，实际 {got}')
            if row['failures']:
                row['result'] = 'FAIL'
        except stsim.RuntimeProblem as e:
            row.update(result='FAIL', failures=[f'运行错误：{e}'])
        except (stsim.Unsupported, KeyError, IndexError, ValueError, TypeError) as e:
            row.update(result='NOT_RUN', failures=[f'无法模拟：{e}'])
    res = [x['result'] for x in out['cases']]
    out['result'] = 'FAIL' if 'FAIL' in res else ('NOT_RUN' if 'NOT_RUN' in res else 'PASS')
    out['summary'] = {k: res.count(k) for k in ('PASS', 'FAIL', 'NOT_RUN') if res.count(k)}
    if cover and sim is not None:
        out['coverage'] = coverage(model, sim)
        if any('运行错误' in f or '无法模拟' in f for x in out['cases'] for f in x.get('failures') or ()):
            out['coverage']['note'] = '有用例中途停下，停下之后的步骤没有运行，覆盖率不代表测试完整'
    return out


_VALUES = {'type': 'object', 'additionalProperties': True}
_CASE = {'type': 'object', 'required': ['steps'], 'additionalProperties': True, 'properties': {
    'id': c.S('编号', 40), 'title': c.S('说明', 200), 'continue': c.B('接着上一个用例的状态运行，默认从初始状态开始'),
    'steps': c.A({'type': 'object', 'additionalProperties': True, 'properties': {
        'set': dict(_VALUES, description='运行前写入的变量，如 {"bStart": true, "stCmd.fPos": 10.0}；程序测试时不写前缀的名字属于被测程序，其他对象写 GVL_X.变量；枚举可写成员名；LREAL 可写 "NaN"、"Infinity"'), 'cycles': c.I('运行几个周期，默认 1', 1, 1000000),
        'stuck': dict(_VALUES, description='这一步里每个周期开始前都重新写入的变量，模拟卡住的信号或反馈（程序自己改了也会被改回来）'),
        'expect': dict(_VALUES, description='运行后应有的值，枚举可写成员名'), 'tolerance': {'type': 'number', 'description': '小数的允许误差'}, 'instance': c.S('同一功能块的多个实例，用不同名字', 40)}}, '步骤', 500)}}


@c.tool('st_test', '逐周期运行功能块或程序的真实 ST 源码并比对期望值（离线模拟器，证据标为 MOCK，不需要 PLC、不接触设备）。能发现编译通过但边界、边沿、计数、跨周期状态错误。测试可以直接写在 cases 里（配 fb 或 program 或 tasks），save_as 把它存成测试文件；也可以用 test 指定已有文件，已有文件只读、不会被改。'
        'record 把选定变量每个周期的值存成 CSV，可交给 signal_analyze 画曲线和分析。',
        ('project',), params={'project': c.S('projects 或 workspace 中的 .sln/.plcproj'), 'test': c.S('测试 .json 文件的相对路径'), 'coverage': c.B('同时统计哪些语句被执行过、哪些行没有测到'),
                              'cases': c.A(_CASE, '直接给出的测试用例', 200), 'fb': c.S('cases 测试的功能块', 130), 'program': c.S('cases 测试的程序，默认 MAIN', 130),
                              'tasks': c.A(c.O({'program': c.S('程序名', 130), 'every': c.I('每几个周期运行一次，默认 1', 1, 100000), 'phase': c.I('错开几个周期', 0, 100000)}, ('program',)), '多个程序以不同周期运行；按顺序执行，不模拟任务中途被抢占', 20),
                              'cycle_ms': {'type': 'number', 'minimum': 0.05, 'maximum': 60000, 'description': '周期（毫秒），默认 10'}, 'save_as': c.S('把 cases 存成 workspace/…/tests/….json，不覆盖已有文件'),
                              'record': c.A(c.S('变量，写法同 set', 200), '每个周期记录的变量', 32), 'record_as': c.S('记录存成 workspace/….csv，默认放在工作副本的 tests 文件夹')}, group='project', readonly=False)
def st_test(project, test=None, coverage=False, cases=None, fb=None, program=None, tasks=None, cycle_ms=None, save_as=None, record=None, record_as=None):
    if (test is None) == (cases is None):
        raise c.ToolError('INVALID_ARGS', '给 test（已有文件）或 cases（直接写用例），二选一')
    if test and (fb or program or tasks or save_as or cycle_ms):
        raise c.ToolError('INVALID_ARGS', 'fb、program、tasks、cycle_ms、save_as 只和 cases 一起用', '已有测试文件里自己写明了这些')
    if sum(bool(x) for x in (fb, program, tasks)) > 1:
        raise c.ToolError('INVALID_ARGS', 'fb、program、tasks 只能给一个')
    spec = None
    if cases:
        spec = {**({'fb': fb} if fb else {'tasks': tasks} if tasks else {'program': program or 'MAIN'}), 'cycle_ms': cycle_ms or 10, 'cases': cases}
        model = autofix.load(project)[0]
        for n, kind in [(fb, 'FUNCTION_BLOCK')] if fb else [(t['program'], 'PROGRAM') for t in tasks or [{'program': program or 'MAIN'}]]:
            if (u := model.top(n)) is None or u.header.get('kind') != kind:
                u = model.units.get((n.upper(), ''))
                if u is not None and u.syntax:
                    part, e = u.syntax[0]
                    raise c.ToolError('CHECK_FAILED', f'{n} 有语法错误，不能运行：{"声明" if part == "decl" else "实现"}第 {e.line} 行 {e.message}', '先用 plc_check 或 xae_build 改正')
                raise c.ToolError('OBJECT_NOT_FOUND', ('工程中没有功能块 ' if fb else '工程中没有程序 ') + n)
    trace = Trace(record) if record else None
    dst = {}
    for key, rel, ext in (('saved', save_as, '.json'), ('recorded', (record_as or _beside(project)) if record else None, '.csv')):
        if rel:
            area, p, nrel = fs.resolve(rel, must_exist=False, kinds={ext})
            if area != 'workspace':
                raise c.ToolError('READ_ONLY', '只写入 workspace/：' + nrel, '先 project_checkout')
            if p.exists():
                raise c.ToolError('OBJECT_EXISTS', '文件已存在，不会覆盖：' + nrel, '换一个名字')
            dst[key] = (p, nrel)
    out = run_tests(project, test, coverage, spec, trace)
    if 'saved' in dst:
        p, nrel = dst['saved']
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding='utf-8')
        out['saved'] = nrel
    if trace and trace.rows:
        import csv
        p, nrel = dst['recorded']
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(['Time [s]', 'case', *trace.names])
            w.writerows(trace.rows)
        out['recorded'] = {'file': nrel, 'rows': len(trace.rows), 'columns': trace.names, 'source': '离线仿真（MOCK），不是实测', 'next': 'signal_analyze(file, simulated=true, report=true)'}
    return out


def _beside(project):
    area, chunks = fs.split(project)[:2]
    if area != 'workspace':
        raise c.ToolError('INVALID_ARGS', '工程不在 workspace 时，请用 record_as 指定保存位置')
    i = 1
    while fs.resolve(rel := f'workspace/{chunks[0]}/tests/record_{i}.csv', must_exist=False, kinds={'.csv'})[1].exists():
        i += 1
    return rel
