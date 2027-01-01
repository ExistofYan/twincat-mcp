"""Selftest part 16: the drive of a real motor. Own questions D01-D40, with wrong inputs and an XAE that accepts a value and does not take it.
TCMCP_SELFTEST=check_v44 [TCMCP_DRIVEQ=D06,D21] python server/main.py selftest. XAE, bus and drive are simulated: everything here is MOCK."""
import os, re, struct
import common as c
from bank import samples as S
from check_v3 import Kit
from lib import fs, links, tsx
from tools import drive as D, mapping, monitor
from tools.automation import BRIDGE

M20 = 1048576
ROT = {'counts_per_motor_rev': M20, 'gear_ratio': 101, 'units_per_output_rev': 360, 'unit': '°', 'motor_max_rpm': 3000}
AXV, ENC, DRV = 'AxisParam/Velo/', 'Encoder/EncParam/', 'Drive/DrvParam/'
DR = 'TIID^Master^Drive 1'
Q = []


def q(no, title):
    def deco(fn):
        Q.append((no, title, fn))
        return fn
    return deco


def cmd(index, data, sub=0, fixed=False, extra=''):
    return (f'<InitCmd{" Fixed=\"true\"" if fixed else ""}{extra}><Transition>PS</Transition><Comment><![CDATA[a & b]]></Comment><Timeout>0</Timeout><Ccs>1</Ccs>'
            f'<Index>{index}</Index><SubIndex>{sub}</SubIndex><Data>{data}</Data></InitCmd>')


FIXED = cmd(0x1C12, '0300001602160416', fixed=True, extra=' CompleteAccess="true"')
MODE_PDO = re.compile(r'<Entry Name="Modes of operation" .*?</Entry>')


class Rig:
    """One opened project with a master and drives, in the file and in the (simulated) XAE tree."""
    n = 0

    def __init__(self, k):
        self.k = k

    def open(self, device=None, boxes=('Drive 1', 'Drive 2'), axes=(), **state):
        Rig.n += 1
        k, name = self.k, f'V44Q{Rig.n}'
        k.fresh(3)
        k.call('project_checkout', source='DemoMachine', name=name)
        self.sln = f'workspace/{name}/DemoMachine.sln'
        f = fs.resolve(tsx.Config(self.sln).rel)[1]
        t = f.read_text(encoding='utf-8')
        dev = (device or drives()).replace('</EtherCAT>', '<DcMode>' + b'DC-Synchron\0\0\0\0\0'.hex() + '</DcMode></EtherCAT>')
        t = re.sub(r'</Project>', lambda m: f'<Io>{dev}</Io>' + m[0], t, count=1)
        f.write_text(t, encoding='utf-8')
        k.call('xae_open', solution=self.sln)
        k.call('io_add', kind='ethercat_master', name='Master')
        for b in boxes:
            k.call('io_add', kind='box', name=b, parent='TIID^Master', product='EL7211-0010')
        self.set(coe={f'TIID^Master^{b}': [FIXED] for b in boxes}, **state)
        for a in axes:
            k.call('nc_add_axis', name=a)
        return self

    def set(self, **state):
        BRIDGE.call('fake_setup', state)

    def axis(self, name='Axis 1'):
        x = D._axis_xml(D._axis_path(name))
        out = {}

        def walk(e, base):
            for y in e:
                walk(y, base + y.tag + '/') if len(y) else out.__setitem__(base + y.tag, y.text)
        walk(x.find('NcAxisDef'), '')
        return out

    def coe(self, box='Drive 1'):
        return D._commands(D.tcobj.tree(BRIDGE.call('xml', {'path': 'TIID^Master^' + box, 'max': 100000})['xml']))

    def setup(self, axis='Axis 1', drive=DR, motor=ROT, **kw):
        return self.k.call('drive_setup', axis=axis, drive=drive, motor=motor, **kw)

    def refuse(self, axis='Axis 1', drive=DR, motor=ROT, **kw):
        return self.k.err('drive_setup', axis=axis, drive=drive, motor=motor, **kw)


def drives(n=2, mode_in_pdo=False, **kw):
    d = S.drives(n, **kw)
    return d if mode_in_pdo else MODE_PDO.sub('', d)


def box(name, typ, vendor='#x00000002', pdo=''):
    return f'<Device Id="1" DevType="111"><Name>Master</Name><Box Id="1" BoxType="9099"><Name>{name}</Name><EtherCAT VendorId="{vendor}" ProductCode="#x1" RevisionNo="#x1" Type="{typ}">{pdo}</EtherCAT></Box></Device>'


