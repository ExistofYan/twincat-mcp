"""Times the everyday tools on a generated project (FIXTURE). Nothing is estimated and no XAE takes part.

    main.py bench_tools [objects]        default 300 objects; writes output/bench_tools.json
"""
import json, os, statistics, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(os.environ.get('TCMCP_ROOT') or Path(__file__).resolve().parents[1])
REPEAT = 5


def build(folder, n):
    """A project of n function blocks, three variable lists, two types, one task and a demo configuration."""
    from lib import tcobj
    d = Path(folder)
    (d / 'POUs').mkdir(parents=True)
    names, obj = [], lambda tag, name, dec, impl=None: (
        '<?xml version="1.0" encoding="utf-8"?>\n<TcPlcObject Version="1.1.0.1" ProductVersion="3.1.4024.12">\n'
        f'  <{tag} Name="{name}" Id="{tcobj.guid()}"{" SpecialFunc=" + chr(34) + "None" + chr(34) if tag == "POU" else ""}>\n    <Declaration>{tcobj.cdata(dec)}</Declaration>\n'
        + (f'    <Implementation>\n      <ST>{tcobj.cdata(impl)}</ST>\n    </Implementation>\n' if impl is not None else '') + f'  </{tag}>\n</TcPlcObject>\n')

    def put(name, ext, text):
        (d / 'POUs' / (name + ext)).write_text(text, encoding='utf-8-sig')
        names.append(f'POUs\\{name}{ext}')
    put('E_Step', '.TcDUT', obj('DUT', 'E_Step', "{attribute 'qualified_only'}\nTYPE E_Step :\n(\n    Idle := 0, Run := 1, Done := 2, Fault := 9\n) INT;\nEND_TYPE"))
    put('ST_Part', '.TcDUT', obj('DUT', 'ST_Part', 'TYPE ST_Part :\nSTRUCT\n    nId : UDINT;\n    fValue : LREAL;\n    bOk : BOOL;\nEND_STRUCT\nEND_TYPE'))
    for g in range(3):
        put(f'GVL_{g}', '.TcGVL', obj('GVL', f'GVL_{g}', "{attribute 'qualified_only'}\nVAR_GLOBAL\n" + ''.join(f'    nValue{k} : DINT;   // value {k}\n    bFlag{k} : BOOL;\n' for k in range(200)) + 'END_VAR'))
    for i in range(n):
        dec = f'FUNCTION_BLOCK FB_Unit{i}\nVAR_INPUT\n    bExecute : BOOL;\n    nSet : DINT := {i};\n    fLimit : LREAL := 10.0;\nEND_VAR\nVAR_OUTPUT\n    bDone : BOOL;\n    nOut : DINT;\nEND_VAR\nVAR\n    eStep : E_Step;\n    tonWait : TON;\n    aPart : ARRAY[0..9] OF ST_Part;\n    i : INT;\n    fSum : LREAL;\n' + ''.join(f'    nWork{k} : DINT;\n' for k in range(12)) + (f'    fbSub : FB_Unit{i - 1};\n' if i % 3 else '') + 'END_VAR'
        body = '// unit logic\ntonWait(IN := bExecute, PT := T#100MS);\nCASE eStep OF\n    E_Step.Idle:\n        IF bExecute THEN\n            eStep := E_Step.Run;\n        END_IF\n    E_Step.Run:\n        fSum := 0;\n        FOR i := 0 TO 9 DO\n            aPart[i].fValue := aPart[i].fValue + 0.5;\n            aPart[i].bOk := aPart[i].fValue < fLimit;\n            fSum := fSum + aPart[i].fValue;\n        END_FOR\n        IF tonWait.Q THEN\n            eStep := E_Step.Done;\n        END_IF\n    E_Step.Done:\n        bDone := TRUE;\nELSE\n    eStep := E_Step.Idle;\nEND_CASE\n'
        body += ''.join(f'nWork{k} := nWork{k} + GVL_{k % 3}.nValue{(i * 7 + k) % 200};\nIF nWork{k} > 1000 THEN\n    nWork{k} := 0;\n    GVL_{k % 3}.bFlag{(i + k) % 200} := NOT GVL_{k % 3}.bFlag{(i + k) % 200};\nEND_IF\n' for k in range(12))
        put(f'FB_Unit{i}', '.TcPOU', obj('POU', f'FB_Unit{i}', dec, body + (f'fbSub(bExecute := bExecute, nSet := nSet);\n' if i % 3 else '') + 'nOut := nWork0 + nSet;\n'))
    top = list(range(2, n, 3))
    put('MAIN', '.TcPOU', obj('POU', 'MAIN', 'PROGRAM MAIN\nVAR\n' + ''.join(f'    fb{i} : FB_Unit{i};\n' for i in top) + 'END_VAR', ''.join(f'fb{i}(bExecute := TRUE);\n' for i in top)))
    (d / 'Bench.plcproj').write_text('<?xml version="1.0" encoding="utf-8"?>\n<Project DefaultTargets="Build" xmlns="http://schemas.microsoft.com/developer/msbuild/2003">\n  <PropertyGroup>\n    <Name>Bench</Name>\n    <ProjectGuid>{11111111-2222-3333-4444-555555555555}</ProjectGuid>\n  </PropertyGroup>\n  <ItemGroup>\n'
                                     + ''.join(f'    <Compile Include="{x}">\n      <SubType>Code</SubType>\n    </Compile>\n' for x in names)
                                     + '  </ItemGroup>\n  <ItemGroup>\n    <PlaceholderReference Include="Tc2_Standard">\n      <DefaultResolution>Tc2_Standard, * (Beckhoff Automation GmbH)</DefaultResolution>\n      <Namespace>Tc2_Standard</Namespace>\n    </PlaceholderReference>\n  </ItemGroup>\n</Project>\n', encoding='utf-8-sig')


    (d / 'Bench.tsproj').write_text('<?xml version="1.0"?>\n<TcSmProject TcSmVersion="1.0" TcVersion="3.1.4024.12">\n  <Project ProjectGUID="{22222222-2222-3333-4444-555555555555}" TargetNetId="">\n    <System><Tasks><Task Id="3" Priority="20" CycleTime="100000" AmsPort="350"><Name>PlcTask</Name></Task></Tasks></System>\n    <Plc><Project GUID="{11111111-2222-3333-4444-555555555555}" Name="Bench" PrjFilePath="Bench.plcproj" AmsPort="851"/></Plc>\n  </Project>\n</TcSmProject>\n', encoding='utf-8')
    (d / 'Bench.sln').write_text('Microsoft Visual Studio Solution File, Format Version 12.00\nProject("{B1E792BE-AA5F-4E3C-8C82-674BF9C0715B}") = "Bench", "Bench.tsproj", "{22222222-2222-3333-4444-555555555555}"\nEndProject\nGlobal\nEndGlobal\n', encoding='utf-8')


