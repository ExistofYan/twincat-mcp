"""PLC visualization objects (.TcVIS .TcVMO .TcGTLO .TcTLO .TcIPO): read, build and edit as text.

An element is a list of members [id, value]. The id is the CRC-32 of the property path in the element's
function block (m_StaticPosition.iX -> 1649127785). Default members, type ids and page skeletons in
server/data/ follow files saved by TwinCAT 3.1.4024 (sources: docs/第三方说明.md). Every element that is
not edited keeps its text byte for byte, also those of kinds this module cannot create.
"""
import math, json, re, uuid, zlib
from html import escape as hesc
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
import common as c
from lib import st

DATA = c.ROOT / 'server' / 'data'
NULL_COLOR_VAR = '<toggle/tap variable>'
_fmt = {}


def fmt():
    if not _fmt:
        d = json.loads((DATA / 'visu_format.json').read_text(encoding='utf-8'))
        e = d['elements']
        for name, shape, base in (('RoundedRectangle', 'VISU_ST_ROUNDRECT', 'Rectangle'), ('Ellipse', 'VISU_ST_CIRCLE', 'Rectangle')):
            m = [[i, f'<v n="Value">"{shape}"</v>' if i == 564465120 else v] for i, v in e[base]['members'] if i != 564465120]
            m.append([564465120, f'<v n="Value">"{shape}"</v>'])
            e[name] = dict(e[base], members=m)
        common = [[2812299069, '<v n="Value">4294967295U</v>'], [494569607, '<v n="Value">4278190080U</v>'],
                  [3719097617, '<v n="Value">0</v>'], [2597686782, '<v n="Value">false</v>']]
        single = '<v n="Value" t="Single">%s</v>'
        e['Meter360'] = {'name': 'Meter360', 'fb': 'VisuFbElemMeter360', 'rect': True, 'seen': 0, 'trees': {}, 'members':
                         common + [[1404881523, single % 0], [3837067714, single % 100], [2867424708, single % 20], [440407611, single % 5],
                                   [1500670465, '<v n="Value">"%.1f"</v>'], [3549563837, '<v n="Value">"FIXED"</v>'],
                                   [4062784938, '<v n="Value">"Element-Meter-Meter360-Gray"</v>'], [2216112, '<v n="Value">""</v>']]}
        e['ProgressBar'] = {'name': 'Progressbar', 'fb': 'VisuFbProgressBar', 'rect': True, 'seen': 0, 'trees': {}, 'members':
                            common + [[1975726888, '<v n="Value">0</v>'], [817983658, '<v n="Value">100</v>'], [397264524, '<v n="Value">""</v>']]}
        _fmt.update(d)
    return _fmt


# ------------------------------------------------------------------ properties
X, Y, W, H, CX, CY = 1649127785, 357335551, 2422045748, 2134141914, 550940142, 1473355128
TEXT, TEXT_ID, TIP, TIP_ID, UNIT, UNIT_ID = 390574330, 823443203, 571893170, 3438453433, 518627256, 2750573338
FRAME_TREE, FRAME_REF, LINE_TREE = 363316305, 2473092364, 1051212449
VALUE_MEMBER = {}
for _t in ('Lamp', 'PushSwitch', 'PushSwitchLed', 'DipSwitch', 'PowerSwitch', 'RockerSwitch', 'RotarySwitch', 'Checkbox'):
    VALUE_MEMBER[_t] = 743958181
for _t in ('Slider', 'SpinControl', 'ComboBoxInteger', 'ProgressBar', 'RadioButton'):
    VALUE_MEMBER[_t] = 397264524
for _t in ('Bar', 'Meter180', 'Meter360', 'Meter90', 'Meter'):
    VALUE_MEMBER[_t] = 2216112
BOOL_VALUE = {t for t, i in VALUE_MEMBER.items() if i == 743958181}

# name -> (member id, kind, creatable types or None for all, what it is)
_SHAPES = ('Rectangle', 'RoundedRectangle', 'Ellipse')
_TEXTED = _SHAPES + ('Button', 'TextField', 'Image', 'Frame')
_SCALED = ('Slider', 'Bar', 'Meter180', 'Meter360')
PROPS = {
    'text': (TEXT, 'text', _TEXTED + ('Label', 'GroupBox', 'Checkbox'), '静态文字；含 %s/%d/%.2f 时显示 text_variable 的值'),
    'tooltip': (TIP, 'text', None, '鼠标提示'),
    'text_variable': (2477733581, 'expr', _TEXTED, '文字占位符要显示的变量'),
    'fill_color': (2812299069, 'color', _SHAPES + ('TextField', 'Image', 'Frame', 'Line'), '填充色'),
    'frame_color': (494569607, 'color', _SHAPES + ('TextField', 'Image', 'Frame', 'Line'), '边框色'),
    'alarm_color': (493260384, 'color', _SHAPES + ('TextField', 'Image', 'Frame'), 'color_variable 为 TRUE 时的填充色'),
    'alarm_frame_color': (135947015, 'color', _SHAPES + ('TextField', 'Image', 'Frame'), 'color_variable 为 TRUE 时的边框色'),
    'color_variable': (1999528970, 'expr', _SHAPES + ('TextField', 'Button', 'Image', 'Frame'), '切换到报警色的 BOOL 变量'),
    'fill_color_variable': (401380312, 'expr', _SHAPES + ('TextField',), '填充色变量（DWORD，16#AARRGGBB）'),
    'frame_color_variable': (3450524324, 'expr', _SHAPES + ('TextField',), '边框色变量（DWORD）'),
    'text_color_variable': (55702900, 'expr', _SHAPES + ('TextField', 'Button'), '文字颜色变量（DWORD）'),
    'button_color': (2341735680, 'color', ('Button',), '按钮颜色'),
    'button_alarm_color': (438423234, 'color', ('Button',), 'color_variable 为 TRUE 时的按钮颜色'),
    'line_color': (2341735680, 'color', ('Line',), '线条颜色'),
    'line_width': (2678395525, 'uint', _SHAPES + ('Line', 'TextField', 'Frame'), '线宽'),
    'h_align': (2340015797, 'enum:LEFT,HCENTER,RIGHT', _TEXTED + ('Label',), '水平对齐'),
    'v_align': (2565699834, 'enum:TOP,VCENTER,BOTTOM', _TEXTED + ('Label',), '垂直对齐'),
    'text_format': (4134387352, 'enum:NONE,ELLIPSIS,LINEBREAK', _TEXTED + ('Label',), '文字过长时的处理'),
    'hide_variable': (2880254039, 'expr', None, '为 TRUE 时隐藏元素'),
    'disable_variable': (2496894244, 'expr', tuple(VALUE_MEMBER) + _TEXTED, '为 TRUE 时不接受输入'),
    'move_x_variable': (3560616238, 'expr', _SHAPES + ('Image', 'Frame', 'Line'), '水平移动量（像素）'),
    'move_y_variable': (2738717112, 'expr', _SHAPES + ('Image', 'Frame', 'Line'), '垂直移动量（像素）'),
    'rotation_variable': (2858320360, 'expr', _SHAPES + ('Image', 'Line'), '旋转角度变量'),
    'angle': (3719097617, 'int', _SHAPES + ('Image',), '静态角度'),
    'style': (4062784938, 'style', tuple(BOOL_VALUE - {'Checkbox'}) + ('Bar', 'Meter180', 'Meter360'), '控件颜色，如 Lamp 的 Yellow/Red/Green/Blue/Gray'),
    'mode': (1931512087, 'enum:TOGGLE,TAP', ('PushSwitch', 'PushSwitchLed', 'DipSwitch', 'PowerSwitch', 'RockerSwitch', 'RotarySwitch'), '开关按下保持 TOGGLE 或点动 TAP'),
    'scale_start': (1404881523, 'single', _SCALED, '刻度起点'),
    'scale_end': (3837067714, 'single', _SCALED, '刻度终点'),
    'main_tick': (2867424708, 'single', _SCALED, '主刻度间隔'),
    'sub_tick': (440407611, 'single', _SCALED, '子刻度间隔'),
    'unit': (UNIT, 'text', ('Bar', 'Meter180', 'Meter360'), '单位'),
    'image': (3332245745, 'str', ('Image',), '图片，格式 图片池名.图片Id'),
    'image_scaling': (3549563837, 'enum:FIXED,ISOTROPIC,ANISOTROPIC', ('Image', 'Frame'), '缩放方式'),
    'text_list': (2114174855, 'str', ('ComboBoxInteger',), '下拉框内容所用文本列表的名称'),
}
BY_TYPE = {     # same friendly name, other member
    'format': {'Bar': (1500670465, 'text'), 'Meter180': (1500670465, 'text'), 'Meter360': (1500670465, 'text'),
               'Slider': (2985826283, 'text'), 'SpinControl': (1134531926, 'text')},
    'min': {'SpinControl': (576042468, 'expr'), 'ProgressBar': (1975726888, 'int')},
    'max': {'SpinControl': (651134158, 'expr'), 'ProgressBar': (817983658, 'int')},
    'step': {'SpinControl': (1653691745, 'expr')},
}
EXPR_IDS = {v[0]: k for k, v in PROPS.items() if v[1] == 'expr'}
EXPR_IDS.update({743958181: 'variable', 397264524: 'variable', 2216112: 'variable', 3774423699: 'text_index_variable',
                 1647042231: 'color_variable', 576042468: 'min', 651134158: 'max', 1653691745: 'step'})
