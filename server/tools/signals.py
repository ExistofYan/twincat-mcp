"""Analysis of recorded curves: following error, steps, delay, repeatability, spectrum, gear data. Files are only read."""
import copy, html, math, re, statistics, time
import common as c
from lib import signals as sg, tables
from lib.signals import r

COL = c.S('列名（完整名，或只匹配一列的片段）', 120)
NUM = {'type': 'number'}
OPT = {'info': '时间间隔、缺样、冻结、饱和检查', 'tracking': '跟随误差（cmd、fb）', 'step': '每段阶跃或定位的超调、上升、稳定时间（cmd、fb）', 'delay': '反馈相对给定的延迟（cmd、fb）', 'events': '开关量和状态变化的时间顺序（columns），或按 chain 找第一个不成立的条件',
       'trigger': '触发时刻前后的数据（column 达到 level）', 'repeat': '多次定位的准确度和重复性（target、actual，可选 direction）', 'spectrum': '频谱（column）', 'steady': '分段稳态均值和波动（column，by 分组列）', 'compare': '两列或两个文件同名列的差异（a、b 或 other_file）',
       'velocity': '位置差分和速度反馈是否一致（position、velocity）', 'ratio': '减速比、方向、跨圈和传动误差（motor、output）', 'backlash': '换向空程（motor、output）', 'stiffness': '扭转刚度和回差（torque、angle）', 'friction': '阻力矩随速度（torque、speed）',
       'efficiency': '传动效率（torque_in、speed_in、torque_out、speed_out）', 'ripple': '低速波动和爬行（speed，可选 cmd）', 'trend': '温升和变化率（column）', 'judge': '按给定上下限分成合格、不合格、数据无效、未判定',
       'rounds': '两轮测试结果表逐项对比（key 试项列，column 结果列，low_column、high_column 限值列，columns 条件列，other_file 上一轮）：样本数、限值、测试条件、结论各自的变化'}
TEXT = {k: COL for k in ('cmd', 'fb', 'column', 'target', 'actual', 'direction', 'by', 'a', 'b', 'position', 'velocity', 'motor', 'output', 'torque', 'angle', 'speed', 'torque_in', 'speed_in', 'torque_out', 'speed_out', 'valid', 'key', 'low_column', 'high_column')}
NUMS = {'from_time': '只用此时刻之后的数据', 'to_time': '只用此时刻之前的数据', 'band': '容差带（工程单位）', 'band_percent': '容差带（幅度的百分比，默认 2）', 'hold': '在带内要保持的时间', 'min_step': '小于此幅度的变化不算', 'level': '触发值', 'pre': '触发前的时长', 'post': '触发后的时长',
        'period': '编码器一圈的数值，用来展开跨圈', 'motor_period': '电机侧一圈的数值', 'output_period': '输出侧一圈的数值', 'ratio': '名义减速比', 'tol': '判断输出已动的阈值', 'min_speed': '低于此速度的样本不用', 'min_power': '低于此功率的样本不用', 'max_accel': '加速度超过此值的样本不算稳态',
        'low': '下限', 'high': '上限', 'bin': '分组宽度', 'min_samples': '少于此数不下结论', 'fit_from': '拟合区间起点（扭矩绝对值）', 'fit_to': '拟合区间终点（扭矩绝对值）'}
ITEM = c.O({'where': c.O({'column': COL, 'value': c.S('值', 120)}, ('column', 'value'), '只用这一列等于该值的行，如一个文件里有多个用例时选其中一个；from_time、to_time 按这些行的时间算'), 'type': c.S('；'.join(f'{k}={v}' for k, v in OPT.items()), 20, tuple(OPT)), **TEXT, **{k: dict(NUM, description=v) for k, v in NUMS.items()}, 'columns': c.A(COL, '多列', 60), 'edge': c.S('触发方向', 10, ('rising', 'falling')), 'other_file': c.S('另一个数据文件'),
            'speed_unit': c.S('转速单位，默认 rpm', 10, ('rpm', 'deg/s', 'rad/s')), 'chain': c.A(c.O({'column': COL, 'op': c.S('', 2, ('==', '!=', '>', '<', '>=', '<=')), 'value': NUM, 'name': c.S('条件名称', 80), 'within': dict(NUM, description='上一个条件成立后多久内要成立')}, ('column', 'op', 'value')), '应依次成立的条件', 40)}, ('type',))


class Rec:
    """One file on one time axis."""

    def __init__(self, file, tname=None, scale=1.0, need_time=True):
        self.tab, self.file = tables.load(file), file
        cs = self.tab['columns']
        self.note = []
        if self.tab['format'] == 'twincat_scope':
            base = cs[0]['t']
            self.t = [x * 0.001 for x in base]
            self.unit_note = 'Scope 导出的时间按毫秒换算为秒'
            for x in cs[1:]:
                if x['t'] != base:
                    self.note.append(f'“{x["name"]}”的采样时刻和第一条曲线不同，已按时间线性插值')
                    x['v'] = [NANV if (y := sg.interp(x['t'], x['v'], q)) is None else y for q in base]
            return
        if tname:
            col = tables.col(self.tab, tname)
        else:
            col = next((x for x in cs if x['numeric'] and x['name'].lower().strip().startswith(('time', 't(', 't [', 't[', '时间')) or x['name'].lower().strip() == 't'), None)
        if col is None and not need_time:                      # a list of results, one row per test
            self.t = [float(i) for i in range(self.tab['rows'])]
            self.unit_note = '没有时间列，按行号处理'
            return
        if col is None:
            raise c.ToolError('INVALID_ARGS', '没有找到时间列', '用 time 指定；现有：' + '、'.join(x['name'] for x in cs[:40]))
        if not col['numeric'] or any(not math.isfinite(x) for x in col['v']):
            raise c.ToolError('INVALID_ARGS', '时间列里有空格或文字：' + col['name'])
        low = col['name'].lower()
        k = scale if scale != 1.0 else 0.001 if 'ms' in low or '毫秒' in low else 1e-6 if 'us' in low or 'µs' in low or '微秒' in low else 1.0
        self.t = [x * k for x in col['v']]
        self.unit_note = f'时间列“{col["name"]}”×{k:g} 换算为秒'

    def restarts(self):
        return sum(1 for a, b in zip(self.t, self.t[1:]) if b < a)

    def where(self, cond):
        """The same record with only the rows whose column has this value (one test case of a file with several)."""
        x = tables.col(self.tab, cond['column'])
        want = cond['value']
        same = (lambda v: v == float(want)) if x['numeric'] and re.fullmatch(r'\s*-?[\d.]+(e-?\d+)?\s*', str(want), re.I) else (lambda v: str(v).strip() == str(want).strip())
        keep = [i for i, v in enumerate(x['v']) if i < len(self.t) and same(v)]
        if not keep:
            raise c.ToolError('INVALID_ARGS', f'{x["name"]} 里没有 {want}', '', candidates=list(dict.fromkeys(str(v) for v in x['v']))[:40])
        new = copy.copy(self)
        new.t = [self.t[i] for i in keep]
        new.tab = dict(self.tab, rows=len(keep), columns=[dict(q, v=[q['v'][i] for i in keep]) for q in self.tab['columns']])
        return new

    def get(self, name):
        x = tables.col(self.tab, name)
        if not x['numeric']:
            raise c.ToolError('INVALID_ARGS', '这一列不是数字：' + x['name'])
        return x['v']


