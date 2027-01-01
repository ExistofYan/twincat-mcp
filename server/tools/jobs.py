"""Receipts for long work, and the answer to "why did that take so long?"."""
import common as c
from tools import automation
from lib import diag, instance, jobs, sessions, winobs

JOB_TOOLS = ('motion_project', 'servo_project', 'cpp_program', 'visu_check', 'xae_open', 'xae_build', 'plc_change', 'plc_autofix', 'plc_check_all', 'plc_static_analysis', 'tc_new_project',
             'tc_save_archive', 'plc_save_library', 'project_checkout', 'st_test', 'build_test_copy', 'run_regression')


@c.tool('job', '长任务收据：submit 提交（必须给 request_key），wait 等待并看进度，result 取结果，list 列出，cancel 取消（运行中的在当前步骤结束或等待 XAE 时停下）。同一 request_key 重复提交只执行一次；失败或取消后要用同一个 key 再做时加 retry=true；客户端超时或断线后用它找回结果，不要重做。',
        ('action',), params={'action': c.S('submit/wait/result/list/cancel', enum=('submit', 'wait', 'result', 'list', 'cancel')),
                             'tool': c.S('submit：要执行的工具，可用 ' + ' '.join(JOB_TOOLS), 60), 'args': c.O({}, (), '该工具的参数', extra=True),
                             'request_key': c.S('submit：本次工作的唯一标识，重试时保持不变', 80, pattern=r'[A-Za-z0-9_.:\-]{6,80}'),
                             'retry': c.B('submit：这个 key 上次失败或被取消，重新执行，默认 false'),
                             'handle': c.S('任务号', 20), 'wait_s': c.I('wait：最多等几秒，默认 25', 0, 60)},
        group='project', readonly=False)
def job(action, tool=None, args=None, request_key=None, handle=None, wait_s=25, retry=False):
    if action == 'list':
        return {'jobs': jobs.listing()}
    if action == 'submit':
        if not tool or not request_key:
            raise c.ToolError('INVALID_ARGS', 'submit 需要 tool 和 request_key')
        if tool not in JOB_TOOLS or tool not in c.visible():
            raise c.ToolError('INVALID_ARGS', '不能作为任务提交：' + tool, '可用：' + ' '.join(t for t in JOB_TOOLS if t in c.visible()))
        args = args or {}
        problem = c.validate(c.visible()[tool][0]['inputSchema'], args)
        if problem:
            raise c.ToolError('INVALID_ARGS', problem, '用 twincat_describe 查看参数格式')
        from transport.http_mcp import run_tool
        mine = sessions.key()

        def runner(name, values):
            sessions.enter(mine)
            return run_tool(name, values)
        j = jobs.submit(tool, args, request_key, runner, retry)
        return dict(jobs.view(j['handle'], result=j['state'] in ('done', 'failed')), existing=j['existing'],
                    next='job(action="wait", handle=…) 查看进度')
    if not handle:
        raise c.ToolError('INVALID_ARGS', action + ' 需要 handle')
    if action == 'cancel':
        return jobs.cancel(handle)
    out = jobs.view(handle, result=action == 'result', wait_s=wait_s if action == 'wait' else 0)
    if action == 'wait' and out['state'] not in ('queued', 'running'):
        out['next'] = 'job(action="result") 取结果'
    return out


ADVICE = {'xae_queue': '多个请求在排队等同一个 XAE：等上一个完成再发下一个，或合并成一次 plc_change',
          'xae_open': '重新加载工程：把多处修改合并成一次 plc_change，只加载一次', 'xae_start': '启动或连接 XAE：保持 XAE 打开可省去',
          'xae_build': 'XAE 自己的编译时间：合并修改减少编译次数；不要每次 clean', 'worker_start': '启动 PowerShell 工作进程：只应出现一次，反复出现说明它在退出',
          'wait_xae_starting': '等待正在启动的 XAE', 'xae_instances': '查找已打开的 XAE'}
LIFE = {'worker_started', 'worker_ended', 'xae_seen', 'xae_exited', 'xae_launch_requested', 'xae_launched', 'xae_attached',
        'xae_closed_by_user', 'xae_no_answer', 'window_hidden', 'window_minimized', 'window_visible', 'window_busy', 'window_dialog',
        'window_off_screen', 'window_no_window', 'window_restore', 'solution_open', 'solution_reload', 'solution_in_place',
        'console_frozen', 'service_stalled', 'session_project_back', 'xae_reopened', 'project_load_failed', 'project_load_recovered', 'xae_replaced', 'xae_died', 'sync_fallback', 'duplicate_call_joined'}


