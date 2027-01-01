"""In-memory stand-in for TcAdsDll, used only by the selftest."""
import struct
from lib.ads import guard, AdsError, IG_INFO_BYNAMEEX, IG_SYM_VERSION, IG_UPLOADINFO2, IG_SYM_UPLOAD, IG_DT_UPLOAD


def sym_entry(name, typ, ig, io, size, adst, comment=''):
    n, t, cm = name.encode(), typ.encode(), comment.encode('cp1252')
    body = n + b'\0' + t + b'\0' + cm + b'\0'
    elen = 30 + len(body)
    return struct.pack('<IIIIIIHHH', elen, ig, io, size, adst, 0, len(n), len(t), len(cm)) + body


def dt_entry(name, typ, size, adst, offs=0, subs=(), dims=()):
    n, t = name.encode(), typ.encode()
    body = n + b'\0' + t + b'\0' + b'\0'
    for lo, cnt in dims:
        body += struct.pack('<iI', lo, cnt)
    sub = b''.join(subs)
    elen = 42 + len(body) + len(sub)
    return struct.pack('<IIIIIIIIHHHHH', elen, 1, 0, 0, size, offs, adst, 0, len(n), len(t), 0, len(dims), len(subs)) + body + sub


G = 0x4020
SYMS = [  # name, type, ig, io, size, adst
    ('MAIN.nCount', 'UDINT', G, 0, 4, 19),
    ('MAIN.bRun', 'BOOL', G, 4, 1, 33),
    ('MAIN.fSpeed', 'LREAL', G, 8, 8, 5),
    ('MAIN.sName', 'STRING(20)', G, 16, 21, 30),
    ('MAIN.eState', 'E_State', G, 40, 2, 2),
    ('MAIN.arr', 'ARRAY [0..4] OF INT', G, 44, 10, 65),
    ('MAIN.stData', 'ST_AxisData', G, 56, 24, 65),
    ('MAIN.tDelay', 'TIME', G, 80, 4, 19),
    ('MAIN.wsText', 'WSTRING(10)', G, 84, 22, 31),
    ('GVL_IO.bLampRun', 'BOOL', 0xF030, 0, 1, 33),
]
MEMBERS = [
    ('TwinCAT_SystemInfoVarList._AppInfo.ProjectName', 'STRING(63)', 0x4040, 0, 64, 30),
    ('TwinCAT_SystemInfoVarList._AppInfo.OnlineChangeCnt', 'UDINT', 0x4040, 64, 4, 19),
    ('TwinCAT_SystemInfoVarList._AppInfo.TaskCnt', 'UINT', 0x4040, 68, 2, 18),
    ('TwinCAT_SystemInfoVarList._AppInfo.BootDataLoaded', 'BOOL', 0x4040, 70, 1, 33),
    ('TwinCAT_SystemInfoVarList._TaskInfo[1].TaskName', 'STRING(63)', 0x4040, 80, 64, 30),
    ('TwinCAT_SystemInfoVarList._TaskInfo[1].CycleTime', 'UDINT', 0x4040, 144, 4, 19),
    ('TwinCAT_SystemInfoVarList._TaskInfo[1].LastExecTime', 'UDINT', 0x4040, 148, 4, 19),
    ('TwinCAT_SystemInfoVarList._TaskInfo[1].ExceedCounter', 'UDINT', 0x4040, 152, 4, 19),
    ('TwinCAT_SystemInfoVarList._TaskInfo[1].CycleTimeExceeded', 'BOOL', 0x4040, 156, 1, 33),
    ('TwinCAT_SystemInfoVarList._TaskInfo[1].CycleCount', 'UDINT', 0x4040, 160, 4, 19),
    ('MAIN.stData.fPosition', 'LREAL', G, 56, 8, 5),
    ('MAIN.stData.fVelocity', 'LREAL', G, 64, 8, 5),
    ('MAIN.stData.bHomed', 'BOOL', G, 72, 1, 33),
    ('MAIN.arr[2]', 'INT', G, 48, 2, 2),
]
TYPES = [
    dt_entry('E_State', 'INT', 2, 2),
    dt_entry('ST_AxisData', '', 24, 65, subs=[dt_entry('fPosition', 'LREAL', 8, 5, 0), dt_entry('fVelocity', 'LREAL', 8, 5, 8),
                                              dt_entry('bHomed', 'BOOL', 1, 33, 16)]),
]


