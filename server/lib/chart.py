# -*- coding: utf-8 -*-
"""Sequential function charts (SFC) and continuous function charts (CFC) in a .TcPOU, read as text.

The format was worked out from real projects (TwinCAT 3.1.4024 and 4026); it is only read, never written.
"""
import re

from lib.tcobj import local

NAME = '38391c6d-6d4a-42f8-8ee7-9f45e5adafa8'        # step, action, condition or jump target
COMMENT = '7d894980-aeea-405c-a0f6-e2b26429c58f'
INITIAL = '6844a48e'
QUALIFIER = 'e174fc0d-80b0-4a9e-a530-ca239c249a50'


def _child(o, name):
    return next((x for x in o if x.get('n') == name), None)


def _text(o):
    return '' if o is None else (o.text or '').strip().strip('"')


def _items(o):
    """[(type, element)] of an element list; the type can stand at the list."""
    if o is None:
        return []
    inner = _child(o, 'InnerList')
    kind = inner.get('cet') if inner is not None else None
    return [(x.get('t') or kind, x) for x in (inner if inner is not None else ())]


def _attributes(o):
    out = {}
    for a in _child(o, 'Attributes') if _child(o, 'Attributes') is not None else ():
        value = _child(a, 'Value')
        out[_text(_child(a, 'AttributeId')).strip('{}').lower()] = _text(_child(value, 'Value')) if value is not None else ''
    return out


def _embedded(o, name):
    """ST text of an action or condition that is stored inside the element (TwinCAT 3.1.4026)."""
    e = _child(o, name)
    if e is None:
        return None
    return '\n'.join(x.text or '' for x in e.iter() if local(x.tag) == 'ST' or x.get('n') == 'Text').strip() or None


def sfc(node):
    """{'steps', 'text'}: the chart as indented text with every step, action, transition, branch and jump."""
    impl = next((o for o in node.iter('o') if o.get('t') == 'SFCImplementationObject'), None)
    root = _child(impl, 'Root') if impl is not None else None
    if root is None:
        return None
    steps, transitions, lines = [], [], []

    def segment(seg, depth):
        pad = '  ' * depth
        for kind, o in _items(_child(seg, 'ElementList')):
            at = _attributes(o)
            name = at.get(NAME, '')
            note = f'  // {at[COMMENT]}' if at.get(COMMENT) else ''
            if kind == 'SFCStep':
                acts = [(_attributes(a).get(QUALIFIER, 'N'), _attributes(a).get(NAME, '')) for k, a in _items(_child(o, 'ElementList')) if k == 'SFCActionAssociation']
                first = any(k.startswith(INITIAL) and v.upper() == 'TRUE' for k, v in at.items())
                step = {'name': name, 'initial': first, 'actions': [{'qualifier': q, 'action': a} for q, a in acts]}
                inside = {k: v for k, v in (('entry', _embedded(o, 'EmbeddedEntryAction')), ('main', _embedded(o, 'EmbeddedMainAction')), ('exit', _embedded(o, 'EmbeddedExitAction'))) if v}
                if inside:
                    step['code'] = inside
                steps.append(step)
                lines.append(f'{pad}[步骤] {name}{"（初始步）" if first else ""}' + (' ：' + '，'.join(f'{q} {a}'.strip() for q, a in acts) if acts else '') + note)
            elif kind == 'SFCTransition':
                cond = _embedded(o, 'EmbeddedTransition') or name
                transitions.append(cond)
                lines.append(f'{pad}--( {cond} )-->{note}')
            elif kind == 'SFCJump':
                lines.append(f'{pad}跳转到 {name}')
            elif kind == 'SFCBranch':
                paths = [x for _, x in _items(_child(o, 'ElementList'))]
                starts = [next((k for k, _ in _items(_child(p, 'ElementList'))), None) for p in paths]
                word = '并行分支（同时执行）' if starts and all(k == 'SFCStep' for k in starts) else '选择分支（条件先满足的执行）'
                lines.append(f'{pad}{word}')
                for n, p in enumerate(paths, 1):
                    lines.append(f'{pad} 分支 {n}:')
                    segment(p, depth + 2)
                lines.append(f'{pad}分支汇合')
    segment(root, 0)
    names = [s['name'] for s in steps]
    jumps = {m[1] for m in (re.match(r'\s*跳转到 (.+)', x) for x in lines) if m}
    problems = [f'步骤名重复：{n}' for n in sorted({n for n in names if names.count(n) > 1})]
    problems += [f'跳转目标不存在：{n}' for n in sorted(jumps - set(names))]
    if steps and sum(s['initial'] for s in steps) != 1:
        problems.append(f'初始步有 {sum(s["initial"] for s in steps)} 个，应为 1 个')
    return {'steps': steps, 'transitions': transitions, 'text': '\n'.join(lines), **({'problems': problems} if problems else {})}


