"""Selftest part 11: the eleven points reported after 3.8 ran on a real XAE. The texts of the build output are copied from that report;
everything else (process image that looks empty, XAE that exits) is simulated the way the report describes it."""
import os, re, time
import common as c
from pathlib import Path
from lib import diag, fs, links, loadcheck, plcproj, visu as visu_lib
from tools import automation, visu
from tools.automation import BRIDGE
from check_v3 import Kit

REAL = ('Build complete -- 0 errors, 0 warnings : ready for download!\n========== 生成: 成功或最新 2 个，失败 0 个，跳过 0 个 ==========\n'
        '========== 生成 开始于 13:20，并花费了 05.123 秒 ==========\n')
GOOD = {'failed_projects': 0, 'counts': {'error': 0, 'warning': 0, 'message': 0}, 'items': [], 'list_readable': True}


def verdicts(k):
    k.t.section('v3.9 第 1 条：编译结论')
    v = lambda **a: automation.verdict(dict(GOOD, **a))
    got, _, s = v(output=REAL)
    k.ok(got == 'SUCCESS' and s['succeeded'] == 2 and s['failed'] == 0 and s['skipped'] == 0 and s['includes_up_to_date'] and s['plc']['errors'] == 0, 'the reported output is a success, with its summary')
    for text, want in (('========== Build: 2 succeeded or up-to-date, 0 failed, 0 skipped ==========', (2, 0, 0, 0)), ('========== Build: 1 succeeded, 0 failed, 3 up-to-date, 0 skipped ==========', (1, 0, 3, 0)),
                       ('========== 生成: 成功 1 个，失败 2 个，最新 3 个，跳过 4 个 ==========', (1, 2, 3, 4)), ('========== 全部重新生成: 成功 2 个，失败 0 个，跳过 0 个 ==========', (2, 0, 0, 0)),
                       ('========== Erstellen: 1 erfolgreich, 0 fehlerhaft, 2 aktuell, 0 übersprungen ==========', (1, 0, 2, 0))):
        s = automation.summary_of(text)
        k.ok(s and tuple(s[x] for x in ('succeeded', 'failed', 'up_to_date', 'skipped')) == want, 'summary: ' + text.strip('= '))
    k.ok(automation.summary_of('========== 生成 开始于 13:20，并花费了 05.123 秒 ==========\n========== Build started at 13:20 and took 05.123 seconds ==========') is None, 'start time and duration are not a summary')
    k.ok(v(output='========== 生成: 成功或最新 1 个，失败 1 个，跳过 0 个 ==========', failed_projects=1)[0] == 'FAILED', 'a failed project is a failure')
    k.ok(v(output='Build complete -- 3 errors, 0 warnings\n' + REAL.split('\n')[1])[0] == 'FAILED', 'errors counted by the PLC compiler are a failure')
    k.ok(v(output='Build complete -- 0 errors, 1 warnings : ready for download!')[0] == 'SUCCESS' and v(output='')[0] == 'UNKNOWN' and v(output='Build complete -- 0 errors, 0 warnings', list_readable=False)[0] == 'UNKNOWN', 'without a summary only complete evidence is a success')


def builds(k, sln):
    k.t.section('v3.9 第 1、9、11 条：编译')
    k.fresh(3)
    k.call('xae_open', solution=sln)
    BRIDGE.call('fake_setup', {'say': {'output': REAL}})
    r = k.call('xae_build')
    k.ok(r['success'] and r['verdict'] == 'SUCCESS' and r['summary']['succeeded'] == 2, 'xae_build says success and gives the summary')
    old = {'level': 'warning', 'text': 'C0001: old one', 'file': '', 'line': 1, 'project': 'PLC1'}
    new = {'level': 'warning', 'text': 'C0002: new one', 'file': '', 'line': 2, 'project': 'PLC1'}
    BRIDGE.call('fake_setup', {'extra': [old, new], 'say': {'before': {'items': [old, new]}, 'output': 'warning C0002: new one\n' + REAL}})
    r = k.call('xae_build', force=True)
    by = {i['text']: i for i in r['items']}
    k.ok(by[old['text']]['seen_before_build'] and not by[new['text']]['seen_before_build'], 'an item that this build reports itself is not old')
    k.ok(by[old['text']]['same_as_last_build'] is False and k.call('xae_build', force=True)['items'][0]['same_as_last_build'], 'compared with the last build')
    BRIDGE.call('fake_setup', {'extra': [], 'say': {}})
    r = k.call('xae_build', plc='PLC1')
    one = [x for x in BRIDGE.call('fake_log')['log'] if x[0] == 'build_one'][0]
    k.ok(r['success'] and r['only'].endswith('PLC1.plcproj') and one[1].endswith('PLC1.plcproj') and one[2] == 'Release|TwinCAT RT (x64)', 'one PLC alone, for the current platform')
    k.ok(k.err('xae_build', plc='Nope')['candidates'] == ['PLC1'], 'a wrong name lists the PLCs')


