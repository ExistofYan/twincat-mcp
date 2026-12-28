"""Shared registry, schema helpers, permission levels, confirmation and audit.

Levels (cumulative):
  0 basic    : status, environment, search, describe, templates, open XAE GUI
  1 project  : read staged copies in projects/, write working copies in workspace/
  2 xae      : XAE automation through DTE (open, build, error list, tree)
  3 monitor  : read-only ADS (state, symbols, values, sampling)
  4 control  : activate, login/download, PLC start/stop, run/config, write variables
Level 4 tools are only listed when the operator typed CONTROL at start-up, and every
level-4 call still needs a Yes on a dialog shown on the desktop running this service.
"""
from pathlib import Path
import gc, json, os, sys, threading, time, copy, re

ROOT = Path(__file__).resolve().parents[1]
VERSION = '4.1'
gc.set_threshold(50000, 20, 20)     # parsed projects are large and hold no cycles: collect less often
LAN = False
SHARE = False          # kept for compatibility: True when level >= 1
LEVEL = 0
CONTROL = False
CLIENT = 'local'
TOOLS = {}
STATE = {'changed_at': 0.0, 'xae_changed_at': 0.0, 'build': None, 'solution': None, 'opened_at': 0.0}   # workspace edits vs. last XAE build
DIRTY = {}             # workspace file -> 'text' | 'structure' | 'source' (C++, read from disk by the compiler): edits the open XAE has not taken over yet

GROUP_LEVEL = {'system': 0, 'draft': 0, 'xae': 0, 'project': 1, 'workspace': 1,
               'automation': 2, 'monitor': 3, 'control': 4}
LEVEL_NAMES = {0: '基础', 1: '工程分析+工作区', 2: '+XAE 自动化', 3: '+只读监视', 4: '+运行控制'}


class ToolError(Exception):
    """Error returned to the client as {code, error, hint}."""
    def __init__(self, code, error, hint='', **extra):
        super().__init__(error)
        self.code, self.error, self.hint, self.extra = code, error, hint, extra

    def payload(self):
        d = {'ok': False, 'code': self.code, 'error': self.error}
        if self.hint:
            d['hint'] = self.hint
        d.update(self.extra)
        return d


# ---------------------------------------------------------------- schema helpers
def S(description='', max_len=240, enum=None, pattern=None, min_len=1):
    d = {'type': 'string', 'minLength': min_len, 'maxLength': max_len}
    if description: d['description'] = description
    if enum: d['enum'] = list(enum)
    if pattern: d['pattern'] = pattern
    return d

def I(description='', minimum=None, maximum=None, default=None):
    d = {'type': 'integer'}
    if description: d['description'] = description
    if minimum is not None: d['minimum'] = minimum
    if maximum is not None: d['maximum'] = maximum
    if default is not None: d['default'] = default
    return d

def B(description='', default=None):
    d = {'type': 'boolean'}
    if description: d['description'] = description
    if default is not None: d['default'] = default
    return d

def A(items, description='', max_items=32, min_items=1):
    d = {'type': 'array', 'items': items, 'minItems': min_items, 'maxItems': max_items}
    if description: d['description'] = description
    return d

def O(props, required=(), description='', extra=False):
    d = {'type': 'object', 'properties': props, 'required': list(required), 'additionalProperties': extra}
    if description: d['description'] = description
    return d

ANY = {'description': '任意 JSON 值：数字、布尔、字符串或数组'}


def tool(name, description, required=(), optional=(), group='system', readonly=True,
         params=None, destructive=False, level=None):
    """Register a tool.

    Old style: required/optional are tuples of string parameter names.
    New style: params={'name': schema}, required=('name',).
    """
    def register(func):
        if name in TOOLS:
            raise ValueError('duplicate tool ' + name)
        props = {}
        req = list(required)
        if params is None:
            for x in tuple(required) + tuple(optional):
                props[x] = S()
        else:
            props = copy.deepcopy(params)
            for r in req:
                if r not in props:
                    raise ValueError(f'{name}: required {r} not in params')
        schema = {'type': 'object', 'properties': props, 'required': req, 'additionalProperties': False}
        lv = GROUP_LEVEL[group] if level is None else level
        meta = {'name': name, 'description': description, 'inputSchema': schema,
                'annotations': {'readOnlyHint': readonly, 'destructiveHint': destructive,
                                'openWorldHint': False}}
        TOOLS[name] = (meta, func, group, lv)
        return func
    return register


def visible():
    out = {}
    for k, v in TOOLS.items():
        lv = v[3]
        if lv > LEVEL:
            continue
        if v[2] == 'control' and not CONTROL:
            continue
        out[k] = v
    return out


_LISTED = {}


