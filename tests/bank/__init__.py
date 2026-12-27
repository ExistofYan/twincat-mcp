"""The 300 questions of the user's question bank, each one worked through with real tool calls.

Everything here is offline: ST runs in the simulator (evidence MOCK), XAE and ADS are stand-ins. A question whose
acceptance needs XAE, a licence or a device is never counted as covered: it says what is left and why.
"""
import json, re, time, traceback

CASES = {}
LAYERS = {'src': '源码检查', 'sim': '离线仿真', 'data': '数据分析（合成样本）', 'calc': '计算', 'xae': 'XAE 流程（模拟的 XAE）', 'svc': 'MCP 服务', 'doc': '资料和清单'}


def q(id, layer, left='', block='', nxt='', how=''):
    """left: what the offline run cannot prove. block: licence, version or device that is missing."""
    def deco(f):
        if id in CASES:
            raise ValueError('twice: ' + id)
        CASES[id] = dict(id=id, layer=[LAYERS[x] for x in layer.split()], left=left, block=block, next=nxt, how=how, run=f)
        return f
    return deco


HEAD = re.compile(r'(?m)^(FUNCTION_BLOCK|FUNCTION|PROGRAM|INTERFACE|TYPE|METHOD|PROPERTY|ACTION|GVL)\s+(?:(?:PUBLIC|PRIVATE|PROTECTED|INTERNAL|ABSTRACT|FINAL)\s+)*(\w+)')
MEMBER = ('METHOD', 'PROPERTY', 'ACTION')


def objects(code):
    """[(kind, name, declaration, implementation, owner)]. '//--' stands between declaration and code, '//set' before the setter of a property."""
    marks, out, owner = list(HEAD.finditer(code)), [], None
    for i, m in enumerate(marks):
        text = code[m.start():marks[i + 1].start() if i + 1 < len(marks) else len(code)].rstrip() + '\n'
        lead = re.search(r'((?:^(?://[^-=].*|\{attribute.*\})\n)+)\Z', code[(marks[i - 1].start() if i else 0):m.start()], re.M)      # attributes and comments above
        dec, _, body = text.partition('//--\n')
        if i + 1 < len(marks):
            nxt = re.search(r'((?:^(?://[^-=].*|\{attribute.*\})\n)+)\Z', text, re.M)
            if nxt:
                text = text[:nxt.start()]
                dec, _, body = text.partition('//--\n')
        kind = m[1]
        if kind == 'TYPE':
            kind = 'STRUCT' if re.search(r'\bSTRUCT\b', dec) else 'UNION' if re.search(r'\bUNION\b', dec) else 'ENUM' if '(' in dec else 'ALIAS'
        if kind == 'GVL':
            dec = dec.split('\n', 1)[1]
        if kind not in MEMBER:
            owner = m[2]
        out.append((kind, m[2], (lead[1] if lead else '') + dec.strip() + '\n', body.strip() + '\n' if body.strip() else '', owner if kind in MEMBER else None))
    return out


