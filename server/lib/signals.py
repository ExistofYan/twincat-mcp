"""Arithmetic on recorded signals. Raw samples only: nothing is smoothed, filled in or shifted without saying so,
and a result that the data cannot carry is None with a reason."""
import cmath, math, statistics

NAN = math.nan


def r(x, n=9):
    return None if x is None or isinstance(x, float) and not math.isfinite(x) else float(f'{x:.{n}g}')


def good(*cols):
    """Rows in which every column holds a finite number."""
    return [i for i, v in enumerate(zip(*cols)) if all(math.isfinite(x) for x in v)]


def stat(a):
    if not a:
        return {'n': 0}
    m = math.fsum(a) / len(a)
    return {'n': len(a), 'mean': r(m), 'std': r(statistics.stdev(a)) if len(a) > 1 else None, 'min': r(min(a)), 'max': r(max(a)), 'range': r(max(a) - min(a))}


def timing(t):
    n = len(t)
    if n < 3:
        return {'problem': '时间列太短'}
    d = [b - a for a, b in zip(t, t[1:])]
    pos = sorted(x for x in d if x > 0)
    if not pos:
        return {'problem': '时间没有增加'}
    typ = pos[len(pos) // 2]
    gaps = [{'after': r(t[i]), 'gap': r(x)} for i, x in enumerate(d) if x > 1.5 * typ]
    return {'samples': n, 'from': r(t[0]), 'to': r(t[-1]), 'interval': r(typ), 'interval_min': r(min(d)), 'interval_max': r(max(d)), 'uniform': not gaps and min(d) > 0 and max(d) - min(d) <= 0.02 * typ + 1e-9 * max(1.0, abs(t[-1])),
            'gaps': gaps[:20], 'gap_count': len(gaps), 'missing_samples_about': sum(int(round(x / typ)) - 1 for x in d if x > 1.5 * typ), 'repeated_times': sum(1 for x in d if x == 0), 'time_goes_back': sum(1 for x in d if x < 0),
            'shortest_visible_event': r(2 * typ), 'highest_frequency': r(0.5 / typ)}


def column(name, v):
    f = [x for x in v if math.isfinite(x)]
    if not f:
        return {'column': name, 'n': 0, 'invalid': len(v), 'verdict': '没有有效数值'}
    run = best = 1
    at = 0
    for i in range(1, len(v)):
        run = run + 1 if v[i] == v[i - 1] else 1
        if run > best:
            best, at = run, i - run + 1
    lo, hi = min(f), max(f)
    ends = sum(1 for x in f if x in (lo, hi))
    levels = len(set(f[:200000]))
    word = '恒为 0' if lo == hi == 0 else '恒定不变' if lo == hi else '有一段长时间不变，可能冻结' if best > max(20, len(v) // 4) else '大量样本停在最大或最小值，可能饱和或限幅' if ends > 0.2 * len(f) and levels > 4 else '正常变化'
    return {'column': name, **stat(f), 'invalid': len(v) - len(f), 'rms': r(math.sqrt(math.fsum(x * x for x in f) / len(f))), 'distinct_values': levels, 'longest_constant': {'samples': best, 'from_row': at}, 'at_limits': ends, 'verdict': word}


def tracking(t, cmd, fb):
    i = good(cmd, fb)
    e = [cmd[k] - fb[k] for k in i]
    if not e:
        return {'problem': '没有同时有效的样本'}
    p = max(range(len(e)), key=lambda k: abs(e[k]))
    return {'definition': 'e = 给定 − 反馈', 'samples': len(e), 'excluded': len(cmd) - len(e), 'max_abs': r(abs(e[p])), 'peak': r(e[p]), 'peak_time': r(t[i[p]]), 'rms': r(math.sqrt(math.fsum(x * x for x in e) / len(e))), 'mean': r(math.fsum(e) / len(e)), 'end': r(e[-1])}


def interp(t, v, x):
    """Linear value at x, None outside."""
    if not t or x < t[0] or x > t[-1]:
        return None
    lo, hi = 0, len(t) - 1
    while hi - lo > 1:
        m = (lo + hi) // 2
        if t[m] <= x:
            lo = m
        else:
            hi = m
    return v[lo] if t[hi] == t[lo] else v[lo] + (v[hi] - v[lo]) * (x - t[lo]) / (t[hi] - t[lo])


def delay(t, a, b, limit=None):
    """Time by which b follows a, from the least RMS difference. The data are not changed."""
    i = good(a, b)
    if len(i) < 10 or i[-1] - i[0] + 1 != len(i):
        return {'problem': '有效样本太少或中间有缺口，不估计延迟'}
    t, a, b = [t[k] for k in i], [a[k] for k in i], [b[k] for k in i]
    n, dt = len(a), (t[-1] - t[0]) / (len(t) - 1)
    if max(a) == min(a):
        return {'problem': '给定没有变化，不能估计延迟'}
    mx = min(n // 3, int(limit / dt) + 1 if limit else n // 4)
    st = max(1, n // 4000)

    def rms(k):
        s = [(a[j - k] - b[j]) ** 2 for j in range(max(0, k), min(n, n + k), st)]
        return math.sqrt(math.fsum(s) / len(s))
    coarse = max(1, mx // 200)
    ks = list(range(-mx, mx + 1, coarse))
    k0 = min(ks, key=rms)
    k0 = min(range(max(-mx, k0 - coarse), min(mx, k0 + coarse) + 1), key=rms)
    y0, y1, y2 = (rms(k) ** 2 if abs(k) <= mx else None for k in (k0 - 1, k0, k0 + 1))
    sub = 0.0 if None in (y0, y2) or y0 + y2 - 2 * y1 <= 0 else 0.5 * (y0 - y2) / (y0 + y2 - 2 * y1)
    before, after = rms(0), rms(k0)
    return {'delay': r((k0 + sub) * dt), 'delay_samples': r(k0 + sub, 4), 'interval': r(dt), 'rms_as_recorded': r(before), 'rms_if_shifted': r(after), 'at_search_limit': abs(k0) == mx,
            'meaning': '反馈晚于给定' if k0 + sub > 0.5 else '反馈早于给定：先核对两条曲线的时间基准' if k0 + sub < -0.5 else '延迟小于一个采样间隔',
            'note': '平移只用于估计延迟，原始误差仍以 rms_as_recorded 为准；延迟也可能来自两条曲线的采样时刻不同，单靠一份记录不能区分'}


def steps(t, cmd, fb, band=None, band_percent=2.0, hold=0.0, least=None):
    """Each change of the command up to the next one. A ramp counts from its first to its last changing sample."""
    i = good(cmd, fb)
    t, cmd, fb = [t[k] for k in i], [cmd[k] for k in i], [fb[k] for k in i]
    n = len(t)
    if n < 5:
        return [], '有效样本太少'
    span = max(cmd) - min(cmd)
    if span == 0:
        return [], '给定没有变化'
    least = least if least is not None else 0.02 * span
    eps, segs, k = 1e-9 * max(1.0, abs(max(cmd, key=abs))), [], 1
    while k < n:
        if abs(cmd[k] - cmd[k - 1]) <= eps:
            k += 1
            continue
        a, up = k - 1, cmd[k] > cmd[k - 1]
        while k < n and abs(cmd[k] - cmd[k - 1]) > eps and (cmd[k] > cmd[k - 1]) == up:
            k += 1
        if abs(cmd[k - 1] - cmd[a]) >= least:
            segs.append((a, k - 1, up))
    out = []
    for j, (a, e, up) in enumerate(segs):
        end = segs[j + 1][0] + 1 if j + 1 < len(segs) else n
        y0, y1 = cmd[a], cmd[e]
        amp = y1 - y0
        lim = band if band is not None else abs(amp) * band_percent / 100
        s = 1 if up else -1
        peak = max((s * (fb[q] - y1) for q in range(a, end)), default=0)
        t10 = next((t[q] for q in range(a, end) if s * (fb[q] - y0) >= 0.1 * abs(amp)), None)
        t90 = next((t[q] for q in range(a, end) if s * (fb[q] - y0) >= 0.9 * abs(amp)), None)
        last = next((q for q in range(end - 1, a - 1, -1) if abs(fb[q] - y1) > lim), None)
        ok = last is None or last + 1 < end
        ts = t[last + 1] if last is not None and ok else t[a] if last is None else None
        if ts is not None and t[end - 1] - ts < hold:
            ts, why = None, f'进入容差带后只记录了 {r(t[end - 1] - ts, 4)}，不到要求的 {hold}'
        else:
            why = None if ts is not None else '到这一段结束仍在容差带外'
        out.append({'step': j + 1, 'direction': '正向' if up else '反向', 'start': r(t[a]), 'command_end': r(t[e]), 'from': r(y0), 'to': r(y1), 'amplitude': r(amp), 'shape': '阶跃' if e - a <= 1 else '斜坡', 'overshoot': r(max(peak, 0.0)),
                    'overshoot_percent': r(100 * max(peak, 0.0) / abs(amp), 5) if amp else None, 'rise_10_90': r(t90 - t10) if None not in (t10, t90) else None, 'band': r(lim), 'settled': ts is not None,
                    'settling_time': r(ts - t[a]) if ts is not None else None, 'settling_after_command': r(max(0.0, ts - t[e])) if ts is not None else None, 'final_error': r(y1 - fb[end - 1]), 'segment_end': r(t[end - 1]), **({'why_not': why} if why else {})})
    return out, None if out else '没有幅度足够的给定变化'


def repeat(values):
    """values: [(target, direction, actual)] -> accuracy and repeatability per target, one direction and both."""
    by = {}
    for tg, d, x in values:
        by.setdefault(tg, {}).setdefault(d, []).append(x)
    rows = []
    for tg, ds in sorted(by.items()):
        one = {d: dict(stat(x), mean_deviation=r(math.fsum(x) / len(x) - tg), repeatability_4s=r(4 * statistics.stdev(x)) if len(x) > 1 else None) for d, x in ds.items()}
        m = [math.fsum(x) / len(x) for x in ds.values()]
        rows.append({'target': r(tg), 'by_direction': one, 'reversal_value': r(m[0] - m[1]) if len(m) == 2 else None})
    n = min((len(x) for ds in by.values() for x in ds.values()), default=0)
    return rows, n


def spectrum(v, dt, peaks=8):
    """Amplitudes with a Hann window; the length is cut to a power of two and that is reported."""
    n = 1 << int(math.log2(len(v)))
    if n < 64:
        return {'problem': f'只有 {len(v)} 个样本，不给频率结论'}
    n = min(n, 1 << 16)
    m = math.fsum(v[:n]) / n
    w = [0.5 - 0.5 * math.cos(2 * math.pi * k / n) for k in range(n)]
    a = [complex((v[k] - m) * w[k]) for k in range(n)]
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    size = 2
    while size <= n:
        h = size // 2
        tw = [cmath.exp(-2j * math.pi * k / size) for k in range(h)]
        for s in range(0, n, size):
            for k in range(h):
                x, y = a[s + k], a[s + k + h] * tw[k]
                a[s + k], a[s + k + h] = x + y, x - y
        size *= 2
    amp = [4 * abs(a[k]) / n for k in range(n // 2)]
    df = 1 / (n * dt)
    top = sorted((k for k in range(2, n // 2 - 1) if amp[k] >= amp[k - 1] and amp[k] > amp[k + 1]), key=lambda k: -amp[k])[:peaks]
    floor = statistics.median(amp[2:])
    out = []
    for k in top:
        if amp[k] < 5 * floor and amp[k] < 0.05 * max(amp[2:]) or amp[k] == 0:
            continue
        y0, y1, y2 = amp[k - 1], amp[k], amp[k + 1]
        d = 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2) if y0 - 2 * y1 + y2 else 0.0
        out.append({'frequency': r((k + d) * df, 6), 'amplitude': r(y1 - 0.25 * (y0 - y2) * d, 5), 'above_floor': r(y1 / floor, 4) if floor else None})
    return {'samples_used': n, 'samples_dropped': len(v) - n, 'mean_removed': r(m), 'window': 'Hann', 'resolution': r(df, 6), 'nyquist': r(0.5 / dt, 6), 'peaks': out, 'floor': r(floor, 4)}


def line(x, y):
    """Least squares y = a + b x: (a, b, r2, residuals)."""
    n = len(x)
    mx, my = math.fsum(x) / n, math.fsum(y) / n
    sxx = math.fsum((p - mx) ** 2 for p in x)
    if sxx == 0:
        return None
    b = math.fsum((p - mx) * (q - my) for p, q in zip(x, y)) / sxx
    a = my - b * mx
    res = [q - a - b * p for p, q in zip(x, y)]
    syy = math.fsum((q - my) ** 2 for q in y)
    return a, b, 1 - math.fsum(e * e for e in res) / syy if syy else None, res


def unwrap(v, period):
    """(continuous values, number of wraps, rows with a jump that is no wrap)."""
    out, off, wraps, odd = [v[0]], 0.0, 0, []
    for i in range(1, len(v)):
        d = v[i] - v[i - 1]
        if abs(d) > period / 2:
            off -= math.copysign(period, d)
            wraps += 1
            if abs(d) < 0.75 * period:
                odd.append(i)
        out.append(v[i] + off)
    step = [abs(b - a) for a, b in zip(out, out[1:])]          # step[i - 1] leads to row i
    for k, d in enumerate(step):                               # far larger than everything around it: no motion does that
        near = step[max(0, k - 5):max(0, k - 1)] + step[k + 2:k + 6]
        if near and d > 5 * max(near) + 0.005 * period:
            odd.append(k + 1)
    return out, wraps, sorted(set(odd))


def directions(x, still):
    """+1, -1 or 0 per sample; within `still` the last direction is not kept."""
    return [0] + [1 if b - a > still else -1 if a - b > still else 0 for a, b in zip(x, x[1:])]


def reversals(m, o, tol):
    """Travel of m after each reversal until o has moved by more than tol: the lost motion seen from m."""
    out, i, n = [], 1, len(m)
    sgn, ext = 0, 0
    for i in range(1, n):
        d = m[i] - m[i - 1]
        s = 1 if d > 0 else -1 if d < 0 else 0
        if s and sgn and s != sgn:
            k = next((j for j in range(ext, n) if s * (o[j] - o[ext]) > tol), None)
            if k is not None and all(s * (m[j] - m[j - 1]) >= 0 for j in range(ext + 1, k + 1)):
                out.append({'row': ext, 'direction': s, 'lost': abs(m[k] - m[ext])})
        if s:
            sgn, ext = s, i
    return out