NANV = math.nan


def _need(it, *names):
    miss = [n for n in names if n not in it]
    if miss:
        raise c.ToolError('INVALID_ARGS', f'{it["type"]} 还需要：' + '、'.join(miss), OPT[it['type']])


def _cut(rec, it, *names):
    """(times, columns...) inside the wanted window and where the column `valid` is set."""
    lo, hi = it.get('from_time', -math.inf), it.get('to_time', math.inf)
    ok = rec.get(it['valid']) if 'valid' in it else None
    keep = [i for i, t in enumerate(rec.t) if lo <= t <= hi and (ok is None or ok[i] not in (0, 0.0) and math.isfinite(ok[i]))]
    if len(keep) < 2:
        raise c.ToolError('INVALID_ARGS', '所选时间段内没有数据')
    return ([rec.t[i] for i in keep], *([v[i] for i in keep] for v in (rec.get(it[n]) for n in names)))


def _info(rec, it):
    names = it.get('columns') or [x['name'] for x in rec.tab['columns'] if x['numeric']]
    return {'time': sg.timing(rec.t), 'columns': [sg.column(n, rec.get(n)) for n in names[:60]], 'text_columns': [x['name'] for x in rec.tab['columns'] if not x['numeric']][:40]}


def _step(rec, it):
    _need(it, 'cmd', 'fb')
    t, a, b = _cut(rec, it, 'cmd', 'fb')
    rows, why = sg.steps(t, a, b, it.get('band'), it.get('band_percent', 2.0), it.get('hold', 0.0), it.get('min_step'))
    out = {'definition': '超调 = 反馈越过目标的最大值；稳定时间 = 从给定开始变化到最后一次离开容差带', 'steps': rows[:200], 'step_count': len(rows), **({'problem': why} if why else {})}
    for d in ('正向', '反向'):
        s = [x for x in rows if x['direction'] == d]
        if s:
            v = [x['settling_time'] for x in s if x['settling_time'] is not None]
            out[d] = {'count': len(s), 'not_settled': len(s) - len(v), 'overshoot_max': max(x['overshoot'] for x in s), 'settling_time': sg.stat(v)}
    return out


OPS = {'==': lambda a, b: a == b, '!=': lambda a, b: a != b, '>': lambda a, b: a > b, '<': lambda a, b: a < b, '>=': lambda a, b: a >= b, '<=': lambda a, b: a <= b}


def _events(rec, it):
    lo, hi = it.get('from_time', -math.inf), it.get('to_time', math.inf)
    names = it.get('columns') or [x['name'] for x in rec.tab['columns'] if x['numeric'] and len(set(x['v'][:5000])) <= 12][:40]
    ev = []
    for n in names:
        v = rec.get(n)
        ev += [(rec.t[i], i, n, v[i - 1], v[i]) for i in range(1, len(v)) if v[i] != v[i - 1] and not (math.isnan(v[i]) and math.isnan(v[i - 1])) and lo <= rec.t[i] <= hi]
    ev.sort(key=lambda x: (x[1], names.index(x[2])))
    out = {'events': [{'t': r(t), 'row': i, 'signal': n, 'from': r(a), 'to': r(b)} for t, i, n, a, b in ev[:300]], 'event_count': len(ev), 'columns': names, 'note': '同一行内的先后顺序无法由采样数据区分'}
    if it.get('chain'):
        at, prev, rows, broken = 0, None, [], None
        for q in it['chain']:
            v = rec.get(q['column'])
            nm = q.get('name') or f'{q["column"]} {q["op"]} {q["value"]:g}'
            k = next((i for i in range(at, len(v)) if rec.t[i] >= lo and rec.t[i] <= hi and OPS[q['op']](v[i], q['value'])), None)
            late = k is not None and prev is not None and 'within' in q and rec.t[k] - prev > q['within']
            rows.append({'condition': nm, 'met_at': None if k is None else r(rec.t[k]), 'after_previous': None if k is None or prev is None else r(rec.t[k] - prev), **({'too_late': True} if late else {})})
            if k is None or late:
                broken = nm
                break
            at, prev = k, rec.t[k]
        out['chain'] = rows
        out['first_broken'] = broken
        out['chain_result'] = '全部依次成立' if broken is None else '第一个断点：' + broken + ('（成立得太晚）' if rows[-1].get('too_late') else '（一直没有成立）')
    return out