class Q:
    def __init__(self, kit, id):
        self.k, self.id, self.tools, self.proof, self.info, self.n = kit, id, {}, [], [], 0
        self.ws = self.sln = self.plc = None

    # calls are recorded with the parameters that were used
    def _note(self, tool, kw):
        have = self.tools.setdefault(tool, [])
        for a in kw:
            if a not in have:
                have.append(a)

    def call(self, _tool, **kw):
        self._note(_tool, kw)
        return self.k.call(_tool, **kw)

    def err(self, _tool, **kw):
        self._note(_tool, kw)
        return self.k.err(_tool, **kw)

    def raw(self, _tool, **kw):
        self._note(_tool, kw)
        return self.k.raw(_tool, **kw)

    def ok(self, flag, title):
        self.k.ok(flag, f'{self.id} {title}')
        self.proof.append(title)

    def note(self, text):
        self.info.append(text)

    def project(self, source='JointSampleDemo', name=None):
        name = name or f'Q_{self.id}' + (f'_{self.n}' if self.n else '')
        self.n += 1
        self.call('project_checkout', source=source, name=name)
        self.ws, self.sln, self.plc = f'workspace/{name}', f'workspace/{name}/{source}.sln', f'workspace/{name}/{source}/PLC1/PLC1.plcproj'
        return self.plc

    def motion(self, axes=1, drives=(), name=None, **kw):
        """A complete motion project (XAE is simulated); drives: axis numbers that get a CiA402 drive."""
        name = name or f'M_{self.id}'
        a = [{'drive': f'Drive {i}', 'drive_type': 'CANopen-DS402'} if i in drives else {} for i in range(1, axes + 1)]
        r = self.call('motion_project', name=name, **({'axes': a} if a else {}), **({'io': [{'name': f'Drive {i}', 'product': 'EL7211-0010'} for i in drives]} if drives else {}), **kw)
        if r['result'] != 'DONE':
            raise RuntimeError('motion_project ' + str(r)[:800])
        self.ws, self.sln, self.plc = f'workspace/{name}', f'workspace/{name}/{name}.sln', f'workspace/{name}/DemoMachine/PLC1/PLC1.plcproj'
        return r

    def write(self, code, libs=()):
        """Puts ST objects into the working copy and checks that they compile offline."""
        if not self.plc:
            self.project()
        for l in libs:
            if self.raw('plc_library', project=self.plc, action='add', name=l).get('code', 'OBJECT_EXISTS') != 'OBJECT_EXISTS':
                raise RuntimeError('library ' + l)
        ch, todo = [], {}
        for kind, name, dec, body, owner in objects(code):
            if owner:
                get, _, put = body.partition('//set\n')
                todo.setdefault(owner, []).append(dict({'op': 'add_member', 'name': name, 'kind': kind, 'implementation': get, 'declaration': dec}, **({'set_implementation': put} if put else {})))
            else:
                ch.append({'op': 'write', 'kind': kind, 'name': name, 'declaration': dec, 'implementation': body, 'overwrite': True} if kind in ('PROGRAM', 'FUNCTION_BLOCK', 'FUNCTION') else {'op': 'write', 'kind': kind, 'name': name, 'declaration': dec, 'overwrite': True})
        r = self.call('plc_change', project=self.plc, changes=ch, build=False)
        if r.get('result') not in (None, 'OK', 'DONE', 'CHANGED') or r.get('failed') or r.get('errors'):
            raise RuntimeError('write: ' + json.dumps(r, ensure_ascii=False)[:900])
        paths = self.files() if todo else {}
        for owner, rows in todo.items():
            for x in rows:
                x.pop('op')
                self.call('plc_add_member', file=paths[owner], **x)
        return r

    def files(self):
        return {o['name']: o['file'] for o in self.k.call('plc_project_tree', project=self.plc)['objects']}

    def test(self, cases, fb=None, title=None, **kw):
        """cases: [(title, [(set, cycles, expect), …])]. Everything must pass."""
        rows = [{'id': f'{i:02d}', 'title': t, 'steps': [dict({'set': s[0], 'cycles': s[1], 'expect': s[2]}, **(s[3] if len(s) > 3 else {})) for s in steps]} for i, (t, steps) in enumerate(cases, 1)]
        r = self.call('st_test', project=self.plc, cases=rows, **({'fb': fb} if fb else {}), **kw)
        self.last = r
        if r['result'] != 'PASS':
            raise RuntimeError(f'{self.id} st_test {r["result"]}: ' + json.dumps([x for x in r['cases'] if x['result'] != 'PASS'] or r.get('errors'), ensure_ascii=False)[:1500])
        self.ok(True, (title or '仿真') + f'：{len(rows)} 个用例通过（' + '；'.join(t for t, _ in cases) + '）')
        return r

    def tsproj(self, axes=(), io='', links=()):
        """Adds synthetic NC axes and an I/O tree to the configuration of the working copy; returns its path."""
        from lib import fs
        from bank import samples
        if not self.plc:
            self.project()
        rel = self.plc.split('/PLC1/')[0] + '/JointSampleDemo.tsproj'
        p = fs.resolve(rel)[1]
        text = p.read_text(encoding='utf-8-sig')
        nc = ''.join(a if a.startswith('<') else f'<Axis Id="{i}" AxisType="1"><Name>{a}</Name><AxisPara><Velo Maximum="100" Fast="50"/><Dynamic Acceleration="500" Deceleration="500"/>'
                     f'<PosDiffControl Enable="true" Range="5"/></AxisPara><Encoder EncType="4"><Name>Enc</Name><EncPara ScaleFactorNumerator="360" ScaleFactorDenominator="131072"/></Encoder><Drive DrvType="6"><Name>Drive</Name></Drive></Axis>' for i, a in enumerate(axes, 1))
        if nc:
            nc = '<Motion><NC><SafTask Priority="4" CycleTime="20000" AmsPort="501"><Name>NC-Task 1 SAF</Name></SafTask>' + nc + '</NC></Motion>'
        text = re.sub(r'(?s)<Io>.*?</Io>|<Mappings>.*?</Mappings>|<Motion>.*?</Motion>', '', text)
        end = text.rindex('</Project>')
        p.write_text(text[:end] + nc + (f'<Io>{io}</Io>' if io else '') + (samples.mappings(links) if links else '') + text[end:], encoding='utf-8')
        return rel

    def file(self, name, text):
        """A synthetic input file in the working copy (evidence MOCK)."""
        from lib import fs
        if not self.ws:
            self.project()
        p = fs.AREAS['workspace'] / self.ws.split('/', 1)[1] / 'data' / name
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode('utf-8'))
        return f'{self.ws}/data/{name}'

    def csv(self, name, heads, rows):
        return self.file(name, ','.join(heads) + '\n' + '\n'.join(','.join(repr(v) if isinstance(v, float) else str(v) for v in r) for r in rows) + '\n')


def run(kit, only=None):
    """[{id, status, …}] of every question that was asked for."""
    from . import cases_a, cases_c, cases_e, cases_g, cases_h, cases_i, cases_j, cases_k, cases_l, cases_m, cases_n, cases_o, cases_p, cases_q, cases_r, cases_s, cases_t, cases_u        # noqa: F401
    out = []
    for id in sorted(CASES):
        if only and not any(id.startswith(x) for x in only):
            continue
        case, x, t = CASES[id], Q(kit, id), time.perf_counter()
        kit.fresh(3)
        try:
            case['run'](x)
            status = '受阻' if case['block'] and not x.proof else '部分覆盖' if case['left'] or case['block'] else '已覆盖'
            problem = ''
        except Exception as e:
            status, problem = '失败', f'{type(e).__name__}: {e}'
            if only:
                traceback.print_exc()
        print(f'  {id} {status}' + (' ' + problem[:600] if problem else ''))
        out.append({k: v for k, v in dict(case, status=status, problem=problem, tools=x.tools, proof=x.proof, info=x.info, seconds=round(time.perf_counter() - t, 2)).items() if k != 'run'})
    return out
