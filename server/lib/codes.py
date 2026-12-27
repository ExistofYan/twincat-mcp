"""Error codes, status words and CAN frames in words. Pure functions, no I/O apart from the data file."""
import functools
import re
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / 'data' / 'codes.txt'
MODES = {-128: '厂商自定义', 0: '没有选择模式', 1: 'PP 轮廓位置', 2: 'VL 速度（变频器）', 3: 'PV 轮廓速度', 4: 'TQ 轮廓转矩', 6: 'HM 回零', 7: 'IP 插补位置', 8: 'CSP 周期同步位置', 9: 'CSV 周期同步速度',
         10: 'CST 周期同步转矩', 11: 'CSTCA 带换相角的周期同步转矩'}
# (mask, value, name) of the CiA 402 state machine in 0x6041
STATES = ((0x4F, 0x00, 'Not ready to switch on', '未准备好'), (0x4F, 0x40, 'Switch on disabled', '禁止接通'), (0x6F, 0x21, 'Ready to switch on', '准备接通'), (0x6F, 0x23, 'Switched on', '已接通'),
          (0x6F, 0x27, 'Operation enabled', '运行使能'), (0x6F, 0x07, 'Quick stop active', '快速停止中'), (0x4F, 0x0F, 'Fault reaction active', '故障反应中'), (0x4F, 0x08, 'Fault', '故障'))
SW_BITS = {4: '主电源电压已接入', 7: '警告', 9: '远程控制有效', 10: '目标到达（含义随模式变化）', 11: '内部限制有效', 12: '随模式变化：CSP/CSV/CST 时为 1 表示跟随主站给定', 13: '随模式变化：位置模式时为跟随误差'}
CW_BITS = {0: '接通', 1: '电压使能', 2: '快速停止（0 有效）', 3: '运行使能', 7: '故障复位（上升沿）', 8: '暂停'}


@functools.lru_cache(maxsize=1)
def tables():
    """{section: (title, source, {code: (text, hint)})}"""
    out, cur = {}, None
    for line in DATA.read_text(encoding='utf-8').splitlines():
        m = re.fullmatch(r'\[([\w-]+)\] (.*?) \| (.*)', line)
        if m:
            cur = {}
            out[m[1]] = (m[2], m[3], cur)
        elif line and line[0] != '#':
            code, text, *hint = line.split('\t')
            cur[int(code, 16)] = (text, hint[0] if hint else '')
    return out


def number(text):
    """An integer from 4655, 0x4655, 16#4655, 4655h. Plain digits can be meant either way: (value, other reading or None)."""
    s = str(text).strip().replace('_', '')
    m = re.fullmatch(r'(?:16#|0[xX])([0-9A-Fa-f]{1,16})|([0-9A-Fa-f]{1,16})[hH]', s)
    if m:
        return int(m[1] or m[2], 16), None
    if re.fullmatch(r'-?\d{1,20}', s):
        return int(s), int(s, 16) if s[0] != '-' and len(s) <= 8 else None
    if re.fullmatch(r'[0-9A-Fa-f]{1,8}', s):
        return int(s, 16), None
    raise ValueError(s)


def look(value, sections):
    out = []
    for k in sections:
        title, source, rows = tables()[k]
        if value in rows:
            text, hint = rows[value]
            out.append({'kind': k, 'table': title, 'code': f'16#{value:0{8 if k == "sdo" else 4}X}', 'decimal': value, 'text': text, **({'hint': hint} if hint else {}), 'source': source})
        elif k == 'emcy' and value & 0xFF00 in rows and value & 0xFF:
            out.append({'kind': k, 'table': title, 'code': f'16#{value:04X}', 'decimal': value, 'text': rows[value & 0xFF00][0] + '（只按大类识别，具体含义查驱动器手册）', 'source': source})
        elif k in ('nc', 'ncplc') and k == 'nc' and value not in tables()['ncplc'][2] and value >> 8 in tables()['nc-range'][2]:
            out.append({'kind': k, 'table': title, 'code': f'16#{value:04X}', 'decimal': value, 'text': tables()['nc-range'][2][value >> 8][0] + '（离线表里没有这一条，按编号段识别）', 'source': source})
        elif k == 'al' and 0x8000 <= value <= 0xFFFF:
            out.append({'kind': k, 'table': title, 'code': f'16#{value:04X}', 'decimal': value, 'text': '厂商自定义码，查从站手册', 'source': source})
    return out


