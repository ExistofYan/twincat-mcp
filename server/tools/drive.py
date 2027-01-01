"""The drive of a real motor: what it is, one call that connects it to an NC axis and enters the scaling, and a read-only look at the live drive.
Numbers come from the caller (nameplate, manual). Gains, monitoring limits, brakes and enabling are never touched; what is found there is only reported."""
import math, re
import xml.etree.ElementTree as ET
from decimal import Decimal
import common as c
from lib import codes, esi, links, offline, tcobj, tsx
from tools import automation, devices, engineering as eng, mapping, runtime, system
from tools.automation import BRIDGE
from tools.engineering import T_EDIT

KINDS = {'CiA402': ('CANopen-DS402', '用 CiA402 标准（CoE）通信的伺服驱动器，多数厂家都是这种；轴类型 CANopen-DS402'),
         'SoE': ('Sercos', '倍福 AX5000 一类的 SoE 驱动器；轴类型 Sercos。电机型号等在 Drive Manager 2 里选'),
         'Beckhoff': (None, '倍福伺服或步进端子、AX8000；TwinCAT 会自己识别轴类型。电机型号、电流在 Drive Manager 2 或 CoE 里设')}
STEP = 0x800                                   # CiA 402: objects of the next axis
MODE = {'CSP': 8, 'CSV': 9}
NEED = {'CSP': ((0x6040, '控制字'), (0x6041, '状态字'), (0x607A, '目标位置'), (0x6064, '实际位置')),
        'CSV': ((0x6040, '控制字'), (0x6041, '状态字'), (0x60FF, '目标速度'), (0x6064, '实际位置'))}
STEPPER = re.compile(r'(?i)\bE[LPJ]M?70\d')
SERVO = re.compile(r'(?i)\b(E[LPJ]M?7[0-4]\d\d|AX8\d|AMI8|AMP8|AX1\d{3})')
P = 'NcAxisDef/'
VELO = P + 'AxisParam/Velo/'
SCALE_N, SCALE_D = (P + 'Encoder/EncParam/ScaleFactor' + x for x in ('Numerator', 'Denominator'))
REFERENCE = P + 'Drive/DrvParam/Analog/VeloReferenz'
SLOW = (('FastManual', 0.10, 'jog_fast'), ('SlowManual', 0.02, 'jog_slow'), ('RefSearch', 0.02, None), ('RefSync', 0.02, None))
UNVERIFIED = '按倍福资料和公开的 TwinCAT 4026 工程数据编写，用模拟的 XAE 测试过；还没有在真实 XAE 和真实驱动器上验证'
N = lambda text, low=None: {'type': 'number', 'description': text, **({'exclusiveMinimum': low} if low is not None else {})}

MOTOR = {'counts_per_motor_rev': N('电机转一圈，驱动器实际位置（0x6064）变化多少。20 位编码器是 1048576；驱动器里设过电子齿轮时用换算后的值', 0),
         'gear_ratio': N('减速比 = 电机转数 / 输出转数，如 101；直连填 1。不是整数时填两个整数：gear_ratio=3591、gear_output_turns=187', 0), 'gear_output_turns': N('和 gear_ratio 对应的输出转数，默认 1', 0),
         'units_per_output_rev': N('输出轴转一圈是多少单位：旋转轴 360，丝杠填导程', 0), 'unit': c.S('单位名称，如 °、mm', 12), 'motor_max_rpm': N('电机铭牌或驱动器允许的最高转速（rpm），取小的那个', 0),
         'max_velocity': N('轴的最大速度（单位/s），不给就用电机最高转速换算出的值', 0), 'jog_fast': N('快速点动速度（单位/s）', 0), 'jog_slow': N('慢速点动速度（单位/s）', 0),
         'acceleration': N('默认加速度（单位/s²），不给不改', 0), 'deceleration': N('默认减速度（单位/s²），不给不改', 0), 'jerk': N('默认加加速度（单位/s³），不给不改', 0),
         'soft_min': N('软限位下限，和 soft_max 一起给'), 'soft_max': N('软限位上限'), 'invert': c.B('方向取反：编码器和驱动器一起取反。不给不改'),
         'encoder_on': c.S('编码器装在哪一侧，默认 motor；load 表示装在输出轴，counts_per_motor_rev 填输出轴一圈的计数', enum=('motor', 'load')),
         'mode': c.S('CSP 周期同步位置（默认，位置环在驱动器里），CSV 周期同步速度（位置环在 NC 里）', enum=tuple(MODE))}
REQUIRED = ('counts_per_motor_rev', 'gear_ratio', 'units_per_output_rev', 'motor_max_rpm')


# ------------------------------------------------------------------ numbers
def plain(v):
    """A number as TwinCAT writes it: no exponent, no digits that are only rounding."""
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, str):
        return v
    s = format(Decimal(repr(float(f'{v:.12g}'))), 'f')
    return s.rstrip('0').rstrip('.') if '.' in s else s


def same(a, b):
    try:
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-12)
    except (TypeError, ValueError):
        return (a or '').strip().lower() == (b or '').strip().lower()