def linking(k):
    k.t.section('v3.9 第 2、3、10 条：轴链接、看起来为空的节点、整体结构')
    k.fresh(3)
    r = k.call('motion_project', name='V39', axes=[{}, {}])
    sln = r['project']
    k.ok(r['result'] == 'DONE', 'a project with two axes')
    inst = 'TIPC^PLC1^PLC1 Instance'
    BRIDGE.call('fake_setup', {'lazy': True, 'links': []})
    k.ok(k.call('xae_tree', path=inst)['child_count'] == 0, 'the instance looks empty, as reported')
    r = k.call('nc_axis_link', axis='Axis 1', plc_variable='GVL_Axis.stAxis1')
    k.ok(r['result'] == 'LINKED' and len(r['plc_links']) == 2, 'nc_axis_link finds the variables all the same')
    r = k.call('xae_tree', paths=[inst + '^PlcTask Inputs^GVL_Axis.stAxis1.NcToPlc', inst + '^PlcTask Inputs^GVL_Axis.nope'])
    k.ok(r['found'] == 1 and r['not_found'], 'many paths in one request')
    n = k.n('opens')
    k.call('xae_tree', path=inst, refresh=True)
    k.ok(k.n('opens') == n + 1, 'refresh loads the solution again')
    BRIDGE.call('fake_setup', {'lazy': True, 'links': []})
    r = k.call('xae_link', a='TINC^NC-Task 1 SAF^Axes^Axis 2', b=inst + '^PlcTask Inputs^GVL_Axis.stAxis2')
    k.ok(r['linked'] and len(r['plc_links']) == 2, 'xae_link takes a whole axis and a whole AXIS_REF')
    BRIDGE.call('fake_setup', {'links': [], 'no_struct': True})
    r = k.call('nc_axis_link', axis='Axis 1', plc_variable='GVL_Axis.stAxis1')
    k.ok(r['result'] == 'LINKED' and k.call('xae_mapping')['total'] == 2, 'structures refused by LinkVariables are written as TwinCAT stores them')
    keep = [f'{inst}^PlcTask Outputs^GVL.x', 'TIID^D^Out']
    k.fault('mapping_loses')
    BRIDGE.call('fake_setup', {'links': [keep]})
    e = k.err('nc_axis_link', axis='Axis 1', plc_variable='GVL_Axis.stAxis1')
    k.ok(e['code'] and e.get('lost_links'), 'a link that disappears is an error')
    k.clear_fault()
    k.call('xae_open', solution=sln, force=True)
    a, b = (f'{inst}^PlcTask Inputs^GVL_Axis.stAxis1.NcToPlc', 'TINC^NC-Task 1 SAF^Axes^Axis 1^Outputs^ToPlc')
    a2, b2 = (f'{inst}^PlcTask Outputs^GVL_Axis.stAxis1.PlcToNc', 'TINC^NC-Task 1 SAF^Axes^Axis 1^Inputs^FromPlc')
    BRIDGE.call('fake_setup', {'links': [], 'no_struct': True, 'no_import': True, 'tree': {a: ['AxisId', 'ActPos'], b: ['AxisId', 'ActPos'], a2: ['Ctrl'], b2: ['Ctrl']}})
    r = k.call('nc_axis_link', axis='Axis 1', plc_variable='GVL_Axis.stAxis1')
    k.ok(r['result'] == 'LINKED' and k.call('xae_mapping')['total'] == 3, 'member by member as the last way')
    BRIDGE.call('fake_setup', {'links': [], 'tree': {b: ['AxisId', 'Other']}})
    k.ok(k.err('nc_axis_link', axis='Axis 1', plc_variable='GVL_Axis.stAxis1')['code'] == 'XAE_FAILED' and k.call('xae_mapping')['total'] == 0, 'different members: nothing is linked by halves')
    x = links.build([(a, b)])
    k.ok(links.parse(x) == [(a, b)], 'the written form reads back')
    return sln


