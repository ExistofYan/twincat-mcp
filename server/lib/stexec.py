# -*- coding: utf-8 -*-
"""Offline simulator for ST: each unit is translated once into Python closures, then runs cycle by cycle.

It runs the project's real source with the storage rules of a PLC (overflow, REAL precision, string length, static
and temporary variables, references). It is not the TwinCAT runtime: results are evidence of kind MOCK.
What it does not know raises Unsupported when it is reached, so a test can end as "not run" but never as a false pass.
"""
import functools
import math
import re
import struct
import threading

from lib import layout, stsim
from lib.stsim import FLOATS, INTS, RuntimeProblem, Unsupported

RETURN, EXIT, CONTINUE = 1, 2, 3            # what a statement tells the block around it; None: go on
DATES = {'DATE', 'DT', 'DATE_AND_TIME', 'TOD', 'TIME_OF_DAY', 'LDATE', 'LDT', 'LDATE_AND_TIME', 'LTOD', 'LTIME_OF_DAY'}
SECONDS = {'DATE', 'DT', 'DATE_AND_TIME'}   # stored as seconds since 1970, everything else in ms (L types in ns)
UNKNOWN = ('opaque',)
BOOL = ('b', 'BOOL')
COMPARE = {'=': lambda a, b: a == b, '<>': lambda a, b: a != b, '<': lambda a, b: a < b, '>': lambda a, b: a > b, '<=': lambda a, b: a <= b, '>=': lambda a, b: a >= b}
TRIG = {'SQRT', 'SIN', 'COS', 'TAN', 'ASIN', 'ACOS', 'ATAN', 'EXP'}
WORDS = {'EQ': '=', 'NE': '<>', 'LT': '<', 'GT': '>', 'LE': '<=', 'GE': '>=', 'ADD': '+', 'SUB': '-', 'MUL': '*', 'DIV': '/'}


class Endless(RuntimeProblem):
    """Not a PLC exception, so __CATCH does not see it."""


class Inst:
    """Storage of one program, function block or structure."""
    __slots__ = ('type', 'v', 't', 'std', 'bad')

    def __init__(self, type_, std=False):
        self.type, self.v, self.t, self.std, self.bad = type_, {}, {}, std, None


class Ref:
    """Address of a variable: the dictionary or list that holds it, its key there, its type."""
    __slots__ = ('box', 'key', 'type')

    def __init__(self, box, key, type_=UNKNOWN):
        self.box, self.key, self.type = box, key, type_

    def get(self):
        if self.box.__class__ in SEQ and not 0 <= self.key < len(self.box):
            raise RuntimeProblem('指针越过了数组边界')
        return self.box[self.key]

    def __eq__(self, other):
        if not isinstance(other, Ref):
            return False
        if self.box is other.box and self.key == other.key:
            return True
        a, b = self.get(), other.get()
        return a is b and isinstance(a, (Inst, dict))

    __hash__ = None


Lazy = type('LazyType', (), {'__repr__': lambda s: 'Lazy', '__deepcopy__': lambda s, m: s})()


# ---- bytes: unions, pointers of another type, MEMCPY between different variables
_here = threading.local()                                    # the program that is running in this thread: it knows the layout of structures


class RawMem:
    """Storage that is nothing but bytes: a UNION."""
    __slots__ = ('data',)

    def __init__(self, data):
        self.data = data

    def size(self):
        return len(self.data)

    def read(self, at, n):
        if at < 0 or at + n > len(self.data):
            raise RuntimeProblem(f'访问超出变量的长度（到第 {at + n} 字节，变量只有 {len(self.data)} 字节）')
        return bytes(self.data[at:at + n])

    def write(self, at, data):
        self.read(at, len(data))
        self.data[at:at + len(data)] = data


class VarMem:
    """The bytes of an ordinary variable, or of the array that holds it."""
    __slots__ = ('m', 'box', 'key', 'type', 'one')

    def __init__(self, m, box, key, t):
        self.m, self.box, self.key, self.type, self.one = m, box, key, t, m.bytes(t)
        if not self.one:
            raise Unsupported('按字节访问这种类型的变量')

    def size(self):
        return self.one * (len(self.box) if self.box.__class__ in SEQ else 1)

    def touched(self, at, n):
        if at < 0 or at + n > self.size():
            raise RuntimeProblem(f'访问超出变量的长度（到第 {at + n} 字节，变量只有 {self.size()} 字节）')
        a, b = at // self.one, (at + n - 1) // self.one + 1
        return range(a, b) if self.box.__class__ in SEQ else (self.key,), a * self.one

    def read(self, at, n):
        if n == 0:
            return b''
        keys, base = self.touched(at, n)
        return b''.join(self.m.encode(self.box[k], self.type) for k in keys)[at - base:at - base + n]

    def write(self, at, data):
        if not data:
            return
        keys, base = self.touched(at, len(data))
        buf = bytearray(b''.join(self.m.encode(self.box[k], self.type) for k in keys))
        buf[at - base:at - base + len(data)] = data
        for j, k in enumerate(keys):
            self.m.assign(self.box, k, self.type, bytes(buf[j * self.one:(j + 1) * self.one]))