def calc(m):
    """Everything that follows from the data of the motor and the gear, or a refusal that says which number cannot be right."""
    miss = [f'{k}（{MOTOR[k]["description"].split("。")[0]}）' for k in REQUIRED if m.get(k) is None]
    if miss:
        raise c.ToolError('MISSING_DATA', '还缺这些数据，没有用假设值代替：' + '；'.join(miss), '从电机铭牌、驱动器手册和减速机资料中查；缺任何一个，位置和速度都会是错的', missing=[k for k in REQUIRED if m.get(k) is None])
    counts, gear, out, unit = m['counts_per_motor_rev'], m['gear_ratio'], m.get('gear_output_turns') or 1, m['units_per_output_rev']
    if counts <= 64:
        raise c.ToolError('INVALID_ARGS', f'counts_per_motor_rev={plain(counts)} 像是编码器的位数，不是每圈计数', f'{plain(counts)} 位编码器每圈是 2 的 {plain(counts)} 次方' + (f' = {2 ** int(counts)}' if counts == int(counts) else ''))
    load = m.get('encoder_on') == 'load'
    per_motor = unit * out / gear
    top = m['motor_max_rpm'] / 60 * per_motor
    want = m.get('max_velocity') or top
    if want > top * (1 + 1e-9):
        raise c.ToolError('INVALID_ARGS', f'max_velocity {plain(want)} 超过电机能达到的 {plain(round(top, 6))}（{plain(m["motor_max_rpm"])} rpm ÷ 60 × {plain(per_motor)}）', '减小 max_velocity，或核对减速比和电机最高转速')
    num, den = (unit, counts) if load else (unit * out, counts * gear)
    warn = []
    if gear / out < 1:
        warn.append(f'减速比 {plain(gear / out)} 小于 1（增速）：如果是减速机，就是填反了')
    for k in ('jog_fast', 'jog_slow'):
        if m.get(k) and m[k] > want:
            raise c.ToolError('INVALID_ARGS', f'{k} {plain(m[k])} 大于最大速度 {plain(want)}')
    lo, hi = m.get('soft_min'), m.get('soft_max')
    if (lo is None) != (hi is None):
        raise c.ToolError('INVALID_ARGS', 'soft_min 和 soft_max 要一起给')
    if lo is not None and lo >= hi:
        raise c.ToolError('INVALID_ARGS', f'软限位下限 {plain(lo)} 不小于上限 {plain(hi)}')
    span = 2 ** 32 * num / den
    if lo is not None and max(abs(lo), abs(hi)) >= span / 2:
        warn.append(f'软限位超出 32 位位置计数能表示的范围 ±{span / 2:.6g}：计数会溢出')
    u = m.get('unit') or '单位'
    text = [f'每个计数 = {plain(num)} / {plain(den)} = {num / den:.6g} {u}',
            f'电机转一圈 = {plain(per_motor)} {u}；输出轴转一圈 = {plain(unit)} {u}',
            f'电机 {plain(m["motor_max_rpm"])} rpm = {plain(round(top, 6))} {u}/s；最大速度设为 {plain(round(want, 6))} {u}/s']
    return {'numerator': num, 'denominator': den, 'units_per_motor_rev': per_motor, 'motor_speed_limit': top, 'max_velocity': want, 'range_units': span, 'calculation': text, 'warnings': warn}


# ------------------------------------------------------------------ what the drive is
def _objects(pdos):
    """{object: [(pdo, entry)]}"""
    out = {}
    for p in pdos or ():
        for x in p['entries']:
            out.setdefault(int(x['index'][:4], 16), []).append((p, x))
    return out


def identify(box):
    """(kind or None, number of channels, evidence). Decided by the process data; the type name is only used when it says nothing."""
    have = _objects((box.get('pdos') or []) + (box.get('idle_pdos') or []))
    # a controlword is one 16-bit value on sub index 0; 0x6040:01 is also the fifth input of an ordinary EL1008
    ch = [n for n in range(8) if any(e['index'].endswith(':00') for _, e in have.get(0x6040 + n * STEP, ()))]
    if ch:
        return 'CiA402', len(ch), '过程数据里有控制字 0x6040'
    if 0x0086 in have or 0x0087 in have:
        return 'SoE', max(1, sum('master control' in x['name'].lower() for _, x in have.get(0x0086, []))), '过程数据里有 S-0-0134/S-0-0135'
    name = f'{box.get("type") or ""} {box["name"]}'
    if re.search(r'(?i)\bAX5\d', name):
        return 'SoE', 2 if re.search(r'(?i)\bAX52', name) else 1, '型号'
    if box.get('vendor') in (2, None) and SERVO.search(name):
        return 'Beckhoff', 2 if re.search(r'(?i)\b(AX82|E[LPJ]M?7[0-4]\d2)', name) else 1, '型号'
    return None, 0, '不是驱动器，或工程里没有它的过程数据'


def _solution_box(path):
    """The box as it is saved in the project, or None."""
    cfg = tsx.Config(c.STATE['solution'])
    return next((b for b in tsx.boxes(cfg, pdo='all')[1] if b['path'].lower() == path.lower()), None), cfg


def _known(box):
    return bool(box and (box.get('pdos') or box.get('idle_pdos')))


