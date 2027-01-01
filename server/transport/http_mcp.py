"""MCP over HTTP (streamable HTTP, JSON answers only)."""
import sys, json, socket, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import common as c
from lib import diag, offline, sessions

PROTOCOLS = ('2025-03-26', '2025-06-18', '2025-11-25')
_inflight, _inflight_lock = {}, threading.Lock()
AROUND = None            # set by tools.automation: brings back the project of the session, and carries on after a crash of XAE


def _execute(name, meta, fn, group, args):
    """Run one tool. Returns (data, failed)."""
    c.begin_op(name)
    diag.begin_call(name)
    fail, code = True, 'INTERNAL'
    try:
        offline.check_tool(name, group, args)
        data = AROUND(name, meta, fn, group, args) if AROUND else fn(**args)
        fail, code = False, 'OK'
    except c.ToolError as ex:
        data, code = ex.payload(), ex.code
    except UnicodeError:
        code = 'ENCODING'
        data = {'ok': False, 'code': code, 'error': '文件编码无法识别', 'hint': '检查文件编码（UTF-8 或带 BOM 的 UTF-16）'}
    except ValueError as ex:
        code = 'INVALID_ARGS'
        data = {'ok': False, 'code': code, 'error': str(ex), 'hint': '检查参数和文件名'}
    except Exception as ex:
        data = {'ok': False, 'code': code, 'error': type(ex).__name__ + ': ' + str(ex)[:300], 'hint': '检查离线机服务窗口输出、路径和权限'}
    finally:
        diag.end_call(code)
        c.end_op()
    if not meta['annotations']['readOnlyHint']:
        c.audit(name, args, dict({'ok': not fail, 'code': None if not fail else code}, **({'verdict': data['verdict']} if isinstance(data, dict) and isinstance(data.get('verdict'), str) else {})))
    return data, fail


def _who():
    return c.CLIENT + (' ' + sessions.label() if sessions.current() and len(sessions.others()) else '')


PULSE_S, STALL_S = 1.0, 5.0
TELL = (15, 60, 120, 300, 600, 1200)      # seconds after which a call that still runs is named in the window


def pulse():
    """One thread that only looks at the clock. It says in the window what a long call is doing, and it notes when the whole program
    did not run for some seconds: the PC slept, a security program held it, or there was no processor time."""
    told, last = {}, time.monotonic()
    while True:
        time.sleep(PULSE_S)
        now = time.monotonic()
        if now - last > STALL_S:
            diag.event('service_stalled', seconds=round(now - last, 1))
            c.log(f'整个服务停了 {now - last:.0f} 秒没有运行（电脑睡眠、被安全软件暂停或 CPU 占满）')
        last = now
        rows = diag.active()
        for a in rows:
            n = sum(a['elapsed_s'] >= s for s in TELL)
            if n > told.get(a['op'], 0):
                told[a['op']] = n
                c.log(f'还在做 {a["tool"]}（{a["elapsed_s"]:.0f} 秒）：{stage(a["stage"])}')
        told = {k: v for k, v in told.items() if any(a['op'] == k for a in rows)}


STAGES = {'run': '处理文件', 'xae_queue': '排队，XAE 正在给另一个请求干活', 'xae_open': 'XAE 正在加载工程', 'xae_build': 'XAE 正在编译', 'xae_start': '正在启动或连接 XAE',
          'human_confirm': '等这台电脑上的人点弹窗', 'wait_xae_starting': '等 XAE 启动完', 'wait_crash_report': '等 Windows 写完崩溃报告', 'xae_activate': '正在激活配置'}


def stage(s):
    return STAGES.get(s) or ('XAE 正在做 ' + s[4:] if s.startswith('xae_') else s)


def run_tool(name, args):
    """Run a visible tool. An identical changing call that is still running is joined, not repeated:
    a client that lost patience and sent it again gets the result of the first one."""
    meta, fn, group, _ = c.visible()[name]
    t0 = time.monotonic()
    if meta['annotations']['readOnlyHint'] or name == 'job':
        data, fail = _execute(name, meta, fn, group, args)
    else:
        key = sessions.key() + name + json.dumps(args, sort_keys=True, ensure_ascii=False)
        with _inflight_lock:
            entry = _inflight.get(key)
            first = entry is None
            if first:
                entry = _inflight[key] = {'done': threading.Event(), 'out': None}
        if first:
            try:
                entry['out'] = _execute(name, meta, fn, group, args)
            finally:
                with _inflight_lock:
                    _inflight.pop(key, None)
                entry['done'].set()
            data, fail = entry['out']
        else:
            diag.event('duplicate_call_joined', name=name)
            entry['done'].wait()
            data, fail = entry['out'] or ({'ok': False, 'code': 'INTERNAL', 'error': '并行的相同请求失败'}, True)
            if isinstance(data, dict):
                data = dict(data, joined_running_call=True)
    code = 'OK' if not fail else (data.get('code') if isinstance(data, dict) else 'ERR')
    c.log(f'{_who()} {name} {code} {time.monotonic() - t0:.1f}s')
    return data, fail