def _trigger(rec, it):
    _need(it, 'column', 'level')
    v, up = rec.get(it['column']), it.get('edge', 'rising').lower() == 'rising'
    lo, hi = it.get('from_time', -math.inf), it.get('to_time', math.inf)
    at = [i for i in range(1, len(v)) if lo <= rec.t[i] <= hi and ((v[i - 1] < it['level'] <= v[i]) if up else (v[i - 1] > it['level'] >= v[i]))]
    if not at:
        return {'triggered': False, 'problem': '所选时间段内没有触发', 'column_range': [r(min(v)), r(max(v))]}
    k, pre, post = at[0], it.get('pre', 0.1), it.get('post', 0.1)
    a = [i for i, t in enumerate(rec.t) if rec.t[k] - pre <= t < rec.t[k]]
    b = [i for i, t in enumerate(rec.t) if rec.t[k] <= t <= rec.t[k] + post]
    cols = it.get('columns') or [x['name'] for x in rec.tab['columns'] if x['numeric']][:20]
    return {'triggered': True, 'time': r(rec.t[k]), 'row': k, 'count': len(at), 'pre_samples': len(a), 'post_samples': len(b), 'pre_complete': rec.t[k] - rec.t[0] >= pre, 'post_complete': rec.t[-1] - rec.t[k] >= post,
            'columns': [{'column': n, 'at_trigger': r(rec.get(n)[k]), 'before': sg.stat([rec.get(n)[i] for i in a]), 'after': sg.stat([rec.get(n)[i] for i in b])} for n in cols]}


def _repeat(rec, it):
    _need(it, 'target', 'actual')
    tg, ac = rec.get(it['target']), rec.get(it['actual'])
    ok = rec.get(it['valid']) if 'valid' in it else [1.0] * len(tg)
    dr = rec.get(it['direction']) if 'direction' in it else None
    rows, out, prev = [], 0, None
    drop = []
    changes = sum(1 for a, b in zip(tg, tg[1:]) if a != b)
    table = changes < len(tg) and it.get('hold') is None and len(tg) < 2000 and changes > len(tg) * 0.3                   # one row per measurement
    if table:
        seq = [(i, i) for i in range(len(tg))]
    else:                                                                                            # a curve: the last value before the target changes
        cut = [0] + [i for i in range(1, len(tg)) if tg[i] != tg[i - 1]] + [len(tg)]
        seq = [(a, b - 1) for a, b in zip(cut, cut[1:])]
    for n, (a, b) in enumerate(seq):
        if not (math.isfinite(tg[b]) and math.isfinite(ac[b])) or not all(ok[i] for i in range(a, b + 1)):
            drop.append({'segment': n + 1, 'row': a, 'reason': '标记为无效或有缺失值'})
            prev = tg[b]
            continue
        if not table and it.get('band') is not None and abs(ac[b] - tg[b]) > it['band']:
            drop.append({'segment': n + 1, 'row': a, 'reason': f'结束时离目标 {r(abs(ac[b] - tg[b]), 4)}，没有到位（中途取消）'})
            prev = tg[b]
            continue
        d = dr[b] if dr else (0 if prev is None or prev == tg[b] else tg[b] - prev)
        if d:
            rows.append((tg[b], '正向' if d > 0 else '反向', ac[b]))
        else:
            drop.append({'segment': n + 1, 'row': a, 'reason': '第一段没有起点，方向未知'})
        prev = tg[b]
    res, n = sg.repeat(rows)
    dev = [x['by_direction'][k]['mean_deviation'] for x in res for k in x['by_direction']]
    least = int(it.get('min_samples', 5))
    return {'mode': '每行一次测量' if table else '从曲线分段，取每段最后一个样本', 'used': len(rows), 'dropped': drop[:100], 'dropped_count': len(drop), 'targets': res, 'accuracy_mean_deviation': [min(dev), max(dev)] if dev else None,
            'conclusion': None if n < least else '可用', **({'problem': f'每个方向至少 {least} 次，现在最少只有 {n} 次，不下结论'} if n < least else {}),
            'definition': '准确度 = 平均值 − 目标；重复性 = 4 倍标准差；反向差值 = 两个方向平均值之差。actual 必须来自独立的外部测量，电机编码器推算值不能当作实测'}


def _pair(rec, it):
    _need(it, 'motor', 'output')
    t, m, o = _cut(rec, it, 'motor', 'output')
    i = sg.good(m, o)
    if len(i) < 10:
        raise c.ToolError('INVALID_ARGS', '有效样本太少')
    t, m, o = [t[k] for k in i], [m[k] for k in i], [o[k] for k in i]
    info = {'samples': len(i)}
    for key, name in (('motor_period', 'motor'), ('output_period', 'output')):
        if it.get(key):
            v, w, odd = sg.unwrap(m if name == 'motor' else o, it[key])
            info[name + '_wraps'] = w
            if odd:
                info[name + '_jumps'] = [{'t': r(t[k]), 'row': i[k]} for k in odd[:20]]
            if name == 'motor':
                m = v
            else:
                o = v
    return t, m, o, info


def _ratio(rec, it):
    t, m, o, info = _pair(rec, it)
    span = max(m) - min(m)
    if span == 0 or max(o) == min(o):
        return dict(info, problem='电机或输出没有运动，不能估算减速比')
    fit = sg.line(o, m)
    out = dict(info, ratio=r(fit[1], 8), direction='同向' if fit[1] > 0 else '反向', r2=r(fit[2], 10))
    dirs = sg.directions(m, span * 1e-9)
    for d, n in ((1, '正向'), (-1, '反向')):
        k = [j for j, x in enumerate(dirs) if x == d]
        if len(k) > 10 and max(o[j] for j in k) > min(o[j] for j in k):
            f = sg.line([o[j] for j in k], [m[j] for j in k])
            out[n] = {'samples': len(k), 'ratio': r(f[1], 8)}
        else:
            out[n] = {'samples': len(k), 'problem': '样本不足'}
    nominal = it.get('ratio') or fit[1]
    nominal = math.copysign(abs(nominal), fit[1])
    e = [y - x / nominal for x, y in zip(m, o)]
    off = math.fsum(e) / len(e)
    e = [x - off for x in e]
    out['transmission_error'] = {'nominal_ratio': r(nominal, 8), 'offset_removed': r(off), 'definition': '实测输出角 − 电机角/减速比 − 平均偏置（输出侧单位）', 'peak_to_peak': r(max(e) - min(e)), 'rms': r(math.sqrt(math.fsum(x * x for x in e) / len(e))), 'max_at_output': r(o[max(range(len(e)), key=lambda k: e[k])])}
    if abs(abs(nominal) - abs(fit[1])) > 0.001 * abs(fit[1]):
        out['problem'] = '名义减速比与数据相差超过 0.1%：核对减速比定义（传动比还是减速比加一）和单位'
    return out