def child(n):
    sys.path.insert(0, str(ROOT / 'server'))
    t0 = time.perf_counter()
    import common as c, main                                            # noqa: F401 - registers the tools
    from lib import fs
    from transport.http_mcp import dispatch
    boot = time.perf_counter() - t0
    tmp = Path(tempfile.mkdtemp(prefix='tcmcp-bt-'))
    fs.AREAS.update(projects=tmp / 'projects', workspace=tmp / 'workspace')
    c.OUTPUT, c.AUDIT_PATH, c.QUIET, c.LEVEL, c.SHARE = tmp / 'out', tmp / 'audit.log', True, 3, True
    (tmp / 'projects').mkdir(); (tmp / 'workspace').mkdir(); (tmp / 'out').mkdir()
    build(tmp / 'projects' / 'Bench', n)
    P = 'Bench/Bench.plcproj'

    def call(tool, **a):
        t = time.perf_counter()
        r = dispatch({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': tool, 'arguments': a}})
        dt = time.perf_counter() - t
        body = json.loads(r['result']['content'][0]['text'])
        if r['result']['isError']:
            raise RuntimeError(f'{tool}: {body}')
        return dt, body
    rows = {'服务启动（导入全部模块）': boot}
    t = time.perf_counter()
    raw = json.dumps(dispatch({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}), ensure_ascii=True)
    rows['tools/list'] = time.perf_counter() - t
    test = {'target': 'FB_Unit5', 'cycle_ms': 10, 'cases': [{'name': 'run', 'steps': [{'set': {'bExecute': True}, 'cycles': 200, 'expect': {'bDone': True}}]}]}
    plan = [('plc_project_tree', {'project': P}), ('plc_overview', {'project': P}), ('plc_search', {'project': P, 'text': 'nValue17'}),
            ('plc_xref', {'project': P, 'name': 'GVL_1.nValue50'}), ('plc_callgraph', {'project': P}), ('plc_check', {'file': P}),
            ('plc_read', {'file': 'Bench/POUs/FB_Unit7.TcPOU'}), ('twincat_search', {'query': '变量'}), ('plc_library_search', {'name': 'MC_GearIn'})]
    for tool, a in plan:
        rows[tool + ' 首次'] = call(tool, **a)[0]
        rows[tool + ' 再次'] = statistics.median(call(tool, **a)[0] for _ in range(3))
    dt, co = call('project_checkout', source='Bench')
    rows['project_checkout'] = dt
    ws = next(p for p in (tmp / 'workspace').rglob('Bench.plcproj')).relative_to(tmp).as_posix()
    pou = ws.rsplit('/', 1)[0] + '/POUs/FB_Unit7.TcPOU'
    rows['plc_edit 改一行'] = statistics.median(call('plc_edit', file=pou, edits=[{'op': 'insert', 'anchor': '// unit logic', 'text': f'// note {k}'}])[0] for k in range(3))
    rows['改一行后 plc_check 整个工程'] = call('plc_check', file=ws)[0]
    call('plc_edit', file=pou, edits=[{'op': 'insert', 'anchor': '// unit logic', 'text': '// again'}])
    rows['改一行后再 plc_check'] = call('plc_check', file=ws)[0]
    from lib import stsim
    folder = (tmp / ws).parent
    t = time.perf_counter(); m = stsim.Project.from_folder(folder); rows['离线检查：读入工程'] = time.perf_counter() - t
    t = time.perf_counter(); errs = m.compile(); rows['离线检查：全部对象'] = time.perf_counter() - t
    t = time.perf_counter(); s = stsim.Sim(m); rows['离线仿真：准备'] = time.perf_counter() - t
    t = time.perf_counter()
    s.scan(['MAIN'], 10)
    rows['离线仿真：第一个周期'] = time.perf_counter() - t
    t = time.perf_counter()
    for _ in range(20):
        s.scan(['MAIN'], 10)
    rows['离线仿真：之后每周期（整个工程）'] = (time.perf_counter() - t) / 20
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)
    print('RESULT', json.dumps({'rows': rows, 'errors': len(errs), 'tools_bytes': len(raw), 'version': c.VERSION}, ensure_ascii=False))


def main(n=300):
    runs = []
    for _ in range(REPEAT if n <= 300 else 2):
        p = subprocess.run([sys.executable, '-B', '-X', 'utf8', __file__, '--child', str(n)], capture_output=True, text=True, encoding='utf-8')
        line = next((x for x in p.stdout.splitlines() if x.startswith('RESULT ')), None)
        if not line:
            raise SystemExit(p.stderr[-2000:] or p.stdout[-2000:])
        runs.append(json.loads(line[7:]))
    med = {k: round(statistics.median(r['rows'][k] for r in runs) * 1000, 2) for k in runs[0]['rows']}
    out = {'version': runs[0]['version'], 'objects': n, 'python': sys.version.split()[0], 'unit': 'ms', 'repeat': len(runs), 'tools_list_bytes': runs[0]['tools_bytes'], 'check_errors': runs[0]['errors'], 'median': med}
    text = json.dumps(out, ensure_ascii=False, indent=1)
    print(text)
    target = Path(__file__).resolve().parents[1] / 'output' / 'bench_tools.json'
    target.parent.mkdir(exist_ok=True)
    target.write_text(text, encoding='utf-8')
    return out


if __name__ == '__main__':
    if '--child' in sys.argv:
        child(int(sys.argv[-1]))
    else:
        main(int(sys.argv[1]) if len(sys.argv) > 1 else 300)
