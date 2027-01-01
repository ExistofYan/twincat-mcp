"""Selftest part 17: I/O scan, binding to NC and PLC, and C++ in one call. Own questions I01-, C01-.
TCMCP_SELFTEST=check_v45 [TCMCP_IOQ=I03,C02] python server/main.py selftest. The bus, XAE and the compiler are simulated: everything here is MOCK."""
import json, os, re, tempfile, time
from pathlib import Path
import common as c
from bank import samples as S
from check_v3 import Kit
from fake_machine import On
from lib import fs, hostcheck, offline, tsx
from tools import bringup, drive, environment
from tools.automation import BRIDGE

Q, LAST = [], {}
ENI, SPARE = {'name': 'Device 1 (EtherCAT)', 'sub': 111, 'adapter': 'ENI-1'}, {'name': 'Device 2 (EtherCAT)', 'sub': 111, 'adapter': 'ENI-2'}
ROT = {'counts_per_motor_rev': 1048576, 'gear_ratio': 101, 'units_per_output_rev': 360, 'unit': '°', 'motor_max_rpm': 3000}


def q(no, title):
    def deco(fn):
        Q.append((no, title, fn))
        return fn
    return deco


# ------------------------------------------------------------------ what hangs on the pretend bus
def term(name, typ, product, pdos=(), kids=(), vendor=2, rev=0x110000, item=6):
    return {'name': name, 'type': typ, 'vendor': vendor, 'product': product, 'rev': rev, 'pdos': list(pdos), 'kids': list(kids), 'item': item}


def di(n, name='EL1008'):
    return term(f'Term {n} ({name})', name, 0x03F03052, [(f'Channel {i}', 'in', [('Input', 'BIT', 0x6000 + (i - 1) * 16, 1)]) for i in range(1, 9)])


def do(n):
    return term(f'Term {n} (EL2008)', 'EL2008', 0x07D83052, [(f'Channel {i}', 'out', [('Output', 'BIT', 0x7000 + (i - 1) * 16, 1)]) for i in range(1, 9)])


def ai(n):
    return term(f'Term {n} (EL3062)', 'EL3062', 0x0BF63052, [(f'AI Standard Channel {i}', 'in', [('Status__Underrange', 'BIT', 0x6000, 1), ('Status__Error', 'BIT', 0x6000, 7), ('Status__TxPDO Toggle', 'BIT', 0x6000, 16), ('Value', 'INT', 0x6000, 17)]) for i in (1, 2)])


def servo(n, name='Drive', typ='ARM-JOINT', vendor=0x999, channels=1):
    pd = []
    for ch in range(channels):
        o, t = ch * 0x800, f' {ch + 1}' if channels > 1 else ''
        pd += [('TxPDO' + t, 'in', [('Statusword' + t, 'UINT', 0x6041 + o, 0), ('Position actual value' + t, 'DINT', 0x6064 + o, 0)]), ('RxPDO' + t, 'out', [('Controlword' + t, 'UINT', 0x6040 + o, 0), ('Target position' + t, 'DINT', 0x607A + o, 0)])]
    return term(f'{name} {n} ({typ})', typ, 0x700, pd, vendor=vendor, item=5)


SAFE = term('Term 8 (EL6900)', 'EL6900', 0x1AF43052, [('Connection', 'in', [('Msg', 'BYTE', 0x6000, 1)])])


def line(*terms, more=()):
    return [term('Term 1 (EK1100)', 'EK1100', 0x044C2C52, kids=terms, item=5), *more]


NORMAL = line(di(2), do(3), ai(4), more=[servo(5), servo(6)])


class Rig:
    n = 0

    def __init__(self, k):
        self.k = k

    def open(self, boxes=NORMAL, devices=(ENI,), session=True, **state):
        Rig.n += 1
        k = self.k
        k.fresh(4)
        c.settings()['offline_mode'], c.RUN_SESSION, c.CONTROL = True, session, session
        k.t.POPUPS.clear()
        k.t.ANSWER['yes'] = True
        k.call('project_checkout', source='DemoMachine', name=f'V45Q{Rig.n}')
        self.sln = f'workspace/V45Q{Rig.n}/DemoMachine.sln'
        k.call('xae_open', solution=self.sln)
        k.t.POPUPS.clear()
        self.set(field=dict({'devices': list(devices), 'boxes': {'ENI-1': boxes}}), **state)
        return self

    def set(self, **state):
        BRIDGE.call('fake_setup', state)

    def scan(self, running=False, **kw):
        with On(running=running) as m:
            m.states.setdefault(851, 5) if running else None
            r = self.k.raw('io_scan', **dict({'target': 'all'}, **kw))
            self.state = m.states[10000]
        LAST.update(scan=r, pops=list(self.k.t.POPUPS))
        return r

    def bind(self, **kw):
        return self.k.call('io_bind', **kw)

    def refuse(self, **kw):
        return self.k.err('io_bind', **kw)

    def log(self):
        return BRIDGE.call('fake_log')['log']

    def scans(self):
        return [x[1] for x in self.log() if x[0] == 'scan']

    def tree(self, path='TIID'):
        return [x['name'] for x in self.k.call('xae_tree', path=path, depth=1).get('children') or []]

    def links(self):
        return self.k.call('xae_mapping')['total']

    def text(self, name='GVL_IoBind'):
        hit = [p for p in fs.resolve(self.sln)[1].parent.rglob('*.TcGVL') if p.stem == name]
        return hit[0].read_text(encoding='utf-8-sig') if hit else ''

    def write(self, name, decl):
        self.k.call('plc_write_object', project=self.sln, kind='GVL', name=name, declaration=decl)


# ------------------------------------------------------------------ the scan
@q('I01', '默认启动方式：不扫描，并说明怎么打开')
def _(r, k):
    e = r.open(session=False).scan()
    return e['code'] == 'OFFLINE_MODE' and 'start_control.bat' in e['hint'] and not r.scans()


