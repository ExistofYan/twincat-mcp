"""ADS access for TwinCAT 3 through TcAdsDll.dll (ctypes, standard library only).

Backend = raw ADS calls (DllBackend on Windows; tests plug in a fake).
Client  = symbols, data types, decode/encode of values.
"""
import ctypes, os, re, struct, threading, time, datetime, fnmatch
import common as c
from lib import offline

IG_HND_BYNAME, IG_VAL_BYHND, IG_RELEASE_HND = 0xF003, 0xF005, 0xF006
IG_SYM_VERSION, IG_INFO_BYNAMEEX = 0xF008, 0xF009
IG_SYM_UPLOAD, IG_DT_UPLOAD, IG_UPLOADINFO2 = 0xF00B, 0xF00E, 0xF00F
IG_SUM_READ, IG_SUM_WRITE, IG_SUM_RW = 0xF080, 0xF081, 0xF082        # one request for many variables; the offset is their number
PORT_SYSTEM = 10000

STATES = {0: 'INVALID', 1: 'IDLE', 2: 'RESET', 3: 'INIT', 4: 'START', 5: 'RUN', 6: 'STOP', 7: 'SAVECFG',
          8: 'LOADCFG', 9: 'POWERFAILURE', 10: 'POWERGOOD', 11: 'ERROR', 12: 'SHUTDOWN', 13: 'SUSPEND',
          14: 'RESUME', 15: 'CONFIG', 16: 'RECONFIG', 17: 'STOPPING', 18: 'INCOMPATIBLE', 19: 'EXCEPTION'}
ERRORS = {
    1: '内部错误', 6: '目标端口不存在（PLC 未运行或 TwinCAT 处于 Config 模式）', 7: '目标计算机不存在（路由/NetId 错误）',
    18: '端口被禁用', 19: '端口已连接', 1792: '设备一般错误', 1793: '服务不支持', 1794: '无效的 IndexGroup',
    1795: '无效的 IndexOffset', 1796: '不允许读/写', 1797: '参数长度不正确', 1798: '参数值无效',
    1799: '设备未就绪', 1800: '设备忙', 1803: '内存不足', 1804: '参数无效', 1805: '未找到', 1806: '语法错误',
    1807: '对象不兼容', 1808: '符号不存在', 1809: '符号版本无效（程序已重新下载）', 1810: '服务器状态无效',
    1814: '通知句柄无效', 1821: '超时', 1830: '设备异常', 1856: '客户端错误', 1857: '服务参数无效',
    1861: '超时（目标无响应）', 1863: '端口未连接', 1864: '端口未打开', 1867: '内部错误', 1872: '路由器未启动',
}
ADST = {2: 'h', 3: 'i', 4: 'f', 5: 'd', 16: 'b', 17: 'B', 18: 'H', 19: 'I', 20: 'q', 21: 'Q', 33: '?'}
PRIM = {'BOOL': '?', 'BIT': '?', 'BYTE': 'B', 'USINT': 'B', 'SINT': 'b', 'WORD': 'H', 'UINT': 'H', 'INT': 'h',
        'DWORD': 'I', 'UDINT': 'I', 'DINT': 'i', 'LWORD': 'Q', 'ULINT': 'Q', 'LINT': 'q', 'REAL': 'f', 'LREAL': 'd',
        'TIME': 'I', 'TOD': 'I', 'TIME_OF_DAY': 'I', 'DATE': 'I', 'DT': 'I', 'DATE_AND_TIME': 'I', 'LTIME': 'Q'}
RANGES = {'b': (-128, 127), 'B': (0, 255), 'h': (-32768, 32767), 'H': (0, 65535), 'i': (-2 ** 31, 2 ** 31 - 1),
          'I': (0, 2 ** 32 - 1), 'q': (-2 ** 63, 2 ** 63 - 1), 'Q': (0, 2 ** 64 - 1)}
MAX_ELEMS = 1000


class _NoSum(Exception):
    """The answer to a sum request is not what it should be: ask one by one."""


class AdsError(Exception):
    def __init__(self, code, where=''):
        super().__init__(f'ADS {code}')
        self.code, self.where = code, where


def tool_error(e, symbol=None):
    code = e.code
    meaning = ERRORS.get(code, '未知错误')
    if code == 1808:
        return c.ToolError('SYMBOL_NOT_FOUND', f'符号不存在：{symbol}', '用 ads_symbols(filter=...) 查找正确的名称，例如 MAIN.nCount 或 GVL_IO.bStart',
                           ads_code=code)
    if code in (6, 7, 1861, 1863, 1864, 1872):
        return c.ToolError('RUNTIME_UNREACHABLE', f'ADS {code}：{meaning}',
                           '用 ads_status 查看 TwinCAT 是 Run 还是 Config、PLC 是否已下载并运行', ads_code=code)
    return c.ToolError('ADS_ERROR', f'ADS {code}：{meaning}' + (f'（{e.where}）' if e.where else ''), '', ads_code=code)


