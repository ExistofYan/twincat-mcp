# -*- coding: utf-8 -*-
"""Finds which declaration an identifier in the source belongs to, by position.

Every place where a name is written is resolved to one of
  ('var', OBJECT, MEMBER)   a variable, structure component or enumeration value declared in that unit
  ('member', OBJECT)        a method, property, action or transition of that object
  None                      something else with the same name (a library name, a type, another object)
  '?'                       not known, because part of the expression comes from outside the project
"""
import re

from lib import st, stsim
from lib.stsim import SyntaxProblem, Unsupported

TYPE_BEFORE = re.compile(r'(?:[^:]:|\bOF|\bTO|\bEXTENDS|\bIMPLEMENTS|\bTYPE|\bPROGRAM|\bFUNCTION(?:_BLOCK)?(?:\s+(?:ABSTRACT|FINAL|PUBLIC|INTERNAL))*)\s*$', re.I)
PARAM_AFTER = re.compile(r'\s*(?::=|=>|REF=)')
UNKNOWN = '?'


class Symbols:
    def __init__(self, model):
        self.p = model

    # ---- types of expressions: a type node, ('object', NAME) for a program/GVL/enum/type name, ('callable', unit) or None
    def var(self, unit, name):
        """(owner key, type node) of a name used without a prefix, or (None, None)."""
        n = name.upper()
        if n in ('THIS', 'SUPER'):
            base = self.p.top(unit.obj)
            o = unit.obj if n == 'THIS' else (base.header.get('extends') if base else None)
            return None, ('pointer', 0, ('name', 0, o), 'POINTER') if o else None
        for v in unit.vars:
            if v['name'].upper() == n:
                return ('var', unit.obj.upper(), unit.member.upper()), v['type']
        if unit.member and unit.member.split('.')[0].upper() == n and unit.header.get('returns'):
            return ('member', unit.obj.upper()), unit.header['returns']
        hit = self.inside(unit.obj, n)
        if hit[0]:
            return hit
        m = self.p.memo()
        if n in m._var:
            return ('var', m._var[n][0], ''), m._var[n][1]['type']
        if n in m._const:
            return ('var', m._const[n], ''), ('name', 0, m._const[n])
        u = self.p.top(n)
        if u is not None:
            return None, ('callable', u) if u.header.get('kind') == 'FUNCTION' else ('object', n)
        return (UNKNOWN if self.p.unknown_base(unit.obj) else None), None

    def inside(self, obj, name):
        """(owner key, type node) of a component of an object."""
        for u in self.p.chain(obj):
            o = u.obj.upper()
            for v in u.vars:
                if v['name'].upper() == name:
                    return ('var', o, ''), v['type']
            if any(k.upper() == name for k, _ in u.header.get('members', ())):
                return ('var', o, ''), ('name', 0, u.obj)
        for k in (name, name + '.GET', name + '.SET'):
            m = self.p.member(obj, k)
            if m is not None:
                return ('member', m.obj.upper()), m.header.get('returns') if '.' in k else ('callable', m)
        return None, None

    def object_of(self, t):
        """Name of the project object behind a type node; None for a basic or library type, '?' when not known."""
        for _ in range(20):
            if t is None:
                return UNKNOWN
            if t[0] == 'object':
                return t[1]
            if t[0] == 'pointer' and t[3] == 'REFERENCE':
                t = t[2]
            elif t[0] == 'name':
                u = self.p.top(t[2])
                if u is None:
                    return None
                if u.header.get('kind') != 'ALIAS':
                    return u.obj.upper()
                t = u.header['alias']
            else:
                return None
        return UNKNOWN

    def type(self, unit, e):
        k = e[0]
        if k in ('id', 'global'):
            return self.var(unit, e[2])[1]
        if k == 'member':
            o = self.object_of(self.type(unit, e[2]))
            return None if o in (None, UNKNOWN) else self.inside(o, e[3].upper())[1]
        t = self.type(unit, e[2]) if k in ('deref', 'index', 'call') else None
        for _ in range(20):
            if t is not None and (t[0] == 'pointer' and t[3] == 'REFERENCE' or k != 'deref' and t[0] == 'name' and self.p.top(t[2]) is not None and self.p.top(t[2]).header.get('kind') == 'ALIAS'):
                t = t[2] if t[0] == 'pointer' else self.p.top(t[2]).header['alias']
        if t is None:
            return None
        if k == 'deref':
            return t[2] if t[0] == 'pointer' else None
        if k == 'index':
            return t[3] if t[0] == 'array' else t[2] if t[0] == 'pointer' else None
        return t[1].header.get('returns') if t[0] == 'callable' else None

    # ---- text around a place
    @staticmethod
    def before(masked, end):
        """Start of the variable expression that ends at `end` (exclusive)."""
        i = end
        while True:
            while i > 0 and masked[i - 1].isspace():
                i -= 1
            j = i
            while i > 0 and masked[i - 1] in '])^':
                if masked[i - 1] == '^':
                    i -= 1
                    continue
                close, open_ = masked[i - 1], '[' if masked[i - 1] == ']' else '('
                depth = 0
                while i > 0:
                    i -= 1
                    depth += (masked[i] == close) - (masked[i] == open_)
                    if not depth:
                        break
                while i > 0 and masked[i - 1].isspace():
                    i -= 1
            k = i
            while i > 0 and (masked[i - 1].isalnum() or masked[i - 1] == '_'):
                i -= 1
            if i == k and j == k:
                return i
            m = i
            while m > 0 and masked[m - 1].isspace():
                m -= 1
            if m == 0 or masked[m - 1] != '.':
                return i
            i = m - 1

    @staticmethod
    def parse(text):
        try:
            return stsim.Parser(text).expr()
        except (SyntaxProblem, Unsupported, RecursionError, IndexError):
            return None

    def component(self, unit, text, masked, dot, name):
        """Owner of `name` written after the dot at position `dot`."""
        e = self.parse(text[self.before(masked, dot):dot])
        if e is None:
            return UNKNOWN
        o = self.object_of(self.type(unit, e))
        if o is UNKNOWN:
            head = re.match(r'\s*(\w+)', text[self.before(masked, dot):dot])
            h = head[1].upper() if head else ''
            return None if self.p.top(h) is None and self.var(unit, h) == (None, None) and (h in self.p.libs or self.p.lib_of(h)) else UNKNOWN
        if o is None:
            return None                          # nWord.cBit, or a component of a library type
        return self.inside(o, name)[0] or (UNKNOWN if self.p.unknown_base(o) else None)

    def parameter(self, unit, text, masked, pos, name):
        """Owner of a name in front of := or => inside a call or an initial value."""
        depth, i = 0, pos
        while i > 0:
            i -= 1
            if masked[i] in ')]':
                depth += 1
            elif masked[i] in '([':
                if not depth:
                    break
                depth -= 1
            elif masked[i] == ';' and not depth:
                return self.var(unit, name)[0]
        else:
            return self.var(unit, name)[0]
        head = masked[:i].rstrip()
        if head.endswith((':=', '(', ',', '[', '=')) or not head:
            line = text.count('\n', 0, pos) + 1
            if head.endswith(':='):
                m = re.search(r'(\w+)\s*(?:AT\s+%[\w.*]+\s*)?:(?!=)[^:;]*:=$', head[-400:])
                v = next((v for v in unit.vars if m and v['name'].upper() == m[1].upper() and abs(v['line'] - line) < 200), None)
                if v:
                    t = v['type']
                    while t[0] == 'array':
                        t = t[3]
                    o = self.object_of(t)
                    if o not in (None, UNKNOWN):
                        return self.inside(o, name)[0]
                    return o
            return UNKNOWN
        e = self.parse(text[self.before(masked, len(head)):len(head)])
        if e is None:
            return UNKNOWN
        t = self.type(unit, e)
        if t is None:
            return None if e[0] == 'id' and self.p.top(e[2]) is None and self.var(unit, e[2]) == (None, None) else UNKNOWN
        if t[0] == 'callable':
            return ('var', t[1].obj.upper(), t[1].member.upper()) if any(v['name'].upper() == name for v in t[1].vars) else None
        o = self.object_of(t)
        if o in (None, UNKNOWN):
            return o
        own = self.inside(o, name)[0]
        if own is None and t[0] == 'object':          # fb : FB_X(nStart := 1) sets a parameter of FB_init
            init = self.p.member(o, 'FB_INIT')
            if init is not None and any(v['name'].upper() == name for v in init.vars):
                return ('var', init.obj.upper(), init.member.upper())
        return own

    def places(self, name):
        """[(unit, 'decl' or 'impl', start, owner)] for every place where the name is written."""
        n, out = name.upper(), []
        pat = re.compile(r'(?<![A-Za-z0-9_#%])' + re.escape(name) + r'(?![A-Za-z0-9_])', re.I)
        for unit in self.p.units.values():
            for part, text in (('decl', unit.decl_text), ('impl', unit.impl_text)):
                if part == 'impl' and unit.lang not in ('ST', None, 'NONE') or not pat.search(text):
                    continue
                masked = st.mask(text)
                for m in pat.finditer(masked):
                    cut = max(0, m.start() - 200)
                    head = masked[cut:m.start()].rstrip()
                    if head.endswith('.') and not head.endswith('..'):
                        g = re.search(r'(?<!\w)_GLOBAL\s*\.$|(?<![\w\])^])\.$', head)
                        if g and not re.search(r'[\w\])^]\s*\.$', head):
                            v = self.p.memo()._var.get(n)
                            own = ('var', v[0], '') if v else None
                        else:
                            own = self.component(unit, text, masked, cut + len(head) - 1, n)
                    elif part == 'decl' and TYPE_BEFORE.search(head):
                        own = None
                    elif PARAM_AFTER.match(masked, m.end()) and head.endswith(('(', ',')) and not (part == 'decl' and unit.header.get('kind') == 'ENUM'):
                        own = self.parameter(unit, text, masked, m.start(), n)
                    else:
                        own = self.var(unit, n)[0]
                        if own is None and unit.member.split('.')[0].upper() == n and part == 'decl':
                            own = ('member', unit.obj.upper())
                        if own is None and (unit.skip or unit.syntax) and self.p.top(n) is None:
                            own = UNKNOWN          # the declaration could not be read completely
                    out.append((unit, part, m.start(), own))
        return out

    def family(self, obj, name):
        """All objects whose method or property `name` must keep the same name (inheritance, interfaces)."""
        have = {o for (o, m) in self.p.units if m.split('.')[0] == name.upper()}
        links = {}
        for (o, m), u in self.p.units.items():
            if m:
                continue
            for b in [u.header.get('extends')] + list(u.header.get('implements') or ()):
                if b:
                    b = b.upper().split('.')[-1]
                    links.setdefault(o, set()).add(b)
                    links.setdefault(b, set()).add(o)
        seen, stack = set(), [obj.upper()]
        while stack:
            o = stack.pop()
            if o not in seen:
                seen.add(o)
                stack += links.get(o, ())
        # Two objects are tied only when a path of relatives joins them; every relative with this member counts.
        return seen & have, sorted(o for o in seen if self.p.top(o) is None)
