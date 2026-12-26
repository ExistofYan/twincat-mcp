"""Selftest part 4: what version 3.2 added - errors and dialogs, partial edits, variable links as a file, undo of tree changes,
insert position, target platform. XAE and the desktop are simulated; nothing here was opened in a real XAE."""
import json
from pathlib import Path
import common as c
from lib import fs, links, tcobj, winobs
from tools import automation, edit, system
from tools.automation import BRIDGE
from check_v3 import Kit

IN, OUT = 'TIPC^PLC1^PLC1 Instance^PlcTask Inputs', 'TIPC^PLC1^PLC1 Instance^PlcTask Outputs'
T1, T2 = 'TIID^Dev^Term 1 (EL1008)', 'TIID^Dev^Term 2 (EL2008)'
TREE = {IN.rsplit('^', 1)[0]: ['PlcTask Inputs', 'PlcTask Outputs'], IN: ['MAIN.bStart', 'MAIN.bStop', 'MAIN.stIn.bDoor'], OUT: ['MAIN.bLamp'],
        'TIID': ['Dev'], 'TIID^Dev': ['Term 1 (EL1008)', 'Term 2 (EL2008)'], T1: ['Channel 1', 'Channel 2', 'Channel 3'], T2: ['Channel 1'],
        **{f'{T1}^Channel {i}': ['Input'] for i in (1, 2, 3)}, T2 + '^Channel 1': ['Output']}


def setup(**kw):
    BRIDGE.call('fake_setup', kw)


def log():
    return BRIDGE.call('fake_log')['log']


# ------------------------------------------------------------------ A. errors and dialogs
def errors_and_dialogs(k):
    k.t.section('v3.2 错误与对话框（模拟）')
    k.fresh(2)
    k.call('project_checkout', source='DemoMachine', name='Err')
    k.call('xae_open', solution='workspace/Err/DemoMachine.sln')
    st = k.call('xae_status')
    k.ok(st['silent_mode']['policy'] == 'own' and st['target_platform'] == 'TwinCAT RT (x64)', 'status shows the silent mode policy and the target platform')
    setup(extra=[{'level': 'warning', 'text': f'C0195: warning {i}', 'file': 'A.TcPOU', 'line': i, 'project': 'P'} for i in range(300)]
          + [{'level': 'error', 'text': "C0046: Identifier 'nOld' not defined", 'file': 'Main.TcPOU', 'line': 3, 'project': 'P'}])
    r = k.call('xae_errors', max_items=5)
    k.ok(r['items'][0]['level'] == 'error' and r['truncated'] and r['counts'] == {'error': 1, 'warning': 301, 'message': 0}, '300 warnings do not hide the only error')
    r = k.call('xae_errors', level='warning', text='warning 29')
    k.ok(r['matched'] == 11 and not r['truncated'] and r['system_messages'], 'filter by level and text, system messages included')
    k.ok(k.err('xae_errors', level='fatal')['_isError'], 'unknown level refused')

    pid = k.desk.rows()[0]['pid']
    show = lambda **d: k.desk.change(pid, state='dialog', dialog=d)
    k.ok(k.call('xae_dialog')['dialogs'] == [], 'no dialog: empty list')
    show(title='TcXaeShell', text=['The file was saved in another format.'], buttons=['&OK'])
    d = k.call('xae_dialog')['dialogs'][0]
    k.ok(d['title'] == 'TcXaeShell' and 'another format' in d['text'][0] and d['buttons'] == [{'text': '&OK', 'press_allowed': True}], 'title, text and buttons are read')
    k.fault('busy')
    e = k.err('xae_build', clean=True)
    k.ok(e['code'] == 'XAE_BUSY' and e['dialogs'][0]['buttons'] == ['&OK'], 'an error caused by a dialog says which one')
    shown = len(k.desk.shown)
    r = k.call('xae_dialog', action='press', button='OK')
    k.ok(r['closed'] and k.desk.rows()[0]['pressed'] == '&OK' and len(k.desk.shown) == shown, 'the only OK is pressed, the dialog is gone, no window is brought to front')

    refused = [('Save changes?', ['&Yes', '&No', 'Cancel'], 'Yes'), ('是否保存对文件的更改？', ['是(&Y)', '否(&N)'], '是'),
               ('Restart TwinCAT System in Run Mode', ['OK', 'Cancel'], 'OK'), ('Restart TwinCAT System in Run Mode', ['OK'], 'OK'), ('缺少授权', ['确定'], '确定'),
               ('将激活新配置', ['确定(&O)'], '确定'), ('Safety project changed', ['OK'], 'OK'), ('Retry the operation', ['Retry'], 'Retry')]
    n = 0
    for text, buttons, b in refused:
        show(title='TwinCAT', text=[text], buttons=buttons)
        n += k.err('xae_dialog', action='press', button=b)['code'] == 'NOT_ALLOWED' and k.desk.rows()[0]['state'] == 'dialog'
    k.ok(n == len(refused), f'{n} dialogs that need a decision stay open: save, activate, restart, licence, safety')
    show(title='TwinCAT', text=['Restart TwinCAT System in Run Mode'], buttons=['OK', '取消(&C)'])
    k.ok(k.call('xae_dialog', action='press', button='取消')['closed'], 'Cancel may be pressed')
    show(title='X', text=['Done'], buttons=['OK'], sticky=True)
    wait = winobs.press.__defaults__
    winobs.press.__defaults__ = (0.2,)
    e = k.err('xae_dialog', action='press', button='OK')
    winobs.press.__defaults__ = wait
    k.ok(e['code'] == 'NOT_APPLIED', 'a dialog that stays open is not reported as closed')
    k.ok(k.err('xae_dialog', action='press', button='Close')['code'] == 'OBJECT_NOT_FOUND', 'a button that is not there')
    k.desk.change(pid, dialog=None)
    k.ok(k.call('xae_dialog')['dialogs'][0]['readable'] is False, 'a window whose content cannot be read is named as such')
    k.desk.change(pid, state='visible')

    k.fresh(2)
    k.desk.add(701, str(fs.resolve('workspace/Err/DemoMachine.sln')[1]))
    k.call('xae_open', solution='workspace/Err/DemoMachine.sln')
    k.desk.change(701, state='dialog', dialog={'title': 'T', 'text': ['Done'], 'buttons': ['OK']})
    k.ok(k.call('xae_dialog')['dialogs'][0]['buttons'][0]['press_allowed'] is False and k.err('xae_dialog', action='press', button='OK')['code'] == 'NOT_ALLOWED',
         "no button is pressed in an XAE the user opened")