def _pdo(box, kind, ch, mode):
    """(objects that are not in the active process data, where 0x6060 is) for CiA402; other kinds use their own profile."""
    if kind != 'CiA402' or not _known(box):
        return [], None
    on, off = _objects(box.get('pdos')), _objects(box.get('idle_pdos'))
    miss = []
    for i, n in NEED[mode]:
        i += ch * STEP
        if i not in on:
            miss.append(f'0x{i:04X} {n}' + (f'（在 {off[i][0][0]["index"]} {off[i][0][0]["name"]} 里，没有启用）' if i in off else ''))
    return miss, on.get(0x6060 + ch * STEP)


# ------------------------------------------------------------------ start-up list of the drive
def _commands(root):
    e = root.find('EtherCAT/Slave/Mailbox/CoE/InitCmds')
    return list(e) if e is not None else []


def _mode_entry(cmds, index):
    hit = [x for x in cmds if esi.num(esi.txt(x, 'Index')) == index and (esi.num(esi.txt(x, 'SubIndex')) or 0) == 0]
    val = None
    if hit:
        try:
            val = int.from_bytes(bytes.fromhex(esi.txt(hit[-1], 'Data')), 'little', signed=True)
        except ValueError:
            pass
    return hit, val


def _startup(drive, index, value, dry):
    """Make sure that the start-up list writes the mode. The list is replaced as a whole, so every other entry is sent back as it was and counted afterwards."""
    read = lambda: tcobj.tree(BRIDGE.call('xml', {'path': drive, 'max': 3000000}, timeout=T_EDIT)['xml'])
    root = read()
    if root.find('EtherCAT/Slave/Mailbox/CoE') is None:
        return {'ok': False, 'object': f'0x{index:04X}', 'problem': '驱动器节点里没有 CoE 启动列表，工作模式要在驱动器或 XAE 的 Startup 页设'}
    cmds = _commands(root)
    hit, old = _mode_entry(cmds, index)
    row = {'object': f'0x{index:04X}', 'old': old, 'value': value, 'entries': len(cmds)}
    if old == value:
        return dict(row, ok=True, changed=False)
    if any((x.get('Fixed') or '').lower() in ('true', '1') for x in hit):
        return dict(row, ok=False, problem=f'启动列表里的 0x{index:04X} 是设备描述固定写的 {old}，不能改；在 XAE 里换 PDO 组合或同步方式')
    if dry:
        return dict(row, ok=True, changed=True)
    e = ET.Element('InitCmd')
    for k, v in (('Transition', 'PS'), ('Comment', 'Modes of operation'), ('Timeout', '0'), ('Ccs', '1'), ('Index', str(index)), ('SubIndex', '0'), ('Data', f'{value:02x}')):
        ET.SubElement(e, k).text = v
    keep = [x for x in cmds if x not in hit]
    body = ''.join(ET.tostring(x, encoding='unicode') for x in [*keep, e])
    BRIDGE.call('consume', {'path': drive, 'xml': f'<TreeItem><EtherCAT><Slave><Mailbox><CoE><InitCmds>{body}</InitCmds></CoE></Mailbox></Slave></EtherCAT></TreeItem>'}, timeout=T_EDIT)
    now = _commands(read())
    sig = lambda x: (esi.num(esi.txt(x, 'Index')), esi.num(esi.txt(x, 'SubIndex')), esi.txt(x, 'Transition'), esi.txt(x, 'Data').lower())
    left = [sig(x) for x in now]
    lost = [s for s in map(sig, keep) if s not in left]
    if lost:
        mapping._discard(f'写入启动列表后有 {len(lost)} 条原有参数消失，已放弃', lost_entries=[f'0x{i or 0:04X}:{s or 0:02X} {t} {d}' for i, s, t, d in lost[:20]])
    ok = _mode_entry(now, index)[1] == value
    return dict(row, ok=ok, changed=ok, entries=len(now), **({} if ok else {'problem': 'XAE 接受了，但启动列表里没有出现：在驱动器的 Startup 页手动添加'}))


# ------------------------------------------------------------------ the axis
def _axis_path(axis):
    """The path of the axis, or None when there is none of this name."""
    if '^' in axis:
        if mapping.suggest(axis):
            raise c.ToolError('OBJECT_NOT_FOUND', '没有这根轴：' + axis, '给轴名可以自动新建')
        return axis
    hit = [f'TINC^{t["name"]}^Axes^{k["name"]}' for t in eng._children('TINC') or [] for k in eng._children(f'TINC^{t["name"]}^Axes') or [] if k['name'].lower() == axis.lower()]
    if len(hit) > 1:
        raise c.ToolError('AMBIGUOUS', '不止一根轴叫 ' + axis, '给完整路径', candidates=hit)
    return hit[0] if hit else None


def _axis_xml(path):
    return tcobj.tree(BRIDGE.call('xml', {'path': path, 'max': 3000000}, timeout=T_EDIT)['xml'])


def _val(root, key):
    e = root.find('./' + key) if root is not None else None
    return (e.text or '').strip() if e is not None else None


def _fval(root, key):
    try:
        return float(_val(root, key))
    except (TypeError, ValueError):
        return None


def _io(root):
    ch = _val(root, P + 'IoItem/Channel')
    return _val(root, P + 'IoItem/PathName') or '', int(ch) if (ch or '').isdigit() else 0