BOOL_EXPR = {743958181, 1999528970, 1647042231, 2880254039, 2496894244}
API_NAME = {'Textfield': 'TextField', 'Lamp1': 'Lamp', 'BarDisplayImage': 'Bar', 'Progressbar': 'ProgressBar',
            'Rounded Rectangle': 'RoundedRectangle'}
FB_NAME = {}


def types():
    return fmt()['elements']


def api_type(name, fb, shape=None):
    if fb.upper() == 'VISUFBELEMSIMPLE':
        return {'VISU_ST_ROUNDRECT': 'RoundedRectangle', 'VISU_ST_CIRCLE': 'Ellipse'}.get(shape, 'Rectangle')
    if not FB_NAME:
        FB_NAME.update({v['fb'].upper(): k for k, v in types().items() if v['fb'] != 'VisuFbElemSimple'})
    return FB_NAME.get(fb.upper()) or API_NAME.get(name, name or fb)


def prop(type_, name):
    """(member id, kind) of a friendly property for this element type, or None."""
    if name == 'variable':
        i = VALUE_MEMBER.get(type_)
        return (i, 'expr') if i else None
    if name in BY_TYPE:
        return BY_TYPE[name].get(type_)
    p = PROPS.get(name)
    if p and (p[2] is None or type_ in p[2]):
        if name == 'color_variable' and type_ == 'Button':
            return 1647042231, 'expr'
        return p[0], p[1]
    return None


def props_of(type_):
    out = {}
    if type_ in VALUE_MEMBER:
        out['variable'] = '绑定的 BOOL 变量' if type_ in BOOL_VALUE else '绑定的数值变量'
    for n, p in PROPS.items():
        if prop(type_, n):
            out[n] = p[3]
    for n, d in BY_TYPE.items():
        if type_ in d:
            out[n] = {'format': '数值格式，如 %.1f', 'min': '最小值', 'max': '最大值', 'step': '步长'}[n]
    if type_ == 'Frame':
        out['visu'] = '框架中显示的画面名'
        out['params'] = '传给该画面接口变量的表达式，如 {"stAxis": "GVL.stAxis1"}'
    if type_ == 'Line':
        out['x2/y2'] = '终点（起点用 x/y；不给 width/height）'
    if type_ not in ('Frame', 'GroupBox', 'Label'):
        out['actions'] = '鼠标动作列表，写法见返回的 actions'
    if type_ in _TEXTED:
        out['tap_variable / toggle_variable'] = '按住为 TRUE / 每次点击取反的 BOOL 变量'
        out['font_size / font_name / bold / text_color'] = '字体'
    if type_ == 'Label':
        out['font_size / font_name / bold / text_color'] = '字体'
    return out


# ------------------------------------------------------------------ values
def color(v):
    """'#RRGGBB' or '#AARRGGBB' -> unsigned ARGB."""
    m = re.fullmatch(r'#?([0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})', str(v or ''))
    if not m:
        raise c.ToolError('INVALID_ARGS', f'颜色格式不对：{v}', '用 #RRGGBB，如 #FF0000；或 #AARRGGBB')
    return int(m[1] if len(m[1]) == 8 else 'FF' + m[1], 16)


def _color_name(n):
    n &= 0xFFFFFFFF
    return '#%06X' % (n & 0xFFFFFF) if n >> 24 == 0xFF else '#%08X' % n


def quoted(s):
    return '"' + escape(str(s)) + '"'


def valid_expr(s):
    """A variable path or a short ST expression that fits on one line."""
    s = str(s).strip()
    if len(s) > 240 or re.search(r'[\r\n;{}]|:=|\(\*|//', s) or '<' in s and not re.search(r'\s<=?\s', s):
        raise c.ToolError('INVALID_ARGS', '表达式不能用于画面：' + s[:80], '写变量路径如 MAIN.bRun，或简单表达式如 NOT MAIN.bRun')
    return s


def value_xml(kind, v, type_=None):
    if kind in ('text', 'str'):
        return f'<v n="Value">{quoted(v)}</v>'
    if kind == 'expr':
        return f'<v n="Value">{quoted(valid_expr(v))}</v>'
    if kind == 'color':
        return f'<l n="Value" t="ArrayList" cet="UInt32"><v>{color(v)}</v></l>'
    if kind == 'uint':
        return f'<v n="Value">{max(0, int(v))}U</v>'
    if kind == 'int':
        return f'<v n="Value">{int(v)}</v>'
    if kind == 'single':
        return f'<v n="Value" t="Single">{float(v):.9g}</v>'
    if kind == 'style':
        base = types()[type_]['members']
        old = next(x for i, x in base if i == 4062784938)
        cur = re.search(r'>"([^"]*)"<', old)[1]
        s = str(v).strip().capitalize() if '-' not in str(v) else str(v)
        if '-' not in s:
            s = cur.rsplit('-', 1)[0] + '-' + s
        if not re.fullmatch(r'[\w\-]{3,80}', s):
            raise c.ToolError('INVALID_ARGS', '控件样式不对：' + str(v))
        return f'<v n="Value">"{s}"</v>'
    if kind.startswith('enum:'):
        opts = kind[5:].split(',')
        s = str(v).upper()
        s = {'CENTER': 'HCENTER' if 'HCENTER' in opts else 'VCENTER'}.get(s, s)
        if s not in opts:
            raise c.ToolError('INVALID_ARGS', f'取值 {v} 不可用', '可用：' + ' / '.join(opts))
        return f'<v n="Value">"{s}"</v>'
    raise ValueError(kind)


CJK = re.compile('[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]')
GB2312 = 134                    # script (character set) of a font, as Windows numbers it; 0 is Western


def font_xml(size=None, name=None, bold=None, text_color=None, old=None, script=None):
    d = {'FontStyle': 0, 'ExplicitColor': -16777216, 'FontName': 'Arial', 'FontSize': 12, 'ScriptIdentification': 0}
    named = None
    if old is not None:
        for k in d:
            m = re.search(rf'<v n="{k}"[^>]*>([^<]*)</v>', old)
            if m:
                d[k] = m[1].strip('"') if k == 'FontName' else int(m[1])
        named = re.search(r'<o n="NamedColor".*?</o>', old, re.S)
    if script is not None:
        d['ScriptIdentification'] = script
    if size:
        d['FontSize'] = int(size)
    if name:
        d['FontName'] = str(name)
    if bold is not None:
        d['FontStyle'] = (d['FontStyle'] | 1) if bold else (d['FontStyle'] & ~1)
    if text_color:
        n = color(text_color)
        d['ExplicitColor'], named = n - (1 << 32) if n >> 31 else n, None
    return ('<l n="Value" t="ArrayList" cet="FontDescription"><o>'
            f'<v n="FontStyle">{d["FontStyle"]}</v><v n="AdditionalFontStyle" t="UInt16">0</v><v n="ExplicitColor">{d["ExplicitColor"]}</v>'
            f'<v n="FontName">{quoted(d["FontName"])}</v><v n="FontSize">{d["FontSize"]}</v><v n="ScriptIdentification">{d["ScriptIdentification"]}</v>'
            f'<v n="DoubleFontSize" t="Double">0</v>{named[0] if named else "<n n=" + chr(34) + "NamedColor" + chr(34) + " />"}</o></l>')


# ------------------------------------------------------------------ pretty printing in the archive's own layout
_KEEP = re.compile(r'(<[^<>]*>)([^<]*)')


def pretty(xml, indent):
    """One tag per line, two blanks per level, leaves on one line."""
    out, level = [], 0
    pad = lambda: '\n' + ' ' * (indent + 2 * level)
    toks = _KEEP.findall(xml)
    i = 0
    while i < len(toks):
        tag, text = toks[i]
        if tag.startswith('</'):
            level -= 1
            out.append(pad() + tag)
        elif tag.endswith('/>'):
            out.append(pad() + tag)
        elif i + 1 < len(toks) and toks[i + 1][0].startswith('</'):
            out.append(pad() + tag + text + toks[i + 1][0])
            i += 1
        else:
            out.append(pad() + tag)
            level += 1
        i += 1
    return ''.join(out)[1:]


# ------------------------------------------------------------------ input actions
EVENTS = ('OnMouseClick', 'OnMouseDown', 'OnMouseUp', 'OnMouseEnter', 'OnMouseLeave', 'OnDialogClosed')
ACTIONS = {
    'open_visu': '切换到画面 visu',
    'write': '弹出输入框写变量：variable（省略时写元素自己的 text_variable），可给 min/max/password，input 为 Numpad 或 Default；说明文字写在控件的 tooltip',
    'toggle': '取反 BOOL 变量 variable',
    'st': '执行一段 ST 代码 code',
    'language': '切换语言 language',
}