def _backlash(rec, it):
    t, m, o, info = _pair(rec, it)
    rt = abs(it.get('ratio') or sg.line(o, m)[1])
    tol = it.get('tol', (max(o) - min(o)) * 1e-4)
    rv = sg.reversals(m, o, tol)
    lost = [x['lost'] / rt - tol for x in rv]
    out = dict(info, ratio_used=r(rt, 8), threshold=r(tol), reversals=[{'t': r(t[x['row']]), 'direction': '正向' if x['direction'] > 0 else '反向', 'lost_motion': r(max(0.0, l))} for x, l in zip(rv, lost)][:100], lost_motion=sg.stat([max(0.0, x) for x in lost]),
               definition='换向后电机转过、输出还没有动的角度，已折算到输出侧。包含间隙、弹性和摩擦，不只是齿隙')
    if not rv:
        out['problem'] = '没有找到完整的换向过程'
    return out


def _stiffness(rec, it):
    _need(it, 'torque', 'angle')
    t, q, a = _cut(rec, it, 'torque', 'angle')
    i = sg.good(q, a)
    q, a = [q[k] for k in i], [a[k] for k in i]
    top = max(abs(x) for x in q)
    lo, hi = it.get('fit_from', 0.2 * top), it.get('fit_to', top)
    d = [0] + [1 if abs(y) > abs(x) else -1 if abs(y) < abs(x) else 0 for x, y in zip(q, q[1:])]
    out = {'fit_range_abs_torque': [r(lo), r(hi)], 'samples': len(q)}
    for name, w in (('loading', 1), ('unloading', -1)):
        for side, s in (('positive', 1), ('negative', -1)):
            k = [j for j in range(len(q)) if d[j] == w and s * q[j] > 0 and lo <= abs(q[j]) <= hi]
            f = sg.line([q[j] for j in k], [a[j] for j in k]) if len(k) >= 5 else None
            if f and f[1]:
                out[f'{name}_{side}'] = {'samples': len(k), 'stiffness': r(1 / f[1], 7), 'angle_at_zero_torque': r(f[0]), 'r2': r(f[2], 6)}
    zero = [a[j - 1] + (a[j] - a[j - 1]) * (0 - q[j - 1]) / (q[j] - q[j - 1]) for j in range(1, len(q)) if q[j - 1] * q[j] < 0 or q[j] == 0 and q[j - 1] != 0]
    if len(zero) >= 2:
        out['lost_motion_at_zero_torque'] = r(max(zero) - min(zero))
    out['hysteresis_area'] = r(abs(math.fsum((q[j] + q[j - 1]) / 2 * (a[j] - a[j - 1]) for j in range(1, len(q)))))
    out['definition'] = '刚度 = 扭矩变化 / 角度变化，单位由输入列决定。测得的角度包含夹具和联轴器的变形，要减去夹具柔度才是关节本体'
    if not any(k.endswith(('positive', 'negative')) for k in out):
        out['problem'] = '拟合区间内样本不足'
    return out


W = {'rpm': 2 * math.pi / 60, 'deg/s': math.pi / 180, 'rad/s': 1.0}


def _steady_index(t, w, lim):
    if lim is None:
        return list(range(len(t)))
    return [k for k in range(1, len(t) - 1) if abs((w[k + 1] - w[k - 1]) / (t[k + 1] - t[k - 1])) <= lim]


def _friction(rec, it):
    _need(it, 'torque', 'speed')
    t, q, w = _cut(rec, it, 'torque', 'speed')
    ms = it.get('min_speed', 0.02 * max(abs(x) for x in w))
    k = [j for j in _steady_index(t, w, it.get('max_accel')) if math.isfinite(q[j]) and math.isfinite(w[j]) and abs(w[j]) >= ms]
    out = {'steady_samples': len(k), 'excluded': len(t) - len(k), 'min_speed': r(ms)}
    b = it.get('bin') or max(abs(x) for x in w) / 10
    grp = {}
    for j in k:
        grp.setdefault(round(w[j] / b), []).append(j)
    out['by_speed'] = [{'speed': r(math.fsum(w[j] for j in g) / len(g)), 'torque': sg.stat([q[j] for j in g])} for _, g in sorted(grp.items())]
    for n, s in (('正转', 1), ('反转', -1)):
        g = [j for j in k if s * w[j] > 0]
        f = sg.line([w[j] for j in g], [q[j] for j in g]) if len(g) >= 10 and len({round(w[j] / b) for j in g}) >= 2 else None
        out[n] = {'constant': r(f[0]), 'per_speed': r(f[1]), 'r2': r(f[2], 6), 'samples': len(g)} if f else {'samples': len(g), 'problem': '至少需要两种速度'}
    out['definition'] = '稳态转矩 = constant + per_speed × 速度。用电流推算的转矩和传感器转矩要分开报告'
    return out


def _efficiency(rec, it):
    _need(it, 'torque_in', 'speed_in', 'torque_out', 'speed_out')
    t, q1, w1, q2, w2 = _cut(rec, it, 'torque_in', 'speed_in', 'torque_out', 'speed_out')
    k = W[it.get('speed_unit', 'rpm')]
    p1, p2 = [a * b * k for a, b in zip(q1, w1)], [a * b * k for a, b in zip(q2, w2)]
    top = max((abs(x) for x in p1 if math.isfinite(x)), default=0)
    lim = it.get('min_power', 0.05 * top)
    use = [j for j in _steady_index(t, w1, it.get('max_accel')) if math.isfinite(p1[j]) and math.isfinite(p2[j])]
    small = [j for j in use if abs(p1[j]) < lim or abs(p2[j]) < 1e-12]
    use = [j for j in use if abs(p1[j]) >= lim and abs(p2[j]) >= 1e-12]
    fwd, back, odd = [j for j in use if p1[j] > 0 and p2[j] > 0], [j for j in use if p1[j] < 0 and p2[j] < 0], [j for j in use if p1[j] * p2[j] < 0]
    out = {'power_unit': 'W（转矩为 N·m 时）', 'min_power': r(lim), 'excluded_small_power': len(small), 'excluded_other': len(t) - len(small) - len(use)}
    if fwd:
        e = math.fsum(p2[j] for j in fwd) / math.fsum(p1[j] for j in fwd)
        out['driving'] = {'samples': len(fwd), 'efficiency': r(e, 6), **({'problem': '效率大于 1：核对减速比、转矩方向、单位和时间对齐'} if e > 1 else {})}
    if back:
        e = math.fsum(p1[j] for j in back) / math.fsum(p2[j] for j in back)
        out['back_driving'] = {'samples': len(back), 'efficiency': r(e, 6), **({'problem': '效率大于 1：核对方向和单位'} if e > 1 else {})}
    if odd:
        out['opposite_sign'] = {'samples': len(odd), 'problem': '输入和输出功率方向相反：检查转矩或转速的正方向定义'}
    if not fwd and not back:
        out['problem'] = '功率太小或方向不一致，没有有效结果'
    out['definition'] = '效率 = 功率之和的比值，不是逐点比值的平均；回馈工况单独计算'
    return out