def crash(k, sln):
    k.t.section('v3.9 第 4、5 条：XAE 退出、取消任务')
    k.fresh(3)
    k.call('xae_open', solution=sln)
    k.fault('crash')
    t = time.time()
    e = k.err('xae_build')
    k.ok(e['code'] == 'XAE_DIED' and time.time() - t < 8, 'XAE exits during a build: reported within seconds')
    st = k.call('xae_status')
    k.ok(not st['started'], 'xae_status no longer says started')
    r = k.call('xae_start')
    k.ok(r['pid'] and not r['reused'] and k.n('launches') == 2, 'xae_start opens a new one without new=true')
    k.call('xae_open', solution=sln)
    k.desk.close(k.call('xae_status')['pid'])
    k.ok(k.call('xae_status')['started'] is False and k.call('xae_start')['reused'] is False, 'exited while idle: same')
    k.call('xae_open', solution=sln)
    k.fault('slow')
    args = {'action': 'submit', 'tool': 'xae_build', 'args': {'clean': True}, 'request_key': 'v39-cancel-key'}
    h = k.call('job', **args)['handle']
    time.sleep(1)
    j = k.call('job', action='wait', handle=h, wait_s=0)
    k.ok(j['state'] == 'running' and j['cancellable'], 'a running job can be cancelled')
    t = time.time()
    k.call('job', action='cancel', handle=h)
    j = k.call('job', action='wait', handle=h, wait_s=5)
    k.ok(j['state'] == 'cancelled' and time.time() - t < 4, 'it ends without waiting for XAE')
    k.ok(k.call('job', **args)['handle'] == h, 'the same key is still the same job')
    time.sleep(6)
    j = k.call('job', **args, retry=True)
    k.ok(j['handle'] != h and k.call('job', action='wait', handle=j['handle'], wait_s=20)['state'] == 'done', 'retry=true does it again with the same key')
    k.ok(k.call('job', action='wait', handle=h, wait_s=0)['state'] == 'cancelled', 'the first attempt keeps its result')


def resume(k):
    k.t.section('v3.9 第 6 条：从某步继续')
    k.fresh(3)
    axes = [{}]
    r = k.call('motion_project', name='V39r', axes=axes)
    sln = r['project']
    r = k.call('motion_project', project=sln, axes=axes)
    s = {x['step']: x for x in r['steps']}
    k.ok(s['检查代码、MC 引脚和画面']['detail']['unchanged'] and s['离线仿真测试']['detail']['unchanged'] and s['第一次编译']['detail']['unchanged'], 'unchanged: checks, tests and the first build are not done twice')
    BRIDGE.call('fake_setup', {'say': {'output': 'something else\n'}})
    e = k.err('motion_project', project=sln, axes=axes, overwrite=True)
    k.ok(e['failed_step'] == '清理后重新编译' and next(x for x in e['steps'] if x['step'] == '第一次编译')['detail']['verdict'] == 'UNKNOWN', 'an unclear first build goes on, an unclear last build does not')
    BRIDGE.call('fake_setup', {'say': {}})
    n = k.n('builds')
    r = k.call('motion_project', project=sln, axes=axes, start_at='final')
    names = [x['step'] for x in r['steps']]
    k.ok(r['result'] == 'DONE' and '第一次编译' not in names and '写入程序、画面和 Scope' not in names and names[-2:] == ['清理后重新编译', '读回链接并保存'] and k.n('builds') == n + 1, 'start_at=final: only the last build and the reading back')
    k.ok(k.call('motion_project', project=sln, axes=axes, start_at='bind')['result'] == 'DONE', 'start_at=bind')
    k.ok(k.err('motion_project', project=sln, axes=[{'name': 'Nope'}], start_at='final')['code'] == 'OBJECT_NOT_FOUND', 'an axis that was never made is not skipped over')
    k.ok(k.err('motion_project', name='V39q', start_at='final')['code'] == 'INVALID_ARGS', 'not for a new project')
    f = 'workspace/V39r/DemoMachine/PLC1/POUs/Motion/NC/PRG_Nc.TcPOU'
    good = k.call('plc_read', file=f)['implementation']
    k.call('plc_update_code', file=f, implementation=good + '\nnUnknown := 1;\n')
    k.ok(k.err('motion_project', project=sln, axes=axes)['code'] == 'CHECK_FAILED', 'a changed file is checked again')