@q('I02', '用 xae_item_xml 读 TIID、用原始 XML 触发扫描：都绕不过去，不弹窗也不扫描')
def _(r, k):
    r.open()
    a = k.err('xae_item_xml', path='TIID')
    b = k.err('xae_apply_xml', path='TIID', xml='<TreeItem><DeviceGrpDef><ReloadDevices>true</ReloadDevices></DeviceGrpDef></TreeItem>') if 'xae_apply_xml' in c.visible() else a
    e = k.err('xae_batch', steps=[{'op': 'xml', 'path': 'TIID', 'xml': '<TreeItem><DeviceDef><ScanBoxes>1</ScanBoxes></DeviceDef></TreeItem>'}])
    return {a['code'], b['code'], e['code']} == {'OFFLINE_MODE'} and not r.scans() and 'io_scan' in a['hint']


@q('I03', 'TwinCAT 在 Run：不扫描，也不擅自切到 Config')
def _(r, k):
    e = r.open().scan(running=True)
    return e['code'] == 'NOT_CONFIG' and e['state'] == 'RUN' and r.state == 5 and not r.scans() and 'to_config' in e['hint']


@q('I04', 'to_config=true：先弹窗切到 Config，再弹窗扫描，并提醒 PLC 已停')
def _(r, k):
    x = r.open().scan(running=True, to_config=True)
    return x.get('switched_to_config') and r.state == 15 and len(k.t.POPUPS) == 2 and 'PLC' in x['note'] and x['box_count'] == 6


@q('I05', '本机的人点“否”：什么都不扫描')
def _(r, k):
    r.open()
    k.t.ANSWER['yes'] = False
    e = r.scan()
    return e['code'] == 'NOT_CONFIRMED' and not r.scans() and r.tree() == []


@q('I06', '工程目标是别的控制器：不扫描')
def _(r, k):
    e = r.open(target='5.9.9.9.1.1').scan()
    return e['code'] == 'TARGET_NOT_ALLOWED' and not r.scans() and not k.t.POPUPS


@q('I07', '一次扫描到底：主站、耦合器、端子、驱动器都进工程，并说出能绑定什么')
def _(r, k):
    x = r.open().scan()
    return (x['device'] == 'TIID^EtherCAT Master' and x['box_count'] == 6 and x['saved'] and x['evidence'] == 'MOCK' and [d['kind'] for d in x['drives']] == ['CiA402'] * 2 and x['io_channels'] == 18
            and r.tree() == ['EtherCAT Master'] and len(tsx.boxes(tsx.Config(r.sln))[1]) == 6 and len(k.t.POPUPS) == 1)


@q('I08', '没有网口、只有非 EtherCAT 设备')
def _(r, k):
    a = r.open(devices=()).scan()
    b = r.open(devices=({'name': 'USB', 'sub': 57, 'adapter': 'USB-1'},)).scan()
    return a['code'] == b['code'] == 'NO_DEVICES' and '网线' in a['hint'] and len(b['found']) == 1 and r.tree() == []


@q('I09', '两个 EtherCAT 网口：不猜，列出来让人选；给 index 就用那一个')
def _(r, k):
    e = r.open(devices=(SPARE, ENI)).scan()
    n = len(r.tree())
    x = r.scan(index=1)
    return e['code'] == 'AMBIGUOUS' and [f['adapter'] for f in e['found']] == ['ENI-2', 'ENI-1'] and n == 0 and x['adapter'] == 'ENI-1' and x['box_count'] == 6


@q('I10', '网口上没有从站（没上电）：不留下空主站，列出检查项')
def _(r, k):
    e = r.open(boxes=[]).scan()
    return e['code'] == 'NO_BOXES' and r.tree() == [] and '上电' in e['hint']


@q('I11', '扫描中途 XAE 报错：加进去的主站撤掉')
def _(r, k):
    r.open()
    r.set(field={'devices': [ENI], 'boxes': {}, 'refuse': 'device is in use'})
    e = r.scan()
    return e['_isError'] and e.get('removed_again') and r.tree() == []


@q('I12', '再扫一次：不会出现两份从站')
def _(r, k):
    r.open().scan()
    e = r.scan()
    return e['code'] == 'OBJECT_EXISTS' and e['boxes'] == 6 and 'compare' in e['hint'] and r.tree() == ['EtherCAT Master']


@q('I13', '实物比工程多一个、少一个：compare 说清楚，工程一个字节不变')
def _(r, k):
    r.open().scan()
    before = fs.resolve(tsx.Config(r.sln).rel)[1].read_bytes()
    r.set(field={'devices': [ENI], 'boxes': {'ENI-1': line(di(2), ai(4), di(5), more=[servo(5), servo(6)])}})
    x = r.scan(target='compare')
    return (not x['matches'] and [b['type'] for b in x['missing_in_field']] == ['EL2008'] and [b['type'] for b in x['only_in_field']] == ['EL1008'] and x['same'] == 5
            and r.tree() == ['EtherCAT Master'] and fs.resolve(tsx.Config(r.sln).rel)[1].read_bytes() == before)


@q('I14', '型号一样、修订号不同：单独报告，不算不匹配')
def _(r, k):
    r.open().scan()
    new = [dict(b, rev=b['rev'] + 1) if b['name'].startswith('Drive 6') else b for b in NORMAL]
    r.set(field={'devices': [ENI], 'boxes': {'ENI-1': new}})
    x = r.scan(target='compare')
    return x['matches'] and len(x['revision_differs']) == 1 and '一致' not in x['next']


@q('I15', '没有 ESI 描述的从站：点名，并说明放哪个文件夹')
def _(r, k):
    x = r.open(boxes=line(di(2), more=[term('Box 3', '', 0x55, vendor=0x777, item=5)])).scan()
    return x['no_description'] == ['Box 3'] and 'ESI' in x['problem']


