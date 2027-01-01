"""Calculations around an axis: scaling, travel time, cam tables, path points, common travel time. Numbers in, numbers out; nothing is written to a device."""
import math
import common as c
from lib import signals as sg, tables
from lib.signals import r

NUM = {'type': 'number'}
N = lambda d: dict(NUM, description=d)
KINDS = {'scaling': '编码器计数、减速比、导程换算成 NC 比例因子，并核对给定的比例因子', 'convert': '计数和工程位置互相换算（含多圈、跨零、反向）', 'modulo': '旋转轴正向、反向和最短路径的行程', 'move': '一段定位的时间和峰值（速度、加速度、加加速度）', 'stop': '停车距离和时间',
         'sync': '多轴按统一时间到位', 'cam': '检查点表并生成凸轮曲线', 'path': '检查路径点：重复点、断点、包络、单位、旋转、越界，按段走直线时的弦高误差', 'torque': '驱动器转矩原始值换算成电机和输出侧转矩', 'limits': '目标位置和软限位、停车距离的检查'}


def _bad(text, hint=''):
    raise c.ToolError('INVALID_ARGS', text, hint)


def _pos(p, *names):
    for n in names:
        if n not in p:
            _bad('还需要参数：' + n, '缺少资料时先查电机、减速机或驱动器手册，不要用假设值')
        if not p[n] > 0:
            _bad(n + ' 必须大于 0')
    return [p[n] for n in names]


def factor(p):
    """(units per count, units per motor turn, text)"""
    cnt, gear = _pos(p, 'counts_per_motor_rev', 'gear_ratio')
    if 'lead' in p:
        out, what = _pos(p, 'lead')[0], '丝杠每转移动'
    else:
        out, what = p.get('units_per_output_rev', 360.0), '输出轴每转'
        if not out > 0:
            _bad('units_per_output_rev 必须大于 0')
    k = out / gear / cnt
    return k, out / gear, f'{what} {out:g} 单位；减速比 = 电机转数 / 输出转数 = {gear:g}；每转 {cnt:g} 个计数'


def _scaling(p):
    k, turn, text = factor(p)
    sign = -1 if p.get('invert') else 1
    out = {'definition': text, 'units_per_count': r(k, 15), 'counts_per_unit': r(1 / k, 15), 'motor_one_rev': r(turn * sign), 'output_one_rev': r(turn * p['gear_ratio'] * sign), 'counts_per_output_rev': r(p['counts_per_motor_rev'] * p['gear_ratio'], 15),
           'nc_scaling': {'numerator': r(turn, 15), 'denominator': r(p['counts_per_motor_rev'], 15), 'about': 'NC 编码器“Scaling Factor Numerator / Denominator (default: 1.0)”；分母用计数/转可以避免舍入'}, 'invert': bool(p.get('invert'))}
    if 'max_motor_rpm' in p:
        out['max_speed_units_per_s'] = r(p['max_motor_rpm'] / 60 * turn)
    if p.get('counter_bits'):
        out['counter_range_units'] = r(2 ** int(p['counter_bits']) * k)
    if 'given_factor' in p:
        g = p['given_factor']
        ratio = g / k
        why = [t for v, t in ((p['gear_ratio'], '少除了一次减速比'), (1 / p['gear_ratio'], '多除了一次减速比'), (4, '计数口径差 4 倍（线数和 4 倍频）'), (.25, '计数口径差 4 倍（线数和 4 倍频）'), (-1, '方向相反'), (360, '角度和圈数混用'), (1 / 360, '角度和圈数混用')) if abs(ratio / v - 1) < 1e-6]
        match = abs(ratio - 1) < 1e-6
        out['check'] = {'given_factor': g, 'expected': r(k, 15), 'ratio': r(ratio), 'match': match, **({'likely': why} if why and not match else {})}
    return out