class FakeBackend:
    def __init__(self):
        self.mem = {G: bytearray(128), 0xF030: bytearray(8), 0x4040: bytearray(256)}
        si = self.mem[0x4040]
        si[0:9] = b'PLC1_Demo'
        struct.pack_into('<IH', si, 64, 3, 1)
        si[70] = 1
        si[80:87] = b'PlcTask'
        struct.pack_into('<III', si, 144, 100000, 2350, 0)
        self.coe = {(1001, 0x6060 << 16): bytearray(b'\x08'), (1002, 0x6060 << 16): bytearray(b'\x08')}
        self.ec_states = {1001: 8, 1002: 4}
        self.states = {10000: 5, 851: 5}
        self.calls = []
        m = self.mem[G]
        struct.pack_into('<I', m, 0, 42)
        m[4] = 1
        struct.pack_into('<d', m, 8, 12.5)
        m[16:21] = b'hello'
        struct.pack_into('<h', m, 40, 10)
        struct.pack_into('<5h', m, 44, 1, 2, 3, 4, 5)
        struct.pack_into('<dd', m, 56, 100.25, 2.0)
        m[72] = 1
        struct.pack_into('<I', m, 80, 1500)
        m[84:88] = 'Hi'.encode('utf-16-le')
        self.symblob = b''.join(sym_entry(*s) for s in SYMS)
        self.dtblob = b''.join(TYPES)
        self.index = {s[0].upper(): s for s in SYMS + MEMBERS}

    def local_netid(self):
        return '5.1.2.3.1.1'

    def target_netid(self):
        return '5.1.2.3.1.1'

    def _alive(self, port):
        if port == 10000:
            return
        if port not in self.states or self.states[10000] != 5:
            raise AdsError(6)

    def _special_read(self, port, ig, io, n, netid):
        if port == 200 and ig == 1:
            return {6: struct.pack('<I', 23), 2: struct.pack('<IIIIII', 5, 40, 100, 0, 0, 0),
                    0xD: struct.pack('<IIQIIII', 3, 1, 0xF, 1, 86, 6, 2400).ljust(64, b'\0')}[io][:n]
        if port == 300 and ig == 0x5000:
            return {2: struct.pack('<I', 1), 1: struct.pack('<HH', 1, 1)}[io][:n]
        if port == 300 and ig == 0x5001:
            return {1: b'Device 1 (EtherCAT)'.ljust(256, b'\0'), 7: struct.pack('<H', 94), 5: bytes([5, 1, 2, 3, 2, 1])}[io][:n]
        if netid == '5.1.2.3.2.1':
            if port == 0xFFFF:
                if ig == 6: return struct.pack('<I', 2)
                if ig == 7: return struct.pack('<HH', 1001, 1002)[:n]
                if ig == 9: return bytes([self.ec_states[1001], 0, self.ec_states[1002], 0])[:n]
                if ig == 0x45: return struct.pack('<H', 0)
                if ig == 0x11: return struct.pack('<IIII', 2, 0x1C2B3052 if io == 1001 else 0x0BEB3052, 0x10000, 1234 + io)
            if ig == 0xF302 and (port, io) in self.coe:
                return bytes(self.coe[(port, io)])[:n]
            raise AdsError(1793)
        if netid:
            raise AdsError(7)
        return None

    def read(self, port, ig, io, n, netid=None):
        self.requests = getattr(self, 'requests', 0) + 1
        sp = self._special_read(port, ig, io, n, netid)
        if sp is not None:
            return sp
        self._alive(port)
        if ig == IG_SYM_VERSION:
            return b'\x07'
        if ig == IG_UPLOADINFO2:
            return struct.pack('<IIIIII', len(SYMS), len(self.symblob), len(TYPES), len(self.dtblob), 0, 0)
        if ig == IG_SYM_UPLOAD:
            return self.symblob[:n]
        if ig == IG_DT_UPLOAD:
            return self.dtblob[:n]
        if (ig, io, n) == (0x4040, 160, 4):
            return struct.pack('<I', self.cycles(port))
        if ig in self.mem:
            return bytes(self.mem[ig][io:io + n])
        raise AdsError(1794)

    def cycles(self, port):
        """Cycles since the PLC started: moves only while it runs."""
        self.count = getattr(self, 'count', 0) + (self.states[port] == 5)
        return self.count

    def write(self, port, ig, io, data, netid=None):
        guard(port, ig, io, data, netid)
        if netid == '5.1.2.3.2.1':
            self.calls.append(('ec_write', port, ig, io, bytes(data)))
            if ig == 0xF302:
                self.coe[(port, io)] = bytearray(data)
            elif ig == 9:
                self.ec_states[io] = struct.unpack('<H', data)[0]
            return
        self._alive(port)
        self.calls.append(('write', ig, io, bytes(data)))
        self.mem[ig][io:io + len(data)] = data

    def readwrite(self, port, ig, io, n, data, netid=None):
        guard(port, ig, io, data, netid, True)
        self._alive(port)
        self.requests = getattr(self, 'requests', 0) + 1
        if ig in (0xF080, 0xF081, 0xF082) and getattr(self, 'old', False):
            raise AdsError(1793)
        if ig == 0xF080:
            rows = [struct.unpack_from('<III', data, 12 * i) for i in range(io)]
            heads, body, n = b'', b'', self.requests
            for g, o, k in rows:
                try:
                    d, code = FakeBackend.read(self, port, g, o, k), 0
                except AdsError as e:
                    d, code = b'', e.code
                heads += struct.pack('<I', code); body += d.ljust(k, b'\0')
            self.requests = n
            return heads + body
        if ig == 0xF081:
            rows, at, heads = [struct.unpack_from('<III', data, 12 * i) for i in range(io)], 12 * io, b''
            for g, o, k in rows:
                code = getattr(self, 'refuse', {}).get(o, 0)
                if not code:
                    self.calls.append(('write', g, o, bytes(data[at:at + k])))
                    self.mem[g][o:o + k] = data[at:at + k]
                heads += struct.pack('<I', code); at += k
            return heads
        if ig == 0xF082:
            rows, at, heads, body = [struct.unpack_from('<IIII', data, 16 * i) for i in range(io)], 16 * io, b'', b''
            for g, o, r, w in rows:
                name = data[at:at + w].rstrip(b'\0').decode().upper(); at += w
                d = sym_entry(*self.index[name]) if name in self.index else b''
                heads += struct.pack('<II', 0 if d else 1808, len(d)); body += d
            return heads + body
        if ig == IG_INFO_BYNAMEEX:
            name = data.rstrip(b'\0').decode().upper()
            if name not in self.index:
                raise AdsError(1808)
            return sym_entry(*self.index[name])
        raise AdsError(1793)

    def read_state(self, port, netid=None):
        if port == 10000:
            return self.states[10000], 0
        self._alive(port)
        return self.states[port], 0

    def write_control(self, port, ads_state, dev, netid=None):
        self.calls.append(('control', port, ads_state))
        if port == 10000:
            self.states[10000] = 5 if ads_state == 2 else 15
        else:
            self._alive(port)
            self.states[port] = 6 if ads_state == 2 else ads_state

    def device_info(self, port, netid=None):
        self._alive(port)
        return ('TwinCAT System', '3.1.4024') if port == 10000 else ('Plc30 App', '3.1.4024')
