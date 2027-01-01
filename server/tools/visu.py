"""L1: PLC visualization pages (VISUs), text lists and image pools - offline, in workspace/ copies.

Pages are written as TwinCAT 3.1.4024 saves them. XAE takes new or changed pages over when it reloads the
solution (xae_open / xae_build). Creating pages and clients through XAE itself: xae_visu_create.
"""
import os, re, shutil, time
import common as c
from lib import autofix, fs, history, plcproj, plclibs, st, stsim, tcobj, visu
from tools.projects import find_plcproj
from tools.workspace import _folder_ok, need_ws, touched

PROJECT = c.S('.plcproj（或 .sln/.tsproj）')
WPROJECT = c.S('工作区中的 .plcproj（或 .sln/.tsproj），以 workspace/ 开头')
NAME = c.S('画面名', 63, pattern=r'[A-Za-z_]\w*')
NUM = {'type': 'number'}
EXPR = lambda d: c.S(d, 240, min_len=0)
ACTION = c.O({'action': c.S('动作', enum=tuple(visu.ACTIONS)), 'event': c.S('默认 OnMouseClick', enum=visu.EVENTS), 'visu': c.S('open_visu 的目标画面', 80),
              'variable': EXPR('write/toggle 的变量'), 'min': EXPR('write 下限'), 'max': EXPR('write 上限'), 'title': c.S('输入的说明：写进控件的 tooltip，不写进对话框标题。只有变量名才作为标题', 200),
              'input': c.S('输入方式', enum=('Default', 'Numpad', 'Keypad')), 'password': c.B('输入时遮盖'), 'code': c.S('st 动作的 ST 代码', 4000),
              'language': c.S('语言名', 40)}, ('action',))
_P = {'x': NUM, 'y': NUM, 'width': NUM, 'height': NUM, 'x2': NUM, 'y2': NUM, 'variable': EXPR('绑定变量（灯、开关、滑块、仪表、下拉框等）'),
      'tap_variable': EXPR('按住时为 TRUE 的 BOOL 变量'), 'toggle_variable': EXPR('点击时取反的 BOOL 变量'),
      'actions': c.A(ACTION, '鼠标动作', 8, 0), 'visu': c.S('Frame 中显示的画面', 80), 'params': c.O({}, (), 'Frame 传给画面接口的表达式', True),
      'font_size': c.I('字号', 4, 200), 'font_name': c.S('字体名', 60), 'bold': c.B('粗体'), 'text_color': c.S('文字颜色 #RRGGBB', 9)}
for _n, _d in visu.PROPS.items():
    k = _d[1]
    _P[_n] = (c.S(_d[3], 500 if k == 'text' else 240, min_len=0) if k in ('text', 'str', 'expr') else c.S(_d[3], 9) if k == 'color' else
              c.S(_d[3], 80) if k == 'style' else c.S(_d[3], enum=tuple(k[5:].split(','))) if k.startswith('enum:') else dict(NUM, description=_d[3]))
_P.update(format=c.S('数值格式，如 %.1f', 40), min={'description': '最小值（数字或变量）'}, max={'description': '最大值（数字或变量）'}, step={'description': '步长'})
ELEMENT = c.O(dict({'type': c.S('控件类型，见 visu_types', 40)}, **_P), ('type',))
EDIT = c.O(dict({'id': c.I('元素 id，来自 visu_read', 0)}, **_P), ('id',))
IFACE = c.A(c.O({'name': c.S('变量名', 63), 'type': c.S('类型', 120), 'scope': c.S('默认 VAR_IN_OUT', enum=('VAR_IN_OUT', 'VAR_INPUT'))}, ('name', 'type')),
            '画面接口变量（供 Frame 传参）', 40, 0)
UNVERIFIED = '画面文件按 TwinCAT 3.1.4024 的保存格式生成，尚未在真实 XAE 中打开验证；xae_build 通过并在编辑器中看过之后再当作完成'


# ------------------------------------------------------------------ project context
class Ctx:
    def __init__(self, project, write=False):
        if write:
            need_ws(project)
        self.pp = find_plcproj(project)
        if write:
            need_ws(self.pp)
        self.text, _, self.pinfo = fs.load(self.pp, meta=True)
        self.files = fs.Batch(self.pp)
        self.info = plcproj.info(self.text)
        self.visus, self.manager, self.gtl, self.lists, self.pools = {}, None, None, {}, {}
        for x in self.info['compiles']:
            inc = x['include']
            low, stem = inc.lower(), re.split(r'[\\/]', inc)[-1].rsplit('.', 1)[0]
            if low.endswith('.tcvis'):
                self.visus[stem.upper()] = inc
            elif low.endswith('.tcvmo'):
                self.manager = inc
            elif low.endswith('.tcgtlo'):
                self.gtl = inc
            elif low.endswith('.tctlo'):
                self.lists[stem.upper()] = inc
            elif low.endswith('.tcipo'):
                self.pools[stem.upper()] = inc
        self.pages, self._rows, self._new_rows, self._model, self.unicode_added = {}, None, [], None, False
        self._top = None

    def rel(self, inc):
        return self.files.join(self.pp, inc)

    def product(self):
        for x in self.info['compiles']:
            try:
                m = re.search(r'ProductVersion="([\d.]+)"', self.files.load(self.rel(x['include']))[0][:600])
            except c.ToolError:
                continue
            if m:
                return m[1]
        return tcobj.PRODUCT

    def page(self, name, strict=True):
        k = name.upper()
        if k not in self.pages:
            if k not in self.visus:
                if not strict:
                    return None
                raise c.ToolError('OBJECT_NOT_FOUND', '工程中没有画面 ' + name,
                                  '现有画面：' + (', '.join(self.names()) or '无，先用 visu_write 新建'))
            self.pages[k] = visu.Page(self.files.load(self.rel(self.visus[k]))[0])
        return self.pages[k]

    def names(self):
        return [re.split(r'[\\/]', i)[-1].rsplit('.', 1)[0] for i in self.visus.values()]

    def iface(self, name):
        if '.' in name:
            return []
        return self.page(name).interface()

    # ---- static texts carry an id of the global text list
    def rows(self):
        if self._rows is None:
            self._rows = visu.read_textlist(fs.load(self.rel(self.gtl))[0])['rows'] if self.gtl else []
        return self._rows

    def text_id(self, text):
        for r in self.rows() + self._new_rows:
            if r['text'] == text and r['id'] and r['id'].isdigit():
                return r['id']
        if self._top is None:                              # ids already used on a page count too; read once, then only counted on
            used = [0]
            for n in self.names():
                try:
                    p = self.page(n)
                except c.ToolError:
                    continue
                for e in p.elements:
                    used += [int(v) for v in re.findall(r'<v n="Id">(?:823443203|3438453433|2750573338)L</v>\s*<v n="Value">"(\d+)"', e.text)]
            self._top = max(used)
        self._top = max([self._top] + [int(r['id']) for r in self.rows() + self._new_rows if r['id'].isdigit()]) + 1
        nid = str(self._top)
        self._new_rows.append({'id': nid, 'text': text})
        return nid

    def model(self):
        if self._model is None:
            self._model = autofix.load(self.pp)[0]
        return self._model

    # ---- writing
    def add_file(self, inc, text, folder=None):
        rel = self.rel(inc)
        _, path, _ = fs.resolve(rel, must_exist=False)
        if path.exists():
            raise c.ToolError('OBJECT_EXISTS', '文件已存在但未登记在 plcproj：' + rel, '换名字，或手动检查该文件')
        fs.save(rel, text, {'encoding': 'utf-8', 'bom': True, 'newline': '\r\n'}, create=True)
        self.text = plcproj.add_compile(self.text, inc, folder)
        return rel

    def support(self, start):
        """Manager, text list and libraries that every project with a page needs. Returns what was added."""
        added = []
        if not self.manager:
            t = visu.fill_guids((visu.DATA / 'visu_manager.xml').read_text(encoding='utf-8'), START=start, VER=self.product())
            self.manager = 'Visualization Manager.TcVMO'
            self.add_file(self.manager, t)
            added.append('可视化管理器')
        if self._new_rows or not self.gtl:
            self.save_texts()
            if not self._had_gtl:
                added.append('全局文本列表')
        self.text, libs, absent = plcproj.add_visu_libs(self.text, plclibs.installed())
        if libs:
            added.append(f'{len(libs)} 个可视化库引用')
        # Versions up to 3.7 added this fixed reference to every project; where it is not installed XAE cannot load the project.
        old = 'VisuSymbols,3.5.10.0,System'
        if any(l['name'].replace(' ', '') == old and plclibs.state(l, plclibs.installed('VisuSymbols')) in ('missing', 'version_missing') for l in plcproj.info(self.text)['libraries']):
            self.text = plcproj.remove_library(self.text, old)
            added.append('移除了本机没有的 ' + old)
        got, why = self.dialogs()
        if got:
            added.append(got)
        absent = absent + why
        if absent:
            added.append('没有添加本机未安装的可视化库：' + '、'.join(absent))
        return added

    def dialogs(self):
        """The manager and every numpad or keypad action use types of VisuDialogs; without the library a TargetVisu does not compile
        (Unknown type: 'VisuDialogs.Numpad_VISU_STRUCT'). Returns (what was added or None, [not installed])."""
        if any(plclibs.split(l['name'])[0].lower() == 'visudialogs' for l in plcproj.info(self.text)['libraries']):
            return None, []
        files = [self.rel(i) for i in ([self.manager] if self.manager else []) + list(self.visus.values())]
        if not any('VisuDialogs.' in fs.load(f)[0] for f in files if fs.resolve(f, must_exist=False)[1].exists()):
            return None, []
        rows = plclibs.installed('VisuDialogs')
        if rows == []:
            return None, ['VisuDialogs']
        ver = rows[0]['version'] if rows else '*'
        self.text = plcproj.add_library(self.text, 'VisuDialogs', ver, 'System')
        return f'VisuDialogs {ver}（数字键盘等对话框）', []

    def save_texts(self):
        self._had_gtl = bool(self.gtl)
        rows = [r for r in self.rows() if r['id']] + self._new_rows
        if self.gtl:
            old, _, info = fs.load(self.rel(self.gtl), meta=True)
            langs = visu.read_textlist(old)['languages']
            fs.save(self.rel(self.gtl), visu.write_textlist('GlobalTextList', rows, langs, old=old), info)
        else:
            self.gtl = 'GlobalTextList.TcGTLO'
            self.add_file(self.gtl, visu.write_textlist('GlobalTextList', rows, product=self.product(), is_global=True))
        self._rows, self._new_rows = rows, []

    def save_project(self, before):
        """Pages with Chinese never leave here without Unicode strings."""
        if c.settings()['xae'].get('auto_unicode', True) and self.visus and not unicode_state(self)['on'] and wide_files(self):
            try:
                self.unicode_added = add_unicode(self)
            except c.ToolError as e:               # visu_check names it; the page itself is still written
                c.log('没有自动启用 Unicode：' + e.error)
        if self.text != before:
            fs.save(self.pp, self.text, self.pinfo)

    def save_page(self, name):
        rel = self.rel(self.visus[name.upper()])
        _, _, info = fs.load(rel, meta=True)
        fs.save(rel, self.pages[name.upper()].render(), info)
        return rel


