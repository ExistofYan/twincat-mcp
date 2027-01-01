"""Per-working-copy change history.

Before a file in workspace/<copy>/ is written, created or removed, its previous state is kept in
workspace/_history/<copy>/<op-id>/. One tool call is one step (plc_change with 10 edits is one step).
Undo restores the files of the latest steps in reverse order.

Changes made through the XAE tree are written by XAE when it saves. For those the project files are kept
before the save and compared afterwards (guard / settle), so they are one step of the same history. What a
person changes and saves in XAE is not recorded; undo notices it and stops instead of overwriting it.
"""
import hashlib, json, os, shutil, threading, time
from pathlib import Path
import common as c

KEEP = 50
_lock = threading.Lock()


def _ws():
    from lib import fs
    return fs.AREAS['workspace']


def _copy_of(rel):
    parts = rel.replace('\\', '/').split('/')
    if len(parts) < 3 or parts[0] != 'workspace' or parts[1].startswith(('_', '.')):
        return None
    return parts[1], '/'.join(parts[2:])


def _at(copy):
    from lib import fs
    return fs.place(copy)


def _dir(copy):
    return _ws() / '_history' / copy


def _load(copy):
    f = _dir(copy) / 'journal.json'
    try:
        return json.loads(f.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []


def _save(copy, entries):
    d = _dir(copy)
    d.mkdir(parents=True, exist_ok=True)
    (d / 'journal.json').write_text(json.dumps(entries, ensure_ascii=False, indent=1), encoding='utf-8')


def record(rel, deleting=False):
    """Remember the current state of a workspace file before it changes."""
    cp = _copy_of(rel)
    if not cp:
        return
    copy, inner = cp
    op, tool = c.current_op()
    if not op:
        import uuid
        op, tool = time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:6], 'direct'
    with _lock:
        entries = _load(copy)
        entry = next((e for e in entries if e['op'] == op), None)
        if entry is None:
            entry = {'op': op, 'tool': tool, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'files': []}
            entries.append(entry)
        entry['at'] = time.time()
        if any(f['path'] == inner for f in entry['files']):
            return
        src = _at(copy) / inner
        existed = src.is_file()
        if existed:
            dst = _dir(copy) / op / inner
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        entry['files'].append({'path': inner, 'existed': existed})
        if deleting:
            from lib import fs
            fs.mark(rel, 'structure')
        while len(entries) > KEEP:
            old = entries.pop(0)
            shutil.rmtree(_dir(copy) / old['op'], ignore_errors=True)
        _save(copy, entries)


# ------------------------------------------------------------------ files that XAE writes
SKIP = {'.vs', '_boot', '_compileinfo', '_export', '_libraries', '.git', '.svn', 'obj', 'bin'}
GUARD_MAX = 200 * 1024 * 1024
_guards = {}          # copy -> {'dir': Path, 'files': {inner: sha}, 'seen': {inner: (time, size)}, 'op': id}. The kept files stay for the next call.
FRESH_NS = 2_000_000_000        # a file written this recently may change again without a new time stamp: it is always read


def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _sig(p):
    s = p.stat()
    return (s.st_mtime_ns, s.st_size) if time.time_ns() - s.st_mtime_ns > FRESH_NS else None


def _xae_files(copy):
    from lib import fs
    root, out = _at(copy), {}
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP and not fs.linked(Path(folder) / d)]
        for n in names:
            p = Path(folder) / n
            if p.suffix.lower() in fs.ALL and not n.startswith('.') and not fs.linked(p):
                out[p.relative_to(root).as_posix()] = p
    return out


def guard(solution_rel):
    """Keep the project files as they are before XAE changes them. Once per tool call; False when that is not possible."""
    cp = _copy_of(solution_rel or '')
    op, _ = c.current_op()
    if not cp or not op:
        return False
    copy = cp[0]
    if (_guards.get(copy) or {}).get('op') == op:
        return True
    d = _dir(copy) / '_guard'
    try:
        files = _xae_files(copy)
        if sum(p.stat().st_size for p in files.values()) > GUARD_MAX:
            drop(copy)
            return False
        old = _guards.get(copy)
        if not old or not d.is_dir() or old.get('root') != str(_at(copy)):
            drop(copy)
            shutil.rmtree(d, ignore_errors=True)
            old = {'files': {}, 'seen': {}}
        have, seen = {}, {}
        for inner, p in files.items():
            sig, dst = _sig(p), d / inner
            if not sig or old['seen'].get(inner) != sig:      # only what has changed since the last call is copied again
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dst)
                have[inner] = _sha(dst)
            else:
                have[inner] = old['files'][inner]
            seen[inner] = sig
        for inner in set(old['files']) - set(files):
            (d / inner).unlink(missing_ok=True)
        _guards[copy] = {'dir': d, 'files': have, 'seen': seen, 'op': op, 'root': str(_at(copy))}
        return True
    except OSError:
        _guards.pop(copy, None)
        shutil.rmtree(d, ignore_errors=True)
        return False


