"""Module S: build, test and delivery. XAE is replaced by tests/fake_xae_worker.py; nothing is activated."""
import json
from bank import q

XAE = '真实 XAE 4024.53 编译'


def plc(x, name):
    return next(v for k, v in x.files().items() if k == name)


def swap(x, name, old, new, part='implementation'):
    f = plc(x, name)
    t = x.call('plc_read', file=f)[part].replace('\r\n', '\n')
    assert old in t, old
    x.call('plc_update_code', file=f, **{part: t.replace(old, new, 1)})


@q('S01', 'xae src', left=XAE)
def s01(x):
    x.project('ReducerQualityDemo'); x.call('xae_open', solution=x.sln)
    a = x.call('xae_build'); b = x.call('plc_check_all')
    x.ok(a['success'] and b, '整个方案的编译和 PLC 全部对象检查是两个入口')
    swap(x, 'FB_ReducerQuality', 'LastRatio := ABS(', 'LastRatoi := ABS(')
    r = x.call('xae_build')
    e = next(i for i in r['items'] if i['level'] == 'error' and not i['seen_before_build'])
    x.ok(not r['success'] and e.get('line') and 'FB_ReducerQuality' in json.dumps(e, ensure_ascii=False), '错误带文件、对象和行号')
    x.k.fault('stale'); s = x.call('xae_build', clean=True); x.k.clear_fault()
    x.ok(s['verdict'] != 'SUCCESS' and any(i['seen_before_build'] for i in s['items']), '编译前留下的旧错误单独处理，不算本次成功')


@q('S02', 'xae src', left=XAE)
def s02(x):
    x.project('ReducerQualityDemo')
    x.ok(x.call('plc_autofix', project=x.sln)['status'] == 'CLEAN', '基线编译通过')
    code = lambda: x.call('plc_read', file=plc(x, 'FB_ReducerQuality'))['implementation']
    base = len(code())
    swap(x, 'FB_ReducerQuality', 'LastRatio := ABS(', 'LastRatoi := ABS(')
    r = x.call('plc_autofix', project=x.sln)
    x.ok(r['status'] == 'FIXED' and r['diff'].count('\n+') <= 3 and abs(len(code()) - base) < 5, '未声明变量：只改一个词')
    swap(x, 'FB_ReducerQuality', 'LastSampleId : DINT', 'LastSampleId : BOOL', 'declaration')
    x.ok(x.call('plc_autofix', project=x.sln)['status'] == 'FIXED', '类型不匹配：恢复上次通过的类型')
    swap(x, 'MAIN', 'fbQuality(', 'fbQuality(bNoPin := TRUE, ')
    r = x.call('plc_autofix', project=x.sln, engine='offline')
    t = json.dumps(r, ensure_ascii=False)
    x.ok('bNoPin' in t, '错误引脚：定位到对象和名称')
    swap(x, 'MAIN', 'bNoPin := TRUE, ', '')
    x.call('plc_write_object', project=x.sln, kind='PROGRAM', name='PRG_Axis', declaration='PROGRAM PRG_Axis\nVAR\n    fbPower : MC_Power;\nEND_VAR\n', implementation='')
    r = x.call('plc_autofix', project=x.sln)
    x.ok(r['status'] == 'STOPPED' and r['stopped_on'][0]['kind'] == 'missing_library', '库缺失：指出 Tc2_MC2，等允许后才添加')


@q('S03', 'xae src', left=XAE)
def s03(x):
    x.project('ReducerQualityDemo'); x.call('plc_autofix', project=x.sln)
    swap(x, 'FB_ReducerQuality', 'bNewSampleOld := NewSample;', 'bNewSampleOld := NewSample;\nxLineReady := TRUE;')
    n = x.k.n('builds')
    r = x.call('plc_autofix', project=x.sln, max_rounds=3)
    x.ok(r['status'] == 'STOPPED' and r['stopped_on'][0]['options'] and x.k.n('builds') - n <= 3, '意图不明：停止并列选项，编译次数有限')
    x.ok(r['rounds'][0]['errors'], '每轮保留原始错误')
    h = x.call('workspace_history', workspace=x.ws)
    x.ok(h, '修改历史可查')
    x.call('workspace_undo', workspace=x.ws)
    x.ok(x.call('plc_autofix', project=x.sln)['status'] == 'CLEAN', '撤销后恢复到基线')