# ------------------------------------------------------------------ net id
def parse_netid(s):
    parts = s.split('.')
    if len(parts) != 6 or not all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
        raise c.ToolError('INVALID_ARGS', 'AMS NetId 格式应为 x.x.x.x.x.x：' + s)
    return bytes(int(p) for p in parts)


def fmt_netid(b):
    return '.'.join(str(x) for x in b)


# ------------------------------------------------------------------ ctypes backend
class _NetId(ctypes.Structure):
    _fields_ = [('b', ctypes.c_ubyte * 6)]

class _Addr(ctypes.Structure):
    _fields_ = [('netId', _NetId), ('port', ctypes.c_ushort)]

class _Version(ctypes.Structure):
    _fields_ = [('version', ctypes.c_ubyte), ('revision', ctypes.c_ubyte), ('build', ctypes.c_ushort)]


def dll_candidates():
    cfg = c.settings()['ads']
    out = []
    if cfg.get('dll'):
        out.append(cfg['dll'])
    bits64 = struct.calcsize('P') == 8
    roots = [os.environ.get('TWINCAT3DIR', ''), os.environ.get('TwinCAT3Dir', '')]
    drive = os.environ.get('SystemDrive', 'C:')
    roots.append(drive + '\\TwinCAT\\3.1\\')
    for base in [drive + '\\TwinCAT']:
        out.append(os.path.join(base, 'Common64' if bits64 else 'Common32', 'TcAdsDll.dll'))
    for r in roots:
        if r:
            out.append(os.path.join(os.path.dirname(r.rstrip('\\/')), 'Common64' if bits64 else 'Common32', 'TcAdsDll.dll'))
    out.append(os.path.join(os.environ.get('SystemRoot', 'C:\\Windows'), 'System32', 'TcAdsDll.dll'))
    seen, res = set(), []
    for p in out:
        k = p.lower()
        if k not in seen:
            seen.add(k)
            res.append(p)
    return res