def has(row, *words):
    return all(any(w in x for x in row) for w in words)


near = lambda a, b: abs(float(a) - b) <= 1e-9 * max(1, abs(b))


# ------------------------------------------------------------------ numbers
@q('D01', '20 位编码器、减速比 101、旋转轴')
def _(r, k):
    p = k.call('drive_setup', axis='Axis 1', motor=ROT, dry_run=True)
    w = {x['element']: float(x['value']) if x['element'] != 'AxisParam/Unit' else x['value'] for x in p['writes']}
    return w[ENC + 'ScaleFactorNumerator'] == 360 and w[ENC + 'ScaleFactorDenominator'] == M20 * 101 and near(w[AXV + 'Maximum'], round(3000 / 60 * 360 / 101, 10)) and p['evidence'] == 'CALCULATED'


@q('D02', '丝杠导程 10 mm、减速 3:1')
def _(r, k):
    p = D.calc(dict(ROT, gear_ratio=3, units_per_output_rev=10, unit='mm'))
    return (p['numerator'], p['denominator']) == (10, 3145728) and near(p['motor_speed_limit'], 50 * 10 / 3)


@q('D03', '减速比不是整数：3591/187，不丢精度')
def _(r, k):
    p = D.calc(dict(ROT, gear_ratio=3591, gear_output_turns=187))
    turn = p['denominator'] / 187 * p['numerator'] / p['denominator']         # 3591 motor turns = 187 output turns
    return p['numerator'] == 360 * 187 and p['denominator'] == M20 * 3591 and near(turn, 360)


@q('D04', '编码器填成了位数 20')
def _(r, k):
    e = k.err('drive_setup', axis='A', motor=dict(ROT, counts_per_motor_rev=20), dry_run=True)
    return e['code'] == 'INVALID_ARGS' and '位数' in e['error'] and '1048576' in e['hint']


@q('D05', '缺减速比和最高转速：说出缺什么，不假设')
def _(r, k):
    e = k.err('drive_setup', axis='A', motor={'counts_per_motor_rev': M20, 'units_per_output_rev': 360}, dry_run=True)
    return e['code'] == 'MISSING_DATA' and e['missing'] == ['gear_ratio', 'motor_max_rpm']


@q('D06', '要求的速度超过电机能力')
def _(r, k):
    e = k.err('drive_setup', axis='A', motor=dict(ROT, max_velocity=400), dry_run=True)
    return e['code'] == 'INVALID_ARGS' and '178.217' in e['error']


@q('D07', '减速比填反了')
def _(r, k):
    return has(D.calc(dict(ROT, gear_ratio=1 / 101))['warnings'], '填反')


@q('D08', '编码器装在输出轴')
def _(r, k):
    p = D.calc(dict(ROT, encoder_on='load'))
    return (p['numerator'], p['denominator']) == (360, M20) and near(p['motor_speed_limit'], 50 * 360 / 101) and '输出轴' in D.checklist(dict(ROT, encoder_on='load'), p)[0]


@q('D09', '零、负数、非数字')
def _(r, k):
    return all(k.err('drive_setup', axis='A', motor=dict(ROT, **{f: v}), dry_run=True)['code'] == 'INVALID_ARGS' for f, v in (('gear_ratio', 0), ('counts_per_motor_rev', -5), ('motor_max_rpm', '3000'), ('soft_min', 5)))


@q('D10', '软限位写反；软限位超出 32 位计数范围')
def _(r, k):
    e = k.err('drive_setup', axis='A', motor=dict(ROT, soft_min=90, soft_max=-90), dry_run=True)
    p = D.calc(dict(ROT, gear_ratio=1, counts_per_motor_rev=2 ** 24, soft_min=-50000, soft_max=50000))
    return '不小于' in e['error'] and has(p['warnings'], '溢出') and near(p['range_units'], 2 ** 32 / 2 ** 24 * 360)


@q('D11', '很小和很大的数不写成科学计数')
def _(r, k):
    return [D.plain(x) for x in (1e-7, 0.1 + 0.2, 105906176.0, True, 1e20)] == ['0.0000001', '0.3', '105906176', 'true', '100000000000000000000']