def action_xml(a):
    k = a.get('action')
    if k == 'open_visu':
        return 'ChangeVisuInputAction', ('<v n="AssignExpr">""</v><n n="Assign" />'
                                         f'<v n="Assign33">{quoted(ident(a.get("visu")))}</v><v n="Type" t="ChangeVisuType">Assignment</v>')
    if k == 'write':
        var = a.get('variable')
        kind = {'numpad': 'VisuDialogs.Numpad', 'keypad': 'VisuDialogs.Keypad'}.get(str(a.get('input') or 'default').lower(), 'Default')
        s = lambda n: quoted(valid_expr(a[n])) if a.get(n) not in (None, '') else '""'
        return 'InputBoxInputAction', (
            f'<v n="InputBoxVariable">{s("variable")}</v><v n="InputType">"{kind}"</v><v n="InputBoxMin">{s("min")}</v>'
            f'<v n="InputBoxMax">{s("max")}</v><v n="InputBoxDialogTitle">{_title(a)}</v><v n="Password">{"true" if a.get("password") else "false"}</v>'
            f'<v n="UseTextOutputVariable">{"false" if var else "true"}</v><v n="TextOutputVariableInitialized">true</v>'
            '<v n="OtherVarConversion">""</v><v n="Format">""</v>'
            '<v n="DialogPosition" t="DialogPositionSetting">UseGlobalSetting</v><v n="DialogXPos">""</v><v n="DialogYPos">""</v>')
    if k == 'toggle':
        return 'ToggleVarInputAction', f'<v n="ToggleVariable">{quoted(valid_expr(a.get("variable") or ""))}</v><n n="Error" />'
    if k == 'st':
        code = str(a.get('code') or '').strip()
        if not code:
            raise c.ToolError('INVALID_ARGS', 'st 动作缺少 code')
        return 'STSnippetInputAction', f'<v n="STSnippet">{quoted(code)}</v>'
    if k == 'language':
        return 'ChangeLanguageInputAction', f'<v n="ChangeLanguage">{quoted(a.get("language") or "")}</v>'
    raise c.ToolError('INVALID_ARGS', f'未知动作 {k}', '可用：' + ' / '.join(ACTIONS))


def _title(a):
    t = a.get('title')
    return '""' if not t else quoted(str(t).strip() if words_of(t) is None else literal(t))


def words_of(t):
    """The words of a title that is plain text, with or without its quotes; None when it is a variable (with a dot) or a function call."""
    t = str(t).strip()
    if re.fullmatch(r"'(\$.|[^'$])*'", t):
        return t[1:-1].replace("$'", "'").replace('$$', '$')
    return None if re.fullmatch(r'\w+(\[[^\]]*\])?(\.\w+(\[[^\]]*\])?)+|[A-Za-z_]\w*\(.*\)', t, re.A) else t


def _describe(el, spec):
    """What an input is for belongs into the tooltip of the element; the title of the input box stays empty unless it is a variable."""
    words, acts = [], []
    for a in spec['actions']:
        if a.get('action') == 'write' and a.get('title') and (t := words_of(a['title'])) is not None:
            words.append(t)
            a = {k: v for k, v in a.items() if k != 'title'}
        acts.append(a)
    spec = dict(spec, actions=acts)
    if words and not spec.get('tooltip') and not el.get(TIP) and prop(el.type, 'tooltip'):
        spec['tooltip'] = '；'.join(dict.fromkeys(words))
    return spec


def literal(t):
    """A text where XAE expects an expression, such as the title of an input box: without the quotes XAE says 无效的表达式配置."""
    t = str(t)
    if re.fullmatch(r"'(\$.|[^'$])*'", t):
        return t
    return "'" + t.replace('$', '$$').replace("'", "$'") + "'"


def ident(s):
    if not re.fullmatch(r'[A-Za-z_]\w{0,80}(\.[A-Za-z_]\w{0,80})?', str(s or '')):
        raise c.ToolError('INVALID_ARGS', f'画面名不合法：{s}')
    return s


def actions_xml(actions):
    """The VisualElementInputActions table."""
    if not actions:
        return '<d n="VisualElementInputActions" t="Hashtable" />', set()
    groups, used = {}, set()
    for a in actions:
        ev = a.get('event') or 'OnMouseClick'
        if ev not in EVENTS:
            raise c.ToolError('INVALID_ARGS', '未知事件 ' + str(ev), '可用：' + ' / '.join(EVENTS))
        t, body = action_xml(a)
        used.add(t)
        groups.setdefault(ev, []).append((t, body))
    kinds, body = set(), ''
    for ev, items in groups.items():
        ts = {t for t, _ in items}
        body += f'<v>{ev}</v>'
        if len(ts) == 1:
            t = ts.pop()
            kinds.add(t)
            body += f'<a cet="{t}">' + ''.join(f'<o>{b}</o>' for _, b in items) + '</a>'
        else:
            kinds.add('IInputAction')
            used.add('IInputAction')
            body += '<a et="IInputAction">' + ''.join(f'<o t="{t}">{b}</o>' for t, b in items) + '</a>'
    cvt = f' cvt="{kinds.pop()}[]"' if len(kinds) == 1 else ''
    if 'InputBoxInputAction' in used:
        used.add('DialogPositionSetting')
    if 'ChangeVisuInputAction' in used:
        used.add('ChangeVisuType')
    return f'<d n="VisualElementInputActions" t="Hashtable" ckt="String"{cvt}>{body}</d>', used


def inputs_xml(tap=None, toggle=None):
    items = [('Tap', 'tapping', tap), ('Toggle', 'toggling', toggle)]
    body = ''.join(
        '<o><n n="DescriptionTree" /><o n="VisualElemMemberList" t="VisualElemMemberList">'
        '<l n="VisualElemMemberList" t="VisualElemMemberCollection" cet="VisualElemMember"><o><v n="Id">1186196937L</v>'
        f'<v n="Value">{quoted(valid_expr(v))}</v></o></l></o><v n="SignatureName">"Visu_{n}Input"</v><v n="Name">"{n}"</v>'
        f'<v n="Description">"Configure the {d} of a Boolean variable"</v></o>' for n, d, v in items if v)
    return f'<a n="ConfiguredComplexInputs" cet="ComplexInput">{body}</a>' if body else '<a n="ConfiguredComplexInputs" et="ComplexInput" />'


# ------------------------------------------------------------------ frame references
_CLASS = {'BOOL': 'Bool', 'BIT': 'Bit', 'BYTE': 'Byte', 'WORD': 'Word', 'DWORD': 'DWord', 'LWORD': 'LWord', 'SINT': 'SInt', 'INT': 'Int',
          'DINT': 'DInt', 'LINT': 'LInt', 'USINT': 'USInt', 'UINT': 'UInt', 'UDINT': 'UDInt', 'ULINT': 'ULInt', 'REAL': 'Real',
          'LREAL': 'LReal', 'TIME': 'Time', 'DATE': 'Date', 'DT': 'DateAndTime', 'TOD': 'TimeOfDay'}


def param_id(name):
    return zlib.crc32(('m_References.pReferences.[0].' + name).encode())


def _param_node(v, value):
    t = v['type'].strip()
    up = t.upper()
    if v['scope'] == 'VAR_IN_OUT':
        flags, cls = 2, 'Reference'
    else:
        flags, cls = 1, _CLASS.get(up) or ('String' if up.startswith('STRING') else 'Array' if up.startswith('ARRAY') else 'Userdef')
    val = f'<v n="BasicTypeNodeValue">{quoted(valid_expr(value))}</v>' if value is not None else '<n n="BasicTypeNodeValue" />'
    return (f'<o><v n="Flags">{flags}L</v>{val}<v n="BasicTypeNodeAcceptsExpression">true</v><n n="BasicTypeNodeFastAccess" />'
            '<a n="BasicTypeNodeEnumValues" et="String" /><n n="EnumValueDisplayTextIds" /><n n="EnumValueVisibilityAttributeValues" />'
            '<n n="EnumValueLibraryId" /><n n="DynamicEnumMemberVisibilityCheckerTypeGuid" /><l n="TypeNodeChildren" t="ArrayList" />'
            f'<o n="TypeNodeType" t="TypeNodeType"><v n="TypeClass" t="TypeClass">{cls}</v><v n="QualifiedName">{quoted(t)}</v>'
            f'<v n="Name">{quoted(t)}</v></o><v n="TypeNodeName">{quoted(v["name"])}</v>'
            '<o n="TypeNodeAttributes" t="TypeNodeAttributes2"><v n="AttrFlags">0UL</v><d n="TypeNodeAttributesData" t="CaseInsensitiveHashtable" />'
            '<v n="ConvDone">true</v></o><v n="TypeNodeId" t="Int16">255</v>'
            f'<v n="TypeNodeIdLong">{param_id(v["name"])}L</v><n n="LibraryId" /><n n="DisplayTextId" /><n n="DescriptionTextID" />'
            '<v n="DescriptionUseParent">false</v></o>')


def frame_trees(visu, iface, params):
    """Both reference members of a Frame that shows one page, and one member per interface variable."""
    t = fmt()['elements']['Frame']['trees']
    unknown = [k for k in params if k.upper() not in {v['name'].upper() for v in iface}]
    if unknown:
        raise c.ToolError('INVALID_ARGS', f'画面 {visu} 的接口没有变量 {unknown[0]}', '接口变量：' + (', '.join(v['name'] for v in iface) or '无'))
    val = {k.upper(): v for k, v in params.items()}
    nodes = {True: ''.join(_param_node(v, val.get(v['name'].upper(), '')) for v in iface),
             False: ''.join(_param_node(v, None) for v in iface)}

    def fill(xml, own):
        kids = f'<l n="TypeNodeChildren" t="ArrayList" cet="BasicTypeNode">{nodes[own]}</l>' if iface else '<l n="TypeNodeChildren" t="ArrayList" />'
        m = re.search(r'(<v n="VisNodeRefs33">)"[^"]*"(</v>)<l n="TypeNodeChildren" t="ArrayList" cet="BasicTypeNode">', xml)
        depth, pos = 1, m.end()
        while depth:                               # the matching end of the parameter list
            k = re.compile(r'<(/?)l\b[^<>]*?(/?)>').search(xml, pos)
            depth += -1 if k[1] else 0 if k[2] else 1
            pos = k.end()
        return xml[:m.start()] + m[1] + f'"{ident(visu)}"' + m[2] + kids + xml[pos:]
    mem = [[FRAME_TREE, fill(t[str(FRAME_TREE)], False)], [FRAME_REF, fill(t[str(FRAME_REF)], True)]]
    for v in iface:
        mem.append([param_id(v['name']), value_xml('expr', val.get(v['name'].upper(), ''))])
    info = ('<o n="VisualElementFrameInformation" t="VisualFrameInfo"><l n="ContainedGuids" t="ArrayList" />'
            '<l n="ContainedVisualizations" t="ArrayList" /><a n="ContainedVisualizations33" cet="String">'
            f'<v>{ident(visu)}</v></a></o>')
    return mem, info