def listed():
    """tools/list: the schemas without the length limits a client cannot use. validate() still applies every limit."""
    names = tuple(visible())
    if names not in _LISTED:
        _LISTED.clear()
        _LISTED[names] = [_slim(TOOLS[n][0]) for n in names]
    return _LISTED[names]


def _slim(x):
    if isinstance(x, list):
        return [_slim(i) for i in x]
    if not isinstance(x, dict):
        return x
    drop = ('minLength', 'maxLength', 'minItems', 'maxItems') if isinstance(x.get('type'), str) else ()
    return {k: _slim(v) for k, v in x.items() if k not in drop and not (drop and k == 'required' and not v)}


def validate(schema, value, path='arguments'):
    """Return an error string or None. Small JSON-schema subset."""
    t = schema.get('type')
    if t is None:
        if isinstance(value, (dict,)):
            return f'{path} 不能是对象'
        if isinstance(value, list):
            if len(value) > 2000: return f'{path} 数组过长'
            for i, x in enumerate(value):
                if isinstance(x, (dict, list)): return f'{path}[{i}] 只能是基础值'
        if isinstance(value, str) and (len(value) > 4000 or '\0' in value): return f'{path} 字符串过长或含空字节'
        return None
    if t == 'string':
        if not isinstance(value, str): return f'{path} 应为字符串'
        if '\0' in value: return f'{path} 含空字节'
        if len(value) < schema.get('minLength', 0) or len(value) > schema.get('maxLength', 240):
            return f'{path} 长度应为 {schema.get("minLength", 0)}–{schema.get("maxLength", 240)}'
        if 'enum' in schema and value not in schema['enum'] and value.upper() not in schema['enum']:
            return f'{path} 取值应为 {"/".join(schema["enum"])}'
        if 'pattern' in schema and not re.fullmatch(schema['pattern'], value):
            return f'{path} 格式不符合 {schema["pattern"]}'
        return None
    if t == 'integer':
        if type(value) is not int: return f'{path} 应为整数'
    elif t == 'number':
        if type(value) not in (int, float): return f'{path} 应为数字'
    if t in ('integer', 'number'):
        if 'minimum' in schema and value < schema['minimum']: return f'{path} 不能小于 {schema["minimum"]}'
        if 'maximum' in schema and value > schema['maximum']: return f'{path} 不能大于 {schema["maximum"]}'
        return None
    if t == 'boolean':
        return None if type(value) is bool else f'{path} 应为 true/false'
    if t == 'array':
        if not isinstance(value, list): return f'{path} 应为数组'
        if not schema.get('minItems', 0) <= len(value) <= schema.get('maxItems', 32):
            return f'{path} 元素个数应为 {schema.get("minItems", 0)}–{schema.get("maxItems", 32)}'
        for i, x in enumerate(value):
            e = validate(schema.get('items', {}), x, f'{path}[{i}]')
            if e: return e
        return None
    if t == 'object':
        if not isinstance(value, dict): return f'{path} 应为对象'
        props = schema.get('properties', {})
        if not schema.get('additionalProperties', False):
            extra = set(value) - set(props)
            if extra: return f'{path} 不支持参数 {",".join(sorted(extra))}'
        miss = set(schema.get('required', [])) - set(value)
        if miss: return f'{path} 缺少参数 {",".join(sorted(miss))}'
        for k, x in value.items():
            if k in props:
                e = validate(props[k], x, f'{path}.{k}')
                if e: return e
        return None
    return None


# ---------------------------------------------------------------- settings
DEFAULTS = {
    'offline_mode': True,
    'port': 8001,
    'suggested_client': '192.168.1.20',
    'preferred_server': '192.168.1.10',
    'local_level': 3,
    'lan_default_level': 0,
    'control_available': True,
    'confirm_timeout_s': 120,
    'xae': {'progids': ['TcXaeShell.DTE.15.0', 'TcXaeShell.DTE.17.0'], 'visible': True,
            'confirm_start': True, 'close_on_exit': False, 'prestart': 'reuse', 'allow_close': False,
            'project_template': '', 'inplace_edit': True, 'auto_reload': True, 'auto_recover': True, 'auto_restart': True, 'busy_wait_s': 45, 'silent_mode': 'own'},
    'ads': {'netid': '', 'timeout_ms': 3000, 'string_encoding': 'gbk', 'dll': ''},
    'control': {'write_allow': ['*'], 'write_deny': [], 'allowed_targets': ['local'],
                'require_clean_build': True},
    'project_roots': {},
    'writeback': {'enabled': True, 'require_clean_build': True},
    'limits': {'max_file_mib': 2, 'max_config_mib': 8, 'checkout_max_mib': 200, 'checkout_max_files': 5000},
}
_settings_cache = None

def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out