# ------------------------------------------------------------------ one call
@q('D12', '一次配好：建轴、链接、模式、标度、速度，全部读回')
def _(r, k):
    r.open()
    k.call('motion_template', project=r.sln, parts=['nc'])
    k.call('xae_build')
    x = r.setup(plc_variable='GVL_Axis.stAxis1')
    a = r.axis()
    return (x['result'] == 'CONFIGURED' and x['axis_created'] and x['kind'] == 'CiA402' and x['evidence'] == 'MOCK' and x['saved'] and a['AxisIoType'] == 'CANopen-DS402' and a['IoItem/PathName'] == DR
            and float(a[ENC + 'ScaleFactorDenominator']) == M20 * 101 and a['AxisParam/Unit'] == '°' and near(a[AXV + 'Maximum'], round(50 * 360 / 101, 10)) and x['startup']['ok'] and len(x['links']['plc']) == 2)


@q('D13', '增益、跟随误差监视一个字节都不动')
def _(r, k):
    r.open(axes=['Axis 1'])
    before = r.axis()
    x = r.setup()
    after = r.axis()
    keep = [f for f in before if f.startswith('Controller/')]
    sent = str([y for y in x['written']])
    return len(keep) >= 4 and all(before[f] == after[f] for f in keep) and 'PosKp' not in sent and has(x['unchanged'], '跟随误差监视')


@q('D14', '再调用一次：不重复建轴、不重复链接、不重复写启动参数')
def _(r, k):
    r.open()
    r.setup()
    n, m = len(r.coe()), k.call('xae_mapping')['total']
    x = r.setup()
    return x['axis_created'] is False and 'note' in x['links'] and x['startup']['changed'] is False and len(r.coe()) == n and k.call('xae_mapping')['total'] == m


@q('D15', 'dry_run 什么都不改')
def _(r, k):
    r.open(axes=['Axis 1'])
    b, n = r.axis(), len(r.coe())
    x = r.setup(dry_run=True)
    return x['dry_run'] and r.axis() == b and len(r.coe()) == n and k.call('xae_mapping')['total'] == 0 and x['startup']['changed'] and next(w for w in x['writes'] if w['element'] == AXV + 'Maximum')['now'] == '2000'


@q('D16', '原来的点动速度比新的最大速度还快：降下来并说明')
def _(r, k):
    r.open(axes=['Axis 1'])
    x = r.setup()
    a, top = r.axis(), 50 * 360 / 101
    return near(a[AXV + 'FastManual'], round(top * .1, 10)) and near(a[AXV + 'SlowManual'], round(top * .02, 10)) and has([w['why'] for w in x['written']], '降到')


@q('D17', '指定的速度、加速度、软限位、方向都写入并读回')
def _(r, k):
    r.open()
    x = r.setup(motor=dict(ROT, max_velocity=90, jog_fast=20, jog_slow=2, acceleration=300, deceleration=300, jerk=3000, soft_min=-170, soft_max=170, invert=True))
    a = r.axis()
    return ([a[AXV + n] for n in ('Maximum', 'FastManual', 'SlowManual')] == ['90', '20', '2'] and a[ENC + 'SoftEndMinControl/Range'] == '-170' and a[ENC + 'SoftEndMaxControl/Enable'] == 'true'
            and a[ENC + 'Inverse'] == a[DRV + 'Inverse'] == 'true' and a['AxisParam/Dynamic/Jerk'] == '3000' and x['problems'] == [])


@q('D18', 'XAE 接受了但没有生效的参数：报出来')
def _(r, k):
    r.open(axis_deaf=[ENC + 'ScaleFactorDenominator'])
    x = r.setup()
    return x['result'] == 'PARTIAL' and has(x['problems'], 'ScaleFactorDenominator') and any(w.get('applied') is False for w in x['written'])


@q('D19', '旧版本没有分母：合成一个系数')
def _(r, k):
    r.open(axis_without=[ENC + 'ScaleFactorDenominator'])
    x = r.setup()
    return near(float(r.axis()[ENC + 'ScaleFactorNumerator']) * 1e6, round(360 / (M20 * 101) * 1e6, 9)) and x['problems'] == []