class DllBackend:
    def __init__(self):
        if os.name != 'nt':
            raise c.ToolError('ADS_UNAVAILABLE', 'ADS 只能在装有 TwinCAT 的 Windows 离线机上使用')
        cfg = c.settings()['ads']
        self.dll = None
        for p in dll_candidates():
            if os.path.isfile(p):
                try:
                    self.dll = ctypes.WinDLL(p)
                    self.path = p
                    break
                except OSError:
                    continue
        if self.dll is None:
            raise c.ToolError('ADS_UNAVAILABLE', '找不到可用的 TcAdsDll.dll（需与 Python 位数一致）',
                              '确认已安装 TwinCAT 3；64 位 Python 需要 C:\\TwinCAT\\Common64\\TcAdsDll.dll，可在 settings.json 的 ads.dll 指定')
        L, UL, P = ctypes.c_long, ctypes.c_ulong, ctypes.POINTER(_Addr)
        d = self.dll
        d.AdsPortOpenEx.restype = L
        d.AdsPortCloseEx.argtypes = [L]
        d.AdsGetLocalAddressEx.argtypes = [L, P]
        d.AdsSyncSetTimeoutEx.argtypes = [L, L]
        d.AdsSyncReadReqEx2.argtypes = [L, P, UL, UL, UL, ctypes.c_void_p, ctypes.POINTER(UL)]
        d.AdsSyncWriteReqEx.argtypes = [L, P, UL, UL, UL, ctypes.c_void_p]
        d.AdsSyncReadWriteReqEx2.argtypes = [L, P, UL, UL, UL, ctypes.c_void_p, UL, ctypes.c_void_p, ctypes.POINTER(UL)]
        d.AdsSyncReadStateReqEx.argtypes = [L, P, ctypes.POINTER(ctypes.c_ushort), ctypes.POINTER(ctypes.c_ushort)]
        d.AdsSyncWriteControlReqEx.argtypes = [L, P, ctypes.c_ushort, ctypes.c_ushort, UL, ctypes.c_void_p]
        d.AdsSyncReadDeviceInfoReqEx.argtypes = [L, P, ctypes.c_char_p, ctypes.POINTER(_Version)]
        for f in ('AdsPortCloseEx', 'AdsGetLocalAddressEx', 'AdsSyncSetTimeoutEx', 'AdsSyncReadReqEx2', 'AdsSyncWriteReqEx',
                  'AdsSyncReadWriteReqEx2', 'AdsSyncReadStateReqEx', 'AdsSyncWriteControlReqEx', 'AdsSyncReadDeviceInfoReqEx'):
            getattr(d, f).restype = L
        self.timeout = int(cfg['timeout_ms'])
        self.netid_override = parse_netid(cfg['netid']) if cfg.get('netid') else None
        self.port = 0
        self.local = None
        self.lock = threading.RLock()

    def _open(self):
        if self.port:
            return
        p = self.dll.AdsPortOpenEx()
        if not p:
            raise c.ToolError('ADS_UNAVAILABLE', '无法打开 ADS 端口', '确认 TwinCAT 系统服务（AMS 路由器）已启动')
        addr = _Addr()
        err = self.dll.AdsGetLocalAddressEx(p, ctypes.byref(addr))
        if err:
            self.dll.AdsPortCloseEx(p)
            raise AdsError(err, 'GetLocalAddress')
        self.dll.AdsSyncSetTimeoutEx(p, self.timeout)
        self.port, self.local = p, bytes(addr.netId.b)

    def _addr(self, port, netid=None):
        self._open()
        a = _Addr()
        nid = parse_netid(netid) if netid else (self.netid_override or self.local)
        for i in range(6):
            a.netId.b[i] = nid[i]
        a.port = port
        return a

    def _check(self, err, where):
        if err:
            if err in (1863, 1864, 18):
                self.close()
            raise AdsError(err, where)

    def local_netid(self):
        with self.lock:
            self._open()
            return fmt_netid(self.local)

    def target_netid(self):
        with self.lock:
            self._open()
            return fmt_netid(self.netid_override or self.local)

    def read(self, port, ig, io, n, netid=None):
        with self.lock:
            a = self._addr(port, netid)
            buf = ctypes.create_string_buffer(max(n, 1))
            got = ctypes.c_ulong(0)
            self._check(self.dll.AdsSyncReadReqEx2(self.port, ctypes.byref(a), ig, io, n, buf, ctypes.byref(got)), 'Read')
            return buf.raw[:got.value]

    def write(self, port, ig, io, data, netid=None):
        guard(port, ig, io, data, netid)
        with self.lock:
            a = self._addr(port, netid)
            buf = ctypes.create_string_buffer(bytes(data), len(data))
            self._check(self.dll.AdsSyncWriteReqEx(self.port, ctypes.byref(a), ig, io, len(data), buf), 'Write')

    def readwrite(self, port, ig, io, n, data, netid=None):
        guard(port, ig, io, data, netid, True)
        with self.lock:
            a = self._addr(port, netid)
            rbuf = ctypes.create_string_buffer(max(n, 1))
            wbuf = ctypes.create_string_buffer(bytes(data), len(data))
            got = ctypes.c_ulong(0)
            self._check(self.dll.AdsSyncReadWriteReqEx2(self.port, ctypes.byref(a), ig, io, n, rbuf, len(data), wbuf,
                                                        ctypes.byref(got)), 'ReadWrite')
            return rbuf.raw[:got.value]

    def read_state(self, port, netid=None):
        with self.lock:
            a = self._addr(port, netid)
            s, d = ctypes.c_ushort(0), ctypes.c_ushort(0)
            self._check(self.dll.AdsSyncReadStateReqEx(self.port, ctypes.byref(a), ctypes.byref(s), ctypes.byref(d)), 'ReadState')
            return s.value, d.value

    def write_control(self, port, ads_state, dev_state=0, netid=None):
        offline.check_ads(offline.RUN_STATE)
        with self.lock:
            a = self._addr(port, netid)
            self._check(self.dll.AdsSyncWriteControlReqEx(self.port, ctypes.byref(a), ads_state, dev_state, 0, None), 'WriteControl')

    def device_info(self, port, netid=None):
        with self.lock:
            a = self._addr(port, netid)
            name = ctypes.create_string_buffer(64)
            v = _Version()
            self._check(self.dll.AdsSyncReadDeviceInfoReqEx(self.port, ctypes.byref(a), name, ctypes.byref(v)), 'DeviceInfo')
            return name.value.decode('latin-1', 'replace'), f'{v.version}.{v.revision}.{v.build}'

    def close(self):
        if self.port:
            try:
                self.dll.AdsPortCloseEx(self.port)
            except Exception:
                pass
        self.port = 0


def guard(port, ig, io, data, netid=None, readwrite=False):
    """Before anything is sent that could change a value on the target. A sum request is looked into: it may carry writes."""
    if not readwrite:
        return offline.check_ads('写入', None if netid else [(port, ig, io, len(data))])
    if ig in (IG_INFO_BYNAMEEX, IG_HND_BYNAME, IG_SUM_READ):
        return
    if ig == IG_SUM_RW and len(data) >= 16 * io and all(struct.unpack_from('<I', data, 16 * i)[0] == IG_INFO_BYNAMEEX for i in range(io)):
        return
    where = [(port, *struct.unpack_from('<III', data, 12 * i)) for i in range(io)] if ig == IG_SUM_WRITE and not netid and 0 < 12 * io <= len(data) else None
    offline.check_ads('写入', where)