def _rivals(apath, drive, ch, channels, rows, box):
    """Nobody else may command this drive: neither the PLC directly nor another axis on the same channel. The PLC may write the mode, limits or outputs."""
    have = _objects((box or {}).get('pdos'))
    names = {e['name'].lower() for i in (0x6040, 0x607A, 0x60FF, 0x6071) for _, e in have.get(i + ch * STEP, ())}
    command = (lambda x: x.split('^')[-1].lower() in names) if names else (lambda x: re.search(r'(?i)control ?word|target|command value|\^(position|velocity)$', x))
    under = lambda x: x.lower().startswith(drive.lower() + '^')
    plc = [q for q in rows if any(map(under, q)) and any(re.search(r'(?i)^TIPC\^.* Outputs\^', x) for x in q)]
    plc = [q for q in plc if any(under(x) and command(x) for x in q)]
    if plc and (channels <= 1 or box and any(p['name'] in x for i in (0x6040, 0x607A, 0x60FF, 0x6071) for p, _ in have.get(i + ch * STEP, ()) for q in plc for x in q)):
        raise c.ToolError('IN_USE', 'PLC 程序已经在直接写这个驱动器，NC 轴不能再写同一个输出，没有改动', '只能留一种控制方式：先用 xae_link(unlink=true) 取消 PLC 的链接，或不用 NC 轴', links=[{'a': a, 'b': b} for a, b in plc[:20]])
    others = {m[1] for q in rows if any(map(under, q)) for x in q for m in [re.match(r'(?i)(TINC\^[^^]+\^Axes\^[^^]+)\^', x)] if m and m[1].lower() != apath.lower()}
    for o in sorted(others):
        d, k = _io(_axis_xml(o))
        if channels <= 1 or not d or d.lower() == drive.lower() and k == ch:
            raise c.ToolError('IN_USE', f'这个驱动器' + (f'的通道 {ch}' if channels > 1 else '') + f' 已经接在 {o} 上，没有改动', '多轴驱动器给不同的 channel；接错了就先取消旧轴的链接', axis=o)
    return ['PLC 也在写这个多轴驱动器：确认写的是另一个通道，' + '；'.join(f'{a} ↔ {b}' for a, b in plc[:5])] if plc else []


def _writes(m, k, root, stepper):
    """[(element, value, why)] for the axis. Speeds that do not fit below the new maximum are lowered; nothing is raised unless it was asked for."""
    top = k['max_velocity']
    w = [(SCALE_N, k['numerator'], '编码器标度分子'), (SCALE_D, k['denominator'], '编码器标度分母')]
    if root is not None and _val(root, SCALE_D) is None:        # TwinCAT before the denominator existed
        w = [(SCALE_N, k['numerator'] / k['denominator'], '编码器标度（这个版本只有一个系数）')]
    if m.get('unit'):
        w.append((P + 'AxisParam/Unit', m['unit'], '单位'))
    if not stepper:
        w.append((REFERENCE, k['motor_speed_limit'], '参考速度 = 电机最高转速'))
    w += [(VELO + 'Maximum', top, '最大速度'), (VELO + 'Fast', top, '快速速度，不超过最大速度')]
    for name, part, arg in SLOW:
        old = _fval(root, VELO + name)
        if arg and m.get(arg):
            w.append((VELO + name, m[arg], '指定值'))
        elif old is None or old > top * part:
            w.append((VELO + name, top * part, f'原来的值相对最大速度太快，先降到最大速度的 {part:.0%}，可以再改'))
    for a, e in (('acceleration', 'Acceleration'), ('deceleration', 'Deceleration'), ('jerk', 'Jerk')):
        if m.get(a):
            w.append((P + 'AxisParam/Dynamic/' + e, m[a], '指定值'))
    if m.get('soft_min') is not None:
        for s, v in (('Min', m['soft_min']), ('Max', m['soft_max'])):
            w += [(P + f'Encoder/EncParam/SoftEnd{s}Control/Range', v, '软限位'), (P + f'Encoder/EncParam/SoftEnd{s}Control/Enable', True, '软限位')]
    if m.get('invert') is not None:
        w += [(P + 'Encoder/EncParam/Inverse', m['invert'], '方向'), (P + 'Drive/DrvParam/Inverse', m['invert'], '方向，和编码器一致')]
    return w


def _look(root, m, k):
    """What stays as it is and why somebody should look at it."""
    out = []
    u = m.get('unit') or _val(root, P + 'AxisParam/Unit') or '单位'
    d = P + 'Controller/CtrParam/PosDiffControl/'
    if _val(root, d + 'Enable') is not None:
        on = _val(root, d + 'Enable') == 'true'
        out.append(f'跟随误差监视{"开着" if on else "是关的"}，上限 {_val(root, d + "Range")} {u}（没有改，由负责的工程师按机械定）')
    a = _fval(root, P + 'AxisParam/Dynamic/Acceleration')
    if a and not m.get('acceleration'):
        out.append(f'默认加速度 {plain(a)} {u}/s² 没有改：从零到最大速度 {k["max_velocity"] / a:.3g} s，按减速机和电机的允许转矩核对')
    if m.get('soft_min') is None and _val(root, P + 'Encoder/EncParam/SoftEndMinControl/Enable') == 'false':
        out.append('软限位没有开：有行程限制的关节要给 soft_min、soft_max')
    return out