# ------------------------------------------------------------------ B. partial edits
def refuse(texts, *edits):
    try:
        edit.apply(texts, list(edits))
    except c.ToolError as e:
        return e
    return None


def partial_edits(k):
    k.t.section('v3.2 局部修改 PLC 代码')
    code = {'declaration': 'PROGRAM P\nVAR\n\ta : INT;\nEND_VAR\n', 'implementation': 'a := 1;\nb := 2;\nc := 3;\nd := 4;'}
    run = lambda *e: edit.apply(code, list(e))[0]
    r = run({'op': 'lines', 'start': 1, 'end': 1, 'new': 'x := 1;\ny := 1;'}, {'op': 'lines', 'start': 3, 'end': 3, 'new': ''}, {'op': 'insert', 'line': 4, 'text': 'e := 5;'})
    k.ok(r['implementation'] == 'x := 1;\ny := 1;\nb := 2;\nd := 4;\ne := 5;', 'line numbers of one call all mean the text before it')
    r = run({'op': 'insert', 'line': 2, 'where': 'before', 'text': '// first'}, {'op': 'insert', 'line': 1, 'text': '// second'}, {'op': 'lines', 'start': 2, 'end': 2, 'new': 'B;'})
    k.ok(r['implementation'] == 'a := 1;\n// first\n// second\nB;\nc := 3;\nd := 4;', 'several edits at one place keep their order')
    e = refuse(code, {'op': 'lines', 'start': 1, 'end': 2, 'new': 'x'}, {'op': 'lines', 'start': 2, 'end': 3, 'new': 'y'})
    k.ok(e and '重叠' in e.error and refuse(code, {'op': 'lines', 'start': 4, 'end': 5, 'new': ''}), 'overlapping lines and lines past the end are refused')
    k.ok(refuse(code, {'op': 'insert', 'line': 1, 'text': 'x'}, {'op': 'lines', 'start': 1, 'end': 3, 'new': 'y'}) is not None, 'insert into lines that are replaced is refused')
    e = refuse(code, {'op': 'lines', 'start': 2, 'end': 2, 'new': 'x', 'expect': 'b := 3;'})
    k.ok(e.code == 'CONFLICT' and e.extra['current'] == 'b := 2;', 'expect protects against a wrong line')
    r = run({'op': 'var', 'text': 'b : INT; // second'}, {'op': 'var', 'scope': 'VAR_INPUT', 'text': 'bIn : BOOL;\nbIn2 : BOOL;'})
    k.ok(r['declaration'] == 'PROGRAM P\nVAR\n\ta : INT;\n\tb : INT; // second\nEND_VAR\nVAR_INPUT\n\tbIn : BOOL;\n\tbIn2 : BOOL;\nEND_VAR\n', 'variables go into their block, a missing block is added')
    tricky = {'declaration': 'FUNCTION_BLOCK F\nVAR // END_VAR here is a comment\n\ta : INT; END_VAR\nVAR CONSTANT\n\tK : INT := 1;\nEND_VAR', 'implementation': ''}
    r = edit.apply(tricky, [{'op': 'var', 'text': 'b : INT;'}, {'op': 'var', 'scope': 'var  constant', 'text': 'K2 : INT := 2;'}])[0]['declaration']
    k.ok(r == 'FUNCTION_BLOCK F\nVAR // END_VAR here is a comment\n\ta : INT;\n\tb : INT;\nEND_VAR\nVAR CONSTANT\n\tK : INT := 1;\n\tK2 : INT := 2;\nEND_VAR', 'END_VAR in a comment or behind a variable is handled')
    k.ok(refuse(code, {'op': 'var', 'text': 'A : BOOL;'}).code == 'OBJECT_EXISTS' and refuse(code, {'op': 'var', 'text': 'x : INT'}) and refuse(code, {'op': 'var', 'text': 'VAR x : INT; END_VAR'}),
         'existing name, missing semicolon and a whole block are refused')
    k.ok(refuse({'declaration': 'TYPE S :\nSTRUCT\n\ta : INT;\nEND_STRUCT\nEND_TYPE\n', 'implementation': None}, {'op': 'var', 'text': 'b : INT;'}) is not None, 'a structure has no VAR block')
    k.ok(edit.apply({'declaration': None, 'implementation': ''}, [{'op': 'append', 'text': 'a := 1;'}])[0] == {'implementation': 'a := 1;\n'}, 'append to empty code')

    k.fresh(2)
    k.call('project_checkout', source='DemoMachine', name='Edit')
    P, F = 'workspace/Edit/DemoMachine.sln', 'workspace/Edit/DemoMachine/PLC1/POUs/MAIN.TcPOU'
    before = fs.load(F)[0]
    big = [{'op': 'replace', 'old': 'nCycles := nCycles + 1;', 'new': 'nCycles := nCycles + nStep;'}, {'op': 'var', 'text': 'nStep : UDINT := 1;'}]
    r = k.call('plc_edit', file=F, edits=big, dry_run=True)
    k.ok(not r['written'] and '+nCycles := nCycles + nStep;' in r['diff'] and fs.load(F)[0] == before, 'dry run shows the difference and writes nothing')
    r = k.call('plc_edit', file=F, edits=big)
    now = fs.load(F)[0]
    k.ok(r['changed'] == ['declaration', 'implementation'] and 'nStep : UDINT := 1;' in now and now.count('\n') == now.count('\r\n') == before.count('\n') - 2,
         'two parts changed in one write, line ends kept')     # one line more, the three lines of LineIds are gone
    k.ok('plc_edit' in [x['tool'] for x in k.call('workspace_history', workspace='workspace/Edit')['steps']], 'one step in the history')
    e = k.err('plc_edit', file=F, edits=[{'op': 'append', 'text': 'x := 1;'}, {'op': 'replace', 'old': 'nCycles :=nCycles + nStep;', 'new': ''}])
    k.ok(e['code'] == 'OBJECT_NOT_FOUND' and e['closest'][0]['text'] == 'nCycles := nCycles + nStep;' and e['closest'][0]['line'] == 1 and fs.load(F)[0] == now, 'text not found: the nearest line is shown, nothing is written')
    e = k.err('plc_edit', file=F, edits=[{'op': 'replace', 'old': 'E_State.Idle', 'new': 'E_State.Ready'}])
    k.ok(e['code'] == 'AMBIGUOUS' and e['lines'] == [3, 10], 'text found twice: the lines are listed')
    k.ok(k.err('plc_edit', file='projects/DemoMachine/DemoMachine/PLC1/POUs/MAIN.TcPOU', edits=big)['code'] == 'READ_ONLY', 'originals stay read-only')
    r = k.call('plc_edit', file='workspace/Edit/DemoMachine/PLC1/POUs/FB_Axis.TcPOU', member='M_Reset', edits=[{'op': 'append', 'text': '// checked'}])
    k.ok(r['member'] == 'M_Reset' and r['changed'] == ['implementation'] and '// checked' in fs.load(r['file'])[0], 'one method is edited')
    r = k.call('plc_change', project=P, changes=[{'op': 'patch', 'name': 'MAIN', 'edits': [{'op': 'replace', 'old': 'nCycles + nStep', 'new': 'nCycles + 2 * nStep'}]}])
    k.ok(r['build']['success'] and '2 * nStep' in fs.load(F)[0], 'plc_change patch edits and compiles')
    e = k.err('plc_change', project=P, changes=[{'op': 'patch', 'name': 'MAIN'}])
    k.ok(e['code'] == 'INVALID_ARGS' and e['failed_index'] == 0, 'patch without edits refused')

    # PLCopen import with a rule for existing objects
    x = fs.AREAS['workspace'] / 'Edit' / 'in.xml'
    x.write_text('<project xmlns="http://www.plcopen.org/xml/tc6_0200"><types><dataTypes><dataType name="ST_New"/></dataTypes><pous><pou name="main" pouType="program"/></pous></types></project>', encoding='utf-8')
    f = 'workspace/Edit/in.xml'
    k.call('xae_open', solution=P)
    e = k.err('plc_import_plcopen', file=f, on_conflict='stop')
    k.ok(e['code'] == 'OBJECT_EXISTS' and e['conflicts'] == ['main'] and not any(r[0] == 'plcopen_import' for r in log()), 'stop: names that exist are listed, nothing is imported')
    r = k.call('plc_import_plcopen', file=f)
    k.ok(r['conflicts'] == ['main'] and log()[-1] == ['plcopen_import', 0, '', False], 'without a rule the import runs as before and names the conflicts')
    k.call('plc_import_plcopen', file=f, on_conflict='skip', selection='DUTs.ST_New', keep_folders=True)
    k.ok(log()[-1] == ['plcopen_import', 3, 'DUTs.ST_New', True], 'rule, selection and folders reach XAE')


