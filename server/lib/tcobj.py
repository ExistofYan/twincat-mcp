"""TwinCAT 3 PLC object files (.TcPOU .TcGVL .TcDUT .TcIO .TcTTO): parse, build, edit.

Edits are textual so that untouched parts of the file stay byte-identical; every edit is
re-parsed before it is written.
"""
import re, uuid
from xml.etree import ElementTree as ET
import common as c
from lib import st

PRODUCT = '3.1.4024.12'
KINDS = {
    'PROGRAM': ('POU', '.TcPOU'), 'FUNCTION_BLOCK': ('POU', '.TcPOU'), 'FUNCTION': ('POU', '.TcPOU'),
    'GVL': ('GVL', '.TcGVL'), 'STRUCT': ('DUT', '.TcDUT'), 'ENUM': ('DUT', '.TcDUT'),
    'UNION': ('DUT', '.TcDUT'), 'ALIAS': ('DUT', '.TcDUT'), 'INTERFACE': ('Itf', '.TcIO'), 'PARAMETER_LIST': ('GVL', '.TcGVL'),
}
TOP_TAGS = ('POU', 'GVL', 'DUT', 'Itf')
CHILD_START = ('<Method ', '<Action ', '<Property ', '<Folder ', '<LineIds ', '<Transition ', '<Get ', '<Set ')
SCOPES = ('VAR_INPUT', 'VAR_OUTPUT', 'VAR_IN_OUT', 'VAR', 'VAR_TEMP', 'VAR_STAT', 'VAR_INST',
          'VAR CONSTANT', 'VAR RETAIN', 'VAR PERSISTENT', 'VAR_GLOBAL', 'VAR_GLOBAL CONSTANT',
          'VAR_GLOBAL RETAIN', 'VAR_GLOBAL PERSISTENT')


def tree(text):
    if re.search(r'<!\s*(DOCTYPE|ENTITY)', text, re.I) or '\0' in text:
        raise c.ToolError('PARSE_ERROR', '拒绝含 DTD、实体或空字节的 XML')
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        raise c.ToolError('PARSE_ERROR', 'XML 格式错误：' + str(exc), '文件可能已损坏，或不是 TwinCAT 导出的格式')


def local(tag):
    return tag.split('}')[-1]


def _impl(node):
    impl = None
    for ch in node:
        if local(ch.tag) == 'Implementation':
            impl = ch
    if impl is None:
        return None
    for lang in impl:
        tag = local(lang.tag)
        return {'lang': tag, 'text': (lang.text or '') if tag == 'ST' else ''}
    return {'lang': 'NONE', 'text': ''}


def _decl(node):
    for ch in node:
        if local(ch.tag) == 'Declaration':
            return ch.text or ''
    return ''


def parse(text):
    root = tree(text)
    if local(root.tag) != 'TcPlcObject':
        raise c.ToolError('PARSE_ERROR', '不是 TcPlcObject 文件')
    obj = None
    for ch in root:
        if local(ch.tag) in TOP_TAGS + ('Task',):
            obj = ch
            break
    if obj is None:
        raise c.ToolError('PARSE_ERROR', '文件中没有 POU/GVL/DUT/Itf/Task 元素')
    tag = local(obj.tag)
    out = {'tag': tag, 'name': obj.get('Name'), 'id': obj.get('Id'), 'declaration': _decl(obj),
           'implementation': _impl(obj), 'children': []}
    if tag == 'Task':
        g = lambda k: (obj.findtext(k) or '').strip()
        calls = [p.findtext('Name') for p in obj.iter() if local(p.tag) == 'PouCall']
        out['task'] = {'cycle_us': g('CycleTime'), 'priority': g('Priority'), 'calls': [x for x in calls if x]}
        return out
    for ch in obj:
        t = local(ch.tag)
        if t in ('Method', 'Action', 'Property', 'Transition'):
            item = {'kind': t.upper(), 'name': ch.get('Name'), 'declaration': _decl(ch), 'implementation': _impl(ch)}
            if t == 'Property':
                for acc in ch:
                    if local(acc.tag) in ('Get', 'Set'):
                        item[local(acc.tag).lower()] = {'declaration': _decl(acc), 'implementation': _impl(acc)}
            if ch.get('FolderPath'):
                item['folder'] = ch.get('FolderPath')
            out['children'].append(item)
    h = st.header(out['declaration'])
    out['kind'] = h['kind'] if tag != 'GVL' else 'GVL'
    if tag == 'GVL' and (obj.get('ParameterList') or '').lower() == 'true':
        out['parameter_list'] = True
    for k in ('extends', 'implements', 'return_type'):
        if k in h:
            out[k] = h[k]
    return out