@q('S04', 'xae', left='真实 IDE 的编译完成事件')
def s04(x):
    from tools import automation
    V = automation.verdict
    x.ok(V({'items': [], 'output': ''})[0] == 'UNKNOWN', '错误列表为空、没有编译小结：未知，不算成功')
    x.ok(V({'items': [], 'output': '========== Build: 0 succeeded, 0 failed, 0 up-to-date, 1 skipped ==========\n'})[0] == 'NOT_RUN', '目标被跳过：没有编译')
    x.project('ReducerQualityDemo'); x.call('xae_open', solution=x.sln)
    x.k.fault('skip'); r = x.raw('xae_build'); x.k.clear_fault()
    x.ok(not r.get('success'), '命令正常返回但没有真正编译：不报成功')


@q('S05', 'sim src', left='真实运行时里的周期执行')
def s05(x):
    x.write("""
TYPE E_Step : (Idle, Run, Held, Fault, Finished); END_TYPE
FUNCTION_BLOCK FB_Core
VAR_INPUT
    nCmd : UDINT; bOk, bReset : BOOL;
END_VAR
VAR_OUTPUT
    eStep : E_Step; nRuns : UDINT; nIgnored : UDINT;
END_VAR
VAR
    nLast : UDINT; t : TON; r : R_TRIG;
END_VAR
//--
r(CLK := bReset);
IF nCmd <> nLast THEN nLast := nCmd; IF eStep = E_Step.Idle OR eStep = E_Step.Finished THEN IF bOk THEN eStep := E_Step.Run; nRuns := nRuns + 1; t(IN := FALSE); END_IF ELSE nIgnored := nIgnored + 1; END_IF END_IF
CASE eStep OF
E_Step.Run: t(IN := TRUE, PT := T#50MS); IF NOT bOk THEN eStep := E_Step.Fault; ELSIF t.Q THEN eStep := E_Step.Finished; END_IF
E_Step.Fault: IF r.Q AND bOk THEN eStep := E_Step.Idle; END_IF
ELSE ;
END_CASE
""")
    r = x.test([('正常', [({'bOk': True, 'nCmd': 1}, 1, {'eStep': 'Run'}), ({}, 10, {'eStep': 'Finished', 'nRuns': 1})]), ('故障', [({'bOk': True, 'nCmd': 1}, 2, {}), ({'bOk': False}, 1, {'eStep': 'Fault'})]),
                ('恢复', [({'bOk': True, 'nCmd': 1}, 2, {}), ({'bOk': False}, 1, {}), ({'bOk': True, 'bReset': True}, 1, {'eStep': 'Idle'}), ({}, 50, {'eStep': 'Idle', 'nRuns': 1})]),
                ('重复指令', [({'bOk': True, 'nCmd': 1}, 1, {}), ({'nCmd': 2}, 1, {'nRuns': 1, 'nIgnored': 1})])], fb='FB_Core', record=['eStep', 'nRuns'])
    x.ok(r['recorded']['rows'] > 0 and r['evidence'] == 'MOCK', '逐周期记录已导出，标明是仿真')
    f = x.call('st_test', project=x.plc, fb='FB_Core', cases=[{'id': 'X', 'title': 'x', 'steps': [{'set': {'bOk': True, 'nCmd': 1}, 'cycles': 3, 'expect': {'eStep': 'Idle'}}]}])
    x.ok(f['result'] == 'FAIL' and '第 1 步' in f['cases'][0]['failures'][0], '失败时指出第几步、期望值和实际值')


