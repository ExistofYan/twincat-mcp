"""Selftest part 12: what version 4.0 added and the question bank (check_bank) does not show by itself."""
import json, struct
import common as c
from check_v3 import Kit
from lib import esi, jobs, onlinechange, pragmas, signals as sg

MEM = """
TYPE U_Conv :
UNION
    n : DWORD; f : REAL; a : ARRAY[0..3] OF BYTE; w : ARRAY[0..1] OF WORD; i : INT; st : ST_In;
END_UNION
END_TYPE
TYPE ST_In :
STRUCT
    lo : BYTE; hi : BYTE; nW : INT;
END_STRUCT
END_TYPE
{attribute 'pack_mode' := '1'}
TYPE ST_Tel :
STRUCT
    nCmd : BYTE; nPos : DINT; fV : REAL; aV : ARRAY[0..1] OF INT; s : STRING(5); b : BOOL;
END_STRUCT
END_TYPE
PROGRAM PRG_Mem
VAR
    u, u2 : U_Conv; p : POINTER TO REAL; pb : POINTER TO BYTE; n : DWORD := 16#42F70000; f, g : REAL; nSum, nSum2 : UDINT; i : INT;
    st, st2 : ST_Tel; aBuf : ARRAY[0..63] OF BYTE; nSize : UDINT; nCmp : DINT; pst : POINTER TO ST_Tel; nP : DINT; aW : ARRAY[0..3] OF WORD; b5 : BYTE;
END_VAR
//--
u.f := 1.0; u2 := u; u2.a[3] := 16#C0;
p := ADR(n); f := p^;
st.nCmd := 7; st.nPos := -2; st.fV := 123.5; st.aV[1] := 258; st.s := 'abc'; st.b := TRUE;
nSize := SIZEOF(st);
pb := ADR(st); nSum := 0; FOR i := 0 TO UDINT_TO_INT(nSize) - 1 DO nSum := nSum + pb^; pb := pb + 1; END_FOR
MEMCPY(ADR(aBuf[2]), ADR(st), nSize);
MEMCPY(ADR(st2), ADR(aBuf[2]), nSize);
nSum2 := 0; pb := ADR(aBuf); FOR i := 0 TO 63 DO nSum2 := nSum2 + pb[i]; END_FOR
nCmp := MEMCMP(ADR(st), ADR(st2), nSize);
pst := ADR(aBuf[2]); nP := pst^.nPos; pst^.nPos := 5;
MEMCPY(ADR(aW), ADR(aBuf[2]), 5); b5 := aBuf[3];
MEMSET(ADR(u2.n), 16#FF, 2);
"""


def conditional(k):
    k.t.section('v4.0 条件编译')
    t = lambda s, names={}: pragmas.active(s, names, None).split()
    k.ok(t("a\n{IF defined (X)}\nb\n{ELSIF hasvalue(Y,'2')}\nc\n{ELSE}\nd\n{END_IF}\ne", {'Y': '2'}) == ['a', 'c', 'e'], 'the branch of a define with a value')
    k.ok(t("a\n{IF defined (X)}\nb\n{IF defined(Z)}q{END_IF}{ELSE}\nd\n{END_IF}\ne") == ['a', 'd', 'e'], 'nested, not defined')
    k.ok(t("{define X '1'}{IF NOT defined(X) OR (hasvalue(X,'1') AND defined(X))}b{END_IF}") == ['b'], 'define, NOT, OR, AND')
    k.ok(t("{undefine X}{IF defined(X)}b{END_IF}'{IF}' // {END_IF}", {'X': ''}) == ["'{IF}'", '//', '{END_IF}'], 'undefine; texts and comments are left alone')
    bad = 0
    for s in ('{IF defined(X)} a', '{END_IF}', '{IF foo(X)}a{END_IF}'):
        try:
            t(s)
        except pragmas.Problem:
            bad += 1
    k.ok(bad == 3, 'open, stray and unknown conditions are problems, not guesses')