def all_code(obj):
    """Yield (part_label, declaration, st_text) for top-level and children."""
    impl = obj.get('implementation') or {}
    yield ('', obj.get('declaration', ''), impl.get('text', ''))
    for ch in obj.get('children', []):
        im = ch.get('implementation') or {}
        yield (f'{ch["kind"]} {ch["name"]}', ch.get('declaration', ''), im.get('text', ''))
        for acc in ('get', 'set'):
            if acc in ch:
                a = ch[acc]
                yield (f'{ch["kind"]} {ch["name"]}.{acc.upper()}', a.get('declaration', ''),
                       (a.get('implementation') or {}).get('text', ''))


# ------------------------------------------------------------------ building
def cdata(text):
    return '<![CDATA[' + (text or '').replace(']]>', ']]]]><![CDATA[>') + ']]>'


def guid():
    return '{' + str(uuid.uuid4()) + '}'


def decl_from_vars(variables):
    groups, order = {}, []
    for v in variables or []:
        scope = ' '.join((v.get('scope') or 'VAR').upper().split())
        if scope not in SCOPES:
            raise c.ToolError('INVALID_ARGS', '不支持的变量作用域：' + scope, '可用：' + ', '.join(SCOPES))
        name, typ = v.get('name', ''), v.get('type', '')
        if not st.valid_ident(name):
            raise c.ToolError('INVALID_ARGS', '变量名不合法或是关键字：' + name, '使用英文字母开头的标识符')
        if not typ or not re.fullmatch(r"[A-Za-z0-9_ ,.\[\]()\-+*'#%:]+", typ) or len(typ) > 120:
            raise c.ToolError('INVALID_ARGS', '变量类型不合法：' + str(typ))
        line = f'    {name}'
        if v.get('at'):
            if not re.fullmatch(r'%[IQM]\*|%[IQM][XBWDL]?\d+(\.\d+)?', v['at']):
                raise c.ToolError('INVALID_ARGS', 'AT 地址不合法：' + v['at'], '例如 %I* 或 %Q*')
            line += ' AT ' + v['at']
        line += ' : ' + typ
        if v.get('init') not in (None, ''):
            init = str(v['init'])
            if ';' in init or '\n' in init or len(init) > 200:
                raise c.ToolError('INVALID_ARGS', '初值不能含分号或换行：' + name)
            line += ' := ' + init
        line += ';'
        if v.get('comment'):
            line += ' // ' + str(v['comment']).replace('\n', ' ')[:120]
        if scope not in groups:
            groups[scope] = []
            order.append(scope)
        groups[scope].append(line)
    return ''.join(f'{s}\n' + '\n'.join(groups[s]) + '\nEND_VAR\n' for s in order)