def checklist(m, k, ch=0):
    """For the person at the machine. Measured before anything is enabled."""
    u = m.get('unit') or '单位'
    out = '输出轴' if m.get('encoder_on') == 'load' else '电机轴'
    one = m['units_per_output_rev'] if out == '输出轴' else k['units_per_motor_rev']
    return [f'不使能，抱闸允许时用手把{out}转一圈：轴位置应变化 {plain(round(one, 6))} {u}，驱动器 0x6064 应变化 {plain(m["counts_per_motor_rev"])}。数值不对就不要使能，先改标度',
            '同一方向转动时，核对位置增大的方向是否是要求的正方向；相反时用 invert=true（编码器和驱动器一起取反）',
            '确认急停、STO、限位和抱闸已经单独测试过，关节脱开负载或有人能立刻按急停',
            f'第一次由现场的人使能，用慢速点动（不超过 {plain(round(m.get("jog_slow") or k["max_velocity"] * 0.02, 6))} {u}/s）走一小段，看实际位置是否跟随、跟随误差是否稳定',
            '反向再走一次，之后才逐步加速；出现跟随误差报警时先查标度和方向，不要放宽监视']


# ------------------------------------------------------------------ tools
@c.tool('drive_info', '看工程里的驱动器（drive）：是哪一类（CiA402、SoE、倍福端子）、几个通道、过程数据够不够用 CSP/CSV、启动列表写了什么模式、同步方式、接在哪根 NC 轴上、轴的标度和速度设了没有，以及还差什么。只读工程文件，不接触设备。', ('project',),
        params={'project': c.S('.sln 或 .tsproj'), 'drive': c.S('只看名称或路径含此文字的驱动器', 200)}, group='project')
def drive_info(project, drive=None):
    cfg = tsx.Config(project)
    axs, tasks = tsx.axes(cfg), tsx.nc_tasks(cfg)
    rows = []
    for b in tsx.boxes(cfg, pdo='all')[1]:
        kind, n, why = identify(b)
        if not kind:
            continue
        on = [a for a in axs if any(x['to'].lower().startswith(b['path'].lower() + '^') for x in a['io_links'])]
        d = {'drive': b['path'], 'type': b.get('type'), 'kind': kind, 'about': KINDS[kind][1], 'decided_by': why, 'channels': n, 'dc_mode': b.get('dc_mode'), 'startup_entries': len(b.get('startup_list') or []),
             'nc_axis_type': KINDS[kind][0] or '自动识别', 'axes': []}
        todo = []
        if kind == 'CiA402':
            d['modes'] = {}
            for ch in range(n):
                for mode in MODE:
                    miss, _ = _pdo(b, kind, ch, mode)
                    d['modes'][f'通道{ch} {mode}' if n > 1 else mode] = '可以用' if not miss else '缺 ' + '、'.join(miss)
                i = 0x6060 + ch * STEP
                s = [x for x in b.get('startup_list') or [] if x.get('index') == f'16#{i:04X}:00']
                if s:
                    d['startup_mode'] = codes.MODES.get(s[-1].get('value'), str(s[-1].get('value')))
                elif i not in _objects(b.get('pdos')):
                    todo.append(f'启动列表和过程数据里都没有工作模式 0x{i:04X}')
        if b['disabled']:
            todo.append('已禁用')
        if b.get('dc_mode') is not None and not re.search(r'(?i)dc|sync ?0', b['dc_mode']) or kind == 'CiA402' and not b.get('dc_mode'):
            todo.append('没有看到 DC 同步方式：位置和速度周期同步模式一般要选 DC（按驱动器手册）')
        for a in on:
            p = a['set_values']
            d['axes'].append({'axis': a['path'], 'scaling': f'{p["scale_numerator"]} / {p.get("scale_denominator", 1)}' if 'scale_numerator' in p else None, 'max_velocity': p.get('max_velocity'),
                              'plc_linked': bool(a['plc_links'])})
            if 'scale_numerator' not in p:
                todo.append(f'{a["name"]} 的标度还是默认值，位置和速度都不对')
            if not a['plc_links']:
                todo.append(f'{a["name"]} 没有接 PLC 的 AXIS_REF')
        if len(on) < n:
            todo.append('还没有接 NC 轴' if not on else f'{n} 个通道只接了 {len(on)} 根轴')
        d['todo'] = todo
        rows.append(d)
    rows = system._pick(rows, drive, 'drive') if drive and rows else rows
    return {'file': cfg.rel, 'drive_count': len(rows), 'drives': rows[:60], 'nc_tasks': tasks, 'evidence': 'SOURCE_ONLY',
            'what_is_a_drive': 'drive 就是驱动器：接收 NC 轴每个周期给的目标位置或速度，控制电机电流去跟随，再把编码器位置送回来。NC 轴和驱动器之间要配三样东西：链接、标度（多少计数是一个单位）、工作模式',
            'next': 'drive_setup 一次配好（先用 dry_run=true 看计算结果）' if rows else '工程里没有认出驱动器：用 io_read 看从站，新驱动器用 io_catalog 查型号后 io_add 添加'}


