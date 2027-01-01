"""Sandboxed file access.

Areas:
  projects/   staged read-only copies (path given without prefix, or with "projects/")
  workspace/  writable working copies (path starts with "workspace/")
  evidence/   read-only test reports and exported records (path starts with "evidence/")
              a name listed in workspace/_linked.json is not a copy but the person's own project folder, taken in by project_attach
              after a yes on this PC; everything below holds for it in the same way
  @name/      read-only project roots configured in settings.json "project_roots" (e.g. "@d/Line1/Line1.sln")
Links, junctions, hard links, absolute paths, drive letters, ADS streams and ".." are refused.
"""
import json, os, re, stat, hashlib, posixpath, tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
import common as c

AREAS = {'projects': c.ROOT / 'projects', 'workspace': c.ROOT / 'workspace', 'evidence': c.ROOT / 'evidence'}
TYPES = {'.tcpou', '.tcgvl', '.tcdut', '.tcio', '.tcitf', '.tctto', '.plcproj', '.tsproj', '.xti', '.sln', '.st',
         '.tcvis', '.tcvmo', '.tcgtlo', '.tctlo', '.tcipo', '.tcscopex', '.tcmproj', '.splcproj', '.sal', '.sds', '.xml', '.tmc'}
EVIDENCE = {'.docx', '.xlsx', '.xlsm', '.csv'}      # test reports and exports: never written, never opened in another program
CODE = {'.cpp', '.cc', '.cxx', '.c', '.h', '.hpp', '.hxx', '.inl', '.rc', '.def', '.vcxproj', '.filters'}      # TwinCAT C++: read and written by lib/cpp.py
ALL = TYPES | CODE
RESERVED = re.compile(r'(?i)(?:CON|PRN|AUX|NUL|COM\d|LPT\d|CONIN\$|CONOUT\$)(?:\.|$)')      # Windows opens a device under these names, in any folder
BIG = {'.tsproj', '.xti', '.tcvis', '.tcgtlo', '.tcscopex', '.sal', '.xml', '.tmc'}


SKIP = {'.vs', '.git', '.svn', '_boot', '_compileinfo', '_libraries', '_tcmcp_trash', 'obj', 'bin'}


def walk(root):
    """The files of a project, without the folders that hold no sources."""
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP]
        for n in names:
            yield Path(folder) / n


def linked(p):
    s = os.lstat(p)
    return bool(stat.S_ISLNK(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 1024
                or (stat.S_ISREG(s.st_mode) and s.st_nlink > 1))


def roots():
    """External read-only roots from settings: {"@name": Path}."""
    out = {}
    for name, path in (c.settings().get('project_roots') or {}).items():
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_]{1,30}', name) or not isinstance(path, str):
            continue
        p = Path(path)
        if p.is_absolute() and p.is_dir():
            out['@' + name] = p
    return out


_links = {'stamp': None, 'rows': {}}


def links_file():
    return AREAS['workspace'] / '_linked.json'


def link_rows():
    """{name: {'path', 'on', 'time', 'backup'}}; a name stays with its folder when it is switched off, so its history can never meet another project."""
    f = links_file()
    try:
        s = f.stat()
        stamp = (str(f), s.st_mtime_ns, s.st_size)
        if _links['stamp'] != stamp:
            _links.update(rows=json.loads(f.read_text(encoding='utf-8')), stamp=stamp)
    except (OSError, ValueError):
        _links.update(rows={}, stamp=None)
    return _links['rows']


def links():
    """{name: folder} of the person's own projects that may be changed in place."""
    return {n: Path(r['path']) for n, r in link_rows().items() if r.get('on')}


def place(name):
    """The folder of a working copy, or of a project that is changed in place."""
    return links().get(name) or AREAS['workspace'] / name


def base_of(area):
    if area in AREAS:
        return AREAS[area]
    r = roots()
    if area not in r:
        raise c.ToolError('PATH_NOT_ALLOWED', f'没有配置工程目录 {area}', '在 settings.json 的 project_roots 中添加，如 {"d": "D:\\\\TwinCAT\\\\Projects"}')
    return r[area]


