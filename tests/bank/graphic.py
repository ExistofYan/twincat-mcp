"""Small ladder, function block and SFC programs in the file format of TwinCAT, for reading only."""


def _v(n, x):
    return f'<v n="{n}">{x}</v>'


def _operand(name, flags=0, kind='BoxTreeOperand'):
    inner = f'<o n="Operand" t="Operand">{_v("Operand", chr(34) + name + chr(34))}{_v("LValue", "false")}<o n="Flags" t="Flags">{_v("Flags", flags)}</o></o>'
    return f'<o t="{kind}">{inner}</o>'


def _box(kind, *ins):
    return f'<o t="BoxTreeBox">{_v("BoxType", chr(34) + kind + chr(34))}<l2 n="InputItems" cet="BoxTreeOperand">{"".join(ins)}</l2></o>'


def _assign(target, value, flags=0):
    out = f'<o n="OutputItems" t="OutputItemList"><l2 n="OutputItems" cet="Operand"><o>{_v("Operand", chr(34) + target + chr(34))}<o n="Flags" t="Flags">{_v("Flags", flags)}</o></o></l2></o>'
    return f'<o t="BoxTreeAssign">{out}{value.replace("<o t=", "<o n=" + chr(34) + "RValue" + chr(34) + " t=", 1)}</o>'


def _net(title, *items):
    return f'<o>{_v("Title", chr(34) + title + chr(34))}<l2 n="NetworkItems" cet="BoxTreeAssign">{"".join(items)}</l2></o>'


def _pou(name, dec, body):
    return f'<?xml version="1.0" encoding="utf-8"?>\n<TcPlcObject Version="1.1.0.1"><POU Name="{name}" Id="{{11111111-1111-1111-1111-111111111112}}"><Declaration><![CDATA[PROGRAM {name}\nVAR\n{dec}END_VAR\n]]></Declaration><Implementation>{body}</Implementation></POU></TcPlcObject>\n'


def _nwl(view, *nets):
    return f'<NWL><XmlArchive><Data><o t="NWLImplementationObject">{_v("DefaultViewMode", chr(34) + view + chr(34))}<l2 n="NetworkList" cet="BoxTreeNetwork">{"".join(nets)}</l2></o></Data></XmlArchive></NWL>'


BITS = '    bStart, bStop, bGuard, bRun, bAlarm : BOOL;\n'
LD = _pou('LD_Lock', BITS, _nwl('Ld', _net('自锁', _assign('bRun', _box('AND', _box('OR', _operand('bStart'), _operand('bRun')), _operand('bStop', 1), _operand('bGuard')))), _net('报警置位', _assign('bAlarm', _operand('bGuard', 1), 2))))
FBD = _pou('FBD_Lock', BITS, _nwl('Fbd', _net('联锁', _assign('bRun', _box('AND', _operand('bGuard'), _operand('bStart'))))))

NAME, QUAL, INIT = '38391c6d-6d4a-42f8-8ee7-9f45e5adafa8', 'e174fc0d-80b0-4a9e-a530-ca239c249a50', '6844a48e-0000-0000-0000-000000000000'


def _attr(**kw):
    ids = {'name': NAME, 'qual': QUAL, 'init': INIT}
    return '<l2 n="Attributes">' + ''.join(f'<o>{_v("AttributeId", "{" + ids[k] + "}")}<o n="Value">{_v("Value", chr(34) + v + chr(34))}</o></o>' for k, v in kw.items()) + '</l2>'


def _list(*items):
    return f'<o n="ElementList"><l2 n="InnerList">{"".join(items)}</l2></o>'


def _step(name, *acts, init=False):
    return f'<o t="SFCStep">{_attr(name=name, **({"init": "TRUE"} if init else {}))}{_list(*(chr(60) + "o t=" + chr(34) + "SFCActionAssociation" + chr(34) + ">" + _attr(name=a, qual=q) + "</o>" for q, a in acts))}</o>'


def _trans(cond):
    return f'<o t="SFCTransition">{_attr(name=cond)}</o>'


SFC = _pou('SFC_Seq', BITS, '<SFC><XmlArchive><Data><o t="SFCImplementationObject"><o n="Root">' + _list(_step('Init', init=True), _trans('bStart'), _step('Clamp', ('N', 'A_Clamp'), ('S', 'A_Light')), _trans('bGuard'), _step('Release', ('R', 'A_Light')), _trans('bStop'), f'<o t="SFCJump">{_attr(name="Init")}</o>') + '</o></o></Data></XmlArchive></SFC>')