@q('I16', '分步做：devices → io_add_found → boxes')
def _(r, k):
    r.open()
    a = r.scan(target='devices')
    f = k.call('io_add_found', index=0, name='Line A')
    b = r.scan(target='boxes', device=f['path'])
    return a['found'][0]['ethercat'] and f['path'] == 'TIID^Line A' and len(b['new']) == 6 and b['saved']


# ------------------------------------------------------------------ binding
@q('I17', 'dry_run：给出全部方案，什么都不改')
def _(r, k):
    r.open().scan()
    x = r.bind(dry_run=True)
    return x['dry_run'] and len(x['io']) == 18 and [a['axis'] for a in x['axes']] == ['Axis 1', 'Axis 2'] and not r.text() and r.links() == 0 and not k.call('xae_tree', path='TINC', depth=1).get('children')


@q('I18', '一次绑定：18 个 IO 变量、两根 NC 轴、两个 AXIS_REF，全部从映射读回')
def _(r, k):
    r.open().scan()
    x = r.bind()
    t = r.text()
    ax = [D for D in x['axes']]
    return (x['result'] == 'BOUND' and len(x['bound']) == 18 and not x['failed'] and len(ax) == 2 and all(a['result'] and not a['problems'] for a in ax) and t.count('AT %I*') == 10 and t.count('AT %Q*') == 8
            and t.count(': AXIS_REF;') == 2 and 'Term2_Channel1_Input AT %I* : BOOL;' in t and ': INT;' in t and all('标度' in y for y in x['todo']) and len(x['todo']) == 2 and x['evidence'] == 'MOCK')


@q('I19', '每个变量都接在注释写的那个通道上，方向正确')
def _(r, k):
    r.open().scan()
    x = r.bind()
    note = {m[1]: (m[2], m[3]) for m in re.finditer(r'(?m)^\s*(\w+) AT %([IQ])\* : [^;]+;  // (.+)$', r.text())}
    ok = [note[b['variable'].split('.')[1]] for b in x['bound']]
    return len(ok) == 18 and all(w.replace(' / ', '^') in b['io'] and (d == 'I') == ('EL2008' not in b['io']) for (d, w), b in zip(ok, x['bound']))


@q('I20', '再绑定一次：没有新变量、没有新链接、没有新轴')
def _(r, k):
    r.open().scan()
    r.bind()
    t, n = r.text(), r.links()
    x = r.bind()
    return x['result'] == 'NOTHING_TO_BIND' and r.text() == t and r.links() == n


@q('I21', '后来加了一个端子：只补新的，旧变量一行不动')
def _(r, k):
    r.open().scan()
    r.bind()
    t = r.text()
    r.set(field={'devices': [ENI], 'boxes': {'ENI-1': [*NORMAL, di(7)]}})
    r.scan(target='boxes', device='TIID^EtherCAT Master')
    x = r.bind()
    old = [y for y in t.splitlines() if ' AT ' in y]
    return x['result'] == 'BOUND' and len(x['bound']) == 8 and not x['axes'] and [y for y in r.text().splitlines() if ' AT ' in y][:18] == old


@q('I22', 'TwinSAFE 端子跳过并说明')
def _(r, k):
    r.open(boxes=line(di(2), SAFE)).scan()
    x = r.bind()
    return x['result'] == 'BOUND' and len(x['bound']) == 8 and any('TwinSAFE' in s['reason'] for s in x['skipped']) and 'EL6900' not in r.text()


@q('I23', '给电机数据：标度和速度一起写好，没给的那根留待办')
def _(r, k):
    r.open().scan()
    r.set(coe={'TIID^EtherCAT Master^Drive 5 (ARM-JOINT)': []})
    x = r.bind(drives=[{'drive': 'Drive 5 (ARM-JOINT)', 'axis': 'J1', 'motor': ROT}])
    LAST.update(x=(x['axes'], x['todo']))
    root = drive._axis_xml(drive._axis_path('J1'))
    return (x['axes'][0]['axis'].endswith('^J1') and x['axes'][0]['result'] == 'CONFIGURED' and drive._val(root, 'NcAxisDef/Encoder/EncParam/ScaleFactorDenominator') == str(1048576 * 101)
            and [a['axis'].split('^')[-1] for a in x['axes']] == ['J1', 'Axis 1'] and any(t.startswith('Axis 1') and '标度' in t for t in x['todo']))


@q('I24', '电机数据缺一项：一开始就拒绝，不留半截')
def _(r, k):
    r.open().scan()
    m = {a: b for a, b in ROT.items() if a != 'gear_ratio'}
    e = r.refuse(drives=[{'drive': 'Drive 5 (ARM-JOINT)', 'motor': m}])
    return e['code'] == 'MISSING_DATA' and not r.text() and r.links() == 0


@q('I25', '双通道驱动器：两根轴，各接各的通道')
def _(r, k):
    r.open(boxes=[servo(1, channels=2, typ='DUAL')]).scan()
    x = r.bind()
    return [a['channel'] for a in x['axes']] == [0, 1] and len({a['axis_ref'] for a in x['axes']}) == 2 and x['result'] == 'BOUND'


@q('I26', '工程里已有空着的 AXIS_REF：先用它，不另建')
def _(r, k):
    r.open(boxes=[servo(1)]).scan()
    r.write('GVL_Motor', 'VAR_GLOBAL\n    stArm : AXIS_REF;\nEND_VAR')
    x = r.bind()
    return x['axes'][0]['axis_ref'] == 'GVL_Motor.stArm' and 'AXIS_REF' not in r.text() and x['result'] == 'BOUND'


