"""Observe TcXaeShell processes and windows from outside, without COM and without taking focus.

Works while XAE is busy or shows a dialog, which is when DTE calls do not answer. Facts that
cannot be read are None, never guessed. PROVIDER is replaced by the selftest.
"""
import os, re, threading, time
from lib import diag

PROVIDER = None
EXES = ('tcxaeshell.exe', 'tcxaeshell64.exe')


# ------------------------------------------------------------------ Windows API
class _Win:
    def __init__(self):
        import ctypes
        from ctypes import wintypes as w
        self.ct, self.w = ctypes, w
        self.k = ctypes.WinDLL('kernel32', use_last_error=True)
        self.u = ctypes.WinDLL('user32', use_last_error=True)

        class Entry(ctypes.Structure):
            _fields_ = [('dwSize', w.DWORD), ('cntUsage', w.DWORD), ('pid', w.DWORD), ('heap', ctypes.c_void_p),
                        ('module', w.DWORD), ('threads', w.DWORD), ('parent', w.DWORD), ('pri', w.LONG),
                        ('flags', w.DWORD), ('exe', w.WCHAR * 260)]
        self.Entry = Entry
        self.Proc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        k, u = self.k, self.u
        k.CreateToolhelp32Snapshot.restype = w.HANDLE
        k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
        k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
        k.OpenProcess.restype = w.HANDLE
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.CloseHandle.argtypes = [w.HANDLE]
        k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
        k.WaitForSingleObject.restype = w.DWORD
        k.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
        k.GetProcessTimes.argtypes = [w.HANDLE] + [ctypes.POINTER(w.FILETIME)] * 4
        k.ProcessIdToSessionId.argtypes = [w.DWORD, ctypes.POINTER(w.DWORD)]
        u.EnumWindows.argtypes = [self.Proc, w.LPARAM]
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        u.GetWindowTextW.argtypes = u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        for f in ('IsWindowVisible', 'IsIconic', 'IsHungAppWindow', 'IsWindow', 'IsWindowEnabled'):
            getattr(u, f).argtypes = [w.HWND]
        u.GetWindow.restype = w.HWND
        u.GetWindow.argtypes = [w.HWND, w.UINT]
        u.MonitorFromWindow.restype = w.HANDLE
        u.MonitorFromWindow.argtypes = [w.HWND, w.DWORD]
        u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
        u.EnumChildWindows.argtypes = [w.HWND, self.Proc, w.LPARAM]
        u.GetDlgCtrlID.argtypes = u.GetParent.argtypes = [w.HWND]
        u.GetParent.restype = w.HWND
        u.SendMessageTimeoutW.restype = ctypes.c_void_p
        u.SendMessageTimeoutW.argtypes = [w.HWND, w.UINT, w.WPARAM, ctypes.c_void_p, w.UINT, w.UINT, ctypes.POINTER(ctypes.c_size_t)]
        u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]

    def pids(self):
        return [p for p, _, exe in self.processes() if exe in exes()]

    def crash_parents(self):
        """Processes that Windows is writing a crash report for: WerFault.exe is their child."""
        return {parent for _, parent, exe in self.processes() if exe == 'werfault.exe'}

    def processes(self):
        snap = self.k.CreateToolhelp32Snapshot(2, 0)
        if not snap or snap == self.w.HANDLE(-1).value:
            return []
        out, e = [], self.Entry()
        e.dwSize = self.ct.sizeof(e)
        try:
            ok = self.k.Process32FirstW(snap, self.ct.byref(e))
            while ok:
                out.append((int(e.pid), int(e.parent), e.exe.lower()))
                ok = self.k.Process32NextW(snap, self.ct.byref(e))
        finally:
            self.k.CloseHandle(snap)
        return out

    def created(self, pid):
        """Creation time as a FILETIME integer: PID plus this value identifies one process."""
        h = self.k.OpenProcess(0x1000, False, pid)
        if not h:
            return None
        try:
            t = [self.w.FILETIME() for _ in range(4)]
            if not self.k.GetProcessTimes(h, *[self.ct.byref(x) for x in t]):
                return None
            return (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime
        finally:
            self.k.CloseHandle(h)

    def hold(self, pid):
        return self.k.OpenProcess(0x101000, False, pid) or None          # SYNCHRONIZE, QUERY_LIMITED_INFORMATION

    def let_go(self, h):
        self.k.CloseHandle(h)

    def exit_code(self, h):
        if self.k.WaitForSingleObject(h, 0) != 0:
            return None                     # still running
        code = self.w.DWORD()
        return int(code.value) if self.k.GetExitCodeProcess(h, self.ct.byref(code)) else None

    def session(self, pid):
        s = self.w.DWORD()
        return int(s.value) if self.k.ProcessIdToSessionId(pid, self.ct.byref(s)) else None

    def windows(self, pids):
        rows = []

        def visit(hwnd, _):
            p = self.w.DWORD()
            self.u.GetWindowThreadProcessId(hwnd, self.ct.byref(p))
            if p.value in pids:
                title, cls = self.ct.create_unicode_buffer(300), self.ct.create_unicode_buffer(120)
                self.u.GetWindowTextW(hwnd, title, 300)
                self.u.GetClassNameW(hwnd, cls, 120)
                rows.append({'pid': int(p.value), 'hwnd': int(hwnd), 'title': title.value, 'class': cls.value,
                             'owned': bool(self.u.GetWindow(hwnd, 4)), 'visible': bool(self.u.IsWindowVisible(hwnd)),
                             'minimized': bool(self.u.IsIconic(hwnd)), 'enabled': bool(self.u.IsWindowEnabled(hwnd)),
                             'responsive': not self.u.IsHungAppWindow(hwnd),
                             'on_screen': bool(self.u.MonitorFromWindow(hwnd, 0)) if not self.u.IsIconic(hwnd) else None})
            return True
        self.u.EnumWindows(self.Proc(visit), 0)
        return rows

    def controls(self, hwnd):
        """Texts and buttons of a classic dialog. Child texts of another process need WM_GETTEXT."""
        rows = []

        def visit(h, _):
            cls, buf, done = self.ct.create_unicode_buffer(120), self.ct.create_unicode_buffer(4000), self.ct.c_size_t()
            self.u.GetClassNameW(h, cls, 120)
            ok = self.u.SendMessageTimeoutW(h, 0x000D, 4000, self.ct.cast(buf, self.ct.c_void_p), 2, 300, self.ct.byref(done))   # WM_GETTEXT, SMTO_ABORTIFHUNG
            rows.append({'hwnd': int(h), 'class': cls.value, 'text': buf.value if ok else None, 'id': int(self.u.GetDlgCtrlID(h)) & 0xFFFF,
                         'direct': self.u.GetParent(h) == hwnd, 'visible': bool(self.u.IsWindowVisible(h)), 'enabled': bool(self.u.IsWindowEnabled(h))})
            return True
        self.u.EnumChildWindows(hwnd, self.Proc(visit), 0)
        return rows

    def press(self, dialog, button):
        """Tell the dialog that its button was clicked. No focus change, no mouse or keyboard input."""
        if button['direct']:
            return bool(self.u.PostMessageW(dialog, 0x0111, button['id'], button['hwnd']))        # WM_COMMAND, BN_CLICKED
        return bool(self.u.PostMessageW(button['hwnd'], 0x00F5, 0, 0))                             # BM_CLICK

    def fill(self, hwnd, text):
        done = self.ct.c_size_t()
        return bool(self.u.SendMessageTimeoutW(hwnd, 0x000C, 0, self.ct.c_wchar_p(text), 2, 1000, self.ct.byref(done)))      # WM_SETTEXT

    def close(self, hwnd):
        return bool(self.u.PostMessageW(hwnd, 0x0010, 0, 0))                                       # WM_CLOSE, as the X of the window

    def exists(self, hwnd):
        return bool(self.u.IsWindow(hwnd) and self.u.IsWindowVisible(hwnd))

    def show(self, hwnd):
        # SW_SHOWNOACTIVATE restores a minimized or hidden window without activating it.
        self.u.ShowWindow(hwnd, 4)


_win = None

def _api():
    global _win
    if PROVIDER is not None:
        return PROVIDER
    if os.name != 'nt':
        return None
    if _win is None:
        _win = _Win()
    return _win


# ------------------------------------------------------------------ snapshot
_main = {}       # (pid, created) -> hwnd of the main window, remembered while it is hidden


def _pick_main(rows, key):
    tops = [r for r in rows if not r['owned'] and r['class'] != '#32770' and r['title']]
    known = next((r for r in rows if r['hwnd'] == _main.get(key)), None)
    best = known or next((r for r in tops if r['visible']), None) or \
        next((r for r in tops if 'hwndwrapper' in r['class'].lower()), None)
    if best:
        _main[key] = best['hwnd']
    return best


def _state(main, dialogs):
    if main is None:
        return 'no_window'
    if not main['visible']:
        return 'hidden'
    if main['minimized']:
        return 'minimized'
    if not main['responsive']:
        return 'busy'
    if dialogs or main['enabled'] is False:
        return 'dialog'
    return 'off_screen' if main['on_screen'] is False else 'visible'


def exes():
    """The programs that count as XAE. Visual Studio only when the settings name it: it may be open for other work."""
    import common as c
    return EXES + (('devenv.exe',) if any(p.lower().startswith('visualstudio.dte') for p in c.settings()['xae']['progids']) else ())


def snapshot():
    """Every TcXaeShell process with its main window. [] when none runs, None when not observable."""
    api = _api()
    if api is None:
        return None
    pids = api.pids()
    rows = api.windows(set(pids)) if pids else []
    out = []
    for pid in pids:
        created = api.created(pid)
        mine = [r for r in rows if r['pid'] == pid]
        main = _pick_main(mine, (pid, created))
        dialogs = [r['title'][:120] for r in mine if r['visible'] and r['class'] == '#32770']
        row = {'pid': pid, 'created': created, 'session': api.session(pid), 'state': _state(main, dialogs), 'dialogs': dialogs}
        for k in ('hwnd', 'title', 'visible', 'minimized', 'responsive', 'on_screen'):
            row[k] = main[k] if main else None
        out.append(row)
    return out


def find(pid):
    return next((r for r in snapshot() or [] if r['pid'] == pid), None)


def same_process(pid, created):
    """True/False, or None when it cannot be told."""
    snap = snapshot()
    if snap is None:
        return None
    r = next((x for x in snap if x['pid'] == pid), None)
    if r is None or exit_code(pid, created) is not None:
        return False
    return True if created is None or r['created'] is None else r['created'] == created


_kept = {}               # pid -> (created, handle): Windows keeps the exit code as long as somebody holds a handle


def keep(pid, created):
    api = _api()
    if api is None or not hasattr(api, 'hold') or not pid or (_kept.get(pid) or (None,))[0] == created:
        return
    old = _kept.pop(pid, None)
    if old:
        api.let_go(old[1])
    h = api.hold(pid)
    if h:
        _kept[pid] = (created, h)


def exit_code(pid, created=None):
    """The exit code of an XAE that this service has used, or None while it runs or when it is not known."""
    got = _kept.get(pid)
    if not got or created and got[0] and got[0] != created:
        return None
    return _api().exit_code(got[1])


_reporting = {}          # pid -> when its crash report was first seen


def crashing(pid, sure_s=2):
    """True when XAE has crashed although its process is still listed: it stays until Windows has written the dump, or until
    somebody closes the "has stopped working" window. Calls into it never return."""
    api = _api()
    if api is None or not hasattr(api, 'crash_parents') or pid not in api.crash_parents():
        _reporting.pop(pid, None)
        return False
    return time.monotonic() - _reporting.setdefault(pid, time.monotonic()) >= sure_s


def show(pid, only_if_hidden=False):
    """Show the main window once, without taking focus, and verify the result."""
    r = find(pid)
    if r is None or r['hwnd'] is None:
        return {'shown': False, 'window': r['state'] if r else 'process_exited'}
    if r['state'] == 'hidden' or (r['state'] == 'minimized' and not only_if_hidden):
        _api().show(r['hwnd'])
        time.sleep(0.2 if PROVIDER is None else 0)
        after = find(pid)
        ok = bool(after and after['visible'] and not after['minimized'])
        diag.event('window_restore', pid=pid, before=r['state'], after=after['state'] if after else 'process_exited', verified=ok)
        return {'shown': ok, 'window': after['state'] if after else 'process_exited', 'before': r['state']}
    return {'shown': bool(r['visible'] and not r['minimized']), 'window': r['state'], 'before': r['state']}


# ------------------------------------------------------------------ dialogs
_ONLY_OK = ('ok', '确定', 'close', '关闭')
_CANCEL = ('cancel', '取消')
_RISKY = re.compile(r'(?i)activat|激活|re-?start|重启|重新启动|run mode|config mode|运行模式|配置模式|safety|twinsafe|安全|download|下载|log ?in|登录|online|在线|'
                    r'delete|删除|overwrit|覆盖|replace|替换|licen[sc]e|授权|许可|discard|放弃|reset|复位|boot|引导|force|强制|firmware|固件|password|密码')


def label(text):
    """Button text without the shortcut mark: "&Yes" -> "yes", "确定(&O)" -> "确定"."""
    return re.sub(r'\(&?\w\)', '', text or '').replace('&', '').strip().lower()


_CHANGED = re.compile(r'(?i)outside|externally|在.{0,40}(?:外部|之外)|外部.{0,8}(?:修改|更改|改动|编辑)|außerhalb|extern geändert')
_RELOAD = re.compile(r'(?i)re-?load|重新?加载|重新载入|重载|neu ?laden|erneut laden|neu geladen')
_LOSES = re.compile(r'(?i)\blos(?:e|ing|t)\b|丢失|丢弃|放弃|未保存|unsaved|not saved|verl(?:oren|ier)|verwerf|nicht gespeichert')
RELOAD_YES = ('yes to all', 'reload all', 'yes', 'reload', '全是', '全部是', '全部重新加载', '是', '重新加载', 'ja, alle', 'ja alle', 'alle neu laden', 'ja', 'neu laden')


def reload_question(dialog):
    """XAE asks whether files changed on disk should be loaded again, and says nothing about edits that would be lost."""
    t = ' '.join([dialog['title']] + dialog['text'])
    return bool(_CHANGED.search(t) and _RELOAD.search(t + ' ' + ' '.join(b['text'] for b in dialog['buttons'])) and not _LOSES.search(t) and not _RISKY.search(t))


def reload_button(dialog):
    """The button that loads the files again; "all" is preferred, so that one press answers for every file."""
    if not reload_question(dialog):
        return None
    have = {label(b['text']): b for b in dialog['buttons'] if b['enabled']}
    return next((have[k] for k in RELOAD_YES if k in have), None)


_WIZARD = re.compile(r'(?i)wizard|向导|assistent')
_WIZARD_STEPS = ('next', 'next >', '下一步', '下一步 >', '下一步(n) >', 'back', '< back', 'previous', '上一步', '< 上一步', 'finish', '完成', 'ok', '确定', 'weiter', 'weiter >', 'zurück', '< zurück', 'fertig stellen')


def wizard(dialog):
    """A window that creates a new object of the project step by step. It never touches a controller."""
    t = ' '.join([dialog['title']] + dialog['text'])
    return bool(_WIZARD.search(dialog['title']) and not re.search(r'(?i)safety|twinsafe|安全|licen[sc]e|授权|许可|activat|激活|firmware|固件|password|密码|certificate|证书|sign', t))


def may_press(dialog, button):
    """Why a button may not be pressed by a program; '' when it may."""
    t = label(button['text'])
    if not button['enabled']:
        return '按钮不可用'
    if t in _CANCEL:
        return ''
    if t in _WIZARD_STEPS and wizard(dialog):
        return ''
    if t not in _ONLY_OK:
        return '这个按钮代表一个决定，由用户选择'
    if len(dialog['buttons']) != 1:
        return '有多个选择，由用户决定（可以按“取消”）'
    m = _RISKY.search(' '.join([dialog['title']] + dialog['text']))
    return f'内容涉及“{m[0]}”，由用户处理' if m else ''


def _kind(cls):
    """Class of a control; the Windows Forms names (license window) are "WindowsForms10.BUTTON.app.0.…"."""
    k = cls.lower()
    return k.split('.')[1] if k.startswith('windowsforms') and '.' in k else k


def dialogs(pid):
    """The dialogs of one XAE with their text and buttons. None when windows cannot be observed."""
    api = _api()
    if api is None:
        return None
    main = find(pid)
    rows = [r for r in api.windows({pid}) if r['visible'] and (not main or r['hwnd'] != main['hwnd'])]
    blocked = bool(main and any(r['hwnd'] == main['hwnd'] and not r['enabled'] for r in api.windows({pid})))
    out = []
    for r in rows:
        if r['class'] != '#32770' and not (blocked and r['owned'] and r['enabled'] and r['title']):
            continue
        ctl = [x for x in api.controls(r['hwnd']) if x['visible']]
        buttons = [x for x in ctl if _kind(x['class']) == 'button' and (x['text'] or '').strip()]
        text = [x['text'].strip() for x in ctl if _kind(x['class']) in ('static', 'edit', 'richedit20w', 'richedit50w', 'syslink') and (x['text'] or '').strip()]
        inputs = [x for x in ctl if _kind(x['class']) == 'edit' and x['enabled']]
        d = {'hwnd': r['hwnd'], 'title': r['title'][:200], 'inputs': inputs, 'text': [t[:2000] for t in text[:30]], 'buttons': buttons, 'readable': bool(text or buttons), 'responsive': r['responsive'], 'blocks': blocked or not main}
        for b in buttons:
            b['not_allowed'] = may_press(d, b)
        out.append(d)
    return out


def fill(dialog, texts):
    for x, t in zip(dialog.get('inputs') or [], texts):
        if t is not None:
            _api().fill(x['hwnd'], t)


def close(dialog, wait=5.0):
    api = _api()
    sent = api.close(dialog['hwnd'])
    end = time.monotonic() + (wait if sent else 0)
    while api.exists(dialog['hwnd']) and time.monotonic() < end:
        time.sleep(0.1)
    diag.event('dialog_close', title=dialog['title'][:120], sent=sent)
    return {'sent': sent, 'closed': not api.exists(dialog['hwnd'])}


def press(dialog, button, wait=5.0):
    """Press one button and check that the dialog is gone."""
    api = _api()
    sent = api.press(dialog['hwnd'], button)
    end = time.monotonic() + (wait if sent else 0)
    while api.exists(dialog['hwnd']) and time.monotonic() < end:
        time.sleep(0.1)
    closed = not api.exists(dialog['hwnd'])
    diag.event('dialog_press', title=dialog['title'][:120], button=button['text'], sent=sent, closed=closed)
    return {'sent': sent, 'closed': closed}


# ------------------------------------------------------------------ timeline
_seen, _restored = {}, set()
_mlock = threading.Lock()


def observe(managed=()):
    """Compare with the previous snapshot and record every change.

    managed: PIDs this service works with. If one of them is hidden (which a user cannot do from
    the window itself), it is shown again once per process; a minimized window is left alone.
    """
    with _mlock:
        snap = snapshot()
        if snap is None:
            return None
        now = {(r['pid'], r['created']): r for r in snap}
        for key, old in list(_seen.items()):
            if key not in now:
                diag.event('xae_exited', pid=key[0], last_state=old['state'], title=old['title'])
                _main.pop(key, None)
                del _seen[key]
        for key, r in now.items():
            old = _seen.get(key)
            if old is None:
                diag.event('xae_seen', pid=r['pid'], created=r['created'], session=r['session'], hwnd=r['hwnd'],
                           state=r['state'], title=r['title'])
            elif old['state'] != r['state'] or old['hwnd'] != r['hwnd']:
                diag.event('window_' + r['state'], pid=r['pid'], before=old['state'], hwnd=r['hwnd'], title=r['title'],
                           dialogs=r['dialogs'] or None)
                if r['state'] == 'hidden' and r['pid'] in managed and key not in _restored:
                    _restored.add(key)
                    show(r['pid'], only_if_hidden=True)
                    r = find(r['pid']) or r
            _seen[key] = r
        return snap


def start_monitor(managed, interval=2.0):
    """Background observer (Windows only). managed() returns the PIDs in use."""
    if _api() is None:
        return None

    def run():
        while True:
            try:
                observe(managed())
            except Exception as e:
                diag.event('observer_error', error=type(e).__name__)
            time.sleep(interval)
    t = threading.Thread(target=run, name='xae-observer', daemon=True)
    t.start()
    return t


def reset():
    _seen.clear(); _restored.clear(); _main.clear()