# ------------------------------------------------------------------ parsing
def _cstr(buf, off, n, enc='latin-1'):
    return buf[off:off + n].decode(enc, 'replace')


def _comment(raw):
    """The table does not say how comments are stored: UTF-8 or the code page of the PC that built the program (Chinese: GBK), else Western."""
    if raw.isascii():
        return raw.decode('ascii')
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        pass
    # Only the common Chinese characters and signs count: "°C" would also be a valid, but wrong, pair of GBK.
    pairs, single = len(re.findall(rb'[\xb0-\xf7][\xa1-\xfe]', raw)), len(re.findall(rb'(?<![\x80-\xff])[\x80-\xff](?![\x80-\xff])', raw))
    if re.search(rb'[\xa1-\xa9\xb0-\xd7][\xa1-\xfe]', raw) and (re.fullmatch(rb'(?:[\x00-\x7f]|[\xa1-\xa9\xb0-\xf7][\xa1-\xfe])*', raw) or pairs > 2 * single):
        return raw.decode('gbk', 'replace')
    return raw.decode('cp1252', 'replace')


def parse_symbol(buf, off=0):
    if len(buf) - off < 30:
        raise c.ToolError('ADS_ERROR', '符号信息长度不足')
    elen, ig, io, size, adst, flags, nl, tl, cl = struct.unpack_from('<IIIIIIHHH', buf, off)
    p = off + 30
    name = _cstr(buf, p, nl); p += nl + 1
    typ = _cstr(buf, p, tl); p += tl + 1
    com = _comment(buf[p:p + cl])
    return {'name': name, 'type': typ, 'comment': com, 'ig': ig, 'io': io, 'size': size, 'adst': adst,
            'flags': flags}, (off + elen if elen else len(buf))


def parse_symbols(buf, count=None):
    out, off = [], 0
    while off + 30 <= len(buf) and (count is None or len(out) < count):
        sym, nxt = parse_symbol(buf, off)
        if nxt <= off:
            break
        out.append(sym)
        off = nxt
    return out


def parse_datatype(buf, off=0):
    (elen, ver, h1, h2, size, offs, adst, flags, nl, tl, cl, adim, nsub) = struct.unpack_from('<IIIIIIIIHHHHH', buf, off)
    p = off + 42
    name = _cstr(buf, p, nl); p += nl + 1
    typ = _cstr(buf, p, tl); p += tl + 1
    com = _comment(buf[p:p + cl]); p += cl + 1
    dims = []
    for _ in range(adim):
        lo, n = struct.unpack_from('<iI', buf, p)
        dims.append((lo, n))
        p += 8
    subs = []
    for _ in range(nsub):
        if p + 42 > off + elen:
            break
        sub, nxt = parse_datatype(buf, p)
        subs.append(sub)
        p = nxt
    d = {'name': name, 'type': typ, 'comment': com, 'size': size, 'offs': offs, 'adst': adst,
         'flags': flags, 'dims': dims, 'subitems': subs}
    if flags & 0x2000 and size in (1, 2, 4, 8):
        d['enum'] = _enum_names(buf, p, off + elen, size, flags, adst)
    return d, off + elen


def _enum_names(buf, p, end, size, flags, adst):
    """{number: name} from the tail of a data type entry, or {} when it does not read cleanly: then only numbers are used."""
    try:
        p += (16 if flags & 0x80 else 0) + (size if flags & 0x200 else 0)
        if flags & 0x800:                                   # methods
            if struct.unpack_from('<H', buf, p)[0]:
                return {}
            p += 2
        if flags & 0x1000:                                  # attributes
            n = struct.unpack_from('<H', buf, p)[0]; p += 2
            for _ in range(n):
                p += 2 + buf[p] + 1 + buf[p + 1] + 1
        n, out = struct.unpack_from('<H', buf, p)[0], {}
        p += 2
        for _ in range(n):
            k = buf[p]
            name = _cstr(buf, p + 1, k)
            p += k + 2
            if p + size > end or not re.fullmatch(r'[A-Za-z_]\w*', name):
                return {}
            out[int.from_bytes(buf[p:p + size], 'little', signed=adst in (2, 3, 16, 20))] = name
            p += size
        return out
    except (struct.error, IndexError):
        return {}


def enum_names(t, types):
    """{number: name} of an enumeration, through aliases."""
    for _ in range(8):
        dt = (types or {}).get(norm(t))
        if not dt or dt['subitems']:
            return {}
        if dt.get('enum'):
            return dt['enum']
        t = dt['type']
    return {}


def parse_datatypes(buf, count=None):
    out, off = {}, 0
    while off + 42 <= len(buf) and (count is None or len(out) < count):
        dt, nxt = parse_datatype(buf, off)
        if nxt <= off:
            break
        out[norm(dt['name'])] = dt
        off = nxt
    return out