def _ripple(rec, it):
    _need(it, 'speed')
    names = ('speed', 'cmd') if 'cmd' in it else ('speed',)
    t, v, *cmd = _cut(rec, it, *names)
    v = [x for x in v]
    tm = sg.timing(t)
    f = [x for x in v if math.isfinite(x)]
    m = math.fsum(f) / len(f)
    out = {'window': [r(t[0]), r(t[-1])], 'speed': sg.stat(f), 'ripple_percent': r(100 * (max(f) - min(f)) / 2 / abs(m), 5) if m else None, 'standstill_share': r(sum(1 for x in f if abs(x) < 0.05 * abs(m)) / len(f), 4) if m else None, 'timing': {k: tm.get(k) for k in ('interval', 'uniform', 'gap_count')}}
    out['stick_slip_suspected'] = bool(m and out['standstill_share'] > 0.05 and max(abs(x) for x in f) > 1.5 * abs(m))
    if tm.get('uniform') and len(f) == len(v):
        out['spectrum'] = sg.spectrum(v, tm['interval'])
    else:
        out['spectrum'] = {'problem': '采样间隔不均匀或有缺失值，不给频率结论'}
    return out


def _steady(rec, it):
    _need(it, 'column', 'by')
    by = tables.col(rec.tab, it['by'])
    if not by['numeric']:                       # names of cases: number them, so that the cutting stays the same
        names = list(dict.fromkeys(by['v']))
        rec = copy.copy(rec)
        rec.tab = dict(rec.tab, columns=[x if x is not by else dict(x, numeric=True, v=[float(names.index(q)) for q in x['v']]) for x in rec.tab['columns']])
    t, v, b = _cut(rec, it, 'column', 'by')
    cut = [0] + [i for i in range(1, len(b)) if b[i] != b[i - 1] or t[i] < t[i - 1]] + [len(b)]
    rows = []
    for a, e in zip(cut, cut[1:]):
        h = it.get('hold', 0.0)
        k = [i for i in range(a, e) if t[i] - t[a] >= h and math.isfinite(v[i])]
        rows.append({'by': r(b[a]) if by['numeric'] else names[int(b[a])], 'from': r(t[a]), 'to': r(t[e - 1]), 'skipped_first': h, **(sg.stat([v[i] for i in k]) if k else {'n': 0, 'problem': '稳态段太短'})})
    return {'segments': rows[:300], 'segment_count': len(rows)}


def _velocity(rec, it):
    _need(it, 'position', 'velocity')
    t, p, v = _cut(rec, it, 'position', 'velocity')
    if it.get('period'):
        p = sg.unwrap(p, it['period'])[0]
    d = [(p[k + 1] - p[k - 1]) / (t[k + 1] - t[k - 1]) for k in range(1, len(t) - 1) if t[k + 1] > t[k - 1]]
    w = [v[k] for k in range(1, len(t) - 1) if t[k + 1] > t[k - 1]]
    k = sg.good(d, w)
    if len(k) < 5:
        return {'problem': '有效样本太少'}
    f, md = sg.line([d[j] for j in k], [w[j] for j in k]), math.fsum(d[j] for j in k) / len(k)
    flat = md and max(abs(d[j] - md) for j in k) <= 0.05 * abs(md)      # one steady speed: no slope to fit, the means tell
    if flat:
        f = (0.0, math.fsum(w[j] for j in k) / len(k) / md, 1.0)
    q = sorted({abs(b - a) for a, b in zip(p, p[1:]) if b != a and math.isfinite(b - a)})
    dt = (t[-1] - t[0]) / (len(t) - 1)
    out = {'samples': len(k), 'difference_rms': r(math.sqrt(math.fsum((d[j] - w[j]) ** 2 for j in k) / len(k))), 'differentiated': sg.stat([d[j] for j in k]), 'feedback': sg.stat([w[j] for j in k]), 'smallest_position_change': r(q[0]) if q else None,
           'speed_step_from_resolution': r(q[0] / (2 * dt)) if q else None}
    if f:
        out['scale'] = r(f[1], 6)
        if flat:
            out['scale_basis'] = '整段接近匀速，用平均值之比；变速的记录更可靠'
        if abs(f[1] - 1) > 0.05 and (f[2] or 0) > 0.5:
            out['problem'] = '速度反馈和位置差分的比例不是 1：核对速度单位（每秒还是每分）和减速比' if f[1] > 0 else '速度反馈和位置差分方向相反'
    return out


