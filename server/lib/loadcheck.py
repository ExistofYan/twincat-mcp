"""Can XAE load this solution? Reads the files that XAE reads while loading, without XAE: a file that is missing or not valid XML
is found in a moment, not after minutes of waiting. Also remembers when a solution was last loaded, so that a failed load can name
the files that changed since then."""
import json, os, re, time
import common as c
from lib import fs, plcproj, tcobj

L = tcobj.local
XML = {'.tcpou', '.tcdut', '.tcgvl', '.tcio', '.tcvis', '.tcvmo', '.tctto', '.tcgtlo', '.tctlo', '.tcipo', '.tcrmo', '.tcimo'}
PROJECT = XML | {'.tsproj', '.xti', '.plcproj', '.tcitf'}
KEPT = fs.TYPES | {'.xti', '.tctto', '.tcvmo', '.tcgtlo', '.tctlo', '.tcvis'}


def _xml(path):
    """None, or why XAE cannot read this file."""
    try:
        data = path.read_bytes()
    except OSError as e:
        return '不能读取：' + type(e).__name__
    if not data.strip():
        return '文件是空的'
    if re.search(rb'(?m)^(<{7} |>{7} )', data):
        return '文件里有未处理的合并冲突标记'
    try:
        tcobj.tree(fs.decode(data)[0])
    except (c.ToolError, UnicodeError) as e:
        return '不是有效的 XML：' + (getattr(e, 'error', None) or str(e))[:160]
    return None


def repair(sln):
    """Turns the project files that XAE saved in the code page of Windows back into UTF-8. XAE must be about to load them, or must
    have let go of them. -> their names. A file whose text cannot be recovered is left as it is; check() then names it."""
    _, path, _ = fs.resolve(sln)
    done = []
    for p in _files(path.parent):
        if p.suffix.lower() not in PROJECT:
            continue
        try:
            data = p.read_bytes()
            if fs.is_utf8(data):
                continue
            text, info = fs.decode(data)
        except (OSError, UnicodeError):
            continue
        rel = fs.rel_of(str(p))
        fs.write(p, rel, text.encode('utf-8'), 'structure')
        done.append(rel)
        c.log(f'{p.name} 被 XAE 存成了 {info["was"]}，已转回 UTF-8')
    return done


def foreign(sln):
    """Files that are not UTF-8 at the moment."""
    return [fs.rel_of(str(p)) for p in _files(fs.resolve(sln)[1].parent) if p.suffix.lower() in PROJECT and not fs.is_utf8(p.read_bytes())]


def check(sln):
    """[{file, problem, blocks}]: blocks is True when XAE cannot load the project at all."""
    _, path, _ = fs.resolve(sln)
    out = []
    root = path.parent

    def add(p, why, blocks):
        try:
            name = p.relative_to(root).as_posix()
        except ValueError:
            name = p.name
        out.append({'file': name, 'problem': why, 'blocks': blocks})
    text = path.read_text(encoding='utf-8-sig', errors='replace')
    projects = [(m[1], root / m[2].replace('\\', '/')) for m in re.finditer(r'(?m)^Project\("[^"]*"\)\s*=\s*"([^"]*)",\s*"([^"]+\.tsproj)"', text, re.I)]
    if not projects:
        add(path, '方案里没有 TwinCAT 工程（.tsproj）', True)
    for _, ts in projects:
        if not ts.is_file():
            add(ts, '文件不存在', True)
            continue
        why = _xml(ts)
        if why:
            add(ts, why, True)
            continue
        for m in re.finditer(r'PrjFilePath="([^"]+)"', fs.text_of(ts)):
            pp = ts.parent / m[1].replace('\\', '/')
            if not pp.is_file():
                add(pp, '文件不存在', True)
                continue
            why = _xml(pp)
            if why:
                add(pp, why, True)
                continue
            seen = set()
            for i in plcproj.info(fs.text_of(pp))['compiles']:
                f = pp.parent / i['include'].replace('\\', '/')
                if i['include'].lower() in seen:
                    add(pp, '同一个文件登记了两次：' + i['include'], False)
                seen.add(i['include'].lower())
                if not f.is_file():
                    if '%' not in i['include'] and '$(' not in i['include']:
                        add(f, '工程里登记了，但文件不存在', False)
                elif f.suffix.lower() in XML and (why := _xml(f)):
                    add(f, why, False)
    return out


# ------------------------------------------------------------------ the last load that worked
def _file():
    d = c.output_dir() / 'state'
    d.mkdir(exist_ok=True)
    return d / 'loaded.json'


def _read():
    try:
        return json.loads(_file().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def loaded(sln):
    data = _read()
    data[sln] = time.time()
    tmp = _file().with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(sorted(data.items(), key=lambda x: -x[1])[:100]), ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, _file())


def newest(sln):
    root = fs.resolve(sln)[1].parent
    return max((f.stat().st_mtime for f in _files(root)), default=0)


def _files(root):
    for f in fs.walk(root):
        if (f.suffix.lower() in KEPT or f.suffix.lower() == '.sln') and not any(p.startswith(('_', '.')) for p in f.relative_to(root).parts[:-1]):
            yield f


def changed(sln):
    """Files written after the last load that worked, or None when none is known."""
    at = _read().get(sln)
    if not at:
        return None
    root = fs.resolve(sln)[1].parent
    return sorted(f.relative_to(root).as_posix() for f in _files(root) if f.stat().st_mtime > at)
