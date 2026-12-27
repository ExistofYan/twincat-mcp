"""TwinCAT .plcproj (MSBuild) reading and minimal textual edits."""
import re
from xml.sax.saxutils import escape, unescape
import common as c
from lib import pragmas
from lib.tcobj import tree, local


def info(text):
    root = tree(text)
    out = {'name': None, 'guid': None, 'compiles': [], 'folders': [], 'libraries': [], 'none': [], 'defines': {}}
    for el in root.iter():
        t = local(el.tag)
        if t == 'Name' and out['name'] is None and el.text:
            out['name'] = el.text.strip()
        elif t == 'ProjectGuid' and el.text:
            out['guid'] = el.text.strip()
        elif t == 'Compile' and el.get('Include'):
            sub = next((x.text for x in el if local(x.tag) == 'SubType'), None)
            out['compiles'].append({'include': el.get('Include'), 'subtype': sub})
        elif t == 'Folder' and el.get('Include'):
            out['folders'].append(el.get('Include'))
        elif t in ('PlaceholderReference', 'LibraryReference', 'PlaceholderResolution') and el.get('Include'):
            res = next((x.text for x in el if local(x.tag) in ('DefaultResolution', 'Resolution')), None)
            out['libraries'].append({'kind': t, 'name': el.get('Include'), 'resolution': res})
        elif t == 'CompilerDefines' and el.text:
            out['defines'].update(pragmas.defines(el.text))
        elif t == 'None' and el.get('Include'):
            out['none'].append(el.get('Include'))
    return out


def _nl(text):
    return '\r\n' if '\r\n' in text else '\n'


def _same(a, b):
    return a.replace('/', '\\').lower() == b.replace('/', '\\').lower()


def has_compile(text, include):
    return any(_same(x['include'], include) for x in info(text)['compiles'])


def add_compile(text, include, folder=None):
    include = include.replace('/', '\\')
    if has_compile(text, include):
        return text
    nl = _nl(text)
    entry = f'    <Compile Include="{escape(include)}">{nl}      <SubType>Code</SubType>{nl}    </Compile>{nl}'
    m = None
    for g in re.finditer(r'<ItemGroup>(.*?)</ItemGroup>', text, re.S):
        if '<Compile ' in g[1]:
            m = g
            break
    if m:
        close = m.end() - len('</ItemGroup>')
        ls = text.rfind('\n', 0, close) + 1
        if text[ls:close].strip() == '':
            close = ls
        text = text[:close] + entry + text[close:]
    else:
        end = text.rfind('</Project>')
        if end == -1:
            raise c.ToolError('PARSE_ERROR', 'plcproj 缺少 </Project>')
        text = text[:end] + f'  <ItemGroup>{nl}{entry}  </ItemGroup>{nl}' + text[end:]
    if folder:
        text = add_folder(text, folder)
    info(text)
    return text


def add_folder(text, folder):
    folder = folder.replace('/', '\\').strip('\\')
    existing = info(text)['folders']
    parts = folder.split('\\')
    nl = _nl(text)
    for i in range(1, len(parts) + 1):
        f = '\\'.join(parts[:i])
        if any(_same(x, f) for x in existing):
            continue
        entry = f'    <Folder Include="{escape(f)}" />{nl}'
        m = None
        for g in re.finditer(r'<ItemGroup>(.*?)</ItemGroup>', text, re.S):
            if '<Folder ' in g[1]:
                m = g
                break
        if m:
            close = m.end() - len('</ItemGroup>')
            ls = text.rfind('\n', 0, close) + 1
            if text[ls:close].strip() == '':
                close = ls
            text = text[:close] + entry + text[close:]
        else:
            end = text.rfind('</Project>')
            text = text[:end] + f'  <ItemGroup>{nl}{entry}  </ItemGroup>{nl}' + text[end:]
        existing.append(f)
    return text


def move_compile(text, old_inc, new_inc, folder=None):
    """The same object in another folder: only its path changes, everything that hangs on the entry stays."""
    text = rename_compile(text, old_inc, new_inc)
    return add_folder(text, folder) if folder else text


def remove_compile(text, include):
    include = include.replace('/', '\\')
    for m in re.finditer(r'[ \t]*<Compile Include="([^"]+)"\s*(?:/>|>.*?</Compile>)[ \t]*\r?\n?', text, re.S):
        if _same(unescape(m[1]), include):
            new = text[:m.start()] + text[m.end():]
            info(new)
            return new
    raise c.ToolError('OBJECT_NOT_FOUND', 'plcproj 中没有该文件：' + include)


def add_library(text, name, version='*', vendor='Beckhoff Automation GmbH'):
    if any(l['name'].lower() == name.lower() for l in info(text)['libraries']):
        raise c.ToolError('OBJECT_EXISTS', '已引用库 ' + name)
    nl = _nl(text)
    entry = (f'    <PlaceholderReference Include="{escape(name)}">{nl}'
             f'      <DefaultResolution>{escape(name)}, {escape(version)} ({escape(vendor)})</DefaultResolution>{nl}'
             f'      <Namespace>{escape(name)}</Namespace>{nl}    </PlaceholderReference>{nl}')
    m = None
    for g in re.finditer(r'<ItemGroup>(.*?)</ItemGroup>', text, re.S):
        if '<PlaceholderReference ' in g[1] or '<LibraryReference ' in g[1]:
            m = g
            break
    if m:
        close = m.end() - len('</ItemGroup>')
        ls = text.rfind('\n', 0, close) + 1
        if text[ls:close].strip() == '':
            close = ls
        text = text[:close] + entry + text[close:]
    else:
        end = text.find('<ProjectExtensions>')
        if end == -1:
            end = text.rfind('</Project>')
        ls = text.rfind('\n', 0, end) + 1
        text = text[:ls] + f'  <ItemGroup>{nl}{entry}  </ItemGroup>{nl}' + text[ls:]
    info(text)
    return text