@q('D20', '轴类型改变会清掉标度：先链接再写')
def _(r, k):
    r.open(axes=['Axis 1'])
    r.setup()
    ops = [x for x in BRIDGE.call('fake_log')['log'] if x[0] == 'consume' and x[1].endswith('^Axis 1')]
    kind = next(i for i, x in enumerate(ops) if 'AxisIoType' in x[2])
    scale = next(i for i, x in enumerate(ops) if 'ScaleFactorNumerator' in x[2])
    return kind < scale and r.axis()['Encoder/EncType'] == '19' and r.axis()[ENC + 'ScaleFactorNumerator'] == '360'


# ------------------------------------------------------------------ process data and mode
@q('D21', '过程数据里没有目标位置')
def _(r, k):
    r.open(re.sub(r'<Entry Name="Target position".*?</Entry>', '', drives()))
    e = r.refuse()
    return e['code'] == 'PDO_MISSING' and '0x607A' in e['error'] and k.call('xae_mapping')['total'] == 0


@q('D22', '有这个 PDO，但没有启用')
def _(r, k):
    d = drives().replace('</EtherCAT>', '<Pdo Name="CSV Outputs" Index="#x1602"><Entry Name="Target velocity" Index="#x60ff"><Type>DINT</Type></Entry></Pdo></EtherCAT>')
    r.open(re.sub(r'(SyncMan="2".*?)<Entry Name="Target velocity" Index="#x60ff"><Type>DINT</Type></Entry>', r'\1', d))
    e = r.refuse(motor=dict(ROT, mode='CSV'))
    return e['code'] == 'PDO_MISSING' and '1602' in e['error'] and '没有启用' in e['error']


@q('D23', '模式在过程数据里但没人写：会一直是 0')
def _(r, k):
    r.open(drives(mode_in_pdo=True))
    x = r.setup()
    r.set(links=links.parse(mapping.current()) + [('TIPC^PLC1^PLC1 Instance^PlcTask Outputs^MAIN.nMode', DR + '^Ch1 Outputs^Modes of operation')])
    y = r.setup()                                          # the PLC may write the mode; that is not a second master
    return x['result'] == 'INCOMPLETE' and has(x['todo'], '一直是 0') and 'startup' not in x and not any('一直是 0' in t for t in y['todo'])


@q('D24', '启动列表写 CSP，其他条目原样保留')
def _(r, k):
    old = [FIXED, cmd(0x2010, 'e803', 1), cmd(0x60C2, '02', 1)]
    r.open()
    r.set(coe={DR: old, 'TIID^Master^Drive 2': [FIXED]})
    r.setup()
    now = r.coe()
    t = [(x.findtext('Index'), x.findtext('SubIndex'), x.findtext('Data'), x.findtext('Comment')) for x in now]
    return t[:3] == [('7186', '0', '0300001602160416', 'a & b'), ('8208', '1', 'e803', 'a & b'), ('24770', '1', '02', 'a & b')] and t[3][:3] == ('24672', '0', '08') and now[0].get('CompleteAccess') == 'true' and len(t) == 4


@q('D25', '启动列表里原来是 PP（1）：换成 CSP，不留两条')
def _(r, k):
    r.open()
    r.set(coe={DR: [cmd(0x6060, '01')]})
    x = r.setup()
    return x['startup']['old'] == 1 and [y.findtext('Data') for y in r.coe()] == ['08']


@q('D26', '固定的模式条目不能改：说明，不假装成功')
def _(r, k):
    r.open()
    r.set(coe={DR: [cmd(0x6060, '03', fixed=True)]})
    x = r.setup()
    return x['result'] == 'INCOMPLETE' and has(x['todo'], '固定') and [y.findtext('Data') for y in r.coe()] == ['03']


@q('D27', '写启动列表时丢了别的条目：放弃')
def _(r, k):
    r.open(coe_loses=True)
    e = r.refuse()
    return e['code'] == 'NOT_APPLIED' and e['lost_entries'][0].startswith('0x1C12') and e['rolled_back']


@q('D28', '启动列表没有写进去')
def _(r, k):
    r.open(coe_deaf=True)
    x = r.setup()
    return x['result'] == 'INCOMPLETE' and x['startup']['ok'] is False and has(x['todo'], '没有出现')


@q('D29', 'CSV：写 9，并说明换算还要按手册填')
def _(r, k):
    r.open()
    x = r.setup(motor=dict(ROT, mode='CSV'))
    return r.coe()[-1].findtext('Data') == '09' and x['result'] == 'INCOMPLETE' and has(x['todo'], '0x60FF')