def _refused(name):
    if isinstance(name, str) and offline.enabled() and c.TOOLS.get(name, (0, 0, ''))[2] == 'control':
        return {'ok': False, 'code': 'OFFLINE_MODE', 'error': f'离线工程助手模式：不执行“{name}”',
                'hint': offline.HOW if name in c.RUN_TOOLS else '把变更差异和检查清单交给现场工程师', 'checklist': offline.CHECKLIST}


def run_many(calls):
    """twincat_call: every step goes the same way as a call of its own, with the same checks, dialogs and records."""
    rows, stopped = [], False
    for x in calls:
        name, args = x['tool'], x.get('arguments') or {}
        tool = c.visible().get(name)
        if stopped:
            rows.append({'tool': name, 'skipped': True})
            continue
        if tool is None:
            data, fail = _refused(name) or {'ok': False, 'code': 'TOOL_NOT_FOUND', 'error': f'没有这个工具：{name}', 'hint': '用 twincat_search 按关键词找；级别不够的工具也不会出现'}, True
        elif tool[2] == 'control' or name == 'twincat_call':
            data, fail = {'ok': False, 'code': 'CALL_DIRECTLY', 'error': f'{name} 要直接调用，不能放在 twincat_call 里'}, True
        elif problem := c.validate(tool[0]['inputSchema'], args):
            data, fail = {'ok': False, 'code': 'INVALID_ARGS', 'error': problem, 'parameters': c._slim(tool[0]['inputSchema'])}, True
        else:
            data, fail = run_tool(name, args)
        rows.append({'tool': name, 'ok': not fail, 'result': data})
        stopped = fail and not (tool and tool[0]['annotations']['readOnlyHint'])
    bad = sum(r.get('ok') is False for r in rows)
    return {'results': rows, 'failed': bad, **({'stopped': '一步没有做成，后面的没有执行'} if any(r.get('skipped') for r in rows) else {})}, bad == len(rows)


def dispatch(msg):
    number = msg.get('id') if isinstance(msg, dict) else None

    def resp(**kw):
        return dict(jsonrpc='2.0', id=number, **kw)

    def err(n, t):
        return resp(error=dict(code=n, message=t))
    if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0' or not isinstance(msg.get('method'), str):
        return err(-32600, 'Invalid Request')
    method = msg['method']
    if 'id' not in msg:
        return None
    if type(number) not in (int, str):
        return err(-32600, 'Invalid id')
    p = msg.get('params', {})
    if not isinstance(p, dict):
        return err(-32602, 'Invalid params')
    if method == 'initialize':
        ver = p.get('protocolVersion')
        return resp(result={'protocolVersion': ver if ver in PROTOCOLS else PROTOCOLS[0],
                            'capabilities': {'tools': {'listChanged': False}},
                            'serverInfo': {'name': 'twincat-portable', 'version': c.VERSION}})
    if method == 'ping':
        return resp(result={})
    if method == 'tools/list':
        return resp(result={'tools': c.listed()})
    if method != 'tools/call':
        return err(-32601, 'Method not found')
    name = p.get('name')
    if not isinstance(name, str) or name not in c.visible():
        if no := _refused(name):
            return resp(result=tool_result(no, True))
        return err(-32602, 'Tool unavailable')
    args = p.get('arguments')
    if args is None:
        args = {}
    problem = c.validate(c.visible()[name][0]['inputSchema'], args)
    if problem:
        return resp(result=tool_result({'ok': False, 'code': 'INVALID_ARGS', 'error': problem,
                                        'hint': '用 twincat_describe 查看参数格式后重试'}, True))
    if name == 'twincat_call':
        return resp(result=tool_result(*run_many(args['calls'])))
    return resp(result=tool_result(*run_tool(name, args)))