# ------------------------------------------------------------------ decode / encode
def norm(t):
    return ' '.join((t or '').split()).upper()


def _string_type(T):
    m = re.fullmatch(r'(W?STRING)(?:\s*[\(\[]\s*(\d+)\s*[\)\]])?', T)
    return m[1] if m else None


def _array(T):
    m = re.fullmatch(r'ARRAY\s*\[(.+?)\]\s*OF\s+(.+)', T)
    if not m:
        return None
    dims = []
    for part in m[1].split(','):
        lo, _, hi = part.partition('..')
        try:
            dims.append((int(lo), int(hi) - int(lo) + 1))
        except ValueError:
            dims.append((None, None))
    return dims, m[2].strip()


def _count(dims):
    n = 1
    for lo, k in dims:
        if k is None:
            return None
        n *= k
    return n


def _ptr_fmt(T, size):
    if re.match(r'(POINTER|REFERENCE)\s+TO\b', T) or T in ('PVOID', 'UXINT', 'XWORD', '__UXINT', '__XWORD'):
        return {8: 'Q', 4: 'I'}.get(size)
    if T in ('XINT', '__XINT'):
        return {8: 'q', 4: 'i'}.get(size)
    return None


def fmt_time(ms):
    neg, ms = ms < 0, abs(int(ms))
    d, r = divmod(ms, 86400000); h, r = divmod(r, 3600000); m, r = divmod(r, 60000); s, r = divmod(r, 1000)
    parts = [f'{v}{u}' for v, u in ((d, 'd'), (h, 'h'), (m, 'm'), (s, 's'), (r, 'ms')) if v]
    return ('-' if neg else '') + 'T#' + (''.join(parts) or '0ms')


def parse_time(v):
    if type(v) is int:
        return v
    if isinstance(v, str):
        m = re.fullmatch(r'(?i)\s*(?:T|TIME)#(-)?((?:\d+(?:\.\d+)?(?:ms|d|h|m|s)_?)+)\s*', v)
        if m:
            total = 0.0
            for num, unit in re.findall(r'(?i)(\d+(?:\.\d+)?)(ms|d|h|m|s)', m[2]):
                total += float(num) * {'ms': 1, 's': 1000, 'm': 60000, 'h': 3600000, 'd': 86400000}[unit.lower()]
            return -int(round(total)) if m[1] else int(round(total))
    raise c.ToolError('VALUE_INVALID', f'时间值应为毫秒整数或 T#1s500ms 形式：{v!r}')


def _conv_out(T, v):
    if T in ('TIME',):
        return v
    if T in ('TOD', 'TIME_OF_DAY'):
        h, r = divmod(v, 3600000); m, r = divmod(r, 60000); s, ms = divmod(r, 1000)
        return f'TOD#{h:02d}:{m:02d}:{s:02d}.{ms:03d}'
    if T in ('DATE', 'DT', 'DATE_AND_TIME'):
        dt = datetime.datetime(1970, 1, 1) + datetime.timedelta(seconds=v)
        return dt.strftime('%Y-%m-%d') if T == 'DATE' else dt.strftime('%Y-%m-%dT%H:%M:%S')
    if isinstance(v, float):
        return v if v == v and v not in (float('inf'), float('-inf')) else str(v)
    return v


def decode(t, adst, size, data, types, enc='gbk', depth=0):
    T = norm(t)
    if T in PRIM:
        fmt = PRIM[T]
        n = struct.calcsize(fmt)
        if len(data) < n:
            raise c.ToolError('ADS_ERROR', f'数据长度不足：{t}')
        if fmt == '?':
            return data[0] != 0
        return _conv_out(T, struct.unpack_from('<' + fmt, data)[0])
    st = _string_type(T)
    if st == 'STRING':
        return data.split(b'\0', 1)[0].decode(enc, 'replace')[:2000]
    if st == 'WSTRING':
        raw = data
        for i in range(0, len(data) - 1, 2):
            if data[i:i + 2] == b'\0\0':
                raw = data[:i]
                break
        return raw.decode('utf-16-le', 'replace')[:2000]
    arr = _array(T)
    if arr:
        dims, elem = arr
        n = _count(dims)
        if n and size and size % n == 0:
            es = size // n
            return [decode(elem, 0, es, data[i * es:(i + 1) * es], types, enc, depth + 1) for i in range(min(n, MAX_ELEMS))]
    pf = _ptr_fmt(T, size)
    if pf:
        return struct.unpack_from('<' + pf, data)[0]
    dt = types.get(T) if types else None
    if dt:
        if dt['subitems']:
            if depth > 6:
                return '…'
            return {s['name']: decode(s['type'], s['adst'], s['size'], data[s['offs']:s['offs'] + s['size']], types, enc, depth + 1)
                    for s in dt['subitems']}
        if dt['dims'] and dt['type']:
            n = _count([(lo, k) for lo, k in dt['dims']])
            if n and size % n == 0:
                es = size // n
                return [decode(dt['type'], dt['adst'], es, data[i * es:(i + 1) * es], types, enc, depth + 1) for i in range(min(n, MAX_ELEMS))]
        if dt['type'] and norm(dt['type']) != T and depth < 8:
            return decode(dt['type'], dt['adst'], size, data, types, enc, depth + 1)
    fmt = ADST.get(adst)
    if fmt and struct.calcsize(fmt) == size:
        return data[0] != 0 if fmt == '?' else struct.unpack_from('<' + fmt, data)[0]
    return {'raw_hex': data[:256].hex(), 'size': size, 'note': '无法识别的类型；结构体请读取成员，如 X.member'}