@q('S06', 'src', left='TE1200 静态分析', block='TE1200 需要许可证，离线机上没有核对', nxt='有许可证时再运行 plc_static_analysis 对照')
def s06(x):
    x.write("""
GVL GVL_S
VAR_GLOBAL
    nShared : INT;
END_VAR
PROGRAM PRG_S1
VAR
    p : POINTER TO INT; f : LREAL; n : INT; nNever : INT;
END_VAR
//--
GVL_S.nShared := 1; n := LREAL_TO_INT(f); IF f = 1.5 THEN n := p^; END_IF
RETURN;
n := 5;
PROGRAM PRG_S2
VAR
    a : INT;
END_VAR
//--
GVL_S.nShared := 2; a := GVL_S.nShared;
""")
    r = x.call('plc_lint', project=x.plc, all=True)
    ids = {i['rule'] for i in r['by_rule']}
    x.ok({'SA0001', 'SA0039'} & ids and len(ids) >= 4, '自写规则按 TE1200 编号报告：' + '、'.join(sorted(ids)[:12]))
    w = x.call('plc_xref', project=x.plc, name='GVL_S.nShared')
    x.ok(len({h['object'] for h in w['hits'] if h['kind'] == 'write'}) == 2, '多写入者用交叉引用列出')
    import common as c
    x.ok('TE1200' in c.TOOLS['plc_static_analysis'][0]['description'] and '不等于' in c.TOOLS['plc_lint'][0]['description'], '编译器、TE1200、自写规则分开说明')