def repair_pages(project):
    """Lamps without a picture and Chinese text in a Western font, in all pages. Returns {page: {style, font}} of what changed."""
    x, out = Ctx(project, True), {}
    for n in x.names():
        try:
            p = x.page(n)
        except c.ToolError:
            continue
        rows = [k for e in p.elements for k in visu.repair(e)]
        if rows:
            x.save_page(n)
            fs.mark(x.rel(x.visus[n.upper()]), 'structure')
            out[n] = {k: rows.count(k) for k in ('style', 'font') if k in rows}
    before = x.text
    x.save_project(before)
    if x.unicode_added:
        out['(工程)'] = {'unicode': 1}
    if out:
        touched()
    return out


UNICODE = 'VISU_USEWSTRING'
WIDE = re.compile(r'[^\x00-\xff]')           # these characters need Unicode strings: a STRING keeps them as code page bytes, shown as Western letters
UNICODE_FIX = 'visu_manager(unicode=true) 或直接 xae_build 会自动启用 Unicode（勾选项和编译定义 ' + UNICODE + '）；之后必须清理重编，再由用户重新激活并下载（不能只做在线修改）'
_TEXT_SEEN = {}


def defines_of(text):
    d = re.search(r'<CompilerDefines>([^<]*)<', text)
    return [k.strip() for k in (d[1] if d else '').split(',') if k.strip()]


def unicode_state(x):
    """{option, define, on}: the check box "Use Unicode strings" (kept in the .plcproj) and the compiler define. Both are needed."""
    option, define = plcproj.visu_unicode(x.text), UNICODE in defines_of(x.text)
    return {'option': bool(option), 'define': define, 'on': bool(option and define)}


def _wide(rel):
    """Does this page or text list hold characters that need Unicode strings? Kept per file state: asked before every load and build."""
    p = fs.resolve(rel, must_exist=False)[1]
    if not p.exists():
        return False
    s = p.stat()
    key = (s.st_mtime_ns, s.st_size)
    old = _TEXT_SEEN.get(str(p))
    if not old or old[0] != key:
        old = _TEXT_SEEN[str(p)] = (key, bool(WIDE.search(re.sub(r'(?s)<!--.*?-->', '', fs.load(rel)[0]))))
    return old[1]


def wide_files(x):
    """Pages and text lists with characters that need Unicode strings."""
    rows = list(x.visus.items()) + [(k, i) for k, i in x.lists.items()] + ([('GlobalTextList', x.gtl)] if x.gtl else [])
    return [re.split(r'[\\/]', i)[-1].rsplit('.', 1)[0] for _, i in rows if _wide(x.rel(i))]


def add_unicode(x):
    """Set both places in x.text. True when something was missing."""
    before = x.text
    if UNICODE not in defines_of(x.text):
        from tools import system
        x.text = system.with_properties(x.text, {'compiler_defines': defines_of(x.text) + [UNICODE]})
    try:
        x.text = plcproj.set_visu_unicode(x.text)
    except c.ToolError:
        x.text = before                 # never only one of the two: that does not compile
        raise
    return x.text != before


def unicode_for(solution):
    """Before XAE loads or builds a solution: every PLC whose pages hold Chinese gets Unicode strings. Returns the projects changed."""
    if not c.settings()['xae'].get('auto_unicode', True) or fs.split(solution)[0] != 'workspace':
        return []
    d, done = fs.resolve(solution)[1].parent, []
    for p in sorted(d.rglob('*.plcproj')):
        if fs.linked(p) or any(k.startswith(('_', '.')) for k in p.relative_to(d).parts):
            continue
        try:
            x = Ctx(fs.rel_of(p), True)
            before = x.text
            if x.visus and not unicode_state(x)['on'] and wide_files(x):
                x.save_project(before)
        except c.ToolError as e:                   # a broken project is reported by the load itself
            c.log(f'检查画面中文时跳过 {p.name}：{e.error}')
            continue
        if x.text != before:
            touched()
            done.append(x.pp)
            c.log(f'{p.name} 的画面有中文，已启用 Unicode（{UNICODE}）')
    return done


_LITERAL = re.compile(r"(?s)\(\*.*?\*\)|/\*.*?\*/|//[^\n]*|\{[^}\n]*\}|\"(?:\$.|[^\"$\n])*\"|('(?:\$.|[^'$\n])*')|(;)|([A-Za-z_]\w*)\s*(?:\[[^\]\n]*\]\s*)?(?::(?!=)[^;=\n]*)?:=")


def wide_strings(x):
    """{NAME: file} of the variables that get a '...' literal with Chinese. A STRING on a page is not repaired by Unicode strings."""
    out = {}
    for i in x.info['compiles']:
        inc = i['include']
        if not inc.lower().endswith(('.tcpou', '.tcgvl', '.tcdut')):
            continue
        rel = x.rel(inc)
        try:
            t = x.files.load(rel)[0]
        except c.ToolError:
            continue
        if not WIDE.search(t):
            continue
        for cd in re.findall(r'(?s)<!\[CDATA\[(.*?)\]\]>', t):
            name = None
            for m in _LITERAL.finditer(cd):
                if m[3]:
                    name = m[3]
                elif m[2]:
                    name = None
                elif m[1] and name and WIDE.search(m[1]):
                    out.setdefault(name.upper(), rel)
    return out


def ensure_dialogs(project):
    """Add VisuDialogs to a project made by an earlier version. Returns what was added, or None."""
    x = Ctx(project, True)
    before = x.text
    got, _ = x.dialogs()
    if got:
        x.save_project(before)
        fs.mark(x.pp, 'structure')
        touched()
    return got


CLIENT = re.compile(r'<(TargetVisu|WebVisu)\b[^>]*?(?:/>|>.*?</\1>)', re.S)


def client_start(text, visu_name):
    """Set the start page that a TargetVisu or WebVisu client carries itself. Only settings that are in the file are changed.
    Returns (text, [{client, setting, before}], [{client, settings}] for clients without such a setting)."""
    done, without = [], []

    def one(m):
        body, hit = m[0], []

        def put(k):
            hit.append({'client': m[1], 'setting': k['name'], 'before': (k['val'] or '').strip('"')})
            return f'<v n="{k["name"]}"{k["attr"] or ""}>"{visu_name}"</v>'
        body = re.sub(r'<(?P<tag>[vn]) n="(?P<name>Start\w*Visu\w*)"(?P<attr>[^>/]*)(?:/>|>(?P<val>[^<]*)</(?P=tag)>)', put, body)
        if hit:
            done.extend(hit)
        else:
            without.append({'client': m[1], 'settings': sorted(set(re.findall(r'<[vn] n="(\w+)"', m[0])))[:60]})
        return body
    return CLIENT.sub(one, text), done, without


# ------------------------------------------------------------------ checks
class _Scope(stsim.Checker):
    """The offline checker with the page's interface as its only local names."""

    def __init__(self, model, iface):
        decl = 'PROGRAM __VISU\n' + ''.join(f'VAR_INPUT\n {v["name"]} : {v["type"].replace("REFERENCE TO ", "")};\nEND_VAR\n' for v in iface)
        super().__init__(model, stsim.Unit('', '__VISU', '', decl, '', 'ST', 'POU'))
        self.own, self.part = set(), 'impl'
        self.add_vars(self.u.vars, True)

    def check(self, expr, want_bool):
        self.out = []
        try:
            p = stsim.Parser(expr)
            n = p.expr()
            if p.cur.k != 'end':
                return 'error', '表达式多出内容：' + str(p.cur.v), None
            t = self.typ(n)
        except stsim.SyntaxProblem as e:
            return 'error', '表达式语法错误：' + e.message, None
        except (stsim.Unsupported, RecursionError):
            return None, None, None
        if self.out:
            return 'error', self.out[0]['message'], None
        if want_bool and t and t[0] == 'b' and t[1] != 'BOOL' or want_bool and t and t[0] in ('struct', 'enum', 'array', 'fb', 'prog', 'gvl'):
            return 'error', f'需要 BOOL，实际是 {stsim.tname(t)}', t
        if t and t[0] in ('gvl', 'prog', 'enumtype', 'typename', 'func'):
            return 'error', '这是名称而不是变量', t
        return None, None, t


def title_problem(scope, t):
    """The title of an input box is an expression. None: fine. 'text': plain words that lack their quotes. 'unknown': may be a variable of a library."""
    if re.search(r'[^\x00-\x7f]', re.sub(r"'(?:\$.|[^'$])*'|\"(?:\$.|[^\"$])*\"", '', t)):
        return 'text'
    level, msg, _ = scope.check(t, False)
    if not level:
        return None
    return 'unknown' if re.fullmatch(r'\w+(\[[^\]]*\])?(\.\w+(\[[^\]]*\])?)+|\w+\(.*\)', t.strip()) else 'text'


_TITLE = re.compile(r'(<v n="InputBoxDialogTitle">")([^"<]+)("</v>)')