# ------------------------------------------------------------------ wrong connections
@q('D30', '两根轴接同一个驱动器')
def _(r, k):
    r.open()
    r.setup()
    e = r.refuse(axis='Axis 2')
    return e['code'] == 'IN_USE' and 'Axis 1' in e['error'] and D._axis_path('Axis 2') is None and r.setup(axis='Axis 2', drive='TIID^Master^Drive 2')['problems'] == []


@q('D31', '双轴驱动器：两个通道各接一根轴，不同对象')
def _(r, k):
    one = drives(1)
    second = ''.join(re.findall(r'<Pdo .*?</Pdo>', one)).replace('Ch1', 'Ch2').replace('#x16', '#x16').replace('"#x1600"', '"#x1610"').replace('"#x1a00"', '"#x1a10"')
    second = re.sub(r'#x60(\w\w)', lambda m: f'#x68{m[1]}', second)
    r.open(one.replace('</EtherCAT>', second + '</EtherCAT>'), boxes=('Drive 1',))
    a, b = r.setup(channel=0), r.setup(axis='Axis 2', channel=1)
    e, f = r.refuse(axis='Axis 3', channel=1), r.refuse(axis='Axis 3', channel=2)
    return (a['startup']['object'], b['startup']['object']) == ('0x6060', '0x6860') and r.axis('Axis 2')['IoItem/Channel'] == '1' and e['code'] == 'IN_USE' and '只有 2 个通道' in f['error']


@q('D32', 'PLC 已经在直接写这个驱动器')
def _(r, k):
    r.open()
    r.set(links=[('TIPC^PLC1^PLC1 Instance^PlcTask Outputs^GVL_Servo.nTarget', DR + '^Ch1 Outputs^Target position')])
    e = r.refuse()
    return e['code'] == 'IN_USE' and 'PLC' in e['error'] and D._axis_path('Axis 1') is None


@q('D33', '路径写错；指到耦合器；认不出类型')
def _(r, k):
    r.open(box('Term 1', 'EK1100'), boxes=('Term 1',))
    return r.refuse(drive='TIID^Master^Driv 1')['code'] == 'OBJECT_NOT_FOUND' and r.refuse(drive='TIID^Master^Term 1')['code'] == 'UNKNOWN_DRIVE'


@q('D34', 'XAE 没有建立驱动器链接：不说成功')
def _(r, k):
    r.open(box('Servo 1', 'SV-9', '#x00000999'), boxes=('Servo 1',))
    x = r.setup(drive='TIID^Master^Servo 1', interface='CiA402')
    return x['result'] == 'PARTIAL' and has(x['problems'], '没有接上')


@q('D35', 'AX5000：轴类型 Sercos，不写 CoE 模式')
def _(r, k):
    r.open(box('Drive 1', 'AX5203-0000-0010'), boxes=('Drive 1',))
    x = r.setup()
    return x['kind'] == 'SoE' and r.axis()['AxisIoType'] == 'Sercos' and 'startup' not in x and has(x['todo'], 'Drive Manager 2') and r.refuse(interface='CiA402')['code'] == 'INVALID_ARGS'


@q('D36', '倍福步进端子：参考速度由端子决定，不乱写')
def _(r, k):
    r.open(box('Drive 1 (EL7041)', 'EL7041-0000-0026'), boxes=('Drive 1 (EL7041)',))
    x = r.setup(drive='TIID^Master^Drive 1 (EL7041)')
    return x['kind'] == 'Beckhoff' and 'AxisIoType' not in r.axis() and r.axis()[DRV + 'Analog/VeloReferenz'] == '2200' and has(x['todo'], '0x8012')


@q('D37', 'TwinSAFE 路径拒绝；离线时没有打开方案')
def _(r, k):
    r.open()
    a = r.refuse(drive='TISC^Safety^Drive 1')['code']
    k.fresh(3)
    return a == 'SAFETY_READ_ONLY' and r.refuse()['code'] == 'NO_SOLUTION'


# ------------------------------------------------------------------ looking
@q('D38', 'drive_info：说清是什么、差什么')
def _(r, k):
    r.open()
    x = k.call('drive_info', project=r.sln)
    d = x['drives'][0]
    return x['drive_count'] == 2 and d['kind'] == 'CiA402' and d['modes'] == {'CSP': '可以用', 'CSV': '可以用'} and has(d['todo'], '还没有接 NC 轴', '工作模式 0x6060') and '驱动器' in x['what_is_a_drive']