def encode(t, adst, size, value, types, enc='gbk', depth=0):
    T = norm(t)
    if T in PRIM:
        fmt = PRIM[T]
        if fmt == '?':
            if type(value) is bool or value in (0, 1):
                return b'\x01' if value else b'\x00'
            raise c.ToolError('VALUE_INVALID', f'BOOL 需要 true/false：{value!r}')
        if T in ('TIME', 'TOD', 'TIME_OF_DAY'):
            value = parse_time(value) if T == 'TIME' else value
        if T in ('DATE', 'DT', 'DATE_AND_TIME') and isinstance(value, str):
            try:
                d = datetime.datetime.fromisoformat(value.replace('Z', ''))
                value = int((d - datetime.datetime(1970, 1, 1)).total_seconds())
            except ValueError:
                raise c.ToolError('VALUE_INVALID', f'日期格式应为 2024-01-31 或 2024-01-31T08:00:00：{value}')
        if fmt in 'fd':
            if type(value) not in (int, float) or type(value) is bool:
                raise c.ToolError('VALUE_INVALID', f'{t} 需要数字：{value!r}')
            if fmt == 'f' and abs(value) > 3.4028235e38:
                raise c.ToolError('VALUE_INVALID', f'超出 REAL 范围：{value}')
            return struct.pack('<' + fmt, float(value))
        if type(value) is not int:
            raise c.ToolError('VALUE_INVALID', f'{t} 需要整数：{value!r}')
        lo, hi = RANGES[fmt]
        if not lo <= value <= hi:
            raise c.ToolError('VALUE_INVALID', f'{t} 取值范围 {lo}..{hi}：{value}')
        return struct.pack('<' + fmt, value)
    st = _string_type(T)
    if st:
        if not isinstance(value, str):
            raise c.ToolError('VALUE_INVALID', f'{t} 需要字符串')
        raw = value.encode(enc) if st == 'STRING' else value.encode('utf-16-le')
        term = 1 if st == 'STRING' else 2
        if len(raw) + term > size:
            raise c.ToolError('VALUE_INVALID', f'字符串过长：{len(raw)} 字节，{t} 最多 {size - term} 字节')
        return raw + b'\0' * (size - len(raw))
    arr = _array(T)
    if arr:
        dims, elem = arr
        n = _count(dims)
        if not isinstance(value, list) or n is None or len(value) != n or size % n:
            raise c.ToolError('VALUE_INVALID', f'{t} 需要长度为 {n} 的数组；或写单个元素，如 name[3]')
        es = size // n
        return b''.join(encode(elem, 0, es, v, types, enc, depth + 1) for v in value)
    dt = types.get(T) if types else None
    if dt and not dt['subitems'] and dt['type'] and norm(dt['type']) != T and depth < 8:
        names = enum_names(t, types)
        if isinstance(value, str) and names:
            hit = [k for k, v in names.items() if v.upper() == value.strip().rsplit('.', 1)[-1].upper()]
            if not hit:
                raise c.ToolError('VALUE_INVALID', f'枚举 {t} 没有 {value}', '可用：' + '、'.join(f'{v}={k}' for k, v in list(names.items())[:40]))
            value = hit[0]
        elif names and type(value) is int and value not in names:
            raise c.ToolError('VALUE_INVALID', f'枚举 {t} 没有数值 {value}', '可用：' + '、'.join(f'{v}={k}' for k, v in list(names.items())[:40]))
        if isinstance(value, str) and not _string_type(norm(dt['type'])) and norm(dt['type']) != 'TIME':
            raise c.ToolError('VALUE_INVALID', f'{t} 是枚举/别名，请写整数值', '先 ads_read 看当前值，或用 plc_variables 查看枚举成员的数值')
        return encode(dt['type'], dt['adst'], size, value, types, enc, depth + 1)
    fmt = ADST.get(adst)
    if fmt and fmt != '?' and struct.calcsize(fmt) == size and not (dt and dt['subitems']):
        if type(value) not in (int, float) or type(value) is bool:
            raise c.ToolError('VALUE_INVALID', f'{t} 需要数字（枚举请写整数值）')
        if fmt in 'fd':
            return struct.pack('<' + fmt, float(value))
        if type(value) is not int or not RANGES[fmt][0] <= value <= RANGES[fmt][1]:
            raise c.ToolError('VALUE_INVALID', f'{t} 需要范围内的整数')
        return struct.pack('<' + fmt, value)
    raise c.ToolError('TYPE_UNSUPPORTED', f'不支持直接写入 {t}', '结构体/功能块请逐个成员写入，如 MAIN.stData.fPosition')