def pages(k):
    k.t.section('v3.9 第 7、8 条：VisuDialogs、客户端起始画面')
    k.fresh(3)
    k.call('project_checkout', source='DemoMachine', name='V39p')
    pp = 'workspace/V39p/DemoMachine/PLC1/PLC1.plcproj'
    k.call('visu_write', project=pp, name='VISU_A', elements=[{'type': 'Label', 'x': 0, 'y': 0, 'width': 80, 'height': 20, 'text': 'a'}])
    libs = [l for l in plcproj.info(fs.load(pp)[0])['libraries'] if l['name'] == 'VisuDialogs']
    k.ok(len(libs) == 1, 'VisuDialogs comes with the first page')
    text, _, info = fs.load(pp, meta=True)
    fs.save(pp, plcproj.remove_library(text, 'VisuDialogs'), info)
    k.ok(any('VisuDialogs' in i['message'] and i['level'] == 'error' for i in k.call('visu_check', project=pp)['issues']), 'visu_check says when it is missing')
    k.ok(visu.ensure_dialogs(pp) and not visu.ensure_dialogs(pp), 'a project made earlier gets it once')
    mgr = 'workspace/V39p/DemoMachine/PLC1/Visualization Manager.TcVMO'
    text, _, info = fs.load(mgr, meta=True)
    client = '<TargetVisu Name="TargetVisualization" Id="{0}"><o><v n="StartVisu">""</v><n n="StartVisuPath" /><v n="Other">1</v></o></TargetVisu>'
    t, done, without = visu.client_start(text + client, 'VISU_A')
    k.ok('<v n="StartVisu">"VISU_A"</v>' in t and '<v n="Other">1</v>' in t and done[0]['client'] == 'TargetVisu' and not without and t.startswith(text), 'the start page of the client is set, nothing else')
    t, done, without = visu.client_start('<WebVisu Name="W"><v n="Scale">1</v></WebVisu>', 'VISU_A')
    k.ok(not done and without == [{'client': 'WebVisu', 'settings': ['Scale']}], 'a client without such a setting is reported, not changed')


