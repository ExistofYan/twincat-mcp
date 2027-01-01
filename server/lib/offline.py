"""Offline engineering mode (settings.json offline_mode, default true).

Nothing that reaches a runtime, a device or the network neighbourhood is executed, the local
machine included. Checked before a tool runs, again in the ADS client, and again in the XAE worker.

One exception, opened by a person at this PC: start.bat or start_control.bat plus the word CONTROL, typed at every start. For that session the run commands
(c.RUN_TOOLS) and io_scan work on the local TwinCAT, each after a Yes in a dialog. That includes ads_write: for the moment of
writing, exactly the addresses the person saw in the dialog are open (writing()). Drives, slaves, forcing, network search and
other targets stay refused, and so is a scan that does not come from io_scan.
"""
import contextlib, re, threading
import common as c

CHECKLIST = ['确认现场设备、轴和 IO 处于安全状态，人员离开危险区', '确认目标 NetId 是预定的测试设备', '核对本次变更差异（project_diff）和编译结论',
             '由有权限的工程师在 XAE 中亲自执行登录、下载或激活', '执行后核对 PLC 状态、任务周期和报警']
WORKER_OPS = {'activate', 'login', 'logout', 'plc_command'}
HOW = '在离线机关掉现在的服务窗口，双击 start.bat，在提示处输入 CONTROL（没有这个提示：启动后 3 秒内按任意键，重新回答“要用 AI 激活吗”；也可以用 start_control.bat）；之后激活、Config、Run/重启、启动 PLC、写 PLC 变量、扫描 IO 等命令可用，每次仍要在离线机的屏幕上点“是”'
RUN_STATE = '切换运行状态'
_FIELD = re.compile(r'(?i)<\s*(ScanBoxes|ScanDevices|ReloadDevices|LoadPdoInfoFromDevice|LoadOnlineDictionary)\b')
_COMMAND = re.compile(r'(?i)<\s*(BroadcastSearch|Search|LoginCmd|StartCmd|StopCmd|ResetColdCmd|ResetOriginCmd|LogoutCmd|DownloadCmd)\b')


_now = threading.local()


def enabled():
    return c.settings().get('offline_mode', True) is not False


def run_session():
    return bool(c.RUN_SESSION and c.CONTROL)


@contextlib.contextmanager
def scanning():
    """Around the requests of io_scan, after the person at this PC said Yes."""
    _now.scan = True
    try:
        yield
    finally:
        _now.scan = False


@contextlib.contextmanager
def writing(where):
    """Around the write of ads_write, after the Yes: where = [(port, index group, offset, length)] of the variables in the dialog."""
    _now.write = frozenset(where)
    try:
        yield
    finally:
        _now.write = frozenset()


def is_scan(op, args):
    """Reading the XML of TIID makes TwinCAT look for devices; so does consuming one of the scan elements."""
    return op == 'xml' and str(args.get('path') or '').strip().upper() == 'TIID' or op == 'consume' and bool(_FIELD.search(str(args.get('xml', ''))))


def refuse(what, how=None):
    raise c.ToolError('OFFLINE_MODE', f'离线工程助手模式：不执行“{what}”',
                      how or '把变更差异和检查清单交给现场工程师；本服务不会自动操作设备（包括本机运行时）', checklist=CHECKLIST)


LOOPBACK = '127.0.0.1.1.1'          # what a project says when its target is <Local>: always this PC, whatever its own NetId is


def is_local(target, local):
    return bool(target) and (target == LOOPBACK or target == local)


def only_local(target, local):
    """In a start_control session the run commands reach this PC only, whatever settings.json allows otherwise."""
    if enabled() and target and local and not is_local(target, local):
        raise c.ToolError('TARGET_NOT_ALLOWED', f'目标 {target} 不是本机（{local}）', '运行命令只控制本机 TwinCAT；用 xae_set_target(netid="local")')


def check_tool(name, group, args):
    if not enabled():
        return
    if group == 'control' and not (run_session() and name in c.RUN_TOOLS):
        refuse(name, HOW if name in c.RUN_TOOLS else None)
    if name == 'io_scan' and not run_session():
        refuse('扫描现场设备', HOW)
    if name == 'tc_routes' and args.get('action') == 'search':
        refuse('广播搜索网络中的控制器')
    if name == 'tc_realtime' and args.get('apply_to_target'):
        refuse('把实时核心配置写入目标机')
    if name == 'xae_set_target' and str(args.get('netid', '')).lower() != 'local':
        refuse('把工程目标改为其它设备')


_SAFETY_OPS = {'create', 'delete', 'rename', 'consume', 'link', 'unlink', 'import_child', 'disable', 'claim', 'module_context', 'mapping_import', 'own_file'}
_TISC_OWNER = re.compile(r'''(?i)<\s*Owner[AB]?\b[^>]*\bName\s*=\s*["']\s*TISC\s*(\^|["'])''')
_SAFETY = re.compile(r'(?i)\s*TISC\s*(\^|$)')


def check_safety(op, args):
    """TwinSAFE is read only in every mode, whichever tool asks."""
    for r in args.get('rows') or [] if op == 'link_many' else []:
        check_safety('link', r)
    if op in _SAFETY_OPS:
        for k in ('path', 'parent', 'a', 'b'):
            if _SAFETY.match(str(args.get(k) or '')):
                raise c.ToolError('SAFETY_READ_ONLY', f'TwinSAFE 节点只读：{args[k]}', '安全功能由有资质的工程师在 XAE 的安全编辑器中修改；用 safety_read 查看')


    if op == 'mapping_import' and _TISC_OWNER.search(str(args.get('xml') or '')):
        raise c.ToolError('SAFETY_READ_ONLY', '映射中含 TwinSAFE 链接，没有导入', '安全链接由有资质的工程师在 XAE 中修改')


def check_worker(op, args):
    """Last check before a request leaves for the XAE worker. The worker repeats it."""
    check_safety(op, args)
    if enabled() and ((op in WORKER_OPS and not run_session()) or (op == 'consume' and _COMMAND.search(str(args.get('xml', ''))))):
        refuse('XAE ' + op)
    if enabled() and is_scan(op, args) and not (run_session() and getattr(_now, 'scan', False)):
        refuse('扫描现场设备', '用 io_scan：它检查 Config 模式，并在离线机弹窗确认。' + HOW)


def check_ads(what, where=None):
    if enabled() and run_session() and where and set(where) <= getattr(_now, 'write', frozenset()):
        return
    if enabled() and not (what == RUN_STATE and run_session()):
        refuse('ADS ' + what)
