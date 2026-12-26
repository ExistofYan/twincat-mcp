"""Offline engineering mode (settings.json offline_mode, default true).

Nothing that reaches a runtime, a device or the network neighbourhood is executed, the local
machine included. Checked before a tool runs, again in the ADS client, and again in the XAE worker.
"""
import re
import common as c

CHECKLIST = ['确认现场设备、轴和 IO 处于安全状态，人员离开危险区', '确认目标 NetId 是预定的测试设备', '核对本次变更差异（project_diff）和编译结论',
             '由有权限的工程师在 XAE 中亲自执行登录、下载或激活', '执行后核对 PLC 状态、任务周期和报警']
WORKER_OPS = {'activate', 'login', 'logout'}
_SCAN = re.compile(r'(?i)<\s*(ScanBoxes|ScanDevices|BroadcastSearch|Search|LoginCmd|StartCmd|StopCmd|ResetColdCmd|ResetOriginCmd|LogoutCmd|DownloadCmd)\b')


def enabled():
    return c.settings().get('offline_mode', True) is not False


def refuse(what):
    raise c.ToolError('OFFLINE_MODE', f'离线工程助手模式：不执行“{what}”',
                      '把变更差异和检查清单交给现场工程师；本服务不会自动操作设备（包括本机运行时）', checklist=CHECKLIST)


def check_tool(name, group, args):
    if not enabled():
        return
    if group == 'control':
        refuse(name)
    if name == 'io_scan':
        refuse('扫描现场设备')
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
    if op in _SAFETY_OPS:
        for k in ('path', 'parent', 'a', 'b'):
            if _SAFETY.match(str(args.get(k) or '')):
                raise c.ToolError('SAFETY_READ_ONLY', f'TwinSAFE 节点只读：{args[k]}', '安全功能由有资质的工程师在 XAE 的安全编辑器中修改；用 safety_read 查看')


    if op == 'mapping_import' and _TISC_OWNER.search(str(args.get('xml') or '')):
        raise c.ToolError('SAFETY_READ_ONLY', '映射中含 TwinSAFE 链接，没有导入', '安全链接由有资质的工程师在 XAE 中修改')


def check_worker(op, args):
    """Last check before a request leaves for the XAE worker. The worker repeats it."""
    check_safety(op, args)
    if enabled() and (op in WORKER_OPS or (op == 'consume' and _SCAN.search(str(args.get('xml', ''))))):
        refuse('XAE ' + op)


def check_ads(what):
    if enabled():
        refuse('ADS ' + what)
