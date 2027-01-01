"""Selftest part 14: Chinese text on PLC HMI pages. It looks right in the editor and turns into Western letters after activation
unless the project is compiled with Unicode strings."""
import re
import common as c
from check_v3 import Kit
from lib import fs, plcproj, tcobj
from tools import visu as pages

DEFINE = 'VISU_USEWSTRING'
CN = {'type': 'Label', 'x': 0, 'y': 0, 'width': 120, 'height': 20, 'text': '急停'}
EN = {'type': 'Label', 'x': 0, 'y': 30, 'width': 120, 'height': 20, 'text': 'Speed 20 °C'}


def strip(pp):
    """The project as versions up to 4.1 left it."""
    t, _, info = fs.load(pp, meta=True)
    t = re.sub(r'\s*<CompilerDefines>[^<]*</CompilerDefines>', '', t)
    fs.save(pp, re.sub(r'(<v>UnicodeStrings</v>\s*<v>)\w+', r'\1False', t), info)


def unicode_strings(k):
    k.t.section('v4.2 激活后中文乱码：自动启用 Unicode')
    k.fresh(3)
    k.call('project_checkout', source='DemoMachine', name='V42A')
    sln = 'workspace/V42A/DemoMachine.sln'
    pp = pages.find_plcproj(sln)
    defines = lambda: pages.defines_of(fs.load(pp)[0])
    ticked = lambda: plcproj.visu_unicode(fs.load(pp)[0])
    k.call('visu_write', project=pp, name='V_En', elements=[EN])
    k.ok(DEFINE not in defines() and ticked() is None, 'pages without Chinese: the project stays as it is')
    r = k.call('visu_edit', project=pp, name='V_En', add=[CN])
    k.ok(defines().count(DEFINE) == 1 and ticked() and any(DEFINE in a for a in r['added_to_project']), 'the first Chinese text switches Unicode on and the answer says so')
    k.ok('>Undefined<' in fs.load(next(fs.rel_of(p) for p in (fs.AREAS['workspace'] / 'V42A').rglob('*.TcVMO')))[0] and k.call('visu_check', project=pp)['check'].get('error', 0) == 0,
         'the manager file stays as XAE writes it, and that is no error')

    strip(pp)
    k.ok(any(i['level'] == 'error' and '激活后会显示成乱码' in i['message'] for i in k.call('visu_check', project=pp)['issues']), 'a project of an earlier version: visu_check finds it')
    r = k.call('visu_manager', project=pp, unicode=True)['unicode']
    k.ok(r['result'] == 'DONE' and r['changed'] and r['on'] and ticked() and defines() == [DEFINE], 'visu_manager(unicode) repairs it without anyone ticking a box in XAE')
    k.ok(k.call('visu_manager', project=pp, unicode=True)['unicode']['changed'] is False and defines() == [DEFINE], 'again: nothing changes')
    strip(pp)
    k.ok(k.call('visu_manager', project=pp, repair=True)['repaired'] == {'(工程)': {'unicode': 1}} and defines() == [DEFINE], 'repair does it too')

    strip(pp)
    k.call('plc_project_settings', project=pp, compiler_defines=[DEFINE])
    k.ok(any(i['level'] == 'error' and '不一致' in i['message'] and '没有勾选' in i['message'] for i in k.call('visu_check', project=pp)['issues']), 'only the define: an error, and it says which half is missing')
    k.ok(k.call('visu_manager', project=pp, unicode=True)['unicode']['on'] and ticked() and not k.call('visu_check', project=pp)['check'].get('error'), 'the other half is added')

    strip(pp)
    k.call('plc_project_settings', project=pp, compiler_defines=["STATION := '2'", 'SIM'])
    k.call('xae_start')
    r = k.call('xae_open', solution=sln)
    k.ok(r['unicode_enabled'] == [pp] and ticked() and defines() == ["STATION := '2'", 'SIM', DEFINE], 'xae_open repairs before it loads, other defines stay')
    strip(pp)
    r = k.call('xae_build')
    k.ok(r['unicode_enabled'] == [pp] and '重新激活' in r['unicode_note'] and r['reloaded_before_build'] and r['success'] and ticked() and defines() == [DEFINE], 'xae_build repairs, loads again and says what to do next')
    k.ok('unicode_enabled' not in k.call('xae_build', force=True), 'the next build has nothing to repair')

    c.settings()['xae']['auto_unicode'] = False
    try:
        strip(pp)
        k.ok('unicode_enabled' not in k.call('xae_build') and defines() == [] and not ticked(), 'auto_unicode=false: left alone')
    finally:
        c.settings()['xae']['auto_unicode'] = True
    k.ok(pages.unicode_for(fs.rel_of(next(fs.AREAS['projects'].rglob('DemoMachine.sln')))) == [], 'a read-only project is never written')


