"""Selftest part 9: what version 3.7 added - the complete motion project in one call, with every check of the step-by-step way.
XAE is simulated and the axis is the simplified model: nothing here was compiled by TwinCAT."""
import re, time
from lib import fs
from check_v3 import Kit

AXES = [{}, {'drive': 'Drive 2', 'drive_type': 'CANopen-DS402'}]
IO = [{'name': 'Drive 2', 'product': 'EL7211-0010'}]
IDS = re.compile(r'\{?[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\}?')


def contents(name):
    """{file: text} of a working copy; ids are new in every project and do not count."""
    d = fs.AREAS['workspace'] / name
    out = {}
    for f in d.rglob('*'):
        if f.suffix.lower() in ('.tcpou', '.tcgvl', '.tcdut', '.tcvis', '.tctto', '.plcproj', '.tcscopex', '.json') and not f.name.startswith('.') and '_history' not in f.parts:
            text = IDS.sub('#', f.read_text(encoding='utf-8-sig'))
            out[str(f.relative_to(d)).replace(name, '*')] = re.sub(r'\b\d{15,}\b', '#', text).replace(name, '*')
    return out


def by_hand(k, name):
    """The same project with one call per step, as in 3.6."""
    sln = k.call('tc_new_project', name=name)['solution_rel']
    k.call('plc_task_file', project=sln, cycle_ms=2)
    k.call('motion_template', project=sln, axes=2)
    k.call('xae_open', solution=sln)
    k.call('tc_task_set', task='PlcTask', cycle_ms=2)
    k.call('xae_build')
    k.call('io_add', kind='ethercat_master', name='EtherCAT Master')
    k.call('io_add', kind='box', name='Drive 2', parent='TIID^EtherCAT Master', product='EL7211-0010')
    for i in (1, 2):
        k.call('nc_add_axis', name=f'Axis {i}')
        k.call('nc_axis_link', axis=f'Axis {i}', plc_variable=f'GVL_Axis.stAxis{i}', **({'drive': 'TIID^EtherCAT Master^Drive 2', 'drive_type': 'CANopen-DS402'} if i == 2 else {}))
    k.call('xae_visu_create', kind='target_visu')
    k.call('xae_build', clean=True)
    return k.call('xae_mapping')


def links(m):
    return sorted(str(sorted(x.items())).replace("v37a", "*").replace("v37b", "*") for x in m['links'])


def run(t, s):
    k = Kit(t, s)
    k.fresh(3)
    t.ANSWER['yes'] = True
    k.t.section('v3.7 电机控制工程一次做完')
    hand = by_hand(k, 'v37a')
    k.fresh(3)
    r = k.call('motion_project', name='v37b', axes=AXES, io=IO)
    names = [x['step'] for x in r['steps']]
    k.ok(r['result'] == 'DONE' and all(x['ok'] for x in r['steps']) and r['evidence'] == 'MOCK', f'{len(names)} steps in one call, marked as simulated')
    done = {x['step']: x.get('detail') for x in r['steps']}
    k.ok(done['离线仿真测试']['cases_passed'] == 10 and done['检查代码、MC 引脚和画面']['mc_instructions'] >= 40 and k.n('builds') == 2, 'no check was left out: pins, pages, 10 cases, two compilations')
    now = k.call('xae_mapping')
    k.ok(links(now) == links(hand) and now['total'] == 7, 'same links as step by step')
    a, b = contents('v37a'), contents('v37b')
    k.ok(set(a) == set(b) and len(a) > 40, f'same {len(a)} files as step by step')
    diff = [n for n in a if n in b and a[n] != b[n]]
    k.ok(not diff, 'same contents as step by step ' + str(diff[:5]))
    k.ok(k.call('plc_task_file', project=r['project'])['tasks'][0]['cycle_ms'] == 2 and k.call('scope_read', file='workspace/v37b/Scope/Scope_Axis1.tcscopex')['charts'], 'task 2 ms, Scope file readable')

    k.t.section('v3.7 再次调用和出错')
    before = contents('v37b')
    r = k.call('motion_project', project='workspace/v37b/v37b.sln', axes=AXES, io=IO)
    k.ok(r['result'] == 'DONE' and links(k.call('xae_mapping')) == links(now) and contents('v37b') == before, 'again: nothing twice, nothing overwritten')
    k.ok(k.err('motion_project', name='v37b')['code'] == 'OBJECT_EXISTS', 'a project of that name is not touched')
    for args, title in ((dict(), 'neither name nor project'), (dict(name='v37x', axes=[{'drive': 'Nope'}]), 'a drive that is not in the list'),
                        (dict(name='v37x', axes=[{'drive': 'D'}, {'drive': 'D'}], io=[{'name': 'D', 'product': 'EL7211-0010'}]), 'two axes on one drive channel'),
                        (dict(name='v37x', axes=[{'name': 'A'}, {'name': 'a'}]), 'axis name twice'), (dict(name='v37x', parts=['servo'], axes=[{}]), 'axes without nc')):
        k.ok(k.err('motion_project', **args)['code'] == 'INVALID_ARGS' and not (fs.AREAS['workspace'] / 'v37x').exists(), 'refused before anything is created: ' + title)
    main = 'workspace/v37b/DemoMachine/PLC1/POUs/Motion/NC/PRG_Nc.TcPOU'
    good = k.call('plc_read', file=main)['implementation']
    k.call('plc_update_code', file=main, implementation=good + '\nnUnknown := 1;\n')
    n = k.n('builds')
    e = k.err('motion_project', project='workspace/v37b/v37b.sln', axes=AXES, io=IO)
    k.ok(e['code'] == 'CHECK_FAILED' and e['failed_step'] == '检查代码、MC 引脚和画面' and 'nUnknown' in str(e['problems']) and k.n('builds') == n and e['steps'][-1]['ok'] is False, 'an error in the code stops it before the compiler')
    k.call('plc_update_code', file=main, implementation='')
    e = k.err('motion_project', project='workspace/v37b/v37b.sln', axes=AXES, io=IO)
    k.ok(e['code'] == 'TEST_FAILED' and e['cases'] and k.n('builds') == n, 'a failed test stops it')
    k.call('plc_update_code', file=main, implementation=good)
    k.ok(k.call('motion_project', project='workspace/v37b/v37b.sln', axes=AXES, io=IO)['result'] == 'DONE', 'corrected: runs to the end')
    e = k.err('motion_project', project='workspace/v37b/v37b.sln', axes=[{'settings': [{'node': '', 'values': {'NoSuch/Value': 1}}]}, AXES[1]], io=IO)
    k.ok(e['failed_step'] == '写轴参数并读回', 'a parameter that does not exist is reported')
    r = k.call('motion_project', name='v37s', parts=['servo', 'test'])
    k.ok(r['result'] == 'DONE' and '新建 NC 轴并绑定' not in [x['step'] for x in r['steps']], 'CiA402 only')
    h = k.call('job', action='submit', tool='motion_project', args={'name': 'v37j', 'parts': ['nc']}, request_key='v37-motion-1')['handle']
    for _ in range(3):
        j = k.call('job', action='wait', handle=h, wait_s=20)
        if j['state'] not in ('queued', 'running'):
            break
    k.ok(j['state'] == 'done', 'as a job')