@q('I27', '接到已有的 PLC 变量，其余不动（auto=false）')
def _(r, k):
    r.open(boxes=line(di(2), do(3))).scan()
    r.write('GVL_Hand', 'VAR_GLOBAL\n    bStart AT %I* : BOOL;\n    bLamp AT %Q* : BOOL;\nEND_VAR')
    p = 'TIID^EtherCAT Master^Term 1 (EK1100)^'
    x = r.bind(auto=False, points=[{'io': p + 'Term 2 (EL1008)^Channel 3^Input', 'var': 'GVL_Hand.bStart'}, {'io': p + 'Term 3 (EL2008)^Channel 1^Output', 'var': 'GVL_Hand.bLamp'}])
    return x['result'] == 'BOUND' and len(x['bound']) == 2 and r.links() == 2 and not r.text()


@q('I28', '方向接反：输入端子接到 %Q* 变量，报错误而不是假装成功')
def _(r, k):
    r.open(boxes=line(di(2))).scan()
    r.write('GVL_Hand', 'VAR_GLOBAL\n    bLamp AT %Q* : BOOL;\nEND_VAR')
    x = r.bind(auto=False, points=[{'io': 'TIID^EtherCAT Master^Term 1 (EK1100)^Term 2 (EL1008)^Channel 1^Input', 'var': 'GVL_Hand.bLamp'}])
    return x['result'] == 'PARTIAL' and '%I*' in x['failed'][0]['problem'] and r.links() == 0


@q('I29', '通道写错、写两遍：什么都不做，并给出最接近的')
def _(r, k):
    r.open(boxes=line(di(2))).scan()
    p = 'TIID^EtherCAT Master^Term 1 (EK1100)^Term 2 (EL1008)^Channel 1^'
    a = r.refuse(points=[{'io': p + 'Inputt', 'var': 'bA'}])
    b = r.refuse(points=[{'io': p + 'Input', 'var': 'bA'}, {'io': p + 'Input', 'var': 'bB'}])
    d = r.refuse(points=[{'io': p + 'Input', 'var': 'bA'}, {'io': p.replace('Channel 1', 'Channel 2') + 'Input', 'var': 'bA'}])
    return a['code'] == 'OBJECT_NOT_FOUND' and 'Channel 1^Input' in a['hint'] and b['code'] == d['code'] == 'INVALID_ARGS' and not r.text()


@q('I30', '自己起名：第 1 路叫 bEStop，其余自动')
def _(r, k):
    r.open(boxes=line(di(2))).scan()
    x = r.bind(points=[{'io': 'TIID^EtherCAT Master^Term 1 (EK1100)^Term 2 (EL1008)^Channel 1^Input', 'var': 'bEStop'}])
    return len(x['bound']) == 8 and 'bEStop AT %I* : BOOL;' in r.text()


@q('I31', '工程里已有手写的 GVL_IO：不碰它，自动用别的名字；点名要写进手写的 GVL 则拒绝')
def _(r, k):
    r.open(boxes=line(di(2))).scan()
    r.write('GVL_IO2', 'VAR_GLOBAL\n    bMine : BOOL;\nEND_VAR')
    t = r.text('GVL_IO2')
    old = r.text('GVL_IO')
    e = r.refuse(gvl='GVL_IO2')
    return e['code'] == 'OBJECT_EXISTS' and r.text('GVL_IO2') == t and r.bind()['gvl'] == 'GVL_IoBind' and old and r.text('GVL_IO') == old


@q('I32', '工程原来就编译不过：不链接，给出错误')
def _(r, k):
    r.open(boxes=line(di(2))).scan()
    k.call('plc_write_object', project=r.sln, kind='PROGRAM', name='P_Bad', declaration='PROGRAM P_Bad\nVAR\nEND_VAR', implementation='nNope := 1;')
    e = r.refuse()
    return e['code'] == 'BUILD_FAILED' and e['items'] and r.links() == 0


@q('I33', '编译后变量没有出现在过程映像：逐个报告，不说成功')
def _(r, k):
    r.open(boxes=line(di(2)), no_image=True).scan()
    BRIDGE.call('fake_setup', {'tree': {'TIPC^PLC1': ['PLC1 Project', 'PLC1 Instance'], 'TIPC^PLC1^PLC1 Instance': ['PlcTask Inputs'], 'TIPC^PLC1^PLC1 Instance^PlcTask Inputs': []}})
    x = r.bind()
    return x['result'] == 'PARTIAL' and len(x['failed']) == 8 and not x['bound']


@q('I34', '模拟量：默认只要数值；include=all 才带状态位')
def _(r, k):
    r.open(boxes=line(ai(4))).scan()
    a, b = r.bind(dry_run=True), r.bind(dry_run=True, include='all')
    return [x['type'] for x in a['io']] == ['INT', 'INT'] and len(b['io']) == 8 and any('Status^Underrange' in x['io'] for x in b['io'])


@q('I35', '同名端子、中文名端子：变量名不重复、合法')
def _(r, k):
    r.open(boxes=line(di(2), dict(di(3), name='急停端子'), dict(di(4), name='左侧端子'))).scan()
    x = r.bind()
    n = re.findall(r'(?m)^\s*(\w+) AT ', r.text())
    return x['result'] == 'BOUND' and len(n) == 24 == len({i.lower() for i in n}) and all(re.fullmatch(r'[A-Za-z]\w{0,60}', i) for i in n) and '急停端子' in r.text()


@q('I36', '绑定不需要控制方式：默认离线模式也能对手动加的 IO 绑定')
def _(r, k):
    r.open().scan()
    c.RUN_SESSION = c.CONTROL = False
    return r.bind()['result'] == 'BOUND' and len(k.t.POPUPS) == 1