@c.tool('drive_setup', '把一个真实驱动器和一根 NC 轴一次配好（只改工作副本）：识别驱动器类型 → 核对过程数据够不够 → 按编码器、减速比、导程算出标度和速度 → 没有轴就新建 → 链接轴、驱动器和 PLC → 启动列表写工作模式 → 写轴参数 → 全部读回核对。'
        '标度、转速只用给出的数据，缺了就停下说缺哪个。不改增益和监视限值，不激活、不使能。dry_run=true 只计算和列出要写的值；这时可以不给 drive。', ('axis', 'motor'),
        params={'axis': c.S('NC 轴名（没有就新建）或完整路径', 300), 'motor': c.O(MOTOR, (), '电机、减速机和速度数据，来自铭牌和手册'), 'drive': c.S('驱动器的 IO 路径，如 TIID^Device 1 (EtherCAT)^Drive 1', 400), 'channel': c.I('多轴驱动器的通道，从 0 开始，默认 0', 0, 7),
                'plc_variable': c.S('PLC 中的 AXIS_REF 变量，如 GVL_Axis.stAxis1；已经接好可以不给', 240, pattern=r'[A-Za-z_]\w*(\.\w+|\[\d+\])+'), 'plc': c.S('PLC 名称，只有一个时可省略', 63),
                'interface': c.S('认不出驱动器时由你指定：CiA402（多数第三方伺服）、SoE（AX5000）、Beckhoff（倍福端子、AX8000）', enum=tuple(KINDS)), 'esi': c.S('驱动器的 ESI 文件，用来核对是否支持所选模式'),
                'dry_run': c.B('只看不写，默认 false')}, group='automation', readonly=False)
def drive_setup(axis, motor, drive=None, channel=0, plc_variable=None, plc=None, interface=None, esi=None, dry_run=False):
    k = calc(motor)
    if not drive:
        if not dry_run:
            raise c.ToolError('INVALID_ARGS', '没有给 drive', '用 drive_info 查驱动器路径；只想看计算结果用 dry_run=true')
        return {'dry_run': True, 'calculation': k['calculation'], 'warnings': k['warnings'], 'writes': [{'element': e[len(P):], 'value': plain(v), 'why': y} for e, v, y in _writes(motor, k, None, False)],
                'on_site': checklist(motor, k), 'evidence': 'CALCULATED'}
    offline.check_safety('link', {'a': 'TINC', 'b': drive})
    eng._need_open()
    return configure(axis, motor, k, drive, channel, plc_variable, plc, interface, esi, dry_run)