def _compare(rec, it):
    names = [(it['a'], it.get('b') or it['a'])] if 'a' in it and ('b' in it or it.get('other_file')) else None
    if it.get('other_file'):
        two = Rec(it['other_file'])
        names = names or [(n, n) for n in it.get('columns') or [x['name'] for x in rec.tab['columns'] if x['numeric'] and any(y['name'] == x['name'] for y in two.tab['columns'])] if not n.lower().startswith(('time', '时间'))]
    elif names:
        two = rec
    else:
        _need(it, 'a', 'b')
    t1, t2 = sg.timing(rec.t), sg.timing(two.t)
    rows = []
    for a, b in names[:30]:
        x, y = rec.get(a), two.get(b)
        if two is not rec and two.t != rec.t:
            y = [NANV if (q := sg.interp(two.t, y, t)) is None else q for t in rec.t]
        k = sg.good(x, y)
        e = [y[j] - x[j] for j in k]
        rows.append({'a': a, 'b': b, 'samples': len(e), **({'max_abs': r(max(map(abs, e))), 'at': r(rec.t[k[max(range(len(e)), key=lambda q: abs(e[q]))]]), 'rms': r(math.sqrt(math.fsum(q * q for q in e) / len(e))), 'mean': r(math.fsum(e) / len(e))} if e else {'problem': '时间范围不重叠'}),
                     'a_stat': sg.stat([q for q in x if math.isfinite(q)]), 'b_stat': sg.stat([q for q in two.get(b) if math.isfinite(q)])})
    odd = []
    if two is not rec:
        if t1.get('interval') and t2.get('interval') and abs(t1['interval'] - t2['interval']) > 0.02 * t1['interval']:
            odd.append(f'采样间隔不同：{t1["interval"]} s 和 {t2["interval"]} s')
        if abs((rec.t[-1] - rec.t[0]) - (two.t[-1] - two.t[0])) > 0.05 * (rec.t[-1] - rec.t[0]):
            odd.append('记录时长不同')
        if abs(rec.t[0] - two.t[0]) > 1e-9:
            odd.append('起始时刻不同，没有自动平移')
    return {'pairs': rows, 'definition': '差 = b − a', 'conditions_differ': odd, 'direct_comparison': not odd, **({'other_sha256': two.tab['sha256']} if two is not rec else {}), 'note': '滤波、负载和单位无法从数据中看出，要另外核对'}