def preview(k):
    k.t.section('v3.9 第 12 条：预览代入 Frame 参数')
    k.fresh(3)
    k.call('project_checkout', source='DemoMachine', name='V39v')
    pp = 'workspace/V39v/DemoMachine/PLC1/PLC1.plcproj'
    k.call('motion_template', project=pp, axes=2)
    r = k.call('visu_preview', project=pp, name='Visu_Axis1', svg=True)
    rows = r['frames']['Visu_Axis1']
    names = [x['shows'][0] for x in rows]
    k.ok(len(rows) == 32 and len(set(names)) == 32 and 'MC_Power' in names and 'MC_MoveAbsolute' in names, '32 frames, 32 different instructions')
    k.ok('sName' not in re.sub(r'<title>.*?</title>', '', r['svg']) and '>MC_Power<' in r['svg'] and 'GVL_Motion.stCmd1.Power.sName' in r['svg'], 'the picture shows the name, the tip the whole path')
    r = k.call('visu_preview', project=pp, name='Visu_Axis2', svg=True)
    k.ok('GVL_Motion.stCmd2.Power.bExecute' in r['svg'] or 'GVL_Motion.stCmd2.Power.sName' in r['svg'], 'axis 2 shows its own variables')
    k.ok(visu_lib.through("CONCAT('stCmd', stCmd.sName) = x.stCmd", {'STCMD': 'G.a[1]'}) == "CONCAT('stCmd', G.a[1].sName) = x.stCmd", 'only the interface name itself is replaced')
    gvl = next(x for x in (fs.AREAS['workspace'] / 'V39v').rglob('*.TcDUT') if "'MC_Power'" in x.read_text(encoding='utf-8-sig'))
    gvl.write_text(gvl.read_text(encoding='utf-8-sig').replace("(sName := 'MC_Power')", "(sName := '')"), encoding='utf-8')
    r = k.call('visu_preview', project=pp, name='Visu_Axis1', svg=True)
    k.ok('>‹GVL_Motion.stCmd1.Power.sName›<' in r['svg'], 'without a start value the whole path is shown')


def chinese(k):
    k.t.section('v3.9.1 中文乱码、灯不显示')
    k.fresh(3)
    k.call('project_checkout', source='DemoMachine', name='V39c')
    pp = 'workspace/V39c/DemoMachine/PLC1/PLC1.plcproj'
    k.call('motion_template', project=pp, axes=2)
    vis = list((fs.AREAS['workspace'] / 'V39c').rglob('*.TcVIS'))
    read = lambda f: f.read_text(encoding='utf-8-sig')
    k.ok(len(vis) > 5 and not any('"Value-' in read(f) for f in vis) and any('"Element-Lamp-Lamp1-Green"' in read(f) for f in vis), 'lamps carry the style name that real projects use')
    pages_ = [visu_lib.Page(read(f)) for f in vis]
    k.ok(sum(bool(visu_lib.CJK.search(e.get(visu_lib.TEXT) or '')) for p in pages_ for e in p.elements) > 50 and not any(visu_lib.needs_chinese(e) for p in pages_ for e in p.elements),
         'every Chinese text on every page has a font with a Chinese script')
    en = next(e for p in pages_ for e in p.elements if e.type == 'Button' and e.get(visu_lib.TEXT) == '%s')
    k.ok('"Arial"' in en.text and 'ScriptIdentification">0<' in en.text, 'other texts keep their font')
    one = next(f for f in vis if f.stem == 'VF_McButton')
    want = read(one)
    broken = want.replace('Element-Lamp-Lamp1-', 'Value-').replace('"Microsoft YaHei"', '"Arial"').replace('ScriptIdentification">134<', 'ScriptIdentification">0<')
    one.write_bytes(b'\xef\xbb\xbf' + broken.replace('\n', '\r\n').encode())
    k.ok(any('样式名' in i['message'] and i['level'] == 'error' for i in k.call('visu_check', project=pp)['issues']), 'visu_check finds pages of 3.9')
    r = k.call('visu_manager', project=pp, repair=True)
    k.ok(r['repaired'] == {'VF_McButton': {'style': 4, 'font': 4}} and visu_lib.Page(read(one)).render() == visu_lib.Page(want).render(), 'repair gives the same page as a new one')
    k.ok(k.call('visu_manager', project=pp, repair=True)['repaired'] == {}, 'nothing to do the second time')
    k.call('visu_write', project=pp, name='V_Cn', elements=[{'type': 'Label', 'x': 0, 'y': 0, 'width': 80, 'height': 20, 'text': 'abc'}, {'type': 'Button', 'x': 0, 'y': 30, 'width': 80, 'height': 20, 'text': '启动', 'font_name': 'SimSun', 'bold': True}])
    f = next((fs.AREAS['workspace'] / 'V39c').rglob('V_Cn.TcVIS'))
    a, b = visu_lib.Page(read(f)).elements
    k.ok('"SimSun"' in b.text and 'ScriptIdentification">134<' in b.text and 'n="FontStyle">1<' in b.text, 'visu_write: a chosen font stays')
    k.call('visu_edit', project=pp, name='V_Cn', update=[{'id': a.id, 'text': '停止'}])
    a, b = visu_lib.Page(read(f)).elements
    k.ok(not visu_lib.needs_chinese(a) and 'Microsoft YaHei' in a.text, 'visu_edit: a text that becomes Chinese gets the font')
    k.ok(any('Unicode' in i['message'] and i['level'] == 'warning' for i in k.call('visu_check', project=pp)['issues']), 'visu_check says how to switch on Unicode')
    old = fs.load(pp)[0]
    r = k.call('visu_manager', project=pp, unicode=True)['unicode']
    k.ok(r['result'] == 'USER_ACTION' and 'Use Unicode strings' in r['steps'] and fs.load(pp)[0] == old, 'manager not switched on in XAE: nothing is changed, the steps are given')
    mgr = next((fs.AREAS['workspace'] / 'V39c').rglob('*.TcVMO'))
    mgr.write_text(read(mgr).replace('t="UnicodeSupport">Undefined<', 't="UnicodeSupport">SomethingOn<'), encoding='utf-8')
    k.ok(any('不一致' in i['message'] for i in k.call('visu_check', project=pp)['issues']), 'only one of the two places is an error')
    r = k.call('visu_manager', project=pp, unicode=True)['unicode']
    k.ok(r['result'] == 'DONE' and r['define'] and 'VISU_USEWSTRING' in fs.load(pp)[0] and not any('Unicode' in i['message'] for i in k.call('visu_check', project=pp)['issues']), 'the compiler define is added')
    new = fs.load(pp)[0]
    k.call('visu_manager', project=pp, unicode=True)
    k.ok(fs.load(pp)[0] == new, 'again: added once')


