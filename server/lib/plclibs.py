"""PLC libraries installed on this computer, read from the library repository on disk:
<TwinCAT 3.1>\\Components\\Plc\\Managed Libraries\\<vendor>\\<library>\\<version>. No XAE is needed for it."""
import os, re
from pathlib import Path

ROOTS = None             # set by the selftest


def _bases():
    if ROOTS is not None:
        return [Path(r) for r in ROOTS]
    from tools.system import tc_root
    out = [tc_root()]
    e = os.environ
    for d in (e.get('TWINCAT3DIR'), e.get('SystemDrive', 'C:') + '\\TwinCAT\\3.1', *((e.get(k) or '') + '\\Beckhoff\\TwinCAT\\3.1' for k in ('ProgramFiles(x86)', 'ProgramFiles', 'ProgramData') if e.get(k))):
        out.append(Path(d) if d else None)
    return [x for x in out if x]


def repositories():
    seen, out = set(), []
    for b in _bases():
        d = b / 'Components' / 'Plc' / 'Managed Libraries'
        try:
            if d.is_dir() and str(d.resolve()).lower() not in seen:
                seen.add(str(d.resolve()).lower())
                out.append(d)
        except OSError:
            continue
    return out


def key(v):
    return tuple(int(x) for x in re.findall(r'\d+', v or ''))


def installed(name=None):
    """[{name, version, vendor, dir}], newest version of each library first. None: no repository was found, so nothing is known."""
    repos = repositories()
    if not repos:
        return None
    rows = {}
    for r in repos:
        for d in r.glob('*/*/*'):
            if d.is_dir() and re.match(r'\d+(\.\d+)*$', d.name) and (not name or d.parent.name.lower() == name.lower()):
                rows.setdefault((d.parent.name.lower(), d.name, d.parent.parent.name.lower()), {'name': d.parent.name, 'version': d.name, 'vendor': d.parent.parent.name, 'dir': d})
    return sorted(rows.values(), key=lambda x: (x['name'].lower(), [-k for k in key(x['version'])]))


def split(ref):
    """'VisuSymbols,3.5.10.0,System' or 'Tc2_MC2, * (Beckhoff Automation GmbH)' -> (name, version, vendor)."""
    m = re.match(r'\s*([^,]+?)\s*(?:,\s*([^,(]+?)\s*(?:[,(]\s*(.*?)\s*\)?\s*)?)?$', ref or '')
    return (m[1], m[2], m[3] or None) if m else (ref, None, None)


def state(lib, rows):
    """'installed', 'version_missing', 'missing' or None (not known) for one entry of plcproj.info()['libraries']."""
    if rows is None:
        return None
    name, ver, _ = split(lib.get('resolution') or lib['name'])
    vers = [r['version'] for r in rows if r['name'].lower() == name.lower()]
    if not vers:
        return 'missing'
    return 'installed' if ver in (None, '*') or ver in vers else 'version_missing'
