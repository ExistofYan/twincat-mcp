"""Structured Text helpers (rule based, not a compiler)."""
import functools
import re

KEYWORDS = {
    'IF', 'THEN', 'ELSIF', 'ELSE', 'END_IF', 'CASE', 'OF', 'END_CASE', 'FOR', 'TO', 'BY', 'DO', 'END_FOR',
    'WHILE', 'END_WHILE', 'REPEAT', 'UNTIL', 'END_REPEAT', 'EXIT', 'CONTINUE', 'RETURN', 'JMP',
    'VAR', 'VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT', 'VAR_GLOBAL', 'VAR_TEMP', 'VAR_STAT', 'VAR_INST',
    'VAR_EXTERNAL', 'VAR_CONFIG', 'END_VAR', 'CONSTANT', 'RETAIN', 'PERSISTENT', 'AT',
    'PROGRAM', 'END_PROGRAM', 'FUNCTION', 'END_FUNCTION', 'FUNCTION_BLOCK', 'END_FUNCTION_BLOCK',
    'METHOD', 'END_METHOD', 'PROPERTY', 'END_PROPERTY', 'ACTION', 'END_ACTION', 'INTERFACE', 'END_INTERFACE',
    'TYPE', 'END_TYPE', 'STRUCT', 'END_STRUCT', 'UNION', 'END_UNION', 'EXTENDS', 'IMPLEMENTS',
    'ABSTRACT', 'FINAL', 'PUBLIC', 'PRIVATE', 'PROTECTED', 'INTERNAL', 'THIS', 'SUPER',
    'TRUE', 'FALSE', 'AND', 'OR', 'XOR', 'NOT', 'MOD', 'AND_THEN', 'OR_ELSE',
    'ARRAY', 'POINTER', 'REFERENCE', 'STRING', 'WSTRING', 'BOOL', 'BYTE', 'WORD', 'DWORD', 'LWORD',
    'SINT', 'USINT', 'INT', 'UINT', 'DINT', 'UDINT', 'LINT', 'ULINT', 'REAL', 'LREAL',
    'TIME', 'LTIME', 'DATE', 'TOD', 'DT', 'TIME_OF_DAY', 'DATE_AND_TIME', 'ANY', 'NULL', '__NEW', '__DELETE',
    'SIZEOF', 'ADR', 'REF', 'BIT', 'ALIAS',
}
STD_FBS = {'TON', 'TOF', 'TP', 'R_TRIG', 'F_TRIG', 'CTU', 'CTD', 'CTUD', 'RS', 'SR', 'TON_LTIME', 'TOF_LTIME',
           'TP_LTIME', 'FB_FILEOPEN', 'FB_FILECLOSE', 'ADSREAD', 'ADSWRITE', 'MC_POWER', 'MC_MOVEABSOLUTE',
           'MC_MOVERELATIVE', 'MC_MOVEVELOCITY', 'MC_HOME', 'MC_RESET', 'MC_STOP', 'MC_HALT', 'MC_READACTUALPOSITION'}
IDENT = r'[A-Za-z_][A-Za-z0-9_]*'

_CLEAN = re.compile(r"(?s)\(\*.*?\*\)|/\*.*?\*/|//[^\n]*|'(?:\$.|[^'$\n])*'|\"(?:\$.|[^\"$\n])*\"|\{[^}\n]*\}")


@functools.lru_cache(maxsize=8192)
def clean(text):
    """Blank comments, string literals and pragmas, keep line numbers."""
    return _CLEAN.sub(lambda m: '\n' * m[0].count('\n') + ' ', text or '')


@functools.lru_cache(maxsize=8192)
def folded(text):
    """Small letters, kept between calls: a quick look whether a name occurs at all."""
    return text.lower()


@functools.lru_cache(maxsize=4096)
def mask(text):
    """Same-length copy with comments, strings and pragmas blanked (newlines kept), for in-place edits."""
    return _CLEAN.sub(lambda m: re.sub(r'[^\n]', ' ', m[0]), text or '')


def valid_ident(name):
    return bool(re.fullmatch(IDENT, name or '')) and name.upper() not in KEYWORDS and len(name) <= 63