def split(rel):
    """Return (area, parts). Raise ToolError for anything outside the sandbox."""
    if not isinstance(rel, str) or not rel.strip():
        raise c.ToolError('PATH_NOT_ALLOWED', '路径为空', '使用 project_list 返回的相对路径')
    chunks = rel.replace('\\', '/').strip('/').split('/')
    area = 'projects'
    if chunks[0].lower() in AREAS:
        area = chunks[0].lower()
        chunks = chunks[1:]
    elif chunks[0].startswith('@'):
        area = chunks[0]
        base_of(area)
        chunks = chunks[1:]
    if not chunks or any(not a or a in ('.', '..') or ':' in a or a.endswith((' ', '.')) or a.startswith(' ') or RESERVED.match(a) for a in chunks):
        raise c.ToolError('PATH_NOT_ALLOWED', '只能使用 projects/ 或 workspace/ 下的相对路径：' + rel,
                          '只写相对路径，例如 DemoMachine/DemoMachine.sln 或 workspace/DemoMachine_1/DemoMachine.sln')
    return area, chunks


def resolve(rel, must_exist=True, kinds=TYPES, allow_dir=False):
    area, chunks = split(rel)
    base = base_of(area)
    if area in AREAS:
        base.mkdir(exist_ok=True)
    if linked(base):
        raise c.ToolError('PATH_NOT_ALLOWED', area + ' 目录不能是链接')
    p, inner = base, chunks
    if area == 'workspace' and chunks[0] in links():
        p, inner = links()[chunks[0]], chunks[1:]
        if not p.is_dir() or linked(p):
            raise c.ToolError('FILE_NOT_FOUND', f'直接修改的工程文件夹不在了：{p}', '确认磁盘已连接、文件夹没有改名；不再需要时用 project_attach(detach="workspace/' + chunks[0] + '")')
        base = p
    for part in inner:
        p = p / part
        if p.exists() and linked(p):
            raise c.ToolError('PATH_NOT_ALLOWED', '不支持目录联接或链接文件：' + rel)
    if not p.resolve().is_relative_to(base.resolve()):
        raise c.ToolError('PATH_NOT_ALLOWED', '路径越界：' + rel)
    if must_exist and not p.exists():
        raise c.ToolError('FILE_NOT_FOUND', '找不到：' + rel,
                          '用 project_list 或 workspace_list 查看实际文件名' if area == 'projects' else 'evidence/ 里没有这个文件；文件在 AI 所在电脑上时，用 file_upload 传到离线机' if area == 'evidence' else '用 workspace_list 查看工作区')
    if p.exists() and p.is_dir():
        if not allow_dir:
            raise c.ToolError('PATH_NOT_ALLOWED', '这是文件夹，需要文件：' + rel)
    elif kinds is not None and p.suffix.lower() not in kinds:
        raise c.ToolError('PATH_NOT_ALLOWED', '不支持的文件类型：' + p.suffix,
                          '支持 ' + ' '.join(sorted(kinds)))
    return area, p, norm(area, chunks)