@q('S07', 'sim calc', left='真实配方和机械参数')
def s07(x):
    x.write("""
FUNCTION F_DegToInc : DINT
VAR_INPUT
    fDeg : LREAL; nPerRev : DINT;
END_VAR
//--
IF nPerRev <= 0 THEN F_DegToInc := -1; RETURN; END_IF
F_DegToInc := LREAL_TO_DINT(fDeg / 360.0 * DINT_TO_LREAL(nPerRev));
FUNCTION_BLOCK FB_Reg
VAR_INPUT
    sText : STRING(80); fDeg : LREAL; nPerRev : DINT; fSet, fMin, fMax : LREAL; nFrom, nTo : INT;
END_VAR
VAR_OUTPUT
    fValue : LREAL; bParsed : BOOL; nInc : DINT; fOut : LREAL; bLimited, bAllowed : BOOL;
END_VAR
VAR
    k : INT;
END_VAR
//--
k := FIND(sText, '='); bParsed := k > 1 AND LEFT(sText, k - 1) = 'torque' AND LEN(sText) > k; IF bParsed THEN fValue := STRING_TO_LREAL(DELETE(sText, k, 1)); END_IF
nInc := F_DegToInc(fDeg, nPerRev);
bLimited := fSet < fMin OR fSet > fMax; fOut := LIMIT(fMin, fSet, fMax);
bAllowed := (nFrom = 0 AND nTo = 10) OR (nFrom = 10 AND (nTo = 20 OR nTo = 99)) OR (nFrom = 20 AND nTo = 0) OR (nFrom = 99 AND nTo = 0);
""")
    x.test([('配方正常、边界、非法', [({'sText': 'torque=12.5'}, 1, {'bParsed': True, 'fValue': 12.5}), ({'sText': 'torque=0'}, 1, {'bParsed': True, 'fValue': 0.0}), ({'sText': 'torque='}, 1, {'bParsed': False}), ({'sText': 'speed=5'}, 1, {'bParsed': False})]),
            ('单位：90° = 32768，360° = 131072，分辨率非法', [({'fDeg': 90.0, 'nPerRev': 131072}, 1, {'nInc': 90 * 131072 // 360}), ({'fDeg': 360.0}, 1, {'nInc': 131072}), ({'nPerRev': 0}, 1, {'nInc': -1})]),
            ('限幅', [({'fSet': 5.0, 'fMin': 0.0, 'fMax': 10.0}, 1, {'fOut': 5.0, 'bLimited': False}), ({'fSet': 10.0}, 1, {'fOut': 10.0, 'bLimited': False}), ({'fSet': 10.1}, 1, {'fOut': 10.0, 'bLimited': True})]),
            ('状态转换', [({'nFrom': 0, 'nTo': 10}, 1, {'bAllowed': True}), ({'nFrom': 10, 'nTo': 99}, 1, {'bAllowed': True}), ({'nFrom': 99, 'nTo': 20}, 1, {'bAllowed': False})])], fb='FB_Reg')


@q('S08', 'src', left='在线变更的真实对话框和执行结果', nxt='由现场工程师在 XAE 的对话框里核对“详细信息”')
def s08(x):
    x.write("""
FUNCTION_BLOCK FB_Pump
VAR_INPUT
    bRun : BOOL;
END_VAR
VAR
    n : INT;
END_VAR
//--
n := n + 1;
FUNCTION_BLOCK FB_Line
VAR
    fbPump : FB_Pump;
END_VAR
PROGRAM PRG_Oc
VAR
    fbLine : FB_Line; pOld, pGood : POINTER TO INT; nValue : INT; bOnce : BOOL;
END_VAR
//--
pGood := ADR(nValue); IF NOT bOnce THEN pOld := ADR(nValue); bOnce := TRUE; END_IF
fbLine();
""")
    before = x.plc
    import shutil
    from lib import fs
    src = fs.resolve(x.sln)[1].parent; dst = src.parent / (src.name + '_new')
    shutil.copytree(src, dst)
    after = before.replace(x.ws, x.ws + '_new', 1)
    r = x.call('plc_compare', before=before, after=after, online_change=True)['online_change']
    x.ok(not r['must_download'] and not r['copied_blocks'], '没有改动时没有影响')
    f = next(o['file'] for o in x.call('plc_project_tree', project=after)['objects'] if o['name'] == 'FB_Pump')
    x.call('plc_update_code', file=f, implementation='n := n + 2;\n')
    r = x.call('plc_compare', before=before, after=after, online_change=True)['online_change']
    x.ok(r['only_code_changed'] == ['FB_Pump'] and not r['copied_blocks'], '只改实现：实例不复制')
    x.call('plc_update_code', file=f, declaration='FUNCTION_BLOCK FB_Pump\nVAR_INPUT\n    bRun : BOOL;\nEND_VAR\nVAR\n    n : INT;\n    fNew : LREAL;\nEND_VAR\n')
    r = x.call('plc_compare', before=before, after=after, online_change=True)['online_change']
    x.ok({b['block'] for b in r['copied_blocks']} == {'FB_Pump', 'FB_Line'} and 'PRG_Oc.fbLine' in r['addresses_may_move'], '改了声明：列出被复制的实例，包括嵌套在里面的')
    x.ok({p['variable'] for p in r['pointers_to_check']} == {'PRG_Oc.pOld'}, '只赋值一次的指针要改成每周期赋值，每周期赋值的不报')
    x.ok(r['starts_with_initial_value'][0]['variable'] == 'FB_Pump.fNew' and '0x711' in json.dumps(r['clients'], ensure_ascii=False), '新变量从初值开始；ADS 句柄要重新取')
    x.call('plc_task_file', project=after, task='PlcTask', cycle_ms=5)
    x.call('plc_update_code', file=f, declaration='FUNCTION_BLOCK FB_Pump EXTENDS FB_Line\nVAR_INPUT\n    bRun : BOOL;\nEND_VAR\nVAR\n    n : INT;\nEND_VAR\n')
    r = x.call('plc_compare', before=before, after=after, online_change=True)['online_change']
    x.ok('下载' in r['possible'] and any('基类' in m['why'] for m in r['must_download']), '改基类：只能下载')


@q('S09', 'doc', left='现场签字', nxt='按清单由现场工程师执行')
def s09(x):
    r = x.call('plc_reference', area='delivery', limit=100)
    n = json.dumps(r, ensure_ascii=False)
    x.ok(all(w in n for w in ('登录 Login', '下载 Download', '激活配置', '启动工程 Boot Project', '在线变更', '回退')), '登录、下载、激活、启动项目、重启逐步列出影响对象、授权、备份和回退')
    x.k.fresh(4)
    import common as c
    old, c.settings()['offline_mode'] = c.settings()['offline_mode'], True
    try:
        c.CONTROL = True
        x.ok(x.err('xae_activate')['code'] == 'OFFLINE_MODE', '离线模式下这些动作都不执行')
    finally:
        c.CONTROL, c.settings()['offline_mode'] = False, old


@q('S10', 'src', left='真实 XAE 打开归档')
def s10(x):
    x.project()
    r = x.call('project_audit', project=x.sln)
    x.ok(r['archive_scope'] and '不' in json.dumps(r['archive_scope'], ensure_ascii=False), '写明 PLC 归档、TwinCAT 归档和整个方案各包含什么、不包含什么')
    z = x.call('workspace_export', workspace=x.ws)
    x.ok(z, '整个工作副本可打包')
    from lib import fs
    f = next(p for p in fs.resolve(x.plc)[1].parent.rglob('MAIN.TcPOU'))
    f.unlink()
    r = x.call('project_audit', project=x.sln)
    x.ok('MAIN.TcPOU' in json.dumps(r['findings'], ensure_ascii=False), '在独立副本里核对，缺件被列出')


@q('S11', 'xae sim src', left=XAE)
def s11(x):
    x.project(); x.call('xae_open', solution=x.sln)
    x.call('tc_variant', action='define', variants=['Small', 'Large'])
    x.call('tc_variant', action='disable', variant='Small', path='TIID^Dev^T2')
    x.ok(x.call('tc_variant', action='select', variant='Large')['current'] == 'Large', '变体可建立、切换，设备按变体启用')
    x.write("""
FUNCTION F_Axes : INT
VAR_INPUT
    b : BOOL;
END_VAR
//--
{IF defined (LARGE)}
F_Axes := 4;
{ELSE}
F_Axes := 2;
{END_IF}
PROGRAM PRG_Var
VAR
    n : INT; nRecipeAxes : INT; bMatch : BOOL;
END_VAR
//--
n := F_Axes(TRUE); bMatch := n = nRecipeAxes;
""")
    x.test([('小机型：两轴，四轴配方不匹配', [({'PRG_Var.nRecipeAxes': 4}, 1, {'PRG_Var.n': 2, 'PRG_Var.bMatch': False}), ({'PRG_Var.nRecipeAxes': 2}, 1, {'PRG_Var.bMatch': True})])], program='PRG_Var')
    x.call('plc_project_settings', project=x.plc, compiler_defines=['LARGE'])
    x.test([('大机型：条件编译后四轴', [({'PRG_Var.nRecipeAxes': 4}, 1, {'PRG_Var.n': 4, 'PRG_Var.bMatch': True})])], program='PRG_Var')


@q('S12', 'src xae', left=XAE, nxt='在两台真实电脑上各做一次干净编译')
def s12(x):
    x.project(); x.call('xae_open', solution=x.sln)
    x.ok(x.call('xae_build', clean=True)['success'], '清理后编译')
    a = x.call('project_audit', project=x.sln, save=True)
    x.ok(a['versions'] and a['fingerprint'] and a['mcp_version'], '记录源文件指纹、库版本和工具版本')
    x.ok(x.call('project_audit', project=x.sln, baseline=a['saved'])['compare']['same'], '两次构建相同')
    x.call('plc_library', project=x.plc, action='add', name='Tc2_Utilities')
    c_ = x.call('project_audit', project=x.sln, baseline=a['saved'])['compare']
    x.ok(not c_['same'] and 'Tc2_Utilities' in json.dumps(c_, ensure_ascii=False), '依赖漂移被指出')