def configure(axis, m, k, drive, ch, plc_variable, plc, interface, esi_file, dry):
    from tools import motion
    mode, warn, todo = m.get('mode') or 'CSP', list(k['warnings']), []
    near = mapping.suggest(drive)
    if near:
        raise c.ToolError('OBJECT_NOT_FOUND', '没有这个驱动器：' + drive, '可能是：' + '、'.join(near['did_you_mean'][:3]) if near['did_you_mean'] else '用 drive_info 或 xae_tree(path="TIID", depth=4) 查看', path_problems=[near])
    box, cfg = _solution_box(drive)
    kind, n, why = identify(box) if box else (None, 0, '保存的工程里没有它的过程数据')
    if interface and kind and interface != kind:
        raise c.ToolError('INVALID_ARGS', f'这个驱动器是 {kind}（{why}），不是 {interface}', '去掉 interface')
    if not kind and not interface:
        raise c.ToolError('UNKNOWN_DRIVE', '认不出这是哪类驱动器：' + why, '看驱动器手册：CoE/CiA402 给 interface="CiA402"，AX5000 给 "SoE"，倍福伺服端子给 "Beckhoff"。路径要指到驱动器本身，不是耦合器')
    if not kind:
        kind, why = interface, '由调用者指定'
    if n and ch >= n:
        raise c.ToolError('INVALID_ARGS', f'这个驱动器只有 {n} 个通道，没有通道 {ch}', '通道从 0 开始')
    if box and box['disabled']:
        raise c.ToolError('DISABLED', '驱动器在工程里是禁用的，没有改动', '先在 XAE 里启用，或用 xae_set_disabled')
    name = f'{(box or {}).get("type") or ""} {drive.split("^")[-1]}'
    stepper = kind == 'Beckhoff' and bool(STEPPER.search(name))
    if esi_file:
        warn += _esi_check(esi_file, box, mode)
    miss, in_pdo = _pdo(box, kind, ch, mode)
    if miss:
        raise c.ToolError('PDO_MISSING', f'{mode} 需要的数据不在过程数据里：' + '、'.join(miss) + '。没有改动', '在 XAE 驱动器的 Process Data 页启用含这些对象的 PDO（或换 PDO 组合），保存后再调用')
    if kind == 'CiA402' and not _known(box):
        todo.append('没有读到过程数据，不能确认 PDO 里有 ' + '、'.join(f'0x{i + ch * STEP:04X}' for i, _ in NEED[mode]))
    if kind == 'CiA402' and box and not re.search(r'(?i)dc|sync ?0', box.get('dc_mode') or ''):
        todo.append(f'没有看到 DC 同步方式：在驱动器的 DC 页按手册选择，周期和 NC 任务一致')
    if mode == 'CSV':
        todo.append('CSV：目标速度的换算（轴 Drive 的 Output Scaling Factor Velocity）取决于驱动器 0x60FF 的单位，要按驱动器手册填；位置环增益由工程师定')
    if stepper:
        todo.append('步进端子的参考速度由端子的速度范围（0x8012:05）决定，没有写；按端子手册填 Reference Velocity')
    if kind != 'CiA402' and mode == 'CSV':
        todo.append('工作模式在 Drive Manager 2 或端子的 CoE 里选，本工具没有写')
    path = _axis_path(axis)
    rows = links.parse(mapping.current())
    warn += _rivals(path or '', drive, ch, n or 1, rows, box)
    root = _axis_xml(path) if path else None
    old_drive, old_ch = _io(root) if root is not None else ('', 0)
    linked = path is not None and any(any(x.lower().startswith(path.lower() + '^') for x in q) and any(x.lower().startswith(drive.lower() + '^') for x in q) for q in rows)
    kept = linked and old_drive.lower() == drive.lower() and old_ch == ch and (not KINDS[kind][0] or _val(root, P + 'AxisIoType') == KINDS[kind][0])
    out = {'axis': path or axis, 'axis_created': path is None, 'drive': drive, 'channel': ch, 'kind': kind, 'decided_by': why, 'nc_axis_type': KINDS[kind][0] or '自动识别', 'mode': mode, 'calculation': k['calculation']}
    if old_drive and old_drive.lower() != drive.lower():
        warn.append(f'这根轴原来接的是 {old_drive}，' + ('会改接' if dry else '已改接'))
    cycle = next((t['cycle_ms'] for t in tsx.nc_tasks(cfg) if t['name'] and 'SAF' in t['name'].upper()), None)
    start = None
    if kind == 'CiA402' and not in_pdo:
        start = _startup(drive, 0x6060 + ch * STEP, MODE[mode], dry)
    if dry:
        shown = [{'element': e[len(P):], 'now': _val(root, e), 'value': plain(v), 'why': y} for e, v, y in _writes(m, k, root, stepper)]
        return dict(out, dry_run=True, writes=shown, startup=start, relink=not kept, warnings=warn, todo=todo, unchanged=_look(root, m, k) if root is not None else [], on_site=checklist(m, k), nc_cycle_ms=cycle, next='核对数字后去掉 dry_run 再调用')
    if path is None:
        path = out['axis'] = eng.nc_add_axis(axis)['axis_path']
    # The link comes first: TwinCAT chooses encoder and drive for the axis type and may reset their parameters.
    bad = []
    if not kept or plc_variable:
        more = {} if kept else {'drive': drive, 'channel': ch, **({'drive_type': KINDS[kind][0]} if KINDS[kind][0] else {})}
        r = motion.nc_axis_link(path, plc_variable=plc_variable, plc=plc if plc_variable else None, **more)
        out['links'] = {'plc': r['plc_links'], 'drive': r['drive_links']}
        bad += [f'{x}没有接上' for x in r['not_linked']]
    else:
        out['links'] = {'note': '已经接好，没有重复链接'}
    root = _axis_xml(path)
    if KINDS[kind][0] and _val(root, P + 'AxisIoType') not in (None, KINDS[kind][0]):
        bad.append(f'轴类型读回来是 {_val(root, P + "AxisIoType")}，不是 {KINDS[kind][0]}')
    want = _writes(m, k, root, stepper)
    absent = [e for e, _, _ in want if _val(root, e) is None]
    if absent:
        bad.append('轴的 XML 里没有这些参数，没有写：' + '、'.join(e[len(P):] for e in absent))
    todo_w = [(e, v, y) for e, v, y in want if e not in absent]
    got = eng.apply_values(path, {e: plain(v) for e, v, _ in todo_w})['changes'] if todo_w else []
    out['written'] = [{'element': g['element'][len(P):], 'old': g['old'], 'value': g['now'], 'why': y, **({} if same(g['requested'], g['now']) else {'requested': g['requested'], 'applied': False})} for g, (_, _, y) in zip(got, todo_w)]
    bad += [f'{x["element"]} 要写 {x["requested"]}，读回来是 {x["value"]}' for x in out['written'] if x.get('applied') is False]
    if start is not None:
        out['startup'] = start
        if not start['ok']:
            todo.append(start['problem'])
    now = links.parse(mapping.current())
    if in_pdo and not any(x.lower().startswith(drive.lower() + '^') and x.split('^')[-1].lower() == e['name'].lower() for _, e in in_pdo for q in now for x in q):
        todo.append(f'工作模式 0x{0x6060 + ch * STEP:04X} 在过程数据里，但没有变量写它，会一直是 0：把它移出 PDO，或在 PLC 里链接并写 {MODE[mode]}')
    if not any(any(x.lower().startswith(path.lower() + '^') for x in q) and any(x.upper().startswith('TIPC^') for x in q) for q in now):
        todo.append('轴还没有接 PLC：给 plc_variable 再调用一次')
    root = _axis_xml(path)
    if kind != 'CiA402':
        todo.append('电机型号、额定电流和反馈类型在 Drive Manager 2（TE5950）里选，会写进启动列表')
    out.update(result='PARTIAL' if bad else 'INCOMPLETE' if todo else 'CONFIGURED', problems=bad, todo=todo, warnings=warn, unchanged=_look(root, m, k), nc_cycle_ms=cycle, on_site=checklist(m, k),
               evidence='NATIVE_XAE' if automation.BRIDGE_IS_REAL() else 'MOCK', not_verified=UNVERIFIED, next='xae_build 编译 → drive_info 复查 → 工程师核对后激活；on_site 由现场的人按顺序做')
    return eng._modified(out)


