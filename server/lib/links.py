"""Variable links of the XAE project: read the mapping XML, compare it, and find the path that was meant.

Format of ProduceMappingInfo: <VarLinks><OwnerA Name=...><OwnerB Name=...><Link VarA=... VarB=.../></OwnerB></OwnerA></VarLinks>.
"""
import difflib, re
from xml.etree import ElementTree as ET
import common as c
from lib import tcobj

SAFETY = re.compile(r'(?i)\s*TISC\s*(\^|$)')
L = tcobj.local


def parse(xml):
    """[(path a, path b)] in the order of the file."""
    if not (xml or '').strip():
        return []
    root = tcobj.tree(xml)
    if L(root.tag) != 'VarLinks' and not any(L(e.tag) == 'VarLinks' for e in root.iter()):
        raise c.ToolError('PARSE_ERROR', '不是变量映射文件：没有 VarLinks', '用 xae_mapping_file(action="export") 导出的文件')
    out = []
    for a in root.iter():
        for b in a:
            for ln in b:
                if L(ln.tag) == 'Link':
                    out.append((f'{a.get("Name")}^{ln.get("VarA")}', f'{b.get("Name")}^{ln.get("VarB")}'))
    return out


def build(pairs):
    """A mapping with these links, in the form TwinCAT exports: owner = PLC instance, axis or box, the rest is the variable."""
    from xml.sax.saxutils import quoteattr as q

    def cut(p):
        x = p.split('^')
        n = 4 if x[0].upper() == 'TINC' else 3
        return '^'.join(x[:n]), '^'.join(x[n:])
    out = []
    for a, b in pairs:
        (oa, va), (ob, vb) = cut(a), cut(b)
        out.append(f'<OwnerA Name={q(oa)}><OwnerB Name={q(ob)}><Link VarA={q(va)} VarB={q(vb)}/></OwnerB></OwnerA>')
    return '<VarLinks>' + ''.join(out) + '</VarLinks>'


def key(pair):
    return frozenset(x.strip().lower() for x in pair)


def is_safety(pair):
    return any(SAFETY.match(x) for x in pair)


def without_safety(xml):
    """The same mapping without links that touch TwinSAFE. Returns (xml, number removed)."""
    root = tcobj.tree(xml)
    n = 0
    for a in list(root):
        mine = SAFETY.match(a.get('Name') or '')
        for b in list(a):
            if mine or SAFETY.match(b.get('Name') or ''):
                n += sum(1 for x in b.iter() if L(x.tag) == 'Link')
                a.remove(b)
        if not len(a):
            root.remove(a)
    return (ET.tostring(root, encoding='unicode') if n else xml), n


def compare(want, have):
    """What a mapping file would change. Both are lists of pairs."""
    w, h = {key(p): p for p in want}, {key(p): p for p in have}
    return {'missing_in_project': [w[k] for k in w if k not in h], 'only_in_project': [h[k] for k in h if k not in w],
            'same': sum(k in h for k in w)}


def touches(pair, path):
    """The link belongs to this variable or to a part of it."""
    p = path.strip().lower()
    return any(x == p or x.startswith((p + '.', p + '[')) for x in (y.strip().lower() for y in pair))


# ------------------------------------------------------------------ which path was meant
def flat(path):
    """TwinCAT writes structures sometimes with "." and sometimes with "^"; upper and lower case do not matter."""
    return re.sub(r'\s*[\^.]\s*', '^', path.strip()).lower()


def paths(node):
    """Every path of a tree answer, with its number of children."""
    out, stack = [], [node]
    while stack:
        n = stack.pop()
        if n.get('path'):
            out.append((n['path'], n.get('child_count') or 0))
        stack += n.get('children') or []
    return out


def rank(wanted, candidates, limit=5):
    """The candidates closest to the wanted path. The last part counts most: that is where names are mistyped."""
    w = flat(wanted)
    leaf = lambda p: re.split(r'[\^.]', p)[-1]

    def score(p):
        f = flat(p)
        if f == w:
            return 2.0
        return difflib.SequenceMatcher(None, f, w, autojunk=False).ratio() * 0.5 + difflib.SequenceMatcher(None, leaf(f), leaf(w), autojunk=False).ratio() * 0.5
    rows = sorted(((score(p), p) for p in dict.fromkeys(candidates)), key=lambda x: (-x[0], x[1]))
    return [{'path': p, 'exact': s == 2.0} for s, p in rows if s >= 0.6][:limit]