def remove_library(text, name, version=None):
    """name: 'Tc2_MC2', or a fixed reference as the project writes it ('VisuSymbols,3.5.10.0,System') or only its first part."""
    norm = lambda s: re.sub(r'\s*,\s*', ',', unescape(s)).strip().lower()
    want, hits = norm(name), []
    # A reference without content ends with "/>"; [^<>]* keeps the match inside that one element.
    for m in re.finditer(r'[ \t]*<(PlaceholderReference|LibraryReference|PlaceholderResolution)\s+Include="([^"]+)"[^<>]*?(?:/>|>.*?</\1>)[ \t]*\r?\n?', text, re.S):
        got = norm(m[2])
        if got == want or got.split(',')[0] == want and (version in (None, '*') or m[1] != 'LibraryReference' or got.split(',')[1:2] == [version]):
            hits.append(m)
    refs = [m for m in hits if m[1] != 'PlaceholderResolution']
    if not refs:
        raise c.ToolError('OBJECT_NOT_FOUND', '没有引用库 ' + name, '名称照 action="list" 的写', candidates=[x['name'] for x in info(text)['libraries']])
    if len({norm(m[2]) for m in refs}) > 1:
        raise c.ToolError('AMBIGUOUS', f'{name} 有 {len(refs)} 个引用', '写完整名称，或给出 version', candidates=[unescape(m[2]) for m in refs])
    for m in reversed(hits):
        text = text[:m.start()] + text[m.end():]
    text = re.sub(r'[ \t]*<ItemGroup>\s*</ItemGroup>[ \t]*\r?\n?', '', text)
    info(text)
    return text


def rename_compile(text, old_inc, new_inc):
    old_inc, new_inc = old_inc.replace('/', '\\'), new_inc.replace('/', '\\')
    for m in re.finditer(r'<Compile Include="([^"]+)"', text):
        if _same(unescape(m[1]), old_inc):
            new = text[:m.start(1)] + escape(new_inc) + text[m.end(1):]
            info(new)
            return new
    raise c.ToolError('OBJECT_NOT_FOUND', 'plcproj 中没有该文件：' + old_inc)


# Libraries a visualization needs, as TwinCAT 3.1.4024 registers them. The versions are only the default: the ones installed
# on this computer are used when the repository can be read. VisuSymbols (a picture library) is not needed by any page made
# here and is not installed everywhere; a fixed reference to a missing version keeps XAE from loading the project.
VISU_LIBS = (('System_VisuElemMeter', 'VisuElemMeter, 3.5.13.0 (System)'), ('System_VisuElems', 'VisuElems, 3.5.13.40 (System)'),
             ('System_VisuElemsSpecialControls', 'VisuElemsSpecialControls, 3.5.13.0 (System)'),
             ('System_VisuElemsWinControls', 'VisuElemsWinControls, 3.5.13.20 (System)'),
             ('System_VisuElemTextEditor', 'VisuElemTextEditor, 3.5.13.0 (System)'), ('system_visuinputs', 'visuinputs, 3.5.13.0 (system)'),
             ('System_VisuNativeControl', 'VisuNativeControl, 3.5.13.0 (System)'))


def add_visu_libs(text, installed=None):
    """Add the missing visualization libraries. installed: rows of plclibs.installed(). Returns (text, [names added], [names not installed])."""
    from lib import plclibs
    absent = []
    have = {l['name'].split(',')[0].lower() for l in info(text)['libraries']}
    nl, body, added = _nl(text), '', []
    for name, res in VISU_LIBS:
        if name.lower() in have:
            continue
        base, ver, vendor = plclibs.split(res)
        if installed is not None:
            vers = [r['version'] for r in installed if r['name'].lower() == base.lower()]
            if not vers:
                absent.append(base)
                continue
            if ver not in vers:
                res = f'{base}, {max(vers, key=plclibs.key)} ({vendor})'
        added.append(name)
        body += (f'    <PlaceholderReference Include="{name}">{nl}      <DefaultResolution>{res}</DefaultResolution>{nl}'
                 f'      <Namespace>{res.split(",")[0]}</Namespace>{nl}      <SystemLibrary>true</SystemLibrary>{nl}'
                 f'      <ResolverGuid>2717eb6a-dd07-4c66-8d8d-cacebd7b18ae</ResolverGuid>{nl}    </PlaceholderReference>{nl}')
    if not body:
        return text, [], absent
    m = next((g for g in re.finditer(r'<ItemGroup>(.*?)</ItemGroup>', text, re.S)
              if '<PlaceholderReference ' in g[1] or '<LibraryReference ' in g[1]), None)
    if m:
        at = text.rfind('\n', 0, m.end() - len('</ItemGroup>')) + 1
        text = text[:at] + body + text[at:]
    else:
        end = text.find('<ProjectExtensions>')
        end = text.rfind('</Project>') if end == -1 else end
        at = text.rfind('\n', 0, end) + 1
        text = text[:at] + f'  <ItemGroup>{nl}{body}  </ItemGroup>{nl}' + text[at:]
    info(text)
    return text, added, absent