# ------------------------------------------------------------------ C++ in one call
WIZ = {
    'vcx': '''<?xml version="1.0" encoding="utf-8"?>
<Project DefaultTargets="Build" xmlns="http://schemas.microsoft.com/developer/msbuild/2003">
  <PropertyGroup Label="Globals">
    <RootNamespace>@P</RootNamespace>
  </PropertyGroup>
  <ItemGroup>
@I  </ItemGroup>
  <ItemGroup>
    <None Include="@P.tmc" />
  </ItemGroup>
</Project>
''',
    'h': '''#pragma once
#include "@PServices.h"

class C@M
\t: public ITComObject
\t, public ITcCyclic
{
public:
\tC@M();
///<AutoGeneratedContent id="InterfaceMembers">
\tvirtual HRESULT TCOMAPI CycleUpdate(ITcTask* ipTask, ITcUnknown* ipCaller, ULONG_PTR context);
///</AutoGeneratedContent>
protected:
///<AutoGeneratedContent id="Members">
///</AutoGeneratedContent>
\tULONG m_counter;
};
''',
    'cpp': '''#include "@M.h"

C@M::C@M()
\t: m_counter(0)
{
}

///<AutoGeneratedContent id="ImplementationOf_ITcCyclic">
HRESULT C@M::CycleUpdate(ITcTask* ipTask, ITcUnknown* ipCaller, ULONG_PTR context)
{
\tHRESULT hr = S_OK;
///</AutoGeneratedContent>

\t// TODO: Replace the sample with your cyclic code
\tm_counter+=m_Inputs.Value;
\tm_Outputs.Value=m_counter;

\treturn hr;
}

HRESULT C@M::AddModuleToCaller()
{
\tHRESULT hr = S_OK;
\treturn hr;
}
''',
    'tmc': '''\t\t<Module GUID="@G">
\t\t\t<Name>C@M</Name>
\t\t\t<Contexts>
\t\t\t\t<Context>
\t\t\t\t\t<Id>1</Id>
\t\t\t\t</Context>
\t\t\t</Contexts>
\t\t\t<Parameters>
\t\t\t\t<Parameter>
\t\t\t\t\t<Name>Parameter</Name>
\t\t\t\t\t<BaseType>UDINT</BaseType>
\t\t\t\t\t<PTCID>#x00000001</PTCID>
\t\t\t\t</Parameter>
\t\t\t</Parameters>
\t\t\t<DataAreas>
''' + ''.join(f'''\t\t\t\t<DataArea>
\t\t\t\t\t<AreaNo AreaType="{t}">{n}</AreaNo>
\t\t\t\t\t<Name>{a}</Name>
\t\t\t\t\t<ContextId>1</ContextId>
\t\t\t\t\t<ByteSize>4</ByteSize>
\t\t\t\t\t<Symbol>
\t\t\t\t\t\t<Name>Value</Name>
\t\t\t\t\t\t<BitSize>32</BitSize>
\t\t\t\t\t\t<BaseType>UDINT</BaseType>
\t\t\t\t\t\t<BitOffs>0</BitOffs>
\t\t\t\t\t</Symbol>
\t\t\t\t</DataArea>
''' for n, a, t in ((0, 'Inputs', 'InputDst'), (1, 'Outputs', 'OutputSrc'))) + '''\t\t\t</DataAreas>
\t\t</Module>
'''}
LOW = dict(name='Drv', module='Filter', inputs=[{'name': 'Raw', 'type': 'LREAL'}, {'name': 'Reset', 'type': 'BOOL'}], outputs=[{'name': 'Smooth', 'type': 'LREAL', 'comment': '滤波后'}],
           parameters=[{'name': 'Alpha', 'type': 'LREAL', 'default': '0.1'}], state='double m_fOld = 0.0;',
           code='if (m_Inputs.Reset)\n{\n    m_fOld = m_Inputs.Raw;\n}\nm_fOld += m_Alpha * (m_Inputs.Raw - m_fOld);\nm_Outputs.Smooth = m_fOld;')


def program(r, k, expect=None, start=True, **kw):
    if start:
        r.open(boxes=[], session=False, cpp_files=WIZ, **{a: kw.pop(a) for a in ('cpp_errors', 'gen_deaf', 'no_instance_here', 'context_from') if a in kw})
    x = k.raw('cpp_program', **dict(LOW, **kw))
    LAST.update(x=x)
    return x


def source(r, name):
    return next(fs.resolve(r.sln)[1].parent.rglob(name)).read_text(encoding='utf-8-sig').replace('\r\n', '\n')


@q('C01', '一次做完低通滤波模块：工程、接口、代码、编译、实例、1 ms 任务、PLC 变量和链接')
def _(r, k):
    x = program(r, k)
    t = r.text('GVL_Drv')
    return (x['result'] == 'READY' and x['build'] == 'SUCCESS' and x['instance'] == 'TIXC^Drv^Filter_Obj1' and x['task'] == 'DrvTask' and len(x['linked']) == 3 and not x['problems']
            and 'fFilter_Raw AT %Q* : LREAL;' in t and 'bFilter_Reset AT %Q* : BOOL;' in t and 'fFilter_Smooth AT %I* : LREAL;' in t and r.links() == 3 and x['evidence'] == 'MOCK' and not k.t.POPUPS)


@q('C02', '代码写在自动生成段外面、return 前面；向导的示例代码和示例变量清掉')
def _(r, k):
    program(r, k)
    t, h = source(r, 'Filter.cpp'), source(r, 'Filter.h')
    body = t[t.index('::CycleUpdate'):t.index('::AddModuleToCaller')]
    return (body.index('</AutoGeneratedContent>') < body.index('cycle begin') < body.index('m_Outputs.Smooth') < body.index('cycle end') < body.index('return hr;') and 'm_counter+=' not in t and 'TODO' not in t
            and 'Value;' not in source(r, 'DrvServices.h') and 'double m_fOld = 0.0;' in h and h.index('m_fOld') < h.index('};'))


