"""Files that the computer of the AI sends to this one: a record, a report, an archive.

The tool file_upload announces one file (name, size, SHA-256) and gives a ticket. The file then comes in one PUT to
/upload/<ticket>, from the one address that may use this service at all. A ticket is good for one file and ten minutes.
Nothing is overwritten, nothing is opened or run, and no program or script is accepted.
"""
import hashlib, os, re, secrets, tempfile, threading, time
import common as c
from lib import fs, outside

REPORTS = {'.docx', '.xlsx', '.xlsm', '.csv'}                          # evidence/: records, only read
OTHERS = {'.tnzip', '.tszip', '.tpzip', '.zip', '.xti', '.tcscopex', '.svdx', '.svd', '.library', '.compiled-library', '.xml', '.dbc', '.json'}       # workspace/_incoming/
ZIPS = {'.docx', '.xlsx', '.xlsm', '.tnzip', '.tszip', '.tpzip', '.zip'}
TEXT = {'.csv', '.xml', '.dbc', '.json', '.xti', '.tcscopex'}
LIFE_S = 600
_tickets, _lock = {}, threading.Lock()


def limit():
    return int((c.settings().get('upload') or {}).get('max_mib', 100)) * 1048576


def place(name):
    """(path, relative name) of a new file. Refuses a name that exists, whatever its capitals."""
    if not (c.settings().get('upload') or {}).get('enabled', True):
        raise c.ToolError('WRITE_NOT_ALLOWED', '离线机设置不允许传文件（upload.enabled=false）')
    if not name or re.search(r'[\\/:]', name) or outside.ODD.search(name) or name[-1] in ' .' or name[0] in ' .' or fs.RESERVED.match(name) or len(name) > 160:
        raise c.ToolError('INVALID_ARGS', '文件名不合法：' + name[:200], '只写文件名，不带路径')
    ext = os.path.splitext(name)[1].lower()
    if ext not in REPORTS | OTHERS:
        raise c.ToolError('PATH_NOT_ALLOWED', '不接收这种文件：' + (ext or '没有扩展名'), '报告和记录：' + ' '.join(sorted(REPORTS)) + '；工程和描述文件：' + ' '.join(sorted(OTHERS)))
    folder = fs.AREAS['evidence'] if ext in REPORTS else fs.AREAS['workspace'] / '_incoming'
    folder.mkdir(parents=True, exist_ok=True)
    if fs.linked(folder):
        raise c.ToolError('PATH_NOT_ALLOWED', '接收文件夹不能是链接')
    if any(f.name.lower() == name.lower() for f in folder.iterdir()):
        raise c.ToolError('OBJECT_EXISTS', '已有同名文件，不会覆盖：' + name, '内容相同就直接用它；不同就换一个文件名')
    return folder / name, ('evidence/' if ext in REPORTS else 'workspace/_incoming/') + name


def announce(name, size, sha256):
    place(name)
    if not 0 < size <= limit():
        raise c.ToolError('FILE_TOO_LARGE', f'文件大小 {size} 字节，允许 1 字节到 {limit() // 1048576} MiB', '离线机 settings.json 的 upload.max_mib')
    now = time.monotonic()
    with _lock:
        for k in [k for k, v in _tickets.items() if v['until'] < now]:
            del _tickets[k]
        if len(_tickets) >= 20:
            raise c.ToolError('BUSY', '已有 20 个文件在等待传送', '传完或等 10 分钟后再试')
        t = secrets.token_urlsafe(32)
        _tickets[t] = {'name': name, 'size': size, 'sha256': sha256.lower(), 'until': now + LIFE_S}
    return t


def receive(ticket, length, read):
    """One file. read(n) gives the next bytes of the request."""
    with _lock:
        t = _tickets.pop(ticket, None)                                 # used up, whether it works or not
    if not t or t['until'] < time.monotonic():
        raise c.ToolError('OBJECT_NOT_FOUND', '上传地址无效、用过了或已过期', '再调用一次 file_upload')
    if length != t['size']:
        raise c.ToolError('INVALID_ARGS', f'文件是 {length} 字节，登记的是 {t["size"]} 字节', '按实际大小重新登记')
    left = length

    def chunks():
        nonlocal left
        while left:
            b = read(min(left, 1 << 20))
            if not b:
                raise c.ToolError('WRITE_FAILED', '传送中断，没有保存')
            left -= len(b)
            yield b
    return save(t['name'], chunks(), t['sha256'])


def save(name, blocks, sha256=None):
    p, rel = place(name)
    ext, h, first, size = p.suffix.lower(), hashlib.sha256(), b'', 0
    fd, tmp = tempfile.mkstemp(prefix='.tcmcp-', dir=str(p.parent))
    try:
        with os.fdopen(fd, 'wb') as f:
            for b in blocks:
                if len(first) < 4096:
                    first += b[:4096]
                size += len(b)
                if size > limit():
                    raise c.ToolError('FILE_TOO_LARGE', '文件过大')
                h.update(b)
                f.write(b)
        if sha256 and h.hexdigest() != sha256:
            raise c.ToolError('CHECK_FAILED', '收到的内容和登记的 SHA-256 不一致，没有保存', '重新计算后再传')
        if first[:2] == b'MZ' or ext in ZIPS and first[:4] != b'PK\x03\x04' or ext in TEXT and b'\0' in first and first[:2] not in (b'\xff\xfe', b'\xfe\xff'):
            raise c.ToolError('UNSUPPORTED', f'内容不是 {ext} 文件，没有保存', '有加密或下载不完整的文件也会这样')
        if os.path.lexists(p):
            raise c.ToolError('OBJECT_EXISTS', '已有同名文件，不会覆盖：' + name)
        os.rename(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    c.log(f'收到文件 {rel}，{size} 字节，SHA-256 {h.hexdigest()}')
    return {'saved': rel, 'bytes': size, 'sha256': h.hexdigest()}
