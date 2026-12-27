"""Structured Text checker and cycle simulator for the offline PC.

It reads the real .TcPOU/.TcGVL/.TcDUT text, reports the errors a compiler would certainly report,
and runs programs scan by scan with a simulated clock. It is not the TwinCAT compiler and not a
PLC runtime: results carry the evidence label MOCK. A construct it does not know raises Unsupported,
so an unknown never counts as passed.
"""
import math
import re
from lib import pragmas
from pathlib import Path

INTS = {'SINT': (8, 1), 'USINT': (8, 0), 'BYTE': (8, 0), 'INT': (16, 1), 'UINT': (16, 0), 'WORD': (16, 0), 'DINT': (32, 1),
        'UDINT': (32, 0), 'DWORD': (32, 0), 'LINT': (64, 1), 'ULINT': (64, 0), 'LWORD': (64, 0)}
FLOATS = {'REAL', 'LREAL'}
TIMES = {'TIME': 32, 'LTIME': 64, 'TOD': 32, 'TIME_OF_DAY': 32, 'DATE': 32, 'DT': 32, 'DATE_AND_TIME': 32,
         'LTOD': 64, 'LTIME_OF_DAY': 64, 'LDATE': 64, 'LDT': 64, 'LDATE_AND_TIME': 64}
STRINGS = {'STRING', 'WSTRING', 'T_MAXSTRING'}
BASIC = set(INTS) | FLOATS | set(TIMES) | STRINGS | {'BOOL', 'BIT'}
LIBS = {      # library -> exported names this module knows of
    'TC2_STANDARD': {'TON', 'TOF', 'TP', 'R_TRIG', 'F_TRIG', 'CTU', 'CTD', 'CTUD', 'RS', 'SR', 'LTON'},
    'TC2_MC2': {'AXIS_REF', 'MC_POWER', 'MC_RESET', 'MC_HOME', 'MC_STOP', 'MC_HALT', 'MC_MOVEABSOLUTE', 'MC_MOVERELATIVE',
                'MC_MOVEVELOCITY', 'MC_JOG', 'MC_READSTATUS', 'MC_READACTUALPOSITION', 'MC_DIRECTION', 'MC_SETPOSITION',
                'MC_POSITIVE_DIRECTION', 'MC_NEGATIVE_DIRECTION', 'MC_SHORTEST_WAY', 'MC_CURRENT_DIRECTION', 'MC_UNDEFINED_DIRECTION', 'MC_DEFAULTHOMING',
                'MC_DIRECT', 'MC_RESETCALIBRATION', 'MC_FORCECALIBRATION', 'MC_ABORTING', 'MC_BUFFERED', 'MC_BLENDINGLOW', 'MC_BLENDINGPREVIOUS',
                'MC_BLENDINGNEXT', 'MC_BLENDINGHIGH', 'MC_JOGMODE_STANDARD_SLOW', 'MC_JOGMODE_STANDARD_FAST', 'MC_JOGMODE_CONTINOUS', 'MC_JOGMODE_INCHING',
                'MC_JOGMODE_INCHING_MODULO'},
    'TC2_SYSTEM': {'ADSREAD', 'ADSWRITE', 'FB_IECCRITICALSECTION', 'FB_FILEOPEN', 'FB_FILECLOSE', 'FB_FILEWRITE', 'FB_FILEREAD',
                   'FB_FILEPUTS', 'FB_FILEGETS', 'T_AMSNETID', 'T_MAXSTRING', 'FW_GETCURTASKINDEX', 'GETCURTASKINDEX'},
    'TC2_UTILITIES': {'FB_LOCALSYSTEMTIME', 'NT_GETTIME', 'TIMESTRUCT', 'FB_ADSREADWRITEEX'},
    'TC3_EVENTLOGGER': {'FB_TCALARM', 'FB_TCMESSAGE', 'TCEVENTSEVERITY'},
    # names that the library index (functions, blocks, types) does not hold: enum members and constants
    'TC2_MC2_CAMMING': {'MC_TABLETYPE_EQUIDISTANT', 'MC_TABLETYPE_NONEQUIDISTANT', 'MC_TABLETYPE_MOTIONFUNCTION', 'MC_STARTMODE_ABSOLUTE',
                        'MC_STARTMODE_RELATIVE', 'MC_STARTMODE_MASTERABS_SLAVEREL', 'MC_STARTMODE_MASTERREL_SLAVEABS'},
    'TC3_IOTBASE': {'TCIOTMQTTQOS'}, 'TC3_JSONXML': {'SJSONVALUE'},
    'TC2_SERIALCOM': {'SERIALLINEMODE_EL6_22B', 'SERIALLINEMODE_KL6_22B_STANDARD', 'SERIALLINEMODE_KL6_5B_STANDARD', 'SERIALLINEMODE_KL6_3B_ALTERNATIVE',
                      'SERIALLINEMODE_PC_COM_PORT'}}
LIBS['TC2_SYSTEM'] |= {'FOPEN_MODEREAD', 'FOPEN_MODEWRITE', 'FOPEN_MODEAPPEND', 'FOPEN_MODEPLUS', 'FOPEN_MODEBINARY', 'FOPEN_MODETEXT', 'PATH_GENERIC',
                       'PATH_BOOTPRJ', 'PATH_BOOTDATA', 'PATH_BOOTPATH', 'PATH_USERPATH1', 'DEFAULT_ADS_TIMEOUT'}
LIBS['TC2_UTILITIES'] |= {'SPDM_2PASS', 'SPDM_VAR_BOOST'}
# types every TwinCAT project has without a library reference
SYSTEM_TYPES = {'HRESULT': ('b', 'DINT'), 'OTCID': ('b', 'UDINT'), **{k: ('opaque',) for k in ('GUID', 'CLSID', 'IID', 'PVOID', 'AMSNETID', 'AMSADDR', 'ITCUNKNOWN', 'UXINT', 'XINT', 'XWORD', '__UXINT', '__XINT', '__XWORD',
                                                                                                                 'ANY', 'ANY_BIT', 'ANY_DATE', 'ANY_NUM', 'ANY_REAL', 'ANY_INT', 'ANY_STRING', 'EXCEPTIONCODE',
                                                                                                                 'PLCTASKSYSTEMINFO', 'PLCAPPSYSTEMINFO', 'ST_LIBVERSION')}}
SYSTEM_NAMES = {'_APPINFO', '_TASKINFO', 'TWINCAT_SYSTEMINFOVARLIST', 'IBASELIBRARY', 'PI', 'GVL_VERSION', 'GLOBAL_VERSION'}
SOURCES = ('.tcpou', '.tcgvl', '.tcdut', '.tcio', '.tcitf', '.tctto')
FIRST = ('TC2_STANDARD', 'TC2_SYSTEM', 'TC2_MC2', 'TC2_UTILITIES', 'TC3_MODULE')      # preferred when several libraries have a name
_INDEX = None