def status_word(v, mode=None):
    st = next(((en, zh) for m, x, en, zh in STATES if v & m == x), ('unknown', '不符合任何状态'))
    out = {'value': f'16#{v:04X}', 'state': st[0], 'state_cn': st[1], 'bits': [f'bit{b} {t}' for b, t in SW_BITS.items() if v >> b & 1]}
    if mode in (8, 9, 10):
        out['follows_command'] = bool(v >> 12 & 1)
        if mode == 8:
            out['following_error'] = bool(v >> 13 & 1)
    return out


def control_word(v):
    cmd = ('故障复位（需要上升沿）' if v & 0x80 else '切断电压' if not v & 2 else '快速停止' if not v & 4 else '关机（到“准备接通”）' if not v & 1 else '接通（到“已接通”）' if not v & 8 else '运行使能')
    return {'value': f'16#{v:04X}', 'command': cmd, 'bits': [f'bit{b} {t}' for b, t in CW_BITS.items() if v >> b & 1]}


# ------------------------------------------------------------------ CAN frames
NMT = {0: 'Boot-up', 4: 'Stopped', 5: 'Operational', 127: 'Pre-operational'}
NMT_CMD = {1: '启动节点', 2: '停止节点', 128: '进入预运行', 129: '复位节点', 130: '复位通信'}


def frame(cob, data):
    """What a CANopen frame with the default identifiers says: {'kind', 'node', ...}. Other identifiers depend on the device configuration."""
    fn, node = cob & 0x780, cob & 0x7F
    if cob == 0:
        return {'kind': 'NMT', 'node': data[1] if len(data) > 1 else None, 'command': NMT_CMD.get(data[0] if data else -1, '未知')}
    if cob == 0x80:
        return {'kind': 'SYNC', 'node': None}
    if cob == 0x100:
        return {'kind': 'TIME', 'node': None}
    if fn == 0x80:
        code = int.from_bytes(data[:2], 'little') if len(data) >= 2 else None
        hit = look(code, ('emcy',)) if code is not None else []
        return {'kind': 'EMCY', 'node': node, 'code': None if code is None else f'16#{code:04X}', 'text': hit[0]['text'] if hit else '厂商自定义', 'error_register': data[2] if len(data) > 2 else None, 'cleared': code == 0}
    if fn == 0x700 and node:
        s = data[0] & 0x7F if data else None
        return {'kind': 'HEARTBEAT', 'node': node, 'state': NMT.get(s, '未知'), 'boot': data[:1] == b'\0'}
    if fn in (0x580, 0x600) and node:
        d = {'kind': 'SDO', 'node': node, 'from': 'server' if fn == 0x580 else 'client'}
        if len(data) < 8:
            return dict(d, step='长度不足 8 字节')
        cs, idx, sub, val = data[0], int.from_bytes(data[1:3], 'little'), data[3], int.from_bytes(data[4:8], 'little')
        ccs = cs >> 5
        obj = f'{idx:04X}:{sub:02X}'
        if cs == 0x80:
            hit = look(val, ('sdo',))
            return dict(d, step='abort', object=obj, abort=f'16#{val:08X}', text=hit[0]['text'] if hit else '未知中止码')
        n = 4 - (cs >> 2 & 3) if cs & 3 == 3 else None
        raw = data[4:4 + n] if n else None
        if d['from'] == 'client':
            step = {1: 'write', 2: 'read', 0: 'write segment', 3: 'read segment', 5: 'block upload', 6: 'block download'}.get(ccs, '未知')
        else:
            step = {3: 'write ok', 2: 'read answer', 1: 'write segment ok', 0: 'read segment answer', 5: 'block download', 6: 'block upload'}.get(ccs, '未知')
        if 'segment' in step or 'block' in step:
            return dict(d, step=step)
        out = dict(d, step=step, object=obj)
        if raw is not None and (step == 'write' or step == 'read answer'):
            out.update(size=n, value=int.from_bytes(raw, 'little'), data=raw.hex(' ').upper())
        return out
    if 0x180 <= cob <= 0x57F and node:
        k = (cob - 0x180) // 0x80
        return {'kind': 'PDO', 'node': node, 'pdo': f'{"TPDO" if k % 2 == 0 else "RPDO"}{k // 2 + 1}'}
    return {'kind': 'OTHER', 'node': None}