# ------------------------------------------------------------------ one element
class Element:
    """Parsed on demand from its text; edits replace single members in that text."""

    def __init__(self, text):
        self.text = text
        self._seen = self._ids = None
        self._load()

    def last_id(self):
        """The largest id in the text, with those of parts inside it."""
        if self._ids is None or self._ids[0] is not self.text:
            self._ids = self.text, max((int(a or b) for a, b in re.findall(r'<v n="VisualElementId">(\d+)<|"GenElemInst_(\d+)"', self.text)), default=0)
        return self._ids[1]

    def _load(self):
        if self._seen == self.text:                 # nothing was changed since it was read
            return
        self._seen = self.text
        self.root = ET.fromstring(self.text.strip())
        self.f = {x.get('n'): x for x in self.root}
        lst = self.f['VisualElemMemberList'].find('l')
        self.members = {}
        for o in (lst if lst is not None else ()):
            d = {x.get('n'): x for x in o}
            if 'Id' in d and 'Value' in d:
                self.members[int(d['Id'].text.rstrip('LU'))] = d['Value']
        s = lambda k: (self.f[k].text or '').strip('"') if k in self.f else ''
        self.name, self.fb, self.identifier = s('VisualElementName'), s('VisualElementTypeName'), s('VisualElementIdentifier')
        self.id = int(self.f['VisualElementId'].text)
        self.type = api_type(self.name, self.fb, self.get(564465120))

    def get(self, i, default=None):
        v = self.members.get(i)
        if v is None:
            return default
        if v.tag == 'v':
            t = v.text or ''
            if t.startswith('"'):
                return t[1:-1]
            if t in ('true', 'false'):
                return t == 'true'
            try:
                return int(t.rstrip('UL')) if re.fullmatch(r'-?\d+U?L?', t) else float(t)
            except ValueError:
                return t
        if v.tag == 'l':
            k, first = v.get('cet'), (v[0] if len(v) else None)
            if first is None:
                return default
            if k == 'UInt32':
                return _color_name(int(first.text.rstrip('U')))
            d = {x.get('n'): x.text for x in first.iter('v')}
            if k == 'NamedStyleColor':
                return {'style': (d.get('CanonicalName') or '').strip('"'), 'color': _color_name(int(d['Color']))}
            if k in ('NamedStyleFont', 'FontDescription'):
                return {'name': (d.get('FontName') or '').strip('"'), 'size': int(d.get('FontSize') or 12),
                        'bold': bool(int(d.get('FontStyle') or 0) & 1), 'color': _color_name(int(d.get('ExplicitColor') or -16777216))}
        return default

    @property
    def rect(self):
        if self.type == 'Line' and self.get(1837598620) is not None:
            a, b, x2, y2 = self.get(1357360684, 0), self.get(669032122, 0), self.get(1837598620, 0), self.get(444643082, 0)
            return min(a, x2), min(b, y2), abs(x2 - a), abs(y2 - b)
        return tuple(int(self.get(i, 0) or 0) for i in (X, Y, W, H))

    def frames(self):
        n = self.f.get('VisualElementFrameInformation')
        return [v.text for a in (n if n is not None else ()) if a.get('n') == 'ContainedVisualizations33' for v in a if v.text]

    def params(self):
        out = {}
        node = self.members.get(FRAME_REF)
        for b in (node.iter() if node is not None else ()):
            d = {x.get('n'): x.text for x in b if x.tag == 'v'}
            if d.get('TypeNodeIdLong') and d.get('TypeNodeId') == '255':
                own = self.get(int(d['TypeNodeIdLong'].rstrip('L')))
                out[d['TypeNodeName'].strip('"')] = own if own is not None else (d.get('BasicTypeNodeValue') or '').strip('"')
        return out

    def inputs(self):
        out = {}
        for o in self.f['ConfiguredComplexInputs']:
            sig = next((x.text.strip('"') for x in o if x.get('n') == 'SignatureName'), '')
            val = next((x.text or '' for x in o.iter('v') if x.get('n') == 'Value'), '')
            out[{'Visu_TapInput': 'tap_variable', 'Visu_ToggleInput': 'toggle_variable'}.get(sig, sig)] = val.strip('"')
        return out

    def actions(self):
        out, ev = [], None
        for x in self.f['VisualElementInputActions']:
            if x.tag == 'v':
                ev = x.text
                continue
            for o in x:
                t = o.get('t') or x.get('cet') or ''
                d = {k.get('n'): (k.text or '').strip('"') for k in o if k.tag == 'v'}
                a = {'event': ev, 'action': {'ChangeVisuInputAction': 'open_visu', 'InputBoxInputAction': 'write', 'ToggleVarInputAction': 'toggle',
                                             'STSnippetInputAction': 'st', 'ChangeLanguageInputAction': 'language'}.get(t, t)}
                for src, dst in (('Assign33', 'visu'), ('InputBoxVariable', 'variable'), ('ToggleVariable', 'variable'), ('STSnippet', 'code'),
                                 ('InputBoxMin', 'min'), ('InputBoxMax', 'max'), ('InputBoxDialogTitle', 'title'), ('ChangeLanguage', 'language')):
                    if d.get(src):
                        a[dst] = d[src]
                if a['action'] == 'write' and d.get('InputType'):
                    a['input'] = d['InputType'].split('.')[-1]
                out.append(a)
        return out

    def describe(self, full=False):
        x, y, w, h = self.rect
        out = {'id': self.id, 'type': self.type, 'x': x, 'y': y, 'width': w, 'height': h}
        if self.type not in types():
            out['editable'] = '只能移动、复制、删除'
        for n in ['variable'] + list(PROPS) + list(BY_TYPE):
            p = prop(self.type, n)
            if not p:
                continue
            v = self.get(p[0])
            if v in (None, '', NULL_COLOR_VAR):
                continue
            if n in ('text', 'tooltip', 'text_variable', 'variable', 'unit', 'image', 'text_list') or p[1] == 'expr' or full:
                out[n] = v
        if self.type in ('Bar', 'Meter180', 'Meter360', 'Slider'):
            out['scale'] = [self.get(1404881523), self.get(3837067714)]
        out.update(self.inputs())
        if self.actions():
            out['actions'] = self.actions()
        if self.frames():
            out['visu'] = self.frames()[0] if len(self.frames()) == 1 else self.frames()
            if self.params():
                out['params'] = self.params()
        if full:
            f = self.get(3729828405)
            if f:
                out['font'] = f
        n = len(re.findall(r'n="VisualElementTypeName"', self.text)) - 1
        if n:
            out['contains'] = n
        return out

    def expressions(self):
        """[(property, expression, wants BOOL)] of everything the page evaluates."""
        out = []
        for i in self.members:
            if i in EXPR_IDS:
                v = self.get(i)
                if isinstance(v, str) and v and v != NULL_COLOR_VAR:
                    out.append((EXPR_IDS[i], v, i in BOOL_EXPR and not (i == 743958181 and self.type not in BOOL_VALUE)))
        out += [(k, v, True) for k, v in self.inputs().items() if v]
        out += [('params.' + k, v, False) for k, v in self.params().items() if v]
        for a in self.actions():
            if a.get('variable'):
                out.append((a['event'], a['variable'], a['action'] == 'toggle'))
        return out

    # ---- editing
    def set_member(self, i, xml):
        self.text = set_member(self.text, i, xml)

    def drop_member(self, i):
        m = _member(self.text, i)
        if m:
            self.text = self.text[:m[0]] + self.text[m[1]:]

    def set_field(self, name, xml):
        """Replace a direct child of the element, e.g. VisualElementInputActions."""
        self.text = _set_child(self.text, name, xml)

    def done(self):
        self._load()
        return self


_TAG = re.compile(r'<(/?)([a-z]\w*)\b[^<>]*?(/?)>')


_SAME = {}


def _same(name):
    if name not in _SAME:
        _SAME[name] = re.compile(rf'<(/?){name}\b[^<>]*?(/?)>')
    return _SAME[name]


def _end(text, start):
    """End of the XML element that starts at start."""
    m = _TAG.search(text, start)
    if m and m[3]:
        return m.end()
    if m and not m[1]:                                   # only tags of the same name can end it
        depth = 1
        for x in _same(m[2]).finditer(text, m.end()):
            depth += -1 if x[1] else 0 if x[2] else 1
            if depth == 0:
                return x.end()
    raise c.ToolError('PARSE_ERROR', '画面文件的 XML 不完整')


