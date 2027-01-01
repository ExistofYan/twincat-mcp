"""Talks to scripts/xae_worker.ps1, a long-lived PowerShell process that holds the XAE DTE object.

Protocol: one JSON object per line on stdin {"id":n,"op":"...","args":{...}};
the worker answers one line prefixed with MARK: {"id":n,"ok":true,"data":{...}} or
{"id":n,"ok":false,"code":"...","error":"...","hint":"..."}. Other output is kept as a log tail.
The worker only knows a fixed list of operations; no script text is ever sent to it.
"""
import os, sys, json, base64, contextlib, queue, subprocess, threading, time, collections
import common as c
from lib import diag, offline, sessions, winobs

MARK = '@@TCX@@'
DIALOGS = None          # set by tools.automation: the dialogs open in the XAE in use, read from outside
GONE = None             # set by tools.automation: True when the XAE in use has exited; it also forgets it
WATCH = None            # set by tools.automation: answers the one question that may be answered for the user; WATCH(op) -> True when it did
DIED = None             # set by tools.automation: DIED(op, error) turns an error that a dead XAE has caused into XAE_DIED with the crash record
COMMAND = None          # tests set a list, e.g. [sys.executable, 'fake_worker.py']


def open_dialogs():
    """What blocks XAE, for an error message. Never fails: it only adds to an error that is raised anyway."""
    try:
        found = DIALOGS() if DIALOGS else None
    except Exception:
        return {}
    return {'dialogs': found} if found else {}


RUN_OPS = {'activate', 'login', 'plc_command'}      # these show questions that only a person may answer
DIALOG_S, UNREAD_S = 3.0, 20.0                      # a window has to stay this long (longer when its buttons cannot be read); progress windows come and go


def question(blocking=False):
    """A dialog with something to choose, or None. A window with nothing but "Cancel" shows progress and is not a question.
    A window that leaves XAE usable (its main window still takes input) and cannot be read is no question either;
    blocking=True: any window that leaves XAE usable is none."""
    rows = [d for d in open_dialogs().get('dialogs') or [] if (d.get('blocks', True) or not blocking and d['buttons']) and (not d['buttons'] or any(winobs.label(b) not in winobs._CANCEL for b in d['buttons']))]
    return next((d for d in rows if d['buttons']), rows[0] if rows else None)


def gone(op):
    try:
        return op not in ('start', 'instances', 'ping', 'quit') and bool(GONE and GONE())
    except Exception:
        return False


def watch(op):
    try:
        return bool(WATCH and WATCH(op))
    except Exception as e:                  # watching must never break the call it watches
        c.log(f'检查对话框失败：{type(e).__name__} {e}')
        return False


class Turn:
    """XAE serves one tool at a time, from the first time the tool uses XAE until the tool ends, in the order of arrival. Otherwise
    another AI session could open its own project between the loading and the build of this one."""
    def __init__(self):
        self.cv, self.owner, self.depth, self.waiting = threading.Condition(), None, 0, collections.deque()
        self.keep = False                   # until the tool ends, not only for one call
        self.who = None

    def acquire(self, timeout):
        me = threading.get_ident()
        with self.cv:
            if self.owner == me:
                self.depth += 1
                return True
            ticket, end = object(), time.monotonic() + timeout
            self.waiting.append(ticket)
            try:
                while self.owner is not None or self.waiting[0] is not ticket:
                    left = end - time.monotonic()
                    if left <= 0:
                        return False
                    self.cv.wait(min(left, 1.0))
                    c.check_cancel()
                op, tool = c.current_op()
                self.owner, self.depth, self.keep = me, 1, bool(tool)
                self.who = {'op': op, 'tool': tool, 'since': time.time(), 'session': sessions.current()}
                return True
            finally:
                self.waiting.remove(ticket)
                self.cv.notify_all()

    def release(self, end=False):
        with self.cv:
            if self.owner != threading.get_ident():
                return
            self.depth = 0 if end else self.depth - 1
            if self.depth <= 0 and (end or not self.keep):
                self.owner, self.who, self.depth = None, None, 0
                self.cv.notify_all()

    def mine(self):
        return self.owner == threading.get_ident()