def tool_result(data, fail):
    text = json.dumps(data, ensure_ascii=False, default=str)
    return {'content': [{'type': 'text', 'text': text}], 'isError': fail}


class Service(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True
    MAX_CONNECTIONS = 64

    def __init__(self, address, peer):
        self.peer = peer
        self.slots = threading.BoundedSemaphore(self.MAX_CONNECTIONS)
        super().__init__(address, Handler)
        c.SERVER_ADDRESS = self.server_address[:2]

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def process_request(self, request, addr):
        if not self.slots.acquire(False):
            try:
                request.sendall(b'HTTP/1.1 503 Service Unavailable\r\nRetry-After: 1\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
            except OSError:
                pass
            self.shutdown_request(request)
            return
        super().process_request(request, addr)

    def process_request_thread(self, *args):
        try:
            super().process_request_thread(*args)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):     # a client that went away is normal; its job goes on
            import traceback
            c.log('连接出错：' + traceback.format_exc(limit=-4))        # never straight to the window: it may have stopped taking text


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'          # the connection is reused between calls
    timeout = 60                           # idle connections are closed after this many seconds
    disable_nagle_algorithm = True
    server_version = 'TwinCAT-Portable'
    sys_version = ''

    def log_message(self, *args):
        pass

    def reply(self, code, data=None, session=None):
        raw = b'' if data is None else json.dumps(data, ensure_ascii=True).encode()
        if code >= 400:
            self.close_connection = True   # the request body may be unread
        self.send_response(code)
        if code == 405:
            self.send_header('Allow', 'POST')
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
        if session:
            self.send_header('Mcp-Session-Id', session)
        self.send_header('Content-Length', str(len(raw)))
        if self.close_connection:
            self.send_header('Connection', 'close')
        # Headers and body leave in one write: two small writes can wait for a delayed ACK.
        self._headers_buffer.append(b'\r\n' + raw)
        self.flush_headers()

    def allowed(self):
        host, port = self.server.server_address
        ok = (self.client_address[0] == self.server.peer and
              self.headers.get_all('Host') == [f'{host}:{port}'] and not self.headers.get_all('Origin'))
        if ok:
            c.CLIENT = self.client_address[0]
        return ok

    def do_GET(self):
        if not self.allowed():
            return self.reply(403)
        if self.path == '/health':
            return self.reply(200, {'status': 'ok', 'version': c.VERSION})
        self.reply(405 if self.path == '/mcp' else 404)
    do_DELETE = do_GET

    def do_PUT(self):
        """One file that file_upload has announced. The same computer, the same checks as every call; the ticket names the file."""
        if not self.allowed():
            return self.reply(403)
        if not self.path.startswith('/upload/'):
            return self.reply(404)
        if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) != 1:
            return self.reply(411, {'error': '需要 Content-Length'})
        from lib import uploads
        try:
            r = uploads.receive(self.path[8:], int(self.headers['Content-Length']), self.rfile.read)
        except c.ToolError as e:
            return self.reply({'OBJECT_NOT_FOUND': 404, 'FILE_TOO_LARGE': 413, 'OBJECT_EXISTS': 409}.get(e.code, 400), {'code': e.code, 'error': e.error, 'hint': e.hint})
        except (ValueError, OSError):
            return self.reply(400, {'code': 'WRITE_FAILED', 'error': '没有收到完整的文件，没有保存'})
        self.reply(201, r)

    def do_POST(self):
        if not self.allowed():
            return self.reply(403)
        if self.path != '/mcp':
            return self.reply(404)
        if self.headers.get_content_type() != 'application/json':
            return self.reply(415)
        if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) != 1:
            return self.reply(400)
        try:
            n = int(self.headers['Content-Length'])
        except ValueError:
            return self.reply(400)
        if n <= 0 or n > 524288:
            return self.reply(413)
        try:
            message = json.loads(self.rfile.read(n).decode('utf-8'))
        except (ValueError, RecursionError):
            return self.reply(400, {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}})
        sid, begun = self.headers.get('Mcp-Session-Id'), None
        if isinstance(message, dict) and message.get('method') == 'initialize':
            sid = begun = sessions.new()
        sessions.enter(sid)
        if isinstance(message, list):
            if not 1 <= len(message) <= 8:
                return self.reply(400)
            result = [r for m in message if (r := dispatch(m)) is not None] or None
        else:
            result = dispatch(message)
        self.reply(200 if result else 202, result, begun)