# ------------------------------------------------------------------ C. links
def variable_links(k):
    k.t.section('v3.2 变量链接：保存、恢复、清除、撤销（模拟）')
    a = links.parse('<VarLinks><OwnerA Name="A"><OwnerB Name="B"><Link VarA="x" VarB="y"/></OwnerB><OwnerB Name="TISC^S"><Link VarA="s" VarB="t"/></OwnerB></OwnerA></VarLinks>')
    body, n = links.without_safety('<VarLinks><OwnerA Name="A"><OwnerB Name="B"><Link VarA="x" VarB="y"/></OwnerB><OwnerB Name="TISC^S"><Link VarA="s" VarB="t"/></OwnerB></OwnerA></VarLinks>')
    k.ok(a == [('A^x', 'B^y'), ('A^s', 'TISC^S^t')] and n == 1 and links.parse(body) == [('A^x', 'B^y')], 'mapping XML is read, TwinSAFE links are left out')
    k.fresh(2)
    k.call('project_checkout', source='DemoMachine', name='Lnk')
    P, W = 'workspace/Lnk/DemoMachine.sln', 'workspace/Lnk'
    k.call('xae_open', solution=P)
    setup(tree=TREE, strict=True, persist=True)
    count = lambda: len(k.call('xae_mapping')['links'])
    k.call('xae_link', a=IN + '^MAIN.bStart', b=T1 + '^Channel 1^Input')
    r = k.call('xae_link', a=IN + '^main.stIn^bDoor', b=T1 + '^Channel 3^Input')
    k.ok(r['a'] == IN + '^MAIN.stIn.bDoor' and list(r['corrected_paths'].values()) == [IN + '^MAIN.stIn.bDoor'] and count() == 2, 'a path that differs only in "^", "." or case is corrected and reported')
    e = k.err('xae_link', a=IN + '^MAIN.bStpo', b=T1 + '^Channel 2^Input')
    k.ok(e['path_problems'][0]['did_you_mean'][0] == IN + '^MAIN.bStop' and e['path_problems'][0]['exists_up_to'] == IN and len(e['path_problems']) == 1 and count() == 2, 'a mistyped name is not guessed, the nearest one is named')
    e = k.err('xae_link', a=IN + '^MAIN.bLamp', b=T2 + '^Channel 1^Output')
    k.ok(e['path_problems'][0]['did_you_mean'][0] == OUT + '^MAIN.bLamp', 'the right variable in another group is found')
    k.ok(k.err('xae_link', a=IN + '^MAIN.bStop')['code'] == 'INVALID_ARGS' and k.err('xae_link', a='TISC^S^x', unlink=True)['code'] == 'SAFETY_READ_ONLY', 'link needs both sides; TwinSAFE stays read-only')

    r = k.call('xae_mapping_file', action='export')
    F = r['file']
    k.ok(r['links'] == 2 and F.startswith(W + '/_export/') and len(links.parse(fs.load(F)[0])) == 2, 'links exported to a file in the working copy')
    r = k.call('xae_link', a=IN + '^MAIN.bStart', unlink=True)
    k.ok(r['removed'] == [{'a': IN + '^MAIN.bStart', 'b': T1 + '^Channel 1^Input'}] and count() == 1, 'all links of one variable removed and listed')
    e = k.err('xae_link', a=IN + '^MAIN.bStop', unlink=True)
    k.ok(e['code'] == 'OBJECT_NOT_FOUND' and '没有链接' in e['error'], 'a variable without links is said so')
    k.call('xae_link', a=IN + '^MAIN.bStop', b=T1 + '^Channel 2^Input')
    r = k.call('xae_mapping_file', action='compare', file=F)
    k.ok(r['new_links'] == 1 and r['only_in_project'] == 1 and r['would_add'][0]['a'].endswith('bStart') and count() == 2, 'compare changes nothing')
    r = k.call('xae_mapping_file', action='import', file=F)
    k.ok(r['added'] == 1 and r['not_added'] == [] and r['saved'] and count() == 3, 'import adds the missing link, the others stay')
    k.ok(k.call('xae_mapping_file', action='import', file=F)['added'] == 0, 'importing again changes nothing')

    r = k.call('xae_mapping_file', action='clear')
    backup = r['backup']
    k.ok(r['cleared'] == 3 and r['left'] == [] and count() == 0 and len(links.parse(fs.load(backup)[0])) == 3, 'clear writes a backup first')
    p = fs.resolve(backup)[1]
    p.write_text(p.read_text(encoding='utf-8').replace('MAIN.bStop', 'MAIN.bGone'), encoding='utf-8')
    r = k.call('xae_mapping_file', action='import', file=backup)
    k.ok(r['added'] == 2 and r['not_added'][0]['a'].endswith('bGone') and r['path_problems'][0]['did_you_mean'], 'links that XAE did not take are listed with the nearest variable')
    r = k.call('workspace_undo', workspace=W, steps=2)
    k.ok(r['xae_step'] and r['xae_reloaded'] and count() == 3, 'undo brings the cleared links back and loads the project again')
    k.fault('mapping_loses')
    p.write_text(fs.load(F)[0].replace('MAIN.bStart', 'MAIN.bStop').replace('Channel 1', 'Channel 3').replace('MAIN.stIn.bDoor', 'MAIN.stIn.bNo'), encoding='utf-8')
    e = k.err('xae_mapping_file', action='import', file=backup)
    k.ok(e['code'] == 'NOT_APPLIED' and e['rolled_back'] and count() == 3, 'an import that loses existing links is thrown away')
    k.clear_fault()
    s = fs.AREAS['workspace'] / 'Lnk' / 'safe.xml'
    s.write_text('<VarLinks><OwnerA Name="TIPC^PLC1"><OwnerB Name=" tisc^S1"><Link VarA="x" VarB="y"/></OwnerB></OwnerA></VarLinks>', encoding='utf-8')
    k.ok(k.err('xae_mapping_file', action='import', file=W + '/safe.xml')['code'] == 'SAFETY_READ_ONLY', 'a file with TwinSAFE links is refused')
    BRIDGE.call('link', {'a': OUT + '^MAIN.bLamp', 'b': T2 + '^Channel 1^Output'})
    setup(tree={'TISC^S1': ['In']}, links=[[OUT + '^MAIN.bLamp', 'TISC^S1^In'], [IN + '^MAIN.bStop', T1 + '^Channel 2^Input']])
    k.ok(k.err('xae_mapping_file', action='clear')['code'] == 'SAFETY_READ_ONLY' and k.err('xae_link', a=OUT + '^MAIN.bLamp', unlink=True)['code'] == 'SAFETY_READ_ONLY' and count() == 2, 'clear and unlink-all stop at TwinSAFE links')
    r = k.call('xae_mapping_file', action='export', file_name='part')
    k.ok(r['links'] == 1 and r['safety_links_left_out'] == 1, 'export leaves TwinSAFE links out and says so')
    k.ok(k.err('xae_mapping_file', action='import')['code'] == 'INVALID_ARGS', 'import needs a file')

    # undo of tree changes
    k.fresh(2)
    k.call('project_checkout', source='DemoMachine', name='Un')
    P, W = 'workspace/Un/DemoMachine.sln', 'workspace/Un'
    k.call('xae_open', solution=P)
    setup(tree=TREE, persist=True)
    ts = 'workspace/Un/DemoMachine/DemoMachine.tsproj'
    orig = fs.load(ts)[0]
    names = lambda: [x['name'] for x in k.call('xae_tree', path='TIID^Dev')['children']]
    k.call('xae_add_item', parent='TIID^Dev', name='Term 3', subtype=9099, info='EL1008')
    k.call('xae_batch', steps=[{'op': 'delete', 'path': T1}, {'op': 'set', 'path': 'TIRT^PlcTask', 'values': {'TaskDef/Priority': 5}}])
    h = k.call('workspace_history', workspace=W)
    k.ok(names() == ['Term 2 (EL2008)', 'Term 3'] and sorted(x['tool'] for x in h['steps']) == ['xae_add_item', 'xae_batch'], 'tree changes are steps of the history')
    r = k.call('workspace_undo', workspace=W)
    k.ok(names() == ['Term 1 (EL1008)', 'Term 2 (EL2008)', 'Term 3'] and r['xae_reloaded'], 'a deleted terminal comes back')
    k.call('workspace_undo', workspace=W)
    k.ok(names() == ['Term 1 (EL1008)', 'Term 2 (EL2008)'] and fs.load(ts)[0] == orig, 'the project file is exactly as before')
    k.ok(c.STATE['build'] is None, 'after an undo the old build result is not used')
    k.call('xae_add_item', parent='TIID^Dev', name='Term 9', subtype=9099)
    p = fs.resolve(ts)[1]
    p.write_text(p.read_text(encoding='utf-8') + '<!-- saved by the user in XAE -->', encoding='utf-8')
    e = k.err('workspace_undo', workspace=W)
    k.ok(e['code'] == 'CONFLICT' and 'DemoMachine.tsproj' in e['files'][0], 'undo stops when the file was changed later')
    k.ok(k.call('workspace_undo', workspace=W, force=True)['xae_reloaded'] and fs.load(ts)[0] == orig, 'force=true undoes it anyway')
    n = len(json.loads((fs.AREAS['workspace'] / '_history' / 'Un' / 'journal.json').read_text(encoding='utf-8')))
    k.call('xae_tree', path='TIPC')
    k.call('xae_save')
    k.ok(n == len(json.loads((fs.AREAS['workspace'] / '_history' / 'Un' / 'journal.json').read_text(encoding='utf-8'))), 'reading and saving without a change add no step')
    (fs.AREAS['workspace'] / 'Un' / 'in.xml').write_text('<project/>', encoding='utf-8')
    k.call('plc_import_plcopen', file='workspace/Un/in.xml')
    new = fs.AREAS['workspace'] / 'Un' / 'Imported.TcDUT'
    was = new.is_file()
    k.call('workspace_undo', workspace=W)
    k.ok(was and not new.is_file(), 'undo of an import removes the files it added')