class Bridge:
    def __init__(self):
        self.proc = None
        self.turn = Turn()
        self.answers = queue.Queue()
        self.tail = collections.deque(maxlen=60)
        self.seq = 0
        self.started_at = None
        self.pending = None      # (id, op, since) of a call that timed out
        self.current = None      # (op, since) of the call running now
        self.only = None         # while the person's own project is borrowed for one command: the thread that may use it

    # ----------------------------------------------------------- process
    def _command(self):
        if COMMAND:
            return list(COMMAND)
        if os.name != 'nt':
            raise c.ToolError('XAE_NOT_FOUND', 'XAE 自动化只能在 Windows 离线机上运行')
        script = c.ROOT / 'scripts' / 'xae_worker.ps1'
        if not script.is_file():
            raise c.ToolError('XAE_NOT_FOUND', '缺少 scripts/xae_worker.ps1')
        ps = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe')
        path = str(script).replace("'", "''")
        boot = ("$ErrorActionPreference='Stop';$f='" + path + "';"
                ". ([scriptblock]::Create([IO.File]::ReadAllText($f,[Text.Encoding]::UTF8)))")
        enc = base64.b64encode(boot.encode('utf-16-le')).decode('ascii')
        return [ps, '-NoLogo', '-NoProfile', '-NonInteractive', '-Sta', '-EncodedCommand', enc]

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def _spawn(self):
        flags = 0x08000000 if os.name == 'nt' else 0      # CREATE_NO_WINDOW
        env = dict(os.environ, TCMCP_OFFLINE='1' if offline.enabled() else '0', TCMCP_RUN='1' if offline.run_session() else '0', TCMCP_CACHE=str(c.output_dir() / 'cache'),
                   TCMCP_SILENT=str(c.settings()['xae'].get('silent_mode', 'own')))
        self.proc = subprocess.Popen(self._command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, cwd=str(c.ROOT), creationflags=flags, env=env)
        diag.event('worker_started', pid=self.proc.pid)
        self.answers = queue.Queue()
        self.started_at = time.time()
        threading.Thread(target=self._read_out, args=(self.proc, self.answers), daemon=True).start()
        threading.Thread(target=self._read_err, args=(self.proc,), daemon=True).start()

    def _read_out(self, proc, answers):
        for raw in iter(proc.stdout.readline, b''):
            line = raw.decode('utf-8', 'replace').strip().lstrip('\ufeff')
            if line.startswith(MARK):
                try:
                    answers.put(json.loads(line[len(MARK):]))
                except ValueError:
                    self.tail.append('bad answer: ' + line[:200])
            elif line:
                self.tail.append(line[:300])
        answers.put(None)

    def _read_err(self, proc):
        for raw in iter(proc.stderr.readline, b''):
            line = raw.decode('utf-8', 'replace').strip()
            if line:
                self.tail.append('ERR ' + line[:300])

    def kill(self):
        p, self.proc = self.proc, None
        if p:
            diag.event('worker_ended', pid=p.pid, exit_code=p.poll())
        if p and p.poll() is None:
            try:
                p.kill()
                p.wait(5)
            except Exception:
                pass

    # ----------------------------------------------------------- calls
    def _drain(self):
        """Pick up late answers; clear the pending marker when its answer arrives."""
        while True:
            try:
                ans = self.answers.get_nowait()
            except queue.Empty:
                return
            if ans is None:
                self.pending = None
                self.kill()
                return
            if self.pending and ans.get('id') == self.pending[0] and 'progress' not in ans:
                c.log(f'XAE 操作 {self.pending[1]} 迟到完成（{int(time.time() - self.pending[2])} 秒）')
                self.pending = None

    def take(self, wait=None):
        """Wait for the turn of this tool. The same tool may take it again."""
        wait = c.settings()['xae'].get('busy_wait_s', 45) if wait is None else wait
        if self.turn.mine():
            return self.turn.acquire(0)
        with (diag.span('xae_queue') if self.turn.owner is not None else contextlib.nullcontext()):
            got = self.turn.acquire(wait)
        if not got:
            who, cur = self.turn.who or {}, self.current
            run, now = cur[0] if cur else None, time.time()
            row = who.get('session')
            whose = f'另一个 AI 会话（{sessions.label(row)}）' if row and row is not sessions.current() else '前一个请求'
            stage = next((a['stage'] for a in diag.active() if a['op'] == who.get('op')), None)
            doing = '正在等离线机上的人点弹窗' if (stage or '').startswith('human_') else f'正在 {run}' if run else '两步之间'
            raise c.ToolError('XAE_BUSY', f'XAE 正在给{whose}做 {who.get("tool") or run or "?"}（已 {int(now - who.get("since", now))} 秒，{doing}），排队 {wait:g} 秒仍未轮到',
                              '这不是故障，不要重启服务或 XAE。先做不用 XAE 的事（读代码、plc_check、st_test），约 30 秒后用同样的参数再调用。经常要等，就请用户再双击一次 start.bat，给另一个会话单独开一个服务',
                              running=run, tool=who.get('tool'), seconds=int(now - who.get('since', now)), waiting_for_person=(stage or '').startswith('human_'))

    @contextlib.contextmanager
    def hold(self):
        """Several calls that belong together, also outside of a tool."""
        self.take()
        try:
            yield
        finally:
            self.turn.release()

    def call(self, op, args=None, timeout=60, queue=None):
        """queue: how long to wait for a running operation; default busy_wait_s of the settings."""
        args = args or {}
        if self.only not in (None, threading.get_ident()):
            raise c.ToolError('XAE_BUSY', '正在对用户自己打开的工程执行运行命令，别的操作不能用这个 XAE', '等它结束再试')
        offline.check_worker(op, args)
        wait = c.settings()['xae'].get('busy_wait_s', 45) if queue is None else queue
        self.take(wait)
        try:
            self.current = (op, time.time())
            with diag.span('xae_' + op):
                try:
                    return self._call(op, args, timeout)
                except c.ToolError as e:
                    if DIED and op not in ('quit', 'instances', 'start') and DIED(op, e, args):
                        self.kill()
                        self.pending = None
                    raise
        finally:
            self.current = None
            self.turn.release()

    def _call(self, op, args, timeout):
        if self.alive():
            self._drain()
        if self.alive() and gone(op):           # XAE has exited since the last call: a new worker starts clean
            self.kill()
            self.pending = None
            diag.event('xae_closed_by_user', op_name=op)
            if op != 'status':              # nothing was running: the user may have closed it, so it is not reopened without being asked for
                raise c.ToolError('XAE_CLOSED', 'XAE 已经退出（被关闭或崩溃）', '用户同意后用 xae_start 重新打开，再 xae_open')
        if self.pending and self.alive() and (self.pending[1] == 'status' or watch(self.pending[1])):       # a question about the state ends by itself; the question that held it is answered: give it a moment to finish
            end = time.time() + 20
            while self.pending and self.alive() and time.time() < end:
                time.sleep(0.2)
                self._drain()
        if self.pending and self.alive():
            pid, pop, since = self.pending
            raise c.ToolError('XAE_BUSY', f'XAE 仍在执行之前的 {pop}（已 {int(time.time() - since)} 秒）',
                              '不要重复调用；用 xae_dialog 查看是哪个对话框在等待。确认卡死后可调用 xae_quit 断开（不会关闭 XAE）', **open_dialogs())
        if not self.alive():
            self.pending = None
            with diag.span('worker_start'):
                self._spawn()
            c.log(f'XAE 工作进程启动 pid={self.proc.pid}')
        self.seq += 1
        msg = json.dumps({'id': self.seq, 'op': op, 'args': args}, ensure_ascii=True) + '\n'
        try:
            self.proc.stdin.write(msg.encode('ascii'))
            self.proc.stdin.flush()
        except OSError:
            self.kill()
            raise c.ToolError('XAE_FAILED', 'XAE 工作进程已退出', '再调用一次 xae_start', log=list(self.tail)[-8:])
        started = time.time()
        deadline = started + timeout
        phase, asked = '', None              # what the worker said it is doing; (dialog, since)
        while True:
            left = deadline - time.time()
            try:
                c.check_cancel()
            except c.ToolError as e:
                self.pending = (self.seq, op, started)
                e.extra.update(op=op, outcome_unknown=False)
                raise
            if left <= 0:
                # Do not kill the worker: that would drop the XAE it holds. Remember the call instead.
                self.pending = (self.seq, op, started)
                diag.event('xae_no_answer', op_name=op, seconds=timeout)
                c.log(f'XAE 操作 {op} 超过 {timeout} 秒仍未返回，保持连接等待')
                raise c.ToolError('TIMEOUT', f'XAE 操作 {op} 超过 {timeout} 秒未完成',
                                  'XAE 可能仍在执行或弹出了对话框。不要重复调用；用 xae_dialog 查看对话框内容，稍后用 xae_status 查看进度',
                                  outcome_unknown=True, **open_dialogs(), log=list(self.tail)[-8:])
            try:
                ans = self.answers.get(timeout=min(left, 1.0))
            except queue.Empty:
                if gone(op):                # a call into a dead XAE can hang for minutes: end it now
                    self.kill()
                    self.pending = None
                    c.STATE['xae_closed'] = False
                    raise c.ToolError('XAE_DIED', f'XAE 在执行 {op} 时退出（{int(time.time() - started)} 秒后发现）', '用 xae_start 重新打开，再 xae_open；没有保存的内容已丢失，磁盘文件不受影响', op=op, log=list(self.tail)[-8:])
                watch(op)
                d = question() if op in RUN_OPS else None
                if not d or not asked or asked[0] != d:
                    asked = (d, time.time()) if d else None
                elif time.time() - asked[1] >= (DIALOG_S if d['buttons'] else UNREAD_S):
                    self.pending = (self.seq, op, started)
                    diag.event('xae_dialog_blocks', op_name=op, title=d['title'], phase=phase)
                    raise c.ToolError('XAE_DIALOG', f'XAE 停在对话框“{d["title"]}”上，{op} 没有做完' + (f'（正在{phase}）' if phase else '') + '：' + (' '.join(d['text'])[:400] or '（读不出里面的文字）'),
                                      '把标题、文字和按钮原样告诉用户，由用户在离线机选；选完后 XAE 会接着做完，再用 tc_run_state 看结果。不要重新激活', outcome_unknown=True, phase=phase, dialogs=[d])
                continue
            if ans is None:
                self.kill()
                c.log('XAE 工作进程意外退出')
                raise c.ToolError('XAE_FAILED', 'XAE 工作进程意外退出', '本次操作结果未知，没有自动重做；XAE 窗口不受影响。用 xae_status 核对后再决定',
                                  outcome_unknown=True, op=op, log=list(self.tail)[-8:])
            if ans.get('id') != self.seq:
                continue        # stale answer from an earlier timed-out call
            if 'progress' in ans:           # still working; says at what
                phase = ans['progress']
                diag.touch(ans['progress'])
                diag.event('xae_progress', op_name=op, doing=ans['progress'], seconds=round(time.time() - started, 1))
                continue
            if ans.get('ok'):
                return ans.get('data') or {}
            raise c.ToolError(ans.get('code') or 'XAE_FAILED', ans.get('error') or 'XAE 操作失败', ans.get('hint') or '',
                              **{k: ans[k] for k in ('detail', 'xml_error', 'system_messages', 'system_messages_note') if ans.get(k)},
                              **(open_dialogs() if ans.get('code') == 'XAE_BUSY' else {}))

    def info(self):
        d = {'alive': self.alive(), 'pid': self.proc.pid if self.alive() else None}
        cur = self.current
        if cur:
            d['running'] = {'op': cur[0], 'seconds': int(time.time() - cur[1])}
            return d
        if self.alive():
            self._drain()
        if self.pending:
            d['pending'] = {'op': self.pending[1], 'seconds': int(time.time() - self.pending[2])}
        return d

    def used_by(self):
        """The tool of another request that XAE is working for, or None."""
        who = None if self.turn.mine() else self.turn.who
        return who and {'tool': who['tool'], 'seconds': int(time.time() - who['since']), **({'session': sessions.label(who['session'])} if who['session'] else {})}

    def stop(self, quit_xae=False, owned=False, discard=False):
        """End the worker. XAE itself stays open unless quit_xae is True and this worker created it."""
        closed = False
        if self.alive() and not self.pending:
            try:
                closed = self.call('quit', {'close_xae': bool(quit_xae), 'owned': bool(owned), **({'discard': True} if discard else {})}, timeout=20).get('xae_closed', False)
            except c.ToolError:
                pass
        self.kill()
        self.pending = None
        return closed


BRIDGE = Bridge()
c.AT_END.append(lambda: BRIDGE.turn.release(end=True))