def default_declaration(kind, name, variables=None, return_type=None, extends=None, implements=None, base_type=None):
    kind = kind.upper()
    ext = f' EXTENDS {extends}' if extends else ''
    imp = f' IMPLEMENTS {implements}' if implements else ''
    for x in filter(None, [extends] + [i.strip() for i in (implements or '').split(',') if i.strip()] + [return_type, base_type]):
        if not re.fullmatch(r"[A-Za-z0-9_ ,.\[\]()]+", x):
            raise c.ToolError('INVALID_ARGS', '类型名不合法：' + x)
    if kind == 'PROGRAM':
        return f'PROGRAM {name}\n' + (decl_from_vars(variables) if variables else 'VAR\nEND_VAR\n')
    if kind == 'FUNCTION_BLOCK':
        return f'FUNCTION_BLOCK {name}{ext}{imp}\n' + (decl_from_vars(variables) if variables else
                                                       'VAR_INPUT\nEND_VAR\nVAR_OUTPUT\nEND_VAR\nVAR\nEND_VAR\n')
    if kind == 'FUNCTION':
        return f'FUNCTION {name} : {return_type or "BOOL"}\n' + (decl_from_vars(variables) if variables else
                                                               'VAR_INPUT\nEND_VAR\nVAR\nEND_VAR\n')
    if kind == 'GVL':
        vs = [dict(v, scope=v.get('scope') if (v.get('scope') or '').upper().startswith('VAR_GLOBAL') else 'VAR_GLOBAL')
              for v in (variables or [])]
        return "{attribute 'qualified_only'}\n" + (decl_from_vars(vs) if vs else 'VAR_GLOBAL\nEND_VAR\n')
    if kind == 'PARAMETER_LIST':
        vs = [dict(v, scope='VAR_GLOBAL CONSTANT') for v in variables or []]
        return "{attribute 'qualified_only'}\n" + (decl_from_vars(vs) if vs else 'VAR_GLOBAL CONSTANT\nEND_VAR\n')
    if kind in ('STRUCT', 'UNION'):
        body = decl_from_vars([dict(v, scope='VAR') for v in variables or []])
        body = '\n'.join(body.splitlines()[1:-1]) + '\n' if body else ''
        return f'TYPE {name}{ext} :\n{kind}\n{body}END_{kind}\nEND_TYPE\n'
    if kind == 'ENUM':
        items = []
        for v in variables or [{'name': 'eIdle', 'init': 0}]:
            if not st.valid_ident(v.get('name', '')):
                raise c.ToolError('INVALID_ARGS', '枚举成员名不合法：' + str(v.get('name')))
            init = v.get('init')
            if init not in (None, '') and not re.fullmatch(r'-?\d+|16#[0-9A-Fa-f]+', str(init)):
                raise c.ToolError('INVALID_ARGS', '枚举值只能是整数：' + str(init))
            items.append(f'\t{v["name"]}' + (f' := {init}' if init not in (None, '') else ''))
        return ("{attribute 'qualified_only'}\n{attribute 'strict'}\n" + f'TYPE {name} :\n(\n' + ',\n'.join(items)
                + f'\n){" " + base_type if base_type else ""};\nEND_TYPE\n')
    if kind == 'ALIAS':
        return f'TYPE {name} : {base_type or "INT"};\nEND_TYPE\n'
    if kind == 'INTERFACE':
        return f'INTERFACE {name}{" EXTENDS " + extends if extends else ""}\n'
    raise c.ToolError('INVALID_ARGS', '不支持的类型：' + kind)


def build(kind, name, declaration, implementation='', methods=()):
    kind = kind.upper()
    if kind not in KINDS:
        raise c.ToolError('INVALID_ARGS', 'kind 取值：' + '/'.join(KINDS))
    tag, ext = KINDS[kind]
    lines = ['<?xml version="1.0" encoding="utf-8"?>',
             f'<TcPlcObject Version="1.1.0.1" ProductVersion="{PRODUCT}">']
    special = ' SpecialFunc="None"' if tag == 'POU' else ' ParameterList="True"' if kind == 'PARAMETER_LIST' else ''
    lines.append(f'  <{tag} Name="{name}" Id="{guid()}"{special}>')
    lines.append(f'    <Declaration>{cdata(declaration)}</Declaration>')
    if tag == 'POU':
        lines += ['    <Implementation>', f'      <ST>{cdata(implementation)}</ST>', '    </Implementation>']
    for m in methods:
        lines += child_xml(m['kind'], m['name'], m.get('declaration', ''), m.get('implementation', ''), '    ')
    lines += [f'  </{tag}>', '</TcPlcObject>']
    text = '\n'.join(lines) + '\n'
    parse(text)
    return name + ext, text