@q('C03', '再次调用换一段代码：只替换自己写的那段，不重复建实例、任务和链接')
def _(r, k):
    program(r, k)
    x = program(r, k, start=False, code='m_Outputs.Smooth = 2.0 * m_Inputs.Raw;', state='')
    t, h = source(r, 'Filter.cpp'), source(r, 'Filter.h')
    return x['result'] == 'READY' and not x['instance_created'] and x['plc_variables'] == [] and t.count('cycle begin') == 1 and 'm_Alpha' not in t and '2.0 * m_Inputs.Raw' in t and 'm_fOld' not in h and r.links() == 3


@q('C04', '变量名大小写写错：编译之前就指出行号，什么都不建')
def _(r, k):
    x = program(r, k, code='double f = 1.0;\nm_Outputs.Smooth = m_Inputs.raw;')
    return x['code'] == 'CHECK_FAILED' and x['problems'][0]['line'] == 2 and 'raw' in x['error'] and not r.tree('TIXC')


@q('C05', '异常、Windows 接口、周期里申请内存、死循环：都拒绝')
def _(r, k):
    a = [program(r, k, start=i == 0, code=s) for i, s in enumerate(('try { } catch (...) { }', 'Sleep(1);', 'double* p = new double[4];', 'while (true) { }'))]
    return all(x['code'] == 'CHECK_FAILED' for x in a) and not r.tree('TIXC')


@q('C06', '少一个括号；类型写成 STRING；同名输入两次')
def _(r, k):
    a = program(r, k, code='if (m_Inputs.Reset) { m_fOld = 0.0;')
    b = program(r, k, start=False, inputs=[{'name': 'Raw', 'type': 'STRING'}])
    d = program(r, k, start=False, inputs=LOW['inputs'] + [{'name': 'raw', 'type': 'INT'}])
    return a['code'] == b['code'] == d['code'] == 'CHECK_FAILED' and '没有结束' in a['error'] and 'STRING' in b['error'] and '两次' in d['error']


@q('C07', '编译出错：换算成用户代码里的行号，不加实例')
def _(r, k):
    x = program(r, k, cpp_errors=[{'level': 'error', 'text': "error C2065: 'm_fOld2': undeclared identifier", 'file': 'Filter.cpp', 'at': 'm_fOld += ', 'line': 0, 'project': 'Drv'}])
    return x['code'] == 'BUILD_FAILED' and x['items'][0]['code_line'] == 5 and x['items'][0]['code'].startswith('m_fOld +=') and r.tree('TIXC^Drv') == [] and r.links() == 0


@q('C08', '代码生成器没有反应：停下说明，不写周期代码')
def _(r, k):
    x = program(r, k, gen_deaf=True)
    return x['code'] == 'NOT_APPLIED' and 'Raw' in x['missing'] and 'cycle begin' not in source(r, 'Filter.cpp')


@q('C09', '不能在 C++ 工程节点下加实例：改放到 TcCOM Objects')
def _(r, k):
    x = program(r, k, no_instance_here=True)
    return x['result'] == 'READY' and x['instance'].startswith('TIRC^TcCOM Objects^Filter_Obj1') and r.links() == 3


@q('C10', '上下文编号从 1 开始的模块：以读回为准')
def _(r, k):
    a = program(r, k, context_from=1)
    b = program(r, k, context_from=7)
    return a['context'] == 1 and a['result'] == 'READY' and b['result'] == 'PARTIAL' and any('Context' in t for t in b['todo'])


@q('C11', '没有签名证书：说清楚激活前要做什么，不问密码、不说已经能运行')
def _(r, k):
    os.environ.pop('TcSignTwinCatCertName', None)
    x = program(r, k)
    os.environ['TcSignTwinCatCertName'] = 'SecretName'
    try:
        y = program(r, k, start=False)
    finally:
        del os.environ['TcSignTwinCatCertName']
    return not x['signing']['certificate_chosen'] and '密码只由本人输入' in str(x['signing']) and y['signing'] == {'certificate_chosen': True} and 'SecretName' not in str(y) and '没有激活' in x['not_verified']


@q('C12', '同一工程加第二个模块；以前的模块不受影响')
def _(r, k):
    program(r, k)
    old = source(r, 'Filter.cpp')
    x = program(r, k, start=False, module='Ramp')
    return x['project'] == '已有' and x['module'] == '新建' and x['result'] == 'READY' and source(r, 'Filter.cpp') == old and r.links() == 6 and x['task'] == 'DrvTask' and r.text('GVL_Drv').count(' AT ') == 6


@q('C13', '后来加了一个输出：实例还是旧的，提醒 Reload TMC，不说已经接好')
def _(r, k):
    program(r, k)
    x = program(r, k, start=False, outputs=LOW['outputs'] + [{'name': 'Speed', 'type': 'LREAL'}])
    return x['result'] == 'PARTIAL' and any('Reload TMC' in t for t in x['todo']) and [v['area'] + '.' + v['variable'] for v in x['interface_changes']] == ['Outputs.Speed']


@q('C14', '已有变量换类型：拒绝，旧接口不动')
def _(r, k):
    program(r, k)
    old = source(r, 'Drv.tmc')
    x = program(r, k, start=False, inputs=[{'name': 'Raw', 'type': 'INT'}, LOW['inputs'][1]])
    return x['code'] == 'OBJECT_EXISTS' and source(r, 'Drv.tmc') == old


@q('C15', 'dry_run 只检查；数组输入变成 PLC 的数组')
def _(r, k):
    a = program(r, k, dry_run=True)
    n = r.tree('TIXC')
    x = program(r, k, start=False, inputs=LOW['inputs'] + [{'name': 'Buf', 'type': 'INT', 'elements': 8}])
    return a['dry_run'] and n == [] and x['result'] == 'READY' and 'ARRAY [0..7] OF INT' in r.text('GVL_Drv')


# ------------------------------------------------------------------ an activation that hangs
LICENSE = {'title': 'TwinCAT License', 'text': ['License for TC1200 is missing. Create a trial license?'], 'buttons': ['&Yes', '&No']}