def _esi_check(file, box, mode):
    vendor, devs = devices._esi(file)
    pc = devices._num(box['product'], 'product') if box and box.get('product') else None
    hit = [d for d in devs if d['product'] == pc] if pc is not None else devs
    if not hit:
        return [f'ESI 文件里没有工程中这个型号（{box["product"]}）：文件可能不是这台驱动器的']
    if pc is None and len(devs) > 1:
        return ['ESI 文件里有多个型号，没有核对']
    d = sorted(hit, key=lambda x: x['revision'] or 0)[-1]
    s = esi.support(*esi.detail(d))['modes'][mode]
    return ([f'ESI 的 0x6502 没有声明支持 {mode}'] if s['declared_in_6502'] is False else []) + ([f'ESI 里没有能放进过程数据的对象：{"、".join(s["missing_in_pdo"])}'] if s['missing_in_pdo'] else [])


LIVE = (('status', 0x6041, 0, 'UINT'), ('mode_request', 0x6060, 0, 'SINT'), ('mode', 0x6061, 0, 'SINT'), ('error', 0x603F, 0, 'UINT'), ('position', 0x6064, 0, 'DINT'), ('supported', 0x6502, 0, 'UDINT'),
        ('enc_counts', 0x608F, 1, 'UDINT'), ('enc_revs', 0x608F, 2, 'UDINT'), ('gear_motor', 0x6091, 1, 'UDINT'), ('gear_shaft', 0x6091, 2, 'UDINT'), ('feed', 0x6092, 1, 'UDINT'), ('feed_revs', 0x6092, 2, 'UDINT'))


@c.tool('drive_status', '读取现场 CiA402 驱动器的当前状态（只读，不使能、不改参数）：状态字解码、工作模式、故障码含义、实际位置，以及驱动器里的编码器分辨率和电子齿轮，并算出电机一圈对应多少计数，用来核对标度。', ('slave',),
        params={'slave': c.I('从站 EtherCAT 地址（如 1001）', 1, 65535), 'channel': c.I('多轴驱动器的通道，从 0 开始，默认 0', 0, 7), 'counts_per_motor_rev': N('工程里用的每圈计数，给了就和驱动器里的核对', 0), 'master_netid': runtime.NETID}, group='monitor')
def drive_status(slave, channel=0, counts_per_motor_rev=None, master_netid=None):
    m = runtime._master(master_netid)
    v, no = {}, []
    for name, i, sub, typ in LIVE:
        i += channel * STEP
        try:
            v[name] = runtime.coe_read(slave, i, sub, typ, None, m).get('value')
        except c.ToolError as e:
            if name == 'status':
                raise c.ToolError(e.code, f'读不到状态字 0x{i:04X}：{e.error}', '确认从站地址、驱动器已上电到 PREOP 以上；AX5000 和倍福伺服端子不用 0x6041，看 Drive Manager 2', **e.extra)
            no.append(f'0x{i:04X}:{sub:02X}')
    out = {'slave': slave, 'channel': channel, 'status': codes.status_word(v['status'], v.get('mode')), 'mode': codes.MODES.get(v.get('mode'), v.get('mode')), 'mode_requested': codes.MODES.get(v.get('mode_request'), v.get('mode_request')), 'position_counts': v.get('position')}
    find = []
    if v.get('error'):
        hit = codes.look(v['error'], ('emcy',))
        out['error'] = {'code': f'0x{v["error"]:04X}', 'meaning': [h['text'] for h in hit] or '厂家自定义，查驱动器手册'}
        find.append('驱动器有故障码：先按手册排除原因，再由现场的人复位')
    if v.get('supported') is not None:
        out['supported_modes'] = [x for x, b in esi.MODE_BIT.items() if v['supported'] >> b & 1]
    if v.get('mode_request') is not None and v.get('mode') is not None and v['mode'] != v['mode_request']:
        find.append('请求的模式和实际模式不一致')
    r = lambda a, b: v[a] / v[b] if v.get(a) and v.get(b) else None
    enc, gear, feed = r('enc_counts', 'enc_revs'), r('gear_motor', 'gear_shaft'), r('feed', 'feed_revs')
    counts = feed / (gear or 1) if feed else enc
    out['drive_scaling'] = {'encoder_counts_per_rev': enc, 'gear_6091': gear, 'feed_6092': feed, 'counts_per_motor_rev': counts, 'how': '进给常数 0x6092 ÷ 电子齿轮 0x6091' if feed else '编码器分辨率 0x608F' if enc else '驱动器没有提供，按手册或手转一圈实测'}
    if counts_per_motor_rev and counts:
        ok = math.isclose(counts, counts_per_motor_rev, rel_tol=1e-6)
        out['scaling_matches'] = ok
        if not ok:
            find.append(f'工程按每圈 {plain(counts_per_motor_rev)} 计数，驱动器里是 {plain(counts)}：标度差 {counts / counts_per_motor_rev:.6g} 倍，改正前不要使能')
    out.update(findings=find, not_supported=no, note='只读取，没有写任何对象')
    return out