def cfc(node):
    """{'code', 'boxes'}: every output and block call as an expression, in the order the elements are stored."""
    impl = next((o for o in node.iter('o') if o.get('t') == 'CFCImplementationObject'), None)
    if impl is None:
        return None
    source, sinks, boxes, calls, other = {}, [], [], {}, []
    wires = {}

    def pin(o):
        return _text(_child(o, 'Id')), _text(_child(o, 'Negated')) == 'true', _text(_child(o, 'SetReset'))

    items = _items(_child(impl, 'Items'))
    for kind, o in items:
        if kind == 'CFCConnection':
            wires[_text(_child(o, 'DestPinId'))] = _text(_child(o, 'SourcePinId'))
        elif kind == 'CFCInputElement':
            source[pin(_child(o, 'Output'))[0]] = _text(_child(_child(o, 'Text'), 'Text'))
        elif kind == 'CFCOutputElement':
            sinks.append((_text(_child(_child(o, 'Text'), 'Text')), pin(_child(o, 'Input'))))
        elif kind == 'CFCBoxElement':
            texts = [_text(_child(x, 'Text')) for _, x in _items(_child(o, 'Texts'))]
            ins = [pin(x) for _, x in _items(_child(o, 'Inputs'))]
            outs = [pin(x) for _, x in _items(_child(o, 'Outputs'))]
            boxes.append((texts, ins, outs, _text(_child(o, 'Id'))))
        elif kind in ('CFCLabelElement', 'CFCJumpElement', 'CFCReturnElement', 'CFCCommentElement', 'CFCComposerElement', 'CFCSelectorElement', 'CFCConnectionMarkSourceElement', 'CFCConnectionMarkSinkElement'):
            other.append(kind[3:-7] + ' ' + _text(_child(_child(o, 'Text'), 'Text') if _child(o, 'Text') is not None else None))
    for texts, ins, outs, key in boxes:
        pins = len(ins) + len(outs)
        names, rest = (texts[:pins], texts[pins:]) if len(texts) > pins else ([''] * pins, texts)
        kind, inst = (rest + ['', ''])[:2]
        calls[key] = (kind, inst if inst != kind else '', list(zip(names[:len(ins)], ins)), list(zip(names[len(ins):], outs)))
        for n, (name, (p, neg, _)) in enumerate(calls[key][3]):
            source[p] = (f'{inst}.{name}' if inst and inst != kind else None, key, neg)

    def value(p, depth=0):
        """Expression that reaches an input pin."""
        s = source.get(wires.get(p, ''))
        if s is None:
            return ''
        if isinstance(s, str):
            return s
        text, key, neg = s
        if text is None:                       # an operator or function: written in place
            kind, _, ins, _ = calls[key]
            args = [arg(i, depth + 1) for _, i in ins] if depth < 20 else ['…']
            text = f' {kind} '.join(args) if kind.upper() in ('AND', 'OR', 'XOR') and len(args) > 1 else f'{kind}({", ".join(args)})'
            text = f'({text})' if depth and ' ' in text and not text.endswith(')') else text
        return f'NOT {text}' if neg else text

    def arg(i, depth=0):
        v = value(i[0], depth)
        return f'NOT {v}' if i[1] and v else v
    code = []
    for key, (kind, inst, ins, outs) in calls.items():
        if inst:
            code.append(f'{inst}(' + ', '.join(f'{n} := {arg(i)}' for n, i in ins if arg(i)) + f');   // {kind}')
    for name, i in sinks:
        op = {'Set': 'S=', 'Reset': 'R='}.get(i[2], ':=')
        code.append(f'{name} {op} {arg(i) or "（未连接）"};')
    return {'code': '\n'.join(code), 'boxes': len(boxes), 'connections': len(wires), **({'other_elements': other} if other else {}),
            'note': '语句按文件中的存放顺序列出；实际执行顺序以 XAE 中元素的序号为准'}