def titles_to_tooltips(project):
    """In all pages: what an input is for goes from the title of the input box to the tooltip of the element, and the title is left empty.
    A title that cannot be moved gets the quotes it lacks, so that the page compiles. Returns {file: [titles]}."""
    from html import unescape
    x, out = Ctx(project), {}
    todo = {}
    for key, inc in x.visus.items():
        try:
            if any(visu.words_of(unescape(m[2])) is not None for m in _TITLE.finditer(fs.load(x.rel(inc))[0])):
                todo[key] = x.rel(inc)
        except c.ToolError:
            continue
    if not todo:
        return out
    x, before = Ctx(project, True), x.text
    for key, rel in todo.items():
        done = []

        def move(m):
            t = visu.words_of(unescape(m[2]))
            if t is None:
                return m[0]
            done.append(t)
            return m[1] + m[3]

        def quote(m):
            t = visu.words_of(unescape(m[2]))
            if t is None or visu.literal(t) == unescape(m[2]):
                return m[0]
            done.append(t)
            return m[1] + visu.quoted(visu.literal(t))[1:-1] + m[3]
        try:
            p = x.page(key)
            for e in p.elements:
                n = len(done)
                if not visu.prop(e.type, 'tooltip'):
                    continue
                e.text = _TITLE.sub(move, e.text)
                if len(done) > n:
                    old = e.get(visu.TIP) or ''
                    words = [t for t in dict.fromkeys(done[n:]) if t not in old]
                    if words:
                        tip = '；'.join(([old] if old else []) + words)
                        e.set_member(visu.TIP, visu.value_xml('text', tip))
                        e.set_member(visu.TIP_ID, f'<v n="Value">"{x.text_id(tip)}"</v>')
                    e.done()
            if done:
                x.save_page(key)
        except c.ToolError:
            done.clear()                                  # a page this service cannot edit: only the quotes
        text, _, info = fs.load(rel, meta=True)
        new = _TITLE.sub(quote, text)
        if new != text:
            fs.save(rel, new, info)
        if done:
            fs.mark(rel, 'structure')
            out[rel] = done
    if x._new_rows:
        x.save_texts()
    x.save_project(before)
    return out


def known_libs_only(ctx):
    """True when every referenced library is one the checker knows by name."""
    base = {'TC2_STANDARD', 'TC2_SYSTEM', 'TC3_MODULE', 'TC2_UTILITIES', 'TC2_MC2'}
    return all(l['name'].split(',')[0].upper() in base or 'VISU' in l['name'].upper() for l in ctx.info['libraries'])


_FMT = re.compile(r'%(?!%)[-+0-9. ]*l?([a-zA-Z])')


def check_page(ctx, name, page):
    out = []
    add = lambda level, e, msg, **kw: out.append(dict({'level': level, 'visu': name, 'element': e.id if e else None,
                                                       'type': e.type if e else None, 'message': msg}, **kw))
    scope = _Scope(ctx.model(), page.interface())
    ids, texts, seen = {}, {r['id']: r['text'] for r in ctx.rows()}, {}
    for v in page.interface():
        try:
            ctx.model().resolve(stsim.Parser(v['type']).type_())
        except KeyError:
            if known_libs_only(ctx):
                add('error', None, f'接口变量 {v["name"]} 的类型 {v["type"]} 未定义')
        except (stsim.SyntaxProblem, stsim.Unsupported):
            pass
    for e in page.elements:
        if e.id in ids:
            add('error', e, f'元素 id {e.id} 重复')
        ids[e.id] = e
        x, y, w, h = e.rect
        if x < 0 or y < 0:
            add('warning', e, f'位置在画面左上角之外：({x}, {y})')
        if e.type != 'Line' and (w < 1 or h < 1):
            add('warning', e, f'大小为 {w}×{h}，看不见')
        kinds = {}
        for n, x_, want in e.expressions():
            level, msg, t = scope.check(x_, want)
            kinds[n] = t
            if level:
                low = 'not defined' in msg and not known_libs_only(ctx)            # a member that a known structure lacks is an error in any case
                add('warning' if low else level, e, msg + ('（工程里没有，可能来自库）' if low else ''), property=n, expression=x_)
        text, tv = e.get(visu.TEXT) or '', e.get(2477733581) or ''
        fmts = _FMT.findall(text)
        if tv and not fmts:
            add('warning', e, '设置了 text_variable，但文字里没有 %s/%d/%.2f 占位符，值不会显示', property='text')
        elif fmts and not tv and e.type in visu._TEXTED:
            add('warning', e, f'文字“{text[:40]}”含占位符，但没有 text_variable', property='text_variable')
        elif fmts and tv:
            t = kinds.get('text_variable')
            if t and t[0] == 'b':
                f, num = fmts[0].lower(), t[1]
                if f in 'dixuc' and num in ('REAL', 'LREAL') or f in 'feg' and (num in stsim.INTS or num == 'BOOL') or f in 'dfixueg' and num == 'STRING':
                    add('warning', e, f'占位符 %{fmts[0]} 与变量类型 {num} 不匹配', property='text', expression=tv)
        if e.type in visu.VALUE_MEMBER and not e.get(visu.VALUE_MEMBER[e.type]):
            add('warning', e, '没有绑定变量', property='variable')
        if e.type in ('Bar', 'Slider', 'Meter180', 'Meter360'):
            a, b, m, s = (e.get(i) for i in (1404881523, 3837067714, 2867424708, 440407611))
            if None not in (a, b) and not a < b:
                add('error', e, f'刻度起点 {a:g} 不小于终点 {b:g}')
            elif m and None not in (a, b) and (b - a) / m > 60:
                add('warning', e, f'主刻度太密：{(b - a) / m:.0f} 格')
        for i, what in ((visu.TEXT, '文字'), (visu.TIP, '提示')):
            s, tid = e.get(i), e.get(visu.TEXT_ID if i == visu.TEXT else visu.TIP_ID)
            if isinstance(s, str) and s:
                if not tid and e.type == 'Button' and i == visu.TEXT:
                    add('error', e, '按钮文字没有文本列表 id，XAE 会拒绝该文件')
                elif tid and tid in texts and texts[tid].replace('\r\n', '\n') != s:
                    add('warning', e, f'{what}“{s[:30]}”的文本 id {tid} 在全局文本列表里是“{texts[tid][:30]}”，运行时显示后者')
        for a in e.actions():
            if a['action'] == 'write' and a.get('title') and (bad := title_problem(scope, a['title'])):
                add('error' if bad == 'text' else 'warning', e, f'输入框标题“{a["title"][:40]}”' + ('是说明文字：没有加单引号，XAE 编译时报“无效的表达式配置”。说明应写在 tooltip；plc_autofix 会把全部画面一次改好' if bad == 'text' else '是一个找不到的变量'), property='title')
        for ref in e.frames():
            if '.' not in ref and ref.upper() not in ctx.visus:
                add('error', e, '引用的画面不存在：' + ref, property='visu')
            elif ref.upper() == name.upper():
                add('error', e, 'Frame 引用了自己所在的画面', property='visu')
            elif '.' not in ref and len(e.frames()) == 1:
                have = {k.upper(): v for k, v in e.params().items()}
                for v in ctx.iface(ref):
                    if not have.get(v['name'].upper()):
                        add('error' if v['scope'] == 'VAR_IN_OUT' else 'warning', e, f'没有给接口变量 {v["name"]}（{v["type"]}）传值', property='params')
                    elif v['scope'] == 'VAR_IN_OUT':
                        got = scope.check(have[v['name'].upper()], False)[2]
                        try:
                            want = ctx.model().resolve(stsim.Parser(v['type'].replace('REFERENCE TO ', '')).type_())
                        except (KeyError, stsim.SyntaxProblem, stsim.Unsupported):
                            continue
                        if got and 'opaque' not in (got[0], want[0]) and got != want:
                            add('error', e, f'接口变量 {v["name"]} 需要 {v["type"]}，传入的是 {stsim.tname(got)}', property='params',
                                expression=have[v['name'].upper()])
        for a in e.actions():
            if a['action'] == 'open_visu' and a.get('visu') and '.' not in a['visu'] and a['visu'].upper() not in ctx.visus:
                add('error', e, '要切换到的画面不存在：' + a['visu'], property='actions')
            if a['action'] == 'write' and not a.get('variable') and not tv:
                add('error', e, '输入框没有要写的变量', property='actions')
        k = (e.type, e.rect)
        if k in seen and w and h:
            add('warning', e, f'与元素 {seen[k]} 完全重叠')
        seen.setdefault(k, e.id)
    live = [e for e in page.elements if e.inputs() or e.actions() or e.type in visu.VALUE_MEMBER and e.type not in ('Lamp', 'ProgressBar', 'Bar', 'Meter180', 'Meter360')]
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            ax, ay, aw, ah = a.rect
            bx, by, bw, bh = b.rect
            ox, oy = min(ax + aw, bx + bw) - max(ax, bx), min(ay + ah, by + bh) - max(ay, by)
            if ox > 0 and oy > 0 and ox * oy > 0.15 * min(max(aw * ah, 1), max(bw * bh, 1)) and a.rect != b.rect:
                add('warning', b, f'可点击区域与元素 {a.id}（{a.type}）重叠')
    return out


def _summary(issues):
    n = {k: sum(x['level'] == k for x in issues) for k in ('error', 'warning')}
    return dict(n, ok=not n['error'], **({'unresolved': k} if (k := sum('可能来自库' in x['message'] for x in issues)) else {}))


# ------------------------------------------------------------------ tools
@c.tool('visu_types', '可视化控件目录：可新建的控件类型、每种控件的属性、鼠标动作和用法。不确定控件或属性名时先看这里。',
        params={'type': c.S('只看一种控件', 40)}, group='project')
def visu_types(type=None):
    t = visu.types()
    if type:
        k = next((x for x in t if x.lower() == type.lower()), None)
        if not k:
            raise c.ToolError('INVALID_ARGS', '没有控件类型 ' + type, '可用：' + ', '.join(t))
        d = visu.MIN_SIZE.get(k, (100, 60))
        return {'type': k, 'default_size': list(d), 'properties': visu.props_of(k), 'actions': visu.ACTIONS, 'events': list(visu.EVENTS),
                'basis': f'{t[k]["seen"]} 个公开工程样本' if t[k]['seen'] else '属性编号来自公开工程样本，默认值由 XAE 补全'}
    return {'types': {k: {'default_size': list(visu.MIN_SIZE.get(k, (100, 60))), 'binds': 'BOOL' if k in visu.BOOL_VALUE else '数值' if k in visu.VALUE_MEMBER else
                          'text_variable' if k in visu._TEXTED and k != 'Frame' else None} for k in t},
            'actions': visu.ACTIONS, 'colors': '#RRGGBB', 'text_variable': '文字写 "%.1f mm"，text_variable 写变量',
            'read_only_types': '其它类型（Group、Table、TabControl、Polygon、RadioButton、EventTable 等）可读取、移动、删除，但不能新建或改属性'}


