"""Several services from one folder: start.bat a second time gives another AI session a service, a port and an XAE of its own.

Service 1 keeps its state in output/, service n in output/service<n>/. A lock on a file says that a service is alive; Windows drops
the lock when the process ends, however it ends. The XAE that another living service uses is never touched.
"""
import json, os
from pathlib import Path
import common as c

MOST = 4
NUMBER = 1
_held = {}


def folder(n):
    return c.ROOT / 'output' if n == 1 else c.ROOT / 'output' / f'service{n}'


def _lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, 'a+b')
    try:
        if os.name == 'nt':
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def _file(n):
    return folder(n) / 'state' / 'service.lock'


def claim(n):
    f = _lock(_file(n))
    if f:
        _held[n] = f
    return bool(f)


def release():
    for f in _held.values():
        f.close()
    _held.clear()


def use(n):
    """This process is service n from now on."""
    global NUMBER
    NUMBER = n
    if n > 1:
        c.OUTPUT = str(folder(n))
        c.output_dir().mkdir(parents=True, exist_ok=True)


def others():
    """What the other living services use: [{'service', 'pid', 'solution'}]."""
    out = []
    for n in range(1, MOST + 1):
        if n == NUMBER or not _file(n).exists():
            continue
        f = _lock(_file(n))
        if f:                               # nobody holds it: that service has ended
            f.close()
            continue
        try:
            rec = json.loads((folder(n) / 'state' / 'xae.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        out.append({'service': n, 'pid': rec.get('pid'), 'created': rec.get('created'), 'solution': (rec.get('loaded') or {}).get('solution')})
    return out
