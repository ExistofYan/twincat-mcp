"""Stand-in for the Windows desktop in the selftest: windows of the XAEs listed in the fake ROT file."""
import json


class Desktop:
    def __init__(self, path):
        self.path, self.shown = path, []

    def rows(self):
        try:
            return json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return []

    def save(self, rows):
        self.path.write_text(json.dumps(rows), encoding='utf-8')

    def change(self, pid, **kw):
        rows = self.rows()
        for r in rows:
            if r['pid'] == pid:
                r.update(kw)
        self.save(rows)

    def add(self, pid, solution='', **kw):
        self.save(self.rows() + [dict({'pid': pid, 'created': pid * 10, 'solution': solution, 'readable': True, 'unsaved': 0, 'state': 'visible'}, **kw)])

    # ---- what winobs asks for
    def pids(self):
        return [r['pid'] for r in self.rows()]

    def crash_parents(self):
        return {r['pid'] for r in self.rows() if r.get('reporting')}

    codes = {}                              # exit codes of XAEs that have gone; without one it is not known

    def hold(self, pid):
        return pid if pid in self.pids() else None

    def let_go(self, h):
        pass

    def exit_code(self, h):
        return None if h in self.pids() else self.codes.get(h)

    def created(self, pid):
        return next((r['created'] for r in self.rows() if r['pid'] == pid), None)

    def session(self, pid):
        return 1

    def windows(self, pids):
        out = []
        for r in self.rows():
            if r['pid'] not in pids:
                continue
            title = (r['solution'].replace('\\\\', '/').rsplit('/', 1)[-1].rsplit('.', 1)[0] or 'Start') + ' - TcXaeShell'
            out.append({'pid': r['pid'], 'hwnd': r['pid'] + 100000, 'title': r.get('title', title), 'class': 'HwndWrapper[x]', 'owned': False,
                        'visible': r['state'] != 'hidden', 'minimized': r['state'] == 'minimized', 'enabled': r['state'] != 'dialog' or (r.get('dialog') or {}).get('modal') is False,
                        'responsive': r['state'] != 'busy', 'on_screen': r['state'] != 'off_screen'})
            if r['state'] == 'dialog':
                out.append({'pid': r['pid'], 'hwnd': r['pid'] + 200000, 'title': (r.get('dialog') or {}).get('title', 'TwinCAT XAE'), 'class': '#32770', 'owned': True, 'visible': True,
                            'minimized': False, 'enabled': True, 'responsive': True, 'on_screen': True})
        return out

    # ---- dialogs: a row may have dialog={'title','text':[],'buttons':[],'sticky'}; without it the dialog has no readable content
    def controls(self, hwnd):
        d = next((r.get('dialog') for r in self.rows() if r['pid'] == hwnd - 200000), None) or {}
        rows = [{'hwnd': 1, 'class': 'Static', 'text': t, 'id': 65535, 'direct': True, 'visible': True, 'enabled': True} for t in d.get('text', [])]
        rows += [{'hwnd': 500 + i, 'class': 'Edit', 'text': t, 'id': 100 + i, 'direct': True, 'visible': True, 'enabled': True} for i, t in enumerate(d.get('inputs', []))]
        return rows + [{'hwnd': 10 + i, 'class': 'Button', 'text': t, 'id': i + 1, 'direct': True, 'visible': True, 'enabled': True} for i, t in enumerate(d.get('buttons', []))]

    def press(self, dialog, button):
        row = next(r for r in self.rows() if r['pid'] == dialog - 200000)
        if row['dialog'].get('pages'):                              # a wizard: Next shows the next page in the same window
            d = dict(row['dialog'])
            d.update(d.pop('pages'))
            self.change(row['pid'], dialog=d, pressed=button['text'])
            return True
        if not row['dialog'].get('sticky'):
            self.change(row['pid'], state='visible', dialog=None, pressed=button['text'])
        return True

    def fill(self, hwnd, text):
        for r in self.rows():
            if (r.get('dialog') or {}).get('inputs'):
                d = r['dialog']
                d['inputs'][hwnd - 500] = text
                self.change(r['pid'], dialog=d, filled=d['inputs'])
        return True

    def close(self, hwnd):
        if hwnd < 200000:                                          # an XAE, by its process id
            return self.save([r for r in self.rows() if r['pid'] != hwnd])
        row = next(r for r in self.rows() if r['pid'] == hwnd - 200000)
        self.change(row['pid'], state='visible', dialog=None, pressed='×')
        return True

    def exists(self, hwnd):
        return any(r['pid'] == hwnd - 200000 and r['state'] == 'dialog' for r in self.rows())

    def show(self, hwnd):
        self.shown.append(hwnd - 100000)
        self.change(hwnd - 100000, state='visible')