def _convert(p):
    k, _, text = factor(p)
    sign, off = -1 if p.get('invert') else 1, p.get('offset', 0.0)
    bits = int(p.get('counter_bits', 32))
    if not 8 <= bits <= 64:
        _bad('counter_bits 需要在 8 到 64 之间')
    full = 1 << bits
    out = {'definition': text, 'units_per_count': r(k, 15), 'counter_bits': bits, 'resolution': r(k)}
    if p.get('counts'):
        rows, turns, prev = [], 0, None
        for v in p['counts']:
            if v != int(v):
                _bad('counts 需要整数')
            v = int(v)
            if not -(full >> 1) <= v < full:
                _bad(f'计数 {v} 超出 {bits} 位')
            raw = v % full
            if prev is not None and abs(raw - prev) > full // 2:
                turns += -1 if raw > prev else 1
            prev = raw
            total = raw + turns * full
            if turns == 0 and v < 0:
                total = v
            pos = sign * total * k + off
            rows.append({'count': v, 'continuous_count': total, 'position': r(pos, 15), 'counter_overflow': turns})
        out['from_counts'] = rows
        out['note'] = '相邻两个计数相差超过半个量程按溢出处理；采样太慢时无法区分真实大位移和溢出'
    if p.get('positions'):
        rows = []
        for x in p['positions']:
            q = (x - off) / (sign * k)
            n = round(q)
            row = {'position': x, 'count': n, 'rounding_error_units': r(sign * n * k + off - x), 'rounding_error_counts': r(n - q, 6)}
            if not (0 <= n < full if p.get('unsigned', False) else -(full >> 1) <= n < full >> 1):
                row.update(count=None, problem=f'超出 {bits} 位计数范围，不能换算（不回绕）')
            rows.append(row)
        out['from_positions'] = rows
    if not p.get('counts') and not p.get('positions'):
        _bad('还需要 counts 或 positions')
    return out


def _modulo(p):
    m = p.get('modulo', 360.0)
    if 'start' not in p or 'target' not in p or not m > 0:
        _bad('还需要 start、target，且 modulo > 0')
    a, b = p['start'], p['target']
    if not 0 <= b < m:
        return {'problem': f'目标要在 0 到 {m:g} 之内（不含 {m:g}）；多圈用相对定位'}
    fwd = (b - a) % m
    back = fwd - m if fwd else 0.0
    short = fwd if fwd <= m / 2 else back
    return {'modulo': m, 'start_in_period': r(a % m), 'positive': r(fwd), 'negative': r(back), 'shortest': r(short), 'end_positive': r(a + fwd), 'end_negative': r(a + back), 'end_shortest': r(a + short),
            'note': '起点和目标角度相同时行程为 0，不会多转一圈；正好相差半圈时两个方向一样长，方向要明确指定'}


def move(d, v, a, dec):
    """Trapezoid or triangle: (time, peak speed, parts)."""
    d = abs(d)
    peak = min(v, math.sqrt(2 * d * a * dec / (a + dec)))
    sa, sd = peak * peak / (2 * a), peak * peak / (2 * dec)
    flat = max(0.0, d - sa - sd)
    return peak / a + peak / dec + (flat / peak if peak else 0.0), peak, (sa, flat, sd)


def _move(p):
    d, (v, a) = p.get('distance'), _pos(p, 'velocity', 'acceleration')
    if d is None:
        _bad('还需要参数：distance')
    dec = p.get('deceleration', a)
    if not dec > 0:
        _bad('deceleration 必须大于 0')
    t, peak, (sa, fl, sd) = move(d, v, a, dec)
    out = {'time': r(t), 'peak_velocity': r(peak), 'reaches_velocity': peak >= v * (1 - 1e-12), 'distance_accelerating': r(sa), 'distance_constant': r(fl), 'distance_decelerating': r(sd), 'profile': '梯形' if fl else '三角形'}
    if p.get('jerk'):
        j = p['jerk']
        out['jerk_adds_about'] = r(a / j)
        out['note'] = '有加加速度限制时，每次加速或减速约多 a/j 秒；短行程达不到最大加速度，准确时间以 NC 为准'
    return out


def _stop(p):
    v, d = _pos(p, 'velocity', 'deceleration')
    j, dead = p.get('jerk'), p.get('reaction_time', 0.0)
    tr = d / j if j else 0.0
    if j and v < d * tr:                                            # deceleration is not reached
        t = 2 * math.sqrt(v / j)
        s = v * t / 2
    else:
        t = v / d + tr
        s = v * t / 2
    return {'time': r(t + dead), 'distance': r(s + v * dead), 'of_that_reaction': r(v * dead), 'note': '只用于规划；不能代替安全距离计算'}


