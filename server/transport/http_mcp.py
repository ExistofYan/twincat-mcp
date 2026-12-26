"""MCP over HTTP (streamable HTTP, JSON answers only)."""
import sys, json, socket, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import common as c
from lib import diag, offline

PROTOCOLS = ('2025-03-26', '2025-06-18', '2025-11-25')
_inflight, _inflight_lock = {}, threading.Lock()


def _execute(name, meta, fn, group, args):
    """Run one tool. Returns (data, failed)."""
    c.begin_op(name)
    diag.begin_call(name)
    fail, code = True, 'INTERNAL'
    try:
        offline.check_tool(name, group, args)
        data, fail, code = fn(**args), False, 'OK'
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
        c.audit(name, args, {'ok': not fail, 'code': None if not fail else code})
    return data, fail


def run_tool(name, args):
    """Run a visible tool. An identical changing call that is still running is joined, not repeated:
    a client that lost patience and sent it again gets the result of the first one."""
    meta, fn, group, _ = c.visible()[name]
    t0 = time.monotonic()
    if meta['annotations']['readOnlyHint'] or name == 'job':
        data, fail = _execute(name, meta, fn, group, args)
    else:
        key = name + json.dumps(args, sort_keys=True, ensure_ascii=False)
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
    c.log(f'{c.CLIENT} {name} {code} {time.monotonic() - t0:.1f}s')
    return data, fail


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
        if isinstance(name, str) and offline.enabled() and c.TOOLS.get(name, (0, 0, ''))[2] == 'control':
            return resp(result=tool_result({'ok': False, 'code': 'OFFLINE_MODE', 'error': f'离线工程助手模式：不执行“{name}”',
                                            'hint': '把变更差异和检查清单交给现场工程师', 'checklist': offline.CHECKLIST}, True))
        return err(-32602, 'Tool unavailable')
    args = p.get('arguments')
    if args is None:
        args = {}
    problem = c.validate(c.visible()[name][0]['inputSchema'], args)
    if problem:
        return resp(result=tool_result({'ok': False, 'code': 'INVALID_ARGS', 'error': problem,
                                        'hint': '用 twincat_describe 查看参数格式后重试'}, True))
    return resp(result=tool_result(*run_tool(name, args)))


def tool_result(data, fail):
    text = json.dumps(data, ensure_ascii=False, default=str)
    return {'content': [{'type': 'text', 'text': text}], 'isError': fail}


class Service(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True
    MAX_CONNECTIONS = 32

    def __init__(self, address, peer):
        self.peer = peer
        self.slots = threading.BoundedSemaphore(self.MAX_CONNECTIONS)
        super().__init__(address, Handler)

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
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'          # the connection is reused between calls
    timeout = 60                           # idle connections are closed after this many seconds
    disable_nagle_algorithm = True
    server_version = 'TwinCAT-Portable'
    sys_version = ''

    def log_message(self, *args):
        pass

    def reply(self, code, data=None):
        raw = b'' if data is None else json.dumps(data, ensure_ascii=True).encode()
        if code >= 400:
            self.close_connection = True   # the request body may be unread
        self.send_response(code)
        if code == 405:
            self.send_header('Allow', 'POST')
        self.send_header('Content-Type', 'application/json')
        self.send_header('Cache-Control', 'no-store')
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
        if isinstance(message, list):
            if not 1 <= len(message) <= 8:
                return self.reply(400)
            result = [r for m in message if (r := dispatch(m)) is not None] or None
        else:
            result = dispatch(message)
        self.reply(200 if result else 202, result)
