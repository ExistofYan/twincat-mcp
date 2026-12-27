"""Conditional pragmas: {define}, {undefine}, {IF …} {ELSIF …} {ELSE} {END_IF}. Code that is switched off becomes blanks, so
line numbers stay. Rules: https://infosys.beckhoff.com/content/1033/tc3_plc_intro/2529795979.html"""
import re

_PART = re.compile(r"(?s)\(\*.*?\*\)|/\*.*?\*/|//[^\n]*|'(?:\$.|[^'$\n])*'|\"(?:\$.|[^\"$\n])*\"|\{([^}\n]*)\}")
_WORD = re.compile(r"\s*(?:(?P<op>[(),:.])|(?P<str>'[^']*')|(?P<id>[A-Za-z_]\w*)|(?P<bad>\S))")
_ANY = re.compile(r'(?i)\{\s*(?:IF|ELSIF|ELSE|END_IF|define|undefine)\b')


class Problem(Exception):
    pass


def has(text):
    return bool(_ANY.search(text or ''))


def defines(text):
    """{NAME: value} from the project setting: variantA, variantB := '123'."""
    return {m[1].upper(): m[2] or '' for m in re.finditer(r"([A-Za-z_]\w*)\s*(?::=\s*'([^']*)')?\s*(?:,|;|\s|$)", text or '')}


class _Expr:
    def __init__(self, text, names, look):
        self.t, self.i, self.names, self.look = [(m.lastgroup, m[m.lastgroup]) for m in _WORD.finditer(text) if m.lastgroup], 0, names, look

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else ('end', '')

    def take(self, v=None, kind=None):
        k, x = self.peek()
        if (v is not None and x.upper() != v) or (kind and k != kind):
            raise Problem(f'conditional pragma: "{v or kind}" expected, found "{x}"')
        self.i += 1
        return x

    def word(self, *w):
        k, x = self.peek()
        if k == 'id' and x.upper() in w:
            self.i += 1
            return x.upper()

    def whole(self):
        v = self.either()
        if self.peek()[0] != 'end':
            raise Problem(f'conditional pragma: unexpected "{self.peek()[1]}"')
        return v

    def either(self):
        v = self.both()
        while self.word('OR'):
            v = self.both() or v
        return v

    def both(self):
        v = self.one()
        while self.word('AND'):
            v = self.one() and v
        return v

    def path(self):
        s = self.take(kind='id')
        while self.peek()[1] == '.':
            self.i += 1
            s += '.' + self.take(kind='id')
        return s

    def one(self):
        if self.word('NOT'):
            return not self.one()
        if self.peek()[1] == '(':
            self.i += 1
            v = self.either()
            self.take(')')
            return v
        f = self.word('DEFINED', 'HASATTRIBUTE', 'HASTYPE', 'HASVALUE')
        if not f:
            raise Problem(f'conditional pragma: unknown operator "{self.peek()[1]}"')
        self.take('(')
        a, kind = self.path(), ''
        if self.peek()[1] == ':':
            self.i += 1
            kind, a = a.lower(), self.path()
        b = None
        if f != 'DEFINED':
            self.take(',')
            if f == 'HASTYPE':
                b = ' '.join(self.t[j][1] for j in range(self.i, self._close()))
                self.i = self._close()
            else:
                b = self.take(kind='str')[1:-1]
        self.take(')')
        if f == 'HASVALUE':
            return self.names.get(a.upper()) == b if a.upper() in self.names else False
        if f == 'DEFINED' and not kind:
            return a.upper() in self.names
        if self.look is None:
            raise Problem(f'conditional pragma: {f.lower()} ({kind}: …) is not allowed in a declaration')
        return self.look(f, kind, a, b)

    def _close(self):
        d = 0
        for j in range(self.i, len(self.t)):
            d += (self.t[j][1] == '(') - (self.t[j][1] == ')')
            if d < 0:
                return j
        raise Problem('conditional pragma: ")" is missing')


def active(text, names, look=None):
    """The text as the compiler sees it. names: defines of the project; look(operator, kind, name, value) answers the questions about variables, types and POUs."""
    if not has(text):
        return text
    names, out, pos, stack = dict(names), [], 0, []           # stack: [this branch on, some branch was on, outer on, ELSE seen]
    on = True

    def put(s):
        out.append(s if on else re.sub(r'[^\n]', ' ', s))
    for m in _PART.finditer(text):
        w = re.match(r'(?is)\s*(IF|ELSIF|ELSE|END_IF|define|undefine)\b\s*(.*)', m[1]) if m[1] is not None else None
        if not w:
            continue
        put(text[pos:m.start()])
        out.append(' ' * len(m[0]))
        pos = m.end()
        k, rest = w[1].upper(), w[2].strip()
        if k == 'IF':
            v = on and _Expr(rest, names, look).whole()
            stack.append([v, v, on, False])
        elif k in ('ELSIF', 'ELSE', 'END_IF'):
            if not stack or (k != 'END_IF' and stack[-1][3]):
                raise Problem('conditional pragma: {' + k + '} without {IF}')
            s = stack[-1]
            if k == 'END_IF':
                stack.pop()
                on = s[2]
                continue
            s[0] = s[2] and not s[1] and (k == 'ELSE' or _Expr(rest, names, look).whole())
            s[1], s[3] = s[1] or s[0], k == 'ELSE'
        elif on:
            d = re.match(r"([A-Za-z_]\w*)\s*(?:'([^']*)')?\s*$", rest)
            if not d:
                raise Problem('conditional pragma: name expected after ' + w[1])
            if k == 'DEFINE':
                names[d[1].upper()] = d[2] or ''
            else:
                names.pop(d[1].upper(), None)
        if stack:
            on = stack[-1][0]
    if stack:
        raise Problem('conditional pragma: {END_IF} is missing')
    put(text[pos:])
    return ''.join(out)