def _member_block(text):
    """(start, end) between the tags of the element's own member list."""
    a = text.index('<o n="VisualElemMemberList" t="VisualElemMemberList">')
    if '<a n="ConfiguredComplexInputs" cet=' in text[:a]:           # inputs have member lists of their own
        s = text.index('<a n="ConfiguredComplexInputs"')
        a = text.index('<o n="VisualElemMemberList" t="VisualElemMemberList">', _end(text, s))
    m = re.compile(r'<l n="VisualElemMemberList"[^<>]*>').search(text, a)
    return m.end(), _end(text, m.start()) - len('</l>')


def _member(text, i):
    a, b = _member_block(text)
    m = re.compile(rf'\n[ \t]*<o>\s*<v n="Id">{i}L</v>').search(text, a, b)
    if not m:
        return None
    s = text.index('<o>', m.start())
    return m.start(), _end(text, s)


def set_member(text, i, xml):
    ind = 20
    block = '\n' + pretty(f'<o><v n="Id">{i}L</v>{xml}</o>', ind)
    m = _member(text, i)
    if m:
        return text[:m[0]] + block + text[m[1]:]
    a, b = _member_block(text)
    end = text.rfind('\n', a, b)
    return text[:end] + block + text[end:]


def _set_child(text, name, xml):
    m = re.search(rf'\n {{16}}<\w+ n="{name}"', text)
    if not m:
        raise c.ToolError('PARSE_ERROR', '画面元素缺少 ' + name)
    s = m.start() + 1
    e = _end(text, s)
    return text[:s] + pretty(xml, 16) + text[e:]


# ------------------------------------------------------------------ page
class Page:
    def __init__(self, text):
        t = text.replace('\r\n', '\n')
        if '<Visu ' not in t[:3000] or 't="VisualObject"' not in t:
            raise c.ToolError('PARSE_ERROR', '不是可视化画面文件（.TcVIS）')
        from lib import tcobj
        tcobj.tree(t)
        self.name = re.search(r'<Visu Name="([^"]*)"', t)[1]
        self.guid = re.search(r'<Visu [^>]*Id="\{?([^"}]*)\}?"', t)[1]
        m = re.search(r'\n( *)<l n="VisualElementList" t="VisualElemCollection"[^<>]*?(/?)>', t)
        if not m:
            raise c.ToolError('PARSE_ERROR', '画面文件里没有元素列表')
        self.head, self.elements = t[:m.start() + 1], []
        if m[2]:
            self.tail = t[m.end():]
            return
        pos = m.end()
        while True:
            n = _TAG.search(t, pos)
            if n[1]:
                self.tail = t[n.end():]
                break
            e = _end(t, n.start())
            self.elements.append(Element(' ' * 14 + t[n.start():e]))
            pos = e

    def render(self):
        lst = '            <l n="VisualElementList" t="VisualElemCollection"'
        lst += ' cet="GenericVisualElem">\n' + '\n'.join(e.text for e in self.elements) + '\n            </l>' if self.elements else ' />'
        t = self.head + lst + self.tail
        used = max([e.id for e in self.elements] + [int(m) for e in self.elements for m in re.findall(r'<v n="VisualElementId">(\d+)<', e.text)], default=0)
        gen = max([used] + [int(x) for x in re.findall(r'"GenElemInst_(\d+)"', t)])
        t = re.sub(r'(<v n="UniqueIdGenerator">")(\d+)"', lambda m: m[1] + str(max(int(m[2]), gen + 1)) + '"', t, count=1)
        t = re.sub(r'(<v n="LastUsedIdForIdentifier">)(\d+)', lambda m: m[1] + str(max(int(m[2]), gen)), t, count=1)
        w, h = self.size()
        n = iter((0, 1))
        def size(m):
            k = next(n, None)
            return m[0] if k is None else f'{m[1]}{w + k}{m[2]}{h + k}{m[3]}'
        i = t.rfind('<o n="VisuSizeManager"')
        if i > 0 and self.elements:
            t = t[:i] + re.sub(r'(<v n="Width">)-?\d+(</v>\s*<v n="Height">)-?\d+(</v>)', size, t[i:])
        return self._types(t)

    def _types(self, t):
        """Every type name the text uses must be in its TypeList."""
        i = t.index('<TypeList>')
        body, tail = t[:i], t[i:]
        have = dict(re.findall(r'<Type n="([^"]+)">([^<]*)</Type>', tail))
        need = set(re.findall(r'\s(?:t|et|cet|ckt|cvt)="([^"\[]+)(?:\[\])?"', body)) - {'IInputAction'}      # XAE does not list the interface
        for v, name in (('Int64', r'<v[^>]*>-?\d+L<'), ('UInt32', r'<v[^>]*>\d+U<'), ('UInt64', r'<v[^>]*>\d+UL<'), ('Boolean', '>true<|>false<')):
            if re.search(name, body):
                need.add(v)
        add = []
        for n in sorted(need - set(have)):
            guid = 'System.' + n if n in SYSTEM else TYPES_EXTRA.get(n) or fmt()['types'].get(n)
            if guid is None:
                raise c.ToolError('INTERNAL', '缺少类型定义 ' + n)
            add.append((n, guid))
        if not add:
            return t
        rows = sorted(list(have.items()) + add, key=lambda x: x[0].lower())
        lines = '\n'.join(f'        <Type n="{n}">{g}</Type>' for n, g in rows)
        return body + '<TypeList>\n' + lines + '\n      </TypeList>' + tail[tail.index('</TypeList>') + len('</TypeList>'):]

    def alias(self, xml):
        """Type trees use a second hashtable type; name it as this file does."""
        want = fmt()['types']['CaseInsensitiveHashtable']
        have = {g: n for n, g in re.findall(r'<Type n="([^"]+)">([^<]*)</Type>', self.tail)}
        name = have.get(want, 'CaseInsensitiveHashtable_1' if fmt()['types']['CaseInsensitiveHashtable#gen'] in have else 'CaseInsensitiveHashtable')
        return xml.replace('"CaseInsensitiveHashtable"', f'"{name}"')

    def size(self):
        r = [e.rect for e in self.elements]
        return max([x + w for x, y, w, h in r], default=0), max([y + h for x, y, w, h in r], default=0)

    def next_id(self):
        ids = [e.last_id() for e in self.elements]
        gen = re.search(r'<v n="UniqueIdGenerator">"(\d+)"', self.head)
        return max(ids + [int(gen[1]) - 1 if gen else 0], default=0) + 1

    def find(self, i):
        for e in self.elements:
            if e.id == i:
                return e
        raise c.ToolError('OBJECT_NOT_FOUND', f'画面 {self.name} 中没有元素 {i}', '用 visu_read 查看元素 id')

    # ---- interface (the declaration above the page in the editor)
    def interface_text(self):
        i = self.tail.find('<o n="TextDocument"')
        if i < 0:
            return ''
        block = self.tail[i:_end(self.tail, i)]
        root = ET.fromstring(block)
        blob = next((x for x in root if x.get('n') == 'TextBlobForSerialisation'), None)
        if blob is not None:
            return (blob.text or '').strip('"').replace('\r\n', '\n')
        return '\n'.join((x.text or '""')[1:-1] for x in root.iter('v') if x.get('n') == 'Text')

    def interface(self):
        out = []
        for v in st.vars_of(self.interface_text()):
            if v.get('scope', '').split()[0] in ('VAR_IN_OUT', 'VAR_INPUT'):
                out.append({'scope': v['scope'].split()[0], 'name': v['name'], 'type': v['type']})
        return out

    def set_interface(self, variables):
        groups = {}
        for v in variables:
            scope = (v.get('scope') or 'VAR_IN_OUT').upper()
            if scope not in ('VAR_IN_OUT', 'VAR_INPUT'):
                raise c.ToolError('INVALID_ARGS', '画面接口只支持 VAR_IN_OUT 和 VAR_INPUT')
            if not st.valid_ident(v.get('name', '')) or not re.fullmatch(r"[A-Za-z0-9_ .\[\]()]+", v.get('type', '')):
                raise c.ToolError('INVALID_ARGS', '接口变量不合法：' + str(v.get('name')))
            groups.setdefault(scope, []).append(f'\t{v["name"]} : {v["type"]};')
        lines = [x for s in ('VAR_INPUT', 'VAR_IN_OUT') if s in groups for x in [s] + groups[s] + ['END_VAR']] or ['VAR_IN_OUT', '\t', 'END_VAR']
        i = self.tail.index('<o n="TextDocument"')
        e = _end(self.tail, i)
        if 'TextBlobForSerialisation' in self.tail[i:e]:
            raise c.ToolError('UNSUPPORTED', '这是 TwinCAT 3.1.4026 保存的画面，接口请在 XAE 里修改')
        rows = ''.join(f'<o><v n="Id">{k}L</v><n n="Tag" /><v n="Text">{quoted(x)}</v></o>' for k, x in enumerate(lines, 1))
        xml = pretty(f'<o n="TextDocument" t="TextDocument"><a n="TextLines" cet="TextLine">{rows}</a></o>', 10)
        self.tail = self.tail[:i] + xml.lstrip() + self.tail[e:]


SYSTEM = {'Boolean', 'Double', 'Guid', 'Int16', 'Int32', 'Int64', 'Single', 'String', 'UInt16', 'UInt32', 'UInt64', 'Byte'}
TYPES_EXTRA = {'ArrayList': 'System.Collections.ArrayList', 'Hashtable': 'System.Collections.Hashtable',
               'CaseInsensitiveHashtable_1': '{02a85e84-ef2d-46fc-93f2-acb0bbff3eda}'}