def settings(reload=False):
    global _settings_cache
    if _settings_cache is not None and not reload:
        return _settings_cache
    data = json.loads((ROOT / 'config/settings.json').read_text(encoding='utf-8-sig'))
    data = _merge(DEFAULTS, data)
    if type(data['port']) is not int or not 1024 <= data['port'] <= 65535:
        raise ValueError('port must be 1024..65535')
    for k in ('local_level', 'lan_default_level'):
        if type(data[k]) is not int or not 0 <= data[k] <= 3:
            raise ValueError(k + ' must be 0..3 (level 4 is enabled by typing CONTROL)')
    _settings_cache = data
    return data


def output_json(name, data):
    target = output_dir() / name
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return target


# ---------------------------------------------------------------- operations (one tool call = one undo step)
_op = threading.local()
OUTPUT = None          # tests redirect; default ROOT/output

def output_dir():
    d = Path(OUTPUT) if OUTPUT else ROOT / 'output'
    d.mkdir(exist_ok=True)
    return d

CANCEL = {}              # thread id -> True: the user asked to stop the job that runs in this thread


def check_cancel():
    """Called between steps and while waiting for XAE. The step that XAE is doing is not cut; only the waiting ends."""
    import threading
    if CANCEL.get(threading.get_ident()):
        raise ToolError('CANCELLED', '任务已按要求取消', '已经完成的步骤保留；XAE 可能还在做完当前这一步，用 xae_status 查看')


def begin_op(name):
    import uuid
    _op.id = time.strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:6]
    _op.name = name

def end_op():
    _op.id = None
    _op.name = None

def current_op():
    return getattr(_op, 'id', None), getattr(_op, 'name', None)


# ---------------------------------------------------------------- console log
QUIET = False

def log(text):
    if not QUIET:
        try:
            print(time.strftime('[%H:%M:%S] ') + text, flush=True)
        except Exception:
            pass


# ---------------------------------------------------------------- audit
_audit_lock = threading.Lock()
AUDIT_PATH = None      # tests redirect; default output/audit.log

def audit(toolname, args, result):
    try:
        path = AUDIT_PATH or (ROOT / 'output/audit.log')
        Path(path).parent.mkdir(exist_ok=True)
        line = json.dumps({'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'client': CLIENT, 'tool': toolname,
                           'args': args, 'result': result}, ensure_ascii=False, default=str)
        with _audit_lock, open(path, 'a', encoding='utf-8') as f:
            f.write(line[:4000] + '\n')
    except OSError:
        pass


# ---------------------------------------------------------------- desktop confirmation
_confirm_lock = threading.Lock()
CONFIRM_HOOK = None      # tests replace this with a function(title, text) -> bool

def confirm(title, text):
    """Ask the person at the service desktop. Raise ToolError unless they press Yes."""
    from lib import diag
    with diag.span('human_confirm'):
        return _confirm(title, text)


def _confirm(title, text):
    if not _confirm_lock.acquire(False):
        raise ToolError('CONFIRM_BUSY', '离线机上已有一个确认窗口未处理', '等对方处理完再试，不要连续发起')
    try:
        if CONFIRM_HOOK is not None:
            ok = CONFIRM_HOOK(title, text)
        elif os.name != 'nt':
            ok = False
        else:
            ok = _message_box(title, text)
        if ok is None:
            raise ToolError('CONFIRM_TIMEOUT', '离线机确认窗口超时，无人处理',
                            '请用户到离线机前再发起一次，并在窗口中选择“是”')
        if not ok:
            raise ToolError('NOT_CONFIRMED', '离线机操作人员拒绝了本次操作', '向用户说明后果，等用户同意后再发起')
        return True
    finally:
        _confirm_lock.release()

def _message_box(title, text):
    import ctypes
    user = ctypes.WinDLL('user32', use_last_error=True)
    source = '局域网客户端 ' + CLIENT if LAN else '本机客户端'
    body = f'来源：{source}\n\n{text}\n\n确认请选“是”。无人处理 {settings()["confirm_timeout_s"]} 秒后自动拒绝。'
    flags = 0x4 | 0x100 | 0x30 | 0x1000 | 0x10000 | 0x40000   # YESNO, DEFBUTTON2, WARNING, SYSTEMMODAL, FOREGROUND, TOPMOST
    timeout = int(settings()['confirm_timeout_s'] * 1000)
    try:
        fn = user.MessageBoxTimeoutW
        fn.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_ushort, ctypes.c_uint]
        fn.restype = ctypes.c_int
        r = fn(None, body, 'TwinCAT MCP | ' + title, flags, 0, timeout)
    except AttributeError:
        fn = user.MessageBoxW
        fn.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
        fn.restype = ctypes.c_int
        r = fn(None, body, 'TwinCAT MCP | ' + title, flags)
    if r == 32000:
        return None
    return r == 6