@c.tool('visu_read', '读取 PLC 工程的可视化：不给 name 时列出全部画面、管理器、文本列表和图片池；给 name 时列出该画面的接口和每个控件（id、位置、文字、绑定变量、动作）。',
        ('project',), params={'project': PROJECT, 'name': NAME, 'full': c.B('列出颜色、字体等全部属性')}, group='project')
def visu_read(project, name=None, full=False):
    x = Ctx(project)
    if name:
        p = x.page(name)
        w, h = p.size()
        return {'name': p.name, 'file': x.rel(x.visus[name.upper()]), 'size': [w, h], 'interface': p.interface(),
                'elements': [e.describe(full) for e in p.elements]}
    out = []
    for n in x.names():
        try:
            p = x.page(n)
            w, h = p.size()
            out.append({'name': n, 'file': x.rel(x.visus[n.upper()]), 'elements': len(p.elements), 'size': [w, h],
                        'interface': [v['name'] for v in p.interface()], 'uses': sorted({r for e in p.elements for r in e.frames()})})
        except c.ToolError as e:
            out.append({'name': n, 'problem': e.error})
    return {'plcproj': x.pp, 'visus': out, 'manager': _manager(x) if x.manager else None,
            'global_text_list': x.rel(x.gtl) if x.gtl else None, 'text_lists': [x.rel(i) for i in x.lists.values()],
            'image_pools': [x.rel(i) for i in x.pools.values()],
            'next': None if out else '工程还没有画面：visu_generate 从变量自动生成，或 visu_write 自己排版'}


def _finish(x, name, before, extra=None):
    added = x.support(name)
    x.save_project(before)
    if x.unicode_added:
        added.append('启用 Unicode（Use Unicode strings 和编译定义 ' + UNICODE + '，中文画面需要）')
    touched()
    issues = check_page(x, name, x.page(name))
    p = x.page(name)
    return dict({'visu': name, 'file': x.rel(x.visus[name.upper()]), 'elements': [{'id': e.id, 'type': e.type} for e in p.elements][:200], 'size': list(p.size()),
                 'added_to_project': added, 'check': _summary(issues), 'issues': issues[:40], 'evidence': 'SOURCE_ONLY', 'note': UNVERIFIED,
                 'next': 'visu_preview 看布局 → xae_open → xae_build'}, **(extra or {}))


@c.tool('visu_write', '新建一个可视化画面（或 overwrite=true 重写）：给出控件列表和可选接口变量，写成 .TcVIS 并登记到工程；缺少的可视化管理器、全局文本列表和可视化库会一起补上。写完自动检查变量和布局。',
        ('project', 'name', 'elements'),
        params={'project': WPROJECT, 'name': NAME, 'elements': c.A(ELEMENT, '控件，后面的画在上层', 300, 0), 'interface': IFACE,
                'folder': c.S('工程内文件夹，默认 VISUs', 160), 'overwrite': c.B('画面已存在时替换全部内容')}, group='workspace', readonly=False)
def visu_write(project, name, elements, interface=None, folder=None, overwrite=False):
    x = Ctx(project, True)
    before = x.text
    exists = name.upper() in x.visus
    if exists and not overwrite:
        raise c.ToolError('OBJECT_EXISTS', '已有画面 ' + name, '用 visu_edit 修改，或 overwrite=true 重写')
    if not exists and any(re.split(r'[\\/]', i['include'])[-1].rsplit('.', 1)[0].upper() == name.upper() for i in x.info['compiles']):
        raise c.ToolError('OBJECT_EXISTS', '工程里已有同名对象 ' + name)
    if exists:
        page = x.page(name)
        page.elements = []
        if interface is None:
            interface = None
    else:
        page = visu.new_page(name, x.product())
    if interface is not None:
        page.set_interface(interface)
    _each(elements, lambda i, spec: visu.build(page, _ints(spec), x.text_id, x.iface), lambda i, spec: f'第 {i + 1} 个控件（{spec.get("type")}）')
    x.pages[name.upper()] = page
    if exists:
        x.save_page(name)
    else:
        folder = _folder_ok(folder or 'VISUs')
        inc = folder + '\\' + name + '.TcVIS'
        x.visus[name.upper()] = inc
        x.add_file(inc, page.render(), folder)
    return _finish(x, name, before, {'created': not exists})


def _each(rows, do, name):
    """Does all rows, then reports every wrong one together: nobody has to try five times to learn five mistakes."""
    bad = []
    for i, spec in enumerate(rows):
        t = next((k for k in visu.types() if re.sub(r'[^a-z0-9]', '', k.lower()) == re.sub(r'[^a-z0-9]', '', str(spec.get('type')).lower())), None)
        wrong = [k for k in spec if t and k not in visu.GEOMETRY and k not in visu.SPECIAL and k not in ('id', 'type') and spec[k] is not None and not visu.prop(t, k)]
        if wrong:
            bad.append((c.ToolError('INVALID_ARGS', f'{t} 没有属性 ' + '、'.join(wrong)), i, spec, t))
            continue
        try:
            do(i, spec)
        except c.ToolError as e:
            bad.append((e, i, spec, t))
    if bad:
        e = bad[0][0]
        types = {t for _, _, _, t in bad if t}
        raise c.ToolError(e.code, '；'.join(f'{name(i, spec)}：{x.error}' for x, i, spec, _ in bad[:12]) + (f'；另有 {len(bad) - 12} 个' if len(bad) > 12 else ''),
                          e.hint if len(bad) == 1 and e.hint else '一次改完再提交。各类型可用的属性在 allowed', wrong=len(bad), allowed={t: list(visu.props_of(t)) for t in sorted(types)})


def _ints(spec):
    return {k: int(round(v)) if k in visu.GEOMETRY and isinstance(v, float) else v for k, v in spec.items()}


@c.tool('visu_edit', '修改已有画面：add 加控件，update 按 id 改属性，remove 删控件，copy 复制，align 对齐或等距分布，interface 改接口变量。没有改到的控件原样保留（包括本工具不能新建的类型）。',
        ('project', 'name'),
        params={'project': WPROJECT, 'name': NAME, 'add': c.A(ELEMENT, '新增控件', 200, 0), 'update': c.A(EDIT, '修改：id + 要改的属性', 200, 0),
                'remove': c.A(c.I('元素 id', 0), '删除的元素 id', 200, 0),
                'copy': c.A(c.O({'id': c.I('元素 id', 0), 'dx': NUM, 'dy': NUM, 'replace': c.O({}, (), '在变量和文字中替换，如 {"Axis1": "Axis2"}', True)}, ('id',)), '复制控件', 100, 0),
                'align': c.O({'ids': c.A(c.I('元素 id', 0), '元素', 100, 2), 'how': c.S('方式', enum=('left', 'right', 'top', 'bottom', 'hcenter', 'vcenter', 'distribute_h', 'distribute_v'))}, ('ids', 'how')),
                'interface': IFACE}, group='workspace', readonly=False)
def visu_edit(project, name, add=None, update=None, remove=None, copy=None, align=None, interface=None):
    if not any(v is not None for v in (add, update, remove, copy, align, interface)):
        raise c.ToolError('INVALID_ARGS', '没有要做的修改')
    x = Ctx(project, True)
    before = x.text
    page = x.page(name)
    done = {}
    if interface is not None:
        page.set_interface(interface)
        done['interface'] = len(interface)
    for i in remove or []:
        page.elements.remove(page.find(i))
    page_type = {e.id: e.type for e in page.elements}

    def change(i, spec):
        spec = _ints(spec)
        visu.apply(page, page.find(spec['id']), {k: v for k, v in spec.items() if k not in ('id', 'type')}, x.text_id, x.iface)
    _each([dict(s, type=page_type.get(s['id'])) for s in update or []], change, lambda i, spec: f'控件 {spec["id"]}（{spec.get("type") or "不存在"}）')
    new = []
    for k in copy or []:
        e = visu.clone(page, page.find(k['id']), int(k.get('dx', 20)), int(k.get('dy', 20)))
        if k.get('replace'):
            _replace(x, e, k['replace'])
        new.append(e.id)
    _each(add or [], lambda i, spec: new.append(visu.build(page, _ints(spec), x.text_id, x.iface).id), lambda i, spec: f'新增第 {i + 1} 个（{spec.get("type")}）')
    if align:
        _align(page, align['ids'], align['how'])
    x.save_page(name)
    for k, v in (('removed', remove), ('updated', update)):
        if v:
            done[k] = len(v)
    if new:
        done['new_ids'] = new
    return _finish(x, name, before, {'changes': done})


def _replace(x, e, table):
    """Rename variables and texts of a copied element."""
    for i in list(e.members):
        v = e.get(i)
        if not isinstance(v, str) or not v or i not in visu.EXPR_IDS and i not in (visu.TEXT, visu.TIP):
            continue
        n = v
        for a, b in table.items():
            n = n.replace(a, str(b))
        if n != v:
            e.set_member(i, f'<v n="Value">{visu.quoted(n)}</v>')
            if i in (visu.TEXT, visu.TIP):
                e.set_member(visu.TEXT_ID if i == visu.TEXT else visu.TIP_ID, f'<v n="Value">"{x.text_id(n)}"</v>')
    e.done()
    def sub(d):
        for a, b in table.items():
            d = {k: v.replace(a, str(b)) if isinstance(v, str) and k != 'event' and k != 'action' else v for k, v in d.items()}
        return d
    spec = {}
    if e.inputs():
        spec.update(sub(e.inputs()))
    if e.actions():
        spec['actions'] = [sub(a) for a in e.actions()]
    if e.frames() and e.params():
        spec.update(visu=e.frames()[0], params=sub(e.params()))
    if spec:
        visu.apply(None if 'visu' not in spec else x.page(x_name(x, e)), e, spec, x.text_id, x.iface)


def x_name(x, e):
    return next(p.name for p in x.pages.values() if e in p.elements)