def fill_guids(text, **kw):
    ids = {}
    text = re.sub(r'@G(\d+)@', lambda m: ids.setdefault(m[1], str(uuid.uuid4())), text)
    for k, v in kw.items():
        text = text.replace('@' + k + '@', v)
    return text


def new_page(name, product):
    if not st.valid_ident(name):
        raise c.ToolError('INVALID_ARGS', '画面名不合法：' + name, '用英文字母开头，字母数字下划线')
    return Page(fill_guids((DATA / 'visu_page.xml').read_text(encoding='utf-8'), NAME=name, VER=product))


# ------------------------------------------------------------------ building and changing elements
GEOMETRY = ('x', 'y', 'width', 'height', 'x2', 'y2')
SPECIAL = ('id', 'type', 'visu', 'params', 'actions', 'tap_variable', 'toggle_variable', 'font_size', 'font_name', 'bold', 'text_color') + GEOMETRY
FONT, STYLE = 3729828405, 4062784938
MIN_SIZE = {'Lamp': (40, 40), 'PushSwitch': (50, 50), 'PushSwitchLed': (50, 50), 'PowerSwitch': (60, 90), 'DipSwitch': (40, 70),
            'RockerSwitch': (60, 90), 'RotarySwitch': (70, 70), 'Checkbox': (150, 30), 'Slider': (220, 50), 'SpinControl': (120, 36),
            'ComboBoxInteger': (150, 34), 'ProgressBar': (200, 26), 'Bar': (240, 70), 'Meter180': (200, 130), 'Meter360': (170, 170),
            'Button': (110, 40), 'Label': (120, 26), 'TextField': (120, 30), 'Frame': (300, 200), 'GroupBox': (260, 180), 'Image': (100, 100),
            'Line': (100, 0)}