def settle(solution_rel):
    """After XAE has saved: record the files that changed as part of the current step. Returns their names."""
    cp = _copy_of(solution_rel or '')
    g = _guards.get(cp[0]) if cp else None
    op, tool = c.current_op()
    if not g or g['op'] != op:
        return []
    copy, changed = cp[0], []
    with _lock:
        entries = _load(copy)
        entry = next((e for e in entries if e['op'] == op), None)
        now = {}
        for k, p in _xae_files(copy).items():
            sig = _sig(p)
            now[k] = g['files'][k] if sig and k in g['files'] and g['seen'].get(k) == sig else _sha(p)
        for inner in sorted(set(now) | set(g['files'])):
            if now.get(inner) == g['files'].get(inner):
                continue
            if entry is None:
                entry = {'op': op, 'tool': tool, 'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'files': []}
                entries.append(entry)
            row = next((f for f in entry['files'] if f['path'] == inner), None)
            if row is None:
                if inner in g['files']:
                    dst = _dir(copy) / op / inner
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(g['dir'] / inner, dst)
                row = {'path': inner, 'existed': inner in g['files']}
                entry['files'].append(row)
            row['after'] = now.get(inner)
            changed.append(inner)
        if changed:
            while len(entries) > KEEP:
                shutil.rmtree(_dir(copy) / entries.pop(0)['op'], ignore_errors=True)
            entry['at'] = time.time()
            _save(copy, entries)
        for inner in changed:                       # a second save in the same call compares with this state
            if inner in now:
                g['files'][inner] = now[inner]
                g['seen'][inner] = None             # the kept file is the older one: the next call copies this file again
            else:
                g['files'].pop(inner, None)
    return changed


def drop(copy=None):
    for k in [copy] if copy else list(_guards):
        g = _guards.pop(k, None)
        if g:
            shutil.rmtree(g['dir'], ignore_errors=True)


def last_change(copy):
    """When this service last wrote a file of this project, or 0."""
    return max((e.get('at') or 0 for e in _load(copy)), default=0)


def before(rel):
    """(known, text) of a file as it was before the current tool call; text is None for a new file."""
    from lib import fs
    cp, op = _copy_of(rel), c.current_op()[0]
    e = next((e for e in _load(cp[0]) if e['op'] == op), None) if cp and op else None
    f = next((f for f in e['files'] if f['path'] == cp[1]), None) if e else None
    return (True, fs.text_of(_dir(cp[0]) / op / cp[1]) if f['existed'] else None) if f else (False, None)


def listing(copy):
    entries = _load(copy)
    return [{'step': i + 1, 'tool': e['tool'], 'time': e['time'], 'files': [f['path'] + ('' if f['existed'] else '（新建）') for f in e['files']]}
            for i, e in enumerate(entries)]


def undo(copy, steps=1, force=False):
    """Undo the latest `steps` operations. Returns the files restored/removed."""
    from lib import fs
    with _lock:
        entries = _load(copy)
        if not entries:
            raise c.ToolError('OBJECT_NOT_FOUND', '这个工作副本没有可撤销的修改')
        steps = min(steps, len(entries))
        undone, restored, removed = entries[-steps:], [], []
        latest = {}
        for e in undone:
            for f in e['files']:
                latest[f['path']] = f
        moved = []
        for path, f in latest.items():
            p = _at(copy) / path
            if 'after' in f and (_sha(p) if p.is_file() else None) != f['after']:
                moved.append(path)
        if moved and not force:
            raise c.ToolError('CONFLICT', '这些文件在该步之后又被改过（可能是在 XAE 中手动保存的），没有撤销：' + '、'.join(moved[:10]),
                              '撤销会丢掉那些改动。用户同意时用 force=true', files=moved)
        trash = _ws() / '_trash' / ('undo_' + time.strftime('%Y%m%d_%H%M%S'))
        for e in reversed(undone):
            for f in reversed(e['files']):
                fs.mark(f'workspace/{copy}/{f["path"]}', 'structure')
                target = _at(copy) / f['path']
                if f['existed']:
                    src = _dir(copy) / e['op'] / f['path']
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, target)
                    restored.append(f['path'])
                elif target.exists():
                    dst = trash / copy / f['path']
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(target), str(dst))
                    removed.append(f['path'])
            shutil.rmtree(_dir(copy) / e['op'], ignore_errors=True)
        _save(copy, entries[:-steps])
    c.touched(copy)
    return {'undone_steps': [{'tool': e['tool'], 'time': e['time']} for e in reversed(undone)],
            'xae_step': any('after' in f for e in undone for f in e['files']), 'restored': sorted(set(restored)), 'removed_new_files': sorted(set(removed)), 'remaining_steps': len(entries) - steps}
