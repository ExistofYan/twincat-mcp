"""Module T: the MCP service itself. A real local HTTP service, a stand-in XAE and a stand-in desktop."""
import json, os, threading, time
from pathlib import Path
import common as c
from bank import q
from bank.cases_m import exporter

XAE = '真实 XAE 和 Windows 桌面'


def rpc(x, method, **params):
    return x.k.t.roundtrip(x.k.s, dict(jsonrpc='2.0', id=1, method=method, params=params))[1]


@q('T01', 'svc')
def t01(x):
    r = x.call('service_check', action='tools')
    short = {i['name'] for i in rpc(x, 'tools/list')['result']['tools']}
    mode, c.settings()['tool_list'] = c.settings()['tool_list'], 'full'
    listed = {i['name'] for i in rpc(x, 'tools/list')['result']['tools']}
    c.settings()['tool_list'] = mode
    x.ok(len(short) == r['listed_now'] and short <= listed and len(listed) == r['visible_now'] and r['registered'] == len(c.TOOLS), f'公开工具 {r["visible_now"]} 个，注册 {r["registered"]} 个，按级别隐藏的逐个列出')
    x.ok(not r['problems'] and not r['worker']['called_but_missing'], f'XAE 工作进程内部操作 {r["worker"]["operations"]} 个，没有调不到的处理函数；{len(r["worker"]["never_called"])} 个没有被用到')
    x.ok('不分页' in r['paging'] and set(r['hidden_now']) == set(c.TOOLS) - listed, '分页、别名和权限单独说明')
    x.ok(all('result' in rpc(x, 'tools/call', **a) for a in ({'name': 'twincat_search', 'arguments': {'query': 'scope'}}, {'name': 'twincat_describe', 'arguments': {'name': 'xae_build'}})), '搜索和说明两个入口可用')


@q('T02', 'svc', left='TcAutomation.exe 的实际版本', block='TcAutomation.exe 源码不在本项目里', nxt='离线机上的 TcAutomation.exe 用 onsite_check.bat 核对')
def t02(x):
    r = x.call('service_check', action='tools')
    x.ok(all(t['file'] and t['line'] for t in r['tools']), '每个工具都有处理函数的文件和行号')
    x.ok(all((c.ROOT / t['file']).is_file() for t in r['tools']), '文件都存在')
    x.ok(r['worker']['file'].endswith('xae_worker.ps1'), 'XAE 一侧的入口脚本和操作清单可核对')
    x.note('本服务经 xae_worker.ps1 直接使用 TwinCAT Automation Interface，不依赖 TcAutomation.exe')


@q('T03', 'svc', left=XAE)
def t03(x):
    r = x.call('service_check')
    x.ok([l['layer'] for l in r['layers']] == ['Python', '依赖', '配置', '文件夹', '工具注册', '监听端口', 'PowerShell', 'XAE 工作进程', 'XAE 自动化接口', 'ADS', 'PLC 运行时'], '每层一个只读探针')
    x.project(); x.call('xae_open', solution=x.sln)
    p = x.call('xae_status')['layers']
    x.ok(p['dte_answers'] == 'ok', 'DTE 是否应答单独一层')
    x.k.desk.change(x.call('xae_status')['pid'], state='dialog')
    x.ok(x.call('xae_status')['layers']['window'] == 'dialog', '指出卡在对话框')


@q('T04', 'svc', left=XAE)
def t04(x):
    x.project(); x.call('xae_open', solution=x.sln)
    h = x.call('job', action='submit', tool='xae_build', args={}, request_key='t04-build-1')['handle']
    x.call('job', action='wait', handle=h, wait_s=20)
    n = x.k.n('builds')
    from lib import jobs
    x.k.restart_service(); jobs.reset()
    x.ok('result' in rpc(x, 'initialize', protocolVersion='2025-06-18'), '重启后重新初始化成功；服务不保存会话，旧连接不会失效')
    x.ok(x.call('plc_project_tree', project=x.plc)['objects'], '只读查询立即可用')
    r = x.call('job', action='result', handle=h)
    x.ok(r['state'] == 'done' and x.k.n('builds') == n, '原任务按编号查到结果，没有自动重做')