# ------------------------------------------------------------------ client
NAME_RE = re.compile(r'[A-Za-z_][A-Za-z0-9_]*(\[[0-9, ]+\])*(\.[A-Za-z_][A-Za-z0-9_]*(\[[0-9, ]+\])*)*')


class Client:
    def __init__(self, backend):
        self.b = backend
        self.cache = {}
        self.no_sum = set()         # ports that do not know sum requests
        self.lock = threading.Lock()

    @property
    def enc(self):
        return c.settings()['ads']['string_encoding']

    def local_netid(self):
        try:
            return self.b.local_netid()
        except AdsError as e:
            raise tool_error(e)

    def state(self, port):
        try:
            s, d = self.b.read_state(port)
            return {'state': STATES.get(s, str(s)), 'ads_state': s, 'device_state': d}
        except AdsError as e:
            return {'state': 'UNREACHABLE', 'ads_code': e.code, 'reason': ERRORS.get(e.code, '')}

    def device(self, port):
        try:
            n, v = self.b.device_info(port)
            return {'name': n, 'version': v}
        except AdsError as e:
            return {'ads_code': e.code}

    def info(self, port, name):
        if not NAME_RE.fullmatch(name or '') or len(name) > 200:
            raise c.ToolError('INVALID_ARGS', '符号名格式不对：' + str(name), '例如 MAIN.nCount、GVL_IO.bStart、MAIN.arr[3]、MAIN.fbAxis.bInPos')
        try:
            raw = self.b.readwrite(port, IG_INFO_BYNAMEEX, 0, 0xFFFF, name.encode('latin-1') + b'\0')
        except AdsError as e:
            raise tool_error(e, name)
        return parse_symbol(raw)[0]

    def version(self, port):
        try:
            return self.b.read(port, IG_SYM_VERSION, 0, 1)[0]
        except (AdsError, IndexError):
            return None

    def _cached(self, port, key, loader):
        ver = self.version(port)
        k = (port, key)
        with self.lock:
            hit = self.cache.get(k)
            if hit and hit[0] == ver and time.time() - hit[1] < 300:
                return hit[2]
        val = loader()
        with self.lock:
            self.cache[k] = (ver, time.time(), val)
        return val

    def _uploadinfo(self, port):
        try:
            raw = self.b.read(port, IG_UPLOADINFO2, 0, 24)
        except AdsError as e:
            raise tool_error(e)
        return struct.unpack_from('<IIIIII', raw.ljust(24, b'\0'))

    def symbols(self, port):
        def load():
            n, size = self._uploadinfo(port)[:2]
            if size > 64 * 1048576:
                raise c.ToolError('FILE_TOO_LARGE', '符号表过大')
            try:
                raw = self.b.read(port, IG_SYM_UPLOAD, 0, size)
            except AdsError as e:
                raise tool_error(e)
            return parse_symbols(raw, n)
        return self._cached(port, 'symbols', load)

    def types(self, port):
        def load():
            info = self._uploadinfo(port)
            n, size = info[2], info[3]
            if not size or size > 64 * 1048576:
                return {}
            try:
                raw = self.b.read(port, IG_DT_UPLOAD, 0, size)
            except AdsError:
                return {}
            return parse_datatypes(raw, n)
        return self._cached(port, 'types', load)

    def read_entry(self, port, e):
        try:
            data = self.b.read(port, e['ig'], e['io'], e['size'])
        except AdsError as ex:
            raise tool_error(ex, e['name'])
        return decode(e['type'], e['adst'], e['size'], data, self.types(port), self.enc)

    def read(self, port, name):
        e = self.info(port, name)
        if e['size'] > 1048576:
            raise c.ToolError('FILE_TOO_LARGE', f'{name} 大小 {e["size"]} 字节，过大', '读取其中的成员或元素')
        return e, self.read_entry(port, e)

    # Many variables in one request. A target that does not know these requests is asked one by one, with the same result.
    def _sum(self, port, ig, count, n, data):
        if port in self.no_sum:
            raise _NoSum()
        try:
            return self.b.readwrite(port, ig, count, n, data)
        except AdsError as e:
            if e.code in (1793, 1794, 1795, 1797):          # not known here: nothing was done
                self.no_sum.add(port)
                raise _NoSum()
            raise tool_error(e)

    def info_many(self, port, names):
        """[entry or ToolError] for each name."""
        good = [n for n in names if NAME_RE.fullmatch(n or '') and len(n) <= 200]
        got, part = {}, 4096
        try:
            for i in range(0, len(good) if len(good) > 1 else 0, 100):
                some = good[i:i + 100]
                wire = [n.encode('latin-1') + b'\0' for n in some]
                raw = self._sum(port, IG_SUM_RW, len(some), len(some) * (8 + part),
                                b''.join(struct.pack('<IIII', IG_INFO_BYNAMEEX, 0, part, len(w)) for w in wire) + b''.join(wire))
                at = 8 * len(some)
                if len(raw) < at:
                    raise _NoSum()
                for k, n in enumerate(some):
                    code, size = struct.unpack_from('<II', raw, 8 * k)
                    got[n] = tool_error(AdsError(code), n) if code else raw[at:at + size]
                    at += size
        except _NoSum:
            got = {}
        out = []
        for n in names:
            try:
                r = got.get(n)
                out.append(r if isinstance(r, c.ToolError) and r.code == 'SYMBOL_NOT_FOUND' else parse_symbol(r)[0] if isinstance(r, bytes) and len(r) >= 30 else self.info(port, n))
            except c.ToolError as ex:
                out.append(ex)
        return out

    def _types_for(self, port, entries):
        return self.types(port) if any(norm(e['type']) not in PRIM and not _string_type(norm(e['type'])) for e in entries) else {}

    def read_raw(self, port, entries):
        """[bytes or ToolError] for each entry."""
        out, i = [], 0
        for e in entries:
            if isinstance(e, c.ToolError):
                raise e
        while i < len(entries):
            some, size = [], 0
            while i < len(entries) and len(some) < 500 and (not some or size + entries[i]['size'] <= 262144):
                some.append(entries[i]); size += entries[i]['size']; i += 1
            try:
                if len(some) < 2:
                    raise _NoSum()
                raw = self._sum(port, IG_SUM_READ, len(some), 4 * len(some) + size, b''.join(struct.pack('<III', e['ig'], e['io'], e['size']) for e in some))
                if len(raw) != 4 * len(some) + size:
                    raise _NoSum()
                at = 4 * len(some)
                for k, e in enumerate(some):
                    code = struct.unpack_from('<I', raw, 4 * k)[0]
                    out.append(tool_error(AdsError(code), e['name']) if code else raw[at:at + e['size']])
                    at += e['size']
            except _NoSum:
                for e in some:
                    try:
                        out.append(self.b.read(port, e['ig'], e['io'], e['size']))
                    except AdsError as ex:
                        out.append(tool_error(ex, e['name']))
        return out

    def read_many(self, port, entries):
        """[value or ToolError] for each entry."""
        types, out = self._types_for(port, entries), []
        for e, raw in zip(entries, self.read_raw(port, entries)):
            try:
                out.append(raw if isinstance(raw, c.ToolError) else decode(e['type'], e['adst'], e['size'], raw, types, self.enc))
            except c.ToolError as ex:
                out.append(ex)
        return out

    def write_many(self, port, plan):
        """plan = [(entry, bytes)]. Returns [None or ToolError]."""
        offline.check_ads('写变量', [(port, e['ig'], e['io'], len(d)) for e, d in plan])
        if len(plan) > 1:
            try:
                raw = self._sum(port, IG_SUM_WRITE, len(plan), 4 * len(plan),
                                b''.join(struct.pack('<III', e['ig'], e['io'], len(d)) for e, d in plan) + b''.join(d for _, d in plan))
                if len(raw) != 4 * len(plan):
                    return [c.ToolError('ADS_ERROR', '目标没有说清写入结果')] * len(plan)          # never sent a second time: reading back shows what happened
                return [tool_error(AdsError(x), e['name']) if x else None for (e, _), x in zip(plan, struct.unpack(f'<{len(plan)}I', raw))]
            except _NoSum:
                pass
            except c.ToolError as ex:
                return [ex] * len(plan)                     # perhaps written, perhaps not: reading back shows it
        out = []
        for e, d in plan:
            try:
                self.b.write(port, e['ig'], e['io'], d)
                out.append(None)
            except AdsError as ex:
                out.append(tool_error(ex, e['name']))
        return out

    def encode_for(self, port, e, value):
        return encode(e['type'], e['adst'], e['size'], value, self.types(port), self.enc)


def matches(name, patterns):
    return any(fnmatch.fnmatchcase(name.upper(), p.upper()) for p in patterns)
