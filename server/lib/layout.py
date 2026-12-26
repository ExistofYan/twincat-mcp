# -*- coding: utf-8 -*-
"""Memory layout of ST types: size, alignment and member offsets.

TwinCAT 3 aligns a member to its own size, at most to pack_mode (8 when no attribute is given).
Structures, arrays, unions and enumerations follow that rule and are exact. A function block has
hidden parts (method table, interfaces) the source does not show, so its size is never stated as exact.
"""
import re

from lib import stsim

SIZE = {'BOOL': 1, 'BYTE': 1, 'SINT': 1, 'USINT': 1, 'WORD': 2, 'INT': 2, 'UINT': 2, 'DWORD': 4, 'DINT': 4, 'UDINT': 4, 'REAL': 4,
        'LWORD': 8, 'LINT': 8, 'ULINT': 8, 'LREAL': 8, 'TIME': 4, 'TOD': 4, 'TIME_OF_DAY': 4, 'DATE': 4, 'DT': 4, 'DATE_AND_TIME': 4,
        'LTIME': 8, 'LDATE': 8, 'LTOD': 8, 'LTIME_OF_DAY': 8, 'LDT': 8, 'LDATE_AND_TIME': 8, 'HRESULT': 4, 'OTCID': 4,
        'GUID': 16, 'CLSID': 16, 'IID': 16, 'AMSNETID': 6, 'AMSADDR': 8}
PLATFORM = {'PVOID', 'UXINT', 'XINT', 'XWORD', '__UXINT', '__XINT', '__XWORD'}


class Unknown(Exception):
    """The size depends on something outside the project."""


def align(n, a):
    return (n + a - 1) // a * a


def pack_mode(unit):
    m = re.search(r"\{\s*attribute\s+'pack_mode'\s*:=\s*'(\d+)'", unit.decl_text, re.I)
    return (int(m[1]) or 1) if m else 8


def size(model, t, unit=None, pointer=8):
    """(bytes, alignment) of a type node."""
    k = t[0]
    if k == 'pointer':
        return pointer, pointer
    if k == 'string':
        n = int(model.const(t[2], unit)) + 1
        return (n * 2, 2) if t[3] == 'WSTRING' else (n, 1)
    if k == 'array':
        n, a = size(model, t[3], unit, pointer)
        for lo, hi in t[2]:
            if lo == '*':
                raise Unknown('ARRAY[*]')
            n *= int(model.const(hi, unit)) - int(model.const(lo, unit)) + 1
        return n, a
    name = t[2].upper().split('.')[-1]
    if name == 'BIT':
        return 1, 1
    if name in ('STRING', 'T_MAXSTRING'):
        return (81 if name == 'STRING' else 256), 1
    if name == 'WSTRING':
        return 162, 2
    if name in SIZE:
        return SIZE[name], 1 if name == 'AMSNETID' else 2 if name == 'AMSADDR' else 4 if SIZE[name] == 16 else SIZE[name]
    if name in PLATFORM:
        return pointer, pointer
    u = model.top(name)
    if u is None:
        raise Unknown(t[2])
    kind = u.header.get('kind')
    if kind == 'ALIAS':
        return size(model, u.header['alias'], u, pointer)
    if kind == 'ENUM':
        return size(model, ('name', 0, u.header.get('base') or 'INT'), None, pointer)
    if u.kind == 'Itf':
        return pointer, pointer
    if kind in ('STRUCT', 'UNION'):
        r = members(model, u, pointer)
        return r['size'], r['align']
    raise Unknown(t[2])


def members(model, unit, pointer=8):
    """Offsets of all members of a structure or union, padding included."""
    pack, union = pack_mode(unit), unit.header.get('kind') == 'UNION'
    rows, at, big, bit = [], 0, 1, 0
    for u in reversed(model.chain(unit.obj)):
        for v in u.vars:
            if v['type'][0] == 'name' and v['type'][2].upper() == 'BIT':     # up to eight BITs share a byte
                if bit % 8 == 0:
                    at += 1
                rows.append({'name': v['name'], 'offset': at - 1, 'bit': bit % 8, 'size': 0, 'align': 1, 'pad': 0})
                bit += 1
                continue
            bit = 0
            n, a = size(model, v['type'], u, pointer)
            a = min(a, pack)
            big = max(big, a)
            start = 0 if union else align(at, a)
            rows.append({'name': v['name'], 'offset': start, 'size': n, 'align': a, 'pad': 0 if union else start - at})
            at = max(at, n) if union else start + n
    end = align(at, big)
    return {'members': rows, 'size': end, 'align': big, 'tail_pad': end - at, 'pack_mode': pack, 'padding': sum(r['pad'] for r in rows) + end - at}