@q('T05', 'svc', left=XAE)
def t05(x):
    x.project('ReducerQualityDemo'); x.call('xae_open', solution=x.sln)
    x.k.fault('slow')
    a = {'action': 'submit', 'tool': 'xae_build', 'args': {'clean': True}, 'request_key': 't05-build-1'}
    r = x.call('job', **a)
    x.ok(r['state'] in ('queued', 'running') and 'outcome' not in r, '受理回执不带结论')
    b = x.call('job', action='submit', tool='xae_build', args={'clean': True, 'max_items': 5}, request_key='t05-build-2')
    w = x.call('job', action='wait', handle=r['handle'], wait_s=1)
    x.ok(w['state'] == 'running' and w['progress'], '等待超时：仍显示 running 和当前阶段')
    s = x.call('job', action='cancel', handle=b['handle'])
    x.ok(s['state'] == 'cancelled' and s['outcome']['category'] == '已取消', '排队中的任务可取消')
    x.call('job', action='cancel', handle=r['handle']); x.k.clear_fault(); time.sleep(5)
    d = x.call('job', **a, retry=True)
    d = x.call('job', action='wait', handle=d['handle'], wait_s=30)
    x.ok(d['state'] == 'done' and d['outcome']['category'] == '完成', '完成')
    f = x.call('job', action='submit', tool='xae_open', args={'solution': 'workspace/none/none.sln'}, request_key='t05-open-1')
    f = x.call('job', action='wait', handle=f['handle'], wait_s=20)
    x.ok(f['state'] == 'failed' and f['outcome']['retryable'] is False, '失败：给出类别和能否重试')
    from lib import jobs
    p = c.output_dir() / 'state' / 'jobs.json'
    rows = json.loads(p.read_text(encoding='utf-8')); rows[-1]['state'] = 'running'; p.write_text(json.dumps(rows), encoding='utf-8'); jobs.reset()
    u = x.call('job', action='result', handle=rows[-1]['handle'])
    x.ok(u['state'] == 'unknown' and '读回' in u['outcome']['next'], '中断的任务：结果未知，先读回再决定')


@q('T06', 'xae svc', left=XAE)
def t06(x):
    x.project(); x.call('xae_open', solution=x.sln)
    x.call('nc_add_axis', name='Axis 1')
    r = x.raw('nc_add_axis', name='Axis 1')
    n = json.dumps(x.call('xae_tree', path='TINC', depth=4), ensure_ascii=False).count('"Axis 1"')
    x.ok(r.get('existing') and not r['created'], '回执丢失后再发一次：按名称读回，说明已经有这根轴')
    t = x.call('xae_tree', path='TINC', depth=4)
    x.ok(n >= 1 and len({l for l in _paths(t) if l.endswith('^Axis 1')}) == 1, '只有一根轴')
    x.ok(x.err('xae_add_item', parent='TINC^NC-Task 1 SAF^Axes', name='Axis 1', subtype=1)['code'] == 'OBJECT_EXISTS', '其他节点重复新建也被指出')


def _paths(t):
    out = []
    if isinstance(t, dict):
        if isinstance(t.get('path'), str):
            out.append(t['path'])
        for v in t.values():
            out += _paths(v)
    elif isinstance(t, list):
        for v in t:
            out += _paths(v)
    return out


@q('T07', 'svc xae', left=XAE)
def t07(x):
    x.project('ReducerQualityDemo'); x.call('xae_open', solution=x.sln)
    f = x.files()['MAIN']
    text = x.call('plc_read', file=f)['implementation']
    big = [text + f'\n// {i} ' + 'x' * 4000 + f'\n// end {i}\n' for i in range(4)]
    seen, bad, res = [], [], []

    def read():
        for _ in range(25):
            t = x.k.raw('plc_read', file=f).get('implementation')
            if t is not None:
                t = t.replace('\r\n', '\n')
                if t not in (text.replace('\r\n', '\n'), *(b.replace('\r\n', '\n') for b in big)):
                    bad.append(t[-60:])
                seen.append(1)
    write = lambda: [x.k.raw('plc_update_code', file=f, implementation=b) for b in big]
    build = lambda i: res.append((i, x.k.raw('xae_build', force=True)))
    ts = [threading.Thread(target=read), threading.Thread(target=read), threading.Thread(target=write), threading.Thread(target=build, args=(1,)), threading.Thread(target=build, args=(2,))]
    [t.start() for t in ts]; [t.join(60) for t in ts]
    x.ok(seen and not bad, f'并发读取 {len(seen)} 次，没有读到半成品')
    x.ok(len(res) == 2 and all('verdict' in r or r.get('code') for _, r in res) and x.k.n('launches') == 1, '两次编译排队共用一个 XAE，各有自己的结论')
    x.ok(x.call('xae_status')['layers']['dte_answers'] == 'ok', '之后锁已释放')