def activate(r, k, pc=None, blocked=None, **state):
    r.open(boxes=[])
    k.call('xae_build')
    k.t.POPUPS.clear()
    if state:
        r.set(**state)
    with Pc(**(pc or {})), On() as m:
        if blocked:
            m.blocked, bringup.T['system'] = '' if blocked is True else blocked, 1 if blocked is True else 8
        t0 = time.time()
        x = k.raw('xae_activate')
        r.seconds, r.m = time.time() - t0, m
    return x


@q('A01', '激活时弹出许可证窗口：几秒内停下，说出窗口内容、卡在哪一步、要人做什么')
def _(r, k):
    x = activate(r, k, ask=[dict(LICENSE)])
    return (x['code'] == 'XAE_DIALOG' and r.seconds < 6 and 'TC1200' in x['error'] and x['phase'] == '激活配置' and x['cause']['code'] == 'LICENSE' and '7 Days' in x['hint']
            and x['dialogs'][0]['buttons'] == ['&Yes', '&No'] and k.desk.rows()[0]['state'] == 'dialog')


@q('A02', '用户点完后 XAE 接着做完：不用重新激活，能继续调用')
def _(r, k):
    activate(r, k, ask=[dict(LICENSE)])
    k.desk.press(k.desk.rows()[0]['pid'] + 200000, {'text': '&Yes', 'id': 6, 'hwnd': 0})
    time.sleep(0.3)
    x = k.call('xae_status')
    return x['started'] and sum(y == 'activate' for y in BRIDGE.call('fake_state', {'key': 'log'})['value']) == 1


@q('A03', '只有“取消”的进度窗口不算卡住；做完照常报告')
def _(r, k):
    x = activate(r, k, ask=[{'title': 'Activating', 'text': ['Copy files'], 'buttons': ['Cancel'], 'for_s': 1.5}])
    return x.get('success') and x['verdict'] == 'RUNNING'


@q('A04', '激活前 XAE 已经开着对话框：根本不发出激活')
def _(r, k):
    r.open(boxes=[])
    k.call('xae_build')
    k.desk.change(k.desk.rows()[0]['pid'], state='dialog', dialog={'title': 'Save?', 'text': ['Save changes?'], 'buttons': ['Yes', 'No']})
    with On():
        x = k.raw('xae_activate')
    k.desk.change(k.desk.rows()[0]['pid'], state='visible', dialog=None)
    return x['code'] == 'XAE_DIALOG' and '没有开始激活' in x['error'] and 'activate' not in BRIDGE.call('fake_state', {'key': 'log'})['value']


@q('A05', '启动失败退回 Config 且原因已知：马上报，不等满时间')
def _(r, k):
    r.open(boxes=[])
    k.call('xae_build')
    with On() as m:
        bringup.T['system'] = 8
        m.blocked = "TCRTIME: Start failed, AdsError 4132 (0x1024) incompatible software"
        t0 = time.time()
        x = k.raw('xae_activate')
    return x['verdict'] == 'NOT_RUN' and x['cause']['code'] == 'RT_CONFLICT' and time.time() - t0 < 4


# ------------------------------------------------------------------ logging in, and what this PC allows
class Pc:
    """with Pc(windows=22631, xar='3.1.4024.53'): what the service finds out about this PC."""
    def __init__(self, **h):
        self.h = {'windows': 19045, 'server': False, 'xar': '3.1.4024.53', 'hypervisor': False, 'vbs': 0, 'vt': True, 'events': [], **h}

    def __enter__(self):
        self.old, hostcheck.HOST = hostcheck.HOST, self.h

    def __exit__(self, *a):
        hostcheck.HOST = self.old


def codes(**h):
    p = Pc(**h)
    return [x['code'] for x in hostcheck.problems(p.h)]


def login(r, k, start=True, pc=None, before=None, **machine):
    r.open(boxes=[])
    k.call('xae_build')
    k.t.POPUPS.clear()
    if before:
        r.set(**before)
    with Pc(**(pc or {})), On(**machine) as m:
        t0 = time.time()
        x = k.raw('xae_plc_login', start=start)
        r.seconds, r.m = time.time() - t0, m
    return x


@q('L01', 'TwinCAT 在 Config 时登录：不弹窗、不发命令，说清要先进入 Run')
def _(r, k):
    x = login(r, k, running=False)
    return x['code'] == 'NOT_RUN' and 'plc_deploy' in x['hint'] and not r.m.ops and not k.t.POPUPS and 'cause' not in x


@q('L02', '4024.53 装在 Windows 11 上：登录和激活失败时直接说出这个原因')
def _(r, k):
    x = login(r, k, running=False, pc={'windows': 22631})
    y = activate(r, k, pc={'windows': 22631}, blocked=True)
    return (x['code'] == 'NOT_RUN' and x['cause']['code'] == 'WINDOWS_11' and '4024.68' in x['hint'] and not r.m.ops[1:]
            and y['verdict'] == 'NOT_RUN' and y['cause']['code'] == 'WINDOWS_11' and '4024.68' in y['next'])


@q('L03', 'VBS 正在运行、XAE 报 4132：原因是虚拟化层，交给管理员决定，不让人自己关')
def _(r, k):
    y = activate(r, k, pc={'vbs': 2, 'hypervisor': True}, blocked='AdsError 4132 (0x1024) incompatible software')
    return y['verdict'] == 'NOT_RUN' and y['cause']['code'] == 'HYPERVISOR' and '4132' in y['cause']['message'] and '管理员' in y['next'] and '降低' in y['next']


@q('L04', '在 Run 时登录：下载、启动，用任务周期计数证明')
def _(r, k):
    x = login(r, k)
    return x['success'] and x['login'] and x['verdict'] == 'RUNNING' and x['plcs'][0]['executing'] and len(k.t.POPUPS) == 1


