"""xae_crash_check.bat: why does XAE crash on this machine? For the person at the machine, works offline.

Part 1 only reads: crash records, the last dump, versions, rights, XAE's own user folders.
Part 2 (after a yes) starts XAE up to six times, each time doing a little more, to find the step that ends it.
"""
import base64, os, re, subprocess, sys, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'server'))
import common as c
from lib import crash, winobs
from tools import engineering, environment

CASES = {1: '只启动 XAE', 2: '再加载 TwinCAT 组件', 3: '再新建空的 TwinCAT 工程', 4: '再加入 PLC 子工程并保存', 5: '用本服务平常的方式新建工程', 6: '用本服务平常的方式打开第 4 步的工程'}
LIMIT_S = 240
PS = None                # tests: another PowerShell


def conclude(manual, got):
    """got: {case: 'OK' | 'CRASH' | 'ERROR' | 'TIMEOUT'}. What follows from it, and what to do next."""
    bad = next((n for n in sorted(got) if got[n] != 'OK'), None)
    if bad is None:
        if manual == 'yes':
            return '手工操作会崩溃，程序调用这次没有崩溃。崩溃不是每次出现，再运行一次；仍不能重现时，把手工操作的最后一步记下来。'
        return 'XAE 本身和本服务的调用这次都正常。只有某个工程会崩溃时，问题在那个工程：用 workspace_history 找最近的修改。'
    if got[bad] in ('ERROR', 'TIMEOUT'):
        return f'第 {bad} 步没有崩溃，但没有做完（见上面的提示）。先处理提示里的问题，再运行一次。'
    if bad <= 4:
        return {1: '只启动就崩溃：问题在 XAE 外壳、它的扩展或用户配置，与 TwinCAT 工程和本服务都无关。做“处理步骤”的 A，不行再做 C。',
                2: '加载 TwinCAT 组件就崩溃：TwinCAT 的 XAE 组件装坏了，或被别的软件干扰。做 B，不行再做 C。',
                3: '用倍福示例的方法建空工程就崩溃：不是工程文件的问题，也不是本服务的调用方式引起的。做 A、B，不行再做 C。',
                4: '空工程正常，加入 PLC 就崩溃：问题在 PLC 部分的组件。做 A、B，不行再做 C；C 之前可以先把这份报告发给倍福技术支持。'}[bad]
    return ('倍福示例的方法正常，本服务平常的方式会崩溃：是本服务的调用方式引起的。立即可用的办法：把 config/settings.json 的 xae 里加上 "silent_mode": "off"，重启服务；'
            '服务在崩溃后也会自动改用慢速方式。请把这份报告发回来，好从程序上改掉。')


def mask(text):
    for k in ('USERPROFILE', 'USERNAME', 'COMPUTERNAME'):
        v = os.environ.get(k)
        if v and len(v) > 2:
            text = re.sub(re.escape(v), lambda m: f'%{k}%', text, flags=re.I)
    return text


