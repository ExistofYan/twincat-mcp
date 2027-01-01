"""A pretend TwinCAT PC for the run commands: what XAE is told to do changes what ADS reads back, with the delays and the
failures of a real start. Selftest only; it proves the decisions of this service, not how TwinCAT behaves."""
import time
import common as c
from fake_ads import FakeBackend
from lib.ads import AdsError
from tools import automation, bringup, monitor

RUN, STOP, CONFIG = 5, 6, 15
FAST = {'poll': 0.01, 'restart_grace': 0.15, 'stuck': 0.1, 'system': 0.6, 'autostart': 0.25, 'plc': 0.25, 'steady': 0.05, 'count': 0.08}
CYCLE_S = 0.01           # as in FakeBackend: CycleTime 100000 x 100 ns


class Machine(FakeBackend):
    def __init__(self, running=True, ports=(851,)):
        super().__init__()
        self.start = {p: RUN for p in ports}         # state of a PLC after the system start: RUN, STOP, or None (nothing stored)
        self.loaded = {p: True for p in ports}
        self.at = {p: time.time() - 3600 for p in ports}
        self.states = {10000: RUN if running else CONFIG, **({p: RUN for p in ports} if running else {})}
        self.down_s, self.late_s = 0.04, 0.0         # how long the restart takes; how long the PLC needs after it
        self.deaf_s = 0.0                            # how long the old Run is still shown after the command
        self.blocked = None                          # text of the message that keeps the system in Config
        self.crash = self.frozen = self.ignore = False
        self.timeline, self.ops, self.text = [], [], ''
        self.boot_warning = self.login_error = self.activate_error = None
        self.plcs = None

    # ---- time
    def _tick(self):
        now = time.time()
        while self.timeline and self.timeline[0][0] <= now:
            self.timeline.pop(0)[1]()

    def _later(self, s, f):
        self.timeline.append((time.time() + s, f))
        self.timeline.sort(key=lambda x: x[0])

    def restart(self):
        if self.ignore:
            return
        def down():
            self.states = {10000: 16}
        def up():
            if self.blocked is not None:
                self.text = self.blocked
                self.states = {10000: CONFIG}
                return
            self.states = {10000: RUN}
            for p, s in self.start.items():
                if s:
                    self.states[p] = STOP
                    if s == RUN:
                        self._later(self.late_s, lambda p=p: self.run(p))
        self.timeline = []
        self._later(self.deaf_s, down)
        self._later(self.deaf_s + self.down_s, up)
        self._tick()

    def run(self, port):
        if port in self.states:
            self.states[port], self.at[port] = RUN, time.time()
            if self.crash:
                self.text = "PLC1: Exception: division by zero in FB_Calc"
                self._later(0.02, lambda: self.states.update({port: STOP}))

    # ---- ADS
    def read_state(self, port, netid=None):
        self._tick()
        return super().read_state(port, netid)

    def cycles(self, port):
        self._tick()
        if self.states[port] != RUN or self.frozen:
            return 7
        return int((time.time() - self.at[port]) / CYCLE_S)

    def write_control(self, port, ads_state, dev=0, netid=None):
        self._tick()
        self.calls.append(('control', port, ads_state))
        if port == 10000:
            if ads_state == 2:
                self.restart()
            else:
                self.timeline, self.states = [], {10000: CONFIG}
            return
        self._alive(port)
        if ads_state == RUN:
            self.run(port)
        else:
            self.states[port] = STOP

    # ---- XAE
    def xae(self, real):
        def call(op, args=None, timeout=60):
            r = real(op, args, timeout)
            a = args or {}
            if op == 'status' and self.plcs is not None and r.get('solution_open'):
                r['plcs'] = [{'name': n, 'path': 'TIPC^' + n, 'project_path': f'TIPC^{n}^{n} Project'} for n in self.plcs]
            if op == 'errors':
                r['system_messages'] = self.text
            if op in ('activate', 'login', 'logout', 'plc_command'):
                self.ops.append((op, a.get('command') or a.get('project_path', '').split('^')[-1].replace(' Project', '') or a.get('boot')))
            if op == 'activate':
                if self.activate_error:
                    raise self.activate_error
                if a['boot'] and self.boot_warning:
                    r['warnings'] = [self.boot_warning]
                elif a['boot']:
                    self.start = {p: (self.start[p] or RUN) if a['autostart'] else STOP for p in self.start}
                self.restart()
            if op == 'login':
                if self.login_error:
                    raise self.login_error
                port = self.port_of(a['project_path'])
                self._tick()
                self.states[port] = STOP
                if a['start']:
                    self.run(port)
            if op == 'plc_command':
                port = self.port_of(a['project_path'])
                k = a['command']
                if k == 'start':
                    self.run(port)
                elif k == 'reset_origin':
                    self.states.pop(port, None)
                elif k != 'boot_project':
                    self.states[port] = STOP
                else:
                    self.start[port] = RUN
            return r
        return call

    def port_of(self, path):
        names = self.plcs or ['PLC1']
        return 851 + names.index(path.split('^')[1])


class On:
    """with On(running=False) as m: the service sees this machine."""
    def __init__(self, **kw):
        self.m = Machine(**kw)

    def __enter__(self):
        self.old = monitor.BACKEND, dict(bringup.T)
        monitor.BACKEND = self.m
        monitor.reset()
        bringup.T.update(FAST)
        automation.BRIDGE.call = self.m.xae(type(automation.BRIDGE).call.__get__(automation.BRIDGE))
        return self.m

    def __exit__(self, *a):
        del automation.BRIDGE.call
        monitor.BACKEND = self.old[0]
        bringup.T.update(self.old[1])
        monitor.reset()