def lib_index():
    """{LIBRARY: ('proper name', {NAMES})} of the libraries TwinCAT 3.1.4024 installs, plus the names above."""
    global _INDEX
    if _INDEX is None:
        import json
        try:
            raw = json.loads((Path(__file__).resolve().parent.parent / 'data' / 'plc_libs.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            raw = {}
        _INDEX = {k.upper(): (k, {n.upper() for kind in ('pou', 'type', 'itf') for n in v.get(kind, ())}) for k, v in raw.items()}
        for k, names in LIBS.items():
            proper, have = _INDEX.get(k, (k, set()))
            _INDEX[k] = (proper, have | names)
    return _INDEX
STD_FB = {'TON': ({'IN': 'BOOL', 'PT': 'TIME'}, {'Q': 'BOOL', 'ET': 'TIME'}), 'TOF': ({'IN': 'BOOL', 'PT': 'TIME'}, {'Q': 'BOOL', 'ET': 'TIME'}),
          'TP': ({'IN': 'BOOL', 'PT': 'TIME'}, {'Q': 'BOOL', 'ET': 'TIME'}), 'R_TRIG': ({'CLK': 'BOOL'}, {'Q': 'BOOL'}),
          'F_TRIG': ({'CLK': 'BOOL'}, {'Q': 'BOOL'}), 'CTU': ({'CU': 'BOOL', 'RESET': 'BOOL', 'PV': 'WORD'}, {'Q': 'BOOL', 'CV': 'WORD'}),
          'CTD': ({'CD': 'BOOL', 'LOAD': 'BOOL', 'PV': 'WORD'}, {'Q': 'BOOL', 'CV': 'WORD'}),
          'CTUD': ({'CU': 'BOOL', 'CD': 'BOOL', 'RESET': 'BOOL', 'LOAD': 'BOOL', 'PV': 'WORD'}, {'QU': 'BOOL', 'QD': 'BOOL', 'CV': 'WORD'}),
          **{k: ({'IN': 'BOOL', 'PT': 'LTIME'}, {'Q': 'BOOL', 'ET': 'LTIME'}) for k in ('LTON', 'LTOF', 'LTP')},
          'SR': ({'SET1': 'BOOL', 'RESET': 'BOOL'}, {'Q1': 'BOOL'}), 'RS': ({'SET': 'BOOL', 'RESET1': 'BOOL'}, {'Q1': 'BOOL'})}
# These export no constants beyond the names in LIBS; the others have global constants in capitals the index does not list.
PLAIN_LIBS = {'TC2_STANDARD', 'TC2_SYSTEM', 'TC3_MODULE'}
NUMFUN = {'ABS', 'MIN', 'MAX', 'LIMIT', 'TRUNC', 'SQRT', 'SIN', 'COS', 'TAN', 'ASIN', 'ACOS', 'ATAN', 'EXP', 'LN', 'LOG', 'EXPT', 'SEL', 'MUX',
          'SHL', 'SHR', 'ROL', 'ROR', 'LEN', 'LEFT', 'RIGHT', 'MID', 'CONCAT', 'FIND', 'INSERT', 'DELETE', 'REPLACE', 'SIZEOF', 'ADR',
          'MEMCPY', 'MEMSET', 'MEMCMP', 'MEMMOVE', 'MOVE', 'ADD', 'SUB', 'MUL', 'DIV', 'EQ', 'NE', 'LT', 'LE', 'GT', 'GE', 'TRUNC_INT', 'BITADR', 'INDEXOF',
          'XSIZEOF', 'LOWER_BOUND', 'UPPER_BOUND', 'TIME', 'LTIME', 'TEST_AND_SET', '__ISVALIDREF', '__QUERYINTERFACE', '__QUERYPOINTER', '__NEW', '__DELETE',
          '__VARINFO', '__POUNAME', '__POSITION', '__XADD', '__COMPAREANDSWAP', '__GETLTIME', '__SYSTEM'}


class SyntaxProblem(Exception):
    def __init__(self, line, message, code='C0006'):
        super().__init__(message)
        self.line, self.message, self.code = line, message, code


class Unsupported(Exception):
    pass


class RuntimeProblem(Exception):
    pass


# ================================================================== lexer
_TOK = re.compile(r"""(?:(?P<name>[^\W\d]\w*(?![\w\#]))|(?P<nl>\n[ \t\r\n]*)
|(?P<ws>[ \t\r\ufeff\u00a0]+|//[^\n]*|\(\*.*?\*\)|/\*.*?\*/|\{[^}]*\})
|(?P<op>:=|=>|<=|>=|<>|\.\.|\*\*|[-+*/=<>()\[\],;:.^&\#@|?])
|(?P<date>(?:LDATE_AND_TIME|DATE_AND_TIME|LTIME_OF_DAY|TIME_OF_DAY|LDATE|LTOD|DATE|TOD|LDT|LD|DT|D)\#[\d\-:._]+)
|(?P<time>(?:LTIME|TIME|LT|T)\#-?[0-9][0-9a-zA-Z_.]*)
|(?P<typed>(?:SINT|USINT|BYTE|INT|UINT|WORD|DINT|UDINT|DWORD|LINT|ULINT|LWORD|REAL|LREAL|BOOL)\#(?:(?:2|8|16)\#[0-9A-Fa-f_]+|-?\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?|TRUE\b|FALSE\b))
|(?P<based>(?:2|8|16)\#[0-9A-Fa-f_]+)
|(?P<real>\d[\d_]*\.\d+(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+)|(?P<int>\d[\d_]*)
|(?P<tstr>W?STRING\#(?:'(?:\$.|[^'$\n])*'|"(?:\$.|[^"$\n])*"))
|(?P<id>[^\W\d]\w*|`[^`\n]+`)|(?P<str>'(?:\$.|[^'$\n])*'|"(?:\$.|[^"$\n])*")
|(?P<addr>%[A-Za-z]+\*?[\d.]*)|(?P<bad>.))[ \t]*""", re.X | re.S | re.I)
_NESTED = re.compile(r'\(\*|\*\)')


class Tok:
    __slots__ = ('k', 'v', 'line', 'u')              # kind, text, line, text in capitals for names and signs

    def __init__(self, k, v, line, u=''):
        self.k, self.v, self.line, self.u = k, v, line, u


def lex(text):
    """Tokens of a text. Every character belongs to a match; the blanks behind a token are taken with it."""
    out, pos, line = [], 0, 1
    text = text or ''
    add = out.append
    while True:
        for m in _TOK.finditer(text, pos):
            k = m.lastgroup
            v = m[k]
            if k == 'name' or k == 'id':
                add(Tok('id', v, line, v.upper()))
            elif k == 'op':
                add(Tok(k, v, line, v))
            elif k == 'nl':
                line += v.count('\n')
            elif k == 'ws':
                if v[:2] == '(*' and v.count('(*') > 1:          # comments can be nested
                    depth, p = 0, m.start()
                    for n in _NESTED.finditer(text, p):
                        depth += 1 if n[0] == '(*' else -1
                        p = n.end()
                        if not depth:
                            break
                    if depth == 0:
                        line += text.count('\n', m.start(), p)
                        pos = p
                        break                                    # go on behind the outer comment
                line += v.count('\n')
            elif k == 'bad':
                raise SyntaxProblem(line, f"Unexpected character '{v}'", 'C0009')
            else:
                add(Tok(k, v, line))
        else:
            break
    out.append(Tok('end', '', max(1, line)))
    return out


def parse_date(s):
    """(milliseconds, type). A date counts from 1970-01-01, a time of day from midnight."""
    import datetime
    head, body = s.upper().split('#', 1)
    head = {'D': 'DATE', 'LD': 'LDATE', 'DATE_AND_TIME': 'DT', 'LDATE_AND_TIME': 'LDT', 'TIME_OF_DAY': 'TOD', 'LTIME_OF_DAY': 'LTOD'}.get(head, head)
    days = 0
    if 'TOD' not in head:
        y, mo, d, *rest = body.split('-', 3)
        days = (datetime.date(int(y), int(mo), int(d)) - datetime.date(1970, 1, 1)).days
        body = rest[0] if rest else '0:0'
    h, mi, *sec = body.split(':')
    ms = (int(h) * 60 + int(mi)) * 60000 + (float(sec[0]) * 1000 if sec else 0)
    return days * 86400000 + (int(ms) if ms == int(ms) else ms), head


def parse_time(s):
    body = s.split('#', 1)[1].replace('_', '')
    sign = -1 if body.startswith('-') else 1
    total = 0.0
    parts = re.findall(r'([\d.]+)(ms|us|ns|d|h|m|s)', body.lstrip('-'), re.I)
    if not parts:
        raise ValueError(s)
    for n, u in parts:
        total += float(n) * {'d': 86400000, 'h': 3600000, 'm': 60000, 's': 1000, 'ms': 1, 'us': .001, 'ns': .000001}[u.lower()]
    return sign * (int(total) if total == int(total) else total)


# ================================================================== parser (nodes are tuples: kind, line, ...)
PRECEDENCE = {'OR': 1, 'OR_ELSE': 1, 'XOR': 2, 'AND': 3, '&': 3, 'AND_THEN': 3, '=': 4, '<>': 4, '<': 5, '>': 5, '<=': 5, '>=': 5,
              '+': 6, '-': 6, '*': 7, '/': 7, 'MOD': 7, '**': 8}


_FOLLOW = {'.', '[', '^', '#', '('}             # what can continue an operand


class Parser:
    def __init__(self, text):
        self.t = lex(text)
        self.i = 0
        self.anon = []                      # members of enumerations written directly at a variable

    @property
    def cur(self):
        return self.t[self.i]

    def is_(self, *vals):
        return self.t[self.i].u in vals

    def take(self, *vals):
        t = self.t[self.i]
        if t.u in vals:
            self.i += 1
            return t
        return None

    def after(self, word):
        """A combined assignment such as REF= or S= (two tokens: a name and a sign)."""
        t = self.t[self.i]
        if t.k == 'id' and t.u in word and self.t[self.i + 1].v == '=':
            self.i += 2
            return t.u + '='
        return None

    def need(self, val):
        t = self.take(val)
        if not t:
            # A missing token is reported where the previous one ended, as compilers do.
            line = self.t[self.i - 1].line if self.i and val in (';', ')', 'THEN', 'DO', 'OF', ']') else self.cur.line
            raise SyntaxProblem(line, f"'{val}' expected instead of '{self.cur.v or 'end of code'}'", 'C0006')
        return t

    def ident(self):
        t = self.t[self.i]
        if t.k != 'id' or t.u in RESERVED:
            raise SyntaxProblem(t.line, f"Identifier expected instead of '{t.v or 'end of code'}'", 'C0005')
        self.i += 1
        return t.v

    # ---- types
    def type_(self):
        line = self.cur.line
        if self.take('ARRAY'):
            self.need('[')
            dims = []
            while True:
                if self.take('*'):                         # ARRAY[*]: the bounds come with the call
                    dims.append(('*', '*'))
                    if not self.take(','):
                        break
                    continue
                lo = self.expr()
                self.need('..')
                dims.append((lo, self.expr()))
                if not self.take(','):
                    break
            self.need(']')
            self.need('OF')
            return ('array', line, dims, self.type_())
        if self.is_('POINTER', 'REFERENCE'):
            kind = self.cur.u
            self.i += 1
            self.need('TO')
            return ('pointer', line, self.type_(), kind)
        if self.take('('):                                 # eStep : (Idle, Run) := Idle
            self.enum_list(self.anon)
            return ('name', line, self.ident() if self.cur.k == 'id' and self.cur.u in INTS else 'INT')
        name = self.dotted()
        if self.is_('<'):
            raise Unsupported('generic type')
        if name.upper() in STRINGS and self.is_('(', '['):
            close = ')' if self.cur.v == '(' else ']'
            self.i += 1
            n = self.expr()
            self.need(close)
            return ('string', line, n, name.upper())
        if name.upper() in INTS and self.take('('):        # subrange
            self.expr(); self.need('..'); self.expr(); self.need(')')
        if self.take('('):                                 # FB_init arguments
            return ('name', line, name, self.args())
        if self.is_('[') and self.t[self.i + 1].v == '(':  # one argument list for each array element
            self.i += 1
            while self.take('('):
                self.args()
                self.take(',')
            self.need(']')
        return ('name', line, name)

    def enum_list(self, out):
        last = -1
        while not self.is_(')'):
            n = self.ident()
            e = self.expr() if self.take(':=') else None
            try:
                last = const_int(e) if e else last + 1 if isinstance(last, int) else ('bin', self.cur.line, '+', last, ('lit', self.cur.line, 1, 'INT_LIT'))
            except Unsupported:
                last = e                                   # built from constants: Project.enum() works it out
            out.append((n, last))
            if not self.take(','):
                break
        self.need(')')

    def init(self):
        if self.is_('(') and self.t[self.i + 1].v == ')':  # (): every member keeps its default
            self.i += 2
            return ('sinit', self.cur.line, [])
        if self.take('['):
            vals = []
            while not self.is_(']'):
                v = self.init()
                if v[0] == 'call' and v[2][0] == 'id' and len(v[3]) == 1:     # nMax(0): repeated by a constant
                    vals.append(('repeat', v[1], v[2], v[3][0][2]))
                elif self.take('('):                       # repetition 3(0)
                    vals.append(('repeat', v[1], v, self.init()))
                    self.need(')')
                else:
                    vals.append(v)
                if not self.take(','):
                    break
            self.need(']')
            return ('ainit', self.cur.line, vals)
        if self.is_('(') and self.t[self.i + 1].k == 'id' and self.t[self.i + 2].v == ':=':
            line = self.cur.line
            self.i += 1
            pairs = []
            while True:
                n = self.ident()
                self.need(':=')
                pairs.append((n, self.init()))
                if not self.take(','):
                    break
            self.need(')')
            return ('sinit', line, pairs)
        return self.expr()

    def var_list(self, scope, end):
        out = []
        while not self.take(end):
            if self.take(';'):
                continue
            if self.cur.k == 'end':
                raise SyntaxProblem(self.cur.line, f"'{end}' expected instead of 'end of code'")
            line = self.cur.line
            names = [self.ident()]
            while self.take(','):
                names.append(self.ident())
            at = None
            if self.take('AT'):
                at = self.cur.v
                self.i += 1
            self.need(':')
            typ = self.type_()
            init = self.init() if self.take(':=') else None
            if init is None and self.after(('REF',)):
                init = ('refinit', line, self.expr())
            self.need(';')
            out += [{'name': n, 'type': typ, 'init': init, 'scope': scope, 'line': line, 'at': at} for n in names]
        return out

    def declaration(self):
        """(header dict, variables)"""
        h, vs = {'kind': None, 'name': None, 'returns': None, 'extends': None, 'implements': []}, []
        while self.cur.k != 'end':
            v = self.cur.v.upper()
            if v in ('PROGRAM', 'FUNCTION_BLOCK', 'FUNCTION', 'METHOD', 'PROPERTY', 'INTERFACE'):
                self.i += 1
                abstract = False
                while self.is_('PUBLIC', 'PRIVATE', 'PROTECTED', 'INTERNAL', 'FINAL', 'ABSTRACT'):
                    abstract |= self.cur.u == 'ABSTRACT'
                    self.i += 1
                h.update(kind=v, name=self.ident())
                h['abstract'] = abstract
                if self.take(':'):
                    h['returns'] = self.type_()
                self.heritage(h)
                self.take(';')
            elif v in ('PUBLIC', 'PRIVATE', 'PROTECTED', 'INTERNAL', 'FINAL', 'ABSTRACT', ';'):
                self.i += 1
            elif v in ('EXTENDS', 'IMPLEMENTS') and h['kind']:
                self.heritage(h)
            elif v == 'TYPE':
                self.i += 1
                while self.is_('PUBLIC', 'INTERNAL', 'ABSTRACT', 'FINAL') and self.t[self.i + 1].k == 'id':
                    self.i += 1
                h['name'] = self.ident()
                if self.take('EXTENDS'):
                    h['extends'] = self.dotted()
                self.need(':')
                if self.take('STRUCT') or self.is_('UNION'):
                    union = bool(self.take('UNION'))
                    h['kind'] = 'UNION' if union else 'STRUCT'
                    vs = self.var_list('MEMBER', 'END_UNION' if union else 'END_STRUCT')
                    self.take(';')
                elif self.take('('):
                    h.update(kind='ENUM', members=[], base='INT')
                    self.enum_list(h['members'])
                    if self.cur.k == 'id':
                        h['base'] = self.ident().upper()
                    if self.take(':='):
                        h['default'] = self.expr()
                    self.take(';')
                else:
                    h.update(kind='ALIAS', alias=self.type_())
                    if self.take(':='):
                        self.init()
                    self.need(';')
                self.need('END_TYPE')
            elif re.fullmatch(r'VAR(_INPUT|_OUTPUT|_IN_OUT|_GLOBAL|_TEMP|_STAT|_INST|_EXTERNAL|_GENERIC|_CONFIG)?', v):
                self.i += 1
                flags = set()
                while self.is_('CONSTANT', 'RETAIN', 'PERSISTENT'):
                    flags.add(self.cur.u)
                    self.i += 1
                vs += [dict(x, constant='CONSTANT' in flags, **({'keep': 'PERSISTENT' if 'PERSISTENT' in flags else 'RETAIN'} if flags - {'CONSTANT'} else {})) for x in self.var_list(v, 'END_VAR')]
            else:
                raise SyntaxProblem(self.cur.line, f"Unexpected token '{self.cur.v}' found", 'C0009')
        return h, vs

    def heritage(self, h):
        while self.is_('EXTENDS', 'IMPLEMENTS'):
            w = self.cur.u
            self.i += 1
            names = [self.dotted()]
            if self.is_('<'):
                raise Unsupported('generic type')
            while self.take(','):
                names.append(self.dotted())
            if w == 'EXTENDS' and h['kind'] != 'INTERFACE':
                h['extends'] = names[0]
            else:
                h['implements'] += [n.split('.')[-1] for n in names]

    def dotted(self):
        n = self.ident()
        while self.take('.'):
            n += '.' + self.ident()
        return n

    # ---- statements
    def body(self, *stops):
        out = []
        while not self.is_(*stops):
            if self.cur.k == 'end':
                if stops:
                    raise SyntaxProblem(self.cur.line, f"'{stops[-1]}' expected instead of 'end of code'")
                return out
            s = self.statement()
            if s:
                out.append(s)
        return out

    def statement(self):
        t = self.cur
        v = t.u
        if self.take(';'):
            return None
        if t.k == 'id' and self.t[self.i + 1].v == ':' and v not in RESERVED:
            self.i += 2
            return ('label', t.line, v)
        if v == 'JMP':
            self.i += 1
            name = self.ident().upper()
            self.need(';')
            return ('jmp', t.line, name)
        if v == '__TRY':
            self.i += 1
            body, name, catch, final = self.body('__CATCH', '__FINALLY', '__ENDTRY'), None, None, []
            if self.take('__CATCH'):
                if self.take('('):
                    name = None if self.is_(')') else self.expr()
                    self.need(')')
                catch = self.body('__FINALLY', '__ENDTRY')
            if self.take('__FINALLY'):
                final = self.body('__ENDTRY')
            self.need('__ENDTRY'); self.take(';')
            return ('try', t.line, body, name, catch, final)
        if v == 'IF':
            self.i += 1
            arms, other = [], []
            c_ = self.expr(); self.need('THEN')
            arms.append((c_, self.body('ELSIF', 'ELSE', 'END_IF')))
            while self.take('ELSIF'):
                c_ = self.expr(); self.need('THEN')
                arms.append((c_, self.body('ELSIF', 'ELSE', 'END_IF')))
            if self.take('ELSE'):
                other = self.body('END_IF')
            self.need('END_IF'); self.take(';')
            return ('if', t.line, arms, other)
        if v == 'CASE':
            self.i += 1
            sel = self.expr(); self.need('OF')
            arms, other = [], None
            while not self.is_('END_CASE', 'ELSE'):
                labels = []
                while True:
                    a = self.expr()
                    labels.append((a, self.expr() if self.take('..') else None))
                    if not self.take(','):
                        break
                self.need(':')
                arms.append((labels, self.case_body()))
            if self.take('ELSE'):
                other = self.body('END_CASE')
            self.need('END_CASE'); self.take(';')
            return ('case', t.line, sel, arms, other)
        if v == 'FOR':
            self.i += 1
            var = self.postfix(); self.need(':=')
            a = self.expr(); self.need('TO'); b = self.expr()
            by = self.expr() if self.take('BY') else None
            self.need('DO')
            body = self.body('END_FOR')
            self.need('END_FOR'); self.take(';')
            return ('for', t.line, var, a, b, by, body)
        if v == 'WHILE':
            self.i += 1
            c_ = self.expr(); self.need('DO')
            body = self.body('END_WHILE')
            self.need('END_WHILE'); self.take(';')
            return ('while', t.line, c_, body)
        if v == 'REPEAT':
            self.i += 1
            body = self.body('UNTIL')
            self.need('UNTIL')
            c_ = self.expr(); self.take(';')
            self.need('END_REPEAT'); self.take(';')
            return ('repeat', t.line, body, c_)
        if v in ('RETURN', 'EXIT', 'CONTINUE'):
            self.i += 1
            if v == 'RETURN' and self.take('('):           # RETURN(condition)
                c_ = self.expr(); self.need(')'); self.need(';')
                return ('if', t.line, [(c_, [('return', t.line)])], [])
            self.need(';')
            return (v.lower(), t.line)
        left = self.postfix()
        op = ':=' if self.take(':=') else self.after(('S', 'R', 'REF'))
        if op:
            targets = [left]
            right = self.expr()
            while self.take(':=') if op == ':=' else self.after((op[:-1],)):
                targets.append(right)
                right = self.expr()
            self.need(';')
            return ('assign', t.line, targets, right, op)
        self.need(';')
        if left[0] not in ('call', 'member', 'deref'):       # reading a property is a statement, too
            raise SyntaxProblem(t.line, 'Expression is not a statement', 'C0023')
        return ('expr', t.line, left)

    def case_body(self):
        out = []
        while not self.is_('ELSE', 'END_CASE'):
            save = self.i                                   # a label ends the arm
            if self.cur.k in ('int', 'based', 'typed') or self._label():
                self.i = save
                break
            if self.cur.k == 'end':
                raise SyntaxProblem(self.cur.line, "'END_CASE' expected instead of 'end of code'")
            s = self.statement()
            if s:
                out.append(s)
        return out

    def _label(self):
        j = self.i
        if self.t[j].k != 'id' or self.t[j].v.upper() in RESERVED:
            return self.t[j].v == '-'
        while self.t[j].k == 'id' or self.t[j].v in ('.', ',', '..') or self.t[j].k in ('int', 'based'):
            j += 1
        return self.t[j].v == ':'

    # ---- expressions
    def expr(self, level=1):
        a = self.unary()
        while True:
            op = self.t[self.i]
            p = PRECEDENCE.get(op.u, 0)
            if p < level:
                return a
            self.i += 1
            a = ('bin', op.line, op.u, a, self.expr(p + 1))

    def unary(self):
        t = self.t[self.i]
        u = t.u
        if u == 'NOT' or u == '-':
            self.i += 1
            return ('un', t.line, u, self.unary())
        if u == '+':
            self.i += 1
            return self.unary()
        return self.postfix()

    def args(self):
        """After '(' up to and including ')'. [(name or None, ':=' or '=>', expression or None)]"""
        out = []
        while not self.is_(')'):
            if self.cur.k == 'id' and self.t[self.i + 1].v in (':=', '=>'):
                n, op = self.cur.v, self.t[self.i + 1].v
                self.i += 2
                out.append((n, op, None if self.is_(',', ')') else self.expr()))
            elif self.is_('POINTER', 'REFERENCE', 'ARRAY'):    # __NEW(POINTER TO X)
                out.append((None, ':=', ('type', self.cur.line, self.type_())))
            else:
                out.append((None, ':=', self.expr()))
            if not self.take(','):
                break
        self.need(')')
        return out

    def postfix(self):
        t = self.t[self.i]
        self.i += 1
        if t.k == 'id' and t.u not in RESERVED and t.u != 'TRUE' and t.u != 'FALSE':
            node = ('id', t.line, t.v)
        elif t.k == 'int' or t.k == 'based':
            v = t.v.replace('_', '')
            node = ('lit', t.line, int(v.split('#')[1], int(v.split('#')[0])) if '#' in v else int(v), 'INT_LIT')
        elif t.k == 'real':
            node = ('lit', t.line, float(t.v.replace('_', '')), 'REAL_LIT')
        elif t.k == 'time':
            try:
                node = ('lit', t.line, parse_time(t.v), 'LTIME' if t.v.upper().startswith('L') else 'TIME')
            except ValueError:
                raise SyntaxProblem(t.line, f"Invalid time literal '{t.v}'")
        elif t.k == 'typed':
            ty, v = t.v.split('#', 1)
            ty = ty.upper()
            if ty == 'BOOL':
                node = ('lit', t.line, v.upper() in ('TRUE', '1'), 'BOOL')
            else:
                v = v.replace('_', '')
                try:
                    node = ('lit', t.line, float(v) if ty in FLOATS else int(v.split('#')[1], int(v.split('#')[0])) if '#' in v else int(v), ty)
                except ValueError:
                    raise SyntaxProblem(t.line, f"Invalid literal '{t.v}'")
        elif t.k == 'date':
            try:
                node = ('lit', t.line, *parse_date(t.v))
            except (ValueError, IndexError):
                raise SyntaxProblem(t.line, f"Invalid date literal '{t.v}'")
        elif t.k == 'tstr':
            node = ('lit', t.line, unescape(t.v.split('#', 1)[1][1:-1]), 'STRING')
        elif t.k == 'op' and t.v == '.' and self.cur.k == 'id':          # .nCount: the global one, not the local
            node = ('global', t.line, self.ident())
        elif t.k == 'addr':
            node = ('addr', t.line, t.v)
        elif t.k == 'str':
            node = ('lit', t.line, unescape(t.v[1:-1]), 'STRING')
        elif t.k == 'id' and t.v.upper() in ('TRUE', 'FALSE'):
            node = ('lit', t.line, t.v.upper() == 'TRUE', 'BOOL')
        elif t.k == 'id' and (t.v.upper() not in RESERVED or t.v.upper() in ('THIS', 'SUPER')):
            node = ('id', t.line, t.v)
        elif t.k == 'op' and t.v == '(':
            node = self.expr()
            if self.take(':='):                                # an assignment used as a value
                node = ('assignexpr', t.line, node, self.expr())
            self.need(')')
        else:
            raise SyntaxProblem(t.line, f"Expression expected instead of '{t.v or 'end of code'}'", 'C0007')
        while True:
            if self.t[self.i].u not in _FOLLOW:
                return node
            if self.take('.'):
                if self.cur.k == 'int':
                    node = ('bit', self.cur.line, node, int(self.cur.v))
                    self.i += 1
                else:
                    node = ('member', self.cur.line, node, self.ident())
            elif self.take('['):
                idx = [self.expr()]
                while self.take(','):
                    idx.append(self.expr())
                self.need(']')
                node = ('index', t.line, node, idx)
            elif self.take('^'):
                node = ('deref', t.line, node)
            elif self.take('#'):                                  # E_State#Run
                node = ('member', self.cur.line, node, self.ident())
            elif self.is_('(') and node[0] in ('id', 'member', 'index', 'deref', 'global'):
                self.i += 1
                node = ('call', t.line, node, self.args())
            else:
                return node


_ESC = {'N': '\n', 'L': '\n', 'R': '\r', 'T': '\t', 'P': '\f'}


def unescape(s):
    return re.sub(r'\$([0-9A-Fa-f]{2}|.)', lambda m: chr(int(m[1], 16)) if len(m[1]) == 2 else _ESC.get(m[1].upper(), m[1]), s) if '$' in s else s


RESERVED = {'JMP', '__TRY', '__CATCH', '__FINALLY', '__ENDTRY', 'IF', 'THEN', 'ELSIF', 'ELSE', 'END_IF', 'CASE', 'OF', 'END_CASE', 'FOR', 'TO', 'BY', 'DO', 'END_FOR', 'WHILE', 'END_WHILE',
            'REPEAT', 'UNTIL', 'END_REPEAT', 'EXIT', 'CONTINUE', 'RETURN', 'VAR', 'VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT', 'VAR_GLOBAL',
            'VAR_TEMP', 'VAR_STAT', 'VAR_INST', 'END_VAR', 'CONSTANT', 'AT', 'PROGRAM', 'FUNCTION', 'FUNCTION_BLOCK', 'METHOD', 'PROPERTY',
            'TYPE', 'END_TYPE', 'STRUCT', 'END_STRUCT', 'UNION', 'END_UNION', 'TRUE', 'FALSE', 'AND', 'OR', 'XOR', 'NOT', 'MOD', 'AND_THEN',
            'OR_ELSE', 'ARRAY', 'POINTER', 'REFERENCE', 'THIS', 'SUPER'}


def const_int(e):
    if e and e[0] == 'lit' and isinstance(e[2], int):
        return e[2]
    if e and e[0] == 'un' and e[2] == '-':
        return -const_int(e[3])
    raise Unsupported('constant expression')


# ================================================================== project
EPOCH = 0                     # counts every (re)read unit: what a project has looked up is valid for one value
KEEP_UNITS = 12000
_PARSED, _CHECKED = {}, {}    # texts -> parsed unit; texts and surroundings -> findings


class Unit:
    """One object, method, action or accessor: declaration and code with their positions."""

    def __init__(self, file, obj, member, decl, impl, lang, kind):
        self.file, self.obj, self.member, self.kind, self.lang = file, obj, member, kind, lang
        self.decl_text, self.impl_text = decl or '', impl or ''
        self.now = None                                      # texts without the code that conditional pragmas switch off
        self.conditional = pragmas.has(decl) or pragmas.has(impl)
        self.reset()

    def reset(self):
        """Read declaration and code again. The result of the same text is shared between projects and never changed."""
        global EPOCH
        EPOCH += 1
        decl, impl = self.now or (self.decl_text, self.impl_text)
        k = (decl, impl, self.lang, self.kind)
        got = _PARSED.get(k)
        if got is None:
            got = self._parse(decl, impl)
            if len(_PARSED) >= KEEP_UNITS:
                for old in list(_PARSED)[:KEEP_UNITS // 4]:
                    _PARSED.pop(old, None)
            _PARSED[k] = got
        self.header, self.vars, self.code, syntax, self.skip, self.anon = got
        self.syntax = list(syntax)

    def _parse(self, decl, impl):
        header, vars_, code, syntax, skip, anon = {}, [], [], [], None, {}
        try:
            p = Parser(decl)
            header, vars_ = p.declaration()
            anon = {n.upper(): v for n, v in p.anon}
        except SyntaxProblem as e:
            syntax.append(('decl', e))
        except Unsupported as e:
            skip = str(e)
        except RecursionError:
            skip = 'too deeply nested'
        if self.lang not in ('ST', 'NONE', None):
            return header, vars_, code, syntax, 'language ' + self.lang, anon
        try:
            # A transition is one BOOL expression: read it as the condition of an IF, the lines stay the same.
            code = Parser(f'IF {impl}\nTHEN END_IF' if self.kind == 'TRANSITION' else impl).body()
        except SyntaxProblem as e:
            syntax.append(('impl', e))
        except Unsupported as e:
            skip = str(e)
        except RecursionError:
            skip = 'too deeply nested'
        return header, vars_, code, syntax, skip, anon

    @property
    def label(self):
        return self.obj + ('.' + self.member if self.member else '')


class Project:
    def __init__(self):
        self.units = {}            # (OBJ, MEMBER or '') -> Unit
        self.libs = set()
        self.tasks = []            # {'name', 'cycle_ms', 'calls'}
        self.qualified = set()
        self.defines = {}          # compiler defines of the project: NAME -> value

    def conditional(self):
        """Reads the units with conditional pragmas again, with the defines and objects that the project has now."""
        some = [u for u in self.units.values() if u.conditional]
        for part in ('decl', 'impl') if some else ():
            for u in some:
                old = u.now
                try:
                    if part == 'decl':
                        u.now = (pragmas.active(u.decl_text, self.defines), old[1] if old else '')
                    else:
                        u.now = (u.now[0], pragmas.active(u.impl_text, self.defines, lambda *a: self._question(u, *a)))
                    bad = None
                except pragmas.Problem as e:
                    u.now, bad = ('', '') if part == 'decl' else (u.now[0], ''), str(e)
                if u.now != old:
                    u.reset()
                if bad and all(e.message != bad for _, e in u.syntax):
                    u.syntax.append((part, SyntaxProblem(1, bad)))

    def _question(self, u, op, kind, name, value):
        n = name.upper()
        if kind == 'type':
            o = self.top(n)
            return bool(o and o.kind == 'DUT')
        if kind == 'pou':
            obj, _, m = n.partition('.')
            o = self.unit(obj, m)
            if op == 'DEFINED':
                return bool(o and o.kind not in ('DUT', 'GVL'))
            return bool(o and re.search(rf"(?i)\{{\s*attribute\s+'{re.escape(value)}'", o.decl_text))
        if kind != 'variable':
            raise pragmas.Problem(f'conditional pragma: "{kind}:" is not supported')
        got = next(((x, v) for x in [u, *(self.chain(u.obj) if u.member else self.chain(u.obj)[1:])] for v in x.vars if v['name'].upper() == n.split('.')[0]), None)
        if got is None:
            obj, _, m = n.rpartition('.')
            got = next(((g, v) for (o, k), g in self.units.items() if g.kind == 'GVL' and not k and (o == obj if obj else o not in self.qualified) for v in g.vars if v['name'].upper() == m), None)
        elif '.' in n:
            got = None
        if got is None or op == 'DEFINED':
            return got is not None
        if op == 'HASATTRIBUTE':
            return bool(re.search(rf"(?i)\{{\s*attribute\s+'{re.escape(value)}'[^}}]*\}}\s*(?:\{{[^}}]*\}}\s*)*{re.escape(got[1]['name'])}\b", got[0].decl_text))
        return re.sub(r'\s', '', tname(got[1]['type'])).upper() == re.sub(r'\s', '', value).upper()

    def ref(self):
        """Declarations of referenced libraries that this module knows in full. They are looked up, never listed as objects of the project."""
        return mc2.known('TC2_MC2' in self.libs or mc2.CAM in self.libs, mc2.CAM in self.libs)

    @classmethod
    def from_folder(cls, folder):
        from lib import plcproj
        pps = sorted(Path(folder).rglob('*.plcproj'))
        if len(pps) != 1:
            raise Unsupported(f'{len(pps)} PLC projects')
        text = pps[0].read_text(encoding='utf-8-sig')
        info = plcproj.info(text)
        files = [pps[0].parent / x['include'].replace('\\', '/') for x in info['compiles']]
        return cls.from_files(files, [l['name'] for l in info['libraries']], info['defines'])

    @classmethod
    def from_files(cls, files, libs=(), defines=None):
        p = cls()
        p.defines = dict(defines or {})
        p.libs = {x.split(',')[0].strip().upper() for x in libs}
        for f in files:
            if f.is_file() and f.suffix.lower() in SOURCES:       # pages, text lists and tasks hold no ST objects
                p.add(f.read_text(encoding='utf-8-sig'), f)
        return p

    def add(self, xml, file):
        from lib import tcobj
        o = tcobj.parse(xml)
        if o['tag'] == 'Task':
            us = o['task']['cycle_us']
            self.tasks.append({'name': o['name'], 'cycle_ms': int(us) / 1000 if us.isdigit() else 10, 'calls': o['task']['calls']})
            return
        name = o['name']
        if re.search(r"attribute\s+'qualified_only'", o['declaration']):
            self.qualified.add(name.upper())
        im = o.get('implementation') or {}
        self.units[(name.upper(), '')] = Unit(file, name, '', o['declaration'], im.get('text'), im.get('lang'), o['tag'])
        for ch in o['children']:
            im = ch.get('implementation') or {}
            if ch['kind'] == 'PROPERTY':
                for acc in ('get', 'set'):
                    if acc in ch:
                        a = ch[acc].get('implementation') or {}
                        u = Unit(file, name, f'{ch["name"]}.{acc}', ch[acc]['declaration'], a.get('text'), a.get('lang'), 'PROPERTY')
                        try:
                            u.header = Parser(ch['declaration']).declaration()[0]
                        except (SyntaxProblem, Unsupported):
                            pass
                        self.units[(name.upper(), f'{ch["name"]}.{acc}'.upper())] = u
                continue
            self.units[(name.upper(), ch['name'].upper())] = Unit(file, name, ch['name'], ch['declaration'], im.get('text'), im.get('lang'), ch['kind'])

    def set_text(self, parts, part, text):
        """parts: tree path below the PLC project, e.g. ['POUs', 'FB_X', 'M_Reset']."""
        for n in range(len(parts)):
            u = self.units.get((parts[n].upper(), '.'.join(parts[n + 1:]).upper()))
            if u:
                if part == 'decl':
                    u.decl_text = text
                else:
                    u.impl_text = text
                u.now, u.conditional = None, pragmas.has(u.decl_text) or pragmas.has(u.impl_text)
                u.reset()
                return True
        return False

    # ---- lookups
    def memo(self):
        """Tables that stay valid until a unit is read again or added."""
        ref = self.ref()                       # first: reading it counts as reading units
        k = (EPOCH, len(self.units), len(self.libs))
        if getattr(self, '_key', None) != k:
            self._key, self._fields, self._chain, self._member, self._lib, self._enum = k, {}, {}, {}, {}, {}
            self._var, self._const = {}, {}
            for (obj, m), g in self.units.items():
                if m or obj in self.qualified:
                    continue
                if g.kind == 'GVL':
                    for v in g.vars:
                        self._var.setdefault(v['name'].upper(), (obj, v))
                elif g.header.get('kind') == 'ENUM':
                    for n, _ in g.header['members']:
                        self._const.setdefault(n.upper(), obj)
            for (obj, m), g in ref.items():
                if g.kind == 'GVL':
                    for v in g.vars:
                        self._var.setdefault(v['name'].upper(), (obj, v))
                if not m and g.header.get('kind') == 'ENUM' and (obj, '') not in self.units:
                    for n, _ in g.header['members']:
                        self._const.setdefault(n.upper(), obj)
        return self

    def top(self, name):
        return self.unit(name.upper().split('.')[-1], '')

    def unit(self, obj, member):
        """Unit of the project, else of a library known in full."""
        u = self.units.get((obj, member))
        return u if u is not None or (obj, '') in self.units else self.ref().get((obj, member))

    def chain(self, name):
        """The object and its base objects."""
        c = self.memo()._chain
        n = name.upper()
        if n not in c:
            out, seen = [], set()
            u = self.top(n)
            while u and u.obj.upper() not in seen:
                seen.add(u.obj.upper())
                out.append(u)
                u = self.top(u.header.get('extends') or '')
            c[n] = out
        return c[n]

    def fields(self, name):
        c = self.memo()._fields
        n = name.upper()
        if n not in c:
            c[n] = {v['name'].upper(): v for u in reversed(self.chain(n)) for v in u.vars}
        return c[n]

    def member(self, name, m):
        c = self.memo()._member
        k = (name.upper(), m.upper())
        if k not in c:
            c[k] = next((hit for u in self.chain(name) if (hit := self.unit(u.obj.upper(), k[1]))), None)
            u = self.top(name)
            if c[k] is None and u is not None and u.kind == 'Itf':          # an interface can extend several
                c[k] = next((hit for b in u.header.get('implements', ()) if self.top(b) is not None and self.top(b) is not u and (hit := self.member(b, m))), None)
        return c[k]

    def unknown_base(self, name):
        """True when the object inherits from something outside the project (its members are not known here)."""
        ch = self.chain(name)
        e = ch[-1].header.get('extends') if ch else None
        return bool(e and not self.top(e)) or bool(ch and ch[0].skip and 'generic' in ch[0].skip) or \
            any(not self.top(b) for u in ch if u.kind == 'Itf' for b in u.header.get('implements', ()))

    def enum(self, name):
        """{NAME: value} of an enumeration, with values built from constants worked out."""
        c = self.memo()._enum
        n = name.upper()
        if n not in c:
            c[n] = {}
            u, last = self.top(n), -1
            try:
                for k, v in u.header.get('members', ()) if u else ():
                    last = v if isinstance(v, int) else int(self.const(v, u))
                    c[n][k.upper()] = last
            except Unsupported:
                del c[n]
                raise
        return c[n]

    def const(self, e, unit=None, depth=0):
        """Value of a constant expression: numbers, constants, enumeration members."""
        if depth > 40:
            raise Unsupported('constant expression')
        k = e[0]
        if k == 'lit':
            return e[2]
        if k == 'un':
            v = self.const(e[3], unit, depth + 1)
            return -v if e[2] == '-' else (not v if isinstance(v, bool) else ~v)
        if k == 'bin':
            a, b = self.const(e[3], unit, depth + 1), self.const(e[4], unit, depth + 1)
            op = e[2]
            if op in ('/', 'MOD') and not b:
                raise Unsupported('constant expression')
            if op == '/':
                return a / b if isinstance(a, float) or isinstance(b, float) else int(a / b)
            fn = {'+': lambda: a + b, '-': lambda: a - b, '*': lambda: a * b, 'MOD': lambda: int(math.fmod(a, b))}.get(op)
            if fn:
                return fn()
        n = e[2] if k in ('id', 'global') else None
        if n:
            n = n.upper()
            if unit is not None:
                v = next((v for v in unit.vars if v['name'].upper() == n), None) or self.fields(unit.obj).get(n)
                if v:
                    if v['init'] is None or not v.get('constant'):
                        raise Unsupported('constant expression')
                    return self.const(v['init'], unit, depth + 1)
                if n in unit.anon and isinstance(unit.anon[n], int):
                    return unit.anon[n]
            m = self.memo()
            if n in m._var and m._var[n][1]['init'] is not None and m._var[n][1].get('constant'):
                return self.const(m._var[n][1]['init'], self.top(m._var[n][0]), depth + 1)
            if n in m._const:
                return self.enum(m._const[n])[n]
        if k == 'member' and e[2][0] in ('id', 'member'):
            u = self.top(e[2][-1] if e[2][0] == 'id' else e[2][3])
            f = e[3].upper()
            if u and u.header.get('kind') == 'ENUM' and f in self.enum(u.obj):
                return self.enum(u.obj)[f]
            v = self.fields(u.obj).get(f) if u else None
            if v and v['init'] is not None and v.get('constant'):
                return self.const(v['init'], u, depth + 1)
        raise Unsupported('constant expression')

    def lib_of(self, name):
        n = name.upper().split('.')[-1]
        c = self.memo()._lib
        if n not in c:
            idx = lib_index()
            have = [k for k in self.libs if k in idx and n in idx[k][1]]
            hits = have or [k for k, (_, names) in idx.items() if n in names]
            c[n] = have[0] if have else next((k for k in FIRST if k in hits), hits[0] if hits else None)
        return c[n]

    def unknown_libs(self):
        """Referenced libraries whose contents are not in the index: any name may come from them."""
        idx = lib_index()
        return {x for x in self.libs if x not in idx and not x.startswith(('SYSTEM_VISU', 'VISU'))}

    # ---- types: ('b', NAME) ('enum', NAME) ('struct', NAME) ('fb', NAME) ('std', NAME) ('array', dims, T) ('opaque',)
    def resolve(self, t):
        if t is None:
            return None
        if t[0] == 'string':
            return ('b', 'STRING')
        if t[0] == 'pointer':
            return ('opaque',)
        if t[0] == 'array':
            return ('array', t[2], self.resolve(t[3]))
        n = t[2].upper().split('.')[-1]
        if n in BASIC:
            return ('b', 'BOOL' if n == 'BIT' else 'STRING' if n in STRINGS else n)
        u = self.top(n)
        if not u and n in SYSTEM_TYPES:
            return SYSTEM_TYPES[n]
        if u:
            k = u.header.get('kind')
            if k == 'ALIAS':
                return self.resolve(u.header['alias'])
            if u.kind == 'Itf':
                return ('opaque',)
            return {'ENUM': ('enum', n), 'STRUCT': ('struct', n), 'UNION': ('opaque',), 'FUNCTION_BLOCK': ('fb', n)}.get(k, ('opaque',))
        lib = self.lib_of(n)
        if lib and lib in self.libs:
            return ('std', n) if n in STD_FB else ('opaque',)
        if self.unknown_libs() or t[2].upper().startswith(('TCT', 'TC_', '__SYSTEM.')) or t[2].upper().startswith('VISU') and any('VISU' in x for x in self.libs):
            return ('opaque',)
        raise KeyError(t[2])

    def compile(self):
        self.conditional()
        out = []
        for u in self.units.values():
            for part, e in u.syntax:
                out.append({'file': u.file, 'object': u.label, 'part': part, 'line': e.line, 'code': e.code, 'message': e.message})
        # An object depends on its own text and on the declarations of the others, not on their code.
        around = hash((tuple((k, u.now[0] if u.now else u.decl_text) for k, u in self.units.items()), frozenset(self.libs)))
        for k, u in self.units.items():
            if u.syntax or u.skip:
                continue
            key = (around, k, u.now[1] if u.now else u.impl_text)
            got = _CHECKED.get(key)
            if got is None:
                got = Checker(self, u).run()
                if len(_CHECKED) >= KEEP_UNITS:
                    for old in list(_CHECKED)[:KEEP_UNITS // 4]:
                        _CHECKED.pop(old, None)
                _CHECKED[key] = got
            out += [dict(d, file=u.file) for d in got]
        return out

    def unchecked(self):
        return [{'object': u.label, 'reason': u.skip} for u in self.units.values() if u.skip]


# ================================================================== checker
def tname(t):
    if t is None:
        return '?'
    return {'array': 'ARRAY', 'opaque': '?'}.get(t[0]) or t[1]


def _num(t):
    return t and t[0] == 'b' and (t[1] in INTS or t[1] in FLOATS or t[1] in ('INT_LIT', 'REAL_LIT'))


def _same_array(a, b):
    """True unless the arrays differ for certain."""
    if a[0] != 'array' or b[0] != 'array':
        return 'opaque' in (a[0], b[0]) or a == b
    if len(a[1]) != len(b[1]) or not _same_array(a[2], b[2]):
        return False
    try:
        return all('*' in (x[0], y[0]) or const_int(x[1]) - const_int(x[0]) == const_int(y[1]) - const_int(y[0]) for x, y in zip(a[1], b[1]))
    except Unsupported:
        return True


def convertible(src, dst, value=None):
    """False only when TwinCAT certainly rejects src -> dst."""
    if src is None or dst is None or 'opaque' in (src[0], dst[0]) or src == dst:
        return True
    if src[0] == dst[0] == 'array':
        return _same_array(src, dst)
    if src[0] == 'enum' and dst[0] == 'b':
        return dst[1] in INTS or dst[1] in FLOATS
    if src[0] == dst[0] == 'enum':
        return True                # a warning, an error only with attribute 'strict'
    if dst[0] == 'enum':
        return src[0] == 'b' and (src[1] in INTS or src[1] == 'INT_LIT')
    if src[0] != 'b' or dst[0] != 'b':
        return False
    s, d = src[1], dst[1]
    if s == 'INT_LIT':
        if d in FLOATS:
            return True
        if d == 'BOOL':
            return value in (0, 1)
        if d in INTS:
            bits, signed = INTS[d]
            if value is not None and value < 0 and not signed:
                return value >= -(1 << bits - 1)          # taken over bit by bit, with a warning
            return value is None or (-(1 << bits - 1) if signed else 0) <= value < (1 << (bits - 1 if signed else bits)) or \
                (d in ('BYTE', 'WORD', 'DWORD', 'LWORD') and value >= 0 and value < 1 << bits)
        return False
    if s == 'REAL_LIT':
        return d in FLOATS
    if s in INTS and d in INTS:
        return INTS[s][0] <= INTS[d][0]
    if s in INTS and d in FLOATS:
        return True
    if s in FLOATS and d in FLOATS:
        return True                # narrowing LREAL -> REAL is a warning, reported by plc_check
    if s in TIMES and d in TIMES:
        return TIMES[s] <= TIMES[d]
    return False


class Checker:
    def __init__(self, project, unit):
        self.p, self.u, self.out = project, unit, []
        self.scope = {}

    def err(self, part, line, code, message):
        self.out.append({'file': self.u.file, 'object': self.u.label, 'part': part, 'line': line, 'code': code, 'message': message})

    def rtype(self, t, part='decl'):
        try:
            return self.p.resolve(t)
        except KeyError as e:
            self.err(part, t[1] if t[0] != 'array' else t[3][1], 'C0077', f"Unknown type: '{e.args[0]}'")
            return ('opaque',)

    def add_vars(self, vs, report):
        for v in vs:
            k = v['name'].upper()
            if report and k in self.own:
                self.err('decl', v['line'], 'C0050', f"Duplicate definition of '{v['name']}'")
            if report:
                self.own.add(k)
                t = self.rtype(v['type'])
            else:
                try:
                    t = self.p.resolve(v['type'])
                except KeyError:
                    t = ('opaque',)
            self.scope[k] = (t, v)

    def run(self):
        u = self.u
        self.own = set()
        if u.member:
            for k, v in self.p.fields(u.obj).items():
                self.add_vars([v], False)
        else:
            for b in self.p.chain(u.obj)[1:]:
                self.add_vars(b.vars, False)
        self.add_vars(u.vars, True)
        h = u.header
        if h.get('returns'):
            self.scope[(u.member.split('.')[0] or u.obj).upper()] = (self.rtype(h['returns']), {'name': u.obj, 'scope': 'VAR_OUTPUT'})
        if h.get('extends') and not self.p.top(h['extends']) and not self.p.lib_of(h['extends']) and not self.p.unknown_libs():
            self.err('decl', 1, 'C0077', f"Unknown type: '{h['extends']}'")
        if h.get('kind') == 'FUNCTION_BLOCK' and not u.member and not h.get('abstract') and not self.p.unknown_base(u.obj):
            self.interfaces()
        elif h.get('kind') == 'METHOD' and u.member and (base := self.p.top(self.p.top(u.obj).header.get('extends') or '')) is not None:
            old = self.p.member(base.obj, u.member)
            if old is not None and self.signature(old) != self.signature(u) and None not in (self.signature(old), self.signature(u)):
                self.err('decl', 1, 'C0094', f"Interface of overridden method '{u.member}' of interface '{old.obj}' doesn't match declaration")
        for v in u.vars:
            if v['init'] is not None and v['init'][0] not in ('ainit', 'sinit', 'refinit'):
                self.part = 'decl'
                self.assign(self.scope[v['name'].upper()][0], v['init'], v['line'])
        self.part = 'impl'
        self.block(u.code)
        seen, uniq = set(), []
        for d in self.out:                  # one message per cause and line
            k = (d['part'], d['line'], d['code'], d['message'])
            if k not in seen:
                seen.add(k)
                uniq.append(d)
        return uniq

    def signature(self, m):
        """Kinds and types of the parameters and the return type, or None when a type is not known here."""
        try:
            out = [('', self.p.resolve(m.header['returns']) if m.header.get('returns') else None)]
            return out + [(v['scope'], self.p.resolve(v['type'])) for v in m.vars if v['scope'] in ('VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT')]
        except (KeyError, Unsupported, SyntaxProblem):
            return None

    def interfaces(self):
        """Every member of every interface must be there, with the same parameters."""
        todo, seen = [b for x in self.p.chain(self.u.obj) for b in x.header.get('implements', ())], set()
        while todo:
            t = self.p.top(todo.pop(0))
            if t is None or t.kind != 'Itf' or t.obj.upper() in seen:
                continue
            seen.add(t.obj.upper())
            todo += t.header.get('implements', ())
            for (o, name), m in list(self.p.units.items()):
                if o != t.obj.upper() or not name or m.skip or m.syntax:
                    continue
                got = self.p.member(self.u.obj, name)
                if got is None:
                    what = 'property' if '.' in name or m.header.get('kind') == 'PROPERTY' else 'method'
                    self.err('decl', 1, 'C0087', f"There is no implementation for {what} '{m.member}' defined in interface '{t.obj}'")
                elif m.header.get('kind') == 'METHOD' and not got.syntax and not got.skip:
                    a, b = self.signature(m), self.signature(got)
                    if None not in (a, b) and a != b:
                        self.err('decl', 1, 'C0089', f"Interface of overridden method '{m.member}' of interface '{t.obj}' does not match declaration")

    def assign(self, dst, node, line):
        src = self.typ(node)
        val = node[2] if node[0] == 'lit' else -node[3][2] if node[0] == 'un' and node[2] == '-' and node[3][0] == 'lit' else None
        if not convertible(src, dst, val) and not (src[0] == dst[0] in ('struct', 'fb') and any(u.obj.upper() == dst[1] for u in self.p.chain(src[1]))):
            if src[1] == 'INT_LIT':
                self.err(self.part, line, 'C0001', f"Constant '{val}' too large for type '{tname(dst)}'")
            else:
                self.err(self.part, line, 'C0032', f"Cannot convert type '{tname(src).replace('_LIT', '').replace('REAL', 'LREAL') if src[1] == 'REAL_LIT' else tname(src)}' to type '{tname(dst)}'")

    def cond(self, node):
        t = self.typ(node)
        if t and t[0] == 'b' and t[1] != 'BOOL':
            self.err('impl', node[1], 'C0032', f"Cannot convert type '{tname(t).replace('_LIT', '')}' to type 'BOOL'")

    def block(self, body):
        for s in body:
            k, line = s[0], s[1]
            if k == 'if':
                for c_, b in s[2]:
                    self.cond(c_); self.block(b)
                self.block(s[3])
            elif k == 'case':
                self.typ(s[2])
                for labels, b in s[3]:
                    for a, z in labels:
                        self.typ(a); z and self.typ(z)
                    self.block(b)
                self.block(s[4] or [])
            elif k == 'for':
                t = self.typ(s[2])
                for e in s[3:6]:
                    e and self.typ(e)
                self.block(s[6])
            elif k == 'while':
                self.cond(s[2]); self.block(s[3])
            elif k == 'repeat':
                self.block(s[2]); self.cond(s[3])
            elif k == 'try':
                self.block(s[2]); s[3] and self.typ(s[3]); self.block(s[4] or []); self.block(s[5])
            elif k == 'assign':
                for target in s[2]:
                    t = self.typ(target)
                    if target[0] in ('lit', 'bin', 'un', 'call'):
                        self.err('impl', line, 'C0018', 'No valid assignment target')
                    elif target[0] == 'id':
                        v = self.scope.get(target[2].upper())
                        if v and v[1].get('constant'):
                            self.err('impl', line, 'C0018', f"'{target[2]}' is no valid assignment target")
                    if s[4] == ':=':
                        self.assign(t, s[3], line)
                    elif s[4] == 'REF=':
                        self.typ(s[3])
                    else:
                        self.cond(s[3])
            elif k == 'expr':
                self.typ(s[2])

    # ---- expression types; None and opaque mean "not known", which is never an error
    def global_(self, name):
        k = name.upper()
        u = self.p.top(k)
        if u:
            if u.kind == 'GVL':
                return ('gvl', k)
            kind = u.header.get('kind')
            if kind == 'PROGRAM':
                return ('prog', k)
            if kind == 'FUNCTION':
                return ('func', k)
            if kind == 'ENUM':
                return ('enumtype', k)
            return ('typename', k)
        m = self.p.memo()
        if k in m._var:
            return self.safe(m._var[k][1]['type'])
        return ('enum', m._const[k]) if k in m._const else None

    def safe(self, t):
        try:
            return self.p.resolve(t)
        except KeyError:
            return ('opaque',)

    def typ(self, n):
        k, line = n[0], n[1]
        if k == 'lit':
            return ('b', n[3])
        if k == 'id':
            if n[2].upper() in ('THIS', 'SUPER'):
                return ('opaque',)
            hit = self.scope.get(n[2].upper())
            if hit:
                return hit[0]
            if n[2].upper() in self.u.anon or self.u.member and n[2].upper() in getattr(self.p.top(self.u.obj), 'anon', ()):
                return ('b', 'INT_LIT')
            g = self.global_(n[2])
            if g:
                return g
            if self.p.member(self.u.obj, n[2]) or self.p.member(self.u.obj, n[2] + '.get'):
                return ('opaque',)
            lib = self.p.lib_of(n[2])
            if n[2].upper() in NUMFUN or lib and (lib in self.p.libs or n[2].upper() in LIBS.get(lib, ())):
                return ('opaque',)
            up = n[2].upper()
            if up in SYSTEM_NAMES or lib is None and (self.p.unknown_libs() or up in self.p.libs or up in lib_index() or (n[2] == up and len(up) > 3 or re.match(r'e[A-Z]\w{4}', n[2]) or '_TO_' in up) and self.p.libs - PLAIN_LIBS or up.startswith(('TC_', 'TCT')) or
                                up.startswith('VISU') and any('VISU' in x for x in self.p.libs)) or self.p.unknown_base(self.u.obj):
                return ('opaque',)                       # it may come from a library this module does not know
            self.err(self.part, line, 'C0046', f"Identifier '{n[2]}' not defined")
            return ('opaque',)
        if k == 'global':
            return self.global_(n[2]) or ('opaque',)
        if k == 'assignexpr':
            t = self.typ(n[2])
            self.assign(t, n[3], line)
            return t
        if k == 'member':
            return self.member(n)
        if k == 'bit':
            self.typ(n[2])
            return ('b', 'BOOL')
        if k == 'deref':
            self.typ(n[2])
            return ('opaque',)
        if k == 'index':
            t = self.typ(n[2])
            for e in n[3]:
                it = self.typ(e)
                if it and it[0] == 'b' and it[1] not in INTS and it[1] != 'INT_LIT':
                    self.err(self.part, line, 'C0032', f"Cannot convert type '{tname(it).replace('_LIT', '')}' to type 'DINT'")
            if t and t[0] == 'array':
                for (lo, hi), e in zip(t[1], n[3]):
                    if lo == '*':
                        continue
                    try:
                        if e[0] == 'lit' and not const_int(lo) <= e[2] <= const_int(hi):
                            self.err(self.part, line, 'C0053', f"Index '{e[2]}' is out of range '{const_int(lo)}..{const_int(hi)}'")
                    except Unsupported:
                        pass
                return t[2]
            if t and t[0] == 'b' and t[1] == 'STRING':
                return ('opaque',)                       # BYTE, or WORD for a WSTRING
            if t and t[0] not in ('opaque',):
                self.err(self.part, line, 'C0047', f"Cannot apply indexing with [] to an expression of type '{tname(t)}'")
            return ('opaque',)
        if k == 'un':
            t = self.typ(n[3])
            return t
        if k == 'bin':
            return self.binary(n)
        if k == 'call':
            return self.call(n)
        return ('opaque',)

    def library(self, name):
        return bool(getattr(self.p.top(name), 'library', None))

    def member(self, n):
        t = self.typ(n[2])
        if t is None or t[0] == 'opaque':
            return ('opaque',)
        name = n[3]
        if t[0] in ('gvl', 'prog', 'struct', 'fb'):
            v = self.p.fields(t[1]).get(name.upper())
            if v and not (name.startswith('_') and self.library(t[1])):
                return self.safe(v['type'])
            m = self.p.member(t[1], name) or self.p.member(t[1], name + '.get') or self.p.member(t[1], name + '.set')
            if m:
                return self.safe(m.header.get('returns')) if '.' in m.member and m.header.get('returns') else ('method', t[1], name.upper())
        elif t[0] == 'enumtype':
            if any(x.upper() == name.upper() for x, _ in self.p.top(t[1]).header['members']):
                return ('enum', t[1])
            if self.p.top(t[1]).skip or self.library(t[1]) and mc2.is_open(t[1]):
                return ('opaque',)
        elif t[0] == 'std':
            io = {**STD_FB[t[1]][0], **STD_FB[t[1]][1]}
            if name.upper() in io:
                return ('b', io[name.upper()])
        elif t[0] in ('typename', 'func'):
            return ('opaque',)
        elif t[0] == 'b' and t[1] in INTS and self.typ(('id', n[1], name)):      # nWord.cBit
            return ('b', 'BOOL')
        if t[0] in ('struct', 'fb', 'prog', 'gvl') and (self.p.unknown_base(t[1]) or self.p.top(t[1]).syntax or self.p.top(t[1]).skip or self.library(t[1]) and mc2.is_open(t[1])) or name.startswith('__'):
            return ('opaque',)
        self.err(self.part, n[1], 'C0062', f"'{name}' is no component of '{tname(t)}'")
        return ('opaque',)

    def binary(self, n):
        op, a, b = n[2], self.typ(n[3]), self.typ(n[4])
        known = a and b and a[0] in ('b', 'enum') and b[0] in ('b', 'enum')
        if op in ('=', '<>', '<', '>', '<=', '>='):
            if known and not ('BOOL' in (a[1], b[1]) and 'INT_LIT' in (a[1], b[1]) or convertible(a, b) or convertible(b, a) or (_num(a) and _num(b))):
                self.err(self.part, n[1], 'C0066', f"Cannot compare type '{tname(a)}' with type '{tname(b)}'")
            return ('b', 'BOOL')
        if not known:
            return ('opaque',)
        if op in ('AND', '&', 'OR', 'XOR', 'AND_THEN', 'OR_ELSE'):
            if (a[1] == 'BOOL') != (b[1] == 'BOOL') and 'INT_LIT' not in (a[1], b[1]):
                self.err(self.part, n[1], 'C0063', f"Operation '{op}' is not possible on types '{tname(a)}' and '{tname(b)}'")
            return a if a[1] != 'INT_LIT' else b
        if 'BOOL' in (a[1], b[1]) or ('STRING' in (a[1], b[1])):
            self.err(self.part, n[1], 'C0063', f"Operation '{op}' is not possible on types '{tname(a)}' and '{tname(b)}'")
            return ('opaque',)
        return arith(a, b)

    def call(self, n):
        f, args = n[2], n[3]
        if f[0] == 'id':
            name = f[2].upper()
            if name == '__NEW' and args and args[0][2] and args[0][2][0] == 'id' and args[0][2][2].upper() in BASIC:
                for x in args[1:]:
                    x[2] and self.typ(x[2])
                return ('opaque',)
            m = re.fullmatch(r'(?:(\w+?)_)?TO_(\w+)', name)
            if m and m[2] in BASIC and (m[1] is None or m[1] in BASIC):
                at = self.typ(args[0][2]) if args else None
                if m[1] and at and not convertible(at, ('b', m[1])):
                    self.err(self.part, n[1], 'C0032', f"Cannot convert type '{tname(at).replace('_LIT', '')}' to type '{m[1]}'")
                return ('b', 'STRING' if m[2] in STRINGS else m[2])
            if name not in self.scope and name in NUMFUN:
                ts = [self.typ(a[2]) for a in args if a[2]]
                if name in ('SQRT', 'SIN', 'COS', 'TAN', 'ASIN', 'ACOS', 'ATAN', 'EXP', 'LN', 'LOG', 'EXPT'):
                    return ('b', 'REAL') if ts and ts[0] == ('b', 'REAL') else ('b', 'LREAL')
                if name == 'TRUNC':
                    return ('b', 'DINT')
                if name in ('LEN', 'FIND'):
                    return ('b', 'INT')
                if name in ('ABS', 'SHL', 'SHR', 'ROL', 'ROR'):
                    return ts[0] if ts else ('opaque',)
                if name in ('MIN', 'MAX', 'LIMIT') and ts and all(t and t[0] == 'b' for t in ts):
                    r = ts[0]
                    for t in ts[1:]:
                        r = arith(r, t)
                    return r
                return ('opaque',)
        t = self.typ(f)
        spec = None
        ret = None
        if t[0] in ('fb', 'prog'):
            spec = {k: self.safe(v['type']) for k, v in self.p.fields(t[1]).items() if v['scope'] in ('VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT')}
        elif t[0] == 'std':
            spec = {k: ('b', v) for k, v in {**STD_FB[t[1]][0], **STD_FB[t[1]][1]}.items()}
        elif t[0] == 'func':
            u = self.p.top(t[1])
            spec = {v['name'].upper(): self.safe(v['type']) for v in u.vars if v['scope'] in ('VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT')}
            ret = self.safe(u.header['returns']) if u.header.get('returns') else None
        elif t[0] == 'method':
            u = self.p.member(t[1], t[2])
            spec = {v['name'].upper(): self.safe(v['type']) for v in u.vars if v['scope'] in ('VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT')}
            ret = self.safe(u.header['returns']) if u.header.get('returns') else None
        elif t[0] in ('b', 'enum', 'struct', 'array'):
            self.err(self.part, n[1], 'C0035', f"Program name, function or function block instance expected instead of '{f[-1] if isinstance(f[-1], str) else '?'}'")
        order = list(spec or {})
        for i, (name, op, e) in enumerate(args):
            at = self.typ(e) if e else None
            if spec is None:
                continue
            key = name.upper() if name else (order[i] if i < len(order) else None)
            if key is None:
                self.err(self.part, n[1], 'C0039', f"Function '{tname(t)}' requires exactly '{len(order)}' inputs")
                break
            if key not in spec and t[0] in ('fb', 'method') and self.p.unknown_base(t[1]):
                continue
            if key not in spec:
                self.err(self.part, n[1], 'C0037' if op == '=>' else 'C0061', f"'{name}' is no {'output' if op == '=>' else 'input'} of '{tname(t)}'")
            elif e is not None:
                if op == ':=':
                    self.assign(spec[key], e, n[1])
                elif not convertible(spec[key], at):
                    self.err(self.part, n[1], 'C0032', f"Cannot convert type '{tname(spec[key])}' to type '{tname(at)}'")
        if t[0] in ('fb', 'func') and self.library(t[1]):         # calling it without an axis does not compile
            given = {(a[0] or (order[i] if i < len(order) else '')).upper() for i, a in enumerate(args)}
            for v in self.p.fields(t[1]).values():
                if v['scope'] == 'VAR_IN_OUT' and v['name'].upper() not in given:
                    self.err(self.part, n[1], 'C0039', f"VAR_IN_OUT '{v['name']}' must be assigned in the call of '{self.p.top(t[1]).obj}'")
        return ret or ('opaque',)


def arith(a, b):
    x, y = a[1], b[1]
    if x == y:
        return a
    if x in TIMES or y in TIMES:
        return ('b', x if x in TIMES else y)
    if a[0] == 'enum' or b[0] == 'enum':
        return ('b', 'INT')
    if 'LREAL' in (x, y):
        return ('b', 'LREAL')
    if 'REAL' in (x, y):
        return ('b', 'REAL')
    if x == 'REAL_LIT' or y == 'REAL_LIT':
        return ('b', 'LREAL' if (x in INTS or y in INTS) else 'REAL_LIT')
    if x == 'INT_LIT':
        return b
    if y == 'INT_LIT':
        return a
    if x in INTS and y in INTS:
        (bx, sx), (by, sy) = INTS[x], INTS[y]
        if sx == sy:
            return a if bx >= by else b
        signed, unsigned = (INTS[x], INTS[y]) if sx else (INTS[y], INTS[x])
        bits = max(signed[0], unsigned[0] * 2 if unsigned[0] >= signed[0] else signed[0])
        return ('b', {16: 'INT', 32: 'DINT', 64: 'LINT'}.get(min(bits, 64), 'DINT'))
    return ('opaque',)


# ================================================================== simulator
from lib import mc2  # noqa: E402  it reads its units with the classes above
from lib.stexec import Inst, Lazy, Ref, Sim, plain, wrap  # noqa: E402,F401  it needs the names above
