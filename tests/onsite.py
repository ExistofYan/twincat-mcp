"""On-site acceptance with the real TwinCAT XAE, started by a person with onsite_check.bat.

It opens (or reuses) one XAE window, creates its own test project in workspace/ and measures what a simulator
cannot show: windows, processes, real compilations. It never activates, logs in, downloads or writes to a PLC.
Results go to output/reports/onsite_<time>/ and say where they came from; nothing is marked passed by default.
"""
import http.client, json, os, sys, threading, time

sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[1] / 'server'))
import common as c
from lib import diag, fs, offline, tcobj, winobs
from tools import analysis, automation, edit, engineering, fast, generate, jobs, mapping, parts, projects, repair, system, visu, workspace  # noqa: F401  (registers the tools used here)
from transport.http_mcp import Service

SOURCE = 'projects/JointSampleDemo/JointSampleDemo/PLC1/'
KINDS = {'DUTs/E_SampleQuality.TcDUT': 'ENUM', 'DUTs/ST_JointSample.TcDUT': 'STRUCT', 'DUTs/ST_JointEvent.TcDUT': 'STRUCT',
         'POUs/FB_JointSample.TcPOU': 'FUNCTION_BLOCK', 'GVLs/GVL_Joint.TcGVL': 'GVL'}
BAD = ('GoodCount := GoodCount + 1;', 'GoodCount := GodCount + 1;')


def problems(build, n):
    return [str(e.get('text'))[:160] for e in build.get('items') or [] if e.get('level') == 'error'][:n]