# ------------------------------------------------------------------ D. position and platform
def position_platform(k):
    k.t.section('v3.2 插入位置、最新版本端子、目标平台（模拟）')
    k.fresh(2)
    k.call('project_checkout', source='DemoMachine', name='Pos')
    k.call('xae_open', solution='workspace/Pos/DemoMachine.sln')
    setup(tree=TREE)
    names = lambda: [x['name'] for x in k.call('xae_tree', path='TIID^Dev')['children']]
    r = k.call('io_add', kind='box', parent='TIID^Dev', name='New', product='EL1008-0000-0017', before='Term 2 (EL2008)')
    k.ok(r['placed'] and names() == ['Term 1 (EL1008)', 'New', 'Term 2 (EL2008)'], 'a terminal is inserted between two others')
    e = k.err('xae_add_item', parent='TIID^Dev', name='X', subtype=9099, before='Term 7')
    k.ok(e['code'] == 'OBJECT_NOT_FOUND' and len(names()) == 3, 'an unknown neighbour creates nothing')
    setup(tree={'TIID^Dev': ['Pinned']})
    k.ok('没有把它放在' in k.call('xae_add_item', parent='TIID^Dev', name='Y', subtype=9099, before='Pinned')['note'], 'a position XAE did not follow is reported')
    r = k.call('xae_batch', steps=[{'op': 'add', 'parent': 'TIID^Dev', 'name': 'A', 'subtype': 9099, 'before': 'Y'}, {'op': 'unlink', 'a': 'TIPC^none'}])
    k.ok(r['results'][0]['placed'] and names() == ['Pinned', 'A', 'Y'] and r['failed'] == 1 and r['results'][1]['code'] == 'OBJECT_NOT_FOUND', 'position and unlink-all in a batch')

    root = c.output_dir() / 'tc'
    d = root / 'Config' / 'Io' / 'EtherCAT'
    d.mkdir(parents=True)
    dev = lambda t, p, r: f'<Device><Type ProductCode="{p}" RevisionNo="{r}">{t}</Type><Name LcId="1033">{t} x</Name></Device>'
    (d / 'B.xml').write_text('<EtherCATInfo><Descriptions><Devices>' + dev('EL1008', '#x03f03052', '#x00100000') + dev('EL1008', '#x03f03052', '#x00110000') + dev('EL10081', '#x1', '#x00ff0000')
                             + dev('EL2521-0024', '#x09d93052', '#x03fc0018') + '</Devices></Descriptions></EtherCATInfo>', encoding='utf-8')
    real, system.tc_root = system.tc_root, lambda: root
    try:
        r = k.call('io_add', kind='box', parent='TIID^Dev', name='L', product='EL1008-latest')
        r2 = k.call('io_add', kind='box', parent='TIID^Dev', name='P', product='EL2521-0024-latest')
        k.ok(r['product'] == 'EL1008-0000-0017' and r2['product'] == 'EL2521-0024-1020' and log()[-1][3] == 'EL2521-0024-1020', '-latest becomes the newest revision of this computer')
        e = k.err('io_add', kind='box', parent='TIID^Dev', name='Q', product='EL9999-latest')
        k.ok(e['code'] == 'OBJECT_NOT_FOUND' and 'Q' not in names(), 'an unknown type is not guessed')
    finally:
        system.tc_root = real

    k.call('xae_build')
    k.ok(k.call('tc_project_options') == {'platform': 'x64', 'platform_id': 'TwinCAT RT (x64)', '_isError': False}, 'platform is read')
    r = k.call('tc_project_options', platform='x86')
    k.ok(r['previous'] == 'x64' and r['saved'] and k.call('tc_project_options')['platform'] == 'x86' and k.call('xae_status')['last_build']['stale'], 'platform is changed, the last build is stale')
    k.ok(k.call('tc_project_options', platform='x86')['changed'] is False, 'the same platform again changes nothing')
    k.fault('platform')
    k.ok(k.err('tc_project_options', platform='x64')['code'] == 'NOT_APPLIED', 'a platform XAE did not take is an error')
    k.clear_fault()


def run(t, s):
    k = Kit(t, s)
    errors_and_dialogs(k)
    partial_edits(k)
    variable_links(k)
    position_platform(k)