def _align(page, ids, how):
    es = [page.find(i) for i in ids]
    r = [e.rect for e in es]
    if how.startswith('distribute'):
        k, s = (0, 2) if how.endswith('h') else (1, 3)
        order = sorted(range(len(es)), key=lambda i: r[i][k])
        lo, hi = r[order[0]][k], max(r[i][k] + r[i][s] for i in order)
        gap = (hi - lo - sum(r[i][s] for i in order)) / (len(es) - 1)
        pos = lo
        for i in order:
            _shift(es[i], **{'x' if k == 0 else 'y': round(pos)})
            pos += r[i][s] + gap
        return
    for e, (a, b, w, h) in zip(es, r):
        if how == 'left': _shift(e, x=r[0][0])
        elif how == 'right': _shift(e, x=r[0][0] + r[0][2] - w)
        elif how == 'hcenter': _shift(e, x=r[0][0] + (r[0][2] - w) // 2)
        elif how == 'top': _shift(e, y=r[0][1])
        elif how == 'bottom': _shift(e, y=r[0][1] + r[0][3] - h)
        else: _shift(e, y=r[0][1] + (r[0][3] - h) // 2)


def _shift(e, **pos):
    if e.type == 'Line':
        x, y, w, h = e.rect
        dx, dy = pos.get('x', x) - x, pos.get('y', y) - y
        pos = {'x': e.get(1357360684) + dx, 'y': e.get(669032122) + dy}
        visu._geometry(e, pos)
        e.done()
    else:
        visu.move(e, pos)


@c.tool('visu_check', '检查可视化：绑定的变量是否存在、类型是否合适、占位符是否匹配、Frame 传参、引用的画面、文本 id、重叠和越界，以及管理器和库是否齐全。index=true 时另给反向索引：每个变量用在哪些画面的哪些控件上，悬空的绑定和没有任何动作的按钮单独列出。只读，不需要 XAE。',
        ('project',), params={'project': PROJECT, 'name': NAME, 'index': c.B('返回变量到控件的反向索引'), 'text_fit': c.B('估算文字宽度，列出放不下的控件；全局文本列表里的每种译文都算'), 'screen': c.A(c.I('像素', 100, 20000), 'text_fit 时按这个屏幕 [宽, 高] 换算：画面比屏幕大就按比例缩小，字小于 9 像素时提示', 2, 2)}, group='project')
def visu_check(project, name=None, index=False, text_fit=False, screen=None):
    x = Ctx(project)
    issues, n = [], 0
    for v in [x.page(name).name] if name else x.names():
        try:
            p = x.page(v)
        except c.ToolError as e:
            issues.append({'level': 'error', 'visu': v, 'message': e.error})
            continue
        n += len(p.elements)
        issues += check_page(x, v, p)
    g = lambda level, msg: issues.append({'level': level, 'visu': None, 'message': msg})
    on_disk = plclibs.installed()
    for l in x.info['libraries']:
        if 'visu' in l['name'].lower() and plclibs.state(l, on_disk) in ('missing', 'version_missing'):
            fixed = l['kind'] == 'LibraryReference'          # a placeholder can still be resolved by XAE, a fixed reference cannot
            g('error' if fixed else 'warning', f'引用的可视化库或版本本机没有安装：{l["resolution"] or l["name"]}。' + (f'XAE 会因此加载失败，用 plc_library(action="remove", name="{l["name"]}") 移除' if fixed else '编译报库错误时在 XAE 的 References 中改为已安装的版本'))
    lamps = sum(1 for v in ([x.page(name).name] if name else x.names()) if v.upper() in x.pages for e in x.page(v).elements if visu.bad_style(e))
    if lamps:
        g('error', f'{lamps} 个灯或开关的样式名写错（3.9 及以前的版本造成），运行时不显示：用 visu_manager(repair=true) 修复')
    u = unicode_state(x)
    if u['option'] != u['define']:
        g('error', 'Unicode 的两处设置不一致，编译会报错：' + ('缺少编译定义 ' + UNICODE if u['option'] else '有编译定义 ' + UNICODE + '，但没有勾选 Use Unicode strings') + '。' + UNICODE_FIX)
    elif not u['on']:
        cn = wide_files(x) if x.visus else []
        if cn:
            g('error', f'{len(cn)} 个画面或文本列表有中文，但工程没有启用 Unicode，激活后会显示成乱码：{"、".join(cn[:8])}。' + UNICODE_FIX)
    cn = wide_strings(x) if x.visus else {}
    if cn:
        for v in [x.page(name).name] if name else x.names():
            if v.upper() not in x.pages:
                continue
            scope = _Scope(x.model(), x.page(v).interface())
            for e in x.page(v).elements:
                for n, x_, want in e.expressions():
                    last = re.search(r'([A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*$', x_ or '')
                    if last and last[1].upper() in cn:
                        t = scope.check(x_, want)[2]
                        if t and t[0] == 'b' and t[1] == 'STRING':
                            issues.append({'level': 'warning', 'visu': v, 'element': e.id, 'type': e.type, 'property': n, 'expression': x_,
                                           'message': f'STRING 变量里有中文，激活后会乱码（{cn[last[1].upper()]}）：变量改为 WSTRING，中文改用双引号写成 "文字"'})
    if x.visus:
        if not x.manager:
            g('error', '工程没有可视化管理器（.TcVMO）')
        else:
            m = _manager(x)
            if m['start_visu'] and '.' not in m['start_visu'] and m['start_visu'].upper() not in x.visus:
                g('error', f'管理器的起始画面 {m["start_visu"]} 不存在')
            if not m['clients']:
                g('info', '没有 TargetVisu/WebVisu，画面只能在 XAE 登录后查看；要在面板或浏览器显示时用 xae_visu_create 添加')
        have = {l['name'].split(',')[0].lower() for l in x.info['libraries']}
        if x.dialogs()[0] or x.dialogs()[1]:
            g('error', '画面用到数字键盘等对话框，但工程没有引用 VisuDialogs，编译会报 Unknown type VisuDialogs.…：用 plc_library(action="add", name="VisuDialogs", vendor="System") 添加，或重新写一次画面自动补上')
        there = {r['name'].lower() for r in on_disk or []}
        miss = [k for k, res in plcproj.VISU_LIBS if k.lower() not in have and (on_disk is None or plclibs.split(res)[0].lower() in there)]
        if miss:
            g('warning', '缺少可视化库引用：' + ', '.join(miss))
        if not x.gtl:
            g('warning', '工程没有全局文本列表，XAE 打开时会自动建立')
    return {'visus': [name] if name else x.names(), 'elements': n, 'check': _summary(issues), 'issues': issues[:200], **(_index(x, [x.page(name).name] if name else x.names(), issues) if index else {}), **(_fit(x, [x.page(name).name] if name else x.names(), screen) if text_fit or screen else {}), 'evidence': 'SOURCE_ONLY'}


def _fit(x, names, screen):
    """Texts that need more room than their control has. Widths are estimated: 1 em for a Chinese character, 0.55 em for others."""
    out, pages = [], []
    lists = visu.read_textlist(fs.load(x.rel(x.gtl))[0]) if x.gtl else {'languages': [], 'rows': []}
    trans = {r['id']: r['translations'] for r in lists['rows']}
    em = lambda s: sum(1.0 if ord(ch) > 0x2E80 else 0.55 for ch in s)
    for v in names:
        if v.upper() not in x.pages:
            continue
        els = x.page(v).elements
        w, h = (max([e.rect[i] + e.rect[i + 2] for e in els], default=0) for i in (0, 1))
        k = min(1.0, *(s / max(z, 1) for s, z in zip(screen, (w, h)))) if screen else 1.0
        small = set()
        for e in els:
            s = e.get(visu.TEXT) or ''
            if not s or e.type not in visu._TEXTED + ('Label',) or e.type in ('Frame', 'GroupBox'):
                continue
            font = e.get(3729828405)
            size = font.get('size', 12) if isinstance(font, dict) else 12
            if screen and size * k < 9:
                small.add(e.id)
            wide = e.rect[2] - 4
            for lang, q in [('', s)] + list(zip(lists['languages'], trans.get(e.get(visu.TEXT_ID), []))):
                if not q:
                    continue
                q = _FMT.sub(lambda m: '-99999.99' if m[1].lower() in 'feg' else '-99999' if m[1].lower() in 'diu' else 'X' * 12, q)
                rows = [em(r) * size for r in q.replace('\r', '').split('\n')]
                wrap = e.get(4134387352) == 'LINEBREAK' or str(e.get(4134387352)).endswith('LINEBREAK')
                need = max(rows)
                if wrap and need > wide > 0:
                    lines = sum(-(-r // wide) or 1 for r in rows)
                    if lines * size * 1.25 > e.rect[3]:
                        out.append({'visu': v, 'element': e.id, 'language': lang or '默认', 'text': q[:80], 'lines': int(lines), 'height': e.rect[3], 'needed_height': round(lines * size * 1.25)})
                elif need > wide:
                    out.append({'visu': v, 'element': e.id, 'language': lang or '默认', 'text': q[:80], 'width': e.rect[2], 'needed_width': round(need) + 4})
        pages.append({'visu': v, 'size': [w, h], **({'scale': round(k, 3), **({'text_below_9px': len(small)} if small else {})} if screen else {})})
    return {'text_too_long': out[:200], 'text_too_long_count': len(out), 'page_sizes': pages, 'text_fit_note': '宽度是估算值，占位符按 8 位数字计；最终以 XAE 或面板显示为准'}


def _index(x, names, issues):
    """variable -> controls that use it; the parameters of a frame count as a use on the page that passes them."""
    found, idle = {}, []
    for v in names:
        if v.upper() not in x.pages:
            continue
        p = x.page(v)
        own = {i['name'].upper() for i in p.interface()}
        for e in p.elements:
            uses = [(n, s) for n, s, _ in e.expressions()]
            for n, s in uses:
                for sym in dict.fromkeys(re.findall(r"(?<![\w.'#])[A-Za-z_]\w*(?:\.\w+|\[[^\]]*\])+|(?<![\w.'#])[A-Za-z_]\w*(?![\w.(#'])", s or '')):
                    if sym.upper() in ('TRUE', 'FALSE', 'NOT', 'AND', 'OR', 'XOR', 'MOD'):
                        continue
                    row = found.setdefault(sym if sym.split('.')[0].upper() not in own else f'{v}/{sym}', [])
                    row.append({'visu': v, 'element': e.id, 'type': e.type, 'property': n})
            if e.type == 'Button' and not any(n in ('tap_variable', 'toggle_variable') for n, _ in uses) and not e.actions():
                idle.append({'visu': v, 'element': e.id, 'text': e.get(visu.TEXT) or ''})
    broken = {(i['visu'], i.get('element'), i.get('property')) for i in issues if i['level'] == 'error' and i.get('expression')}
    return {'index': [{'symbol': k, 'used_by': r, **({'dangling': True} if any((u['visu'], u['element'], u['property']) in broken for u in r) else {})} for k, r in sorted(found.items(), key=lambda t: t[0].upper())][:600],
            'symbols': len(found), 'buttons_without_action': idle}


def _start_values(x):
    """expression -> start value of a STRING in the sources ('' when it is empty), or None. Nothing is run."""
    box = []

    def value(expr):
        from tools import repair
        try:
            if not box:
                box.append(stsim.Sim(x.model()))
            v = repair._get(box[0], None, expr)
        except Exception:                     # not a plain path, or something the simulator does not know: the path is shown instead
            if not box:
                box.append(None)
            return None
        return v if isinstance(v, str) else None
    return value


@c.tool('visu_preview', '把画面画成预览图（HTML/SVG，存到 output 文件夹）：看布局、文字和绑定变量，不需要 XAE。Frame 里代入父画面传入的变量，并在 frames 中列出每个框架的参数和显示文字。是示意图，外观以 XAE 为准。',
        ('project',), params={'project': PROJECT, 'name': NAME, 'svg': c.B('同时在结果里返回 SVG 文本')}, group='project')
def visu_preview(project, name=None, svg=False):
    x = Ctx(project)
    start, frames = _start_values(x), {}
    names = [x.page(name).name] if name else x.names()
    if not names:
        raise c.ToolError('OBJECT_NOT_FOUND', '工程里没有画面', '先用 visu_generate 或 visu_write')
    pages = lambda n: x.page(n, False) if '.' not in n else None
    parts, first = [], None
    for n in names[:40]:
        inside = []
        s = visu.svg(x.page(n), pages, start, inside)
        if inside:
            frames[n] = inside
        first = first or s
        w, h = x.page(n).size()
        parts.append(f'<h2>{n}</h2><p>{w} × {h} 像素，{len(x.page(n).elements)} 个控件</p><div class="v">{s}</div>')
    html = ('<!DOCTYPE html><html lang="zh"><meta charset="utf-8"><title>画面预览</title><style>body{font:14px/1.5 "Microsoft YaHei",Arial,sans-serif;margin:24px;'
            'background:#f3f4f6;color:#1f2933}h2{margin:24px 0 4px}p{margin:0 0 8px;color:#52606d}.v{background:#fff;border:1px solid #cbd2d9;display:inline-block;'
            'max-width:100%;overflow:auto}</style><body><p>示意图：控件外观、字体和颜色以 XAE 为准；框架里的内容已代入父画面传入的变量，其中的名称是变量初值；紫色小字是绑定的变量，鼠标停留可看元素 id 和完整变量路径。</p>' + ''.join(parts) + '</body></html>')
    f = c.output_dir() / f'visu_{re.sub(r"[^A-Za-z0-9_]", "_", name or "all")}_{time.strftime("%Y%m%d_%H%M%S")}.html'
    f.write_text(html, encoding='utf-8')
    out = {'file': 'output/' + f.name, 'visus': names[:40], 'evidence': 'SOURCE_ONLY'}
    if frames:
        out['frames'] = {n: rows[:60] for n, rows in frames.items()}
    if svg and name:
        out['svg'] = first
    return out


# ------------------------------------------------------------------ manager
def _manager(x):
    t = fs.load(x.rel(x.manager))[0]
    g = lambda n: (re.search(rf'<v n="{n}"[^>]*>"?([^"<]*)"?</v>', t) or [0, None])[1]
    clients = [{'kind': k, 'name': n} for k, n in re.findall(r'<(TargetVisu|WebVisu) Name="([^"]*)"', t)]
    return {'file': x.rel(x.manager), 'start_visu': g('StartVisu33'), 'style': g('VisuStyle'), 'best_fit': g('BestFit') == 'true',
            'unicode': unicode_state(x), 'client_size_mode': g('ClientSizeMode'), 'client_size': [int(g('ClientSizeX') or 0), int(g('ClientSizeY') or 0)],
            'input_with_limits': g('UseInputWithLimits') == 'true', 'touch': g('TouchHandlingActive') == 'true', 'clients': clients}


@c.tool('visu_manager', '可视化管理器：不给修改项时读取设置（起始画面、样式、缩放、TargetVisu/WebVisu 客户端）；remove_client 删除一个客户端；可修改起始画面、缩放和输入设置，修复已有画面的中文字体和灯样式，处理中文乱码。工程没有管理器时会建立。',
        ('project',), params={'project': PROJECT, 'start_visu': NAME, 'best_fit': c.B('按窗口缩放'), 'touch': c.B('多点触摸'),
                              'input_with_limits': c.B('输入框显示上下限'), 'remove_client': c.S('要删除的 TargetVisu 或 WebVisu 客户端名称，如 TargetVisualization', 63),
                              'repair': c.B('修复全部已有画面：启用 Unicode，中文改用中文字体和字符集，灯和开关改用正确的样式名'),
                              'unicode': c.B('激活后中文乱码时用：启用 Unicode（勾选项 Use Unicode strings 和编译定义 VISU_USEWSTRING 一起写好），不需要用户在 XAE 里勾选')},
        group='workspace', readonly=False)
def visu_manager(project, start_visu=None, best_fit=None, touch=None, input_with_limits=None, repair=None, unicode=None, remove_client=None):
    extra = {}
    if remove_client:
        extra['client_removed'] = _remove_client(project, remove_client)
    if repair:
        extra['repaired'] = repair_pages(project)
    if unicode:
        x = Ctx(project, True)
        before = x.text
        if add_unicode(x):
            x.save_project(before)
            touched()
        extra['unicode'] = {'result': 'DONE', 'changed': x.text != before, **unicode_state(x), 'next': 'xae_build(clean=true)，再由用户重新激活并下载；只做在线修改不会生效'}
    r = _visu_manager(project, start_visu, best_fit, touch, input_with_limits)
    return {**r, **extra}


def _visu_manager(project, start_visu=None, best_fit=None, touch=None, input_with_limits=None):
    edits = {'StartVisu33': start_visu, 'BestFit': best_fit, 'TouchHandlingActive': touch, 'UseInputWithLimits': input_with_limits}
    edits = {k: v for k, v in edits.items() if v is not None}
    x = Ctx(project, bool(edits))
    if not edits:
        return {'manager': _manager(x) if x.manager else None}
    before = x.text
    if start_visu:
        start_visu = edits['StartVisu33'] = x.page(start_visu).name
    if not x.manager:
        x.support(start_visu or (x.names() or [''])[0])
        x.save_project(before)
    rel = x.rel(x.manager)
    t, _, info = fs.load(rel, meta=True)
    for k, v in edits.items():
        val = f'"{v}"' if k == 'StartVisu33' else 'true' if v else 'false'
        pat = rf'(<v n="{k}"[^>]*>)[^<]*(</v>)'
        if not re.search(pat, t):
            raise c.ToolError('UNSUPPORTED', f'管理器文件里没有设置 {k}', '请在 XAE 里修改')
        t = re.sub(pat, lambda m: m[1] + val + m[2], t, count=1 if k != 'BestFit' else 0)
    more = {}
    if start_visu:
        t, done, without = client_start(t, start_visu)
        if done:
            more['clients_changed'] = done
        if without:
            more['clients_not_changed'] = without
            more['note'] = '客户端自己的起始画面在文件里没有找到对应设置，没有改。编译仍提示“没有配置启动可视化”时，在 XAE 中双击 TargetVisualization，设置 Start visualization'
    fs.save(rel, t, info)
    touched()
    return {'manager': _manager(x), 'changed': sorted(edits), **more, 'next': 'xae_open → xae_build'}


def _remove_client(project, name):
    x = Ctx(project, True)
    if not x.manager:
        raise c.ToolError('OBJECT_NOT_FOUND', '工程没有可视化管理器')
    rel = x.rel(x.manager)
    t, _, info = fs.load(rel, meta=True)
    hits = [m for m in CLIENT.finditer(t) if (re.search(r'\bName="([^"]*)"', m[0][:m[0].index('>') + 1]) or [0, ''])[1].lower() == name.lower()]
    if len(hits) != 1:
        raise c.ToolError('OBJECT_NOT_FOUND', '没有这个客户端：' + name, '不给参数调用 visu_manager 可以看到全部客户端', candidates=[k['name'] for k in _manager(x)['clients']])
    m = hits[0]
    new = t[:m.start()].rstrip(' \t') + re.sub(r'^[ \t]*\r?\n', '', t[m.end():])
    tcobj.tree(new)
    fs.save(rel, new, info)
    touched()
    left = [k['name'] for k in _manager(x)['clients']]
    return {'client': name, 'kind': m[1], 'left': left, 'note': None if left else '没有客户端了：画面不会显示，VISU_TASK 任务可以保留；要重新建用 xae_visu_create(kind="target_visu")'}


# ------------------------------------------------------------------ rename / copy / remove a page
@c.tool('visu_page', '整个画面的操作：rename 重命名（同时更新 Frame、切换画面动作和起始画面里的引用）、copy 复制成新画面、remove 移除（文件移到 workspace/_trash）。',
        ('project', 'action', 'name'), params={'project': WPROJECT, 'action': c.S('操作', enum=('rename', 'copy', 'remove')), 'name': NAME,
                                               'new_name': c.S('新画面名', 63, pattern=r'[A-Za-z_]\w*')}, group='workspace', readonly=False, destructive=True)
def visu_page(project, action, name, new_name=None):
    x = Ctx(project, True)
    before = x.text
    page = x.page(name)
    inc = x.visus[name.upper()]
    rel = x.rel(inc)
    path = fs.resolve(rel)[1]
    users = []
    for n in x.names():
        if n.upper() == name.upper():
            continue
        p = x.page(n)
        if any(r.upper() == name.upper() for e in p.elements for r in e.frames() + [a.get('visu', '') for a in e.actions()]):
            users.append(n)
    if action == 'remove':
        if users:
            raise c.ToolError('IN_USE', f'画面 {name} 还被引用：' + ', '.join(users), '先用 visu_edit 改掉这些 Frame 或动作')
        x.text = plcproj.remove_compile(x.text, inc)
        trash = fs.AREAS['workspace'] / '_trash' / time.strftime('%Y%m%d_%H%M%S')
        trash.mkdir(parents=True, exist_ok=True)
        x.save_project(before)
        history.record(rel, deleting=True)
        shutil.move(str(path), str(trash / path.name))
        fs.mark(rel, 'structure')
        touched()
        return {'removed': rel, 'moved_to': 'workspace/_trash/' + trash.name + '/' + path.name,
                'start_visu_affected': bool(x.manager and (_manager(x)['start_visu'] or '').upper() == name.upper())}
    if not new_name:
        raise c.ToolError('INVALID_ARGS', '缺少 new_name')
    if any(re.split(r'[\\/]', i['include'])[-1].rsplit('.', 1)[0].upper() == new_name.upper() for i in x.info['compiles']):
        raise c.ToolError('OBJECT_EXISTS', '工程里已有对象 ' + new_name)
    text, _, info = fs.load(rel, meta=True)
    new_inc = (inc.rsplit('\\', 1)[0] + '\\' if '\\' in inc else '') + new_name + '.TcVIS'
    text = re.sub(r'(<Visu Name=")[^"]*', lambda m: m[1] + new_name, text, count=1)
    if action == 'copy':
        import uuid
        own = {g.lower() for g in re.findall(r'\{([0-9a-fA-F\-]{36})\}', re.split(r'<TypeList>', text)[0])} | \
              {g.lower() for g in re.findall(r'<v>([0-9a-f\-]{36})</v>', text)}
        fresh = {g: str(uuid.uuid4()) for g in own if g != '0' * 8 + '-0000-0000-0000-' + '0' * 12}
        head, tail = text.split('<TypeList>', 1)
        head = re.sub(r'[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}', lambda m: fresh.get(m[0].lower(), m[0]), head)
        x.add_file(new_inc, head + '<TypeList>' + tail)
        x.save_project(before)
        touched()
        return {'file': x.rel(new_inc), 'copied_from': rel, 'next': 'visu_edit 改变量，或把 Axis1 之类的名字用 copy.replace 替换'}
    x.add_file(new_inc, text)
    x.text = plcproj.remove_compile(x.text, inc)
    x.save_project(before)
    history.record(rel, deleting=True)
    os.unlink(path)
    x.visus.pop(name.upper())
    x.visus[new_name.upper()] = new_inc
    pat = re.compile(r'(<v(?: n="(?:VisNodeRefs33|Assign33)")?>"?)' + re.escape(page.name) + r'("?</v>)', re.I)
    for n in users:
        r = x.rel(x.visus[n.upper()])
        t, _, i2 = fs.load(r, meta=True)
        fs.save(r, pat.sub(lambda m: m[1] + new_name + m[2], t), i2)
    start = False
    if x.manager and (_manager(x)['start_visu'] or '').upper() == name.upper():
        t, _, i2 = fs.load(x.rel(x.manager), meta=True)
        t = re.sub(r'(<v n="StartVisu33">)[^<]*', lambda m: f'{m[1]}"{new_name}"', t)
        t = re.sub(r'(<v n="StartVisu">")[^"<]*', lambda m: m[1] + new_name, t)
        fs.save(x.rel(x.manager), t, i2)
        start = True
    touched()
    return {'file': x.rel(new_inc), 'renamed_from': name, 'updated_visus': users, 'start_visu_updated': start, 'next': 'visu_check → xae_open → xae_build'}


# ------------------------------------------------------------------ a page from PLC variables
STATE = re.compile(r'(?i)(feedback|fault|err|ready|running|done|busy|active|status|alarm|state|valid|actual|act$|^b?in[A-Z_]|^b?out[A-Z_]|limit|sensor|ok$|is[A-Z])')
TAP = re.compile(r'(?i)(start|stop|reset|ack|quit|jog|execute|exec$|home|trigger|clear|test|save|load|next|cmd|command)')
TOGGLE = re.compile(r'(?i)(enable|enbl|en$|auto|manual|mode|select|sel$|on$|power|sim|bypass|open|close|lamp|light)')
SETPOINT = re.compile(r'(?i)(set|target|ref|param|max|min|limit|gain|time|delay|speed$|velo|acc|dec|jerk|preset|recipe|soll)')
NUMERIC = set(stsim.INTS) | set(stsim.FLOATS)


@c.tool('visu_generate', '从 PLC 变量自动生成操作画面：给程序、GVL 或功能块名（功能块会生成带接口的可复用画面），按类型和名字排成 状态灯 / 按钮和开关 / 设定值 / 显示值 四组。默认只把 controls 里点名的变量做成可操作控件，其余只显示。',
        ('project', 'source'),
        params={'project': WPROJECT, 'source': c.S('程序、GVL 或功能块名，如 MAIN', 120, pattern=r'[A-Za-z_]\w*'), 'name': c.S('画面名，默认 Visu_来源名', 63, pattern=r'[A-Za-z_]\w*'),
                'controls': c.A(c.S('变量名'), '做成按钮、开关或可输入框的变量；["*"] 表示按名字自动判断', 100, 0), 'include': c.A(c.S('变量名'), '只用这些变量', 200, 0),
                'title': c.S('画面标题', 80), 'columns': c.I('每行控件列数', 1, 4), 'overwrite': c.B('画面已存在时重写')}, group='workspace', readonly=False)
def visu_generate(project, source, name=None, controls=None, include=None, title=None, columns=2, overwrite=False):
    x = Ctx(project, True)
    m = x.model()
    u = m.top(source)
    if not u:
        raise c.ToolError('OBJECT_NOT_FOUND', '工程中没有 ' + source, '用 plc_project_tree 查看程序、GVL 和功能块名')
    kind = 'GVL' if u.kind == 'GVL' else u.header.get('kind')
    if kind not in ('PROGRAM', 'GVL', 'FUNCTION_BLOCK'):
        raise c.ToolError('INVALID_ARGS', f'{source} 是 {kind}，不能生成画面', '给程序、GVL 或功能块名')
    fb = kind == 'FUNCTION_BLOCK'
    base = 'fb' + re.sub(r'(?i)^fb_?', '', u.obj) if fb else u.obj
    want = {v.split('.')[-1].upper() for v in include} if include else None
    ctl = {v.split('.')[-1].upper() for v in controls or []}
    auto = '*' in ctl
    fields = {}
    for unit in reversed(m.chain(u.obj)):
        for v in st.vars_of(unit.decl_text):
            fields[v['name'].upper()] = v
    missing = [v for v in (want or set()) | (ctl - {'*'}) if v not in fields]
    if missing:
        raise c.ToolError('OBJECT_NOT_FOUND', f'{source} 里没有变量 {missing[0]}', '变量：' + ', '.join(v['name'] for v in fields.values())[:400])
    groups, skipped = {'state': [], 'command': [], 'set': [], 'value': []}, []
    scope = _Scope(m, [{'name': base, 'type': u.obj}] if fb else [])
    for k, v in fields.items():
        if want is not None and k not in want:
            continue
        if fb and v['scope'].split()[0] not in ('VAR_INPUT', 'VAR_OUTPUT'):
            continue
        if 'CONSTANT' in v['scope'] and k not in ctl:
            continue
        path = f'{base}.{v["name"]}'
        t = scope.check(path, False)[2] or ('opaque',)
        n, hw, out = v['name'], bool(v.get('at')), v['scope'].startswith('VAR_OUTPUT')
        op = k in ctl or auto and not hw and not out
        if hw and v['at'].upper().startswith('%I') and k in ctl:
            raise c.ToolError('INVALID_ARGS', f'{n} 映射到输入 {v["at"]}，不能从画面写', '画面写普通变量，由程序决定如何使用')
        if t == ('b', 'BOOL'):
            if op and (k in ctl or (TAP.search(n) or TOGGLE.search(n)) and not STATE.search(n)):
                groups['command'].append((n, path, 'tap' if TAP.search(n) and not re.search(r'(?i)enable', n) else 'toggle'))
            else:
                groups['state'].append((n, path, 'Red' if re.search(r'(?i)(fault|err|alarm|limit)', n) else 'Green'))
        elif t[0] in ('b', 'enum') and (t[0] == 'enum' or t[1] in NUMERIC or t[1] == 'STRING' or t[1] in stsim.TIMES):
            f = '%.2f' if t[1] in stsim.FLOATS else '%s' if t[1] == 'STRING' or t[1] in stsim.TIMES else '%d'
            write = t[1] in NUMERIC and op and (k in ctl or SETPOINT.search(n) and not STATE.search(n))
            groups['set' if write else 'value'].append((n, path, f))
        else:
            skipped.append({'name': n, 'type': v['type']})
    if not any(groups.values()):
        raise c.ToolError('INVALID_ARGS', f'{source} 没有能直接显示的变量', '结构和数组请用 visu_write 指定成员，如 GVL.stAxis.fPos')
    els = _layout(groups, title or u.obj, columns)
    vname = name or 'Visu_' + u.obj
    r = visu_write(project, vname, els, interface=[{'name': base, 'type': u.obj}] if fb else None, overwrite=overwrite)
    now = Ctx(project)
    if not now.manager or not _manager(now)['clients']:
        r['no_client'] = '工程还没有显示画面的客户端：xae_open 后调用 xae_visu_create(kind="target_visu")，会同时建立 VISU_TASK；浏览器显示用 web_visu'
    r['bindings'] = {k: [g[1] for g in v] for k, v in groups.items() if v}
    if skipped:
        r['not_shown'] = skipped[:40]
    if fb:
        r['use'] = f'在其它画面放 Frame：{{"type":"Frame","visu":"{vname}","params":{{"{base}":"MAIN.实例名"}}}}'
    if fb and (groups['command'] or groups['set']):
        r['caution'] = '画面直接写功能块输入。如果程序调用功能块时给这些输入赋值，画面写入的值每周期都会被覆盖'
    if groups['state'] and not groups['command'] and not controls:
        r['hint'] = '只生成了显示控件；要按钮或可输入框时在 controls 里点名变量'
    return r


def _layout(groups, title, columns):
    cw, gap, y = 250, 16, 62
    width = columns * cw + (columns + 1) * gap
    els = [{'type': 'Rectangle', 'x': 0, 'y': 0, 'width': width, 'height': 44, 'fill_color': '#2F4B6E', 'frame_color': '#2F4B6E', 'text': title,
            'text_color': '#FFFFFF', 'font_size': 18, 'bold': True}]
    for key, head, row in (('state', '状态', 40), ('command', '操作', 48), ('set', '设定值', 38), ('value', '显示值', 38)):
        items = groups[key]
        if not items:
            continue
        rows = -(-len(items) // columns)
        els.append({'type': 'GroupBox', 'x': gap // 2, 'y': y, 'width': width - gap, 'height': rows * row + 34, 'text': head})
        for i, (n, path, k) in enumerate(items):
            x0, y0 = gap + (i % columns) * (cw + gap), y + 24 + (i // columns) * row
            if key == 'state':
                els += [{'type': 'Lamp', 'x': x0, 'y': y0, 'width': 30, 'height': 30, 'variable': path, 'style': k},
                        {'type': 'Label', 'x': x0 + 36, 'y': y0 + 2, 'width': cw - 40, 'height': 26, 'text': n, 'h_align': 'LEFT'}]
            elif key == 'command':
                els.append({'type': 'Button', 'x': x0, 'y': y0, 'width': cw - 8, 'height': 38, 'text': n + ('' if k == 'tap' else '（切换）'), 'color_variable': path,
                            'button_alarm_color': '#7FC97F', ('tap_variable' if k == 'tap' else 'toggle_variable'): path})
            else:
                els += [{'type': 'Label', 'x': x0, 'y': y0, 'width': 130, 'height': 28, 'text': n, 'h_align': 'LEFT'},
                        dict({'type': 'TextField', 'x': x0 + 134, 'y': y0, 'width': cw - 142, 'height': 28, 'text': k, 'text_variable': path},
                             **({'actions': [{'action': 'write', 'input': 'Numpad', 'title': n}], 'fill_color': '#FFFFE1'} if key == 'set' else {'fill_color': '#EEF1F4'}))]
        y += rows * row + 34 + 18
    return els


# ------------------------------------------------------------------ through XAE
def _file_of(root):
    """The .plcproj of a PLC in the tree (TIPC^PLC1^PLC1 Project), or None."""
    from tools import automation
    try:
        return automation._plc_file(root.split('^')[1])
    except c.ToolError:
        return None


def _own_dialogs(root):
    f = _file_of(root)
    return ensure_dialogs(f) if f else None


def _set_client_start(root):
    """A new client has no start page of its own. XAE has to write the client first; then the setting is changed in the file and loaded."""
    from tools import automation
    f = _file_of(root)
    if not f:
        return {}
    automation.save()
    x = Ctx(f, True)
    first = (_manager(x)['start_visu'] if x.manager else None) or (x.names()[0] if len(x.names()) == 1 else None)
    if not first or not CLIENT.search(fs.load(x.rel(x.manager))[0]):
        return {}
    r = visu_manager(f, start_visu=first)
    automation.ensure_open(c.STATE['solution'])
    return {'start_visu': first, **({'start_visu_note': r['note'], 'client_settings': r['clients_not_changed']} if r.get('note') else {})}


NATIVE = {'manager': (620, None), 'visu': (619, None), 'target_visu': (624, 'manager'), 'web_visu': (630, 'manager'), 'text_list': (626, None), 'image_pool': (628, None)}


@c.tool('xae_visu_create', '让已打开的 XAE 自己创建可视化对象：manager 管理器、visu 空画面、target_visu 面板客户端、web_visu 浏览器客户端、text_list 文本列表、image_pool 图片池。客户端会让 XAE 自动建立 VISU_TASK。创建后用 visu_edit 加控件。',
        ('kind',), params={'kind': c.S('种类', enum=tuple(NATIVE)), 'name': c.S('名称；manager/target_visu/web_visu 可省略', 63), 'folder': c.S('PLC 工程内文件夹，默认 visu 等放 VISUs', 160),
                           'plc': c.S('PLC 名称', 63)}, group='automation', readonly=False)
def visu_create(kind, name=None, folder=None, plc=None):
    from tools import engineering as eng
    kind = kind.lower()
    eng._need_open()
    root = eng._plc_project(plc)['project_path']
    sub, under = NATIVE[kind]
    if under and _own_dialogs(root):                # a client compiles the dialogs of the manager: the library must be there first
        from tools import automation
        automation.ensure_open(c.STATE['solution'])
    kids = eng._children(root) or []
    mgr = next((k['name'] for k in kids if re.search(r'(?i)visuali[sz]ation ?manager|可视化管理器|视图管理器|visualisierungsmanager', k['name'])), None)
    if kind == 'manager' and mgr:
        raise c.ToolError('OBJECT_EXISTS', '工程已有可视化管理器：' + mgr)
    done = []
    def create(parent, nm, st_):
        done.append(eng._create({'parent': parent, 'name': nm, 'subtype': st_, 'info': ''}))
        return done[-1]
    if kind != 'manager' and not mgr and kind in ('visu', 'target_visu', 'web_visu'):
        mgr = create(root, 'Visualization Manager', 620).get('name') or 'Visualization Manager'
    if under:
        parent, nm = root + '^' + mgr, name or {'target_visu': 'TargetVisualization', 'web_visu': 'WebVisualization'}[kind]
    elif kind == 'manager':
        parent, nm = root, name or 'Visualization Manager'
    else:
        if not name or not st.valid_ident(name):
            raise c.ToolError('INVALID_ARGS', '需要合法的 name')
        nm, parent = name, root
        for part in _folder_ok(folder or 'VISUs').split('\\'):
            if not any(k['name'].lower() == part.lower() for k in eng._children(parent) or []):
                create(parent, part, 601)
            parent += '^' + part
    create(parent, nm, sub)
    r = eng._modified({'created': [d.get('path') for d in done], 'evidence': 'NATIVE_XAE' if eng.automation.BRIDGE_IS_REAL() else 'MOCK'})
    if under:
        r.update(_set_client_start(root))
    if kind == 'target_visu':
        r['license'] = 'TargetVisu 在运行时需要 TF1800（PLC HMI）许可证'
    if kind == 'web_visu':
        r['license'] = 'WebVisu 在运行时需要 TF1810（PLC HMI Web）许可证'
    r['next'] = {'visu': f'visu_edit(name="{nm}", add=[…])', 'manager': 'visu_manager 设置起始画面'}.get(kind, 'visu_check')
    return r


# ------------------------------------------------------------------ text lists and image pools
@c.tool('plc_textlist', '文本列表和图片池：list 列出；read 读取一个列表（多语言、id、文字）；write 新建或整体改写一个文本列表（下拉框、动态文字、多语言）；translate 给全局文本列表补译文。',
        ('project',), params={'project': PROJECT, 'action': c.S('默认 list', enum=('list', 'read', 'write', 'translate')), 'name': c.S('列表名；省略时 read/translate 用全局文本列表', 63, pattern=r'[A-Za-z_]\w*'),
                              'languages': c.A(c.S('语言名', 40), '译文语言，如 ["English","German"]', 12, 0),
                              'rows': c.A(c.O({'id': c.S('文本 id，下拉框用 "0","1",…', 60), 'text': c.S('默认文字', 500, min_len=0), 'translations': c.A(c.S('译文', 500, min_len=0), '与 languages 对应', 12, 0)},
                                              ('text',)), '行', 1000, 0), 'folder': c.S('新列表所在文件夹，默认 VISUs', 160)}, group='workspace', readonly=False)
def textlist(project, action='list', name=None, languages=None, rows=None, folder=None):
    x = Ctx(project, action in ('write', 'translate'))
    if action == 'list':
        out = []
        for i in ([x.gtl] if x.gtl else []) + list(x.lists.values()):
            t = visu.read_textlist(fs.load(x.rel(i))[0])
            out.append({'name': t['name'], 'file': x.rel(i), 'global': t['global'], 'languages': t['languages'], 'rows': len([r for r in t['rows'] if r['id']])})
        pools = [dict(visu.read_images(fs.load(x.rel(i))[0]), file=x.rel(i)) for i in x.pools.values()]
        return {'text_lists': out, 'image_pools': pools}
    inc = x.lists.get((name or '').upper()) if name and name.upper() != 'GLOBALTEXTLIST' else x.gtl
    if action == 'read':
        if not inc:
            raise c.ToolError('OBJECT_NOT_FOUND', '没有文本列表 ' + str(name or 'GlobalTextList'))
        t = visu.read_textlist(fs.load(x.rel(inc))[0])
        t['rows'] = [r for r in t['rows'] if r['id']][:2000]
        return dict(t, file=x.rel(inc))
    if action == 'translate':
        if not inc or not languages or not rows:
            raise c.ToolError('INVALID_ARGS', 'translate 需要已有列表、languages 和 rows（text 或 id + translations）')
        rel = x.rel(inc)
        old, _, info = fs.load(rel, meta=True)
        t = visu.read_textlist(old)
        langs = list(t['languages']) + [l for l in languages if l not in t['languages']]
        by = {r['id']: r for r in t['rows'] if r['id']}
        done, unknown = 0, []
        for r in rows:
            hit = by.get(r.get('id')) if r.get('id') else next((v for v in by.values() if v['text'] == r['text']), None)
            if not hit:
                unknown.append(r['text'])
                continue
            tr = (list(hit['translations']) + [''] * len(langs))[:len(langs)]
            for l, s in zip(languages, r.get('translations') or []):
                tr[langs.index(l)] = s
            hit['translations'] = tr
            done += 1
        fs.save(rel, visu.write_textlist(t['name'], list(by.values()), langs, old=old), info)
        touched()
        return {'file': rel, 'languages': langs, 'translated': done, 'unknown': unknown, 'missing': [r['text'] for r in by.values() if not all((r.get('translations') or ['']))][:100]}
    if not name or rows is None:
        raise c.ToolError('INVALID_ARGS', 'write 需要 name 和 rows')
    if name.upper() == 'GLOBALTEXTLIST':
        raise c.ToolError('INVALID_ARGS', '全局文本列表由画面文字维护，只能 translate')
    data = [dict(r, id=r.get('id') or str(i)) for i, r in enumerate(rows)]
    if len({r['id'] for r in data}) != len(data):
        raise c.ToolError('INVALID_ARGS', '文本 id 重复')
    if inc:
        rel = x.rel(inc)
        old, _, info = fs.load(rel, meta=True)
        fs.save(rel, visu.write_textlist(name, data, languages or visu.read_textlist(old)['languages'], old=old), info)
    else:
        before = x.text
        folder = _folder_ok(folder or 'VISUs')
        rel = x.add_file(folder + '\\' + name + '.TcTLO', visu.write_textlist(name, data, languages or [], product=x.product()), folder)
        x.save_project(before)
    touched()
    return {'file': rel, 'rows': len(data), 'languages': languages or [], 'evidence': 'SOURCE_ONLY', 'next': 'ComboBoxInteger 的 text_list 写 ' + name}
