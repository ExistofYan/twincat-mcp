"""Read a Windows crash dump (.dmp, .mdmp, .hdmp) without a debugger: which module failed, at which address, and what was
loaded in the process. Only names, versions, build times and addresses are read; the memory contents are never returned."""
import datetime, mmap, struct
from pathlib import PureWindowsPath

ACCESS = {0: '读', 1: '写', 8: '执行'}


def _version(ms, ls):
    return f'{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}'


def built(stamp):
    """The build time in the file header. Some linkers write a hash there; such a value is not a date."""
    try:
        d = datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return d.strftime('%Y-%m-%d') if 2000 <= d.year <= datetime.datetime.now().year + 1 else None


def read(path, stack=24):
    """{exception, modules, stack, bits}. Raises ValueError when it is not a dump."""
    with open(path, 'rb') as f:
        try:
            m = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        except ValueError:
            raise ValueError('空文件')
        with m:
            try:
                return _read(m, stack)
            except struct.error:
                raise ValueError('转储文件不完整')


def _read(m, depth):
    if m[:4] != b'MDMP':
        raise ValueError('不是 Windows 转储文件')
    n, rva = struct.unpack_from('<II', m, 8)
    streams = {}
    for i in range(min(n, 200)):
        kind, size, at = struct.unpack_from('<III', m, rva + 12 * i)
        streams.setdefault(kind, (at, size))
    mods = []
    if 4 in streams:
        at = streams[4][0]
        for i in range(min(struct.unpack_from('<I', m, at)[0], 5000)):
            p = at + 4 + 108 * i
            base, size, _, stamp, name = struct.unpack_from('<QIIII', m, p)
            sig, _, vms, vls = struct.unpack_from('<IIII', m, p + 24)
            ln = struct.unpack_from('<I', m, name)[0]
            mods.append({'base': base, 'size': size, 'path': m[name + 4:name + 4 + min(ln, 2000)].decode('utf-16-le', 'replace'),
                         'version': _version(vms, vls) if sig == 0xFEEF04BD else None, 'built': built(stamp)})
    mods.sort(key=lambda x: x['base'])

    def where(a):
        x = next((x for x in mods if x['base'] <= a < x['base'] + x['size']), None)
        return f'{PureWindowsPath(x["path"]).name}+0x{a - x["base"]:08x}' if x else None
    arch = struct.unpack_from('<H', m, streams[7][0])[0] if 7 in streams else None
    out = {'bits': {0: 32, 9: 64}.get(arch), 'exception': None, 'stack': [],
           'modules': [{'name': PureWindowsPath(x['path']).name, 'path': x['path'], 'version': x['version'], 'built': x['built']} for x in mods]}
    if 6 not in streams:
        return out
    at = streams[6][0]
    code, _, _, addr, npar = struct.unpack_from('<IIQQI', m, at + 8)
    par = struct.unpack_from('<2Q', m, at + 40)
    e = {'code': f'{code:08x}', 'address': f'0x{addr:x}', 'at': where(addr)}
    if code == 0xC0000005 and npar >= 2:
        e.update(access=ACCESS.get(par[0], str(par[0])), target=f'0x{par[1]:x}', null_pointer=par[1] < 0x10000)
    out['exception'] = e
    ctx = struct.unpack_from('<II', m, at + 160)[1]
    if arch == 0:
        sp, width = struct.unpack_from('<I', m, ctx + 0xC4)[0], 4
    elif arch == 9:
        sp, width = struct.unpack_from('<Q', m, ctx + 0x98)[0], 8
    else:
        return out
    ranges = []
    if 5 in streams:
        a = streams[5][0]
        for i in range(min(struct.unpack_from('<I', m, a)[0], 100000)):
            start, size, pos = struct.unpack_from('<QII', m, a + 4 + 16 * i)
            ranges.append((start, size, pos))
    if 9 in streams:
        a = streams[9][0]
        cnt, pos = struct.unpack_from('<QQ', m, a)
        for i in range(min(cnt, 1000000)):
            start, size = struct.unpack_from('<QQ', m, a + 16 + 16 * i)
            if start <= sp < start + size:
                ranges.append((start, size, pos))
            pos += size
    hit = next((r for r in ranges if r[0] <= sp < r[0] + r[1]), None)
    if hit:                                 # every value on the stack that points into a module: may contain leftovers, the order is right
        lo = hit[2] + sp - hit[0]
        raw = m[lo:min(lo + 32768, hit[2] + hit[1])]
        for (v,) in struct.iter_unpack('<I' if width == 4 else '<Q', raw[:len(raw) // width * width]):
            w = where(v)
            if w and w not in out['stack']:
                out['stack'].append(w)
                if len(out['stack']) >= depth:
                    break
    return out
