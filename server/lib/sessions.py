"""Which AI session a request comes from, and which project it works on.

An MCP client gets an id when it connects and sends it with every request. Several sessions share one XAE: each one keeps its own
project, and a tool without a project argument works on the project of the session that calls it, whoever used XAE last.
A client that sends no id is served as before.
"""
import collections, re, threading, time, uuid

KEEP, ACTIVE_S = 200, 900
_rows, _lock, _local, _no = collections.OrderedDict(), threading.Lock(), threading.local(), [0]


def _add(sid):
    _no[0] += 1
    _rows[sid] = {'id': sid, 'no': _no[0], 'last': time.monotonic(), 'solution': None}
    while len(_rows) > KEEP:
        _rows.popitem(last=False)
    return _rows[sid]


def new():
    with _lock:
        return _add(uuid.uuid4().hex)['id']


def enter(sid):
    """The running thread works for this session. An id from before a restart of the service is taken over."""
    row = None
    if isinstance(sid, str) and re.fullmatch(r'[\x21-\x7e]{1,128}', sid):
        with _lock:
            row = _rows.get(sid) or _add(sid)
            _rows.move_to_end(sid)
            row['last'] = time.monotonic()
    _local.row = row


def current():
    return getattr(_local, 'row', None)


def key():
    row = current()
    return row['id'] if row else ''


def label(row=None):
    row = row or current()
    return f'会话 {row["no"]}' if row else '一个会话'


def remember(solution):
    row = current()
    if row:
        row['solution'] = solution


def others(solution=None):
    """Other sessions that were active a short time ago (and work on this solution)."""
    me, now = current(), time.monotonic()
    with _lock:
        return [r for r in _rows.values() if r is not me and now - r['last'] < ACTIVE_S and (solution is None or r['solution'] == solution)]


def reset():
    with _lock:
        _rows.clear()
        _no[0] = 0
    _local.row = None