class View:
    """Elements of one type laid over bytes. Reads and writes go to the bytes."""
    __slots__ = ('m', 'mem', 'at', 'type', 'one', 'n')

    def __init__(self, m, mem, at, t, n=None):
        self.m, self.mem, self.at, self.type, self.one, self.n = m, mem, at, t, m.bytes(t), n
        if not self.one:
            raise Unsupported('按字节访问这种类型的变量')

    def __len__(self):
        return self.n if self.n is not None else max(0, (self.mem.size() - self.at) // self.one)

    def __getitem__(self, k):
        if k.__class__ is slice:
            return [self[j] for j in range(*k.indices(len(self)))]
        return self.m.live(self.mem, self.at + k * self.one, self.type)

    def __iter__(self):
        return (self[k] for k in range(len(self)))

    def __setitem__(self, k, v):
        if k.__class__ is slice:
            for j, x in zip(range(*k.indices(len(self))), v):
                self[j] = x
            return
        self.mem.write(self.at + k * self.one, self.m.encode(v, self.type))


class Members:
    """The members of a structure or union laid over bytes; stands where an Inst keeps its variables."""
    __slots__ = ('m', 'mem', 'at', 'type')

    def __init__(self, m, mem, at, t):
        self.m, self.mem, self.at, self.type = m, mem, at, t

    def __getitem__(self, k):
        at, t = self.m.spot(self.type, k)
        return self.m.live(self.mem, self.at + at, t)

    def __setitem__(self, k, v):
        at, t = self.m.spot(self.type, k)
        self.mem.write(self.at + at, self.m.encode(v, t))

    def __contains__(self, k):
        return k in self.m.spots(self.type)

    def __iter__(self):
        return iter(self.m.spots(self.type))

    def items(self):
        return [(k, self[k]) for k in self]


SEQ = (list, View)


def clone(v):
    """A copy of a structure or array; addresses keep pointing to the same variables."""
    if v.__class__ is dict:
        t = v['t']
        return {'lo': v['lo'], 'v': [clone(x) for x in v['v']] if t[0] in ('struct', 'array', 'fb', 'std', 'union') else v['v'][:], 't': t}
    if v.__class__ is Inst:
        if v.v.__class__ is Members:
            b = v.v
            if b.type[0] == 'union':
                return b.m.overlay(b.type, RawMem(bytearray(b.mem.read(b.at, b.m.bytes(b.type)))), 0)
            n = b.m.default(b.type)
            for k, x in b.items():
                n.v[k] = clone(x)
            return n
        n = Inst(v.type, v.std)
        n.t, n.bad = v.t, v.bad
        n.v = {k: clone(x) if x.__class__ in (dict, Inst) and k != '#' and v.t.get(k, UNKNOWN)[0] != 'itf' else x for k, x in v.v.items()}
        if '#' in v.v:
            n.v['#'] = dict(v.v['#'])
        return n
    return v


@functools.lru_cache(maxsize=4096)
def keeper(t):
    """wrap() for one type, as a function of the value."""
    if t == BOOL:
        return bool
    if t == ('b', 'LREAL'):
        return float
    if t[0] == 'b' and t[1] in INTS:
        bits, signed = INTS[t[1]]
        lo, hi = (-(1 << bits - 1), (1 << bits - 1) - 1) if signed else (0, (1 << bits) - 1)

        def whole(v):
            return v if v.__class__ is int and lo <= v <= hi else wrap(v, t)
        return whole
    return lambda v: wrap(v, t)


def wrap(v, t):
    """Store v as type t, with the overflow a PLC has."""
    k = t[0]
    if k == 'b':
        n = t[1]
        if n in INTS:
            bits, signed = INTS[n]
            v = int(v) & ((1 << bits) - 1)
            return v - (1 << bits) if signed and v >> (bits - 1) else v
        if n == 'BOOL':
            return bool(v)
        if n == 'LREAL':
            return float(v)
        if n == 'REAL':
            try:
                return struct.unpack('<f', struct.pack('<f', float(v)))[0]
            except OverflowError:
                return math.copysign(math.inf, v)
        if n == 'STRING':
            if not isinstance(v, str):
                raise Unsupported('STRING 变量收到了非字符串的值')
            return v[:t[2]] if len(t) > 2 else v
        if n == 'TIME' and not 0 <= v < 1 << 32:
            return v % (1 << 32)
        return v
    if k in ('struct', 'array', 'fb', 'std', 'union'):
        return clone(v)
    if k == 'enum':
        return int(v)
    if k == 'ptr':
        return aim(v, t[1])
    return v


def aim(ref, want):
    """The address as a pointer of the wanted type: an array can be read through a pointer to its elements."""
    if ref.__class__ is not Ref:
        return ref if isinstance(ref, int) else 0
    if want == UNKNOWN or want == ref.type or want[0] == ref.type[0] != 'b' and want[0] != 'array':
        return ref
    if ref.type[0] == 'array':
        v = ref.get()
        while v.__class__ is dict:
            if same(v['t'], want):
                return Ref(v['v'], 0, v['t'])
            if v['t'][0] != 'array' or not v['v']:
                break
            v = v['v'][0]
    if same(ref.type, want) or ref.type == UNKNOWN:
        return ref
    m = getattr(_here, 'machine', None)
    if m is None or not m.bytes(want):
        return Ref({'': Lazy}, '', want)
    mem, at = m.memory_of(ref)                    # other view of the same bytes
    return Ref(View(m, mem, at, want), 0, want)


def same(a, b):
    if a[0] != b[0]:
        return False
    if a[0] == 'b':
        return a[1] == b[1] or a[1] in INTS and b[1] in INTS and INTS[a[1]] == INTS[b[1]]
    return a[:2] == b[:2] if a[0] != 'array' else same(a[2], b[2]) and a[1] == b[1]


def plain(v):
    """A value for JSON."""
    if isinstance(v, Inst):
        return {k: plain(x) for k, x in v.v.items() if k != '#' and not isinstance(x, Ref) and v.t.get(k, UNKNOWN)[0] != 'itf'}
    if isinstance(v, dict) and 'lo' in v:
        return [plain(x) for x in v['v']]
    return None if v is Lazy or isinstance(v, Ref) else v


def as_text(v, name):
    if isinstance(v, bool):
        return 'TRUE' if v else 'FALSE'
    if name in ('TIME', 'LTIME'):
        rest, out = v * 1000000, ''
        for unit, size in (('d', 86400000000000), ('h', 3600000000000), ('m', 60000000000), ('s', 1000000000), ('ms', 1000000), ('us', 1000), ('ns', 1)):
            if rest >= size:
                out += f'{int(rest // size)}{unit}'
                rest %= size
        return ('L' if name == 'LTIME' else '') + 'T#' + (out or '0ms')
    if name in DATES:
        import datetime
        d = datetime.datetime(1970, 1, 1) + datetime.timedelta(milliseconds=v)
        l = 'L' if name[0] == 'L' else ''
        clock = d.strftime('%H:%M:%S') + (f'.{d.microsecond // 1000:03d}' if d.microsecond else '')
        kind = name.lstrip('L')
        return l + ('D#' + f'{d:%Y-%m-%d}' if kind == 'DATE' else 'TOD#' + clock if kind in ('TOD', 'TIME_OF_DAY') else 'DT#' + f'{d:%Y-%m-%d}-' + clock)
    if name == 'REAL':
        s = f'{v:.7g}'
        return s if re.search(r'[.en]', s) else s + '.0'
    return str(v)


def from_text(s, name):
    if name == 'BOOL':
        return s.strip().upper() in ('TRUE', '1')
    m = re.match(r'\s*[-+]?\d+(\.\d+)?([eE][-+]?\d+)?' if name in FLOATS else r'\s*[-+]?\d+', s)
    return (float(m[0]) if name in FLOATS else int(m[0])) if m else 0


def convert(v, src, dst):
    """What xxx_TO_yyy does."""
    if v is Lazy:
        raise Unsupported('值的类型不能仿真')
    if dst == 'STRING':
        return as_text(v, src)
    if isinstance(v, str):
        return wrap(from_text(v, dst), ('b', dst))
    if src in stsim.TIMES and dst in stsim.TIMES:
        kind = dst.lstrip('L')
        if src.lstrip('L') in ('DT', 'DATE_AND_TIME', 'DATE') and kind in ('TOD', 'TIME_OF_DAY'):
            return v % 86400000
        if kind == 'DATE':
            return v - v % 86400000
        return v
    if src in stsim.TIMES:                        # to the number the PLC stores
        v = v / 1000 if src in SECONDS else v * 1000000 if src[0] == 'L' else v
        v = v if dst in FLOATS and v % 1 else round(v)
    elif dst in stsim.TIMES:
        v = v * 1000 if dst in SECONDS else v / 1000000 if dst[0] == 'L' else v
        return int(v) if v == int(v) else v
    if dst == 'BOOL':
        return bool(v)
    if dst in INTS and isinstance(v, float):
        if math.isinf(v) or math.isnan(v):
            raise RuntimeProblem('不能把无穷大或 NaN 转换成整数')
        v = math.floor(abs(v) + 0.5) * (1 if v >= 0 else -1)       # TwinCAT rounds half away from zero
    return wrap(v, ('b', dst))


class Ctx:
    """What a unit can see while it is translated."""
    __slots__ = ('unit', 'obj', 'frame', 'own', 'static', 'result', 'done', 'found', 'names')


def OWN(i, f):
    """Storage of the instance."""
    return i.v


def FRAME(i, f):
    """Storage of one call."""
    return f.v


class Code:
    __slots__ = ('run', 'make', 'inputs', 'inout', 'types', 'result', 'temps')


class Sim:
    MAX_STEPS = 2_000_000           # per scan: an endless loop is a finding, not a hang

    def __init__(self, project, coverage=False):
        self.p, self.now, self.steps = project, 0, 0
        project.conditional()
        self.globals, self.static, self.code, self.make_ = {}, {}, {}, {}
        self.how, self.plain = {}, {}              # kind of node -> translating method; (type, member) -> type of a plain variable
        self.lines = {} if coverage else None      # (label, line, id of the statement) -> times executed; 0: translated but never reached
        self.real = {}                             # id(type node), unit -> resolved type
        for (obj, m), u in {**project.ref(), **project.units}.items():
            if not m and (u.kind == 'GVL' or u.header.get('kind') == 'PROGRAM'):
                self.globals[obj] = Inst(obj)
        self.missing = {}                          # (GVL, NAME) -> why its initial value cannot be simulated
        self.statics_ = []                         # what sets the static variables again
        self.reset()

    def reset(self):
        """Back to a cold start; the translated code is kept."""
        _here.machine = self
        self.now = self.steps = 0
        for again in self.statics_:
            again()
        for inst in self.globals.values():
            inst.v.clear()
        for obj, inst in sorted(self.globals.items(), key=lambda x: self.p.top(x[0]).kind != 'GVL'):
            try:
                self.fill(inst, obj)
            except Unsupported as e:               # a program nobody runs must not stop the test of another block
                inst.bad = f'{obj} 的初值不能仿真：{e}'

    # ---- types, with everything the checker does not need: addresses, interfaces, string length, unions
    def type(self, t, unit=None):
        key = id(t), unit.label if unit else ''
        hit = self.real.get(key)
        if hit is None:
            hit = self.real[key] = (t, self.type_(t, unit))
        return hit[1]

    def type_(self, t, unit):
        if t is None:
            return UNKNOWN
        if t[0] == 'string':
            return ('b', 'STRING', int(self.p.const(t[2], unit)))
        if t[0] == 'pointer':
            try:
                inner = self.type(t[2], unit)
            except KeyError:
                inner = UNKNOWN
            return ('ptr' if t[3] == 'POINTER' else 'ref', inner)
        if t[0] == 'array':
            dims = tuple((None, None) if lo == '*' else (int(self.p.const(lo, unit)), int(self.p.const(hi, unit))) for lo, hi in t[2])
            return ('array', dims, self.type(t[3], unit))
        n = t[2].upper().split('.')[-1]
        if n in ('STRING', 'WSTRING'):
            return ('b', 'STRING', 80)
        if n == 'T_MAXSTRING':
            return ('b', 'STRING', 255)
        if n in ('PVOID', 'ITCUNKNOWN'):
            return ('ptr', UNKNOWN)
        u = self.p.top(n)
        if u is not None:
            if u.header.get('kind') == 'ALIAS':
                return self.type(u.header['alias'], u)
            if u.header.get('kind') == 'UNION':
                return ('union', n)
            if u.kind == 'Itf':
                return ('itf', n)
        try:
            return self.p.resolve(t)
        except KeyError:
            return UNKNOWN

    # ---- storage
    def default(self, t):
        return self.maker(t)()

    def maker(self, t):
        m = self.make_.get(t)
        if m is None:
            m = self.make_[t] = self.maker_(t)
        return m

    def maker_(self, t):
        k = t[0]
        if k == 'b':
            v = False if t[1] == 'BOOL' else '' if t[1] == 'STRING' else 0.0 if t[1] in FLOATS else 0
            return lambda: v
        if k == 'enum':
            u = self.p.top(t[1])
            values = list(self.p.enum(t[1]).values())
            d = u.header.get('default')
            v = values[0] if values else 0
            if d is not None:
                v = self.p.enum(t[1]).get(d[2].upper(), v) if d[0] == 'id' else int(self.p.const(d, u))
            return lambda: v
        if k in ('ptr', 'ref', 'itf'):
            return lambda: 0
        if k == 'array':
            lo, hi = t[1][0]
            if lo is None:
                return lambda: Lazy
            rest = ('array', t[1][1:], t[2]) if len(t[1]) > 1 else t[2]
            one, n = self.maker(rest), hi - lo + 1
            if n > 5_000_000:
                raise Unsupported(f'数组太大（{n} 个元素）')
            if rest[0] in ('b', 'enum', 'ptr', 'itf'):
                v = one()
                return lambda: {'lo': lo, 'v': [v] * n, 't': rest}
            return lambda: {'lo': lo, 'v': [one() for _ in range(n)], 't': rest}
        if k == 'std':
            io = {**stsim.STD_FB[t[1]][0], **stsim.STD_FB[t[1]][1]}
            types = {n: ('b', b) for n, b in io.items()}
            values = {n: self.default(b) for n, b in types.items()}

            def std():
                i = Inst(t[1], std=True)
                i.v, i.t = dict(values), types
                i.v['#'] = {}
                return i
            return std
        if k == 'union':
            size = self.bytes(t)
            if not size:
                return lambda: Lazy
            return lambda: self.overlay(t, RawMem(bytearray(size)), 0)
        if k in ('struct', 'fb', 'prog'):
            def inst():
                i = Inst(t[1])
                self.fill(i, t[1])
                return i
            return inst
        return lambda: Lazy

    def fill(self, inst, name, args=None):
        """Initial values of all variables, then FB_init of the block and its base blocks."""
        for make in self.plan(name):
            make(inst)
        for u in reversed(self.p.chain(name)):
            f = self.p.unit(u.obj.upper(), 'FB_INIT')
            if f:
                try:
                    mine = [((None, ':=', a[2]) if isinstance(a, tuple) else a) for a in (args or ())] if u is self.p.top(name) else []
                    n = 2 if any(v['name'].upper() == 'BINITRETAINS' for v in f.vars) else 0
                    self.enter(f, inst, 'FB_INIT', [False] * n + [a for a in mine])
                except Unsupported as e:
                    inst.bad = f'FB_init 不能仿真：{e}'

    def plan(self, name):
        """Functions that set the variables of an instance: base objects first."""
        key = ('plan', name.upper())
        if key in self.code:
            return self.code[key]
        out = []
        self.code[key] = out
        for u in reversed(self.p.chain(name)):
            cx = self.context(u)
            out.append(self.setter([v for v in u.vars if v['scope'] != 'VAR_STAT'], u, cx))
            self.statics(u, cx)
        return out

    def statics(self, u, cx):
        """VAR_STAT: one storage for all calls and instances."""
        vs = [v for v in u.vars if v['scope'] == 'VAR_STAT']
        if vs and u.label not in self.static:
            box, set_ = Inst('#'), self.setter(vs, u, cx)
            self.static[u.label] = box

            def again():
                box.v.clear()
                set_(box)
            self.statics_.append(again)
            again()

    def prepare(self, v, u, cx, fixed, types, steps):
        """Type and initial value of one variable."""
        k = v['name'].upper()
        t = self.type(v['type'], u)
        if v['scope'] == 'VAR_IN_OUT':
            types[k] = ('ref', t)
            fixed[k] = 0
            return
        if v['scope'] == 'VAR_EXTERNAL':
            return
        types[k] = t
        args = v['type'][3] if v['type'][0] == 'name' and len(v['type']) > 3 else None
        init = v['init']
        if init is None and args is None and t[0] in ('b', 'enum', 'ptr', 'ref', 'itf', 'opaque', 'union'):
            fixed[k] = self.default(t)
            return
        fixed[k] = Lazy
        if args is not None and t[0] == 'fb':
            fns = [self.expr(a[2], cx)[0] for a in args]
            steps.append((k, lambda i, f, n=t[1], fns=fns: self.new(n, [fn(i, f) for fn in fns])))
        else:
            steps.append((k, lambda i, f, m=self.maker(t): m()))
        if init is not None:
            steps.append((k, self.initial(init, t, cx, k)))

    def setter(self, vs, u, cx):
        """Function (instance) that gives the variables their initial values."""
        fixed, types, steps = {}, {}, []
        shared = u.kind == 'GVL'
        for v in vs:
            try:
                self.prepare(v, u, cx, fixed, types, steps)
            except Unsupported as e:
                if not shared:
                    raise
                self.missing[(u.obj.upper(), v['name'].upper())] = str(e)
                steps[:] = [x for x in steps if x[0] != v['name'].upper()]
        if not steps:
            def run(i, f=None):
                i.v.update(fixed)
                i.t.update(types)
            return run

        def run(i, f=None):
            box = f if f is not None else i
            box.t.update(types)
            box.v.update(fixed)
            v = box.v
            for k, fn in steps:
                try:
                    v[k] = fn(i, f)
                except Unsupported as e:
                    if not shared:
                        raise
                    self.missing[(u.obj.upper(), k)] = str(e)
        return run

    def new(self, name, args):
        i = Inst(name)
        self.fill(i, name, args)
        return i

    def initial(self, init, t, cx, k):
        """Function that returns the variable's value after its initialiser; the default is already stored."""
        change = self.change(init, t, cx)
        return lambda i, f: change((f if f is not None and k in f.v else i).v[k], i, f)

    def change(self, init, t, cx):
        kind = init[0]
        if kind == 'refinit':
            place, _ = self.place(init[2], cx)
            return lambda old, i, f: Ref(*place(i, f), t[1])
        if kind == 'sinit' and t[0] in ('struct', 'fb', 'std'):
            parts = []
            for n, e in init[2]:
                ft = self.field(t, n)
                if ft is None:
                    raise Unsupported(f'第 {init[1]} 行：初值里的成员 {n}')
                parts.append((n.upper(), self.change(e, ft, cx)))

            def struct_(old, i, f):
                for n, fn in parts:
                    if n not in old.v:
                        raise Unsupported(f'第 {init[1]} 行：初值里的成员 {n}')
                    old.v[n] = fn(old.v[n], i, f)
                return old
            return struct_
        if kind == 'ainit' and t[0] == 'array':
            rest = ('array', t[1][1:], t[2]) if len(t[1]) > 1 else t[2]
            # Several dimensions can be written as one flat list.
            flat = len(t[1]) > 1 and not any(e[0] == 'ainit' or e[0] == 'repeat' and e[3][0] == 'ainit' for e in init[2])
            el = t[2] if flat else rest
            parts = []
            for e in init[2]:
                n = int(self.p.const(e[2], cx.unit)) if e[0] == 'repeat' else 1
                parts.append((n, self.change(e[3] if e[0] == 'repeat' else e, el, cx)))

            def array(old, i, f):
                cells = leaves(old) if flat else [(old['v'], n) for n in range(len(old['v']))]
                at = 0
                for n, fn in parts:
                    for _ in range(n):
                        if at >= len(cells):
                            raise RuntimeProblem('数组初值比数组长')
                        box, j = cells[at]
                        box[j] = fn(box[j], i, f)
                        at += 1
                return old
            return array
        fn, src = self.expr(init, cx)
        return lambda old, i, f: wrap(fn(i, f), t)

    def field(self, t, name):
        """Type of a member, or None."""
        if t[0] == 'gvl' and (t[1], name.upper()) in self.missing:
            raise Unsupported(f'{t[1]}.{name} 的初值不能仿真：{self.missing[(t[1], name.upper())]}')
        if t[0] in ('struct', 'fb', 'prog', 'gvl', 'union'):
            key = 'fields', t[1]
            if key not in self.code:
                self.code[key] = {v['name'].upper(): self.member_type(v, u) for u in reversed(self.p.chain(t[1])) for v in u.vars if v['scope'] != 'VAR_STAT'}
            return self.code[key].get(name.upper())
        if t[0] == 'std':
            io = {**stsim.STD_FB[t[1]][0], **stsim.STD_FB[t[1]][1]}
            return ('b', io[name.upper()]) if name.upper() in io else None
        return None

    def member_type(self, v, u):
        t = self.type(v['type'], u)
        return ('ref', t) if v['scope'] == 'VAR_IN_OUT' else t

    # ---- running
    def scan(self, programs, cycle_ms):
        self.steps = 0
        self.task(cycle_ms)
        for name in programs:
            self.guard(self.call_inst, self.globals[name.upper()])
        self.now += cycle_ms

    def task(self, cycle_ms):
        """_TaskInfo of the one simulated task."""
        info = self.globals.get('TWINCAT_SYSTEMINFOVARLIST')
        if info is not None and '_TASKINFO' in info.v:
            t = info.v['_TASKINFO']['v'][0].v
            t['CYCLETIME'], t['CYCLECOUNT'], t['FIRSTCYCLE'] = round(cycle_ms * 10000), t['CYCLECOUNT'] + 1, t['CYCLECOUNT'] == 0

    def run_fb(self, inst, cycle_ms=None):
        self.steps = 0
        if cycle_ms:
            self.task(cycle_ms)
        self.guard(self.call_inst, inst)

    def guard(self, fn, *a):
        _here.machine = self
        try:
            return fn(*a)
        except RecursionError:
            raise RuntimeProblem('调用嵌套过深，疑似无限递归') from None

    def call_inst(self, inst):
        if inst.std:
            return self.std(inst)
        if inst.bad:
            raise Unsupported(inst.bad)
        for u in self.p.chain(inst.type):       # a derived block without own code does not run its base
            return self.body(u).run(inst, None)

    def body(self, u):
        """The translated unit."""
        got = self.code.get(id(u))
        if got is None or got[0] is not u:
            if u.syntax:
                raise RuntimeProblem(f'{u.label}: 有语法错误，未运行')
            if u.skip:
                raise Unsupported(f'{u.label}: {u.skip}')
            got = self.code[id(u)] = (u, self.translate(u))
        return got[1]

    def context(self, u):
        cx = Ctx()
        cx.unit, cx.obj, cx.result, cx.done, cx.found, cx.names = u, u.obj, None, {}, {}, {}
        cx.frame, cx.static = {}, {}
        cx.own = {}
        if self.p.top(u.obj) is not None:
            for b in reversed(self.p.chain(u.obj)):
                for v in b.vars:
                    t = self.type(v['type'], b)
                    k = v['name'].upper()
                    if v['scope'] == 'VAR_STAT':
                        cx.static[k] = (b.label, t)
                    elif v['scope'] != 'VAR_EXTERNAL':
                        cx.own[k] = ('ref', t) if v['scope'] == 'VAR_IN_OUT' else t
        return cx

    def translate(self, u):
        cx, code = self.context(u), Code()
        framed = u.header.get('kind') == 'FUNCTION' or bool(u.member and (u.vars or u.header.get('returns')))
        code.temps = None
        if framed:
            if u.header.get('kind') == 'FUNCTION':
                cx.own = {}
            local = []
            for v in u.vars:
                k, t = v['name'].upper(), self.type(v['type'], u)
                if v['scope'] == 'VAR_STAT':
                    cx.static[k] = (u.label, t)
                elif v['scope'] == 'VAR_INST':
                    cx.static[k] = (None, t)
                else:
                    local.append(v)
                    cx.frame[k] = ('ref', t) if v['scope'] == 'VAR_IN_OUT' else t
                    cx.static.pop(k, None)
            if u.header.get('returns'):
                cx.result = (u.member.split('.')[0] or u.obj).upper()
                cx.frame[cx.result] = self.type(u.header['returns'], u)
            self.statics(u, cx)
            set_ = self.setter(local, u, cx)
            res, rt = cx.result, cx.frame.get(cx.result)
            made = self.maker(rt) if res else None
            keep = [v for v in u.vars if v['scope'] == 'VAR_INST']
            keep_set = self.setter([dict(v, name=f'{u.member}.{v["name"]}') for v in keep], u, cx) if keep else None
            first = f'{u.member}.{keep[0]["name"]}'.upper() if keep else None

            def make(owner):
                if keep_set and first not in owner.v:
                    keep_set(owner)
                f = Inst('#')
                set_(owner, f)
                if made:
                    f.t[res], f.v[res] = rt, made()
                return f
            code.make = make
        else:
            code.make = None
            temps = [v for v in u.vars if v['scope'] == 'VAR_TEMP']
            if temps:
                code.temps = self.setter(temps, u, cx)
        code.inputs = [v['name'].upper() for v in u.vars if v['scope'] in ('VAR_INPUT', 'VAR_IN_OUT')]
        code.types, code.result = cx.frame, cx.result
        run = self.block(u.code, cx)
        temps = code.temps
        if temps:
            inner = run

            def run(i, f):
                temps(i)
                return inner(i, f)
        code.run = run
        return code

    def enter(self, u, owner, name, values):
        """Call a method with ready values, by position."""
        code = self.body(u)
        f = code.make(owner) if code.make else None
        for k, v in zip(code.inputs, values):
            f.v[k] = wrap(v, code.types[k])
        code.run(owner, f)
        return f.v.get(code.result) if code.result else None

    # ---- statements
    def block(self, body, cx):
        fns = [self.guarded(s, cx) for s in body]
        labels = {s[2]: n for n, s in enumerate(body) if s[0] == 'label'}
        if self.lines is not None and body:
            fns = [self.marked(fn, (cx.unit.label, s[1], id(s))) for fn, s in zip(fns, body)]
        if labels:
            return self.jumping(fns, labels, body[0][1])
        if len(fns) == 1:
            return fns[0]
        if len(fns) == 2:
            a, b = fns

            def two(i, f):
                return a(i, f) or b(i, f)
            return two

        def run(i, f):
            for fn in fns:
                r = fn(i, f)
                if r:
                    return r
        return run

    def marked(self, fn, key):
        lines = self.lines
        lines.setdefault(key, 0)

        def run(i, f):
            lines[key] += 1
            return fn(i, f)
        return run

    def jumping(self, fns, labels, line):
        def run(i, f):
            n = 0
            while n < len(fns):
                r = fns[n](i, f)
                n += 1
                if r:
                    if r.__class__ is str and r in labels:
                        n = labels[r]
                        self.tick(line)
                        continue
                    return r
        return run

    def tick(self, line, n=1):
        self.steps += n
        if self.steps > self.MAX_STEPS:
            raise Endless(f'第 {line} 行：单个周期执行超过 {self.MAX_STEPS} 步，疑似死循环')

    def guarded(self, s, cx):
        """A statement that cannot be translated is reported when it is reached, not before."""
        try:
            return getattr(self, 's_' + s[0])(s, cx)
        except Unsupported as e:
            text = str(e) if str(e).startswith('第') else f'第 {s[1]} 行：{e}'

            def stop(i, f):
                raise Unsupported(text)
            return stop

    def s_label(self, s, cx):
        return lambda i, f: None

    def s_jmp(self, s, cx):
        name = s[2]
        return lambda i, f: name

    def s_return(self, s, cx):
        return lambda i, f: RETURN

    def s_exit(self, s, cx):
        return lambda i, f: EXIT

    def s_continue(self, s, cx):
        return lambda i, f: CONTINUE

    def s_expr(self, s, cx):
        fn = self.expr(s[2], cx)[0]

        def run(i, f):
            fn(i, f)
        return run

    def s_assign(self, s, cx):
        op, line = s[4], s[1]
        if op == 'REF=':
            put = self.bind(s[2][0], cx)
            if s[3][0] == 'lit' and s[3][2] == 0:
                return lambda i, f: put(i, f, 0)
            place, t = self.place(s[3], cx)
            return lambda i, f: put(i, f, Ref(*place(i, f), t))
        val, vt = self.expr(s[3], cx)
        puts = [self.store(x, cx, vt) for x in reversed(s[2])]
        if op == ':=':
            if len(puts) == 1:
                put = puts[0]

                def one(i, f):
                    put(i, f, val(i, f))
                return one

            def many(i, f):
                v = val(i, f)
                for put in puts:
                    put(i, f, v)
            return many
        on = op == 'S='

        def latch(i, f):
            if val(i, f):
                for put in puts:
                    put(i, f, on)
        return latch

    def s_if(self, s, cx):
        arms = [(self.expr(c, cx)[0], self.block(b, cx)) for c, b in s[2]]
        other = self.block(s[3], cx) if s[3] else None
        if len(arms) == 1:
            c, b = arms[0]
            if other is None:
                return lambda i, f: b(i, f) if c(i, f) else None
            return lambda i, f: b(i, f) if c(i, f) else other(i, f)

        def run(i, f):
            for c, b in arms:
                if c(i, f):
                    return b(i, f)
            return other(i, f) if other else None
        return run

    def s_case(self, s, cx):
        sel = self.expr(s[2], cx)[0]
        table, ranges, rows = {}, [], []
        for labels, b in s[3]:
            fn = self.block(b, cx)
            for a, z in labels:
                try:
                    lo = self.const(a, cx)
                    hi = lo if z is None else self.const(z, cx)
                except (Unsupported, KeyError):
                    raise Unsupported(f'第 {a[1]} 行：CASE 标签不是常量') from None
                if lo == hi:
                    table.setdefault(lo, fn)
                else:
                    ranges.append((lo, hi, fn))
        other = self.block(s[4], cx) if s[4] else None

        def run(i, f):
            v = sel(i, f)
            fn = table.get(v)
            if fn is None:
                for lo, hi, g in ranges:
                    if lo <= v <= hi:
                        return g(i, f)
                fn = other
            return fn(i, f) if fn else None
        return run

    def const(self, e, cx):
        if e[0] == 'member' and self.type_name(e[2]):
            v = self.p.enum(self.type_name(e[2])).get(e[3].upper())
            if v is not None:
                return v
        return self.p.const(e, cx.unit)

    def type_name(self, n):
        """Name of the enumeration an expression names, or None."""
        if n[0] in ('id', 'member'):
            name = (n[2] if n[0] == 'id' else n[3]).upper()
            u = self.p.top(name)
            if u is not None and u.header.get('kind') == 'ENUM':
                return name
        return None

    def loop(self, r):
        """(leave the loop?, signal for the block around)"""
        return (True, None) if r == EXIT else (False, None) if r == CONTINUE else (True, r)

    def s_for(self, s, cx):
        line = s[1]
        a, z = self.expr(s[3], cx)[0], self.expr(s[4], cx)[0]
        by = self.expr(s[5], cx)[0] if s[5] else None
        put, get = self.store(s[2], cx, None), self.expr(s[2], cx)[0]
        body, weight = self.block(s[6], cx), len(s[6]) + 1

        def run(i, f):
            n, end = a(i, f), z(i, f)
            step = by(i, f) if by else 1
            if step == 0:
                raise RuntimeProblem(f'第 {line} 行：FOR 的步长为 0')
            put(i, f, n)
            n = get(i, f)
            while n <= end if step > 0 else n >= end:
                self.steps += weight
                if self.steps > self.MAX_STEPS:
                    self.tick(line)
                r = body(i, f)
                if r:
                    if r == EXIT:
                        return None
                    if r != CONTINUE:
                        return r
                put(i, f, get(i, f) + step)
                n = get(i, f)
        return run

    def s_while(self, s, cx, repeat=False):
        line = s[1]
        c = self.expr(s[3] if repeat else s[2], cx)[0]
        b = s[2] if repeat else s[3]
        body, weight = self.block(b, cx), len(b) + 1

        def run(i, f):
            while repeat or c(i, f):
                self.steps += weight
                if self.steps > self.MAX_STEPS:
                    self.tick(line)
                r = body(i, f)
                if r:
                    if r == EXIT:
                        return None
                    if r != CONTINUE:
                        return r
                if repeat and c(i, f):
                    return None
        return run

    def s_repeat(self, s, cx):
        return self.s_while(s, cx, True)

    def s_try(self, s, cx):
        body = self.block(s[2], cx)
        catch = self.block(s[4], cx) if s[4] is not None else None
        final = self.block(s[5], cx) if s[5] else None

        def run(i, f):
            try:
                r = body(i, f)
            except Endless:
                raise
            except RuntimeProblem:
                r = catch(i, f) if catch else None
            return (final(i, f) if final else None) or r
        return run

    # ---- places: functions returning (dictionary or list, key)
    def find(self, name, cx):
        """(function returning the dictionary, key, type) of a plain variable, or None."""
        k = name.upper()
        found = cx.found
        if k in found:
            return found[k]
        hit = found[k] = self.find_(k, cx)
        return hit

    def find_(self, k, cx):
        if k in cx.frame:
            return FRAME, k, cx.frame[k]
        if k in cx.static:
            label, t = cx.static[k]
            if label is None:
                return OWN, f'{cx.unit.member}.{k}'.upper(), t
            if label not in self.static:
                self.plan(label.split('.')[0])
            box = self.static[label].v
            return (lambda i, f: box), k, t
        if k in cx.own:
            return OWN, k, cx.own[k]
        return self.outer(k)

    def outer(self, k):
        m = self.p.memo()._var.get(k)
        if m:
            if (m[0], k) in self.missing:
                raise Unsupported(f'{m[0]}.{k} 的初值不能仿真：{self.missing[(m[0], k)]}')
            box = self.globals[m[0]].v
            return (lambda i, f: box), k, self.type(m[1]['type'], self.p.top(m[0]))
        return None

    def place(self, n, cx):
        """(function, type). A reference is followed: the place is the variable it stands for."""
        fn, t = self.raw(n, cx)
        if t[0] != 'ref':
            return fn, t
        line, what = n[1], n[2] if n[0] == 'id' else n[3] if n[0] == 'member' else '?'

        def follow(i, f):
            box, k = fn(i, f)
            r = box[k]
            if r.__class__ is not Ref:
                raise RuntimeProblem(f"第 {line} 行：引用 '{what}' 还没有指向变量")
            return r.box, r.key
        return follow, t[1]

    def raw(self, n, cx):
        k, line = n[0], n[1]
        if k in ('id', 'global'):
            hit = self.find(n[2], cx) if k == 'id' else self.outer(n[2].upper())
            if hit is None:
                raise Unsupported(f"第 {line} 行：'{n[2]}' 不是可以仿真的变量")
            get, key, t = hit
            return (lambda i, f: (get(i, f), key)), t
        if k == 'deref':
            if n[2][0] == 'id' and n[2][2].upper() in ('THIS', 'SUPER'):
                return (lambda i, f: ({'': i}, '')), ('fb', cx.obj.upper())
            fn, t = self.expr(n[2], cx)

            def deref(i, f):
                r = fn(i, f)
                if r.__class__ is not Ref:
                    raise RuntimeProblem(f'第 {line} 行：解引用了空指针')
                r.get()
                return r.box, r.key
            return deref, t[1] if t[0] == 'ptr' else UNKNOWN
        if k == 'member':
            fn, t = self.expr(n[2], cx)
            key = n[3].upper()
            ft = self.field(t, key)
            if ft is None:
                raise Unsupported(f"第 {line} 行：成员 '{n[3]}'")

            def member(i, f):
                box = fn(i, f)
                if box.__class__ is not Inst:
                    raise Unsupported(f"第 {line} 行：'{n[3]}' 所在的变量不能仿真")
                return box.v, key
            return member, ft
        if k == 'index':
            return self.index(n, cx)
        raise Unsupported(f'第 {line} 行：{k}')

    def index(self, n, cx):
        line = n[1]
        fn, t = self.expr(n[2], cx)
        at = [self.expr(e, cx)[0] for e in n[3]]
        if t[0] == 'ptr':
            first = at[0]

            def step(i, f):
                r = fn(i, f)
                if r.__class__ is not Ref:
                    raise RuntimeProblem(f'第 {line} 行：解引用了空指针')
                if r.box.__class__ not in SEQ:
                    if first(i, f) == 0:
                        return r.box, r.key
                    raise Unsupported(f'第 {line} 行：指针不指向数组')
                k = r.key + first(i, f)
                if not 0 <= k < len(r.box):
                    raise RuntimeProblem(f'第 {line} 行：指针越过了数组边界')
                return r.box, k
            return step, t[1]
        if t[0] != 'array':
            raise Unsupported(f'第 {line} 行：下标用在了不支持的类型上')
        el = t[2]
        for _ in range(len(t[1]) - len(at)):
            el = ('array', t[1][len(at):], t[2])
        if len(at) > len(t[1]):                    # an array of arrays, written with one pair of brackets
            raise Unsupported(f'第 {line} 行：下标个数')
        if len(at) == 1:
            one = at[0]

            def single(i, f):
                arr = fn(i, f)
                k = one(i, f)
                v = arr['v']
                j = k - arr['lo']
                if not 0 <= j < len(v):
                    raise RuntimeProblem(f"第 {line} 行：数组下标 {k} 越界（{arr['lo']}..{arr['lo'] + len(v) - 1}）")
                return v, j
            return single, el

        def many(i, f):
            arr = fn(i, f)
            for x in at:
                k = x(i, f)
                v = arr['v']
                j = k - arr['lo']
                if not 0 <= j < len(v):
                    raise RuntimeProblem(f"第 {line} 行：数组下标 {k} 越界（{arr['lo']}..{arr['lo'] + len(v) - 1}）")
                arr = v[j]
            return v, j
        return many, el

    def bind(self, n, cx):
        """Function that stores an address in a REFERENCE."""
        fn, t = self.raw(n, cx)
        if t[0] != 'ref':
            raise Unsupported(f'第 {n[1]} 行：REF= 的左边不是 REFERENCE')

        def put(i, f, r):
            box, k = fn(i, f)
            box[k] = aim(r, t[1])
        return put

    def store(self, n, cx, vt):
        """Function (instance, frame, value) that assigns."""
        k, line = n[0], n[1]
        if k == 'member':
            hit = self.straight(n, cx)
            if hit:
                fn, key, t = hit
                what, keep = n[3], keeper(t)

                def put_member(i, f, v):
                    box = fn(i, f)
                    if box.__class__ is not Inst:
                        raise Unsupported(f"第 {line} 行：'{what}' 所在的变量不能仿真")
                    box.v[key] = keep(v)
                return put_member
        if k == 'bit' or k == 'member' and self.bit_of(n, cx) is not None:
            bit = n[3] if k == 'bit' else self.bit_of(n, cx)
            get, t = self.expr(n[2], cx)
            put = self.store(n[2], cx, None)
            return lambda i, f, v: put(i, f, get(i, f) | 1 << bit if v else get(i, f) & ~(1 << bit))
        if k == 'index':
            t = self.expr(n[2], cx)[1]
            if t[0] == 'b' and t[1] == 'STRING':
                return self.put_char(n, cx)
            if t[0] == 'array' and len(t[1]) == len(n[3]) == 1 and t[2][0] != 'ref':
                fn, one, keep = self.expr(n[2], cx)[0], self.expr(n[3][0], cx)[0], keeper(t[2])

                def put_cell(i, f, v):
                    arr = fn(i, f)
                    x = one(i, f)
                    cells = arr['v']
                    j = x - arr['lo']
                    if not 0 <= j < len(cells):
                        raise RuntimeProblem(f"第 {line} 行：数组下标 {x} 越界（{arr['lo']}..{arr['lo'] + len(cells) - 1}）")
                    cells[j] = keep(v)
                return put_cell
        if k in ('member', 'id'):
            p = self.property(n, cx, 'set')
            if p:
                return p
        if n[0] == 'id':                               # the common case, without building a pair
            hit = self.find(n[2], cx)
            if hit and hit[2][0] != 'ref':
                get, key, t = hit
                keep = keeper(t)
                if get is OWN:
                    def put_own(i, f, v):
                        i.v[key] = keep(v)
                    return put_own

                def put_var(i, f, v):
                    get(i, f)[key] = keep(v)
                return put_var
        fn, t = self.place(n, cx)
        keep = keeper(t)

        def put(i, f, v):
            box, key = fn(i, f)
            box[key] = keep(v)
        return put

    def put_char(self, n, cx):
        get, t = self.expr(n[2], cx)
        put, at, line = self.store(n[2], cx, None), self.expr(n[3][0], cx)[0], n[1]

        def run(i, f, v):
            s, k = get(i, f), at(i, f)
            if not 0 <= k <= (t[2] if len(t) > 2 else 255):
                raise RuntimeProblem(f'第 {line} 行：字符串下标 {k} 越界')
            if k > len(s):
                return
            put(i, f, s[:k] + (chr(int(v)) + s[k + 1:] if v else ''))
        return run

    def bit_of(self, n, cx):
        """x.cBit with a constant as bit number."""
        if n[2][0] not in ('id', 'member', 'index'):
            return None
        try:
            t = self.expr(n[2], cx)[1]
            if t[0] == 'b' and t[1] in INTS:
                return int(self.p.const(('id', n[1], n[3]), cx.unit))
        except Unsupported:
            pass
        return None

    # ---- properties and methods
    def owner(self, n, cx):
        """(function returning the instance, type name, start unit or None) for a member access or a bare name."""
        if n[0] == 'id':
            return (lambda i, f: i), cx.obj.upper(), None
        if n[2][0] == 'deref' and n[2][2][0] == 'id' and n[2][2][2].upper() == 'SUPER':
            base = self.p.top(cx.obj).header.get('extends')
            return (lambda i, f: i), (base or '').upper(), base
        fn, t = self.expr(n[2], cx)
        return (fn, t[1], None) if t[0] in ('fb', 'itf', 'prog', 'struct') else (None, None, None)

    def property(self, n, cx, which):
        name = (n[2] if n[0] == 'id' else n[3]).upper()
        if n[0] == 'id' and (self.find(name, cx) or not cx.unit.obj):
            return None
        if n[0] == 'member' and (self.type_name(n[2]) or n[2][0] == 'id' and self.p.top(n[2][2]) is not None and self.p.top(n[2][2]).kind == 'GVL' and not self.find(n[2][2], cx)):
            return None
        get, tn, fixed = self.owner(n, cx)
        if not tn or not self.p.member(tn, f'{name}.{which}'):
            if tn and self.p.member(tn, name + '.get') and which == 'set':
                u = self.p.member(tn, name + '.get')
                t = self.type(u.header['returns'], u)
                if t[0] == 'ref':                         # a property that returns a reference can be written through it
                    read = self.property(n, cx, 'get')[2]

                    def through(i, f, v):
                        r = read(i, f)
                        if r.__class__ is not Ref:
                            raise RuntimeProblem(f'第 {n[1]} 行：引用还没有指向变量')
                        r.box[r.key] = wrap(v, t[1])
                    return through
            return None
        line, key = n[1], f'{name}.{which}'
        u0 = self.p.member(tn, key)
        t = self.type(u0.header['returns'], u0)

        def unit(box):
            if box.__class__ is not Inst:
                raise RuntimeProblem(f'第 {line} 行：接口或引用为空') if box == 0 else Unsupported(f'第 {line} 行：对象不能仿真')
            u = u0 if fixed else self.p.member(box.type, key)
            if u is None:
                raise Unsupported(f'第 {line} 行：{box.type} 没有属性 {name}')
            return u
        if which == 'get':
            def read(i, f):
                box = get(i, f)
                code = self.body(unit(box))
                fr = code.make(box)
                code.run(box, fr)
                return fr.v[code.result]
            return (read, t, read)

        def write(i, f, v):
            box = get(i, f)
            code = self.body(unit(box))
            fr = code.make(box)
            fr.v[name] = wrap(v, t)
            code.run(box, fr)
        return write

    # ---- expressions: (function, type)
    def expr(self, n, cx):
        k = n[0]
        if k == 'id' and n[2] in cx.names:
            return cx.names[n[2]]
        got = cx.done.get(id(n))
        if got is None or got[0] is not n:
            how = self.how.get(k)
            if how is None:
                how = self.how[k] = getattr(self, 'e_' + k, self.e_other)
            got = cx.done[id(n)] = (n, how(n, cx))
        return got[1]

    def e_other(self, n, cx):
        raise Unsupported(f'第 {n[1]} 行：{n[0]}')

    def e_lit(self, n, cx):
        v = n[2]
        return (lambda i, f: v), ('b', n[3])

    def read(self, n, cx):
        fn, t = self.place(n, cx)
        line, what = n[1], n[2] if n[0] in ('id', 'global') else n[3] if n[0] == 'member' else ''

        def get(i, f):
            box, k = fn(i, f)
            v = box[k]
            if v is Lazy:
                raise Unsupported(f"第 {line} 行：'{what}' 的类型不能仿真")
            return v
        return get, t

    def e_id(self, n, cx):
        name = n[2].upper()
        hit = self.find(name, cx)
        if hit:
            get, key, t = hit
            if t[0] in ('b', 'enum', 'struct', 'array', 'ptr', 'itf', 'std', 'union') and not (t[0] == 'array' and t[1][0][0] is None):
                if get is OWN:
                    got = (lambda i, f: i.v[key]), t
                elif get is FRAME:
                    got = (lambda i, f: f.v[key]), t
                else:
                    got = (lambda i, f: get(i, f)[key]), t
                cx.names[n[2]] = got                       # the same for every use in this unit
                return got
            return self.read(n, cx)
        if name == 'THIS':
            t = ('fb', cx.obj.upper())
            return (lambda i, f: Ref({'': i}, '', t)), ('ptr', t)
        if name in cx.unit.anon:
            v = cx.unit.anon[name]
            return (lambda i, f: v), ('b', 'INT')
        g = self.named(name)
        if g:
            cx.names[n[2]] = g
            return g
        top = self.p.top(cx.obj)
        if top is not None and name in top.anon:
            v = top.anon[name]
            return (lambda i, f: v), ('b', 'INT')
        p = self.property(n, cx, 'get')
        if p:
            return self.through(p, n)
        raise Unsupported(f"第 {n[1]} 行：'{n[2]}' 不能仿真（库里的名称，或没有声明）")

    def through(self, p, n):
        """The value of a property; a REFERENCE is followed."""
        fn, t = p[0], p[1]
        if t[0] != 'ref':
            return fn, t

        def get(i, f):
            r = fn(i, f)
            if r.__class__ is not Ref:
                raise RuntimeProblem(f'第 {n[1]} 行：引用还没有指向变量')
            return r.get()
        return get, t[1]

    def named(self, name):
        """A global object or enumeration member."""
        if name in self.globals:
            box = self.globals[name]
            return (lambda i, f: box), ('gvl' if self.p.top(name).kind == 'GVL' else 'prog', name)
        e = self.p.memo()._const.get(name)
        if e:
            v = self.p.enum(e)[name]
            return (lambda i, f: v), ('enum', e)
        return None

    def e_global(self, n, cx):
        if self.outer(n[2].upper()):
            return self.read(n, cx)
        g = self.named(n[2].upper())
        if g:
            return g
        raise Unsupported(f"第 {n[1]} 行：'.{n[2]}'")

    def straight(self, n, cx):
        """(function returning the storage, key, type) of a member that is a plain variable and nothing else, or None."""
        of, key = n[2], n[3].upper()
        if of[0] == 'id':
            if self.find(of[2], cx) is None and (of[2].upper() not in self.globals or self.type_name(of)):
                return None
        elif of[0] != 'index' and (of[0] != 'member' or self.type_name(of)):
            return None
        fn, t = self.expr(of, cx)
        if t[0] not in ('struct', 'fb', 'prog', 'gvl', 'std', 'union'):
            return None
        if t[0] == 'gvl' and self.missing:
            self.field(t, key)                             # says why, when the variable has no initial value
        known = t[0], t[1], key
        if known not in self.plain:
            ft = self.field(t, key)
            if ft is not None and (ft[0] == 'ref' or t[0] != 'std' and (self.p.member(t[1], key + '.get') or self.p.member(t[1], key + '.set'))):
                ft = None
            self.plain[known] = ft
        ft = self.plain[known]
        return None if ft is None else (fn, key, ft)

    def e_member(self, n, cx):
        hit = self.straight(n, cx)
        if hit:
            fn, key, t = hit
            line, what = n[1], n[3]

            def value(i, f):
                box = fn(i, f)
                if box.__class__ is not Inst:
                    raise Unsupported(f"第 {line} 行：'{what}' 所在的变量不能仿真")
                v = box.v[key]
                if v is Lazy:
                    raise Unsupported(f"第 {line} 行：'{what}' 的类型不能仿真")
                return v
            return value, t
        e = self.type_name(n[2])
        if e and not (n[2][0] == 'id' and self.find(n[2][2], cx)):
            v = self.p.enum(e).get(n[3].upper())
            if v is None:
                raise Unsupported(f"第 {n[1]} 行：'{n[3]}'")
            return (lambda i, f: v), ('enum', e)
        if n[2][0] == 'id' and not self.find(n[2][2], cx) and self.p.top(n[2][2]) is None and not self.property(n[2], cx, 'get'):
            try:                                           # Library.Name or Project.Name
                return self.expr(('id', n[1], n[3]), cx)
            except Unsupported:
                raise Unsupported(f"第 {n[1]} 行：'{n[2][2]}.{n[3]}' 不能仿真") from None
        bit = self.bit_of(n, cx)
        if bit is not None:
            return self.e_bit((None, n[1], n[2], bit), cx)
        p = self.property(n, cx, 'get')
        if p:
            return self.through(p, n)
        return self.read(n, cx)

    def e_index(self, n, cx):
        fn, t = self.expr(n[2], cx)
        if t[0] == 'b' and t[1] == 'STRING':
            at = self.expr(n[3][0], cx)[0]

            def char(i, f):
                s, k = fn(i, f), at(i, f)
                if k < 0:
                    raise RuntimeProblem(f'第 {n[1]} 行：字符串下标 {k} 越界')
                return ord(s[k]) if k < len(s) else 0
            return char, ('b', 'BYTE')
        if t[0] == 'array' and len(t[1]) == len(n[3]) == 1 and t[2][0] != 'ref':
            one, line = self.expr(n[3][0], cx)[0], n[1]

            def cell(i, f):
                arr = fn(i, f)
                x = one(i, f)
                cells = arr['v']
                j = x - arr['lo']
                if not 0 <= j < len(cells):
                    raise RuntimeProblem(f"第 {line} 行：数组下标 {x} 越界（{arr['lo']}..{arr['lo'] + len(cells) - 1}）")
                v = cells[j]
                if v is Lazy:
                    raise Unsupported(f"第 {line} 行：'' 的类型不能仿真")
                return v
            return cell, t[2]
        return self.read(n, cx)

    def e_deref(self, n, cx):
        if n[2][0] == 'id' and n[2][2].upper() == 'THIS':
            return (lambda i, f: i), ('fb', cx.obj.upper())
        return self.read(n, cx)

    def e_bit(self, n, cx):
        fn, t = self.expr(n[2], cx)
        bit = n[3]
        return (lambda i, f: bool(fn(i, f) >> bit & 1)), BOOL

    def e_assignexpr(self, n, cx):
        val, vt = self.expr(n[3], cx)
        put, get = self.store(n[2], cx, vt), self.expr(n[2], cx)

        def run(i, f):
            put(i, f, val(i, f))
            return get[0](i, f)
        return run, get[1]

    def e_un(self, n, cx):
        fn, t = self.expr(n[3], cx)
        if n[2] == '-':
            if n[3][0] == 'lit':
                v = -n[3][2]
                return (lambda i, f: v), t
            return (lambda i, f: -fn(i, f)), t
        if t == BOOL:
            return (lambda i, f: not fn(i, f)), t
        if t[0] == 'b' and t[1] in INTS:
            return (lambda i, f: wrap(~fn(i, f), t)), t

        def flip(i, f):
            v = fn(i, f)
            return (not v) if isinstance(v, bool) else ~v
        return flip, t

    def e_bin(self, n, cx):
        op, line = n[2], n[1]
        a, ta = self.expr(n[3], cx)
        b, tb = self.expr(n[4], cx)
        if op in COMPARE:
            if n[4][0] == 'lit':
                x = n[4][2]
                return ((lambda i, f: a(i, f) == x) if op == '=' else (lambda i, f: a(i, f) != x) if op == '<>' else (lambda i, f: a(i, f) < x) if op == '<' else
                        (lambda i, f: a(i, f) > x) if op == '>' else (lambda i, f: a(i, f) <= x) if op == '<=' else (lambda i, f: a(i, f) >= x)), BOOL
            if op == '=':
                return (lambda i, f: a(i, f) == b(i, f)), BOOL
            if op == '<>':
                return (lambda i, f: a(i, f) != b(i, f)), BOOL
            if op == '<':
                return (lambda i, f: a(i, f) < b(i, f)), BOOL
            if op == '>':
                return (lambda i, f: a(i, f) > b(i, f)), BOOL
            if op == '<=':
                return (lambda i, f: a(i, f) <= b(i, f)), BOOL
            return (lambda i, f: a(i, f) >= b(i, f)), BOOL
        both = ta == BOOL and tb == BOOL
        if op == 'AND_THEN':
            return (lambda i, f: bool(a(i, f) and b(i, f))), BOOL
        if op == 'OR_ELSE':
            return (lambda i, f: bool(a(i, f) or b(i, f))), BOOL
        known = ta[0] in ('b', 'enum') and tb[0] in ('b', 'enum')
        if op in ('AND', '&', 'OR', 'XOR'):          # both sides are evaluated, as the PLC does
            t = BOOL if both else (ta if ta[1:2] != ('INT_LIT',) else tb) if known else UNKNOWN
            if known and not both and t != BOOL and tb != BOOL and t[1] in INTS and tb[1] in INTS and INTS[tb[1]][0] > INTS[t[1]][0]:
                t = tb
            if op == 'OR':
                return (lambda i, f: a(i, f) | b(i, f)), t
            if op == 'XOR':
                return (lambda i, f: a(i, f) ^ b(i, f)), t
            return (lambda i, f: a(i, f) & b(i, f)), t
        if ta[0] == 'ptr' or tb[0] == 'ptr':
            return self.pointer(op, a, ta, b, tb, line)
        t = stsim.arith(ta, tb) if known else UNKNOWN
        cut = t if t[0] == 'b' and (t[1] in ('TIME',) or t[1] in INTS and INTS[t[1]][0] >= 32) and op in '+-*' else None
        if op == '+':
            run = lambda i, f: a(i, f) + b(i, f)
        elif op == '-':
            run = lambda i, f: a(i, f) - b(i, f)
        elif op == '*':
            run = lambda i, f: a(i, f) * b(i, f)
        elif op == '**':
            return (lambda i, f: float(a(i, f)) ** b(i, f)), ('b', 'LREAL')
        else:
            mod = op == 'MOD'

            def run(i, f):
                x, y = a(i, f), b(i, f)
                if y == 0:
                    raise RuntimeProblem(f'第 {line} 行：除数为 0')
                if mod:
                    return int(math.fmod(x, y)) if abs(x) < 1 << 52 else abs(x) % abs(y) * (1 if x >= 0 else -1)
                if isinstance(x, float) or isinstance(y, float):
                    return x / y
                return abs(x) // abs(y) * (1 if (x >= 0) == (y >= 0) else -1)
            return run, t
        if cut:
            if t[1] in INTS:
                bits, signed = INTS[t[1]]
                lo, hi = (-(1 << bits - 1), (1 << bits - 1) - 1) if signed else (0, (1 << bits) - 1)

                def cut_(i, f):
                    v = run(i, f)
                    return v if lo <= v <= hi else wrap(v, t)
                return cut_, t
            return (lambda i, f: wrap(run(i, f), t)), t
        return run, t

    def pointer(self, op, a, ta, b, tb, line):
        """p + SIZEOF(element): the next element."""
        if op not in '+-' or tb[0] == 'ptr' and (ta[0] == 'ptr') != (op == '-'):
            raise Unsupported(f'第 {line} 行：指针运算')
        t = ta if ta[0] == 'ptr' else tb
        size = self.bytes(t[1])

        def run(i, f):
            x, y = a(i, f), b(i, f)
            if x.__class__ is Ref and y.__class__ is Ref:
                if x.box is y.box and x.box.__class__ in SEQ:
                    return (x.key - y.key) * size
                raise Unsupported(f'第 {line} 行：不同变量的地址相减')
            r, n = (x, y) if x.__class__ is Ref else (y, x)
            if r.__class__ is not Ref:
                raise RuntimeProblem(f'第 {line} 行：空指针参与运算')
            if n == 0:
                return r
            if not size:
                raise Unsupported(f'第 {line} 行：按字节移动指针')
            if n % size or r.box.__class__ not in SEQ:
                mem, at = self.memory_of(r)
                return Ref(View(self, mem, at + (n if op == '+' else -n), r.type), 0, r.type)
            return Ref(r.box, r.key + (n // size if op == '+' else -n // size), r.type)
        return run, t

    def bytes(self, t):
        """Size of a resolved type, or None."""
        try:
            if t[0] == 'b':
                return t[2] + 1 if t[1] == 'STRING' and len(t) > 2 else layout.SIZE.get(t[1])
            if t[0] in ('ptr', 'ref', 'itf'):
                return 8
            if t[0] == 'array':
                n = self.bytes(t[2])
                for lo, hi in t[1]:
                    n *= hi - lo + 1
                return n
            if t[0] in ('struct', 'enum', 'union'):
                return layout.size(self.p, ('name', 0, t[1]))[0]
        except (layout.Unknown, TypeError, Unsupported):
            pass
        return None

    # ---- values as bytes
    def spots(self, t):
        """{MEMBER: (offset, type)} of a structure or union."""
        key = 'spots', t[1]
        if key not in self.code:
            out = {}
            try:
                rows = layout.members(self.p, self.p.top(t[1]))['members']
            except (layout.Unknown, TypeError) as e:
                raise Unsupported(f'{t[1]} 的内存布局：{e}')
            for r in rows:
                ft = self.field(t, r['name'])
                out[r['name'].upper()] = (None if 'bit' in r or ft is None or self.bytes(ft) != r['size'] else r['offset'], ft)
            self.code[key] = out
        return self.code[key]

    def spot(self, t, k):
        at, ft = self.spots(t)[k]
        if at is None:
            raise Unsupported(f'按字节访问 {t[1]}.{k}')
        return at, ft

    def overlay(self, t, mem, at):
        i = Inst(t[1])
        i.v, i.t = Members(self, mem, at, t), {k: ft for k, (_, ft) in self.spots(t).items()}
        return i

    def memory_of(self, r):
        """(memory, offset) behind an address."""
        if r.__class__ is not Ref:
            raise RuntimeProblem('空指针')
        if r.box.__class__ is View:
            return r.box.mem, r.box.at + r.key * r.box.one
        if r.box.__class__ is Members:
            return r.box.mem, r.box.at + self.spot(r.box.type, r.key)[0]
        v, t = r.get(), r.type
        if t[0] == 'array' and v.__class__ is dict:            # only the elements that are used are turned into bytes
            return (v['v'].mem, v['v'].at) if v['v'].__class__ is View else (VarMem(self, v['v'], None, v['t']), 0)
        mem = VarMem(self, r.box, r.key, t)
        return mem, r.key * mem.one if r.box.__class__ is list else 0

    def scalar(self, t):
        """Struct code of a basic type, or None."""
        n = (self.p.top(t[1]).header.get('base') or 'INT').upper() if t[0] == 'enum' else t[1] if t[0] == 'b' else ''
        if n == 'TIME':
            return '<I'
        if n in INTS:
            bits, signed = INTS[n]
            return '<' + {8: 'b', 16: 'h', 32: 'i', 64: 'q'}[bits] if signed else '<' + {8: 'B', 16: 'H', 32: 'I', 64: 'Q'}[bits]
        return {'REAL': '<f', 'LREAL': '<d', 'BOOL': '<?'}.get(n)

    def encode(self, v, t):
        if v is Lazy:
            raise Unsupported('按字节访问不能仿真的变量')
        k = t[0]
        code = self.scalar(t)
        if code:
            return struct.pack(code, v)
        size = self.bytes(t)
        if k == 'b' and t[1] == 'STRING':
            if len(t) > 2 and size == t[2] + 1:
                return v.encode('cp1252', 'replace')[:t[2]].ljust(size, b'\0')
        elif k == 'array' and v.__class__ is dict:
            return b''.join(self.encode(x, v['t']) for x in v['v'])
        elif k == 'union':
            return v.v.mem.read(v.v.at, size)
        elif k == 'struct' and size:
            out = bytearray(size)
            for name in self.spots(t):
                at, ft = self.spot(t, name)
                x = self.encode(v.v[name], ft)
                out[at:at + len(x)] = x
            return bytes(out)
        elif k in ('ptr', 'ref', 'itf') and v == 0:
            return bytes(8)
        raise Unsupported('按字节访问这种类型的变量：' + str(t[1] if k in ('b', 'fb', 'std') else k))

    def live(self, mem, at, t):
        """The value of type t at an offset. Structures and arrays stay connected to the bytes."""
        code = self.scalar(t)
        if code:
            return struct.unpack(code, mem.read(at, self.bytes(t)))[0]
        k = t[0]
        if k == 'b' and t[1] == 'STRING':
            return mem.read(at, self.bytes(t)).split(b'\0', 1)[0].decode('cp1252', 'replace')
        if k == 'array':
            lo, hi = t[1][0]
            rest = ('array', t[1][1:], t[2]) if len(t[1]) > 1 else t[2]
            return {'lo': lo, 'v': View(self, mem, at, rest, hi - lo + 1), 't': rest}
        if k in ('struct', 'union'):
            return self.overlay(t, mem, at)
        if k in ('ptr', 'ref', 'itf') and mem.read(at, 8) == bytes(8):
            return 0
        raise Unsupported('按字节访问这种类型的变量')

    def assign(self, box, key, t, data):
        """Stores bytes in a variable; structures and arrays keep their place, so that addresses stay good."""
        old = box[key]
        if t[0] == 'struct' and old.__class__ is Inst:
            for name in self.spots(t):
                at, ft = self.spot(t, name)
                x = data[at:at + self.bytes(ft)]
                if x != self.encode(old.v[name], ft):
                    self.assign(old.v, name, ft, x)
        elif t[0] == 'array' and old.__class__ is dict:
            one = self.bytes(old['t'])
            for j in range(len(old['v'])):
                self.assign(old['v'], j, old['t'], data[j * one:(j + 1) * one])
        elif t[0] == 'union' and old.__class__ is Inst:
            old.v.mem.write(old.v.at, data)
        else:
            box[key] = self.live(RawMem(bytearray(data)), 0, t)

    # ---- calls
    def e_call(self, n, cx):
        f, args, line = n[2], n[3], n[1]
        if f[0] == 'deref' and f[2][0] == 'id' and f[2][2].upper() == 'SUPER':
            base = self.p.top(self.p.top(cx.obj).header.get('extends') or '')
            if base is None:
                raise Unsupported(f'第 {line} 行：SUPER 的基类不在工程里')

            def super_(i, fr):
                self.body(base).run(i, None)
            return super_, UNKNOWN
        if f[0] in ('id', 'global') or f[0] == 'member' and f[2][0] == 'id' and self.p.top(f[2][2]) is None and not self.find(f[2][2], cx) and not self.property(f[2], cx, 'get'):
            name = (f[2] if f[0] != 'member' else f[3]).upper()
            if f[0] == 'member' or not self.find(name, cx):
                if f[0] == 'id' and name in self.special():
                    return getattr(self, 'x_' + name.strip('_').lower())(n, cx)
                u = self.p.top(name)
                if u is not None and u.header.get('kind') == 'FUNCTION':
                    return self.invoke(lambda i, fr: None, lambda box: u, u, args, cx, line)
                if name in self.globals:
                    box = self.globals[name]
                    return self.call_block(lambda i, fr: box, ('prog', name), args, cx, line)
                m = self.p.member(cx.obj, name)
                if m is not None and f[0] == 'id':
                    return self.method(lambda i, fr: i, cx.obj.upper(), name, None, args, cx, line)
                return self.builtin(name, args, cx, line)
        if f[0] == 'member' and not self.type_name(f[2]):
            get, tn, fixed = self.owner(f, cx) if not (f[2][0] == 'id' and f[2][2].upper() in self.globals and self.p.top(f[2][2]).kind == 'GVL' and not self.find(f[2][2], cx)) else (None, None, None)
            if tn and self.p.member(tn, f[3]) and self.field(('fb', tn), f[3]) is None:
                return self.method(get, tn, f[3].upper(), fixed, args, cx, line)
        fn, t = self.expr(f, cx)
        if t[0] not in ('fb', 'std', 'prog'):
            raise Unsupported(f'第 {line} 行：调用的对象不能仿真')
        return self.call_block(fn, t, args, cx, line)

    def method(self, get, tn, name, fixed, args, cx, line):
        u0 = self.p.member(tn, name)

        def pick(box):
            if box.__class__ is not Inst:
                raise RuntimeProblem(f'第 {line} 行：通过空接口或空引用调用 {name}') if box == 0 else Unsupported(f'第 {line} 行：对象不能仿真')
            if box.bad:
                raise Unsupported(f'第 {line} 行：{box.bad}')
            u = u0 if fixed else self.p.member(box.type, name)
            if u is None:
                raise Unsupported(f'第 {line} 行：{box.type} 没有方法 {name}')
            return u
        return self.invoke(get, pick, u0, args, cx, line)

    def invoke(self, get, pick, u0, args, cx, line):
        """Function or method: a new frame for each call."""
        vs = {v['name'].upper(): v for v in u0.vars}
        order = [k for k, v in vs.items() if v['scope'] in ('VAR_INPUT', 'VAR_IN_OUT')]
        ins, outs = [], []
        for n, (an, op, e) in enumerate(args):
            k = an.upper() if an else order[n] if n < len(order) else None
            if k not in vs:
                raise Unsupported(f'第 {line} 行：参数 {an or n + 1}')
            if e is None:
                continue
            t = self.type(vs[k]['type'], u0)
            if op == '=>':
                outs.append((k, self.store(e, cx, t)))
            elif vs[k]['scope'] == 'VAR_IN_OUT' or t[0] == 'ref':
                place, pt = self.place(e, cx)
                ins.append((k, lambda i, f, place=place, pt=pt: Ref(*place(i, f), pt)))
            else:
                fn = self.expr(e, cx)[0]
                ins.append((k, fn if t[0] == 'itf' else lambda i, f, fn=fn, t=t: wrap(fn(i, f), t)))
        rt = self.type(u0.header.get('returns'), u0)
        simple = not u0.vars and not u0.header.get('returns')

        def run(i, f):
            box = get(i, f)
            code = self.body(pick(box))
            self.steps += 1
            if self.steps > self.MAX_STEPS:
                self.tick(line)
            if code.make is None:
                code.run(box, None)
                return None
            values = [(k, fn(i, f)) for k, fn in ins]
            fr = code.make(box if box is not None else Inst('#'))
            fr.v.update(values)
            code.run(box, fr)
            for k, put in outs:
                put(i, f, fr.v[k])
            return fr.v[code.result] if code.result else None
        if rt[0] == 'ref':
            return self.through((run, rt), (None, line))
        return run, rt

    def call_block(self, get, t, args, cx, line):
        if t[0] == 'std':
            order, inout = list(stsim.STD_FB[t[1]][0]), ()
        else:
            fs = self.p.fields(t[1])
            order = [k for k, v in fs.items() if v['scope'] in ('VAR_INPUT', 'VAR_IN_OUT')]
            inout = {k for k, v in fs.items() if v['scope'] == 'VAR_IN_OUT'}
        ins, outs = [], []
        for n, (an, op, e) in enumerate(args):
            k = an.upper() if an else order[n]
            ft = self.field(t, k)
            if ft is None:
                raise Unsupported(f'第 {line} 行：参数 {an}')
            if e is None:
                continue
            if op == '=>':
                outs.append((k, self.store(e, cx, ft)))
            elif k in inout or ft[0] == 'ref':
                place, pt = self.place(e, cx)
                ins.append((k, lambda i, f, place=place, pt=pt: Ref(*place(i, f), pt)))
            else:
                fn = self.expr(e, cx)[0]
                ins.append((k, lambda i, f, fn=fn, ft=ft: wrap(fn(i, f), ft)))

        def run(i, f):
            box = get(i, f)
            if box.__class__ is not Inst:
                raise Unsupported(f'第 {line} 行：调用的对象不能仿真')
            for k, fn in ins:
                box.v[k] = fn(i, f)
            self.call_inst(box)
            for k, put in outs:
                put(i, f, box.v[k])
        return run, UNKNOWN

    # ---- operators that need the variable or type, not its value
    def special(self):
        return {'ADR', 'SIZEOF', 'XSIZEOF', '__ISVALIDREF', '__NEW', '__DELETE', '__QUERYINTERFACE', '__QUERYPOINTER', 'LOWER_BOUND', 'UPPER_BOUND', '__POUNAME',
                'MEMSET', 'MEMCPY', 'MEMMOVE', 'MEMCMP', 'TIME', 'LTIME', 'TEST_AND_SET', '__CAMREAD'}

    def x_adr(self, n, cx):
        e = n[3][0][2]
        if e[0] == 'lit':
            v = e[2]
            return (lambda i, f: Ref({'': v}, '', ('b', e[3]))), ('ptr', ('b', e[3]))
        place, t = self.place(e, cx)
        return (lambda i, f: Ref(*place(i, f), t)), ('ptr', t)

    def x_sizeof(self, n, cx):
        e = n[3][0][2]
        t = self.type(e[2], cx.unit) if e[0] == 'type' else None
        if t is None and e[0] == 'id' and not self.find(e[2], cx):
            t = self.type(('name', n[1], e[2]), cx.unit)
            if t == UNKNOWN:
                t = None
        v = self.bytes(t or self.place(e, cx)[1])
        if v is None:
            raise Unsupported(f'第 {n[1]} 行：SIZEOF 的大小只有编译器知道')
        return (lambda i, f: v), ('b', 'UDINT')
    x_xsizeof = x_sizeof

    def x_isvalidref(self, n, cx):
        fn, t = self.raw(n[3][0][2], cx)
        if t[0] != 'ref':
            raise Unsupported(f'第 {n[1]} 行：__ISVALIDREF 需要 REFERENCE')

        def run(i, f):
            box, k = fn(i, f)
            return box[k].__class__ is Ref
        return run, BOOL

    def x_new(self, n, cx):
        args = n[3]
        e = args[0][2]
        if e[0] == 'call':                                  # __NEW(FB_X(nStart := 1))
            t, init = self.type(('name', n[1], e[2][2]), cx.unit), [self.expr(a[2], cx)[0] for a in e[3]]
        else:
            t, init = self.type(e[2] if e[0] == 'type' else ('name', n[1], e[2] if e[0] == 'id' else e[3]), cx.unit), []
        if t == UNKNOWN:
            raise Unsupported(f'第 {n[1]} 行：__NEW 的类型')
        count = self.expr(args[1][2], cx)[0] if len(args) > 1 else None

        def run(i, f):
            if count:
                return Ref([self.default(t) for _ in range(count(i, f))], 0, t)
            return Ref({'': self.new(t[1], [fn(i, f) for fn in init]) if t[0] == 'fb' else self.default(t)}, '', t)
        return run, ('ptr', t)

    def x_delete(self, n, cx):
        get, t = self.expr(n[3][0][2], cx)
        put = self.store(n[3][0][2], cx, None)

        def run(i, f):
            r = get(i, f)
            v = r.get() if r.__class__ is Ref else r
            if v.__class__ is Inst and not v.std:
                for u in self.p.chain(v.type):
                    ex = self.p.unit(u.obj.upper(), 'FB_EXIT')
                    if ex:
                        self.enter(ex, v, 'FB_EXIT', [False])
            put(i, f, 0)
        return run, UNKNOWN

    def implements(self, name, itf, seen=()):
        for u in self.p.chain(name):
            for b in u.header.get('implements', ()):
                if b.upper() == itf or b.upper() not in seen and self.implements(b, itf, (*seen, name)):
                    return True
        return name.upper() == itf

    def x_queryinterface(self, n, cx):
        a, b = n[3][0][2], n[3][1][2]
        get = self.expr(a, cx)[0]
        put, t = self.store(b, cx, None), self.place(b, cx)[1]
        if t[0] != 'itf':
            raise Unsupported(f'第 {n[1]} 行：__QUERYINTERFACE')

        def run(i, f):
            v = get(i, f)
            ok = v.__class__ is Inst and self.implements(v.type, t[1])
            put(i, f, v if ok else 0)
            return ok
        return run, BOOL

    def x_camread(self, n, cx):
        """Used by the model of MC_CamTableSelect only: value number k of the array an address stands for, whatever its dimensions."""
        ptr, num = self.expr(n[3][0][2], cx)[0], self.expr(n[3][1][2], cx)[0]
        line = n[1]

        def flat(v):
            return [y for x in v['v'] for y in flat(x)] if v.__class__ is dict else [v]

        def run(i, f):
            r, k = ptr(i, f), num(i, f)
            v = r.get() if r.__class__ is Ref else None
            if v.__class__ is not dict or not (cell := flat(v)) or cell[0].__class__ is not float:
                raise Unsupported('凸轮表要用 ADR(二维 LREAL 数组) 给出，其他写法不能仿真')
            if k >= len(cell):
                raise RuntimeProblem(f'凸轮表越界：第 {k + 1} 个值，数组只有 {len(cell)} 个；检查 NoOfRows 和 NoOfColumns')
            return cell[k]
        return run, ('b', 'LREAL')

    def x_querypointer(self, n, cx):
        get = self.expr(n[3][0][2], cx)[0]
        put = self.store(n[3][1][2], cx, None)

        def run(i, f):
            v = get(i, f)
            ok = v.__class__ is Inst
            put(i, f, Ref({'': v}, '', ('fb', v.type)) if ok else 0)
            return ok
        return run, BOOL

    def x_pouname(self, n, cx):
        name = cx.unit.label
        return (lambda i, f: name), ('b', 'STRING', 80)

    def bound(self, n, cx, upper):
        fn = self.expr(n[3][0][2], cx)[0]
        dim = self.expr(n[3][1][2], cx)[0]

        def run(i, f):
            arr = fn(i, f)
            for _ in range(dim(i, f) - 1):
                arr = arr['v'][0]
            return arr['lo'] + (len(arr['v']) - 1 if upper else 0)
        return run, ('b', 'DINT')

    def x_lower_bound(self, n, cx):
        return self.bound(n, cx, False)

    def x_upper_bound(self, n, cx):
        return self.bound(n, cx, True)

    def x_time(self, n, cx):
        return (lambda i, f: int(self.now)), ('b', 'TIME')

    def x_ltime(self, n, cx):
        return (lambda i, f: self.now), ('b', 'LTIME')

    def x_test_and_set(self, n, cx):
        get, put = self.expr(n[3][0][2], cx)[0], self.store(n[3][0][2], cx, None)

        def run(i, f):
            old = get(i, f)
            put(i, f, True)
            return not old
        return run, BOOL

    def memory(self, n, cx, order):
        """Arguments of MEMSET, MEMCPY, ... by position or name."""
        got = {}
        for k, (an, op, e) in zip(order, n[3]):
            got[an.lower() if an else k] = self.expr(e, cx)[0]
        if set(got) != set(order):
            raise Unsupported(f'第 {n[1]} 行：参数名')
        return [got[k] for k in order]

    def span(self, r, n, line):
        """(list, first index, number of elements) or the whole variable (dict, key, None) that n bytes at r cover."""
        if r.__class__ is not Ref:
            raise RuntimeProblem(f'第 {line} 行：空指针')
        t = r.type
        size = self.bytes(t)
        if size and n == size:
            return r.box, r.key, None
        if size and r.box.__class__ in SEQ and n % size == 0:
            if r.key + n // size > len(r.box):
                raise RuntimeProblem(f'第 {line} 行：访问超出变量的长度（{n} 字节）')
            return r.box, r.key, n // size
        if t[0] == 'array':
            arr = r.get()
            one = self.bytes(arr['t'])
            if one and n % one == 0 and n // one <= len(arr['v']):
                return arr['v'], 0, n // one
        if size and n > size:
            raise RuntimeProblem(f'第 {line} 行：访问超出变量的长度（{n} 字节，变量只有 {size} 字节）')
        raise Unsupported(f'第 {line} 行：按字节访问变量的一部分')

    def x_memset(self, n, cx):
        dst, val, num = self.memory(n, cx, ('destaddr', 'fillbyte', 'n'))
        line = n[1]

        def run(i, f):
            r, v, count = dst(i, f), val(i, f), num(i, f)
            if count == 0:
                return 0
            try:
                box, k, m = self.span(r, count, line)
                for j in ((k,) if m is None else range(k, k + m)):
                    box[j] = self.filled(box[j], v, line)
            except Unsupported:
                mem, at = self.memory_of(r)
                mem.write(at, bytes([v & 255]) * count)
            return count
        return run, ('b', 'UDINT')

    def filled(self, old, v, line):
        """The value with every byte set to v."""
        if old.__class__ is dict:
            t = old['t']
            if t[0] == 'b' and t[1] in INTS:
                x = wrap(int.from_bytes(bytes([v & 255]) * (INTS[t[1]][0] // 8), 'little'), t)
                return {'lo': old['lo'], 'v': [x] * len(old['v']), 't': t}
            return {'lo': old['lo'], 'v': [self.filled(x, v, line) for x in old['v']], 't': t}
        if v == 0:
            if old.__class__ is Inst and not old.std and self.p.top(old.type).header.get('kind') == 'STRUCT':
                new = Inst(old.type)
                new.t = old.t
                new.v = {k: self.filled(x, 0, line) for k, x in old.v.items()}
                return new
            if isinstance(old, (bool, int, float, str)):
                return type(old)()
            if old.__class__ is Ref:
                return 0
        raise Unsupported(f'第 {line} 行：MEMSET 用在这种类型上')

    def x_memcpy(self, n, cx):
        dst, src, num = self.memory(n, cx, ('destaddr', 'srcaddr', 'n'))
        line = n[1]

        def run(i, f):
            a, b, count = dst(i, f), src(i, f), num(i, f)
            if count == 0:
                return 0
            try:
                (ba, ka, ma), (bb, kb, mb) = self.span(a, count, line), self.span(b, count, line)
                va = [ba[ka]] if ma is None else ba[ka:ka + ma]
                vb = [bb[kb]] if mb is None else bb[kb:kb + mb]
                if ma is None and va[0].__class__ is dict and mb is not None:
                    ba, ka, va = va[0]['v'], 0, va[0]['v']
                if mb is None and vb[0].__class__ is dict and ma is not None:
                    vb = vb[0]['v']
                ta, tb = (r.type[2] if r.type[0] == 'array' else r.type for r in (a, b))
                if len(va) != len(vb) or not same(ta, tb):
                    raise Unsupported(f'第 {line} 行：在不同类型之间按字节复制')
                for j, x in enumerate([clone(x) for x in vb]):
                    ba[ka + j if ma is not None or len(va) > 1 or ba.__class__ is list else ka] = x
            except Unsupported:                                # different types: byte by byte
                (ma, at), (mb, bt) = self.memory_of(a), self.memory_of(b)
                ma.write(at, mb.read(bt, count))
            return count
        return run, ('b', 'UDINT')
    x_memmove = x_memcpy

    def x_memcmp(self, n, cx):
        a, b, num = self.memory(n, cx, ('pbuf1', 'pbuf2', 'n'))
        line = n[1]

        def run(i, f):
            r, q, count = a(i, f), b(i, f), num(i, f)
            if r.__class__ is Ref and q.__class__ is Ref:
                (ma, at), (mb, bt) = self.memory_of(r), self.memory_of(q)
                x, y = ma.read(at, count), mb.read(bt, count)
                return (x > y) - (x < y)
            (ba, ka, ma), (bb, kb, mb) = self.span(r, count, line), self.span(q, count, line)
            x, y = (plain(b_[k_]) if m_ is None else [plain(z) for z in b_[k_:k_ + m_]] for b_, k_, m_ in ((ba, ka, ma), (bb, kb, mb)))
            if x == y:
                return 0
            raise Unsupported(f'第 {line} 行：MEMCMP 的大小顺序')
        return run, ('b', 'DINT')

    # ---- functions
    def builtin(self, name, args, cx, line):
        vals = [self.expr(a[2], cx) for a in args]
        fns, ts = [v[0] for v in vals], [v[1] for v in vals]
        m = re.fullmatch(r'(?:(\w+?)_)?TO_(\w+)', name)
        if m and m[2] in stsim.BASIC and len(fns) == 1:
            dst = 'STRING' if m[2] in stsim.STRINGS else m[2]
            t = ts[0]
            src = m[1] or (t[1] if t[0] == 'b' else 'INT' if t[0] == 'enum' else '')
            fn = fns[0]
            if t[0] == 'enum' and dst == 'STRING' and re.search(r"attribute\s+'to_string'", self.p.top(t[1]).decl_text):
                names = {v: k for k, v in reversed([(n, self.p.enum(t[1])[n.upper()]) for n, _ in self.p.top(t[1]).header['members']])}
                return (lambda i, f: names.get(fn(i, f), str(fn(i, f)))), ('b', 'STRING')
            if t[0] not in ('b', 'enum'):
                raise Unsupported(f'第 {line} 行：{name} 的参数类型')
            if src in stsim.STRINGS:
                src = 'STRING'
            if src.endswith('_LIT'):
                src = 'LREAL' if src == 'REAL_LIT' else 'LINT'
            return (lambda i, f: convert(fn(i, f), src, dst)), ('b', dst)
        first = ts[0] if ts else UNKNOWN
        S, INT = ('b', 'STRING'), ('b', 'INT')
        num = first
        for t in ts[1:]:
            num = stsim.arith(num, t) if num[0] == t[0] == 'b' else UNKNOWN
        lreal = ('b', 'REAL') if first == ('b', 'REAL') else ('b', 'LREAL')
        width = INTS[first[1]] if first[0] == 'b' and first[1] in INTS else None

        def rotate(v, n, left):
            if not width:
                raise Unsupported(f'第 {line} 行：{name} 的位宽未知')
            bits = width[0]
            n %= bits
            v &= (1 << bits) - 1
            return wrap((v << n | v >> bits - n) if left else (v >> n | v << bits - n), first)

        def shr(v, n):
            return v >> n if v >= 0 else wrap((v & (1 << (width[0] if width else 64)) - 1) >> n, first)
        table = {
            'ABS': (abs, first), 'MIN': (min, num), 'MAX': (max, num), 'LIMIT': (lambda lo, v, hi: max(lo, min(v, hi)), num),
            'SEL': (lambda g, a, b: b if g else a, ts[1] if len(ts) > 1 else UNKNOWN), 'MUX': (lambda k, *a: a[k], ts[1] if len(ts) > 1 else UNKNOWN),
            'TRUNC': (int, ('b', 'DINT')), 'TRUNC_INT': (lambda v: wrap(int(v), INT), INT), 'MOVE': (lambda v: v, first),
            'LN': (math.log, lreal), 'LOG': (math.log10, lreal), 'EXPT': (lambda a, b: float(a) ** b, lreal),
            'SHL': (lambda v, n: wrap(v << n, first) if width else v << n, first), 'SHR': (shr, first),
            'ROL': (lambda v, n: rotate(v, n, True), first), 'ROR': (lambda v, n: rotate(v, n, False), first),
            'LEN': (len, INT), 'CONCAT': (lambda a, b: (a + b)[:255], S), 'LEFT': (lambda s, n: s[:max(0, n)], S),
            'RIGHT': (lambda s, n: s[-n:] if n > 0 else '', S), 'MID': (lambda s, n, p: s[max(0, p - 1):max(0, p - 1) + max(0, n)], S),
            'FIND': (lambda a, b: a.find(b) + 1, INT), 'DELETE': (lambda s, n, p: s[:max(0, p - 1)] + s[max(0, p - 1) + max(0, n):], S),
            'INSERT': (lambda a, b, p: (a[:p] + b + a[p:])[:255], S), 'REPLACE': (lambda a, b, n, p: (a[:max(0, p - 1)] + b + a[max(0, p - 1) + max(0, n):])[:255], S),
        }
        if name in TRIG:
            table[name] = (getattr(math, name.lower()), lreal)
        if 'TC2_MATH' in self.p.libs:
            table.update({'FLOOR': (lambda v: float(math.floor(v)), lreal), 'CEIL': (lambda v: float(math.ceil(v)), lreal), 'LTRUNC': (lambda v: float(math.trunc(v)), lreal),
                          'FRAC': (lambda v: v - math.trunc(v), lreal), 'LMOD': (math.fmod, lreal), 'ATAN2': (math.atan2, lreal), 'SINH': (math.sinh, lreal),
                          'COSH': (math.cosh, lreal), 'TANH': (math.tanh, lreal), 'F_LTRUNC': (lambda v: float(math.trunc(v)), lreal)})
        if name in WORDS and len(args) >= 2:
            node = args[0][2]
            for a in args[1:]:
                node = ('bin', line, WORDS[name], node, a[2])
            return self.expr(node, cx)
        hit = table.get(name)
        if hit is None or any(a[0] for a in args) and name not in ('LEN', 'ABS'):
            if hit is None:
                raise Unsupported(f'第 {line} 行：函数 {name} 不能仿真')
            fns = self.by_name(name, args, fns, line)
        fn, t = hit
        single = first == t == ('b', 'REAL')

        def run(i, f):
            try:
                v = fn(*[g(i, f) for g in fns])
            except (ValueError, OverflowError, IndexError, ZeroDivisionError) as e:
                raise RuntimeProblem(f'第 {line} 行：{name} 运算错误 {e}')
            return wrap(v, t) if single else v
        return run, t

    NAMES = {'LIMIT': ('MN', 'IN', 'MX'), 'SEL': ('G', 'IN0', 'IN1'), 'SHL': ('IN', 'N'), 'SHR': ('IN', 'N'), 'ROL': ('IN', 'N'), 'ROR': ('IN', 'N'), 'CONCAT': ('STR1', 'STR2'),
             'LEFT': ('STR', 'SIZE'), 'RIGHT': ('STR', 'SIZE'), 'MID': ('STR', 'LEN', 'POS'), 'FIND': ('STR1', 'STR2'), 'DELETE': ('STR', 'LEN', 'POS'),
             'INSERT': ('STR1', 'STR2', 'POS'), 'REPLACE': ('STR1', 'STR2', 'L', 'P')}

    def by_name(self, name, args, fns, line):
        order = self.NAMES.get(name)
        got = {(a[0] or order[n] if order else '').upper(): fn for n, (a, fn) in enumerate(zip(args, fns))}
        if not order or set(got) != set(order):
            raise Unsupported(f'第 {line} 行：{name} 的参数名')
        return [got[k] for k in order]

    def std(self, i):
        v, m, t = i.v, i.v['#'], i.type
        if t[0] == 'L' and t in ('LTON', 'LTOF', 'LTP'):
            t = t[1:]
        if t == 'R_TRIG':
            v['Q'], m['c'] = v['CLK'] and not m.get('c', False), v['CLK']
        elif t == 'F_TRIG':
            v['Q'], m['c'] = not v['CLK'] and m.get('c', False), v['CLK']
        elif t == 'TON':
            if not v['IN']:
                m.pop('s', None); v['Q'], v['ET'] = False, 0
            else:
                m.setdefault('s', self.now)
                v['ET'] = min(self.now - m['s'], v['PT']); v['Q'] = v['ET'] >= v['PT']
        elif t == 'TOF':
            if v['IN']:
                m.pop('s', None); m['on'] = True; v['Q'], v['ET'] = True, 0
            elif m.get('on'):
                m.setdefault('s', self.now)
                v['ET'] = min(self.now - m['s'], v['PT']); v['Q'] = v['ET'] < v['PT']
        elif t == 'TP':
            if v['IN'] and not m.get('c') and 's' not in m:
                m['s'] = self.now
            if 's' in m:
                v['ET'] = min(self.now - m['s'], v['PT']); v['Q'] = v['ET'] < v['PT']
                if not v['Q'] and not v['IN']:
                    del m['s']; v['ET'] = 0
            m['c'] = v['IN']
        elif t == 'CTU':
            if v['RESET']:
                v['CV'] = 0
            elif v['CU'] and not m.get('c') and v['CV'] < 65535:
                v['CV'] += 1
            m['c'] = v['CU']; v['Q'] = v['CV'] >= v['PV']
        elif t == 'CTD':
            if v['LOAD']:
                v['CV'] = v['PV']
            elif v['CD'] and not m.get('c') and v['CV'] > 0:
                v['CV'] -= 1
            m['c'] = v['CD']; v['Q'] = v['CV'] == 0
        elif t == 'CTUD':
            if v['RESET']:
                v['CV'] = 0
            elif v['LOAD']:
                v['CV'] = v['PV']
            else:
                up, down = v['CU'] and not m.get('u'), v['CD'] and not m.get('d')
                if up and not down and v['CV'] < 65535:
                    v['CV'] += 1
                elif down and not up and v['CV'] > 0:
                    v['CV'] -= 1
            m['u'], m['d'] = v['CU'], v['CD']
            v['QU'], v['QD'] = v['CV'] >= v['PV'], v['CV'] == 0
        elif t == 'SR':
            v['Q1'] = v['SET1'] or (not v['RESET'] and v['Q1'])
        elif t == 'RS':
            v['Q1'] = not v['RESET1'] and (v['SET'] or v['Q1'])
        else:
            raise Unsupported(f'功能块 {i.type}')


def leaves(arr):
    """[(list, index)] of all elements of an array of several dimensions, the last one runs fastest."""
    out = []
    for n, x in enumerate(arr['v']):
        if x.__class__ is dict:
            out += leaves(x)
        else:
            out.append((arr['v'], n))
    return out