def header(decl):
    """Kind and name from a declaration header."""
    t = clean(decl)
    m = re.search(r'(?is)\b(PROGRAM|FUNCTION_BLOCK|FUNCTION|INTERFACE|METHOD|PROPERTY|ACTION)\b'
                  r'(?:\s+(?:ABSTRACT|FINAL|PUBLIC|PRIVATE|PROTECTED|INTERNAL))*\s+(' + IDENT + r')([^\n]*)', t)
    if m:
        rest = m[3]
        info = {'kind': m[1].upper(), 'name': m[2]}
        r = re.search(r'(?i)^\s*:\s*([^;\n]+?)\s*(?:EXTENDS|IMPLEMENTS|$)', rest)
        if r and info['kind'] in ('FUNCTION', 'METHOD', 'PROPERTY'):
            info['return_type'] = r[1].strip()
        e = re.search(r'(?i)\bEXTENDS\s+(' + IDENT + r'(?:\s*,\s*' + IDENT + r')*)', rest)
        if e: info['extends'] = [x.strip() for x in e[1].split(',')]
        i = re.search(r'(?i)\bIMPLEMENTS\s+(' + IDENT + r'(?:\s*,\s*' + IDENT + r')*)', rest)
        if i: info['implements'] = [x.strip() for x in i[1].split(',')]
        return info
    m = re.search(r'(?is)\bTYPE\s+(' + IDENT + r')\s*(?:EXTENDS\s+(' + IDENT + r'))?\s*:\s*(STRUCT|UNION|\(|[A-Za-z_])', t)
    if m:
        k = {'STRUCT': 'STRUCT', 'UNION': 'UNION', '(': 'ENUM'}.get(m[3].upper(), 'ALIAS')
        d = {'kind': k, 'name': m[1]}
        if m[2]: d['extends'] = [m[2]]
        return d
    if re.search(r'(?i)\bVAR_GLOBAL\b', t):
        return {'kind': 'GVL', 'name': None}
    return {'kind': 'UNKNOWN', 'name': None}


_BLOCK = re.compile(r'(?is)\b(VAR(?:_\w+)?)\b((?:\s+(?:CONSTANT|RETAIN|PERSISTENT))*)(.*?)\bEND_VAR\b')
_VARIABLE = re.compile(r'\s*(' + IDENT + r'(?:\s*,\s*' + IDENT + r')*)\s*(?:AT\s+(%[A-Z]+\*?[\d.]*))?\s*:(?!=)\s*(.*?)\s*(?::=\s*(.*))?$', re.S | re.I)


def vars_of(text, limit=500):
    """Declared variables, as new dictionaries for each caller."""
    return [dict(v) for v in _vars_of(text, limit)]


@functools.lru_cache(maxsize=8192)
def _vars_of(text, limit):
    out = []
    ct = clean(text)
    for block in _BLOCK.finditer(ct):
        scope = block[1].upper() + (' ' + ' '.join(block[2].split()).upper() if block[2].strip() else '')
        start_line = ct.count('\n', 0, block.start(3)) + 1
        above = 0                                            # line ends before this item
        body = block[3]
        for item in body.split(';'):
            m = _VARIABLE.match(item)
            if m:
                line = start_line + above + item[:len(item) - len(item.lstrip())].count('\n')
                typ = ' '.join(m[3].split())
                for name in m[1].split(','):
                    d = {'scope': scope, 'name': name.strip(), 'type': typ[:150], 'line': line}
                    if m[2]: d['at'] = m[2]
                    if m[4] and m[4].strip(): d['init'] = ' '.join(m[4].split())[:120]
                    out.append(d)
                    if len(out) >= limit:
                        return out
            above += item.count('\n')
    return out


def enum_members(decl):
    t = clean(decl)
    m = re.search(r'(?s)\(\s*(.*?)\s*\)\s*(\w+)?\s*;?\s*END_TYPE', t, re.I)
    if not m:
        return []
    out = []
    for part in m[1].split(','):
        p = part.strip()
        if not p:
            continue
        mm = re.match(r'(' + IDENT + r')\s*(?::=\s*(.+))?$', p, re.S)
        if mm:
            out.append({'name': mm[1], 'value': mm[2].strip() if mm[2] else None})
    return out


def struct_members(decl):
    t = clean(decl)
    m = re.search(r'(?is)\b(?:STRUCT|UNION)\b(.*?)\bEND_(?:STRUCT|UNION)\b', t)
    if not m:
        return []
    return vars_of('VAR\n' + m[1] + '\nEND_VAR')


def tokens(text):
    """Identifier occurrences (upper-case) in cleaned text."""
    return re.findall(IDENT, clean(text))


def line_of(text, pos):
    return text.count('\n', 0, pos) + 1