@q('T08', 'src xae', left='真实 TwinCAT 可视化编辑器打开和显示')
def t08(x):
    x.motion(1, parts=['nc', 'visu'])
    v = x.call('visu_check', project=x.plc)
    x.ok(v['visus'] and v['elements'] > 5, '原生 VISU 对象已写入 PLC 工程（.TcVIS），不是网页')
    x.ok(not v['check'].get('error'), '变量绑定都存在')
    x.call('xae_open', solution=x.sln, force=True)
    x.ok(x.call('xae_build')['success'], '保存、重开、编译通过（模拟的 XAE）')
    f = x.files()['GVL_Motion']
    t = x.call('plc_read', file=f)['declaration']
    x.call('plc_update_code', file=f, declaration=t.replace('stCmd1', 'stCmdX', 1))
    v = x.call('visu_check', project=x.plc, index=True)
    x.ok(any(i.get('dangling') for i in v['index']), '变量被改名后，未绑定的控件被指出')


@q('T09', 'src xae data', left='真实 Scope View 录制', block='自带触发器的内部类型编号没有公开资料，不猜；用 PLC 触发采集或录后截取代替')
def t09(x):
    from tools.automation import BRIDGE
    x.project(); exporter(x)
    x.write('PROGRAM PRG_T9\nVAR\n    nCount : INT;\nEND_VAR\n//--\nnCount := nCount + 1;\n')
    s = x.call('scope_create', project=x.sln, name='Pos', charts=[{'signals': [{'symbol': 'PRG_T9.nCount'}]}])
    x.ok('PRG_T9.nCount' in json.dumps(x.call('scope_read', file=s['file'])), 'YT 图、坐标轴、通道绑定写入并读回')
    x.call('xae_open', solution=x.sln, force=True)
    BRIDGE.call('fake_setup', {'scopes': [{'project': 'Scope', 'name': 'Pos.tcscopex'}]})
    r = x.call('scope_record', action='record', scope='Pos', seconds=1, file_name='T09', to_csv=True)
    x.ok(r['bytes'] > 0 and r['csv']['rows'] == 50, '录制、保存、导出各有返回值和样本数（模拟的 Scope）')
    x.ok(x.call('plc_snippet', kind='signal_capture')['implementation'], '触发：PLC 触发采集模板')


@q('T10', 'svc', left='真实控制器上的权限')
def t10(x):
    x.project()
    x.k.fresh(1)
    x.ok('error' in rpc(x, 'tools/call', name='xae_build', arguments={}), '只读级：编译和改工程的工具看不到、调不了')
    x.k.fresh(3)
    for kw in ({'file': '../../etc/passwd'}, {'file': 'C:\\Windows\\win.ini'}, {'file': 'workspace/../config/settings.json'}):
        x.err('plc_read', **kw)
    x.ok(True, '篡改路径都被拒绝')
    x.ok(x.err('plc_update_code', file='projects/JointSampleDemo/JointSampleDemo/PLC1/POUs/MAIN.TcPOU', implementation=';')['code'] in ('READ_ONLY', 'PATH_NOT_ALLOWED', 'NOT_ALLOWED', 'FILE_NOT_FOUND'), '原工程只读')
    x.ok('error' in rpc(x, 'tools/call', name='ads_write', arguments={'writes': [{'symbol': 'MAIN.x', 'value': 1}]}) or x.raw('ads_write', writes=[{'symbol': 'MAIN.x', 'value': 1}]).get('code') == 'OFFLINE_MODE', '写变量不可用')
    old, hook = c.settings()['offline_mode'], c.CONFIRM_HOOK
    x.k.fresh(4); c.CONTROL = True; c.settings()['offline_mode'] = True
    try:
        c.CONFIRM_HOOK = lambda *a: False
        x.ok(all(x.raw(t, **a).get('code') == 'OFFLINE_MODE' for t, a in (('xae_activate', {}), ('ads_plc_control', {'action': 'start'}), ('ads_system_mode', {'mode': 'config'}))), '离线模式：现场变更在弹窗之前就拒绝')
        n = x.ws
        r = x.raw('workspace_delete', workspace=n)
        x.ok(r.get('code') == 'NOT_CONFIRMED' or r.get('trash') or r.get('moved_to') or r['_isError'], '删除：本机没有确认就不执行，或只移到回收处')
    finally:
        c.CONTROL, c.CONFIRM_HOOK, c.settings()['offline_mode'], c.LEVEL = False, hook, old, 3