def memory(k):
    k.t.section('v4.0 共用体、按字节访问、内存复制')
    from bank import Q
    x = Q(k, 'V40')
    k.fresh(3)
    x.write(MEM)
    s = sum(bytes([7]) + (-2 & 0xFFFFFFFF).to_bytes(4, 'little') + struct.pack('<f', 123.5) + b'\0\0\x02\x01abc\0\0\0\x01')
    x.test([('memory', [({}, 1, {'u.n': 0x3F800000, 'u.a[3]': 0x3F, 'u.w[1]': 0x3F80, 'u.st.nW': 0x3F80, 'u.st.lo': 0, 'f': 123.5, 'nSize': 20, 'nSum': s, 'nSum2': s, 'st2.nPos': -2, 'st2.fV': 123.5, 'st2.aV[1]': 258, 'st2.s': 'abc', 'st2.b': True, 'nCmp': 0, 'nP': -2, 'aBuf[3]': 5, 'b5': 5, 'aW[0]': 0x0507, 'u2.a[3]': 0xC0, 'u2.a[0]': 255, 'u2.a[1]': 255, 'u2.a[2]': 0x80})])], program='PRG_Mem')


def templates(k):
    k.t.section('v4.0 代码模板逐个仿真载入')
    from bank import Q
    kinds = [i for i in c.TOOLS['plc_snippet'][0]['inputSchema']['properties']['kind']['enum']]
    k.ok({'signal_capture', 'byte_frame', 'store_forward', 'record_batch', 'start_permit', 'alarm_list', 'csv_rotate'} <= set(kinds), 'new templates listed')
    x = Q(k, 'V40S')
    x.project()
    for n in ('signal_capture', 'byte_frame', 'store_forward', 'record_batch', 'start_permit', 'alarm_list', 'csv_rotate'):
        s = k.call('plc_snippet', kind=n)
        k.call('plc_change', project=x.plc, changes=[{'op': 'write', 'kind': 'FUNCTION_BLOCK', 'name': s['name'], 'declaration': s['declaration'], 'implementation': s['implementation']}], build=False)
        r = k.call('st_test', project=x.plc, fb=s['name'], cases=[{'id': '1', 'title': 'idle', 'steps': [{'set': {}, 'cycles': 50, 'expect': {}}]}])
        k.ok(r['result'] == 'PASS' and '仿真' not in s.get('usage', ''), n)
    lint = k.call('plc_lint', project=x.plc)
    k.ok(not [i for i in lint['findings'] if i['severity'] == 'error'], 'no lint error in them')


def answers(k):
    k.t.section('v4.0 数值与任务结论')
    k.ok(esi.num('-5') == -5 and esi.num('#x10') == 16, 'negative decimals and hex')
    k.ok(jobs.outcome({'state': 'running'}) is None and jobs.outcome({'state': 'failed', 'result': {'code': 'XAE_BUSY'}})['retryable'], 'outcome of a job')
    k.ok(jobs.outcome({'state': 'failed', 'result': None})['retryable'] is False, 'a failure without an answer is not repeated')
    u, w, odd = sg.unwrap([350, 355, 1, 6], 360)
    k.ok([round(i) for i in u] == [350, 355, 361, 366] and w == 1 and not odd, 'turn over')
    k.ok(onlinechange._assigned('IF a THEN p := ADR(x); END_IF', 'p') == 'branch' and onlinechange._assigned('IF a THEN b := 1; END_IF p := ADR(x);', 'p') == 'cycle' and onlinechange._assigned('x.p := 1;', 'p') is None, 'where a pointer is set')
    k.fresh(3)
    e = k.err('st_test', project='workspace/none/none.plcproj', fb='FB_X', cases=[{'id': '1', 'title': 't', 'steps': [{'set': {}, 'cycles': 1, 'expect': {}}]}])
    k.ok(e['code'] and e['hint'], 'a project that is not there')


def run(t, s):
    k = Kit(t, s)
    for part in (conditional, memory, templates, answers):
        part(k)