class Report:
    def __init__(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / '崩溃检查报告.txt'
        self.path.write_text('', encoding='utf-8-sig')

    def __call__(self, text=''):
        print(text)
        with open(self.path, 'a', encoding='utf-8') as f:
            f.write(mask(str(text)) + '\n')


def rights():
    out = []
    try:
        import ctypes, winreg
        out.append('本程序以管理员身份运行：' + ('是' if ctypes.windll.shell32.IsUserAnAdmin() else '否'))
        for hive, name in ((winreg.HKEY_CURRENT_USER, '当前用户'), (winreg.HKEY_LOCAL_MACHINE, '所有用户')):
            try:
                with winreg.OpenKey(hive, r'Software\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers') as k:
                    for i in range(winreg.QueryInfoKey(k)[1]):
                        n, v, _ = winreg.EnumValue(k, i)
                        if 'tcxaeshell' in n.lower():
                            out.append(f'{name}给 TcXaeShell.exe 设了兼容选项：{v}（建议在文件属性的“兼容性”页全部取消）')
            except OSError:
                pass
    except (ImportError, AttributeError):
        pass
    return out


def folders():
    """Where this XAE keeps its settings and caches for the user. Found, not assumed."""
    out = []
    for env in ('LOCALAPPDATA', 'APPDATA'):
        for maker in ('Microsoft', 'Beckhoff'):
            root = Path(os.environ.get(env, '?')) / maker
            try:
                out += [f'%{env}%\\{maker}\\{p.name}\\{q.name}' for p in root.glob('TcXaeShell*') for q in p.iterdir() if q.is_dir()]
            except OSError:
                pass
    return out


def evidence(say):
    say('==== 第 1 部分：已有的崩溃证据（只读） ====')
    r = environment.crash_log(count=5, days=30)
    say(f'最近 30 天的崩溃记录：{r.get("found", 0)} 条')
    for x in r.get('signatures') or []:
        say(f'  {x["count"]} 次  {x["signature"]}  最近 {x["last"]}  该模块编译于 {x["module_built"] or "?"}')
    d = r.get('last_dump')
    if d:
        e = d['exception'] or {}
        say(f'最近一次转储：{e.get("at")}，{e.get("access", "")} {e.get("target", "")}')
        say('  调用痕迹：' + '、'.join(d['stack'][:16]))
        say('  不属于 Windows 和倍福的模块：' + ('、'.join(f'{m["name"]} {m["version"] or ""}' for m in d['foreign_modules']) or '没有'))
    elif r.get('dump_problem'):
        say('转储：' + r['dump_problem'] + '（右键“以管理员身份运行”再试）')
    say('TwinCAT 文件（编译日期应当接近；文件版本号各自编号，本来就不同）：')
    for f in r.get('components') or []:
        say(f'  {f["built"] or "?":<12}{f["version"] or "?":<16}{f["file"]}')
    for x in r.get('conclusions') or []:
        say('结论：' + x)
    for x in rights():
        say(x)
    say('XAE 的用户配置和缓存文件夹（处理步骤 A 要用）：')
    for x in folders() or ['  没有找到']:
        say('  ' + x)


def one(n, work, tpl, say):
    ps = PS or [os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe'), '-NoLogo', '-NoProfile', '-NonInteractive', '-Sta']
    q = lambda v: "'" + str(v).replace("'", "''") + "'"
    boot = (f"& ([scriptblock]::Create([IO.File]::ReadAllText({q(ROOT / 'scripts' / 'crash_case.ps1')},[Text.Encoding]::UTF8))) -Case {n} -Dir {q(work)} -Template {q(tpl)} "
            f"-ProgIds {q(','.join(c.settings()['xae']['progids']))} -Root {q(ROOT)}")
    cmd = [*ps, '-EncodedCommand', base64.b64encode(boot.encode('utf-16-le')).decode('ascii')]
    before = {r['pid'] for r in winobs.snapshot() or []}
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    lines, end, pid, state = [], time.monotonic() + LIMIT_S, None, None
    threading.Thread(target=lambda: [lines.append(x.decode('utf-8', 'replace') if b'@@' in x else '') for x in iter(p.stdout.readline, b'')], daemon=True).start()
    shown = 0
    while state is None:
        time.sleep(0.5)
        for x in lines[shown:]:
            shown += 1
            m = re.search(r'@@(\w+) ?(.*)', x)
            if m and m[1] == 'STEP':
                say('    ' + m[2].strip())
            elif m and m[1] == 'PID':
                pid = int(m[2]) or None
            elif m and m[1] == 'OK':
                state = 'OK'
            elif m and m[1] == 'ERROR':
                state = 'ERROR'
                say('    ' + m[2].strip())
        if pid is None:
            new = [r['pid'] for r in winobs.snapshot() or [] if r['pid'] not in before]
            pid = new[0] if len(new) == 1 else None
        if state != 'OK' and pid and (winobs.same_process(pid, None) is False or winobs.crashing(pid)):
            state = 'CRASH'
        elif state is None and p.poll() is not None and shown == len(lines):
            state = 'ERROR'
        elif state is None and time.monotonic() > end:
            state = 'TIMEOUT'
            say('    超过时间没有做完，可能有对话框在等待，看一下 XAE 窗口')
    if state == 'ERROR' and pid:            # the error may only be the consequence of a crash that has not been recorded yet
        time.sleep(3)
        if winobs.same_process(pid, None) is False or winobs.crashing(pid, 0):
            state = 'CRASH'
    if state == 'CRASH':
        found = crash.wait(pid)
        say('    崩溃：' + (found['signature'] if found else '没有找到事件记录'))
    try:
        p.wait(20)
    except subprocess.TimeoutExpired:
        p.kill()                            # only the helper; an XAE window is never ended by force
    return state


def steps(say, manual):
    say('==== 第 2 部分：逐步试 ====')
    work = c.output_dir() / 'crash_check' / time.strftime('%Y%m%d_%H%M%S')
    work.mkdir(parents=True)
    tpl = next((t for t in engineering._templates() if t and os.path.isfile(t)), None)
    if not tpl:
        say('找不到 TwinCAT 工程模板 TwinCAT Project.tsproj：XAE 安装不完整，直接做处理步骤 B')
        return
    got = {}
    for n, title in CASES.items():
        while winobs.snapshot():
            input('  还有 XAE 窗口（或“已停止工作”的提示）开着。请保存后关闭，再按回车 ')
        say(f'  第 {n} 步：{title}')
        got[n] = one(n, work, tpl, say)
        say(f'  第 {n} 步结果：' + {'OK': '正常', 'CRASH': 'XAE 崩溃', 'ERROR': '没有做完', 'TIMEOUT': '超时'}[got[n]])
        if got[n] != 'OK':
            break
        for _ in range(40):
            if not winobs.snapshot():
                break
            time.sleep(0.5)
    say('结论：' + conclude(manual, got))


def main():
    say = Report(c.output_dir() / 'crash_check')
    say('TwinCAT MCP ' + c.VERSION + ' XAE 崩溃检查 ' + time.strftime('%Y-%m-%d %H:%M'))
    evidence(say)
    if os.name == 'nt' and sys.stdin.isatty():
        print('\n接下来会自己启动 XAE 最多 6 次，每次多做一点，找出是哪一步崩溃。只新建空工程，放在 output\\crash_check，不激活、不下载。大约 5 分钟。')
        q = input('先回答：自己手工打开 XAE，新建一个空的 TwinCAT 工程，会崩溃吗？ y=会  n=不会  回车=没试过 > ').strip().lower()
        manual = {'y': 'yes', 'n': 'no'}.get(q)
        say('手工新建空工程：' + {'yes': '会崩溃', 'no': '不会崩溃', None: '没有试'}[manual])
        if input('开始逐步试？ y=开始  其它键=不试 > ').strip().lower() == 'y':
            steps(say, manual)
    say('处理步骤见 docs\\XAE崩溃处理.md')
    print('\n报告：' + str(say.path))


if __name__ == '__main__':
    main()