@q('L05', '登录时 XAE 弹出对话框：几秒内停下，给出窗口内容')
def _(r, k):
    x = login(r, k, before={'ask_login': {'title': 'TcXaeShell', 'text': ['Application MAIN does not exist on target. Create and download?'], 'buttons': ['&Yes', '&No']}})
    k.desk.press(k.desk.rows()[0]['pid'] + 200000, {'text': '&Yes', 'id': 6, 'hwnd': 0})
    time.sleep(0.3)
    return not x['success'] and x['verdict'] == 'DOWNLOAD_FAILED' and not x['login'] and x['plcs'][0]['dialogs'][0]['title'] == 'TcXaeShell' and '不要重新登录' in x['next'] and r.seconds < 8


@q('L06', '只下载不启动：READY，不说成在运行')
def _(r, k):
    x = login(r, k, start=False)
    return x['success'] and x['verdict'] == 'READY' and x['plcs'][0]['state'] == 'STOP' and '没有启动' in x['meaning']


@q('L07', '版本和系统的组合：支持的不报，读不到的不当成有问题，也不当成通过')
def _(r, k):
    nothing = hostcheck.describe({})
    return (codes() == [] and codes(windows=22631) == ['WINDOWS_11'] and codes(windows=22631, xar='3.1.4024.68') == [] and codes(windows=26100, xar='3.1.4026.15') == ['WINDOWS_11']
            and codes(windows=26100, xar='3.1.4026.16') == [] and codes(windows=20348, server=True) == [] and codes(windows=26100, server=True) == [] and codes(windows=22631, xar=None) == [] and codes(vbs=1) == [] and codes(vbs=2) == ['HYPERVISOR']
            and codes(vt=False) == ['VT_OFF'] and codes(vt=False, hypervisor=True) == ['HYPERVISOR'] and hostcheck.problems({}) == [] and {v for _, v in nothing} == {'没有读到'})


@q('L08', 'XAE 没有报错时，从 Windows 日志里找 TwinCAT 写下的原因；平时停在 Config 不乱报原因')
def _(r, k):
    ev = ['TCRTIME: system clock setup failed, AdsError 4115 (0x1013)']
    y = activate(r, k, pc={'events': ev}, blocked=True)
    with Pc(events=ev), On(running=False):
        z = k.raw('tc_run_state')
    return y['cause']['code'] == 'RT_CLOCK' and '4115' in y['cause']['message'] and z['verdict'] == 'NOT_RUN' and 'cause' not in z


@q('L09', '版本从已安装程序里读：服务程序写着 3.1.0.2441 时不当成版本；两个版本并存时不猜')
def _(r, k):
    p = environment.pick_version
    many = [('Beckhoff TwinCAT 3.1 (Build 4024)', '3.1.4024.53'), ('Beckhoff TwinCAT 3 TF6250 Modbus TCP', '1.0.63'), ('Other', '3.1.4024.99')]
    return p(many, '3.1.0.2441')[0] == '3.1.4024.53' and p([], '3.1.0.2441')[0] is None and p([], '3.1.4024.68')[0] == '3.1.4024.68' and p(many + [('Beckhoff TwinCAT 3.1 XAR', '3.1.4024.68')], None)[0] is None


@q('L10', '诊断列出最近的激活和登录命令，包括被拒绝的')
def _(r, k):
    import main
    old, c.AUDIT_PATH = c.AUDIT_PATH, Path(tempfile.mkdtemp()) / 'audit_test.log'
    try:
        none = main.last_commands()
        c.AUDIT_PATH.write_text('broken\n' + '\n'.join(json.dumps({'time': f't{i}', 'tool': t, 'result': {'ok': False, 'code': 'OFFLINE_MODE'}}) for i, t in enumerate(['plc_change', 'xae_activate', 'xae_plc_login'])), encoding='utf-8')
        return none == [] and [x['tool'] for x in main.last_commands()] == ['xae_activate', 'xae_plc_login']
    finally:
        c.AUDIT_PATH.unlink(missing_ok=True)
        c.AUDIT_PATH = old


@q('L11', 'NetId 前四段和电脑 IP 不同：分开返回，并说明 NetId 不是 IP')
def _(r, k):
    r.open(boxes=[])
    old, c.HOST_IP = c.HOST_IP, '192.168.1.10'
    try:
        with On():
            x = k.call('ads_status')
    finally:
        c.HOST_IP = old
    return x['local_netid'] == '5.1.2.3.1.1' and x['pc_ipv4'][0] == '192.168.1.10' and '5.1.2.3' not in x['pc_ipv4'] and '不是 IP' in x['netid_note']


@q('L12', 'XAE 打不开：诊断列出看不见的、停在对话框上的 XAE 和崩溃次数；只读，不结束进程')
def _(r, k):
    import main
    r.open(boxes=[])
    pid = k.desk.rows()[0]['pid']
    said = lambda: '\n'.join(main.xae_report())
    ok = '窗口正常显示' in said()
    k.desk.change(pid, state='hidden')
    ok = ok and f'XAE 进程 {pid}' in said() and '窗口看不见' in said() and '任务管理器' in said()
    k.desk.change(pid, state='dialog', dialog={'title': 'Save?', 'text': ['Save changes?'], 'buttons': ['Yes', 'No']})
    ok = ok and '停在对话框上' in said() and 'Save?' in said()
    k.desk.change(pid, state='visible', dialog=None)
    return ok and len(k.desk.rows()) == 1 and '崩溃' in said()


def run(t, s):
    k = Kit(t, s)
    t.section(f'v4.5 IO 扫描绑定和 C++ 编程：自出 {len(Q)} 题（模拟的总线、XAE 和编译器）')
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
                print('  BAD', no, title, str(LAST.get('x'))[:3000] if os.environ.get('DBG') else '')
                continue
            k.ok(good, f'{no} {title}')
    finally:
        k.t.ANSWER['yes'] = True
        c.RUN_SESSION = c.CONTROL = False
        k.fresh(3)