def _trend(rec, it):
    _need(it, 'column')
    t, v = _cut(rec, it, 'column')
    lost = [i for i, x in enumerate(v) if not math.isfinite(x) or 'low' in it and x < it['low'] or 'high' in it and x > it['high']]
    jump = [i for i in range(1, len(v)) if 'tol' in it and abs(v[i] - v[i - 1]) > it['tol']]
    k = [i for i in range(len(v)) if i not in set(lost)]
    if len(k) < 3:
        return {'problem': '有效样本太少', 'invalid': len(lost)}
    n = max(3, len(k) // 10)
    f = sg.line([t[i] for i in k[-n:]], [v[i] for i in k[-n:]])
    return {'valid': len(k), 'invalid': len(lost), 'invalid_first': [r(t[i]) for i in lost[:10]], 'jumps': [r(t[i]) for i in jump[:10]], 'start': r(v[k[0]]), 'end': r(v[k[-1]]), 'rise': r(v[k[-1]] - v[k[0]]), 'max': r(max(v[i] for i in k)),
            'rate_at_end_per_s': r(f[1]) if f else None, 'rate_window_samples': n, 'note': '温升 = 结束值 − 开始值；没有扣除环境温度，环境温度要用单独一列比较'}


def _judge(rec, it):
    _need(it, 'column')
    try:
        v = rec.get(it['column'])
    except c.ToolError as e:
        return {'result': '数据无效', 'reason': '缺少通道：' + e.error, 'samples': 0}
    f = [x for x in v if math.isfinite(x)]
    least = int(it.get('min_samples', 1))
    base = {'samples': len(f), 'invalid': len(v) - len(f), **({'min': r(min(f)), 'max': r(max(f))} if f else {})}
    if 'low' not in it and 'high' not in it:
        return dict(base, result='未判定', reason='没有给出上下限；限值要来自批准的规范，不由工具猜测')
    if not f:
        return dict(base, result='数据无效', reason='没有有效数值')
    if len(f) < least:
        return dict(base, result='未判定', reason=f'有效样本 {len(f)} 个，少于要求的 {least} 个')
    lo, hi = it.get('low', -math.inf), it.get('high', math.inf)
    out = [i for i, x in enumerate(v) if math.isfinite(x) and not lo <= x <= hi]
    if out:
        return dict(base, result='不合格', limits=[it.get('low'), it.get('high')], out_of_limit=len(out), first=[{'row': i, 't': r(rec.t[i]), 'value': r(v[i], 15)} for i in out[:10]])
    if len(f) < len(v):
        return dict(base, result='未判定', limits=[it.get('low'), it.get('high')], reason=f'有 {len(v) - len(f)} 个样本缺失，其余在限值内')
    edge = [x for x in f if x in (lo, hi)]
    return dict(base, result='合格', limits=[it.get('low'), it.get('high')], **({'on_limit': len(edge), 'about': '有样本正好等于限值，按“等于算合格”处理'} if edge else {}))


def _round(rec, it):
    """{item: (values, rows without a value, limits, {condition: values})} of one table of test results."""
    raw = lambda n: tables.col(rec.tab, n)['v']
    val, lo, hi = rec.get(it['column']), rec.get(it['low_column']) if 'low_column' in it else None, rec.get(it['high_column']) if 'high_column' in it else None
    cond, out = {n: raw(n) for n in it.get('columns') or []}, {}
    fine = lambda x: None if x is None or not math.isfinite(x) else r(x)
    for i, k in enumerate(raw(it['key'])):
        v, bad, lim, cs = out.setdefault(str(k).strip(), ([], [], set(), {n: set() for n in cond}))
        (v if math.isfinite(val[i]) else bad).append(val[i])
        lim.add((fine(lo[i]) if lo else None, fine(hi[i]) if hi else None))
        for n in cond:
            cs[n].add(cond[n][i])
    return out


def _verdict(x):
    v, bad, lim, _ = x
    if not v:
        return '数据无效'
    if len(lim) != 1 or lim == {(None, None)}:
        return '未判定'
    (lo, hi), = lim
    if any(lo is not None and q < lo or hi is not None and q > hi for q in v):
        return '不合格'
    return '未判定' if bad else '合格'


def _rounds(rec, it):
    _need(it, 'key', 'column', 'other_file')
    two = Rec(it['other_file'], need_time=False)
    new, old, rows = _round(rec, it), _round(two, it), []
    show = lambda s: sorted(s, key=str) if len(s) > 1 else next(iter(s))
    for k in dict.fromkeys([*old, *new]):
        a, b = old.get(k), new.get(k)
        if a is None or b is None:
            rows.append({'item': k, 'before': _verdict(a) if a else '没有这一项', 'now': _verdict(b) if b else '本轮未覆盖', 'reading': '本轮没有做，不算通过' if b is None else '新增试项，没有可比的上一轮'})
            continue
        way = []
        if len(a[0]) != len(b[0]) or len(a[1]) != len(b[1]):
            way.append(f'有效样本 {len(a[0])} → {len(b[0])}，无效 {len(a[1])} → {len(b[1])}')
        if a[2] != b[2]:
            way.append(f'限值 {show(a[2])} → {show(b[2])}')
        way += [f'条件 {n}：{show(a[3][n])} → {show(b[3][n])}' for n in a[3] if a[3][n] != b[3][n]]
        va, vb = _verdict(a), _verdict(b)
        row = {'item': k, 'before': va, 'now': vb, 'before_stat': sg.stat(a[0]), 'now_stat': sg.stat(b[0]), 'method_changes': way}
        if a[0] and b[0]:
            row['mean_change'] = r(statistics.fmean(b[0]) - statistics.fmean(a[0]))
        if a[2] != b[2] and b[0]:
            row['now_with_old_limits'] = _verdict((b[0], b[1], a[2], {}))
        row['reading'] = ('测试方法或条件变了，数值差异不能直接当成产品变化' if way else '方法相同，结论变了：产品变化' if va != vb else '方法相同，结论相同')
        rows.append(row)
    n = lambda f: sum(1 for x in rows if f(x))
    return {'items': rows[:500], 'item_count': len(rows), 'not_covered_now': [x['item'] for x in rows if x['now'] == '本轮未覆盖'], 'passed_only_by_new_limits': [x['item'] for x in rows if x['now'] == '合格' and x.get('now_with_old_limits') == '不合格'],
            'method_changed': n(lambda x: x.get('method_changes')), 'worse': [x['item'] for x in rows if x['before'] == '合格' and x['now'] == '不合格'], 'better': [x['item'] for x in rows if x['before'] == '不合格' and x['now'] == '合格'],
            'result': '全部覆盖且合格' if rows and all(x['now'] == '合格' for x in rows) else '有试项未覆盖、未判定或不合格', 'other_sha256': two.tab['sha256'], 'definition': 'before = other_file（上一轮），now = file（本轮）；等于限值算合格；只列出的条件列参与比较'}


def _tracking(rec, it):
    _need(it, 'cmd', 'fb')
    return sg.tracking(*_cut(rec, it, 'cmd', 'fb'))


def _delay(rec, it):
    _need(it, 'cmd', 'fb')
    return sg.delay(*_cut(rec, it, 'cmd', 'fb'))


def _spectrum(rec, it):
    _need(it, 'column')
    t, v = _cut(rec, it, 'column')
    tm = sg.timing(t)
    if not tm.get('uniform') or len(sg.good(v)) < len(v):
        return {'problem': '采样间隔不均匀或有缺失值，不给频率结论', 'timing': tm}
    return sg.spectrum(v, tm['interval'])


STATIC = {'repeat', 'judge', 'rounds', 'stiffness', 'friction', 'efficiency'}                 # work on a list of results without time
RUN = {'info': _info, 'tracking': _tracking, 'step': _step, 'delay': _delay, 'events': _events, 'trigger': _trigger, 'repeat': _repeat, 'spectrum': _spectrum, 'steady': _steady, 'compare': _compare, 'velocity': _velocity, 'ratio': _ratio, 'backlash': _backlash,
       'stiffness': _stiffness, 'friction': _friction, 'efficiency': _efficiency, 'ripple': _ripple, 'trend': _trend, 'judge': _judge, 'rounds': _rounds}


@c.tool('signal_analyze', '分析录下来的曲线数据（TwinCAT Scope 导出的 CSV、普通 CSV、XLSX）：采样检查、跟随误差、阶跃超调和稳定时间、延迟、事件顺序、触发前后、重复定位、频谱、两次记录对比，以及减速机数据（减速比、传动误差、换向空程、刚度、阻力矩、效率、速度波动、温升、判级、两轮测试结果对比）。'
        '一次可做多项。只读原始数据，不平滑、不补数；数据不够时说明原因，不给结论。report=true 时另存带曲线图的报告。',
        ('file', 'analyses'), params={'file': c.S('数据文件相对路径（projects/、workspace/ 或 @目录）'), 'analyses': c.A(ITEM, '要做的分析', 30), 'time': c.S('时间列名；默认自动识别', 120), 'time_scale': dict(NUM, description='时间列换算为秒的系数，如毫秒 0.001；默认按列名判断'),
                                      'simulated': c.B('数据来自仿真时设为 true，报告里会标明'), 'report': c.B('保存 HTML 报告'), 'title': c.S('报告标题', 120)}, group='project')
def signal_analyze(file, analyses, time=None, time_scale=1.0, simulated=None, report=False, title=None):
    rec = Rec(file, time, time_scale, any(it['type'].lower() not in STATIC for it in analyses))
    out = []
    for it in analyses:
        it = dict(it, type=it['type'].lower())
        try:
            use = rec.where(it['where']) if it.get('where') else rec
            res = RUN[it['type']](use, it)
            if it['type'] not in STATIC and it['type'] != 'steady' and (n := use.restarts()) and 'problem' not in res:
                res['time_restarts'] = f'时间列有 {n} 次从头开始，多个用例混在一起算不准：用 where={{"column": 用例列, "value": 用例名}} 每次分析一个'
        except c.ToolError as e:
            res = {'problem': e.error, **({'hint': e.hint} if e.hint else {})}
        out.append({'type': it['type'], 'options': {k: v for k, v in it.items() if k != 'type'}, 'result': res})
    data = {'file': file, 'sha256': rec.tab['sha256'], 'format': rec.tab['format'], 'rows': rec.tab['rows'], 'time': rec.unit_note, **({'notes': rec.note} if rec.note else {}), 'source': '仿真数据' if simulated else '由提供者说明' if simulated is None else '实测数据（由提供者说明）',
            'analyses': out, 'problems': sum(1 for x in out if x['result'].get('problem')), 'evidence': 'MOCK' if simulated else 'RECORDED'}
    if report:
        data['report'] = _report(rec, data, title or file.rsplit('/', 1)[-1])
    return data


# ------------------------------------------------------------------ report
COLORS = ('#2a78d6', '#c8501e', '#1b8a5a', '#7a52c7')


def _plot(t, series, w=900, h=240):
    ok = [x for _, v in series for x in v if math.isfinite(x)]
    if not ok:
        return ''
    lo, hi, a, b = min(ok), max(ok), t[0], t[-1]
    hi = hi if hi > lo else lo + 1
    x = lambda q: 60 + (w - 70) * (q - a) / ((b - a) or 1)
    y = lambda q: 10 + (h - 40) * (hi - q) / (hi - lo)
    st = max(1, len(t) // (w - 70))
    body = ''
    for n, (_, v) in enumerate(series):
        pts, seg = [], []
        for i in range(0, len(t), st):                       # smallest and largest value of each pixel, so that no peak is lost
            g = [k for k in range(i, min(i + st, len(t))) if math.isfinite(v[k])]
            if not g:
                if seg:
                    pts.append(seg)
                seg = []
                continue
            for k in sorted({min(g, key=lambda q: v[q]), max(g, key=lambda q: v[q])}):
                seg.append(f'{x(t[k]):.1f},{y(v[k]):.1f}')
        pts.append(seg)
        body += ''.join(f'<polyline fill="none" stroke="{COLORS[n % 4]}" stroke-width="1.5" points="{" ".join(s)}"/>' for s in pts if s)
    grid = ''.join(f'<line x1="60" x2="{w - 10}" y1="{y(q):.1f}" y2="{y(q):.1f}" stroke="#e3e6ea"/><text x="55" y="{y(q) + 4:.1f}" text-anchor="end">{q:.4g}</text>' for q in (lo, (lo + hi) / 2, hi))
    ax = ''.join(f'<text x="{x(q):.1f}" y="{h - 12}" text-anchor="{an}">{q:.4g} s</text>' for q, an in ((a, 'start'), ((a + b) / 2, 'middle'), (b, 'end')))
    key = ''.join(f'<span style="margin-right:18px"><i style="display:inline-block;width:14px;height:3px;background:{COLORS[n % 4]};vertical-align:middle"></i> {html.escape(s)}</span>' for n, (s, _) in enumerate(series))
    return f'<div class="key">{key}</div><svg viewBox="0 0 {w} {h}" width="100%" role="img">{grid}{ax}{body}</svg>'


def _cell(v):
    if isinstance(v, dict):
        return '<table>' + ''.join(f'<tr><th>{html.escape(str(k))}</th><td>{_cell(x)}</td></tr>' for k, x in v.items()) + '</table>'
    if isinstance(v, list) and v and isinstance(v[0], dict):
        ks = list(dict.fromkeys(k for x in v for k in x))
        return '<table><tr>' + ''.join(f'<th>{html.escape(str(k))}</th>' for k in ks) + '</tr>' + ''.join('<tr>' + ''.join(f'<td>{_cell(x.get(k, ""))}</td>' for k in ks) + '</tr>' for x in v[:60]) + '</table>'
    return html.escape('是' if v is True else '否' if v is False else '—' if v is None else '、'.join(map(str, v)) if isinstance(v, list) else str(v))


def _report(rec, data, title):
    part = ''
    for x in data['analyses']:
        o = x['options']
        names = [o[k] for k in ('cmd', 'fb', 'column', 'position', 'velocity', 'motor', 'output', 'torque', 'speed', 'a', 'b') if k in o]
        pics = ''
        if x['type'] in ('tracking', 'step', 'delay'):
            pics = _plot(rec.t, [(n, rec.get(n)) for n in names[:2]]) + _plot(rec.t, [('误差', [a - b for a, b in zip(rec.get(names[0]), rec.get(names[1]))])], h=160) if len(names) >= 2 and not x['result'].get('problem') else ''
        elif x['type'] not in ('info', 'compare', 'events', 'repeat', 'rounds'):                       # one chart per quantity: different units never share an axis
            pics = ''.join(_plot(rec.t, [(n, rec.get(n))], h=160) for n in names[:4])
        part += f'<h2>{html.escape(OPT[x["type"]].split("（")[0])}</h2>{pics}{_cell(x["result"])}'
    mark = '<p class="warn">数据来自仿真，不是实测。</p>' if data['source'] == '仿真数据' else ''
    text = ('<!doctype html><html lang="zh"><meta charset="utf-8"><title>' + html.escape(title) + '</title><style>body{font:14px/1.6 "Microsoft YaHei",sans-serif;max-width:1000px;margin:24px auto;padding:0 16px;color:#1d2733}h1{font-size:22px}h2{font-size:17px;margin-top:28px}'
            'table{border-collapse:collapse;margin:6px 0}th,td{border:1px solid #d8dde3;padding:3px 8px;text-align:left;vertical-align:top;font-size:13px}th{background:#f3f5f8;font-weight:600}svg text{font-size:11px;fill:#566}.key{font-size:13px;margin-top:8px}.warn{background:#fff3cd;padding:6px 10px}</style>'
            f'<h1>{html.escape(title)}</h1>{mark}<p>数据文件：{html.escape(data["file"])}<br>SHA-256：{data["sha256"]}<br>行数：{data["rows"]}；{html.escape(data["time"])}<br>数据来源：{data["source"]}<br>生成时间：{time.strftime("%Y-%m-%d %H:%M:%S")}，TwinCAT MCP {c.VERSION}</p>{part}'
            '<h2>待填写</h2><p>试验条件、限值来源、异常说明、重测记录、签字：由负责人填写。</p></html>')
    d = c.output_dir() / 'reports'
    d.mkdir(exist_ok=True)
    p = d / f'signals_{time.strftime("%Y%m%d_%H%M%S")}_{data["sha256"][:8]}.html'
    p.write_text(text, encoding='utf-8')
    return 'output/reports/' + p.name