def child_xml(kind, name, declaration, implementation, indent='    ', interface=False):
    """interface: members of an interface have declarations only; an accessor whose body is None does not exist."""
    kind = kind.upper()
    if interface and kind == 'METHOD':
        return [f'{indent}<Method Name="{name}" Id="{guid()}">', f'{indent}  <Declaration>{cdata(declaration)}</Declaration>', f'{indent}</Method>']
    if interface and kind == 'PROPERTY':
        out = [f'{indent}<Property Name="{name}" Id="{guid()}">', f'{indent}  <Declaration>{cdata(declaration)}</Declaration>']
        for acc, body in zip(('Get', 'Set'), implementation):
            if body is not None:
                out += [f'{indent}  <{acc} Name="{acc}" Id="{guid()}">', f'{indent}    <Declaration>{cdata("")}</Declaration>', f'{indent}  </{acc}>']
        return out + [f'{indent}</Property>']
    if kind == 'METHOD':
        return [f'{indent}<Method Name="{name}" Id="{guid()}">',
                f'{indent}  <Declaration>{cdata(declaration)}</Declaration>',
                f'{indent}  <Implementation>', f'{indent}    <ST>{cdata(implementation)}</ST>',
                f'{indent}  </Implementation>', f'{indent}</Method>']
    if kind in ('ACTION', 'TRANSITION'):
        tag = kind.capitalize()
        return [f'{indent}<{tag} Name="{name}" Id="{guid()}">', f'{indent}  <Implementation>',
                f'{indent}    <ST>{cdata(implementation)}</ST>', f'{indent}  </Implementation>', f'{indent}</{tag}>']
    if kind == 'PROPERTY':
        get_impl, set_impl = implementation if isinstance(implementation, tuple) else (implementation, None)
        out = [f'{indent}<Property Name="{name}" Id="{guid()}">', f'{indent}  <Declaration>{cdata(declaration)}</Declaration>']
        for acc, body in (('Get', get_impl), ('Set', set_impl)):
            if body is None:
                continue
            out += [f'{indent}  <{acc} Name="{acc}" Id="{guid()}">', f'{indent}    <Declaration>{cdata("VAR" + chr(10) + "END_VAR" + chr(10))}</Declaration>',
                    f'{indent}    <Implementation>', f'{indent}      <ST>{cdata(body)}</ST>', f'{indent}    </Implementation>',
                    f'{indent}  </{acc}>']
        return out + [f'{indent}</Property>']
    raise c.ToolError('INVALID_ARGS', '只支持添加 METHOD、ACTION、PROPERTY 或 TRANSITION')


# ------------------------------------------------------------------ textual edits
def _top_region(text):
    m = re.search(r'<(POU|GVL|DUT|Itf)\s[^>]*>', text)
    if not m:
        raise c.ToolError('PARSE_ERROR', '找不到 POU/GVL/DUT/Itf 元素')
    tag = m[1]
    end = text.find(f'</{tag}>', m.end())
    stop = end
    for s in CHILD_START:
        i = text.find(s, m.end(), end)
        if i != -1:
            stop = min(stop, i)
    return tag, m.end(), stop, end


def _child_region(text, kind, name, accessor=None):
    tag = {'METHOD': 'Method', 'ACTION': 'Action', 'PROPERTY': 'Property', 'TRANSITION': 'Transition'}[kind]
    m = re.search(r'<' + tag + r'\s+Name="(?i:' + re.escape(name) + r')"[^>]*>', text)
    if not m:
        raise c.ToolError('OBJECT_NOT_FOUND', f'找不到 {kind} {name}', '用 plc_read 查看对象包含的方法和动作')
    end = text.find(f'</{tag}>', m.end())
    if end == -1:
        raise c.ToolError('PARSE_ERROR', f'{kind} {name} 没有结束标签')
    if accessor:
        a = re.search(r'<' + accessor + r'\s[^>]*>', text[m.end():end])
        if not a:
            raise c.ToolError('OBJECT_NOT_FOUND', f'属性 {name} 没有 {accessor}')
        s = m.end() + a.end()
        return s, text.find(f'</{accessor}>', s)
    stop = end
    for s in ('<Get ', '<Set '):
        i = text.find(s, m.end(), end)
        if i != -1:
            stop = min(stop, i)
    return m.end(), stop