def live(k, **over):
    b = monitor.BACKEND
    v = {(0x6041, 0): struct.pack('<H', 0x1637), (0x6060, 0): b'\x08', (0x6061, 0): b'\x08', (0x603F, 0): b'\0\0', (0x6064, 0): struct.pack('<i', 5000), (0x6502, 0): struct.pack('<I', 0x3A0),
         (0x608F, 1): struct.pack('<I', M20), (0x608F, 2): struct.pack('<I', 1)}
    v.update(over.get('v', {}))
    old = dict(b.coe)
    b.coe.update({(1001, i << 16 | s): bytearray(x) for (i, s), x in v.items()})
    try:
        return k.call('drive_status', slave=1001, **{a: x for a, x in over.items() if a != 'v'})
    finally:
        b.coe.clear()
        b.coe.update(old)


@q('D39', 'drive_status：使能、CSP、分辨率一致')
def _(r, k):
    k.fresh(3)
    x = live(k, counts_per_motor_rev=M20)
    return x['status']['state'] == 'Operation enabled' and x['mode'].startswith('CSP') and x['scaling_matches'] and x['findings'] == [] and x['supported_modes'] == ['CSP', 'CSV', 'CST'] and '0x6091:01' in x['not_supported']


@q('D40', '驱动器里设了电子齿轮：标度差 8 倍，有故障码')
def _(r, k):
    k.fresh(3)
    u = lambda n: struct.pack('<I', n)
    x = live(k, counts_per_motor_rev=M20, v={(0x603F, 0): struct.pack('<H', 0x7305), (0x6092, 1): u(131072), (0x6092, 2): u(1), (0x6091, 1): u(1), (0x6091, 2): u(1)})
    return x['drive_scaling']['counts_per_motor_rev'] == 131072 and x['scaling_matches'] is False and has(x['findings'], '不要使能', '故障码') and x['error']['code'] == '0x7305'


@q('D41', '一次做完整个工程：motor 数据随轴一起给')
def _(r, k):
    k.fresh(3)
    e = k.err('motion_project', name='V44bad', axes=[{'drive': 'Drive 1', 'motor': {'gear_ratio': 101}}], io=[{'name': 'Drive 1', 'product': 'EL7211-0010'}])
    e2 = k.err('motion_project', name='V44bad', axes=[{'drive': 'Drive 1', 'motor': dict(ROT, gaer=1)}], io=[{'name': 'Drive 1', 'product': 'EL7211-0010'}])
    x = k.call('motion_project', name='V44all', axes=[{'drive': 'Drive 1', 'drive_type': 'CANopen-DS402', 'motor': ROT}], io=[{'name': 'Drive 1', 'product': 'EL7211-0010'}])
    b = next(s for s in x['steps'] if s['step'] == '新建 NC 轴并绑定')['detail'][0]
    return e['code'] == 'MISSING_DATA' and e2['code'] == 'INVALID_ARGS' and not (fs.AREAS['workspace'] / 'V44bad').exists() and x['result'] == 'DONE' and b['written'] >= 9 and near(r.axis()[AXV + 'Maximum'], round(50 * 360 / 101, 10)) and has(x['todo'], '没有读到过程数据')


@q('D42', '这几个工具都不能使能、不能写驱动器')
def _(r, k):
    lv = {n: c.TOOLS[n][2] for n in ('drive_info', 'drive_setup', 'drive_status')}
    src = (c.ROOT / 'server' / 'tools' / 'drive.py').read_text(encoding='utf-8')
    return lv == {'drive_info': 'project', 'drive_setup': 'automation', 'drive_status': 'monitor'} and not re.search(r'coe_write|b\.write|activate\(|MC_Power|PosKp', src)


def run(t, s):
    k = Kit(t, s)
    t.section('v4.4 驱动器配置：自出 42 题（模拟的 XAE 和驱动器）')
    t.ANSWER['yes'] = True
    k.fresh(3)
    only = {x for x in os.environ.get('TCMCP_DRIVEQ', '').split(',') if x}
    r = Rig(k)
    for no, title, fn in Q:
        if only and no not in only:
            continue
        try:
            good = fn(r, k)
        except Exception as e:
            good, title = False, f'{title}：{type(e).__name__} {str(e)[:600]}'
        if not good and os.environ.get('TCMCP_KEEP_GOING'):
            print('  BAD', no, title)
            continue
        k.ok(good, f'{no} {title}')
    k.fresh(3)
