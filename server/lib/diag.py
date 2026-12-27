"""Timing and life-cycle records: where a call spent its time, and what happened to XAE.

span(name)   : measures one phase of the current tool call (monotonic clock)
event(kind)  : one life-cycle fact (worker started, window hidden, XAE exited ...)
Both are kept in memory and appended to output/diag/events.jsonl. Arguments and file contents
are never recorded. A phase named human_* is waiting for a person and is listed separately.
"""
import collections, contextlib, json, statistics, threading, time
import common as c

KEEP_CALLS, KEEP_EVENTS, MAX_BYTES = 300, 1000, 5_000_000
_lock = threading.Lock()
_calls = collections.deque(maxlen=KEEP_CALLS)
_events = collections.deque(maxlen=KEEP_EVENTS)
_local = threading.local()
_active = {}                 # op id -> running call, readable from other threads


def _write(row):
    try:
        d = c.output_dir() / 'diag'
        d.mkdir(exist_ok=True)
        f = d / 'events.jsonl'
        with _lock:
            if f.exists() and f.stat().st_size > MAX_BYTES:
                f.replace(d / 'events.1.jsonl')
            with open(f, 'a', encoding='utf-8') as out:
                out.write(json.dumps(row, ensure_ascii=False, default=str) + '\n')
    except OSError:
        pass


def event(kind, **fields):
    op, tool = c.current_op()
    row = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'event': kind, 'op': op, 'tool': tool, **fields}
    _events.append(row)
    _write(row)
    return row


def events(kinds=None, limit=100):
    rows = [e for e in list(_events) if kinds is None or e['event'] in kinds]
    return rows[-limit:]


def begin_call(tool):
    op, _ = c.current_op()
    call = {'op': op, 'tool': tool, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 't0': time.monotonic(),
            'last': time.monotonic(), 'stage': 'run', 'spans': []}
    _local.call, _local.depth = call, 0
    _active[op] = call
    return call


def end_call(code):
    call = getattr(_local, 'call', None)
    if not call:
        return
    _local.call = None
    _active.pop(call['op'], None)
    total = time.monotonic() - call['t0']
    top = {}
    for name, sec, depth in call['spans']:
        if depth == 0:
            top[name] = top.get(name, 0) + sec
    row = {'op': call['op'], 'tool': call['tool'], 'time': call['time'], 'code': code, 'seconds': round(total, 3),
           'human_seconds': round(sum(s for n, s in top.items() if n.startswith('human_')), 3),
           'phases': {n: round(s, 3) for n, s in top.items()},
           'detail': [{'phase': n, 'seconds': round(s, 3), 'level': d} for n, s, d in call['spans']]}
    row['other_seconds'] = round(max(0.0, total - sum(top.values())), 3)
    _calls.append(row)
    _write({'event': 'call', **{k: v for k, v in row.items() if k != 'detail'}})


@contextlib.contextmanager
def span(name):
    call, depth = getattr(_local, 'call', None), getattr(_local, 'depth', 0)
    t = time.monotonic()
    if call:
        call['stage'], call['last'] = name, t
    _local.depth = depth + 1
    try:
        yield
    finally:
        _local.depth = depth
        if call:
            call['spans'].append((name, time.monotonic() - t, depth))
            call['last'] = time.monotonic()


def touch(stage):
    """The running call reports what it is doing now."""
    call = getattr(_local, 'call', None)
    if call:
        call['stage'], call['last'] = stage, time.monotonic()


def active():
    """Calls running now: stage, elapsed time and time since the last stage change."""
    now = time.monotonic()
    return [{'op': x['op'], 'tool': x['tool'], 'stage': x['stage'], 'elapsed_s': round(now - x['t0'], 1),
             'since_last_activity_s': round(now - x['last'], 1)} for x in list(_active.values())]


def calls(limit=50):
    return list(_calls)[-limit:]


def slowest(limit=10):
    """Phases ranked by total time over the recorded calls. Waiting for a person is kept apart."""
    data, human = {}, 0.0
    for row in list(_calls):
        for name, sec in row['phases'].items():
            if name.startswith('human_'):
                human += sec
            else:
                data.setdefault(name, []).append(sec)
    ranked = [{'phase': n, 'count': len(v), 'total_s': round(sum(v), 2), 'median_s': round(statistics.median(v), 3),
               'max_s': round(max(v), 2)} for n, v in data.items()]
    ranked.sort(key=lambda r: -r['total_s'])
    return {'phases': ranked[:limit], 'waiting_for_person_s': round(human, 2)}


def per_tool(limit=15):
    """Calls of each tool: how many, the first one, the middle one, the slow end, and how many failed."""
    data = {}
    for row in list(_calls):
        data.setdefault(row['tool'], []).append(row)
    out = []
    for n, rows in data.items():
        v = [round(r['seconds'] - r['human_seconds'], 3) for r in rows]
        s = sorted(v)
        out.append({'tool': n, 'calls': len(v), 'first_s': v[0], 'median_s': round(statistics.median(v), 3), 'p95_s': s[max(0, -(-95 * len(s) // 100) - 1)], 'failed': sum(1 for r in rows if r['code'] != 'OK'), 'total_s': round(sum(v), 2)})
    return sorted(out, key=lambda r: -r['total_s'])[:limit]


def reset():
    _calls.clear(); _events.clear(); _active.clear()