def loading(k):
    k.t.section('v3.9.2 XAE 加载工程失败：早发现、自动恢复、说清原因')
    k.fresh(3)
    k.call('project_checkout', source='DemoMachine', name='V39L')
    sln, ws = 'workspace/V39L/DemoMachine.sln', fs.AREAS['workspace'] / 'V39L'
    broken = Path(os.environ['FAKE_XAE_ROT'] + '.broken')
    k.call('xae_open', solution=sln)
    first = k.call('xae_status')['pid']
    (ws / '.vs').mkdir()
    (ws / '.vs' / 'x.suo').write_text('cache')
    k.call('plc_update_code', file='workspace/V39L/DemoMachine/PLC1/POUs/MAIN.TcPOU', implementation='bNew := TRUE;')
    broken.write_text('1')
    r = k.call('xae_open', solution=sln, force=True)
    k.ok('同一个 XAE' in r['recovered']['how'] and r['recovered']['moved_cache'] == ['.vs'] and k.n('launches') == 1, 'the project does not load: again in the same XAE')
    asked = []
    hook, c.CONFIRM_HOOK = c.CONFIRM_HOOK, lambda t, x: asked.append(t) or False
    c.settings()['xae']['auto_restart'] = False
    broken.write_text('2')
    e = k.err('xae_open', solution=sln, force=True)
    k.ok(asked == ['重新启动 XAE'] and e['restart_xae'].startswith('没有重新启动') and k.n('launches') == 1 and k.call('xae_status')['pid'] == first, 'No at the machine: XAE is not restarted')
    c.CONFIRM_HOOK = lambda t, x: asked.append(t) or True
    broken.write_text('2')
    r = k.call('xae_open', solution=sln, force=True)
    now = [x for x in k.desk.rows()]
    c.settings()['xae']['auto_restart'] = True
    k.ok(asked[-1] == '重新启动 XAE' and r['recovered']['how'] == '重新启动 XAE 后再打开' and len(now) == 1 and k.n('launches') == 2, 'the project does not load: one fresh XAE replaces the broken one')
    k.ok(not (ws / '.vs').exists(), 'the cache of XAE is moved away')
    k.ok(any(e['event'] == 'xae_progress' for e in diag.events()), 'a long load says what it is doing')
    k.ok(k.call('xae_build', force=True)['verdict'] in ('SUCCESS', 'FAILED'), 'work goes on in the new XAE')
    time.sleep(0.05)
    f = ws / 'DemoMachine' / 'PLC1' / 'POUs' / 'MAIN.TcPOU'
    f.write_bytes(f.read_bytes() + b'\r\n')
    broken.write_text('3')
    e = k.err('xae_open', solution=sln, force=True)
    k.ok(e['code'] == 'PROJECT_LOAD_FAILED' and len(e['tries']) == 3 and e['tries'][1]['detail']['plain'] and '未将对象引用' in e['tries'][1]['detail']['output'], 'three times: an error with the words of XAE')
    k.ok(e['changed_since_last_load'] == ['DemoMachine/PLC1/POUs/MAIN.TcPOU'] and 'workspace_undo' in e['hint'], 'the files changed since the last good load are named')
    n = k.n('launches')
    e = k.err('xae_open', solution=sln)
    k.ok(e['code'] == 'PROJECT_LOAD_FAILED' and '没有再等' in e['error'] and k.n('launches') == n, 'the same files again: answered at once')
    r = k.call('xae_open', solution=sln, force=True)
    k.ok(r['load_mode'] in ('reload', 'open') and not r.get('recovered'), 'force tries again')
    # a solution that is open while its project never loaded is not taken for a good one
    BRIDGE.call('fake_setup', {'dead': True})
    r = k.call('xae_open', solution=sln)
    k.ok(r['load_mode'] == 'open' and BRIDGE.call('status')['project_loaded'], 'open without its project: loaded again')
    c.CONFIRM_HOOK = hook
    # the XAE of the user is never closed
    k.fresh(3)
    path = str(fs.resolve(sln)[1])
    k.desk.add(701, path)
    broken.write_text('1')
    r = k.call('xae_open', solution=sln, force=True)
    k.ok('同一个 XAE' in r['recovered']['how'] and [x['pid'] for x in k.desk.rows()] == [701] and k.n('launches') == 0, "the user's XAE stays, only the solution is opened again")
    k.t.section('v3.9.2 加载前检查文件')
    k.fresh(3)
    ts = ws / 'DemoMachine' / 'DemoMachine.tsproj'
    good = ts.read_bytes()
    ts.write_bytes(good.replace(b'</Plc>', b''))
    e = k.err('xae_open', solution=sln)
    k.ok(e['code'] == 'PROJECT_FILE_BROKEN' and e['problems'][0]['file'].endswith('DemoMachine.tsproj') and k.n('opens') == 0, 'a broken .tsproj is found before XAE is asked')
    ts.write_bytes(good)
    pp = ws / 'DemoMachine' / 'PLC1' / 'PLC1.plcproj'
    pp.rename(pp.with_suffix('.x'))
    k.ok(k.err('xae_open', solution=sln)['code'] == 'PROJECT_FILE_BROKEN', 'a missing .plcproj too')
    pp.with_suffix('.x').rename(pp)
    gvl = ws / 'DemoMachine' / 'PLC1' / 'GVLs' / 'GVL_IO.TcGVL'
    text = gvl.read_bytes()
    gvl.write_bytes(b'')
    k.ok([i['blocks'] for i in loadcheck.check(sln)] == [False], 'an empty object is named but does not stop')
    gvl.write_bytes(text)
    k.ok(loadcheck.check(sln) == [], 'nothing to say about a good project')


def run(t, s):
    k = Kit(t, s)
    k.t.ANSWER['yes'] = True
    only = os.environ.get('TCMCP_SECTION')           # one group while working on it
    if only:
        return globals()[only](k)
    verdicts(k)
    k.fresh(3)
    k.call('project_checkout', source='DemoMachine', name='V39b')
    builds(k, 'workspace/V39b/DemoMachine.sln')
    sln = linking(k)
    crash(k, sln)
    resume(k)
    pages(k)
    preview(k)
    chinese(k)
    loading(k)