def options(k):
    k.t.section('v4.2 .plcproj 里的 Use Unicode strings 勾选项')
    key = lambda values: (f'<v>{plcproj.VISU_KEY}</v>\n        <o>\n          <v n="Name">"{plcproj.VISU_KEY}"</v>\n          <d n="SubKeys" t="Hashtable" />\n          {values}\n        </o>')
    doc = lambda inner, types='': ('<Project>\n  <PropertyGroup>\n    <Name>P</Name>\n  </PropertyGroup>\n  <ProjectExtensions>\n    <PlcProjectOptions>\n      <XmlArchive>\n        <Data>\n'
                                   '          <o xml:space="preserve" t="OptionKey">\n      <v n="Name">"&lt;ProjectRoot&gt;"</v>\n      <d n="SubKeys" t="Hashtable" ckt="String" cvt="OptionKey">\n        '
                                   + inner + '\n      </d>\n      <d n="Values" t="Hashtable" />\n    </o>\n        </Data>\n' + types + '      </XmlArchive>\n    </PlcProjectOptions>\n  </ProjectExtensions>\n</Project>\n')
    on = plcproj.set_visu_unicode
    a = on(doc(key('<d n="Values" t="Hashtable" ckt="String" cvt="Boolean">\n            <v>UnicodeStrings</v>\n            <v>False</v>\n          </d>')))
    k.ok('<v>True</v>' in a and '<v>False</v>' not in a and on(a) == a, 'an existing entry is switched on, once')
    b = on(doc(key('<d n="Values" t="Hashtable" />')))
    k.ok(plcproj.visu_unicode(b) and 'cvt="Boolean"' in b and '<Type n="Boolean">System.Boolean</Type>' in b, 'an empty entry is filled and its type listed')
    d = on(doc(key('<d n="Values" t="Hashtable" ckt="String" cvt="String">\n            <v>SymbolLibraryConfiguration</v>\n            <v>VisuSymbols (System);True\n</v>\n          </d>')))
    k.ok('<v>"VisuSymbols (System);True\n"</v>' in d and re.search(r'ckt="String">\s*<v>Symbol', d) and '<v>true</v>' in d, 'next to a text value: written mixed, as XAE does')
    other = '<v>{192FAD59-8248-4824-A8DE-9177C94C195A}</v>\n        <o>\n          <v n="Name">"{192FAD59-8248-4824-A8DE-9177C94C195A}"</v>\n          <d n="SubKeys" t="Hashtable" />\n          <d n="Values" t="Hashtable" />\n        </o>'
    e = on(doc(other))
    k.ok(plcproj.visu_unicode(e) and other in e, 'other option keys stay')
    f = on('<Project>\r\n  <PropertyGroup>\r\n    <Name>P</Name>\r\n  </PropertyGroup>\r\n</Project>\r\n')
    k.ok(plcproj.visu_unicode(f) and '\n' not in f.replace('\r\n', '') and all(tcobj.tree(x) is not None for x in (a, b, d, e, f)), 'a project without any options gets them; line ends stay')


def strings(k):
    k.t.section('v4.2 STRING 变量里的中文')
    k.call('project_checkout', source='DemoMachine', name='V42B')
    pp = pages.find_plcproj('workspace/V42B/DemoMachine.sln')
    k.call('plc_write_object', project=pp, kind='GVL', name='GVL_Txt', declaration='''VAR_GLOBAL
    sBad  : STRING(40) := '未使能';     // 中文
    sGood : STRING(40) := 'Off';        // 说明 := '中文'
    wsOk  : WSTRING(40) := "运行";
END_VAR''')
    k.call('visu_write', project=pp, name='V_S', elements=[dict(CN, type='TextField', text='%s', text_variable='GVL_Txt.' + v, y=30 * i) for i, v in enumerate(('sBad', 'sGood', 'wsOk'))])
    rows = [i for i in k.call('visu_check', project=pp)['issues'] if 'WSTRING' in i['message']]
    k.ok([i['expression'] for i in rows] == ['GVL_Txt.sBad'] and '双引号' in rows[0]['message'], 'only the STRING with Chinese is named, with the way to write it')


def run(t, s):
    k = Kit(t, s)
    k.t.ANSWER['yes'] = True
    for part in (unicode_strings, options, strings):
        part(k)
    k.fresh(3)