def _sync(p):
    ax = p.get('axes') or _bad('还需要 axes')
    rows, big = [], 0.0
    for x in ax:
        t, peak, _ = move(x['distance'], x['velocity'], x['acceleration'], x.get('deceleration', x['acceleration']))
        big = max(big, t)
        rows.append({'name': x['name'], 'shortest_time': r(t), 'peak_velocity': r(peak), '_x': x, '_t': t})
    want = p.get('time') or big
    out = []
    for q in rows:
        x, t = q.pop('_x'), q.pop('_t')
        a, d2, d = x['acceleration'], x.get('deceleration', x['acceleration']), abs(x['distance'])
        if want < t * (1 - 1e-9):
            q.update(feasible=False, problem=f'最短也要 {r(t, 5)} s，按 {r(want, 5)} s 到不了：限制来自' + ('最大速度' if q['peak_velocity'] >= x['velocity'] * 0.999999 else '加速度'))
        else:                                                              # same accelerations, lower speed: v^2/2 (1/a+1/d) - v T + s = 0
            k = (1 / a + 1 / d2) / 2
            v = (want - math.sqrt(max(0.0, want * want - 4 * k * d))) / (2 * k) if d else 0.0
            q.update(feasible=True, velocity_for_common_time=r(v), check_time=r(move(d, v, a, d2)[0]) if d else 0.0)
        out.append(q)
    return {'common_time': r(want), 'limited_by': max(out, key=lambda q: q['shortest_time'])['name'], 'axes': out, 'feasible': all(q['feasible'] for q in out), 'note': '各轴同时开始、同时到位，不等于路径插补；要走直线或圆弧用 NC I（TF5100）或 CNC'}


def _points(p):
    if p.get('file'):
        t = tables.load(p['file'])
        cs = [x for x in t['columns'] if x['numeric']]
        if p.get('columns'):
            cs = [tables.col(t, n) for n in p['columns']]
        if len(cs) < 2:
            _bad('文件里至少要有两列数字')
        return [list(x) for x in zip(*(x['v'] for x in cs))], [x['name'] for x in cs]
    return p.get('points') or _bad('还需要 points 或 file'), None