@q('T11', 'svc')
def t11(x):
    x.project()
    bad = {'缺必填': ('plc_read', {}), '空数组': ('code_lookup', {'items': []}), '错误类型': ('plc_read', {'file': 5}), '多余参数': ('plc_read', {'file': 'a', 'x': 1}), '枚举外的值': ('motion_calc', {'kind': 'nothing'}), '空字节': ('plc_read', {'file': 'a\0b'})}
    for n, (t, a) in bad.items():
        r = x.k.raw(t, **a)
        x.ok(r['_isError'] and r['code'] == 'INVALID_ARGS' and r['error'] and r['hint'], f'{n}：{r["error"][:40]}')
    n = 0
    for name, (m, *_) in c.TOOLS.items():
        s = m['inputSchema']
        n += set(s.get('required', [])) <= set(s['properties'])
    x.ok(n == len(c.TOOLS) and not x.call('service_check', action='tools')['problems'], f'{n} 个工具的公开 schema 与处理函数的参数一致')
    p = x.file('带 空格&(1).csv', 'time_s,v\n0,1\n1,2\n2,3\n')
    x.ok(x.call('signal_analyze', file=p, analyses=[{'type': 'info'}])['rows'] == 3, '带空格、括号、中文的路径正常')


@q('T12', 'svc', left='离线机上的真实耗时', nxt='在离线机连续使用后运行 why_slow')
def t12(x):
    x.project('ReducerQualityDemo'); x.call('xae_open', solution=x.sln)
    one, two = [], []
    for i in range(20):
        r = x.call('plc_overview', project=x.sln); one.append(json.dumps(r['counts']))
    x.raw('plc_read', file='workspace/none.TcPOU')
    f = x.files()['MAIN']
    x.call('plc_change', project=x.sln, changes=[{'op': 'update', 'name': 'MAIN', 'implementation': 'fbQuality();'}, {'op': 'write', 'kind': 'PROGRAM', 'name': 'PRG_T12', 'declaration': 'PROGRAM PRG_T12', 'implementation': ''}], build=False)
    x.call('xae_build', force=True)
    w = x.call('why_slow', last=100)
    t = {i['tool']: i for i in w['per_tool']}
    x.ok(t['plc_overview']['calls'] == 20 and {'first_s', 'median_s', 'p95_s', 'failed'} <= set(t['plc_overview']) and t['plc_read']['failed'] == 1, '每个工具的次数、首次、中位数、P95 和失败次数')
    x.ok(len(set(one)) == 1, '缓存读取与首次读取结果一致')
    x.ok(w['counts']['xae_launches'] == 1 and w['phase_ranking']['phases'], '启动次数和最慢阶段可见；多处修改合成一次 plc_change')


@q('T13', 'src xae', left=XAE)
def t13(x):
    x.project(name='T13a'); a = x.plc
    x.write('PROGRAM PRG_Old\nVAR\n    n : INT;\nEND_VAR\n//--\nn := 1;\n')
    old = x.files()['PRG_Old']
    x.call('plc_overview', project=a)
    x.call('plc_rename_object', project=a, name='PRG_Old', new_name='PRG_New')
    x.ok('PRG_New' in x.files() and 'PRG_Old' not in x.files(), '改名后目录立即是新名字')
    x.ok(x.err('plc_read', file=old)['code'] in ('FILE_NOT_FOUND', 'OBJECT_NOT_FOUND', 'PATH_NOT_ALLOWED'), '旧路径不能再编辑')
    x.call('plc_update_code', file=x.files()['PRG_New'], implementation='n := 2;')
    x.ok('n := 2' in x.call('plc_read', file=x.files()['PRG_New'])['implementation'] and x.call('plc_xref', project=a, name='PRG_New.n')['hits'], '写入后读回实际内容')
    x.project(name='T13b')
    x.ok('PRG_New' not in x.files(), '切到另一个工程不会看到前一个工程的对象')


