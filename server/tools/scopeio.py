"""TwinCAT Scope: record with the Scope project of the open solution, and turn a recording into a table for signal_analyze."""
import os, re, subprocess
from pathlib import Path
import common as c
from lib import fs, tables
from tools import automation, engineering
from tools.automation import BRIDGE

UNVERIFIED = '按倍福 Scope 自动化接口手册编写，用模拟的 XAE 测试过；没有在装有 Scope 的真实 XAE 上运行过'
FUNCTIONS = ('TE130x-Scope-View', 'TE130X-Scope-View', 'TF3300-Scope-Server')
FNAME = c.S('文件名，不含扩展名', 80, pattern=r'[\w\u4e00-\u9fff][\w\u4e00-\u9fff .-]*')


def export_tools():
    """The converter that TwinCAT Scope installs, newest location first."""
    base = [os.environ.get('TWINCAT3DIR', '')] + [os.path.join(os.environ.get(k, ''), 'Beckhoff', 'TwinCAT') for k in ('ProgramFiles(x86)', 'ProgramFiles')]
    out = []
    for b in base:
        b = re.sub(r'[\\/]3\.1[\\/]?$', '', b.rstrip('\\/'))
        for f in FUNCTIONS:
            p = os.path.join(b, 'Functions', f, 'TC3ScopeExportTool.exe')
            if b and os.path.isfile(p) and p.lower() not in [x.lower() for x in out]:
                out.append(p)
    return out


def _target(name, ext, sub):
    d = engineering._export_dir() / sub
    d.mkdir(exist_ok=True)
    p = d / (name + ext)
    if p.exists():
        raise c.ToolError('OBJECT_EXISTS', '文件已存在，不会覆盖：' + fs.rel_of(p), '换一个 file_name')
    return p


@c.tool('scope_record', '用当前打开方案中的 Scope 工程记录一段数据并保存为 .svdx：开始、等待指定秒数、停止、保存。只读取变量，不写 PLC、不启动 PLC、不使能轴；机器要不要动由现场人员决定。需要运行中的控制器，记录对象和目标以 .tcscopex 中的设置为准（先用 scope_read 核对）。'
        'action="list" 只列出方案中的 Scope 工程。' + UNVERIFIED + '。',
        params={'action': c.S('默认 list', 10, ('list', 'record')), 'scope': c.S('record：Scope 工程文件名（方案里只有一个时可省略）', 260), 'seconds': c.I('record：记录时长，默认 10', 1, 300), 'file_name': FNAME, 'to_csv': c.B('record：保存后用倍福的导出程序再转成 CSV')},
        group='monitor', readonly=False)
def scope_record(action='list', scope=None, seconds=10, file_name=None, to_csv=False):
    engineering._need_open()
    rows = BRIDGE.call('scope_list', timeout=automation.T_SHORT)['scopes']
    if action.lower() == 'list':
        return {'scopes': rows, 'export_tool': export_tools()[:1], 'verification': UNVERIFIED}
    if not file_name:
        raise c.ToolError('INVALID_ARGS', 'record 需要 file_name')
    hit = [r for r in rows if not scope or r['name'].lower() in (scope.lower(), scope.lower() + '.tcscopex', Path(scope.replace('\\', '/')).name.lower())]
    if len(hit) != 1:
        raise c.ToolError('OBJECT_NOT_FOUND', '方案中没有这个 Scope 工程' if not hit else '有多个 Scope 工程，请用 scope 指定', '用 scope_create 生成 .tcscopex，在 XAE 中把它加入方案' if not hit else '', candidates=[r['name'] for r in rows])
    out = _target(file_name, '.svdx', 'scope')
    r = BRIDGE.call('scope_record', {'project': hit[0]['project'], 'item': hit[0]['name'], 'seconds': seconds, 'file': str(out)}, timeout=seconds + 90)
    if not out.is_file() or not out.stat().st_size:
        raise c.ToolError('NOT_SAVED', 'Scope 没有生成数据文件', '在 XAE 的 Scope 窗口查看提示：目标是否可达、变量是否存在、Scope 授权是否有效', scope=r)
    res = {'recorded': True, 'scope': hit[0]['name'], 'seconds': r.get('seconds', seconds), 'file': fs.rel_of(out), 'bytes': out.stat().st_size, 'verification': UNVERIFIED, 'next': 'scope_export 转成 CSV，再用 signal_analyze 分析'}
    if to_csv:
        res['csv'] = scope_export(res['file'])
    return res


@c.tool('scope_export', '把 Scope 记录（.svdx/.svd）用倍福自带的 TC3ScopeExportTool 转成 CSV，返回列、行数和时间间隔，可直接交给 signal_analyze。离线转换，不连接控制器，也不启动 XAE；原记录不变。需要本机装有 TwinCAT Scope。',
        ('file',), params={'file': c.S('.svdx 或 .svd 相对路径（projects/、workspace/ 或 @目录）'), 'output': c.S('输出 .csv 的相对路径（在 workspace/ 中），默认放在记录旁边；记录不在 workspace/ 时放到 workspace/_data/')}, group='project', readonly=False)
def scope_export(file, output=None):
    area, src, rel = fs.resolve(file, kinds={'.svdx', '.svd'})
    if output:
        a, dst, _ = fs.resolve(output, must_exist=False, kinds={'.csv'})
        if a != 'workspace':
            raise c.ToolError('READ_ONLY', '只写入 workspace/', '')
    else:
        dst = tables.beside(file, src.stem + '.csv')
    if dst.exists():
        raise c.ToolError('OBJECT_EXISTS', '文件已存在，不会覆盖：' + dst.name, '换一个 output')
    tools = export_tools()
    if not tools:
        raise c.ToolError('TOOL_NOT_FOUND', '本机没有找到 TC3ScopeExportTool.exe', '它随 TwinCAT 3 Scope View（TE130x）或 Scope Server（TF3300）安装；也可以在 Scope 中手动导出 CSV')
    if any('"' in str(x) for x in (src, dst)):
        raise c.ToolError('INVALID_ARGS', '路径中不能有引号')
    # The tool takes name=value pairs; the whole pair is quoted when the path holds a space.
    args = [tools[0], f'svd={src}', f'target={dst}', 'silent']
    try:
        r = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=600, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired:
        raise c.ToolError('TIMEOUT', '导出超过 10 分钟，已停止', '记录太长时在 Scope 中分段导出')
    except OSError as e:
        raise c.ToolError('TOOL_FAILED', '无法运行 TC3ScopeExportTool：' + type(e).__name__)
    if not dst.is_file():
        raise c.ToolError('TOOL_FAILED', f'导出失败，退出码 {r.returncode}', '在 Scope 中打开该记录确认文件完整', output=(r.stdout + r.stderr).decode('utf-8', 'replace')[-800:])
    try:
        out = {'exported': True, 'source': rel, 'file': fs.rel_of(dst)}
        t = tables.load(out['file'])
        out.update(rows=t['rows'], columns=[x['name'] for x in t['columns']], format=t['format'])
    except c.ToolError as e:
        out = {'exported': True, 'source': rel, 'file': str(dst), 'note': '已导出，但这里读不出表格：' + str(e.error)}
    return dict(out, tool=tools[0], verification=UNVERIFIED)