@c.tool('why_slow', '解释“上次为什么这么慢/窗口为什么消失”：最慢的步骤排名（等人确认的时间单独列出）、每个工具的首次/中位数/P95 耗时和失败次数、是否重复启动或重新加载、XAE 与窗口时间线、现在卡在哪里、接下来怎么恢复。',
        params={'last': c.I('只看最近几次调用，默认 20', 1, 300)}, group='project')
def why_slow(last=20):
    rows = [r for r in diag.calls(last) if r['tool'] not in ('why_slow', 'job')]
    ev = diag.events(LIFE, 200)
    n = lambda k: sum(1 for e in ev if e['event'] == k)
    worst = max(rows, key=lambda r: r['seconds'] - r['human_seconds'], default=None)
    out = {'slowest_call': None, 'phase_ranking': diag.slowest(), 'per_tool': diag.per_tool(), 'running_now': [a for a in diag.active() if a['tool'] != 'why_slow'],
           'counts': {'worker_starts': n('worker_started'), 'xae_launches': n('xae_launch_requested'), 'xae_attached': n('xae_attached'),
                      'solution_reloads': n('solution_reload'), 'in_place_updates': n('solution_in_place'),
                      'window_hidden': n('window_hidden'), 'xae_exits': n('xae_exited')},
           'sessions_active': len(sessions.others()) + (sessions.current() is not None), 'xae_used_by': automation.BRIDGE.used_by(), 'service': instance.NUMBER,
           'timeline': ev[-40:], 'observable': winobs.snapshot() is not None}
    if worst:
        phases = sorted(((k, v) for k, v in worst['phases'].items()), key=lambda x: -x[1])
        out['slowest_call'] = {k: worst[k] for k in ('tool', 'time', 'code', 'seconds', 'human_seconds', 'phases', 'other_seconds')}
        machine = [(k, v) for k, v in phases if not k.startswith('human_')]
        if machine:
            out['slowest_step'] = {'phase': machine[0][0], 'seconds': machine[0][1], 'advice': ADVICE.get(machine[0][0])}
        if worst['human_seconds'] > worst['seconds'] / 2:
            out['note'] = '大部分时间在等离线机上的人点确认窗口，不是程序慢'
    cnt = out['counts']
    out['repeated_launch'] = cnt['xae_launches'] > 1
    snap = winobs.snapshot() or []
    todo = []
    frozen, stalled = [e['seconds'] for e in ev if e['event'] == 'console_frozen'], [e['seconds'] for e in ev if e['event'] == 'service_stalled']
    if c.console_stuck() or frozen:
        out['console_frozen'] = {'now_s': c.console_stuck(), 'times': len(frozen), 'longest_s': max(frozen, default=0)}
        todo.append('start.bat 的黑窗口有一段时间停止了显示（多半是被鼠标点过，标题前面有“选择”）。只是显示停住，AI 的请求照常处理；点一下窗口再按 Esc 就恢复')
    if stalled:
        out['service_stalled'] = {'times': len(stalled), 'longest_s': max(stalled)}
        todo.append(f'整个服务停过 {len(stalled)} 次，最长 {max(stalled):.0f} 秒：检查电脑睡眠和省电设置、安全软件是否在扫描这个文件夹、CPU 是否占满')
    waits = sum(r['phases'].get('xae_queue', 0) for r in rows)
    if waits > 30:
        todo.append(f'最近的调用排队等 XAE 共 {waits:.0f} 秒：几个会话在共用一个 XAE。请用户再双击一次 start.bat，给另一个会话单独开一个服务')
    if cnt['solution_reloads'] + n('solution_open') > 3:
        todo.append('工程反复重新加载：一个会话只做一个工程；多处修改合并成一次 plc_change')
    if any(r['dialogs'] for r in snap):
        todo.append('XAE 有对话框：请用户在离线机处理，然后再继续')
    if any(r['state'] == 'hidden' for r in snap):
        todo.append('窗口被隐藏：调用 xae_show 恢复')
    if out['running_now']:
        todo.append('仍有操作在执行：等它完成，不要重复发送')
    out['next'] = todo or ['没有卡住的操作，可以继续']
    if not out['observable']:
        out['note_window'] = '本机不能观察窗口（非 Windows 桌面），窗口状态为未知'
    return out