def _replace_element(text, start, stop, element, new_inner):
    m = re.compile(r'<' + element + r'(\s*/>|>)').search(text, start, stop)
    if not m:
        return None
    if m[1].strip() == '/>':
        return text[:m.start()] + f'<{element}>{cdata(new_inner)}</{element}>' + text[m.end():]
    close = text.find(f'</{element}>', m.end(), stop)
    if close == -1:
        raise c.ToolError('PARSE_ERROR', f'{element} 没有结束标签')
    return text[:m.end()] + cdata(new_inner) + text[close:]


def set_code(text, declaration=None, implementation=None, child_kind=None, child_name=None, accessor=None):
    if child_kind:
        start, stop = _child_region(text, child_kind.upper(), child_name, accessor)
        label = child_name if not accessor else f'{child_name}.{accessor}'
    else:
        tag, start, stop, _ = _top_region(text)
        label = None
    if declaration is not None:
        new = _replace_element(text, start, stop, 'Declaration', declaration)
        if new is None:
            raise c.ToolError('OBJECT_NOT_FOUND', '该对象没有声明区')
        delta = len(new) - len(text)
        text, stop = new, stop + delta
    if implementation is not None:
        im = re.compile(r'<Implementation>').search(text, start, stop)
        if not im:
            raise c.ToolError('OBJECT_NOT_FOUND', '该对象没有实现区（GVL/DUT 只有声明）')
        im_end = text.find('</Implementation>', im.end())
        if not re.compile(r'<ST(\s*/>|>)').search(text, im.end(), im_end):
            raise c.ToolError('UNSUPPORTED', '实现不是 ST 语言（FBD/LD/SFC/CFC），不能用文本修改',
                              '在 XAE 中手动修改，或新建 ST 方法')
        text = _replace_element(text, im.end(), im_end, 'ST', implementation)
    obj = parse(text)
    name = obj['name'] if label is None else f'{obj["name"]}.{label.split(".")[0]}'
    return drop_lineids(text, name)


def drop_lineids(text, name):
    pat = re.compile(r'[ \t]*<LineIds Name="' + re.escape(name) + r'">.*?</LineIds>\r?\n?', re.S)
    return pat.sub('', text)


def add_child(text, kind, name, declaration, implementation):
    obj = parse(text)
    if obj['tag'] not in ('POU', 'Itf'):
        raise c.ToolError('UNSUPPORTED', '只有 POU（程序/功能块）和接口可以添加方法')
    if any(ch['name'].lower() == name.lower() for ch in obj['children']):
        raise c.ToolError('OBJECT_EXISTS', f'已存在同名成员 {name}', '换名字，或用 plc_update_code 修改')
    nl = '\r\n' if '\r\n' in text else '\n'
    tag, start, stop, end = _top_region(text)
    li = text.find('<LineIds ', start, end)
    pos = li if li != -1 else end
    line_start = text.rfind('\n', 0, pos) + 1
    if text[line_start:pos].strip() == '':
        pos = line_start
    itf = obj['tag'] == 'Itf'
    if itf and kind.upper() not in ('METHOD', 'PROPERTY'):
        raise c.ToolError('UNSUPPORTED', '接口只有方法和属性')
    block = child_xml(kind, name, declaration, implementation if isinstance(implementation, tuple) else (implementation or ''), '    ', itf)
    snippet = nl.join(block) + nl
    if pos == end:
        snippet = nl + snippet
    new = text[:pos] + snippet + text[pos:]
    parse(new)
    return new