def _geometry(el, spec):
    if el.type == 'Line':
        ox, oy, ow, oh = el.rect
        x1 = spec.get('x', el.get(1357360684, 0)); y1 = spec.get('y', el.get(669032122, 0))
        dx, dy = el.get(1837598620, 100) - el.get(1357360684, 0), el.get(444643082, 0) - el.get(669032122, 0)
        x2 = spec.get('x2', x1 + spec['width'] if 'width' in spec else x1 + dx)
        y2 = spec.get('y2', y1 + spec['height'] if 'height' in spec else y1 + dy)
        for i, v in ((1357360684, x1), (669032122, y1), (1837598620, x2), (444643082, y2)):
            el.set_member(i, f'<v n="Value">{int(v)}</v>')
        x, y, w, h = min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)
    else:
        ox, oy, ow, oh = el.rect
        x, y, w, h = (int(spec.get(k, o)) for k, o in zip(GEOMETRY, (ox, oy, ow, oh)))
        if w < 1 or h < 1:
            raise c.ToolError('INVALID_ARGS', '宽和高必须大于 0')
    centre = ((CX, x + w // 2), (CY, y + h // 2)) if CX in el.members or types()[el.type].get('centre') else ()
    for i, v in ((X, x), (Y, y), (W, w), (H, h)) + centre:
        el.set_member(i, f'<v n="Value">{int(v)}</v>')


def apply(page, el, spec, text_id, iface_of):
    """Write friendly properties into an element. text_id(text) gives the text list id of a static text;
    iface_of(page name) the interface of another page."""
    t = el.type
    if t not in types():
        extra = set(spec) - set(GEOMETRY) - {'id', 'type'}
        if extra:
            raise c.ToolError('UNSUPPORTED', f'元素类型 {t} 只能移动、复制和删除', '其它属性请在 XAE 里修改')
        return move(el, spec)
    if spec.get('actions'):
        spec = _describe(el, spec)
    if any(k in spec for k in GEOMETRY):
        _geometry(el, spec)
    for n, v in spec.items():
        if n in SPECIAL or v is None:
            continue
        p = prop(t, n)
        if not p:
            raise c.ToolError('INVALID_ARGS', f'{t} 没有属性 {n}', '可用：' + ', '.join(props_of(t)))
        if p[0] in (1999528970, 1647042231) and v == '':
            v = None
        el.set_member(p[0], f'<v n="Value">"{escape(NULL_COLOR_VAR)}"</v>' if v is None else value_xml(p[1], v, t))
        if p[1] == 'text':
            idm = {TEXT: TEXT_ID, TIP: TIP_ID, UNIT: UNIT_ID}.get(p[0])
            if idm and v:
                el.set_member(idm, f'<v n="Value">"{text_id(str(v))}"</v>')
            elif idm:
                el.drop_member(idm)
    font = {k: spec.get(k) for k in ('font_size', 'font_name', 'bold', 'text_color')}
    if any(v is not None for v in font.values()):
        if t not in _TEXTED + ('Label', 'GroupBox', 'Checkbox'):
            raise c.ToolError('INVALID_ARGS', f'{t} 没有字体设置')
        m = _member(el.text, 3729828405)
        el.set_member(3729828405, font_xml(font['font_size'], font['font_name'], font['bold'], font['text_color'],
                                           el.text[m[0]:m[1]] if m else None))
    el.done()
    chinese_font(el, font['font_name'])
    if t == 'Label':
        for k in ('tap_variable', 'toggle_variable', 'actions'):
            if spec.get(k):
                raise c.ToolError('INVALID_ARGS', 'Label 只显示文字', '要点击或显示变量时用 TextField、Rectangle 或 Button')
    if 'tap_variable' in spec or 'toggle_variable' in spec:
        cur = el.inputs()
        other = set(cur) - {'tap_variable', 'toggle_variable'}
        if other:
            raise c.ToolError('UNSUPPORTED', '该元素还有其它输入设置：' + ', '.join(other), '请在 XAE 里修改')
        el.set_field('ConfiguredComplexInputs', inputs_xml(spec.get('tap_variable', cur.get('tap_variable')),
                                                           spec.get('toggle_variable', cur.get('toggle_variable'))))
    if 'actions' in spec:
        el.set_field('VisualElementInputActions', actions_xml(spec['actions'])[0])
    if t == 'Frame' and ('visu' in spec or 'params' in spec):
        cur = el.frames()
        name = spec.get('visu') or (cur[0] if len(cur) == 1 else None)
        if not name:
            raise c.ToolError('INVALID_ARGS', 'Frame 需要 visu（要显示的画面名）' if not cur else '该 Frame 引用多个画面，请在 XAE 里修改')
        if len(cur) > 1:
            raise c.ToolError('UNSUPPORTED', '该 Frame 引用多个画面，请在 XAE 里修改')
        old = el.params() if cur and cur[0].upper() == name.upper() else {}
        for k in el.params():
            el.drop_member(param_id(k))
        mem, info = frame_trees(name, iface_of(name), {**old, **(spec.get('params') or {})})
        for i, xml in mem:
            el.set_member(i, page.alias(xml))
        el.set_field('VisualElementFrameInformation', info)
    return el.done()


def needs_chinese(el):
    """Chinese text in a font with a Western script: without Unicode strings the bytes are shown as Western letters."""
    m = _member(el.text, FONT)
    old = el.text[m[0]:m[1]] if m else ''
    return bool(el.type in _TEXTED + ('Label', 'GroupBox', 'Checkbox') and CJK.search(el.get(TEXT) or '') and f'<v n="ScriptIdentification">{GB2312}</v>' not in old)


def chinese_font(el, name=None):
    if needs_chinese(el):
        m = _member(el.text, FONT)
        old = el.text[m[0]:m[1]] if m else None
        now = (el.get(FONT) or {}).get('name') or 'Arial'
        el.set_member(FONT, font_xml(name=name or ('Microsoft YaHei' if now in ('Arial', '') else now), old=old, script=GB2312))
        el.done()
        return True


def bad_style(el):
    """Versions up to 3.9 wrote the style of a lamp or switch as Value-Green: XAE has no such picture and draws nothing."""
    s = str(el.get(STYLE) or '')
    return s if s.startswith('Value-') else None


def repair(el):
    """[what was repaired] of one element."""
    done = []
    s = bad_style(el)
    if s:
        el.set_member(STYLE, value_xml('style', s[6:], el.type))
        el.done()
        done.append('style')
    if chinese_font(el):
        done.append('font')
    return done


def move(el, spec):
    """Shift any element, also of kinds that cannot be created here (nested positions are relative)."""
    ox, oy, ow, oh = el.rect
    for i, k, o in ((X, 'x', ox), (Y, 'y', oy), (W, 'width', ow), (H, 'height', oh)):
        if k in spec:
            if i in (W, H) and spec[k] != o and el.type in ('Group', 'Polygon'):
                raise c.ToolError('UNSUPPORTED', f'{el.type} 不能在这里改大小', '请在 XAE 里修改')
            el.set_member(i, f'<v n="Value">{int(spec[k])}</v>')
    x, y, w, h = (int(spec.get(k, o)) for k, o in zip(GEOMETRY, (ox, oy, ow, oh)))
    if el.type == 'Polygon':
        raise c.ToolError('UNSUPPORTED', 'Polygon 的顶点请在 XAE 里修改')
    for i, v in ((CX, x + w // 2), (CY, y + h // 2)):
        if i in el.members:
            el.set_member(i, f'<v n="Value">{v}</v>')
    return el.done()


def nice_tick(span):
    """1, 2 or 5 times a power of ten that gives 4 to 10 divisions."""
    p = 10.0 ** math.floor(math.log10(span / 5))
    v = next((k * p for k in (1, 2, 5) if span / (k * p) <= 10), 10 * p)
    return int(v) if v >= 1 else round(v, 9)


def build(page, spec, text_id, iface_of):
    t = spec.get('type')
    if t not in types():                  # TextField = Textfield = "text field"
        flat = lambda n: re.sub(r'[^a-z0-9]', '', str(n).lower())
        t = next((k for k in types() if flat(k) == flat(t)), t)
    if t not in types():
        raise c.ToolError('INVALID_ARGS', f'不能新建元素类型 {t}', '可用：' + ', '.join(types()))
    d, i = types()[t], page.next_id()
    mem = ''.join(f'<o><v n="Id">{k}L</v>{page.alias(v if v is not None else d["trees"][str(k)])}</o>' for k, v in d['members']
                  if not (t == 'Frame' and v is None))
    xml = ('<o><a n="ConfiguredComplexInputs" et="ComplexInput" /><l n="Elements" t="ArrayList" /><n n="VisualElementDescription" />'
           '<o n="VisualElemMemberList" t="VisualElemMemberList"><l n="VisualElemMemberList" t="VisualElemMemberCollection" cet="VisualElemMember">'
           f'{mem}</l></o><v n="VisualElementName">"{d["name"]}"</v><v n="VisualElementTypeName">"{d["fb"]}"</v>'
           f'<v n="VisualElementIsRectangle">{"true" if d["rect"] else "false"}</v><v n="VisualElementIdentifier">"GenElemInst_{i}"</v>'
           '<n n="VisualElementOfflinePaintCommands" /><n n="VisualElementFrameInformation" /><d n="VisualElementInputActions" t="Hashtable" />'
           f'<v n="VisualElementIdentification">{{{uuid.uuid4()}}}</v><v n="VisualElementOwningObjectGuid">{{{page.guid}}}</v>'
           f'<a n="LMGuids" et="Guid" /><d n="SubElements" t="Hashtable" /><v n="VisualElementId">{i}</v>'
           '<l n="UserManagementAccessRights" t="ArrayList" /></o>')
    el = Element(pretty(xml, 14))
    dw, dh = MIN_SIZE.get(t, (100, 60))
    spec = dict(spec)
    spec.setdefault('x', 10)
    spec.setdefault('y', 10)
    if t == 'Line':
        if 'x2' not in spec and 'width' not in spec:
            spec['x2'] = spec['x'] + dw
        spec.setdefault('y2', spec['y'] + spec.get('height', 0))
        spec.setdefault('x2', spec['x'] + spec.get('width', 0))
    else:
        spec.setdefault('width', dw)
        spec.setdefault('height', dh)
    lo, hi = spec.get('scale_start', 0), spec.get('scale_end')
    if prop(t, 'main_tick') and 'main_tick' not in spec and all(isinstance(v, (int, float)) for v in (lo, hi)) and hi > lo:
        spec['main_tick'] = nice_tick(hi - lo)          # the default interval only fits the default range
        spec.setdefault('sub_tick', spec['main_tick'] / 5)
    if t == 'Frame' and not spec.get('visu'):
        raise c.ToolError('INVALID_ARGS', 'Frame 需要 visu（要显示的画面名）')
    page.elements.append(el)
    try:
        return apply(page, el, spec, text_id, iface_of)
    except c.ToolError:
        page.elements.remove(el)
        raise


def clone(page, el, dx, dy):
    i = page.next_id()
    if len(re.findall(r'n="VisualElementTypeName"', el.text)) > 1:
        raise c.ToolError('UNSUPPORTED', '含子元素的组合请在 XAE 里复制')
    t = re.sub(r'"GenElemInst_\d+"', f'"GenElemInst_{i}"', el.text)
    t = re.sub(r'(<v n="VisualElementId">)\d+', rf'\g<1>{i}', t)
    t = re.sub(r'(<v n="VisualElementIdentification">\{)[^}]*', lambda m: m[1] + str(uuid.uuid4()), t)
    new = Element(t)
    x, y, w, h = el.rect
    if new.type == 'Line':
        _geometry(new, {'x': new.get(1357360684, 0) + dx, 'y': new.get(669032122, 0) + dy})
        new.done()
    else:
        move(new, {'x': x + dx, 'y': y + dy})
    page.elements.append(new)
    return new


# ------------------------------------------------------------------ text lists
def _rows(root):
    for o in root.iter('o'):
        d = {x.get('n'): x for x in o}
        if 'TextID' in d and 'TextDefault' in d:
            s = lambda e: (e.text or '').strip()[1:-1] if (e.text or '').startswith('"') else (e.text or '')
            lang = [x.text or '' for x in d['LanguageTexts']] if 'LanguageTexts' in d else []
            yield s(d['TextID']), s(d['TextDefault']), lang


def read_textlist(text):
    from lib import tcobj
    root = tcobj.tree(text)
    top = next((x for x in root if x.tag in ('TextList', 'GlobalTextList')), None)
    if top is None:
        raise c.ToolError('PARSE_ERROR', '不是文本列表文件')
    langs = next((x for x in top.iter('l') if x.get('n') == 'Languages'), None)
    return {'name': top.get('Name'), 'global': top.tag == 'GlobalTextList', 'languages': [v.text or '' for v in langs] if langs is not None else [],
            'rows': [{'id': i, 'text': t, 'translations': l} for i, t, l in _rows(top)]}


def write_textlist(name, rows, languages=(), product='', old=None, is_global=False):
    """A whole text list. rows: [{'id','text','translations'}]"""
    body = ''
    for r in rows:
        tr = list(r.get('translations') or [])[:len(languages)]
        tr += [''] * (len(languages) - len(tr))
        lang = f'<l n="LanguageTexts" t="ArrayList" cet="String">{"".join(f"<v>{escape(x)}</v>" for x in tr)}</l>' if languages else '<l n="LanguageTexts" t="ArrayList" />'
        body += f'<o><v n="TextID">{quoted(r["id"])}</v><v n="TextDefault">{quoted(r["text"])}</v>{lang}</o>'
    lst = f'<l n="TextList" t="ArrayList" cet="TextListRow">{body}</l>' if body else '<l n="TextList" t="ArrayList" />'
    lng = f'<l n="Languages" t="ArrayList" cet="String">{"".join(f"<v>{escape(x)}</v>" for x in languages)}</l>' if languages else '<l n="Languages" t="ArrayList" />'
    if old:
        t = old.replace('\r\n', '\n')
        for n, xml in (('TextList', lst), ('Languages', lng)):
            m = re.search(rf'<l n="{n}"', t)
            t = t[:m.start()] + pretty(xml, 10).lstrip() + t[_end(t, m.start()):]
        if body and 'n="TextListRow"' not in t:
            t = t.replace('      </TypeList>', '        <Type n="TextListRow">{53da1be7-ad25-47c3-b0e8-e26286dad2e0}</Type>\n      </TypeList>')
        return t
    g = lambda: '{' + str(uuid.uuid4()) + '}'
    tag, obj, guid = ('GlobalTextList', 'GlobalTextListObject', '{63784cbb-9ba0-45e6-9d69-babf3f040511}') if is_global else \
        ('TextList', 'TextListObject', '{2bef0454-1bd3-412a-ac2c-af0f31dbc40f}')
    gen = '' if is_global else '<v n="UniqueIdGenerator">"0"</v>'
    data = (f'<o xml:space="preserve" t="{obj}">{gen}{lst}{lng}<v n="GuidInit">{g()}</v><v n="GuidReInit">{g()}</v><v n="GuidExitX">{g()}</v></o>')
    rowt = '        <Type n="TextListRow">{53da1be7-ad25-47c3-b0e8-e26286dad2e0}</Type>\n' if body else ''
    return (f'<?xml version="1.0" encoding="utf-8"?>\n<TcPlcObject Version="1.1.0.1" ProductVersion="{product}">\n  <{tag} Name="{name}" Id="{g()}">\n'
            f'    <XmlArchive>\n      <Data>\n{pretty(data, 8)}\n      </Data>\n      <TypeList>\n'
            '        <Type n="ArrayList">System.Collections.ArrayList</Type>\n        <Type n="Guid">System.Guid</Type>\n'
            f'        <Type n="String">System.String</Type>\n        <Type n="{obj}">{guid}</Type>\n{rowt}'
            f'      </TypeList>\n    </XmlArchive>\n  </{tag}>\n</TcPlcObject>')


def read_images(text):
    from lib import tcobj
    root = tcobj.tree(text)
    top = next((x for x in root if x.tag in ('ImagePool', 'GlobalImagePool')), None)
    if top is None:
        raise c.ToolError('PARSE_ERROR', '不是图片池文件')
    out = []
    for o in top.iter('o'):
        d = {x.get('n'): (x.text or '').strip('"') for x in o}
        if d.get('BitmapID'):
            out.append({'id': d['BitmapID'], 'file': d.get('FileID', '').split('|')[-1]})
    return {'name': top.get('Name'), 'images': out}


# ------------------------------------------------------------------ preview
def _css(v, default):
    if isinstance(v, dict):
        return v['color'][:7] if len(v['color']) == 7 else '#' + v['color'][3:]
    if isinstance(v, str) and v.startswith('#'):
        return v if len(v) == 7 else '#' + v[3:]
    if isinstance(v, int):
        return '#%06X' % (v & 0xFFFFFF)
    return default


LAMP = {'Yellow': '#E8C020', 'Red': '#D43A2F', 'Green': '#2FA84F', 'Blue': '#2F6FD4', 'Gray': '#9A9A9A'}


def through(expr, env):
    """An expression inside a frame as the page around it sees it: stCmd.sName -> GVL_Motion.stCmd1.Power.sName.
    Only the first name of a path is replaced, and nothing inside a string."""
    if not env or not isinstance(expr, str):
        return expr
    return re.sub(r"'[^']*'|(?<![\w.])[A-Za-z_]\w*", lambda m: m[0] if m[0][0] == "'" else env.get(m[0].upper(), m[0]), expr)


def _svg_el(e, pages, depth, env=None, start=None, seen=None):
    """env: what the page around this one passes in, {INTERFACE NAME: expression}. start(expression): start value of a STRING, or None.
    seen: collects the texts that were filled in, for the caller."""
    x, y, w, h = e.rect
    t = e.type
    f = e.get(3729828405) or {}
    size, fc = f.get('size', 12), f.get('color', '#000000')
    text = e.get(TEXT) or ''
    var = through(e.get(2477733581) or '', env)
    note = through(e.get(VALUE_MEMBER.get(t, 0)) or '', env)
    first = start(var) if var and env and start else None        # only what a frame is given: a name, not a state that changes
    fill_in = first or '‹' + (var if env and first == '' else var.rsplit('.', 1)[-1]) + '›'
    shown = re.sub(r'%[-+0-9.]*[a-zA-Z]', lambda m: fill_in, text) if var else text
    if env and var and seen is not None and first is not None:
        seen.append(first or var)
    if env and var and shown:                                    # a long name must stay readable inside its element
        size = max(5, min(size, round(w / (0.62 * max(len(k) for k in shown.split('\n'))), 1)))
    out = []

    def label(s, bx=x, by=y, bw=w, bh=h, anchor=None, col=fc, fs=size):
        a = anchor or {'LEFT': 'start', 'RIGHT': 'end'}.get(e.get(2340015797), 'middle')
        px = bx + 3 if a == 'start' else bx + bw - 3 if a == 'end' else bx + bw / 2
        lines = str(s).split('\n')
        va = e.get(2565699834)
        top = by + fs if va == 'TOP' else by + bh - fs * 1.2 * (len(lines) - 1) - 4 if va == 'BOTTOM' else by + bh / 2 - fs * 0.6 * (len(lines) - 1) + fs * 0.35
        for k, ln in enumerate(lines):
            out.append(f'<text x="{px:g}" y="{top + k * fs * 1.2:g}" font-size="{fs}" text-anchor="{a}" fill="{col}"'
                       f'{" font-weight=" + chr(34) + "bold" + chr(34) if f.get("bold") else ""}>{hesc(ln)}</text>')

    def box(fill, stroke='#808080', rx=0, dash=''):
        out.append(f'<rect x="{x}" y="{y}" width="{max(w, 1)}" height="{max(h, 1)}" rx="{rx}" fill="{fill}" stroke="{stroke}"{dash}/>')
    if t in _SHAPES:
        fill, line = _css(e.get(2812299069), '#FFFFFF'), _css(e.get(494569607), '#000000')
        if t == 'Ellipse':
            out.append(f'<ellipse cx="{x + w / 2}" cy="{y + h / 2}" rx="{w / 2}" ry="{h / 2}" fill="{fill}" stroke="{line}"/>')
        else:
            box(fill, line, 10 if t == 'RoundedRectangle' else 0)
        label(shown)
    elif t == 'Line':
        out.append(f'<line x1="{e.get(1357360684, x)}" y1="{e.get(669032122, y)}" x2="{e.get(1837598620, x + w)}" y2="{e.get(444643082, y + h)}" '
                   f'stroke="{_css(e.get(2341735680), "#000000")}" stroke-width="{e.get(2678395525, 1) or 1}"/>')
    elif t == 'Label':
        label(shown, anchor=None if e.get(2340015797) else 'start')
    elif t == 'TextField':
        box(_css(e.get(2812299069), '#FFFFFF'))
        label(shown)
    elif t == 'Button':
        box(_css(e.get(2341735680), '#D4D0C8'), '#707070', 4)
        label(shown)
    elif t == 'Frame':
        ref = (e.frames() or ['?'])[0]
        page = pages(ref) if pages and depth < 3 else None
        given = {k.upper(): through(v, env) for k, v in e.params().items() if v}
        texts = []
        if page and page.elements:
            pw, ph = page.size()
            s = min(w / max(pw, 1), h / max(ph, 1))
            out.append(f'<g transform="translate({x} {y}) scale({s:.4g})">' + ''.join(_svg_el(q, pages, depth + 1, given, start, texts) for q in page.elements) + '</g>')
        box('none', '#5078A0', 0, ' stroke-dasharray="5 3"')
        if not texts:                                            # otherwise its own text says which one it is
            label(ref + (' ← ' + '、'.join(given.values()) if given else ''), by=y - 2, bh=14, anchor='start', col='#5078A0', fs=10)
        note = ref + (f'（{"，".join(f"{k} := {v}" for k, v in given.items())}）' if given else '')
        if seen is not None:
            seen.append({'id': e.id, 'visu': ref, 'params': given, 'shows': [k for k in texts if isinstance(k, str)]} if depth == 0 else ''.join(k for k in texts[:1] if isinstance(k, str)))
    elif t == 'GroupBox':
        box('none', '#909090', 3)
        out.append(f'<rect x="{x + 8}" y="{y - 8}" width="{sum(1.05 if ord(k) > 255 else 0.6 for k in text) * size + 8:g}" height="16" fill="#FFFFFF"/>')
        label(text, bx=x + 10, by=y - 8, bh=16, anchor='start')
    elif t == 'Lamp':
        col = LAMP.get(str(e.get(4062784938, '')).rsplit('-', 1)[-1], '#E8C020')
        out.append(f'<circle cx="{x + w / 2}" cy="{y + h / 2}" r="{max(min(w, h) / 2 - 2, 2)}" fill="{col}" stroke="#606060" stroke-width="2"/>')
    elif t in BOOL_VALUE and t != 'Checkbox':
        col = LAMP.get(str(e.get(4062784938, '')).rsplit('-', 1)[-1], '#9A9A9A')
        box('#E4E4E4', '#606060', 6)
        out.append(f'<rect x="{x + w * .25:g}" y="{y + h * .25:g}" width="{w * .5:g}" height="{h * .5:g}" rx="4" fill="{col}" stroke="#606060"/>')
    elif t == 'Checkbox':
        out.append(f'<rect x="{x + 2}" y="{y + h / 2 - 7:g}" width="14" height="14" fill="#FFFFFF" stroke="#606060"/>')
        label(text, bx=x + 18, bw=w - 18, anchor='start')
    elif t in ('Slider', 'Bar', 'ProgressBar'):
        box('#F2F2F2', '#808080', 3)
        out.append(f'<rect x="{x + 6}" y="{y + h * .4:g}" width="{max(w - 12, 1) * .45:g}" height="{h * .25:g}" fill="#4C9A5B"/>')
        if t != 'ProgressBar':
            label(f'{e.get(1404881523, 0):g}', by=y + h - 14, bh=12, anchor='start', fs=9)
            label(f'{e.get(3837067714, 0):g}', by=y + h - 14, bh=12, anchor='end', fs=9)
    elif t.startswith('Meter'):
        r = min(w / 2, h if t == 'Meter180' else h / 2) - 4
        cx, cy = x + w / 2, y + (h - 6 if t == 'Meter180' else h / 2)
        out.append(f'<path d="M{cx - r:g} {cy:g} A{r:g} {r:g} 0 0 1 {cx + r:g} {cy:g}" fill="none" stroke="#606060" stroke-width="3"/>' if t == 'Meter180'
                   else f'<circle cx="{cx:g}" cy="{cy:g}" r="{r:g}" fill="#F8F8F8" stroke="#606060" stroke-width="3"/>')
        out.append(f'<line x1="{cx:g}" y1="{cy:g}" x2="{cx - r * .55:g}" y2="{cy - r * .55:g}" stroke="#C03030" stroke-width="2"/>')
        label(f'{e.get(1404881523, 0):g}…{e.get(3837067714, 0):g} {e.get(UNIT) or ""}', by=y + h - 16, bh=12, anchor='middle', fs=9)
    elif t in ('SpinControl', 'ComboBoxInteger'):
        box('#FFFFFF')
        label('▲▼' if t == 'SpinControl' else '▼', anchor='end', fs=10)
    elif t == 'Image':
        box('#EEF2F6', '#8898A8')
        label('图片 ' + str(e.get(3332245745) or ''), fs=10)
    else:
        box('#F6EFE2', '#B09050', 0, ' stroke-dasharray="3 3"')
        label(t, fs=11)
    if note and depth == 0 and t != 'Frame':
        label(note, bx=x - 3, by=y + h, bh=12, anchor='start', col='#7A4FA0', fs=9)
    tip = f'#{e.id} {t}' + (f' · {note or var}' if note or var else '')
    return f'<g><title>{hesc(tip)}</title>' + ''.join(out) + '</g>'


def svg(page, pages=None, start=None, frames=None):
    w, h = page.size()
    w, h = max(w + 20, 200), max(h + 20, 120)
    body = ''.join(_svg_el(e, pages, 0, None, start, frames) for e in page.elements)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="Arial, Microsoft YaHei, sans-serif">'
            f'<rect width="{w}" height="{h}" fill="#FFFFFF"/>{body}</svg>')