class Batch:
    """Reads the many files of one project within one call.

    Every rule of resolve() applies to every file. The only saving: the area and a folder that this
    call has already accepted are not looked up again, and a file is looked up once instead of
    once per rule. Whatever is not a plain file in a plain folder goes through resolve() itself.
    An object is made for one call and dropped, so a later change on the disk is always seen.
    """
    ODD = re.compile(r'[~\x00-\x1f"*<>|?]')               # signs Windows reads in its own way

    def __init__(self, first):
        """first: a file of the project that resolve() accepts."""
        _, p, rel = resolve(first)
        self.prefix = rel[:rel.rfind('/') + 1]                    # relative folder of the project, with its area
        self.root = str(p.parent) + os.sep
        self.good = {''}

    def join(self, first, include):
        """Same as join(first, include); a plain name below the project folder needs no further look."""
        inc = include.replace('\\', '/')
        if '%' in inc or ':' in inc or not self.plain(inc):
            return join(first, include)
        return self.prefix + inc

    def plain(self, inner):
        if not self.prefix and (inner[0:1] == '@' or inner.split('/', 1)[0].lower() in AREAS):
            return False                                          # the name of an area, not of a folder
        return all(a and a not in ('.', '..') and a[-1] not in ' .' and a[0] != ' ' and not RESERVED.match(a) and not self.ODD.search(a) for a in inner.split('/'))

    def path(self, rel):
        """The checked path of an existing source file."""
        inner = rel[len(self.prefix):]
        if not rel.startswith(self.prefix) or ':' in inner or '\\' in inner or not self.plain(inner):
            return resolve(rel)[1]
        folder, _, name = inner.rpartition('/')
        try:
            if folder not in self.good:
                at = ''
                for part in folder.split('/'):
                    at += part
                    if at not in self.good:
                        s = os.lstat(self.root + at)
                        if not stat.S_ISDIR(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 1024:
                            return resolve(rel)[1]
                        self.good.add(at)
                    at += '/'
            full = self.root + inner
            s = os.lstat(full)
        except OSError:
            return resolve(rel)[1]
        if not stat.S_ISREG(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 1024 or s.st_nlink > 1 \
                or os.path.splitext(name)[1].lower() not in TYPES:
            return resolve(rel)[1]
        return Path(full)

    def load(self, rel):
        """(text, sha256) as load() gives them."""
        return read(self.path(rel), rel)[:2]


def norm(area, chunks):
    prefix = '' if area == 'projects' else area + '/'
    return prefix + '/'.join(chunks)


def rel_of(p):
    """Inverse of resolve for a path known to be inside an area."""
    p = Path(p)
    for name, base in links().items():
        try:
            return norm('workspace', (name,) + p.resolve().relative_to(base.resolve()).parts)
        except ValueError:
            continue
    for area, base in list(AREAS.items()) + list(roots().items()):
        try:
            r = p.resolve().relative_to(base.resolve())
            return norm(area, r.parts)
        except ValueError:
            continue
    raise c.ToolError('PATH_NOT_ALLOWED', '路径不在 projects/ 或 workspace/ 中')


def join(rel_file, include):
    """Resolve a project-relative include (e.g. 'POUs\\MAIN.TcPOU') next to rel_file."""
    include = re.sub(r'%(2[0-9A-F]|3[BF]|40)', lambda m: chr(int(m[1], 16)), include)      # MSBuild writes ( ) and similar as %28 %29
    area, chunks = split(rel_file)
    folder = '/'.join(chunks[:-1])
    joined = posixpath.normpath(posixpath.join(folder, include.replace('\\', '/')))
    if joined.startswith('..') or joined.startswith('/'):
        raise c.ToolError('PATH_NOT_ALLOWED', '引用越出项目目录：' + include)
    return norm(area, joined.split('/'))


def limit_for(p):
    lim = c.settings()['limits']
    return int((lim['max_config_mib'] if p.suffix.lower() in BIG else lim['max_file_mib']) * 1024 * 1024)


ACP = None               # the ANSI code page of this Windows; tests set it
_DECLARED = re.compile(r'^(\s*<\?xml\b[^>]*?\bencoding\s*=\s*["\'])([\w.:-]+)(["\'])')


def _codepage():
    if ACP:
        return ACP
    if os.name == 'nt':
        import ctypes
        n = ctypes.windll.kernel32.GetACP()
        return 'gb18030' if n in (936, 65001) else f'cp{n}'
    return 'gb18030'


def _ansi(data):
    """The text of an XML project file that is not UTF-8, or None. XAE on a Chinese Windows can save such a file in GBK. Parts of it
    may still be UTF-8, so each line is judged by itself. Only a result that is valid XML counts: nothing is guessed."""
    raw = data[3:] if data.startswith(b'\xef\xbb\xbf') else data
    if not raw.lstrip().startswith(b'<') or b'\0' in raw:
        return None
    m = _DECLARED.match(raw[:200].decode('latin-1'))
    names = [m[2]] if m and m[2].lower() not in ('utf-8', 'utf8') else []
    for enc in names + [_codepage()]:
        try:
            enc = 'gb18030' if enc.lower() in ('gbk', 'gb2312', 'cp936', 'x-cp936') else enc
            lines = []
            for line in raw.split(b'\n'):
                try:
                    t = line.decode('utf-8')
                    # Two GBK bytes can look like one UTF-8 letter of another script; Chinese in UTF-8 has three bytes.
                    if not t.isascii() and all(ord(ch) < 0x800 for ch in t):
                        t = line.decode(enc)
                except UnicodeDecodeError:
                    t = line.decode(enc)
                lines.append(t)
            text = _DECLARED.sub(r'\g<1>utf-8\3', '\n'.join(lines), count=1)
            ET.fromstring(text.encode('utf-8'))
            return text, enc
        except (LookupError, UnicodeError, ET.ParseError):
            continue
    return None


def is_utf8(data):
    try:
        data.decode('utf-16' if data[:2] in (b'\xff\xfe', b'\xfe\xff') else 'utf-8')
        return True
    except UnicodeError:
        return False


def text_of(path):
    """The text of a project file for reading only, whatever XAE saved it in."""
    data = Path(path).read_bytes()
    try:
        return decode(data)[0].replace('\r\n', '\n')
    except UnicodeError:
        return data.decode('utf-8-sig', 'replace').replace('\r\n', '\n')


def decode(data):
    try:
        return _decode(data)
    except UnicodeError:
        got = _ansi(data)
        if not got:
            raise
        return got[0], {'encoding': 'utf-8', 'bom': False, 'was': got[1]}       # written back as UTF-8


def _decode(data):
    if data.startswith(b'\xff\xfe') or data.startswith(b'\xfe\xff'):
        return data.decode('utf-16'), {'encoding': 'utf-16', 'bom': True}
    if data.startswith(b'\xef\xbb\xbf'):
        return data[3:].decode('utf-8'), {'encoding': 'utf-8', 'bom': True}
    return data.decode('utf-8'), {'encoding': 'utf-8', 'bom': False}


def load(rel, meta=False):
    _, p, nrel = resolve(rel)
    text, digest, info = read(p, nrel)
    return (text, digest, info) if meta else (text, digest)


def read(p, nrel):
    """(text, sha256, encoding and line ends) of a file that resolve() or a Batch has accepted."""
    mx = limit_for(p)
    with open(p, 'rb') as stream:
        data = stream.read(mx + 1)
    if len(data) > mx:
        raise c.ToolError('FILE_TOO_LARGE', f'文件大于 {mx // 1048576} MiB：{nrel}', '拆分文件或在 settings.json 的 limits 中调整')
    try:
        text, info = decode(data)
    except UnicodeError:
        raise c.ToolError('ENCODING', '文件编码无法识别：' + nrel, '需要 UTF-8 或带 BOM 的 UTF-16')
    info['newline'] = '\r\n' if '\r\n' in text else '\n'
    return text, hashlib.sha256(data).hexdigest(), info


def save(rel, text, info=None, create=False, kinds=TYPES):
    """Atomic write inside workspace/ only, keeping BOM/encoding/newline style."""
    area, p, nrel = resolve(rel, must_exist=not create, kinds=kinds)
    if area != 'workspace':
        raise c.ToolError('READ_ONLY', 'projects/ 是只读副本，不能写入：' + nrel,
                          '先用 project_checkout 检出到 workspace/，再修改 workspace/ 下的文件')
    info = info or {'encoding': 'utf-8', 'bom': True, 'newline': '\r\n'}
    body = text.replace('\r\n', '\n')
    if info.get('newline', '\r\n') == '\r\n':
        body = body.replace('\n', '\r\n')
    if info['encoding'] == 'utf-16':
        data = body.encode('utf-16')
    else:
        data = (b'\xef\xbb\xbf' if info.get('bom') else b'') + body.encode('utf-8')
    if len(data) > limit_for(p):
        raise c.ToolError('FILE_TOO_LARGE', '写入内容过大')
    text_only = not create and p.suffix.lower() in ('.tcpou', '.tcgvl', '.tcdut', '.tcio', '.tcitf')
    write(p, nrel, data, 'text' if text_only else 'structure')
    return nrel, hashlib.sha256(data).hexdigest()


def write(p, nrel, data, kind):
    """Atomic write of a file that resolve() has accepted. The old state goes to the history first."""
    from lib import history
    history.record(nrel)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.tcmcp-', dir=str(p.parent))
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        os.replace(tmp, p)
    except BaseException as ex:
        try: os.unlink(tmp)
        except OSError: pass
        if isinstance(ex, PermissionError):
            raise c.ToolError('FILE_LOCKED', '文件被占用，无法写入：' + nrel,
                              '可能是 XAE 正打开着该文件：先 xae_close，修改后再 xae_open')
        raise
    if p.suffix.lower() != '.tcscopex':        # a drawing of curves: neither the build nor the open project depends on it
        mark(nrel, kind)


def mark(rel, kind):
    """Note an edit the open XAE has to take over: 'text' in place, 'structure' by reloading, 'source' (C++) is read from disk by the compiler."""
    if rel.startswith('workspace/'):
        c.marked(rel.split('/')[1])
    if rel.startswith('workspace/') and c.DIRTY.get(rel) != 'structure':
        c.DIRTY[rel] = kind