def _cam(p):
    pts, _ = _points(p)
    bad = []
    if any(len(x) < 2 or not all(math.isfinite(q) for q in x) for x in pts):
        _bad('每个点需要 [主轴, 从轴]，且都是数字')
    x, y = [q[0] for q in pts], [q[1] for q in pts]
    for i in range(1, len(x)):
        if x[i] == x[i - 1]:
            bad.append({'point': i + 1, 'problem': f'主轴位置重复：{x[i]:g}'})
        elif x[i] < x[i - 1]:
            bad.append({'point': i + 1, 'problem': f'主轴位置倒退：{x[i - 1]:g} → {x[i]:g}'})
    if len(x) < 3:
        bad.append({'problem': '至少需要 3 个点'})
    cyc = bool(p.get('cyclic', True))
    if cyc and 'cycle' in p and abs(x[-1] - x[0] - p['cycle']) > 1e-9 * p['cycle']:
        bad.append({'problem': f'点表长度 {x[-1] - x[0]:g} 和主轴周期 {p["cycle"]:g} 不同'})
    lift = p.get('lift', 0.0)
    if cyc and abs(y[-1] - y[0] - lift) > 1e-9 * max(1, max(map(abs, y))):
        bad.append({'problem': f'周期首尾不闭合：从轴差 {y[-1] - y[0]:g}，每周期应前进 {lift:g}'})
    if bad:
        return {'result': 'FAIL', 'problems': bad, 'points': len(pts), 'next': '点表有问题，没有生成曲线'}
    n, h = len(x), [b - a for a, b in zip(x, x[1:])]
    dl = [(b - a) / k for a, b, k in zip(y, y[1:], h)]                       # cubic spline, second derivative continuous
    if cyc:
        m = n - 1
        A = [[0.0] * m + [0.0] for _ in range(m)]
        for i in range(m):
            hp, hn = h[i - 1], h[i]
            A[i][(i - 1) % m] += hp
            A[i][i] += 2 * (hp + hn)
            A[i][(i + 1) % m] += hn
            A[i][m] = 6 * (dl[i] - dl[i - 1])
    else:                                                                  # at rest at both ends
        m = n
        A = [[0.0] * m + [0.0] for _ in range(m)]
        A[0][0], A[0][1], A[0][m] = 2 * h[0], h[0], 6 * dl[0]
        A[-1][m - 2], A[-1][m - 1], A[-1][m] = h[-1], 2 * h[-1], -6 * dl[-1]
        for i in range(1, m - 1):
            A[i][i - 1], A[i][i], A[i][i + 1], A[i][m] = h[i - 1], 2 * (h[i - 1] + h[i]), h[i], 6 * (dl[i] - dl[i - 1])
    if m > 400:
        _bad('点数超过 400，请先抽稀；密集点表可以直接作为凸轮表使用')
    for i in range(m):
        q = max(range(i, m), key=lambda k: abs(A[k][i]))
        A[i], A[q] = A[q], A[i]
        for k in range(i + 1, m):
            f = A[k][i] / A[i][i]
            if f:
                A[k] = [a - f * b for a, b in zip(A[k], A[i])]
    M = [0.0] * m
    for i in range(m - 1, -1, -1):
        M[i] = (A[i][m] - sum(A[i][k] * M[k] for k in range(i + 1, m))) / A[i][i]
    if cyc:
        M.append(M[0])
    speed = p.get('master_velocity')

    def at(q):
        k = min(max(0, next((i for i in range(n - 1) if q < x[i + 1]), n - 2)), n - 2)
        u, w = x[k + 1] - q, q - x[k]
        s = (M[k] * u ** 3 + M[k + 1] * w ** 3) / (6 * h[k]) + (y[k] / h[k] - M[k] * h[k] / 6) * u + (y[k + 1] / h[k] - M[k + 1] * h[k] / 6) * w
        ds = (-M[k] * u * u + M[k + 1] * w * w) / (2 * h[k]) + dl[k] - (M[k + 1] - M[k]) * h[k] / 6
        return s, ds, (M[k] * u + M[k + 1] * w) / h[k]
    cnt = int(p.get('table_points', 361))
    rows = [(q, *at(q)) for q in (x[0] + (x[-1] - x[0]) * i / (cnt - 1) for i in range(cnt))]
    a, b = at(x[0]), at(x[-1])
    over = [q for q in rows if q[1] > max(y) + 1e-9 or q[1] < min(y) - 1e-9]
    out = {'result': 'PASS', 'points': n, 'curve': '三次样条，位置、速度、加速度连续' + ('，周期闭合' if cyc else '，两端静止'), 'ends': {'slope': [r(a[1]), r(b[1])], 'second_derivative': [r(a[2]), r(b[2])]}, 'continuous_at_end': not cyc or abs(a[1] - b[1]) < 1e-6 * (abs(a[1]) + 1) and abs(a[2] - b[2]) < 1e-6 * (abs(a[2]) + 1),
           'max_slope': r(max(abs(q[2]) for q in rows)), 'max_second_derivative': r(max(abs(q[3]) for q in rows)), 'slave_range': [r(min(q[1] for q in rows)), r(max(q[1] for q in rows))], 'overshoots_points': bool(over),
           'table_points': cnt, 'table': [[r(q[0]), r(q[1])] for q in (rows if p.get('full_table') else rows[:: max(1, cnt // 36)])], 'table_is_shortened': not p.get('full_table') and cnt > 36,
           'needs': 'Tc2_MC2_Camming 和 TF5050 授权；PLC 侧代码用 plc_snippet cam_coupling。先用 plc_library_search 和 tc_license_info 确认'}
    if speed:
        out['at_master_velocity'] = {'master': speed, 'slave_velocity': r(out['max_slope'] * speed), 'slave_acceleration': r(out['max_second_derivative'] * speed * speed)}
        lim = [('slave_velocity', 'velocity'), ('slave_acceleration', 'acceleration')]
        out['over_limit'] = [k for k, q in lim if q in p and out['at_master_velocity'][k] > p[q]]
    return out


def _path(p):
    pts, names = _points(p)
    dim = min(len(q) for q in pts)
    sc, rot = p.get('scale', 1.0), math.radians(p.get('rotate_deg', 0.0))
    sh = (p.get('shift') or []) + [0.0] * dim
    new, bad = [], []
    for i, q in enumerate(pts, 1):
        if not all(math.isfinite(v) for v in q[:dim]):
            bad.append({'point': i, 'problem': '有缺失值（断点）'})
            continue
        v = [k * sc for k in q[:dim]]
        if rot:
            v[0], v[1] = v[0] * math.cos(rot) - v[1] * math.sin(rot), v[0] * math.sin(rot) + v[1] * math.cos(rot)
        new.append((i, [k + s for k, s in zip(v, sh)]))
    if len(new) < 2:
        _bad('有效点少于 2 个')
    seg = [math.dist(a[1], b[1]) for a, b in zip(new, new[1:])]
    med = sorted(x for x in seg if x > 0)
    med = med[len(med) // 2] if med else 0.0
    gap = p.get('max_gap', 10 * med)
    for (i, a), (j, b), s in zip(new, new[1:], seg):
        if s == 0:
            bad.append({'point': j, 'problem': f'和第 {i} 点重复'})
        elif s > gap:
            bad.append({'point': j, 'problem': f'离第 {i} 点 {r(s, 5)}，超过允许间距 {r(gap, 5)}'})
    env = [[min(q[1][k] for q in new), max(q[1][k] for q in new)] for k in range(dim)]
    for i, q in new:
        for k, lim in enumerate((p.get('limits') or [])[:dim]):
            if not lim[0] <= q[k] <= lim[1]:
                bad.append({'point': i, 'problem': f'{(names or "XYZABC")[k]} = {r(q[k], 6)} 超出 {lim[0]:g}～{lim[1]:g}'})
    sag = []
    for (i, a), (_, b), (_, d) in zip(new, new[1:], new[2:]):               # chord height of the circle through three points
        x, y, z = math.dist(a[:2], b[:2]), math.dist(b[:2], d[:2]), math.dist(a[:2], d[:2])
        s = (x + y + z) / 2
        ar = s * (s - x) * (s - y) * (s - z)
        if ar > 1e-18 * s ** 4 and min(x, y) > 0:
            R = x * y * z / (4 * math.sqrt(ar))
            half = max(x, y) / 2
            if half < R:
                sag.append((R - math.sqrt(R * R - half * half), i + 1, R))
    top = max(sag, default=None)
    return {'result': 'PASS' if not bad else 'FAIL', 'points': len(pts), 'valid_points': len(new), 'length': r(math.fsum(seg)), 'typical_step': r(med), 'envelope': [[r(a), r(b)] for a, b in env], 'first': [r(v) for v in new[0][1]], 'last': [r(v) for v in new[-1][1]], 'transform': {'scale': sc, 'rotate_deg': p.get('rotate_deg', 0.0), 'shift': sh[:dim]}, 'problems': bad[:200], 'problem_count': len(bad),
            'contour_error_if_straight': None if top is None else {'max': r(top[0]), 'near_point': top[1], 'radius': r(top[2])}, 'note': '两轴各自定位（PTP）时中间路径不受控；要保证直线或圆弧轮廓需要 NC I（TF5100）或 CNC（TF5200），用 plc_library_search 和 tc_license_info 核对是否具备'}


def _torque(p):
    if 'raw' not in p:
        _bad('还需要参数：raw')
    unit = p.get('raw_unit_percent', 0.1)
    miss = [n for n in ('rated_torque',) if n not in p]
    out = {'raw': p['raw'], 'percent_of_rated': r(p['raw'] * unit), 'definition': f'原始值 × {unit:g}% 额定值（CiA 402 的 0x6071/0x6077 为千分之一额定转矩；实际以手册为准）'}
    if miss and not ('torque_constant' in p and 'rated_current' in p):
        return dict(out, motor_torque=None, problem='没有额定转矩（0x6076），也没有转矩常数和额定电流：只能给出百分比，不能写成 N·m')
    tq = p['raw'] * unit / 100 * (p['rated_torque'] if not miss else p['torque_constant'] * p['rated_current'])
    out.update(motor_torque=r(tq), motor_torque_from='额定转矩' if not miss else '额定电流 × 转矩常数（估算，未计入温度和饱和）')
    if 'gear_ratio' in p and 'efficiency' in p and p['gear_ratio'] > 0 and 0 < p['efficiency'] <= 1:
        out['output_torque'] = r(tq * p['gear_ratio'] * p['efficiency'])
        out['output_torque_without_loss'] = r(tq * p['gear_ratio'])
        out['output_note'] = '电机驱动负载时的估算值，不是负载侧实测'
    else:
        out['output_torque'] = None
        out['output_problem'] = '输出侧转矩还需要 gear_ratio 和 efficiency（0～1）'
    return out


def _limits(p):
    if 'soft_min' not in p or 'soft_max' not in p or 'target' not in p:
        _bad('还需要 target、soft_min、soft_max')
    lo, hi, tg = p['soft_min'], p['soft_max'], p['target']
    if lo >= hi:
        return {'allowed': False, 'reason': '软限位设置错误：下限不小于上限'}
    if not p.get('homed', False):
        return {'allowed': False, 'reason': '没有回零，坐标不可信；软限位此时不能提供保护'}
    m = p.get('margin', 0.0)
    if not math.isfinite(tg) or not lo + m <= tg <= hi - m:
        return {'allowed': False, 'reason': f'目标 {tg:g} 超出 {lo + m:g}～{hi - m:g}', 'travel': [lo, hi]}
    out = {'allowed': True, 'travel': [lo, hi], 'distance_to_limits': [r(tg - lo), r(hi - tg)]}
    if 'velocity' in p and 'deceleration' in p and 'position' in p:
        s = p['velocity'] ** 2 / (2 * p['deceleration'])
        end = p['position'] + math.copysign(s, p['velocity'])
        out['stop_from_now'] = {'distance': r(s), 'end_position': r(end), 'inside': lo <= end <= hi}
    return out


RUN = {'scaling': _scaling, 'convert': _convert, 'modulo': _modulo, 'move': _move, 'stop': _stop, 'sync': _sync, 'cam': _cam, 'path': _path, 'torque': _torque, 'limits': _limits}
AX = c.O({'name': c.S('', 60), 'distance': NUM, 'velocity': dict(NUM, minimum=1e-12), 'acceleration': dict(NUM, minimum=1e-12), 'deceleration': dict(NUM, minimum=1e-12)}, ('name', 'distance', 'velocity', 'acceleration'))
LIST = {'type': 'array', 'items': NUM, 'minItems': 1, 'maxItems': 5000}


@c.tool('motion_calc', '运动计算：' + '；'.join(f'{k} {v}' for k, v in KINDS.items()) + '。只计算，不写参数；缺资料时报出缺哪一项，不用假设值。', ('kind',),
        params={'kind': c.S('', 10, tuple(KINDS)),
                'counts_per_motor_rev': N('电机每转计数（已含倍频）'), 'gear_ratio': N('减速比 = 电机转数 / 输出转数'), 'lead': N('丝杠导程或同步轮周长（单位/转）'), 'units_per_output_rev': N('输出轴每转的单位数，默认 360'), 'invert': c.B('方向取反'), 'offset': N('零点偏移'),
                'given_factor': N('要核对的现有比例因子（单位/计数）'), 'max_motor_rpm': N('电机最高转速'), 'counter_bits': c.I('计数器位数，默认 32', 8, 64), 'counts': LIST, 'positions': LIST, 'unsigned': c.B('计数按无符号处理'),
                'start': NUM, 'target': NUM, 'modulo': N('模数周期，默认 360'), 'distance': NUM, 'velocity': NUM, 'acceleration': NUM, 'deceleration': NUM, 'jerk': NUM, 'reaction_time': N('反应时间（秒）'), 'position': N('当前位置'),
                'axes': c.A(AX, 'sync：各轴', 32), 'time': N('sync：想要的统一时间'), 'points': {'type': 'array', 'items': LIST, 'minItems': 2, 'maxItems': 5000, 'description': 'cam：[主轴, 从轴]；path：[X, Y, …]'}, 'file': c.S('点表文件（.csv/.xlsx）'), 'columns': c.A(c.S('', 120), '点表的列名', 6),
                'cyclic': c.B('cam：周期凸轮，默认是'), 'cycle': N('cam：主轴周期'), 'lift': N('cam：每周期从轴前进量，默认 0'), 'master_velocity': N('cam：主轴速度'), 'table_points': c.I('cam：输出点数，默认 361', 3, 5000), 'full_table': c.B('cam：返回全部点'),
                'scale': N('path：单位换算系数'), 'rotate_deg': N('path：绕原点旋转'), 'shift': LIST, 'limits': {'type': 'array', 'items': LIST, 'maxItems': 6, 'description': 'path：每个坐标的 [下限, 上限]'}, 'max_gap': N('path：允许的最大点距'),
                'raw': N('torque：驱动器原始值'), 'raw_unit_percent': N('torque：一个单位是额定值的百分之几，默认 0.1'), 'rated_torque': N('电机额定转矩 N·m'), 'rated_current': N('电机额定电流 A'), 'torque_constant': N('转矩常数 N·m/A'), 'efficiency': N('传动效率 0～1'),
                'soft_min': NUM, 'soft_max': NUM, 'margin': N('limits：离软限位的余量'), 'homed': c.B('limits：已回零')}, group='system')
def motion_calc(kind, **p):
    try:
        return {'kind': kind.lower(), 'title': KINDS[kind.lower()], **RUN[kind.lower()](p), 'evidence': 'CALCULATED'}
    except (OverflowError, ZeroDivisionError):
        raise c.ToolError('INVALID_ARGS', '数值太大或为零，无法计算')