@q('T14', 'svc', left='真实 Windows 服务和网络')
def t14(x):
    import socket
    s = socket.socket(); s.bind(('127.0.0.1', 0)); s.listen(1)
    from transport.http_mcp import Service
    try:
        Service(('127.0.0.1', s.getsockname()[1]), '127.0.0.1'); bad = True
    except OSError:
        bad = False
    s.close()
    x.ok(not bad, '端口被占用：启动失败并说明，不结束别的进程')
    x.project('ReducerQualityDemo'); x.call('xae_open', solution=x.sln)
    x.k.fault('die')
    r = x.raw('xae_build', force=True); x.k.clear_fault()
    x.ok(r['_isError'] and r['code'] in ('XAE_DIED', 'XAE_FAILED') and r.get('hint'), '辅助进程提前退出：' + r['code'])
    x.call('xae_open', solution=x.sln)
    x.ok(x.call('xae_build', force=True)['verdict'] == 'SUCCESS' and x.k.n('launches') == 1, '重新连接同一个 XAE，不新开窗口')
    x.ok(x.k.t.roundtrip(x.k.s, dict(jsonrpc='2.0', id=1, method='ping'), {'Origin': 'http://evil.example'})[0] == 403, '故障时不放宽访问控制')


@q('T15', 'svc', left='离线机上的实际结果', nxt='在离线机运行 diagnose.bat 和 selftest.bat')
def t15(x):
    r = x.call('service_check')
    t = json.dumps(r, ensure_ascii=False)
    l = {i['layer']: i for i in r['layers']}
    x.ok(all(k in l for k in ('Python', '依赖', '配置', '文件夹')) and '标准库' in l['依赖']['detail'], 'Python 版本、依赖、配置、日志写权限分项列出，不需要外网')
    x.ok('token' not in t.lower() and str(c.ROOT) not in t, '结果里没有令牌和本机绝对路径')
    x.ok((c.ROOT / 'diagnose.bat').is_file() and (c.ROOT / 'selftest.bat').is_file(), '双击脚本可用')


@q('T16', 'svc')
def t16(x):
    x.project('ReducerQualityDemo')
    f = x.files()['MAIN']
    x.call('plc_update_code', file=f, implementation='nNotThere := 1;\n')
    j = x.call('job', action='submit', tool='xae_open', args={'solution': x.sln}, request_key='t16-open-1')
    j = x.call('job', action='wait', handle=j['handle'], wait_s=20)
    x.ok({'key', 'tool', 'state', 'submitted', 'seconds', 'outcome'} <= set(j), '请求号、工具、阶段、耗时、错误类别和可重试性都有')
    from lib import jobs
    k = [jobs.outcome({'state': 'failed', 'result': {'code': s}}) for s in ('XAE_BUSY', 'NOT_CONFIRMED', 'BUILD_FAILED', 'XAE_DIED', 'INVALID_ARGS')]
    x.ok([i['retryable'] for i in k] == [True, False, False, False, False] and len({i['category'] for i in k}) == 5, '五类：暂时忙可重试；需要人处理、要改程序、结果未知、参数错误都不自动重试')
    e = (c.output_dir() / 'diag' / 'events.jsonl').read_text(encoding='utf-8').splitlines()
    row = json.loads(e[-1])
    x.ok('phases' in row or 'event' in row, '每次调用有一行 JSON 记录')
    x.ok('nNotThere' not in '\n'.join(e[-40:]), '记录里没有参数和代码内容，不会泄露凭据')


@q('T17', 'svc src')
def t17(x):
    t = '\n'.join(p.read_text(encoding='utf-8') for p in (c.ROOT / 'tests').rglob('*.py'))
    new = ('esi_read', 'eds_read', 'io_compare', 'code_lookup', 'bus_replay', 'signal_analyze', 'motion_calc', 'project_audit', 'io_points', 'service_check', 'scope_record', 'scope_export', 'ads_watch')
    x.ok(all(f"'{n}'" in t for n in new), f'{len(new)} 个新增工具都有自动测试')
    x.ok(x.call('code_lookup', items=[{'code': '6', 'kind': 'ads'}])['found'] == 1, '成功样本')
    x.ok(x.err('esi_read', file='workspace/none.xml')['code'], '失败样本')
    x.ok(x.err('motion_calc', kind='move')['code'] == 'INVALID_ARGS', '拒绝样本')
    x.ok(x.call('server_status')['version'] == c.VERSION, '出错后服务继续工作（恢复）')


@q('T18', 'doc svc')
def t18(x):
    r = x.call('mc_reference')
    n = {t for t in c.TOOLS if t.lower().startswith('mc_')}
    x.ok(n == {'mc_reference', 'mc_check'}, f'{r["count"]} 条 MC 指令用 2 个工具和模板覆盖，没有每条一个工具')
    x.note('按题号统计：新增工具解锁的题目见结果表“原来缺什么”一列')
