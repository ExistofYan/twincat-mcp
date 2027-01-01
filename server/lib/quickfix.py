"""Mistakes with exactly one repair that XAE only shows after a full build: full-width punctuation in ST code,
invisible characters, and the same object id in two files. Works on the text of the files, so everything else stays as it is."""
import re

WIDE = {'；': ';', '，': ',', '（': '(', '）': ')', '：': ':', '＝': '=', '＋': '+', '－': '-', '＊': '*', '／': '/', '＜': '<', '＞': '>',
        '［': '[', '］': ']', '．': '.', '＃': '#', '＆': '&', '\u3000': ' ', '\u00a0': ' ', '\u200b': '', '\ufeff': '', '\u200e': '', '\u200f': ''}
_SKIP = re.compile(r"//[^\n]*|\{[^}\n]*\}|'(?:\$.|[^'$\n])*'|\"(?:\$.|[^\"$\n])*\"")
_CODE = re.compile(r'(<(Declaration|ST)>\s*<!\[CDATA\[)(.*?)(\]\]>)', re.S)
_ID = re.compile(r'(<(?:POU|GVL|DUT|Itf|Method|Property|Action|Transition|Get|Set)\b[^>]*?\bId=")(\{[0-9A-Fa-f-]{36}\})')


def _comment_end(s, i):
    """End of a (* *) comment, which may be nested."""
    depth, j = 0, i
    while j < len(s):
        if s.startswith('(*', j):
            depth, j = depth + 1, j + 2
        elif s.startswith('*)', j):
            depth, j = depth - 1, j + 2
            if not depth:
                return j
        else:
            j += 1
    return len(s)


def code(s):
    """(text, [(line, what)]) with the punctuation of the code made plain. Comments, strings and pragmas are not touched."""
    if not any(ch in s for ch in WIDE) and '‘' not in s:
        return s, []
    out, i, found = [], 0, []
    line = lambda: s.count('\n', 0, i) + 1
    while i < len(s):
        if s.startswith('(*', i):
            j = _comment_end(s, i)
        elif m := _SKIP.match(s, i):
            j = m.end()
        elif m := re.compile(r"‘([^'’\n]*)’").match(s, i):
            out.append("'" + m[1] + "'")
            found.append((line(), '弯引号 ‘’'))
            i = m.end()
            continue
        else:
            ch = s[i]
            if ch in WIDE:
                found.append((line(), '全角符号 ' + ch if ch.isprintable() and not ch.isspace() else '看不见的字符'))
            out.append(WIDE.get(ch, ch))
            i += 1
            continue
        out.append(s[i:j])
        i = j
    return ''.join(out), found


def source(text):
    """The same for a whole .TcPOU, .TcGVL, .TcDUT or .TcIO file."""
    found = []

    def one(m):
        new, f = code(m[3])
        found.extend(f)
        return m[1] + new + m[4]
    return _CODE.sub(one, text), found


def fresh_ids(texts, guid):
    """{file: new text} for files that carry an object id an earlier file has already: a file copied outside XAE."""
    seen, out = set(), {}
    for rel, text in texts:
        ids = {m[2].upper() for m in _ID.finditer(text)}
        twice = ids & seen
        if twice:
            out[rel] = _ID.sub(lambda m: m[1] + (guid() if m[2].upper() in twice else m[2]), text)
        seen |= ids
    return out