class Client:
    def __init__(self):
        self.service = None
        self.connect()

    def connect(self):
        """A new service on a free port of this computer, reachable from this computer only."""
        if self.service:
            self.service.shutdown()
            self.service.server_close()
        self.service = Service(('127.0.0.1', 0), '127.0.0.1')
        threading.Thread(target=self.service.serve_forever, daemon=True).start()

    def call(self, _tool, **args):
        con = http.client.HTTPConnection(*self.service.server_address[:2], timeout=330)
        try:
            con.request('POST', '/mcp', json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {"name": _tool, "arguments": args}}),
                        {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'})
            r = json.loads(con.getresponse().read())
        finally:
            con.close()
        if 'error' in r:
            raise RuntimeError(f'{_tool}：{r["error"]}')
        out = json.loads(r['result']['content'][0]['text'])
        if r['result'].get('isError'):
            raise RuntimeError(f'{_tool}：{out.get("code")} {out.get("error")}（{out.get("hint", "")}）')
        return out


class Run:
    def __init__(self, idle_s):
        self.idle_s, self.rows, self.client, self.name = idle_s, [], Client(), 'Onsite_' + time.strftime('%m%d_%H%M%S')

    def note(self, title, ok, detail, seconds=None):
        """ok: True, False, or None when this computer could not show it."""
        self.rows.append({'check': title, 'result': {True: '通过', False: '不通过', None: '无法判断'}[ok], 'detail': detail, 'seconds': seconds})
        print(f'  {self.rows[-1]["result"]}  {title}：{detail}' + (f'（{seconds} 秒）' if seconds is not None else ''), flush=True)

    def windows(self):
        rows = winobs.observe(automation.managed_pids())
        return None if rows is None else {r['pid']: r['state'] for r in rows}

    def same(self, title, before):
        now = self.windows()
        self.note(title, None if now is None or before is None else set(now) == set(before) and now.get(self.pid) in ('visible', 'minimized'),
                  '看不到窗口信息' if now is None else f'XAE 进程 {sorted(now)}，本次使用的窗口 {now.get(self.pid, "已消失")}')

    def timed(self, _tool, **args):
        t = time.monotonic()
        r = self.client.call(_tool, **args)
        return r, round(time.monotonic() - t, 1)

    def objects(self):
        out = []
        for file, kind in KINDS.items():
            o = tcobj.parse(fs.load(SOURCE[len('projects/'):] + file)[0])
            out.append({'op': 'write', 'kind': kind, 'name': o['name'], 'declaration': o['declaration'], 'implementation': (o.get('implementation') or {}).get('text', '')})
        m = tcobj.parse(fs.load(SOURCE[len('projects/'):] + 'POUs/MAIN.TcPOU')[0])
        return out + [{'op': 'update', 'name': 'MAIN', 'declaration': m['declaration'], 'implementation': m['implementation']['text']}]

    def main(self):
        first = self.windows()
        r, s = self.timed('tc_new_project', name=self.name)
        sln = r['solution_rel']
        self.pid = (automation._record() or {}).get('pid')
        now = self.windows()
        new = None if now is None or first is None else set(now) - set(first)
        self.note('打开工程只用一个 XAE', None if new is None else len(new) <= 1 and self.pid in now, '看不到窗口信息' if new is None else ('复用已打开的窗口' if not new else f'新开 {len(new)} 个'), s)

        t = time.monotonic()
        for i in range(20):
            self.client.call('xae_status') if i % 2 else self.client.call('xae_tree', path='TIPC')
        self.note('连续 20 次读取', True, '全部返回', round(time.monotonic() - t, 1))
        self.same('读取后窗口不变', now)

        verdicts = []
        for _ in range(3):
            b, s = self.timed('xae_build', clean=True)
            verdicts.append(b['verdict'])
            self.evidence = b['evidence']
            self.note('重新编译', b['success'], f'{b["verdict"]}，{b["verdict_reason"]}；证据 {b["evidence"]}', s)
        self.same('3 次编译后窗口不变', now)

        r, s = self.timed('plc_change', project=sln, changes=self.objects())
        b = r['build']
        self.note('样本检查程序编译', b['success'], f'{b["verdict"]}，错误 {b.get("counts", {}).get("error", 0)} 个；证据 {b["evidence"]}；载入方式 {b.get("load_mode")}', s)
        fb = next(x['file'] for x in r['applied'] if x.get('file', '').endswith('FB_JointSample.TcPOU'))
        good = self.client.call('plc_read', file=fb)['implementation']
        if b['success'] and good.count(BAD[0]) == 1:
            self.client.call('plc_update_code', file=fb, implementation=good.replace(*BAD))
            r, s = self.timed('plc_autofix', project=sln)
            fixed = r['status'] == 'FIXED' and self.client.call('plc_read', file=fb)['implementation'] == good
            self.note('一个拼写错误自动修复', fixed, f'{r["status"]}，{len(r["rounds"])} 轮；证据 {r["evidence"]}', s)
        else:
            self.note('一个拼写错误自动修复', None, '程序没有编译成功，这一步没有做')

        automation.BRIDGE.stop()                 # the service goes away and comes back; XAE is left alone
        c.DIRTY.clear()
        c.STATE.update(changed_at=0.0, xae_changed_at=0.0, build=None, solution=None, opened_at=0.0, xae_closed=False)
        self.client.connect()
        r, s = self.timed('xae_open', solution=sln)
        self.note('服务重启后重连', r.get('load_mode') == 'none', '工程没有重新加载' if r.get('load_mode') == 'none' else f'重新加载了工程（{r.get("load_mode")}）', s)
        self.same('重连后窗口不变', now)

        print(f'  空闲观察 {self.idle_s} 秒，请不要操作 XAE 窗口…', flush=True)
        mark, end, states = len(diag.events(limit=10000)), time.monotonic() + self.idle_s, set()
        while time.monotonic() < end:
            w = self.windows()
            states.add(None if w is None else w.get(self.pid, 'gone'))
            time.sleep(min(2, max(0, end - time.monotonic())))
        moved = [e['event'] for e in diag.events(limit=10000)[mark:] if e['event'].startswith(('window_', 'xae_'))]
        self.note(f'空闲 {self.idle_s} 秒', None if states <= {None} else len(states) == 1 and not moved and states <= {'visible', 'minimized'}, f'窗口状态 {sorted(map(str, states))}，变化 {moved or "无"}')
        self.same('空闲后窗口不变', now)

        # version 3.1: does this TwinCAT accept generated pages and compile the code templates
        r = self.client.call('visu_generate', project=sln, source='FB_JointSample', name='Visu_Sample')
        self.client.call('plc_write_object', project=sln, kind='GVL', name='GVL_Check', declaration='VAR_GLOBAL\n    bLamp : BOOL;\n    fValue : LREAL := 25;\nEND_VAR\n')
        self.client.call('visu_write', project=sln, name='Visu_Start', elements=[
            {'type': 'Label', 'x': 20, 'y': 20, 'text': '可视化验收'}, {'type': 'Lamp', 'x': 20, 'y': 60, 'variable': 'GVL_Check.bLamp'},
            {'type': 'Button', 'x': 120, 'y': 60, 'text': '翻转', 'toggle_variable': 'GVL_Check.bLamp'},
            {'type': 'Meter180', 'x': 20, 'y': 150, 'variable': 'GVL_Check.fValue'}, {'type': 'TextField', 'x': 320, 'y': 60, 'text': '%.1f', 'text_variable': 'GVL_Check.fValue'}])
        self.client.call('visu_manager', project=sln, start_visu='Visu_Start')
        self.client.call('xae_open', solution=sln)
        b, s = self.timed('xae_build', clean=True)
        err = problems(b, 3)
        self.note('生成的可视化画面能编译', b['success'], f'{b["verdict"]}；画面 Visu_Sample、Visu_Start；证据 {b["evidence"]}' + ('；' + '；'.join(err) if err else ''), s)
        kinds = [k for k, v in generate.SNIPPETS.items() if 'TcUnit' not in v['libraries']]
        libs = str(self.client.call('plc_library', project=sln, action='list'))
        for lib in sorted({x for k in kinds for x in generate.SNIPPETS[k]['libraries']}):
            if lib not in libs:
                self.client.call('plc_library', project=sln, action='add', name=lib)
        for k in kinds:
            t = self.client.call('plc_snippet', kind=k)
            self.client.call('plc_write_object', project=sln, kind=t['kind'], name=t['name'], declaration=t['declaration'], **({'implementation': t['implementation']} if t['implementation'] else {}))
        self.client.call('xae_open', solution=sln)
        b, s = self.timed('xae_build', clean=True)
        err = problems(b, 8)
        self.note(f'{len(kinds)} 个代码模板能编译', b['success'], f'{b["verdict"]}；证据 {b["evidence"]}' + ('；' + '；'.join(err) if err else ''), s)
        self.configuration()
        self.version32(sln)
        self.version36(sln)
        self.version38(sln)
        self.version39(sln)
        self.version33(sln)
        self.same('全部步骤后窗口不变', now)

    def configuration(self):
        """The parts of the project tree that 3.1 can create. Every item is reported on its own; nothing is linked to hardware."""
        eap, can, pb = 'TIID^MCP EAP', 'TIID^MCP CAN', 'TIID^MCP PB'
        call = self.client.call

        def child(parent, name):
            return name in [n['name'] for n in call('xae_tree', path=parent)['children']]

        def helpers():
            r = call('xae_helpers')
            return not r['errors'], '全部可用' if not r['errors'] else '不可用：' + '；'.join(f'{k} {str(v)[:80]}' for k, v in r['errors'].items())

        def ethercat():
            r = call('xae_batch', steps=[{'op': 'add', 'parent': 'TIID', 'name': 'MCP EC', 'subtype': 111}, {'op': 'box', 'parent': 'TIID^MCP EC', 'name': 'MCP Term 1', 'product': 'EK1100-0000-0017'},
                                         {'op': 'box', 'parent': 'TIID^MCP EC^MCP Term 1', 'name': 'MCP Term 2', 'product': 'EL1008-0000-0017'}])
            return r['failed'] == 0 and child('TIID^MCP EC^MCP Term 1', 'MCP Term 2'), f'完成 {r["done"]} 步，失败 {r["failed"]} 步'

        def canopen():
            call('fieldbus_add', kind='canopen_master', name='MCP CAN')
            b = call('fieldbus_config', action='baudrate', path=can, kbit=250)['changes'][0]
            a = call('fieldbus_add', kind='canopen_node', name='MCP Node', parent=can, address=5)['address']
            return b['applied'] and a['applied'] and child(can, 'MCP Node'), f'波特率 {b["now"]}，节点号 {a["now"]}（{a["element"]}）'

        def profibus():
            call('fieldbus_add', kind='profibus_master', name='MCP PB')
            a = call('fieldbus_add', kind='profibus_bk3120', name='MCP Box', parent=pb, address=44)['address']
            return a['applied'] and child(pb, 'MCP Box'), f'站地址 {a["now"]}（{a["element"]}）'

        def profinet():
            call('fieldbus_add', kind='profinet_controller', name='MCP PN')
            return child('TIID', 'MCP PN'), '控制器已建立；站点需要 GSDML 文件，没有验证'

        def network():
            call('fieldbus_add', kind='eap', name='MCP EAP')
            call('fieldbus_add', kind='eap_publisher', name='MCP Pub', parent=eap)
            call('fieldbus_add', kind='variable', name='nValue', parent=eap + '^MCP Pub', data_type='INT')
            return child(eap + '^MCP Pub', 'nValue'), '发布端和一个 INT 变量'

        def variants():
            r = call('tc_variant', action='define', variants=['MCP_A', 'MCP_B'], groups=[{'name': 'MCP_G', 'members': ['MCP_A', 'MCP_B']}])
            call('tc_variant', action='select', variant='MCP_A')
            d = call('tc_variant', action='disable', variant='MCP_B', path=eap)
            return {'MCP_A', 'MCP_B'} <= set(r['variants']) and d['current'] == 'MCP_A', f'变体 {r["variants"]}，按变体禁用后当前变体 {d["current"]}'

        def libraries():
            r = call('plc_library_lock', action='list')['references']
            call('plc_library_lock', action='freeze')
            return bool(r), f'{len(r)} 个引用，已执行一次冻结'

        def analytics():
            call('tc_analytics', action='add', name='MCP_Log')
            ok = 'MCP_Log' in call('tc_analytics', action='list')['items']
            call('tc_analytics', action='delete', name='MCP_Log')
            return ok, '添加并删除一个数据记录器'

        for title, step in (('TwinCAT 接口辅助函数', helpers), ('批量建 EtherCAT 端子', ethercat), ('CANopen 主站和节点', canopen), ('PROFIBUS 主站和站点', profibus), ('PROFINET 控制器', profinet),
                            ('EAP 网络变量', network), ('工程变体', variants), ('库版本锁定', libraries), ('TcCOM 模块列表', lambda: (True, f'{call("tc_module", action="list")["count"]} 个')), ('Analytics 记录器', analytics)):
            self.step(title, step)

    def step(self, title, step):
        t = time.monotonic()
        try:
            ok, detail = step()
        except (RuntimeError, KeyError, IndexError) as e:
            ok, detail = False, f'{type(e).__name__} {e}'[:400]
        self.note(title, ok, detail, round(time.monotonic() - t, 1))

    def version32(self, sln):
        """What 3.2 added. Links go to terminals without hardware; everything stays in the test project."""
        call, coupler, ws = self.client.call, 'TIID^MCP EC^MCP Term 1', 'workspace/' + self.name
        plc = call('xae_status')['plcs'][0]['path']
        a, b = f'{plc}^{plc.split("^")[-1]} Instance^PlcTask Inputs^GVL_Link.bIn', f'{coupler}^MCP Term 2^Channel 1^Input'
        names = lambda path: [n['name'] for n in call('xae_tree', path=path).get('children') or []]
        count = lambda: call('xae_mapping')['total']

        def refused(code, _tool, **kw):
            try:
                call(_tool, **kw)
            except RuntimeError as e:
                return code in str(e)
            return False

        def silent():
            m = call('xae_status')['silent_mode']
            return not m['problem'], f'策略 {m["policy"]}，{m["problem"] or "没有问题"}'

        def error_list():
            r = call('xae_errors', level='error', max_items=5)
            return all(i['level'] == 'error' for i in r['items']), f'错误 {r["counts"]["error"]}，警告 {r["counts"]["warning"]}，系统消息 {len(r.get("system_messages") or "")} 个字符'

        def dialogs():
            r = call('xae_dialog')
            return True, f'当前 {len(r["dialogs"])} 个对话框（没有按任何按钮）'

        def patch():
            call('plc_write_object', project=sln, kind='GVL', name='GVL_Link', declaration='VAR_GLOBAL\n    bIn AT %I* : BOOL;\nEND_VAR\n')
            r = call('plc_change', project=sln, changes=[{'op': 'patch', 'name': 'GVL_Link', 'edits': [{'op': 'var', 'scope': 'VAR_GLOBAL', 'text': 'nSpare : INT;'}]},
                                                         {'op': 'patch', 'name': 'MAIN', 'edits': [{'op': 'append', 'text': 'GVL_Link.nSpare := GVL_Link.nSpare + 1;'}]}])['build']
            return r['success'], r['verdict'] + '；' + '；'.join(problems(r, 3))

        def position():
            r = call('io_add', kind='box', parent=coupler, name='MCP Term 1b', product='EL1008-0000-0017', before='MCP Term 2')
            have = names(coupler)
            return bool(r.get('placed')) and have.index('MCP Term 1b') + 1 == have.index('MCP Term 2'), '顺序 ' + '、'.join(have)

        def newest():
            r = call('io_add', kind='box', parent=coupler, name='MCP Term 3', product='EL1008-latest')
            return 'MCP Term 3' in names(coupler), '使用 ' + r['product']

        def undo():
            call('xae_delete_item', path=coupler + '^MCP Term 1b')
            gone = 'MCP Term 1b' not in names(coupler)
            r = call('workspace_undo', workspace=ws)
            return gone and r.get('xae_reloaded') and 'MCP Term 1b' in names(coupler), f'删除后{"消失" if gone else "仍在"}，撤销后{"恢复" if "MCP Term 1b" in names(coupler) else "没有恢复"}'

        def one_link():
            n = count()
            call('xae_link', a=a, b=b)
            made = count() - n
            r = call('xae_link', a=a, unlink=True)
            return made == 1 and len(r['removed']) == 1 and count() == n, f'建立 {made} 个，取消 {len(r["removed"])} 个'

        def link_file():
            call('xae_link', a=a, b=b)
            n = count()
            f = call('xae_mapping_file', action='export', file_name='onsite')['file']
            left = len(call('xae_mapping_file', action='clear')['left'])
            back = call('xae_mapping_file', action='import', file=f)
            return n > 0 and left == 0 and count() == n, f'{n} 个链接，清除后剩 {left}，恢复 {back["added"]}，未恢复 {back["not_added"]}'

        def plcopen():
            f = call('plc_export_plcopen', file_name='onsite_main', selection='POUs.MAIN')['file']
            stop = refused('OBJECT_EXISTS', 'plc_import_plcopen', file=f, on_conflict='stop')
            r = call('plc_import_plcopen', file=f, on_conflict='skip')
            return stop and 'MAIN' in (r['conflicts'] or []), 'stop 拒绝了同名导入，skip 已执行' if stop else 'stop 没有拦住同名对象'

        def platform():
            old = call('tc_project_options')['platform']
            other = 'x86' if old == 'x64' else 'x64'
            now = call('tc_project_options', platform=other)['platform']
            back = call('tc_project_options', platform=old)['platform']
            return now == other and back == old, f'{old} → {now} → {back}'

        for title, step in (('静默模式', silent), ('错误列表筛选', error_list), ('读取对话框', dialogs), ('局部修改并编译', patch), ('在两个端子之间插入', position), ('最新版本端子', newest), ('撤销工程树修改', undo),
                            ('建立并取消链接', one_link), ('链接导出、清除、恢复', link_file), ('PLCopen 同名处理', plcopen), ('切换目标平台并改回', platform)):
            self.step(title, step)

    def version36(self, sln):
        """Motion control: the whole project in one call, with the real time of every step. Nothing is activated."""
        call = self.client.call

        def whole():
            r = call('motion_project', project=sln, cycle_ms=2, axes=[{'name': 'McpAxis'}, {'name': 'McpAxis 2'}])
            return r['result'] == 'DONE', f'共 {r["seconds"]} 秒；' + '，'.join(f'{x["step"]} {x["seconds"]}' for x in r['steps'])

        def axis():
            r = call('nc_axis_link', axis='McpAxis')
            return r['linked']['plc'], '；'.join(f'{x["a"]} ↔ {x["b"]}' for x in r['plc_links'])

        for title, step in (('电机控制工程一次做完（生成、检查、编译、绑定）', whole), ('NC 轴与 PLC 变量链接', axis)):
            self.step(title, step)

    def version39(self, sln):
        """What 3.8 got wrong on the real machine: the verdict, nodes that look empty, one PLC alone, frames in the preview."""
        call = self.client.call

        def verdict():
            r = call('xae_build', force=True)
            s = r.get('summary') or {}
            return r['verdict'] == 'SUCCESS' and s.get('failed') == 0, f'{r["verdict"]}；汇总 {s}'

        def one():
            name = call('xae_status')['plcs'][0]['name']
            r = call('xae_build', plc=name)
            return r['success'], f'{name}：{r["verdict"]}' + ('；' + r['note'] if r.get('note') else '')

        def image():
            p = call('xae_status')['plcs'][0]['name']
            r = call('xae_tree', path=f'TIPC^{p}^{p} Instance')
            return r['child_count'] > 0, f'{r["child_count"]} 个子节点' + ('（XAE 报 0，按路径查到）' if r.get('child_source') else '')

        for title, step in (('编译结论和汇总', verdict), ('只编译一个 PLC', one), ('PLC Instance 的过程映像', image)):
            self.step(title, step)
        call('xae_build')

    def version38(self, sln):
        """What did not work on the first real machine: reading errors and output, tasks, checking all objects, real members of library types."""
        call = self.client.call

        def errors():
            f = call('plc_write_object', project=sln, kind='GVL', name='GVL_McpError', declaration='VAR_GLOBAL\n    stBad : ST_McpNoSuchType;\nEND_VAR\n')['file']
            try:
                call('xae_open', solution=sln)
                b = call('xae_build')
                n = [i['text'] for i in b['items'] if i['level'] == 'error']
                panes = [p for p in call('xae_output')['panes'] if p['chars']]
            finally:
                call('plc_remove_object', project=sln, file=f)
            call('xae_open', solution=sln)
            ok = call('xae_build', clean=True)
            return b['verdict'] == 'FAILED' and n and panes and ok['success'], (n[0] if n else '没有读到错误文字') + '；输出窗格 ' + '、'.join(p['name'] for p in panes) + '；移除后 ' + ok['verdict']

        def task():
            r = call('plc_task_file', project=sln)
            x = call('xae_item_xml', path='TIRT^' + r['tasks'][0]['task'])['xml']
            return r.get('system_matches') and '<' in x, f'{r["tasks"][0]["cycle_ms"]} ms，三处一致；任务节点 XML {len(x)} 字符'

        def everything():
            r = call('plc_check_all')
            return r['success'], str(r['counts'])

        def members():
            r = call('plc_library_types', library='Tc2_MC2', types=['ST_AxisParameterSet'])
            t = r['types'][0]
            return t['exists'], f'来源 {r["source"]}；' + ('没有的成员：' + '、'.join(t['missing']) if t.get('missing') else '手册成员都存在')

        for title, step in (('错误列表与输出窗口（故意写错再移除）', errors), ('任务周期三处一致、任务节点可读', task), ('检查全部对象', everything), ('本机库的真实成员', members)):
            self.step(title, step)

    def version33(self, sln):
        """What 3.3 added, as far as it stays inside the test project. Libraries of the computer are only listed."""
        call = self.client.call
        names = lambda path: [n['name'] for n in call('xae_tree', path=path).get('children') or []]

        def build():
            call('xae_open', solution=sln)
            b = call('xae_build', clean=True)
            return b['success'], b['verdict'] + ('；' + '；'.join(problems(b, 3)) if not b['success'] else '')

        def objects():
            f = call('plc_write_object', project=sln, kind='INTERFACE', name='I_McpCheck')['file']
            call('plc_add_member', file=f, kind='PROPERTY', name='P_Value', declaration='PROPERTY P_Value : LREAL', accessors='both')
            call('plc_write_object', project=sln, kind='PARAMETER_LIST', name='McpParam', variables=[{'name': 'cMcpMax', 'type': 'INT', 'init': 5}])
            return build()

        def transition():
            f = call('plc_write_object', project=sln, kind='FUNCTION_BLOCK', name='FB_McpTrans', variables=[{'name': 'bGo', 'type': 'BOOL'}])['file']
            call('plc_add_member', file=f, kind='TRANSITION', name='T_Go', implementation='bGo')
            ok, text = build()
            if not ok:                                       # keep the project usable for the next steps
                call('plc_remove_object', project=sln, name='FB_McpTrans')
            return ok, text

        def move():
            r = call('plc_rename_object', project=sln, name='McpParam', folder='GVLs/MCP')
            ok, text = build()
            return ok, r['files'][0]['file'] + '；' + text

        def task():
            r = call('tc_task_set', task='McpTask', create=True, with_image=True, cycle_ms=20, priority=30, auto_start=False)
            call('fieldbus_add', kind='variable', parent='TIRT^McpTask^Inputs', name='bMcp', data_type='BOOL')
            return all(x['applied'] for x in r['changes']) and 'bMcp' in names('TIRT^McpTask^Inputs'), '写入并读回 ' + '、'.join(x['element'].split('/')[-1] for x in r['changes'])

        def second():
            call('tc_new_project', add_to_open=True, plc_name='McpPlc2')
            got = [p['name'] for p in call('xae_status')['plcs']]
            return 'McpPlc2' in str(got) or 'McpPlc2' in names('TIPC'), '工程里的 PLC：' + '、'.join(map(str, names('TIPC')))

        def own():
            old = call('tc_project_options', path='TIRT^McpTask')['own_file']
            now = call('tc_project_options', path='TIRT^McpTask', own_file=not old)['own_file']
            back = call('tc_project_options', path='TIRT^McpTask', own_file=old)['own_file']
            return now != old and back == old, f'{old} → {now} → {back}'

        def repositories():
            r = call('plc_libraries_installed', filter='Tc2_Standard')
            return bool(r.get('repositories')), '、'.join(x['name'] for x in r.get('repositories') or []) or str(r.get('repositories_problem'))

        def clean():
            r = call('xae_build', clean_only=True)
            return r['cleaned'] and not r['built'], '只清理，没有编译'

        def bound():
            r = call('plc_task_assign')
            return bool(r['task']), str(r['task'])

        for title, step in (('接口属性和参数列表能编译', objects), ('转换对象能编译', transition), ('移动对象到其他文件夹', move), ('新建带过程映像的任务', task), ('读取 PLC 绑定的任务', bound),
                            ('节点保存为独立文件并改回', own), ('列出库仓库', repositories), ('只清理不编译', clean), ('同一工程加第二个 PLC', second)):
            self.step(title, step)

    def save(self, error=None):
        base = c.output_dir() / 'reports'
        d, n = base / ('onsite_' + time.strftime('%Y%m%d_%H%M%S')), 1
        while d.exists():
            n += 1
            d = base / (d.name.split('-')[0] + f'-{n}')
        d.mkdir(parents=True)
        if error:
            self.rows.append({'check': '中断', 'result': '不通过', 'detail': error, 'seconds': None})
        native = getattr(self, 'evidence', None) == 'NATIVE_XAE'
        data = {'service': c.VERSION, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'evidence': '真实 XAE' if native else '模拟环境，不能作为现场验收', 'project': 'workspace/' + self.name,
                'rows': self.rows, 'events': diag.events(limit=1000), 'slowest': diag.slowest(),
                'not_covered': ['PROFINET 站点、DBC 导入、C++ 工程和 C++ 源码编译（需要设备文件或 Visual Studio C++ 组件）', '安装 PLC 库（会改变这台电脑，需要本人确认）', '硬件绑定', '画面外观（请在 XAE 中打开 Visu_Start 看一眼）', 'PLC 运行', '示波器或总线抓包', '键盘焦点是否被抢占（请人工观察）']}
        (d / '现场验收.json').write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
        lines = [f'TwinCAT MCP {c.VERSION} 现场验收  {data["time"]}', '环境：' + data['evidence'], ''] + \
                [f'{r["result"]}\t{r["check"]}\t{r["detail"]}' + (f'\t{r["seconds"]} 秒' if r['seconds'] is not None else '') for r in self.rows] + ['', '没有覆盖：' + '、'.join(data['not_covered'])]
        (d / '现场验收.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8-sig')
        return d, all(r['result'] == '通过' for r in self.rows)


def main(idle_s=300, ask=True):
    if ask:
        if os.name != 'nt':
            raise ValueError('现场验收要在装有 TwinCAT XAE 的 Windows 电脑上运行')
        print('现场验收会打开或复用一个 XAE 窗口，在 workspace 里新建一个测试工程，编译几次，再观察 5 分钟，共约 15 分钟。\n'
              '不激活配置，不登录，不下载，不写变量。请先保存 XAE 里没有保存的内容。')
        if input('输入 YES 开始 > ').strip().upper() != 'YES':
            print('没有开始。')
            return None
    c.settings()['offline_mode'] = True
    c.LEVEL, c.CONTROL, c.LAN, c.SHARE = 2, False, False, True
    run, error = Run(idle_s), None
    try:
        run.main()
    except (RuntimeError, OSError) as e:
        error = str(e)
        print('  中断：' + error)
    finally:
        run.client.service.shutdown()
        run.client.service.server_close()
        if ask:
            automation.BRIDGE.stop()
    d, ok = run.save(error)
    print(f'\n{"全部通过" if ok else "有项目不通过或无法判断，请看明细"}\n结果：{d}\nXAE 窗口保持打开；测试工程在 workspace/{run.name}，不需要时可以删除。')
    return run, ok


if __name__ == '__main__':
    main()
