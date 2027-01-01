"""Motion control: what every Tc2_MC2 block needs, a check of the calls, complete templates with HMI pages and Scope charts,
and the links between NC axis, PLC and drive."""
import functools, hashlib, json, re, time
from xml.sax.saxutils import escape
import common as c
from lib import autofix, diag, fs, links, lint, mc2, offline, plclibs, stsim, tasksync, tcobj
from tools import automation, engineering as eng, fast, mapping, plc, repair, system, visu as pages, workspace
from tools.automation import BRIDGE
from tools.engineering import T_EDIT
from tools.projects import find_plcproj

WPROJECT = c.S('工作区中的 .plcproj（或 .sln/.tsproj），以 workspace/ 开头')
MANUAL = 'https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/index.html'
UNVERIFIED = '按倍福手册编写，离线检查和离线仿真通过；尚未在真实 XAE 中编译，也没有接过真实驱动器。编译用 xae_build，上电试运行由现场人员负责'

GROUPS = {
    '使能和复位': ('MC_Power', 'MC_Reset'),
    '回零和位置设定': ('MC_Home', 'MC_SetPosition'),
    '点动和定位': ('MC_Jog', 'MC_MoveAbsolute', 'MC_MoveRelative', 'MC_MoveAdditive', 'MC_MoveModulo'),
    '速度和连续运动': ('MC_MoveVelocity', 'MC_MoveContinuousAbsolute', 'MC_MoveContinuousRelative'),
    '停止': ('MC_Halt', 'MC_Stop'),
    '叠加和倍率': ('MC_MoveSuperImposed', 'MC_AbortSuperposition', 'MC_SetOverride'),
    '外部给定': ('MC_ExtSetPointGenEnable', 'MC_ExtSetPointGenDisable', 'MC_ExtSetPointGenFeed', 'MC_ExtSetPointGenFeedWithTorque'),
    '驱动器模式（CSP/CSV/CST）': ('MC_WriteDriveOperationMode', 'MC_ReadDriveOperationMode', 'MC_TorqueControl', 'MC_SelectControlLoop'),
    '状态读取': ('MC_ReadStatus', 'MC_ReadActualPosition', 'MC_ReadActualVelocity', 'MC_ReadAxisError'),
    '参数': ('MC_ReadParameter', 'MC_WriteParameter', 'MC_ReadBoolParameter', 'MC_WriteBoolParameter', 'MC_WriteParameterPersistent', 'MC_WriteBoolParameterPersistent', 'MC_ReadParameterSet',
           'MC_ReadAxisComponents', 'MC_ReadDriveAddress'),
    '探针': ('MC_TouchProbe', 'MC_AbortTrigger'),
    '耦合': ('MC_GearIn', 'MC_GearInDyn', 'MC_GearInMultiMaster', 'MC_GearOut', 'MC_PhasingAbsolute', 'MC_PhasingRelative', 'MC_HaltPhasing'),
    '补偿': ('MC_BacklashCompensation', 'MC_TableBasedPositionCompensation', 'MC_PositionCorrectionLimiter'),
    '编码器': ('MC_ConvertIncPosToPos', 'MC_ConvertPosToIncPos', 'MC_SetEncoderScalingFactor', 'MC_ReinitializeEncoder'),
    '驱动器过程数据': ('MC_ReadNcIoInput', 'MC_WriteNcIoOutput', 'MC_SetAcceptBlockedDriveSignal'),
    '计算': ('MC_CalcDynamicsByRampTime', 'MC_OverrideFilter', 'MC_ReadStopInfo'),
    '电子凸轮（Tc2_MC2_Camming）': ('MC_CamTableSelect', 'MC_CamIn', 'MC_CamOut', 'MC_CamExchange', 'MC_CamScaling', 'MC_CamInfo')}
CAM_MANUAL = 'https://infosys.beckhoff.com/content/1033/tf5050_tc3_nc_camming/6961172235.html'
# {block: (library version, TwinCAT version)} where the manual names one; an older target does not know the block.
SINCE = {'MC_ReadNcIoInput': ('3.3.72', '3.1.4024.73'), 'MC_ReadStopInfo': ('3.3.75', '3.1.4024.79'), 'MC_ReinitializeEncoder': ('3.3.75', '3.1.4024.79'), 'MC_ConvertIncPosToPos': ('3.3.59', ''),
         'MC_ConvertPosToIncPos': ('3.3.59', ''), 'MC_TorqueControl': ('', '3.1.4024'), 'MC_WriteNcIoOutput': ('', '3.1.4024'), 'MC_TableBasedPositionCompensation': ('', '3.1.4024')}


def _version(text):
    return tuple(int(x) for x in re.findall(r'\d+', str(text or '')))
ABOUT = {
    'MC_Power': ('使能轴', 'Enable 和方向使能都要给 TRUE；Override 是 0～100 的百分数。Status=TRUE 之后才能运动'),
    'MC_Reset': ('清除轴故障', '故障原因没有消除时会再次出错'),
    'MC_Home': ('回零', 'MC_DefaultHoming 按编码器参数里的回零方式找零位；MC_Direct 直接把当前位置设为 Position，不运动'),
    'MC_SetPosition': ('修改当前位置值', '不产生运动；Mode=FALSE 绝对，TRUE 相对'),
    'MC_Jog': ('点动', 'STANDARD_SLOW/FAST 用轴参数里的手动速度；CONTINOUS 用 Velocity；INCHING 每次走 Position'),
    'MC_MoveAbsolute': ('绝对定位', ''), 'MC_MoveRelative': ('相对定位', '相对启动瞬间的位置'), 'MC_MoveAdditive': ('追加定位', '相对上一条指令的目标位置，不是当前位置'),
    'MC_MoveModulo': ('模数定位', 'Position 在一个模数周期内，方向由 Direction 决定；轴参数里要设好模数'),
    'MC_MoveVelocity': ('速度运行', '一直运行，用 MC_Halt 或 MC_Stop 停'), 'MC_MoveContinuousAbsolute': ('到达位置后以 EndVelocity 继续', ''),
    'MC_MoveContinuousRelative': ('走完距离后以 EndVelocity 继续', ''), 'MC_Halt': ('减速停止', '停下后可以直接发新的运动指令'),
    'MC_Stop': ('停止并锁住轴', 'Execute 保持 TRUE 期间不接受其他运动指令，停下后要松开'),
    'MC_MoveSuperImposed': ('在运动上叠加一段距离', '用于补偿偏差；静止时也能用'), 'MC_AbortSuperposition': ('中止叠加运动', ''),
    'MC_SetOverride': ('速度倍率', '系数 0～1。和 MC_Power 的 Override 写同一个 NC 变量，两处要给同一个值'),
    'MC_ExtSetPointGenEnable': ('打开外部给定', '从下一周期起每周期调用 MC_ExtSetPointGenFeed'), 'MC_ExtSetPointGenDisable': ('关闭外部给定', '先让给定速度回到 0'),
    'MC_ExtSetPointGenFeed': ('送一个外部给定点', '函数；Direction 为 1、0 或 -1'), 'MC_ExtSetPointGenFeedWithTorque': ('带转矩前馈的外部给定点', '引脚名没有逐项核对，用前在 XAE 库管理器中确认'),
    'MC_WriteDriveOperationMode': ('切换驱动器模式', 'CSP=DriveOperationMode_Pos1，CSV=DriveOperationMode_Velo1。CoE 驱动器的 PDO 里必须有 0x6060 和 0x6061'),
    'MC_ReadDriveOperationMode': ('读回驱动器模式', '切换后读回确认'), 'MC_TorqueControl': ('转矩控制（CST）', '需要 TwinCAT 3.1.4024 以上。必须给速度上下限；断开使能后驱动器可能仍在转矩模式，再次使能前先确认已切回'),
    'MC_SelectControlLoop': ('切换控制环', '轴上配置了多个控制器时使用'), 'MC_ReadStatus': ('读轴状态', '同样的内容每周期调用 Axis.ReadStatus() 后在 Axis.Status 中也有'),
    'MC_ReadActualPosition': ('读实际位置', '也可直接用 Axis.NcToPlc.ActPos'), 'MC_ReadActualVelocity': ('读实际速度', '也可直接用 Axis.NcToPlc.ActVelo'), 'MC_ReadAxisError': ('读轴错误号', ''),
    'MC_ReadParameter': ('读一个数值参数', ''), 'MC_WriteParameter': ('写一个数值参数', '只改运行中的值，重启后恢复工程里的设置'), 'MC_ReadBoolParameter': ('读一个开关参数', ''),
    'MC_WriteBoolParameter': ('写一个开关参数', ''), 'MC_WriteParameterPersistent': ('写数值参数并保存', '按启动参数保存'), 'MC_WriteBoolParameterPersistent': ('写开关参数并保存', ''),
    'MC_ReadParameterSet': ('一次读出全部参数', ''), 'MC_ReadAxisComponents': ('读轴的组成', '引脚名在手册的声明和说明中不一致，用前在 XAE 库管理器中确认'), 'MC_ReadDriveAddress': ('读驱动器地址', ''),
    'MC_TouchProbe': ('探针锁存位置', '驱动器或编码器要支持锁存，相关 PDO 要映射；TriggerInput 先填好'), 'MC_AbortTrigger': ('取消探针', ''),
    'MC_GearIn': ('电子齿轮', '主从比 = RatioNumerator / RatioDenominator'), 'MC_GearInDyn': ('可变速比齿轮', 'Enable 期间可以随时改 GearRatio'),
    'MC_GearOut': ('解除耦合', '解除后从轴保持当时的速度继续走，要再用 MC_Halt 停'), 'MC_PhasingAbsolute': ('主从相位偏移（绝对）', ''), 'MC_PhasingRelative': ('主从相位偏移（相对）', ''),
    'MC_HaltPhasing': ('停止相位偏移', ''), 'MC_GearInMultiMaster': ('一个从轴同时跟随最多四根主轴', 'Master1～Master4 是引用输入，用 REF= 赋值；不用的主轴不接。从轴速度 = 各主轴速度 × 各自速比之和。SyncMode 需要 3.1.4024.11 以上'),
    'MC_BacklashCompensation': ('反向间隙补偿', '轴参数里要先打开位置修正；不要和 XAE 轴参数里的间隙补偿同时使用。Ramp 限制补偿变化的速度'),
    'MC_TableBasedPositionCompensation': ('按位置表补偿丝杠或编码器误差', '表要等距并且位置单调递增，NoOfTableElements 和 TableSize 要和数组一致；轴参数里要先打开位置修正'),
    'MC_PositionCorrectionLimiter': ('把位置修正值平滑地加到轴上', 'UNLIMITED 直接加；FAST 用 Acceleration 限制；FULLLENGTH 在 CorrectionLength 这段行程内均匀加完'),
    'MC_ConvertIncPosToPos': ('编码器增量值换算成轴位置', 'Axis 是输入引脚；不考虑编码器溢出圈数'), 'MC_ConvertPosToIncPos': ('轴位置换算成编码器增量值', 'Axis 是输入引脚；离当前位置太远时报错'),
    'MC_SetEncoderScalingFactor': ('修改编码器比例因子', '会改变之后全部位置的换算，只在停机、去使能时由授权人员使用；ABSOLUTE 直接写入，RELATIVE 乘到当前值上'),
    'MC_ReinitializeEncoder': ('重新初始化编码器', '位置值会重新计算；4024.53 中没有这条指令'),
    'MC_ReadNcIoInput': ('读 NC 与驱动器之间的输入过程数据', '只读；4024.53 中没有这条指令'), 'MC_WriteNcIoOutput': ('写 NC 与驱动器之间没有被 NC 使用的输出', '只能写 NC 没有占用的位，先核对控制字的分配'),
    'MC_SetAcceptBlockedDriveSignal': ('告诉 NC 接受驱动器闭锁信号而不报错', '函数。会让 NC 在驱动器闭锁时不报故障，只用于审查，不要做成画面按钮'),
    'MC_OverrideFilter': ('倍率旋钮滤波', '没有 Axis 引脚。把模拟量按 OverrideSteps 分级，稳定 OverrideRecoveryTime 之后才输出，0 和 100% 立即生效'),
    'MC_ReadStopInfo': ('计算从当前速度停下需要的距离和时间', '不是停机原因；4024.53 中没有这条指令'), 'MC_CalcDynamicsByRampTime': ('由加速时间算加速度', '没有 Axis 引脚'),
    'MC_CamTableSelect': ('把 PLC 里的点表登记成 NC 凸轮表', '先填好 MC_CAM_REF。TwinCAT 3 手册的声明里没有 Master、Slave、MasterAbsolute、SlaveAbsolute 引脚，它们只在 TwinCAT 2 的手册里；以本机库为准。表用凸轮编辑器建好时不需要它'),
    'MC_CamIn': ('从轴按凸轮表跟随主轴；已耦合时用来换表', '耦合时要停着，并且从轴在曲线对应的位置上，否则会跳变。换表时 ActivationMode 和 ActivationPosition 放在 Options 里，Active 表示还在等切换点，InSync 表示已经生效'),
    'MC_CamOut': ('解除凸轮耦合', '解除时从轴在动的话会保持当时的速度一直走，要再用 MC_Halt 或 MC_Stop 停'),
    'MC_CamExchange': ('换凸轮表', '按位置切换时要在主轴到达之前发出；手册里 Options 的类型前后不一致，用前在 XAE 库管理器中确认'),
    'MC_CamScaling': ('改凸轮的比例和偏移', '运动中改比例会让从轴位置跳变，AUTOOFFSET 由系统补偏移'),
    'MC_CamInfo': ('读当前凸轮的状态和参数', '从轴已耦合才有效；解耦前读一次，恢复耦合时可以用')}


# ------------------------------------------------------------------ reference
def _text(e):
    return {'member': lambda: _text(e[2]) + '.' + e[3], 'id': lambda: e[2], 'lit': lambda: str(e[2]).upper() if isinstance(e[2], bool) else str(e[2])}.get(e[0], lambda: '…')()


def _type(t):
    if t[0] == 'pointer':
        return t[3] + ' TO ' + _type(t[2])
    return t[2] if t[0] == 'name' else str(t[2]) if t[0] != 'array' else 'ARRAY'


def _pins(u, scope):
    return [dict({'name': v['name'], 'type': _type(v['type'])}, **({'default': _text(v['init'])} if v['init'] is not None else {})) for v in mc2.pins(u, scope)]


def _example(u):
    io = [v['name'] for v in mc2.pins(u, 'VAR_IN_OUT')]
    ins = [v['name'] for v in mc2.pins(u, 'VAR_INPUT') if v['name'] not in ('Options', 'BufferMode', 'bCalibrationCam')]
    fn = u.header.get('kind') == 'FUNCTION'
    short = 'fb' + u.obj.split('_', 1)[1]
    call = (u.obj if fn else short) + '(' + ', '.join(f'{n} := …' for n in (ins + io if fn else io + ins)) + ');'
    return call if fn else f'{short} : {u.obj};   // VAR\n{call}   // 每周期调用'


@c.tool('mc_reference', 'NC 运动控制指令（Tc2_MC2）离线速查：每条 MC 指令的作用、全部输入输出引脚和类型、默认值、调用示例、注意事项，以及枚举取值（方向、缓冲模式、回零方式、驱动器模式、轴参数号等）。'
        '不给 name 时按用途列出全部指令。写 MC 代码前先查，引脚名不要凭记忆写。', params={'name': c.S('指令、枚举或结构名，如 MC_MoveAbsolute、E_DriveOperationMode、ST_AxisStatus', 60), 'target': c.S('目标 TwinCAT 版本，如 3.1.4024.53；给出时标明哪些指令在这个版本里还没有', 20)}, group='system')
def mc_reference(name=None, target=None):
    us = {**mc2.units(), **{k: v for k, v in mc2.cams().items() if not k[0].startswith('_')}}
    missing = [n for n, (_, tc) in SINCE.items() if target and _version(tc) > _version(target)]
    if not name:
        types = [u.obj for (o, m), u in us.items() if not m and u.kind == 'DUT']
        return {'library': 'Tc2_MC2，电子凸轮在 Tc2_MC2_Camming', 'count': sum(map(len, GROUPS.values())), 'groups': [{'group': g, 'blocks': [{'name': n, 'about': ABOUT[n][0], **({'not_in_target': True} if n in missing else {})} for n in ns]} for g, ns in GROUPS.items()],
                'needs_version': {n: {k: v for k, v in (('library', lib), ('twincat', tc)) if v} for n, (lib, tc) in SINCE.items()}, **({'not_in_target': missing, 'target': target} if target else {}),
                'types': types, 'source': [MANUAL, CAM_MANUAL], 'licence': '电子凸轮运行时需要 TF5050 NC Camming 授权',
                'rules': ['Execute 的上升沿启动指令；功能块每个 PLC 周期都要调用，不能放在只执行一次的分支里',
                          'Busy、Done、Error、CommandAborted 同时最多一个为 TRUE；Execute 已松开时结果只保持一个周期',
                          '每根轴一个 AXIS_REF，和 NC 轴链接（nc_axis_link）；每周期先调用一次 Axis.ReadStatus()',
                          '改了参数要重新给 Execute 上升沿才生效（ContinuousUpdate 的指令除外）'],
                'not_covered': '步进回零等另外的库（Tc2_MC2_Drive、Tc3_McCollisionAvoidance 等）没有收录，不会误报。凸轮只收录点表凸轮的 6 条；运动函数（MC_ReadMotionFunction 等）和多凸轮叠加（MC_CamAdd、MC_CamRemove）没有收录'}
    u = us.get((name.upper(), ''))
    if u is None or name.upper() == 'AXIS_REF':
        if name.upper() == 'AXIS_REF':
            return {'name': 'AXIS_REF', 'kind': '轴变量', 'about': '每根轴一个，放在 GVL 里。NcToPlc/PlcToNc 和 NC 轴链接；Status 在调用 ReadStatus() 后更新',
                    'members': ['PlcToNc', 'NcToPlc', 'ADS', 'Status', 'DriveAddress'], 'actions': ['ReadStatus()'],
                    'more': 'NcToPlc 的成员查 NCTOPLC_AXIS_REF（SetPos 位置指令、ActPos 位置反馈、PosDiff 跟随误差……），Status 查 ST_AxisStatus',
                    'simulation': '离线仿真默认没有跟随误差；要在 st_test 里模拟，先把 <轴变量>._fLagT 设为滞后时间（秒，如 0.01），超过 5 个单位时按跟随误差故障 16#4550 停轴'}
        near = [x.obj for (o, m), x in us.items() if not m and name.upper().replace('MC_', '') in o][:10]
        raise c.ToolError('NOT_FOUND', '没有收录：' + name, '相近：' + '、'.join(near) if near else '不带参数调用可列出全部')
    source = CAM_MANUAL if u.library != 'Tc2_MC2' else MANUAL
    if u.kind == 'DUT':
        h = u.header
        if h.get('kind') == 'ENUM':
            return {'name': u.obj, 'kind': '枚举', 'values': stsim_enum(u), 'source': source, **({'note': '手册没有给出数值，这里的数值只是按成员顺序编号；程序里写成员名，不要写数字'} if u.obj in ('MC_CamActivationMode', 'MC_CamScalingMode') else {})}
        return {'name': u.obj, 'kind': '结构', 'members': [{'name': v['name'], 'type': _type(v['type'])} for v in u.vars], 'source': source, 'installed_versions': [r['version'] for r in plclibs.installed(u.library) or []] or None,
                'verify': '成员取自在线手册，各库版本不同；用到不常见的成员时先用 plc_library_types(library="' + u.library + '", types=["' + u.obj + '"]) 让本机编译器核对'}
    about, note = ABOUT.get(u.obj, ('', ''))
    out = {'name': u.obj, 'kind': '函数' if u.header.get('kind') == 'FUNCTION' else '功能块', 'about': about, 'in_out': _pins(u, 'VAR_IN_OUT'), 'inputs': _pins(u, 'VAR_INPUT'), 'outputs': _pins(u, 'VAR_OUTPUT'),
           'example': _example(u), 'simulated_in_st_test': mc2.simulated(u), 'source': source}
    if source is CAM_MANUAL:
        out['library'], out['licence'] = u.library, 'TF5050 NC Camming'
    if note:
        out['note'] = note
    if u.obj in SINCE:
        lib, tc = SINCE[u.obj]
        out['needs_version'] = {k: v for k, v in (('library', lib), ('twincat', tc)) if v}
    if target:
        out['in_target'] = u.obj not in missing
    out['operate'] = next(t for n, _, t in where() if n == u.obj)
    enums = {_type(v['type']): stsim_enum(t) for v in u.vars if (t := us.get((_type(v['type']).upper(), ''))) is not None and t.header.get('kind') == 'ENUM' and t.obj != 'MC_AxisParameter'}
    if enums:
        out['enums'] = enums
    return out


def stsim_enum(u):
    p = stsim.Project()
    p.libs = {mc2.LIB, mc2.CAM}
    named = {n.upper(): n for n, _ in u.header['members']}
    return {named[k]: v for k, v in p.enum(u.obj).items()}


# ------------------------------------------------------------------ check of the calls
def _usage(model):
    """{BLOCK: [(unit, instance name, called)]} and the names of AXIS_REF variables."""
    used, axes, funcs = {}, [], {}
    names = {u.obj.upper(): u.obj for u in mc2.blocks()}
    for u in model.units.values():
        calls = {lint.show(n[2]).upper().split('.')[-1].split('[')[0] for s in lint.statements(u.code) for e in lint.exprs(s) for n in lint.walk(e) if n[0] == 'call'}
        for k in calls & set(names):
            funcs.setdefault(names[k], set()).add(u.label)
        for v in u.vars:
            t = v['type']
            while t[0] == 'array':
                t = t[3]
            n = t[2].upper().split('.')[-1] if t[0] == 'name' else ''
            if n == 'AXIS_REF' and v['scope'] not in ('VAR_IN_OUT', 'VAR_INPUT'):
                axes.append(f'{u.obj}.{v["name"]}')
            elif n.startswith('MC_') and u.header.get('kind') not in ('STRUCT', None) and (n in names or 'BLOCK' in str(model.lib_of(n))):
                everywhere = calls | {x for o in model.units.values() if o.obj == u.obj for x in {lint.show(n2[2]).upper().split('.')[-1].split('[')[0] for s in lint.statements(o.code) for e in lint.exprs(s)
                                                                                               for n2 in lint.walk(e) if n2[0] == 'call'}}
                used.setdefault(names.get(n, n), []).append((u.label, v['name'], v['name'].upper() in everywhere))
    return used, axes, funcs


def _called(s):
    return {lint.show(n[2]).upper().split('.')[-1].split('[')[0] for e in lint.exprs(s) for n in lint.walk(e) if n[0] == 'call'}


def _always(body):
    """Names that are called in every cycle, whichever way the conditions go."""
    out = set()
    for s in body:
        out |= _called(s)
        if s[0] == 'for':
            out |= _always(s[6])
        elif s[0] == 'if' and s[3] or s[0] == 'case' and s[4]:
            out |= set.intersection(*(_always(b) for b in lint.blocks(s)))
        if s[0] == 'return':
            break
    return out


@c.tool('mc_check', '检查工程里的运动控制代码：MC 指令的引脚名和类型是否正确、有没有漏接 Axis、功能块声明了却没有调用、只在条件分支里调用、轴有没有刷新状态，并列出用到了哪些 MC 指令、哪些没有用到。只读，不需要 XAE。', ('project',),
        params={'project': c.S('.plcproj（或 .sln/.tsproj）')}, group='project')
def mc_check(project):
    model, pp, _ = autofix.load(project)
    if mc2.LIB not in model.libs:
        return {'plcproj': pp, 'uses_library': False, 'result': 'NOT_RUN', 'next': '工程没有引用 Tc2_MC2；plc_library(action="add", name="Tc2_MC2")，或用 motion_template 一次生成'}
    used, axes, funcs = _usage(model)
    issues = [{'level': 'error', 'file': d['file'], 'object': d['object'], 'line': d['line'], 'message': d['message']} for d in model.compile()]
    for n, rows in used.items():
        issues += [{'level': 'warning', 'object': o, 'message': f'{v}（{n}）声明了但没有调用'} for o, v, called in rows if not called]
    pins = {u.obj: {v['name'] for v in mc2.pins(u, 'VAR_INPUT')} for u in mc2.blocks()}
    kind = {(o.split('.')[0], v.upper()): n for n, rows in used.items() for o, v, _ in rows if 'Execute' in pins.get(n, ())}
    for u in model.units.values():
        if u.skip or not u.code or getattr(u, 'library', None):
            continue
        some = {x for s in lint.statements(u.code) for x in _called(s)} - _always(u.code)
        issues += [{'level': 'warning', 'object': u.label, 'message': f'{v}（{kind[u.obj, v]}）只在条件分支里调用：条件不成立时它停在当时的状态，Busy 不会清除，Done 也收不到。改成每周期都调用，用 Execute 控制启动'} for v in sorted(some) if (u.obj, v) in kind]
    code = '\n'.join(u.impl_text for u in model.units.values())
    for u in model.units.values():
        if getattr(u, 'library', None):
            continue
        for i, line in enumerate(lint.st.clean(u.impl_text).split('\n'), 1):
            issues += [{'level': lv, 'object': u.label, 'line': i, 'message': msg} for pat, lv, msg in mc2.DOUBTFUL if re.search(pat, line)]
    if axes and not re.search(r'(?i)\.ReadStatus\s*\(|\bMC_ReadStatus\b', code + '\n'.join(u.decl_text for u in model.units.values())):
        issues.append({'level': 'warning', 'message': '没有调用 Axis.ReadStatus()，Axis.Status 不会更新'})
    if 'MC_TorqueControl' in used and 'MC_ReadDriveOperationMode' not in used:
        issues.append({'level': 'warning', 'message': '用了 MC_TorqueControl 但没有用 MC_ReadDriveOperationMode 确认模式；断开使能后驱动器可能仍在转矩模式'})
    have = {k for k, rows in used.items() if any(x[2] for x in rows)} | set(funcs)
    known = [u.obj for u in mc2.blocks()]
    return {'plcproj': pp, 'uses_library': True, 'result': 'FAIL' if any(i['level'] == 'error' for i in issues) else 'PASS', 'axes': axes, 'used': sorted(have), 'used_count': len(have),
            'not_used': [n for n in known if n not in have], 'issues': issues[:100], 'issue_count': len(issues), 'unchecked': model.unchecked()[:20], 'evidence': 'SOURCE_ONLY',
            'note': '离线检查，不是 TwinCAT 编译；轴有没有和 NC 链接用 nc_axis_link 查看'}


# ------------------------------------------------------------------ templates
@functools.lru_cache(maxsize=1)
def _data():
    out = {}
    text = (mc2.DATA / 'motion.st').read_text(encoding='utf-8')
    for m in re.finditer(r'^//== (\w+) (\w+) (\S+)\n(.*?)\n//--\n(.*?)(?=^//== |\Z)', text, re.S | re.M):
        out[m[2]] = (m[1], m[3], m[4] + '\n', m[5].strip('\n') + '\n' if m[5].strip() else '')
    return out


PARTS = {'nc': ('ST_McCmd', 'ST_NcCommand', 'ST_NcPar', 'ST_NcState', 'F_McResult', 'FB_NcAxisControl'), 'couple': ('ST_CoupleCommand', 'ST_CouplePar', 'FB_NcCoupling'), 'demo': ('FB_NcDemo',),
         'servo': ('E_ServoMode', 'E_ServoTrip', 'ST_PdoIn', 'ST_PdoOut', 'ST_ServoCommand', 'ST_ServoPar', 'ST_ServoState', 'GVL_Servo', 'F_StopVelocity', 'FB_MotionProfile', 'FB_ServoEnable', 'FB_ServoCia402',
                   'FB_ServoSim', 'PRG_Drive')}
TITLES = {'nc': '全部 MC 指令控制 NC 轴（含 CSP/CSV/CST 切换）', 'couple': '主从轴电子齿轮和相位', 'demo': '轴 1 自动演示', 'servo': '不经 NC，直接用 CiA402 过程数据做 CSP/CSV/CST，带仿真电机',
          'visu': '每条指令的操作画面、参数画面、轴状态画面', 'scope': 'Scope YT 图：位置指令与反馈、跟随误差、速度、转矩', 'test': '离线测试文件，供 st_test 运行'}


def objects(parts, axes):
    """{name: (kind, folder, declaration, implementation)} in the order they are written."""
    d, out = _data(), {}
    for p in ('nc', 'couple', 'demo', 'servo'):
        if p in parts:
            out.update({n: d[n] for n in PARTS[p]})
    q = "{attribute 'qualified_only'}\n"
    rng = range(1, axes + 1)
    if 'nc' in parts:
        out['GVL_Axis'] = ('GVL', 'GVLs/Motion', q + '// 每个变量和一根 NC 轴链接（nc_axis_link）\nVAR_GLOBAL\n' + ''.join(f'    stAxis{i}       : AXIS_REF;\n' for i in rng) + 'END_VAR\n', '')
    g = [f'    {n + str(i):<13} : {t};  // 轴 {i} {w}\n' for i in rng for n, t, w in (('stCmd', 'ST_NcCommand', '指令'), ('stPar', 'ST_NcPar', '参数'), ('stState', 'ST_NcState', '状态'))] if 'nc' in parts else []
    if 'couple' in parts:
        g += ['    stCoupleCmd   : ST_CoupleCommand;  // 耦合指令，轴 1 为主轴，轴 2 为从轴\n', '    stCouplePar   : ST_CouplePar;  // 耦合参数\n']
    if 'demo' in parts:
        g += ['    bDemoStart    : BOOL;  // 自动演示：启动（按钮）\n', '    bDemoStop     : BOOL;  // 自动演示：停止（按钮）\n', '    bDemoRunning  : BOOL;  // 自动演示：运行中\n',
              '    sDemoStep     : STRING(60);  // 自动演示：当前步骤\n']
    if 'servo' in parts:
        g += ['    stServoCmd    : ST_ServoCommand;  // CiA402：指令\n', '    stServoPar    : ST_ServoPar;  // CiA402：参数\n', '    stServoState  : ST_ServoState;  // CiA402：状态\n',
              '    bSimulation   : BOOL := TRUE;  // CiA402：TRUE 用仿真电机，FALSE 用实际驱动器\n', '    fSimLoad      : LREAL := 0.0;  // 仿真电机的外部负载（% 额定）\n',
              '    bSimFault     : BOOL;  // 仿真电机：触发一次故障（按钮）\n']
    out['GVL_Motion'] = ('GVL', 'GVLs/Motion', q + '// 画面和 Scope 使用的变量\nVAR_GLOBAL\n' + ''.join(g) + 'END_VAR\n', '')
    if 'nc' in parts:
        dec = ''.join(f'    fbAxis{i}       : FB_NcAxisControl;\n' for i in rng) + ('    fbCoupling    : FB_NcCoupling;\n' if 'couple' in parts else '') + ('    fbDemo        : FB_NcDemo;\n' if 'demo' in parts else '')
        body = ''
        if 'demo' in parts:
            body += ('fbDemo(bStart := GVL_Motion.bDemoStart, bStop := GVL_Motion.bDemoStop, stCmd := GVL_Motion.stCmd1, stPar := GVL_Motion.stPar1, stState := GVL_Motion.stState1);\n'
                     'GVL_Motion.bDemoRunning := fbDemo.bRunning;\nGVL_Motion.sDemoStep := fbDemo.sStep;\n')
        body += ''.join(f'fbAxis{i}(fCycle := fCycle, Axis := GVL_Axis.stAxis{i}, stCmd := GVL_Motion.stCmd{i}, stPar := GVL_Motion.stPar{i}, stState := GVL_Motion.stState{i});\n' for i in rng)
        if 'couple' in parts:
            body += 'fbCoupling(Master := GVL_Axis.stAxis1, Slave := GVL_Axis.stAxis2, stCmd := GVL_Motion.stCoupleCmd, stPar := GVL_Motion.stCouplePar);\n'
        out['PRG_Nc'] = ('PROGRAM', 'POUs/Motion/NC', f'// NC 方式：{axes} 根轴\nPROGRAM PRG_Nc\nVAR_INPUT\n    fCycle        : LREAL := 0.002;  // 任务周期（s）\nEND_VAR\nVAR\n{dec}END_VAR\n', body)
    calls = ''.join(f'{n}(fCycle := fCycle);\n' for p, n in (('nc', 'PRG_Nc'), ('servo', 'PRG_Drive')) if p in parts)
    out['PRG_Motion'] = ('PROGRAM', 'POUs/Motion', '// 运动控制入口，每个 PLC 周期调用一次\nPROGRAM PRG_Motion\nVAR\n    fbTaskIndex   : GETCURTASKINDEX;\n    fCycle        : LREAL := 0.002;  // 任务周期（s），运行时从任务读取\nEND_VAR\n',
                         'fbTaskIndex();\nfCycle := UDINT_TO_LREAL(TwinCAT_SystemInfoVarList._TaskInfo[fbTaskIndex.index].CycleTime) * 1.0E-7;\n\n' + calls)
    return out


# ---- pages
W, H = 1280, 860
BLUE, PALE, INPUT, OUTPUT = '#2F4B6E', '#F3F5F8', '#FFFFE1', '#EEF1F4'


def _comments(name):
    """[(member, type, comment)] of a structure of the template, in its order."""
    dec = _data()[name][2]
    return [(m[1], m[2].strip(), re.sub(r'（按钮）|（开关）|（按住）', '', m[3]).strip()) for m in re.finditer(r'^\s+(\w+)\s*:\s*([\w()]+)[^;]*;\s*//\s*(.*)$', dec, re.M)]


def _head(title, nav, here):
    els = [{'type': 'Rectangle', 'x': 0, 'y': 0, 'width': W, 'height': 44, 'fill_color': BLUE, 'frame_color': BLUE, 'text': title, 'text_color': '#FFFFFF', 'font_size': 18, 'bold': True}]
    for i, (n, t) in enumerate(nav):
        els.append({'type': 'Button', 'x': 10 + i * 156, 'y': 52, 'width': 150, 'height': 32, 'text': t, **({'button_color': '#BFD4EE'} if n == here else {'actions': [{'action': 'open_visu', 'visu': n}]})})
    return els


def _entry(x, y, label, var, kind, lw=150, vw=84, step=30):
    els = [{'type': 'Label', 'x': x, 'y': y, 'width': lw, 'height': 24, 'text': label, 'h_align': 'LEFT', 'font_size': 11}]
    if kind == 'BOOL':
        return els + [{'type': 'Button', 'x': x + lw + 4, 'y': y - 1, 'width': vw, 'height': 26, 'text': '开/关', 'font_size': 11, 'toggle_variable': var, 'color_variable': var, 'button_alarm_color': '#7FC97F'}]
    f = '%.3f' if kind == 'LREAL' else '%d'
    return els + [{'type': 'TextField', 'x': x + lw + 4, 'y': y - 1, 'width': vw, 'height': 26, 'text': f, 'text_variable': var, 'fill_color': INPUT, 'font_size': 11,
                   'actions': [{'action': 'write', 'input': 'Numpad', 'title': label[:60]}]}]


def _shown(x, y, label, var, kind, lw=110, vw=130):
    f = {'LREAL': '%.3f', 'STRING': '%s'}.get(kind.split('(')[0], '%d')
    return [{'type': 'Label', 'x': x, 'y': y, 'width': lw, 'height': 24, 'text': label, 'h_align': 'LEFT', 'font_size': 11},
            {'type': 'TextField', 'x': x + lw + 4, 'y': y - 1, 'width': vw, 'height': 26, 'text': f, 'text_variable': var, 'fill_color': OUTPUT, 'font_size': 11}]


def _lamp(x, y, label, var, color, w=96):
    return [{'type': 'Lamp', 'x': x, 'y': y, 'width': 22, 'height': 22, 'variable': var, 'style': color}, {'type': 'Label', 'x': x + 26, 'y': y, 'width': w - 28, 'height': 22, 'text': label, 'h_align': 'LEFT', 'font_size': 11}]


RED = {'bError', 'bDriveError', 'bIoInvalid', 'bSoftMin', 'bSoftMax', 'bFault', 'bTrip', 'bTorqueLock'}
SWITCH = {'Power', 'SetOverride', 'ExtGen', 'Torque', 'ReadPar', 'ReadBoolPar', 'GearInDyn'}      # stay on; everything else is a push button


def _frame(name, how):
    """Reusable page of one instruction: button, four lamps, error number."""
    var = {'tap_variable': 'stCmd.bExecute'} if how == 'tap' else {'toggle_variable': 'stCmd.bExecute'}
    els = [{'type': 'Rectangle', 'x': 0, 'y': 0, 'width': 300, 'height': 58, 'fill_color': PALE, 'frame_color': '#C5CCD6'},
           dict({'type': 'Button', 'x': 4, 'y': 4, 'width': 210, 'height': 26, 'text': '%s', 'text_variable': 'stCmd.sName', 'font_size': 10, 'color_variable': 'stCmd.bExecute', 'button_alarm_color': '#7FC97F'}, **var),
           {'type': 'TextField', 'x': 218, 'y': 4, 'width': 78, 'height': 26, 'text': '%d', 'text_variable': 'stCmd.nErrorId', 'fill_color': OUTPUT, 'font_size': 10}]
    for i, (m, t, col) in enumerate((('bDone', '完成', 'Green'), ('bBusy', '忙', 'Yellow'), ('bAborted', '中止', 'Blue'), ('bError', '错误', 'Red'))):
        els += _lamp(6 + i * 73, 33, t, 'stCmd.' + m, col, 72)
    return name, els, [{'name': 'stCmd', 'type': 'ST_McCmd', 'scope': 'VAR_IN_OUT'}]


def _state_frame():
    els = [{'type': 'Rectangle', 'x': 0, 'y': 0, 'width': 620, 'height': 700, 'fill_color': PALE, 'frame_color': '#C5CCD6'}]
    rows = _comments('ST_NcState')
    nums = [r for r in rows if r[1] != 'BOOL']
    lamps = [r for r in rows if r[1] == 'BOOL']
    label = lambda t: re.sub(r'^MC_\w+ 的结果：?', '', t) or t
    for i, (m, k, t) in enumerate(nums):
        t = {'fReadPos': 'MC 读到的位置', 'fReadVelo': 'MC 读到的速度', 'nReadError': 'MC 读到的错误号', 'fCalcAcc': '0.5 s 加速所需加速度'}.get(m, label(t))
        els += _shown(8 + (i % 2) * 306, 8 + (i // 2) * 30, t, 'stState.' + m, k, 150, 140)
    y = 8 + -(-len(nums) // 2) * 30 + 10
    for i, (m, k, t) in enumerate(lamps):
        t = {'bTorqueLock': '转矩模式锁定', 'bStatusValid': '状态数据有效', 'bLagMonitor': '跟随误差监视'}.get(m, label(t))
        els += _lamp(10 + (i % 4) * 152, y + (i // 4) * 28, t, 'stState.' + m, 'Red' if m in RED else 'Green', 148)
    return 'VF_AxisState', els, [{'name': 'stState', 'type': 'ST_NcState', 'scope': 'VAR_IN_OUT'}]


def _page_specs(parts, axes):
    """[(name, elements, interface)] in an order in which every frame exists before it is used."""
    nav = [x for i in range(1, axes + 1) for x in ((f'Visu_Axis{i}', f'轴 {i} 指令'), (f'Visu_Axis{i}_State', f'轴 {i} 参数和状态'))] if 'nc' in parts else []
    nav += [('Visu_Couple', '耦合和演示')] if {'couple', 'demo'} & set(parts) else []
    nav += [('Visu_Drive', 'CSP/CSV/CST 直接控制')] if 'servo' in parts else []
    nav += [('Visu_McList', '指令总表')] if 'nc' in parts else []
    if len(nav) > 8:
        nav = [n for n in nav if not n[0].endswith('_State')]
        nav = nav[:7] + nav[-1:] if len(nav) > 8 else nav
    out = []
    if 'nc' in parts:
        cmds = re.findall(r"^\s+(\w+)\s*:\s*ST_McCmd", _data()['ST_NcCommand'][2], re.M)
        out += [_frame('VF_McButton', 'tap'), _frame('VF_McSwitch', 'toggle'), _state_frame()]
        for i in range(1, axes + 1):
            els = _head(f'轴 {i}：MC 指令', nav, f'Visu_Axis{i}')
            for n, k in enumerate(cmds):
                els.append({'type': 'Frame', 'x': 14 + (n % 4) * 314, 'y': 96 + (n // 4) * 66, 'width': 300, 'height': 58, 'visu': 'VF_McSwitch' if k in SWITCH else 'VF_McButton', 'params': {'stCmd': f'GVL_Motion.stCmd{i}.{k}'}})
            y = 96 + -(-len(cmds) // 4) * 66 + 8
            els.append({'type': 'GroupBox', 'x': 8, 'y': y, 'width': W - 16, 'height': 150, 'text': '运行状态'})
            st = [('sMotionState', '运动状态', 'STRING'), ('sDriveMode', '驱动器模式', 'STRING'), ('fSetPos', '位置指令', 'LREAL'), ('fActPos', '位置反馈', 'LREAL'), ('fPosDiff', '跟随误差', 'LREAL'),
                  ('fSetVelo', '速度指令', 'LREAL'), ('fActVelo', '速度反馈', 'LREAL'), ('fActTorque', '转矩反馈', 'LREAL'), ('nErrorId', '轴错误号', 'UDINT')]
            for n, (m, t, k) in enumerate(st):
                els += _shown(20 + (n % 4) * 310, y + 24 + (n // 4) * 32, t, f'GVL_Motion.stState{i}.{m}', k, 90, 190)
            for n, (m, t) in enumerate((('bPowerOn', '已使能'), ('bReady', '可以运动'), ('bMoving', '运动中'), ('bInTarget', '到位'), ('bHomed', '已回零'), ('bCoupled', '已耦合'), ('bError', '故障'), ('bTorqueLock', '转矩锁定'))):
                els += _lamp(20 + n * 152, y + 120, t, f'GVL_Motion.stState{i}.{m}', 'Red' if m in RED else 'Green', 148)
            out.append((f'Visu_Axis{i}', els, None))
            els = _head(f'轴 {i}：参数和状态', nav, f'Visu_Axis{i}_State')
            els.append({'type': 'GroupBox', 'x': 8, 'y': 94, 'width': 632, 'height': 720, 'text': '指令参数'})
            short = lambda t: re.split(r'[，：:。（(]', t)[0]
            named = {'nDirection': '方向 1正 2最短 3反 4当前', 'nBufferMode': '缓冲模式 0～5', 'nHomeMode': '回零方式 0～3', 'nJogMode': '点动方式 0～3', 'bSetPosRel': '位置设定为相对', 'fSetPos': '位置设定值',
                     'fExtAmplitude': '正弦给定峰峰值', 'fExtPeriod': '正弦给定周期 s', 'fMaxLag': '跟随误差上限', 'bLagMonitor': '跟随误差监视', 'bProbeWindow': '探针窗口有效', 'fTorque': 'CST 目标转矩 %', 'fTorqueRamp': 'CST 转矩变化率 %/s',
                     'fOverride': '速度倍率 %', 'fCalcAcc': '', 'fVelocity': '速度', 'fEndVelocity': '连续运动的末速度'}
            for n, (m, k, t) in enumerate(_comments('ST_NcPar')):
                els += _entry(20 + (n // 22) * 310, 120 + (n % 22) * 31, named.get(m, short(t)), f'GVL_Motion.stPar{i}.{m}', k, 180, 110)
            els.append({'type': 'Frame', 'x': 650, 'y': 100, 'width': 620, 'height': 700, 'visu': 'VF_AxisState', 'params': {'stState': f'GVL_Motion.stState{i}'}})
            out.append((f'Visu_Axis{i}_State', els, None))
    if {'couple', 'demo'} & set(parts):
        els, y = _head('耦合和自动演示', nav, 'Visu_Couple'), 100
        if 'couple' in parts:
            els.append({'type': 'GroupBox', 'x': 8, 'y': y, 'width': W - 16, 'height': 330, 'text': '主从耦合：轴 1 为主轴，轴 2 为从轴'})
            for n, k in enumerate(re.findall(r"^\s+(\w+)\s*:\s*ST_McCmd", _data()['ST_CoupleCommand'][2], re.M)):
                els.append({'type': 'Frame', 'x': 20 + (n % 3) * 314, 'y': y + 26 + (n // 3) * 66, 'width': 300, 'height': 58, 'visu': 'VF_McSwitch' if k in SWITCH else 'VF_McButton', 'params': {'stCmd': f'GVL_Motion.stCoupleCmd.{k}'}})
            for n, (m, k, t) in enumerate(_comments('ST_CouplePar')):
                els += _entry(20 + (n % 3) * 314, y + 170 + (n // 3) * 32, re.split(r'[，（]', t)[0], f'GVL_Motion.stCouplePar.{m}', k, 160, 110)
            for n, i in enumerate((1, 2)):
                els += _shown(20 + n * 314, y + 278, f'轴 {i} 位置', f'GVL_Motion.stState{i}.fActPos', 'LREAL', 90, 190)
            y += 350
        if 'demo' in parts:
            els.append({'type': 'GroupBox', 'x': 8, 'y': y, 'width': W - 16, 'height': 110, 'text': '自动演示：轴 1 会运动'})
            els += [{'type': 'Button', 'x': 20, 'y': y + 34, 'width': 140, 'height': 44, 'text': '启动演示', 'tap_variable': 'GVL_Motion.bDemoStart'}, {'type': 'Button', 'x': 170, 'y': y + 34, 'width': 140, 'height': 44, 'text': '停止演示', 'tap_variable': 'GVL_Motion.bDemoStop'}]
            els += _lamp(330, y + 45, '运行中', 'GVL_Motion.bDemoRunning', 'Green') + _shown(440, y + 45, '当前步骤', 'GVL_Motion.sDemoStep', 'STRING', 80, 420)
        out.append(('Visu_Couple', els, None))
    if 'servo' in parts:
        els = _head('CiA402 直接控制：CSP / CSV / CST', nav, 'Visu_Drive')
        els.append({'type': 'GroupBox', 'x': 8, 'y': 94, 'width': 400, 'height': 330, 'text': '指令'})
        hold = {'bEnable', 'bRunVelo', 'bRunTorque'}
        for n, (m, k, t) in enumerate(_comments('ST_ServoCommand')):
            v = f'GVL_Motion.stServoCmd.{m}'
            els.append({'type': 'Button', 'x': 20 + (n % 2) * 192, 'y': 120 + (n // 2) * 40, 'width': 184, 'height': 34, 'text': re.split('（', t)[0], 'font_size': 11, 'color_variable': v, 'button_alarm_color': '#7FC97F',
                        ('toggle_variable' if m in hold else 'tap_variable'): v})
        els.append({'type': 'GroupBox', 'x': 8, 'y': 434, 'width': 400, 'height': 130, 'text': '仿真电机'})
        els += [{'type': 'Button', 'x': 20, 'y': 462, 'width': 184, 'height': 34, 'text': '使用仿真电机', 'font_size': 11, 'toggle_variable': 'GVL_Motion.bSimulation', 'color_variable': 'GVL_Motion.bSimulation', 'button_alarm_color': '#7FC97F'},
                {'type': 'Button', 'x': 212, 'y': 462, 'width': 184, 'height': 34, 'text': '触发仿真故障', 'font_size': 11, 'tap_variable': 'GVL_Motion.bSimFault'}]
        els += _entry(20, 510, '仿真负载 %', 'GVL_Motion.fSimLoad', 'LREAL', 180, 110)
        els.append({'type': 'GroupBox', 'x': 418, 'y': 94, 'width': 430, 'height': 680, 'text': '参数'})
        for n, (m, k, t) in enumerate(_comments('ST_ServoPar')):
            els += _entry(430, 120 + n * 31, {'fCountsPerUnit': '每度脉冲数（按手册）', 'fVeloScale': '驱动器速度单位倍数（按手册）'}.get(m, t), f'GVL_Motion.stServoPar.{m}', k, 280, 120)
        els.append({'type': 'GroupBox', 'x': 858, 'y': 94, 'width': 414, 'height': 680, 'text': '状态'})
        rows = _comments('ST_ServoState')
        for n, (m, k, t) in enumerate([r for r in rows if r[1] != 'BOOL']):
            els += _shown(870, 120 + n * 31, t, f'GVL_Motion.stServoState.{m}', k, 170, 210)
        n0 = 120 + sum(r[1] != 'BOOL' for r in rows) * 31 + 10
        for n, (m, k, t) in enumerate([r for r in rows if r[1] == 'BOOL']):
            els += _lamp(870 + (n % 2) * 200, n0 + (n // 2) * 28, {'bLimited': '限制起作用', 'bTrip': 'PLC 已切断', 'bModeOk': '模式已确认'}.get(m, t), f'GVL_Motion.stServoState.{m}', 'Red' if m in RED else 'Green', 196)
        out.append(('Visu_Drive', els, None))
    if 'nc' in parts:
        out.append(_list_page(nav, parts))
    return out


# Blocks that get no control on a page, and why. Shown on the overview page instead of a button.
NO_BUTTON = {'MC_CamTableSelect': '未放按钮：要先有凸轮表，用 plc_snippet cam_coupling 生成', 'MC_CamIn': '未放按钮：用 plc_snippet cam_coupling 生成', 'MC_CamOut': '未放按钮：用 plc_snippet cam_coupling 生成', 'MC_CamExchange': '未放按钮：换表时机由工艺程序决定', 'MC_CamScaling': '未放按钮：运动中改比例会跳变', 'MC_CamInfo': '未放按钮：在程序里读取', 'MC_WriteParameterPersistent': '禁用：改写并保存轴参数，由授权人员在 XAE 中改', 'MC_WriteBoolParameterPersistent': '禁用：改写并保存轴参数，由授权人员在 XAE 中改', 'MC_ReadAxisComponents': '未放入：引脚名要在库管理器中核对',
             'MC_SelectControlLoop': '禁用：维护功能，轴上要先配好多个控制器', 'MC_ExtSetPointGenFeedWithTorque': '由程序每周期调用，不做按钮；引脚名待核对', 'MC_BacklashCompensation': '禁用：维护功能，先在轴参数中打开位置修正',
             'MC_TableBasedPositionCompensation': '禁用：维护功能，需要实测的误差表', 'MC_PositionCorrectionLimiter': '由程序每周期调用，不做按钮', 'MC_OverrideFilter': '由程序每周期调用，不做按钮（接模拟旋钮）',
             'MC_ConvertIncPosToPos': '计算用，在程序中按需调用', 'MC_ConvertPosToIncPos': '计算用，在程序中按需调用', 'MC_SetAcceptBlockedDriveSignal': '禁用：会让 NC 不报驱动器闭锁，只供审查',
             'MC_SetEncoderScalingFactor': '禁用：改变全部位置换算，由授权人员停机处理', 'MC_WriteNcIoOutput': '禁用：直接写驱动器过程数据', 'MC_ReadNcIoInput': '需要 3.1.4024.73 以上，4024.53 没有',
             'MC_ReadStopInfo': '需要 3.1.4024.79 以上，4024.53 没有', 'MC_ReinitializeEncoder': '禁用，且需要 3.1.4024.79 以上', 'MC_GearInMultiMaster': '未放入：需要 3 根以上的轴，用 mc_reference 看调用示例'}
QUERY = re.compile(r'MC_Read|MC_Convert|MC_Calc|MC_OverrideFilter')
CARE = {'MC_SetPosition', 'MC_Home', 'MC_WriteParameter', 'MC_WriteBoolParameter', 'MC_TorqueControl', 'MC_WriteDriveOperationMode', 'MC_ExtSetPointGenEnable'}


def where(parts=('nc', 'couple')):
    """[(block, kind, page and control, or the reason why there is none)] for every block of the library."""
    names = {}
    for page, src in (('Visu_Axis1', 'ST_NcCommand'), ('Visu_Couple', 'ST_CoupleCommand')):
        for k, n in re.findall(r"^\s+(\w+)\s*:\s*ST_McCmd\s*:=\s*\(sName := '([^']+)'", _data()[src][2], re.M):
            names.setdefault(re.split(r'[ (]', n)[0], (page, k))
    names.update({'MC_ExtSetPointGenEnable': ('Visu_Axis1', 'ExtGen'), 'MC_ExtSetPointGenDisable': ('Visu_Axis1', 'ExtGen'), 'MC_ExtSetPointGenFeed': ('Visu_Axis1', 'ExtGen'), 'MC_WriteDriveOperationMode': ('Visu_Axis1', 'ModeCsp / ModeCsv')})
    out = []
    for u in mc2.blocks():
        kind = '查询/计算' if QUERY.match(u.obj) else '维护' if NO_BUTTON.get(u.obj, '').startswith('禁用') else '控制'
        if u.obj in names:
            page, k = names[u.obj]
            out.append((u.obj, kind, f'{page}：{k}' + ('（需授权）' if u.obj in CARE else '') if page != 'Visu_Couple' or 'couple' in parts else '未放入：生成时加 couple（需要两根轴）'))
        else:
            out.append((u.obj, kind, NO_BUTTON.get(u.obj) or 'Visu_Axis1_State：参数和状态页'))
    return out


def _list_page(nav, parts):
    els, rows = _head('MC 指令总表：在哪里操作，或为什么没有按钮', nav, 'Visu_McList'), where(parts)
    half = -(-len(rows) // 2)
    for i, (n, kind, text) in enumerate(rows):
        x, y = 8 + (i // half) * 636, 94 + (i % half) * 25
        off = not text.startswith('Visu_')
        for dx, w, t in ((0, 232, n), (232, 72, kind), (304, 324, text)):
            els.append({'type': 'Rectangle', 'x': x + dx, 'y': y, 'width': w, 'height': 25, 'text': t, 'h_align': 'LEFT', 'font_size': 10, 'fill_color': '#ECEDEF' if off else '#FFFFFF', 'frame_color': '#C5CCD6', **({'text_color': '#5A6068'} if off else {})})
    return 'Visu_McList', els, None


def _charts(parts, axes):
    """Set value and actual value in one chart, so that the difference can be seen directly."""
    out = []
    pair = lambda src, t: [{'name': f'{t} 位置：指令与反馈', 'signals': [{'symbol': src + '.fSetPos', 'name': '位置指令'}, {'symbol': src + '.fActPos', 'name': '位置反馈'}]},
                           {'name': f'{t} 跟随误差', 'signals': [{'symbol': src + '.fPosDiff', 'name': '跟随误差'}]},
                           {'name': f'{t} 速度', 'signals': [{'symbol': src + '.fSetVelo', 'name': '速度指令'}, {'symbol': src + '.fActVelo', 'name': '速度反馈'}]},
                           {'name': f'{t} 转矩', 'signals': [{'symbol': src + '.fSetTorque', 'name': '转矩指令'}, {'symbol': src + '.fActTorque', 'name': '转矩反馈'}]}]
    if 'nc' in parts:
        out += [('Scope_Axis' + str(i), pair(f'GVL_Motion.stState{i}', f'轴 {i}')) for i in range(1, axes + 1)]
    if 'servo' in parts:
        out.append(('Scope_Drive', pair('GVL_Motion.stServoState', 'CiA402')))
    return out


def _test_nc():
    s = lambda set_=None, cycles=1, expect=None, **k: dict({'set': set_ or {}, 'cycles': cycles, 'expect': expect or {}}, **k)
    x = lambda n: f'GVL_Motion.stCmd1.{n}.'
    p, st = 'GVL_Motion.stPar1.', 'GVL_Motion.stState1.'
    on = s({x('Power') + 'bExecute': True}, 10, {st + 'bPowerOn': True, st + 'bReady': True})
    fast = {p + 'fVelocity': 500.0, p + 'fAcc': 5000.0, p + 'fDec': 5000.0}
    return {'program': 'PRG_Motion', 'cycle_ms': 2, 'cases': [
        {'id': '01', 'title': '没有使能时定位报错', 'steps': [s({x('MoveAbs') + 'bExecute': True}, 5, {x('MoveAbs') + 'bError': True, st + 'fActPos': 0.0})]},
        {'id': '02', 'title': '绝对定位、相对定位', 'steps': [on, s({**fast, p + 'fPosition': 90.0, x('MoveAbs') + 'bExecute': True}, 200, {x('MoveAbs') + 'bDone': True, st + 'fActPos': 90.0}, tolerance=0.001),
                                                       s({p + 'fDistance': -30.0, x('MoveRel') + 'bExecute': True}, 200, {x('MoveRel') + 'bDone': True, st + 'fActPos': 60.0}, tolerance=0.001)]},
        {'id': '03', 'title': '速度运行，再用 MC_Halt 停止', 'steps': [on, s({**fast, x('MoveVelo') + 'bExecute': True}, 100, {x('MoveVelo') + 'bDone': True, st + 'fActVelo': 500.0}, tolerance=0.001),
                                                            s({x('MoveVelo') + 'bExecute': False, x('Halt') + 'bExecute': True}, 100, {x('Halt') + 'bDone': True, x('MoveVelo') + 'bAborted': True, st + 'fActVelo': 0.0})]},
        {'id': '04', 'title': 'MC_Stop 按住时锁住轴', 'steps': [on, s({x('Stop') + 'bExecute': True}, 20), s({x('MoveAbs') + 'bExecute': True}, 5, {x('MoveAbs') + 'bError': True}),
                                                       s({x('Stop') + 'bExecute': False, x('MoveAbs') + 'bExecute': False}, 5), s({**fast, x('MoveAbs') + 'bExecute': True}, 5, {x('MoveAbs') + 'bBusy': True})]},
        {'id': '05', 'title': '切换 CSV、CSP，读回模式', 'steps': [on, s({x('ModeCsv') + 'bExecute': True}, 12, {st + 'sDriveMode': 'CSV velocity'}), s({x('ModeCsv') + 'bExecute': False}, 3),
                                                        s({x('ModeCsp') + 'bExecute': True}, 12, {st + 'sDriveMode': 'CSP position'})]},
        {'id': '06', 'title': 'CST 转矩，断开使能后锁定，切回后才能再使能', 'steps': [on, s({p + 'fTorqueRamp': 100.0, x('Torque') + 'bExecute': True}, 100, {st + 'sDriveMode': 'CST torque', st + 'fActTorque': 5.0}, tolerance=0.01),
                                                                      s({x('Torque') + 'bExecute': False, x('Power') + 'bExecute': False}, 10, {st + 'bTorqueLock': True}), s({x('Power') + 'bExecute': True}, 10, {st + 'bPowerOn': False}),
                                                                      s({x('ModeCsp') + 'bExecute': True}, 20, {st + 'bTorqueLock': False, st + 'bPowerOn': True})]}]}


def _test_servo(program='PRG_Motion'):
    """With NC in the project PRG_Drive is run alone: the idle NC blocks take most of the time and motion_nc covers them."""
    s = lambda set_=None, cycles=1, expect=None, **k: dict({'set': set_ or {}, 'cycles': cycles, 'expect': expect or {}}, **k)
    x, st, p = 'GVL_Motion.stServoCmd.', 'GVL_Motion.stServoState.', 'GVL_Motion.stServoPar.'
    on = s({x + 'bEnable': True}, 50, {st + 'bOperational': True, st + 'bModeOk': True})
    return {'program': program, 'cycle_ms': 2, 'cases': [
        {'id': '01', 'title': 'CSP 绝对定位', 'steps': [on, s({x + 'bMoveAbs': True, p + 'fPosition': 90.0}, 400, {st + 'fActPos': 90.0, st + 'bInPosition': True}, tolerance=0.05)]},
        {'id': '02', 'title': 'CSV 速度运行', 'steps': [on, s({x + 'bModeCsv': True}, 50, {st + 'sMode': 'CSV velocity', st + 'bModeOk': True}), s({x + 'bModeCsv': False, x + 'bRunVelo': True}, 300, {st + 'fActVelo': 180.0}, tolerance=2.0)]},
        {'id': '03', 'title': 'CST 转矩输出，停止时转到 CSV 减速', 'steps': [on, s({x + 'bModeCst': True}, 50, {st + 'sMode': 'CST torque', st + 'bModeOk': True}), s({x + 'bModeCst': False, x + 'bRunTorque': True}, 200, {st + 'fActTorque': 3.0}, tolerance=0.2),
                                                                  s({x + 'bHalt': True}, 300, {st + 'sMode': 'CSV velocity', st + 'fActVelo': 0.0}, tolerance=1.0)]},
        {'id': '04', 'title': '驱动器故障时切断使能，复位后不会自己启动', 'steps': [on, s({'GVL_Motion.bSimFault': True}, 5, {st + 'bFault': True, st + 'bTrip': True, x + 'bEnable': False}),
                                                                 s({'GVL_Motion.bSimFault': False, x + 'bReset': True}, 100, {st + 'bFault': False, st + 'bTrip': False, st + 'bOperational': False})]}]}


@c.tool('motion_template', '一次生成完整的电机控制工程内容，写入工作区 PLC 工程：nc 全部常用 MC 指令控制 NC 轴（使能、复位、回零、点动、绝对/相对/追加/模数定位、速度、连续、停止、叠加、倍率、外部给定、CSP/CSV/CST 模式、参数、探针）；'
        'couple 主从耦合；demo 自动演示；servo 不经 NC 的 CiA402 CSP/CSV/CST（带仿真电机）；visu 每条指令的操作画面和轴状态画面；scope 位置指令与位置反馈等 YT 曲线；test 离线测试。自动加库、在 MAIN 中调用，写之前先离线检查。', ('project',),
        params={'project': WPROJECT, 'parts': c.A(c.S('部分', enum=tuple(TITLES)), '要生成的部分，默认全部（一根轴时没有 couple）', 7), 'axes': c.I('NC 轴数，默认 1；couple 需要至少 2', 1, 8),
                'call_from': c.S('在哪个程序末尾调用 PRG_Motion，默认 MAIN；给空字符串表示不加', 63, min_len=0), 'overwrite': c.B('同名对象已存在时覆盖'), 'dry_run': c.B('只检查并列出要写的对象，不写')}, group='workspace', readonly=False)
def motion_template(project, parts=None, axes=None, call_from='MAIN', overwrite=False, dry_run=False):
    workspace.need_ws(project)
    pp = find_plcproj(project)
    workspace.need_ws(pp)
    axes = axes or (2 if parts and 'couple' in parts else 1)
    parts = list(dict.fromkeys(parts or [p for p in TITLES if p != 'couple' or axes > 1]))
    if 'couple' in parts and axes < 2:
        raise c.ToolError('INVALID_ARGS', 'couple 需要至少 2 根轴', '给 axes=2')
    if {'couple', 'demo'} & set(parts) and 'nc' not in parts:
        raise c.ToolError('INVALID_ARGS', 'couple 和 demo 需要同时选 nc')
    if not {'nc', 'servo'} & set(parts):
        raise c.ToolError('INVALID_ARGS', 'nc 和 servo 至少选一个')
    objs = objects(parts, axes)
    model, _, texts = autofix.load(pp)
    ws = '/'.join(pp.split('/')[:2])
    specs = _page_specs(parts, axes) if 'visu' in parts else []
    charts = _charts(parts, axes) if 'scope' in parts else []
    tests = {f'{ws}/tests/{n}.json': t() for n, p, t in (('motion_nc', 'nc', _test_nc), ('motion_servo', 'servo', lambda: _test_servo('PRG_Drive' if 'nc' in parts else 'PRG_Motion'))) if 'test' in parts and p in parts}
    names = workspace._project_names(pp)[1]
    out_files = [f'{ws}/Scope/{n}.tcscopex' for n, _ in charts] + list(tests)
    kinds = fs.TYPES | {'.json'}
    clash = [n for n in [*objs, *(s[0] for s in specs)] if n.upper() in names] + [f for f in out_files if fs.resolve(f, must_exist=False, kinds=kinds)[1].exists()]
    if clash and not overwrite and not dry_run:
        raise c.ToolError('OBJECT_EXISTS', '已经存在：' + '、'.join(clash[:20]), '确认可以替换后用 overwrite=true，或换一个工作副本')
    if clash and dry_run:
        return {'dry_run': True, 'plcproj': pp, 'objects': list(objs), 'visus': [x[0] for x in specs], 'files': out_files, 'existing': clash, 'next': '这些已经存在；确认是以前由本工具生成的再用 overwrite=true'}
    # the caller: only its last line changes
    caller = model.units.get(((call_from or '').upper(), ''))
    note = None
    if call_from and (caller is None or caller.lang != 'ST' or caller.header.get('kind') != 'PROGRAM'):
        note, caller = f'没有找到 ST 程序 {call_from}，PRG_Motion 还没有被调用；请在任务中的程序里加一行 PRG_Motion();', None
    called = any(re.search(r'(?i)\bPRG_Motion\s*\(', lint.st.clean(u.impl_text)) for u in model.units.values() if u.obj.upper() != 'PRG_MOTION')
    # everything is checked before the first file is written
    before = {autofix.key(d) for d in model.compile()}
    libs = [n for n, need in (('Tc2_Standard', True), ('Tc2_System', True), ('Tc2_MC2', 'nc' in parts)) if need and n.upper() not in model.libs]
    model.libs |= {n.upper() for n in libs}
    for n, (kind, folder, dec, impl) in objs.items():
        model.add(workspace.make(kind, n, declaration=dec, **({'implementation': impl} if impl else {}))[2], n)
    if caller is not None and not called:
        caller.impl_text = caller.impl_text.rstrip() + '\n\nPRG_Motion();\n'
        caller.reset()
    bad = [d for d in model.compile() if autofix.key(d) not in before]
    if bad:
        raise c.ToolError('CHECK_FAILED', f'放进这个工程后有 {len(bad)} 处错误，没有写文件', '多半是工程里已有同名但不同的类型；看 problems',
                          problems=[f'{d["object"]}:{d["line"]} {d["message"]}' for d in bad[:20]])
    plan = {'plcproj': pp, 'parts': {p: TITLES[p] for p in parts}, 'axes': axes if 'nc' in parts else 0, 'libraries_added': libs, 'objects': list(objs), 'visus': [s[0] for s in specs], 'files': out_files,
            'called_from': call_from if caller is not None and not called else None, 'existing': clash}
    if dry_run:
        return dict(plan, dry_run=True)
    for n in libs:
        workspace.library(pp, 'add', n)
    for n, (kind, folder, dec, impl) in objs.items():
        workspace.write_object(pp, kind, n, folder=folder.replace('/', '\\'), overwrite=overwrite, declaration=dec, **({'implementation': impl} if impl else {}))
    if caller is not None and not called:
        workspace.update_code(str(caller.file), implementation=caller.impl_text)
    for n, els, iface in specs:
        pages.visu_write(pp, n, els, interface=iface, folder='VISUs\\Motion', overwrite=overwrite)
    mine = {x[0] for x in specs}
    problems = [f'{i.get("visu")}：{i["message"]}' for i in pages.visu_check(pp)['issues'] if i.get('visu') in mine and i['level'] != 'info'] if specs else []
    if specs:
        first = next(n for n, _, i in specs if not i)
        x = pages.Ctx(pp)
        if ((pages._manager(x) or {}).get('start_visu') or 'VF_').startswith('VF_') or 'nc' in parts and overwrite:
            pages.visu_manager(pp, start_visu=first)
    cyc = next((t['cycle_ms'] for t in model.tasks), 2)
    for n, ch in charts:
        system.scope_create(pp, n, ch, overwrite=overwrite)
    for f, t in tests.items():
        path = fs.resolve(f, must_exist=False, kinds=kinds)[1]
        fs.save(f, json.dumps(t, ensure_ascii=False, indent=1) + '\n', {'encoding': 'utf-8', 'bom': False, 'newline': '\n'}, create=not path.exists(), kinds=kinds)
    workspace.touched()
    steps = ['mc_check 核对 MC 指令', *(f'st_test(project, "{f}") 离线运行' for f in tests), 'visu_preview 看画面', 'xae_open → xae_build 编译']
    if 'nc' in parts:
        steps.append('nc_add_axis 新建 NC 轴 → nc_axis_link 把 GVL_Axis.stAxis1 和驱动器链接上')
    if 'servo' in parts:
        if cyc > 2:
            steps.append(f'任务周期现在是 {cyc:g} ms；CSP/CSV/CST 建议 2 ms 以内：tc_task_set(task, cycle_ms=2)，并与驱动器的同步周期一致')
        steps.append('servo 用实际驱动器时：把 GVL_Servo 的变量用 xae_link 链接到驱动器 PDO，按手册改 ST_ServoPar 的每度脉冲数、速度单位和限值，再把 bSimulation 改为 FALSE。同一台驱动器只能选 nc 或 servo 一种方式')
    return dict(plan, visu_problems=problems, task_cycle_ms=cyc, note=note, evidence='SOURCE_ONLY', unverified=UNVERIFIED, next=steps)


# ------------------------------------------------------------------ axis links
def _find_var(plc, member, side):
    """Full path of one AXIS_REF side in the process image. The path is looked up directly; the tree is only listed when that finds nothing."""
    inst = f'TIPC^{plc["name"]}^{plc["name"]} Instance'
    names = list(dict.fromkeys([*mapping.tasks(), 'PlcTask']))
    ask = [f'{inst}^{t} {side}^{member}' for t in names]
    hit = mapping.exists([inst, *ask])
    found = [hit[p] for p in ask if hit[p]]
    if found:
        return found[0]
    if not hit[inst]:
        raise c.ToolError('OBJECT_NOT_FOUND', f'没有找到 {inst}', 'PLC 工程要先 xae_build 编译一次，链接用的变量才会出现')
    return next((f'{path}^{n}' for path, ns in _images(plc) if path.lower().endswith(side.lower()) for n in ns if n.lower() == member.lower()), None)


def _find_vars(plc, wanted):
    """{(member, side): full path or None}, asked in one request instead of one for each variable."""
    inst = f'TIPC^{plc["name"]}^{plc["name"]} Instance'
    names = list(dict.fromkeys([*mapping.tasks(), 'PlcTask']))
    hit = {}
    for n in range(0, len(wanted), 100):
        hit.update(mapping.exists([f'{inst}^{t} {side}^{m}' for m, side in wanted[n:n + 100] for t in names]))
    out = {(m, side): next((hit[p] for t in names for p in [f'{inst}^{t} {side}^{m}'] if hit[p]), None) for m, side in wanted}
    if not all(out.values()):                              # listed once, and only when something was not found by its path
        if not mapping.exists([inst])[inst]:
            raise c.ToolError('OBJECT_NOT_FOUND', f'没有找到 {inst}', 'PLC 工程要先 xae_build 编译一次，链接用的变量才会出现')
        seen = {(n.lower(), path.rsplit(' ', 1)[-1].lower()): f'{path}^{n}' for path, ns in reversed(_images(plc)) for n in ns}
        out = {(m, side): p or seen.get((m.lower(), side.lower())) for (m, side), p in out.items()}
    return out


def _images(plc):
    """[(path of the process image, names)] of a PLC instance."""
    inst = f'TIPC^{plc["name"]}^{plc["name"]} Instance'
    kids = eng._children(inst)
    if not kids:
        raise c.ToolError('OBJECT_NOT_FOUND', f'没有找到 {inst}', 'PLC 工程要先 xae_build 编译一次，链接用的变量才会出现')
    return [(f'{inst}^{k["name"]}', [x['name'] for x in eng._children(f'{inst}^{k["name"]}') or []]) for k in kids if re.search(r'(?i) (inputs|outputs)$', k['name'])]


@c.tool('nc_axis_link', '把一根 NC 轴接好：轴 ↔ PLC 的 AXIS_REF 变量（两个方向各一条链接），以及轴 ↔ EtherCAT 驱动器。写完读回映射逐条核对。只给 axis 时只查看这根轴现在的链接。PLC 要先编译过，变量才会出现。', ('axis',),
        params={'axis': c.S('NC 轴名，如 Axis 1，或完整路径 TINC^NC-Task 1 SAF^Axes^Axis 1', 300), 'plc_variable': c.S('PLC 中的 AXIS_REF 变量，如 GVL_Axis.stAxis1', 240, pattern=r'[A-Za-z_]\w*(\.\w+|\[\d+\])+'),
                'drive': c.S('驱动器的 IO 路径，如 TIID^Device 1 (EtherCAT)^Drive 1 (EL7211)；CiA402 伺服给驱动器盒子的路径', 400), 'drive_type': c.S('CiA402（CoE）驱动器给 CANopen-DS402，倍福 AX5000（SoE）给 Sercos，其他省略', enum=('CANopen-DS402', 'Sercos')),
                'channel': c.I('多轴驱动器的通道，从 0 开始', 0, 15), 'plc': c.S('PLC 名称，只有一个时可省略', 63)}, group='automation', readonly=False)
def nc_axis_link(axis, plc_variable=None, drive=None, drive_type=None, channel=None, plc=None):
    eng._need_open()
    if drive is None and (drive_type is not None or channel is not None):
        raise c.ToolError('INVALID_ARGS', 'drive_type 和 channel 要和 drive 一起给')
    if '^' in axis:
        apath = axis
        if mapping.suggest(apath):
            raise c.ToolError('OBJECT_NOT_FOUND', '没有这根轴：' + axis, '用 xae_tree(path="TINC", depth=3) 查看')
    else:
        found = []
        for t in eng._children('TINC') or []:
            found += [f'TINC^{t["name"]}^Axes^{k["name"]}' for k in eng._children(f'TINC^{t["name"]}^Axes') or [] if k['name'].lower() == axis.lower()]
        if len(found) != 1:
            raise c.ToolError('AMBIGUOUS' if found else 'OBJECT_NOT_FOUND', ('不止一根轴叫 ' if found else '没有这根轴：') + axis, '用 nc_add_axis 新建，或给完整路径', candidates=found)
        apath = found[0]
    out = {'axis': apath}
    want = []
    if plc_variable:
        p = eng._plc_project(plc)
        for member, side, far in (('NcToPlc', 'inputs', apath + '^Outputs^ToPlc'), ('PlcToNc', 'outputs', apath + '^Inputs^FromPlc')):
            var = f'{plc_variable}.{member}'
            hit = _find_var(p, var, side.capitalize())
            if not hit:
                raise c.ToolError('OBJECT_NOT_FOUND', f'PLC 过程映像中没有 {var}，没有做任何链接', '确认变量类型是 AXIS_REF 并且 xae_build 编译过；用 xae_tree 查看 PLC Instance')
            want.append((hit, far))
        have = links.parse(mapping.current())
        # an AXIS_REF belongs to one axis: another link on either end is reported, not replaced
        other = [q for q in have if links.key(q) not in {links.key(w) for w in want} and any(x.lower() == e.lower() for w in want for e in w for x in q)]
        if other:
            raise c.ToolError('IN_USE', '变量或轴已经和别的对象链接，没有改动', '先用 xae_link(unlink=true) 取消旧链接', links=[{'a': a, 'b': b} for a, b in other])
    if drive:
        offline.check_safety('link', {'a': apath, 'b': drive})
        near = mapping.suggest(drive)
        if near:
            raise c.ToolError('OBJECT_NOT_FOUND', '没有这个驱动器：' + drive, '可能是：' + '、'.join(near['did_you_mean'][:3]) if near['did_you_mean'] else '用 xae_tree(path="TIID", depth=4) 查看', path_problems=[near])
    if want:
        now = have
        for a, b in want:
            if not mapping.linked(a, b, now):
                mapping.whole(a, b)
        there = links.parse(mapping.current())
        for a, b in want:                    # accepted without an error, yet not in the mapping
            if not mapping.linked(a, b, there):
                mapping.write_pair(a, b)
    if drive:
        before = {links.key(q) for q in links.parse(mapping.current())}
        xml = ('<TreeItem><NcAxisDef>' + (f'<AxisType>1</AxisType><AxisIoType>{drive_type}</AxisIoType>' if drive_type else '') + f'<IoItem><PathName>{escape(drive)}</PathName>'
               + (f'<Channel>{channel}</Channel>' if channel is not None else '') + '</IoItem></NcAxisDef></TreeItem>')
        BRIDGE.call('consume', {'path': apath, 'xml': xml}, timeout=T_EDIT)
        out['sent_xml'] = xml
    rows = links.parse(mapping.current())
    mine = [q for q in rows if any(x.lower().startswith(apath.lower() + '^') for x in q)]
    plc_side = [q for q in mine if any(x.startswith('TIPC^') for x in q)]
    io_side = [q for q in mine if any(x.startswith('TIID^') for x in q)]
    out.update(plc_links=[{'a': a, 'b': b} for a, b in plc_side], drive_links=[{'a': a, 'b': b} for a, b in io_side])
    if want:
        out['plc_linked'] = all(mapping.linked(*w, rows) for w in want)
    if drive:
        mine_io = [q for q in io_side if any(x.lower().startswith(drive.lower() + '^') for x in q)]
        out['drive_linked'] = bool(mine_io)
        out['drive_links_added'] = sum(links.key(q) not in before for q in mine_io)
        out['drive_note'] = ('TwinCAT 按驱动器的 PDO 自动选择了上面的链接，请核对状态字、控制字、位置，以及要用 CSV/CST 时的 0x6060/0x6061 和目标速度、目标转矩' if mine_io else
                             'XAE 接受了设置，但映射里没有出现驱动器链接：在 XAE 的轴 Settings 页用 Link To I/O 选择驱动器，或检查 PDO 配置')
    if not plc_variable and not drive:
        out['linked'] = {'plc': len(plc_side) >= 2, 'drive': bool(io_side)}
        return out
    failed = [n for n, k in (('PLC', 'plc_linked'), ('驱动器', 'drive_linked')) if out.get(k) is False]
    out.update(result='PARTIAL' if failed else 'LINKED', not_linked=failed, note='链接已从映射中读回；激活配置之前请工程师核对',
               next='设置轴参数（单位、每圈脉冲、最大速度、软限位、跟随误差）用 xae_item_xml / xae_set_values → xae_build')
    return eng._modified(out)


# ------------------------------------------------------------------ everything in one call
DRIVE_TEXT = '驱动器：io 里新建的名称，或已有盒子的完整路径 TIID^…'
AXIS = c.O({'name': c.S('NC 轴名，默认 Axis 1、Axis 2…', 80, pattern=r'[^\^<>]+'), 'drive': c.S(DRIVE_TEXT, 400),
            'drive_type': c.S('CiA402（CoE）驱动器给 CANopen-DS402；倍福 AX5000（SoE）给 Sercos；给了 motor 时自动识别', enum=('CANopen-DS402', 'Sercos')), 'channel': c.I('多轴驱动器的通道，从 0 开始', 0, 15),
            'settings': c.A(c.O({'node': c.S('轴下面的子节点，如 Enc；轴本身给空字符串', 200, min_len=0), 'values': c.O({}, (), '元素路径: 新值，同 xae_set_values', extra=True)}, ('node', 'values')),
                            '轴参数，数值来自电机和驱动器手册；元素名先用 xae_item_xml 看', 10),
            'motor': c.O({}, (), '电机和减速机数据，字段同 drive_setup 的 motor。给了就自动识别驱动器类型，算标度和速度并写入、读回', extra=True)}, ())
BOX = c.O({'name': c.S('盒子名称', 80, pattern=r'[^\^<>]+'), 'product': c.S('型号，如 AX8206-latest（用本机设备描述中的最新版本）', 80), 'parent': c.S('上级：前面 io 里的名称或完整路径；省略时挂在主站下', 400)}, ('name', 'product'))


START = ('build', 'hardware', 'bind', 'screen', 'final')
_PASSED = {}             # checks of unchanged files that have passed in this run of the service: {(what, project): fingerprint}


def _print(pp, extra=()):
    """Fingerprint of everything the offline checks read."""
    h = hashlib.sha256()
    base = fs.resolve(pp)[1].parent
    for p in sorted(base.rglob('*')):
        if p.suffix.lower() in ('.tcpou', '.tcgvl', '.tcdut', '.tcio', '.tcvis', '.tcvmo', '.tcgtlo', '.tctlo', '.tctto', '.plcproj') and p.is_file():
            h.update(p.relative_to(base).as_posix().encode() + b'\0' + p.read_bytes())
    for f in extra:
        h.update(fs.resolve(f, kinds={'.json'})[1].read_bytes())
    return h.hexdigest()


class _Steps:
    """Runs the steps in order and keeps what each one did and how long it took. The first failure ends the call."""
    def __init__(self):
        self.rows, self.context = [], {}

    def __call__(self, title, fn):
        t = time.monotonic()
        try:
            c.check_cancel()
            with diag.span(title):
                r = fn()
        except c.ToolError as e:
            self.rows.append({'step': title, 'ok': False, 'seconds': round(time.monotonic() - t, 1)})
            e.error = f'“{title}”没有通过，后面的步骤没有执行：{e.error}'
            e.extra.update(self.context, failed_step=title, steps=self.rows,
                           resume='改正后用 project=上面的方案、其余参数不变再调用一次：已经建好的会沿用，没有变化的检查和编译不会重做。用任务提交时可以用原来的 request_key 加 retry=true')
            raise
        self.rows.append({'step': title, 'ok': True, 'seconds': round(time.monotonic() - t, 1), 'detail': r})
        return r


def _box_path(name, made, what):
    if '^' in name:
        return name
    if name not in made:
        raise c.ToolError('INVALID_ARGS', f'{what} {name} 不在 io 列表里', '先在 io 中列出，或给完整路径 TIID^…')
    return made[name]


def _io_plan(io, master, axes):
    """[(name, path, parent, product)] with the exact products. Everything is known before anything is changed."""
    made, rows = {}, []
    for b in io:
        if b['name'] in made:
            raise c.ToolError('INVALID_ARGS', 'io 中名称重复：' + b['name'])
        parent = _box_path(b['parent'], made, '上级') if b.get('parent') else 'TIID^' + master
        made[b['name']] = f'{parent}^{b["name"]}'
        rows.append((b['name'], made[b['name']], parent, eng.newest(b['product'])))
    drives = [_box_path(a['drive'], made, '驱动器') if a.get('drive') else None for a in axes]
    used = [(d.lower(), a.get('channel') or 0) for d, a in zip(drives, axes) if d]
    if len(set(used)) != len(used):
        raise c.ToolError('INVALID_ARGS', '两根轴用了同一个驱动器的同一个通道', '多轴驱动器给不同的 channel')
    for d in filter(None, drives):
        offline.check_safety('link', {'a': 'TINC', 'b': d})
    return rows, drives


def _motor(drive, a, box, axis, var):
    kind = {'CANopen-DS402': 'CiA402', 'Sercos': 'SoE'}.get(a.get('drive_type'))
    r = drive.configure(axis, a['motor'], drive.calc(a['motor']), box, a.get('channel') or 0, var, None, kind, None, False)
    if r['result'] == 'PARTIAL':
        raise c.ToolError('NOT_APPLIED', f'{a["name"]} 的驱动器没有配好：' + '；'.join(r['problems'][:5]), '按 problems 处理后再调用', setup=r)
    return {'axis': axis, 'plc': var, 'drive': box, **{k: r[k] for k in ('kind', 'mode', 'calculation', 'todo', 'warnings', 'on_site')}, 'written': len(r['written'])}


def _has(parent, name):
    return bool(mapping.exists([parent + '^' + name])[parent + '^' + name]) or any(k['name'].lower() == name.lower() for k in eng._children(parent) or [])


@c.tool('motion_project', '一次调用做完整个电机控制工程：新建工程（或用已有工作副本）→ 写入全部 MC 指令程序、CSP/CSV/CST、画面、Scope → 检查引脚、离线测试、检查画面 → 编译 → 新建驱动器和 NC 轴并绑定 → 写轴参数 → 全屏画面 → 清理后重新编译 → 读回链接核对。'
        '任何一步不通过就停下并说明，不跳过检查；改正后再调用会接着做。返回每一步的结果和用时。不激活、不下载。耗时较长，用 job(action="submit", tool="motion_project") 提交。',
        params={'name': c.S('新工程名（英文、数字、下划线）；和 project 二选一', 40, pattern=r'[A-Za-z][A-Za-z0-9_]*'), 'project': c.S('已有工作副本的 .sln，以 workspace/ 开头'),
                'axes': c.A(AXIS, 'NC 轴列表，默认一根 Axis 1；没有 drive 的轴是仿真轴', 8), 'io': c.A(BOX, '要新建的耦合器和驱动器，按顺序', 20),
                'master': c.S('EtherCAT 主站名，不存在时新建，默认 EtherCAT Master', 80, pattern=r'[^\^<>]+'), 'parts': c.A(c.S('部分', enum=tuple(TITLES)), '同 motion_template，默认全部', 7),
                'cycle_ms': {'type': 'number', 'minimum': 0.05, 'maximum': 100, 'description': 'PLC 任务周期（ms）；新工程默认 2，已有工程不给就不改'},
                'overwrite': c.B('覆盖工程里以前由 motion_template 生成的对象，默认 false'),
                'start_at': c.S('从这一步继续，前面的步骤跳过（只用于已有工程）：build 第一次编译，hardware 建主站和驱动器，bind 建轴并绑定，screen 全屏画面，final 清理重编。最后的清理重编和读回核对不能跳过', enum=tuple(START))}, group='automation', readonly=False)
def motion_project(name=None, project=None, axes=None, io=None, master='EtherCAT Master', parts=None, cycle_ms=None, overwrite=False, start_at=None):
    """The steps keep what is already there, so a crash of XAE in the middle costs one restart and not the whole work."""
    more = dict(axes=axes, io=io, master=master, parts=parts, overwrite=overwrite)
    try:
        return _motion_project(name, project, cycle_ms=cycle_ms, start_at=start_at, **more)
    except c.ToolError as e:
        if e.code != 'XAE_DIED' or not e.extra.get('project') or not automation.restart_after_crash():
            raise
        first = {'step': e.extra.get('failed_step'), 'crash': (e.extra.get('crash') or {}).get('signature') or '没有找到 Windows 崩溃记录'}
        sln = e.extra['project']
    c.log(f'XAE 在“{first["step"]}”崩溃，已重开，接着做 {sln}')
    if name and cycle_ms is None:
        cycle_ms = 2
    r = _motion_project(None, sln, cycle_ms=cycle_ms, start_at=start_at, **more)
    r['resumed_after_crash'] = first
    return r


def _motion_project(name, project, axes, io, master, parts, cycle_ms, overwrite, start_at):
    from tools import drive
    if bool(name) == bool(project):
        raise c.ToolError('INVALID_ARGS', 'name 和 project 给一个', '新工程给 name，已有工作副本给 project')
    if project and not project.lower().endswith('.sln'):
        raise c.ToolError('INVALID_ARGS', 'project 要给 .sln')
    if start_at and not project:
        raise c.ToolError('INVALID_ARGS', 'start_at 只用于已有工程', '给 project')
    if start_at and overwrite:
        raise c.ToolError('INVALID_ARGS', 'start_at 会跳过生成，不能和 overwrite 一起用')
    begin = START.index(start_at) + 1 if start_at else 0
    nc = not parts or 'nc' in parts
    if not nc and (axes or io):
        raise c.ToolError('INVALID_ARGS', '没有选 nc，axes 和 io 用不上', '去掉 axes 和 io，或在 parts 中加 nc')
    axes = [dict(a) for a in axes or [{}]] if nc else []
    for i, a in enumerate(axes, 1):
        a.setdefault('name', f'Axis {i}')
        if not a.get('drive') and (a.get('drive_type') or a.get('channel') is not None):
            raise c.ToolError('INVALID_ARGS', f'{a["name"]}：drive_type 和 channel 要和 drive 一起给')
        if a.get('motor') is not None:
            if not a.get('drive'):
                raise c.ToolError('INVALID_ARGS', f'{a["name"]}：motor 要和 drive 一起给')
            wrong = c.validate(c.O(drive.MOTOR, ()), a['motor'], a['name'] + ' 的 motor')
            if wrong:
                raise c.ToolError('INVALID_ARGS', wrong)
            drive.calc(a['motor'])                        # a missing or impossible number ends it before anything is made
    if len({a['name'].lower() for a in axes}) != len(axes):
        raise c.ToolError('INVALID_ARGS', '轴名重复')
    boxes, drives = _io_plan(io or [], master, axes)
    if project:
        workspace.need_ws(project)
        fs.resolve(project)
    elif cycle_ms is None:
        cycle_ms = 2
    step, t0 = _Steps(), time.monotonic()

    def create():
        return {'solution': eng.new_project(name)['solution_rel']}
    sln = step('新建工程', create)['solution'] if name else project
    pp = find_plcproj(sln)
    workspace.need_ws(pp)
    step.context['project'] = sln
    task = []

    def cycle():
        view = plc.plc_task_file(pp)['tasks']
        hit = view if len(view) == 1 else [t for t in view if any(x.upper().split('.')[-1] == 'MAIN' for x in t['calls'])]
        if len(hit) != 1:
            raise c.ToolError('AMBIGUOUS', '不能确定 MAIN 在哪个任务里，没有改周期', '去掉 cycle_ms，自己用 tc_task_set 设置')
        task.append(hit[0]['task'])
        if hit[0]['cycle_ms'] != cycle_ms or tasksync.problems(pp, hit):
            plc.plc_task_file(pp, task=task[0], cycle_ms=cycle_ms)
        off = tasksync.problems(pp, plc.plc_task_file(pp)['tasks'])
        if off:
            raise c.ToolError('NOT_APPLIED', 'PLC 任务和系统任务的周期或优先级不一致，编译会被拒绝', '用 plc_task_file 给出 cycle_ms 和 priority', differences=off)
        return {'task': task[0], 'cycle_ms': cycle_ms, 'before_ms': hit[0]['cycle_ms']}
    if cycle_ms is not None and not begin:
        step('PLC 任务周期', cycle)

    def template():
        args = {'parts': parts, 'axes': len(axes) or None}
        if not overwrite:
            p = motion_template(pp, dry_run=True, **args)
            everything = [*p['objects'], *p['visus'], *p['files']]
            if p['existing'] and set(p['existing']) == set(everything):
                return {'kept': len(everything), 'note': '以前已经生成，沿用现有内容'}
        r = motion_template(pp, overwrite=overwrite, **args)
        if r['visu_problems']:
            raise c.ToolError('CHECK_FAILED', '画面有问题', problems=r['visu_problems'][:20])
        return {'objects': len(r['objects']), 'visus': len(r['visus']), 'files': r['files'], 'libraries_added': r['libraries_added'], **({'note': r['note']} if r['note'] else {})}
    made = {} if begin else step('写入程序、画面和 Scope', template)

    def checks():
        now = _print(pp)
        if _PASSED.get(('checks', pp)) and _PASSED['checks', pp][0] == now:
            return dict(_PASSED['checks', pp][1], unchanged=True)
        model = autofix.load(pp)[0]
        bad = [f'{d["object"]}:{d["line"]} {d["message"]}' for d in model.compile()]
        called = any(re.search(r'(?i)\bPRG_Motion\s*\(', lint.st.clean(u.impl_text)) for u in model.units.values() if u.obj.upper() != 'PRG_MOTION')
        if not called:
            bad.append('没有程序调用 PRG_Motion')
        out = {'source': 'PASS'}
        if nc:
            r = mc_check(pp)
            bad += [i['message'] for i in r['issues'] if i['level'] == 'error']
            out.update(mc_instructions=r['used_count'], warnings=[i['message'] for i in r['issues'] if i['level'] != 'error'][:10])
        pages_ = [i for i in pages.visu_check(pp)['issues'] if i['level'] == 'error']
        bad += [f'{i.get("visu")}：{i["message"]}' for i in pages_]
        if bad:
            raise c.ToolError('CHECK_FAILED', f'{len(bad)} 处问题', '用 plc_edit 或 visu_edit 改正', problems=list(dict.fromkeys(bad))[:20])
        _PASSED['checks', pp] = now, out
        return out
    if not begin:
        step('检查代码、MC 引脚和画面', checks)

    root = '/'.join(pp.split('/')[:2])
    tests = [f for f in (f'{root}/tests/motion_nc.json', f'{root}/tests/motion_servo.json') if fs.resolve(f, must_exist=False, kinds={'.json'})[1].exists()]

    def simulate():
        now, n = _print(pp, tests), 0
        if _PASSED.get(('tests', pp)) and _PASSED['tests', pp][0] == now:
            return dict(_PASSED['tests', pp][1], unchanged=True)
        for f in tests:
            r = repair.run_tests(pp, f)
            if r['result'] != 'PASS':
                raise c.ToolError('TEST_FAILED', f + ' 结果 ' + r['result'], '看 cases 里的期望值和实际值', cases=[x for x in r['cases'] if x['result'] != 'PASS'][:10], errors=r.get('errors'))
            n += len(r['cases'])
        _PASSED['tests', pp] = now, {'cases_passed': n, 'evidence': 'MOCK'}
        return _PASSED['tests', pp][1]
    if tests and not begin:
        step('离线仿真测试', simulate)

    def build(clean):
        def run():
            automation.ensure_open(sln)
            b = automation._build_info()
            if not clean and b and not b['stale'] and b.get('solution') == sln and b.get('verdict') == 'SUCCESS':
                return {'verdict': 'SUCCESS', 'unchanged': True, 'note': '上次编译成功后没有修改'}
            r = automation.do_build(clean=clean, max_items=50)
            errors = (r.get('counts') or {}).get('error', 0)
            if not clean and r['verdict'] == 'UNKNOWN' and not errors and r.get('list_readable') is not False and not r.get('failed_projects'):
                # This build only has to bring the variables into the process image. The last build still has to be a proven success.
                return {'verdict': 'UNKNOWN', 'reason': r['verdict_reason'], 'note': '错误列表没有错误，继续；最后的清理重编必须明确成功', 'output_tail': (r.get('output') or '')[-400:]}
            if not r['success']:
                raise c.ToolError('BUILD_FAILED', f'编译结果 {r["verdict"]}（{r["verdict_reason"]}）', '按 items 改正', items=(r.get('items') or [])[:30], static_hints=fast.static_hints(pp, r.get('items') or []))
            return {'verdict': r['verdict'], 'warnings': (r.get('counts') or {}).get('warning', 0), 'evidence': r['evidence']}
        return run

    def dialogs():
        got, fixed = pages.ensure_dialogs(pp), pages.repair_pages(pp)
        return {**({'added': got} if got else {'kept': 'VisuDialogs'}), **({'repaired': fixed} if fixed else {})}
    if not parts or 'visu' in parts:
        step('画面对话框库、中文显示、灯样式', dialogs)

    def load():
        automation.ensure_started(want=str(fs.resolve(sln)[1]), explicit=True)
        o = automation.ensure_open(sln)
        return {'load_mode': o['load_mode'], **({'task_cycle_ms': cycle_ms} if task else {})}
    step('在 XAE 中加载', load)
    if begin <= 1:
        step('第一次编译', build(False))

    def hardware():
        new, kept = [], []
        if any(p == 'TIID^' + master for _, _, p, _ in boxes):
            if _has('TIID', master):
                kept.append(master)
            else:
                eng.io_add('ethercat_master', master)
                new.append(master)
        for n, path, parent, product in boxes:
            if _has(parent, n):
                kept.append(path)
            else:
                eng.io_add('box', n, parent=parent, product=product)
                new.append(f'{path}（{product}）')
        return {'created': new, 'kept': kept}
    if boxes and begin <= 2:
        step('新建主站和驱动器', hardware)
    paths = {}

    def bind():
        have = {k['name'].lower(): f'TINC^{t["name"]}^Axes^{k["name"]}' for t in eng._children('TINC') or [] for k in eng._children(f'TINC^{t["name"]}^Axes') or []}
        rows = []
        for i, (a, box) in enumerate(zip(axes, drives), 1):
            paths[i] = have.get(a['name'].lower()) or eng.nc_add_axis(a['name'])['axis_path']
            if a.get('motor') is not None:
                rows.append(_motor(drive, a, box, paths[i], f'GVL_Axis.stAxis{i}'))
                continue
            now = nc_axis_link(paths[i])['drive_links'] if box else []
            linked = any(x.lower().startswith(box.lower() + '^') for q in now for x in q.values())       # do not link the same drive twice
            more = {'drive': box, **{k: a[k] for k in ('drive_type', 'channel') if a.get(k) is not None}} if box and not linked else {}
            r = nc_axis_link(paths[i], plc_variable=f'GVL_Axis.stAxis{i}', **more)
            if r['result'] != 'LINKED':
                raise c.ToolError('NOT_LINKED', f'{a["name"]} 没有接上：' + '、'.join(r['not_linked']), r.get('drive_note', ''), link=r)
            rows.append({'axis': paths[i], 'plc': f'GVL_Axis.stAxis{i}', 'drive': box or '仿真轴', 'drive_links': len(r['drive_links'])})
        return rows
    if nc and begin <= 3:
        step('新建 NC 轴并绑定', bind)
    elif nc:
        def find():
            have = {k['name'].lower(): f'TINC^{t["name"]}^Axes^{k["name"]}' for t in eng._children('TINC') or [] for k in eng._children(f'TINC^{t["name"]}^Axes') or []}
            miss = [a['name'] for a in axes if a['name'].lower() not in have]
            if miss:
                raise c.ToolError('OBJECT_NOT_FOUND', '还没有建立这些轴：' + '、'.join(miss), '改用 start_at="bind"')
            paths.update({i: have[a['name'].lower()] for i, a in enumerate(axes, 1)})
            return list(paths.values())
        step('找到已有的轴', find)

    def settings():
        rows = []
        for i, a in enumerate(axes, 1):
            for s in a.get('settings') or []:
                r = eng.set_values(paths[i] + ('^' + s['node'] if s['node'] else ''), s['values'])
                off = [x for x in r['changes'] if not x['applied']]
                if off:
                    raise c.ToolError('NOT_APPLIED', f'{r["path"]} 有 {len(off)} 个参数读回来和要求的不一致', '核对元素名和单位', changes=off)
                rows.append({'node': r['path'], 'written': len(r['changes'])})
        return rows
    if begin <= 3 and any(a.get('settings') for a in axes):
        step('写轴参数并读回', settings)

    with_visu = not parts or 'visu' in parts

    def screen():
        r = eng._plc_project(None)['project_path']
        for k in eng._children(r) or []:
            if any(x['name'] == 'TargetVisualization' for x in eng._children(f'{r}^{k["name"]}') or []):
                return {'kept': 'TargetVisualization'}
        made_ = pages.visu_create('target_visu')
        return {k: made_[k] for k in ('created', 'start_visu', 'start_visu_note') if k in made_}
    if with_visu and begin <= 4:
        step('全屏画面（TargetVisu）', screen)
    step('清理后重新编译', build(True))

    def readback():
        for i, d in enumerate(drives, 1):
            r = nc_axis_link(paths[i])
            if not r['linked']['plc'] or d and not r['linked']['drive']:
                raise c.ToolError('NOT_LINKED', f'{r["axis"]} 编译后链接不完整', link=r)
        automation.save()
        return {'axes_linked': len(drives)}
    step('读回链接并保存', readback)

    todo = [f'{a["name"]} 是仿真轴：接实际电机时给 drive 再调用一次' for a, d in zip(axes, drives) if not d]
    todo += [f'{a["name"]} 的每圈单位、脉冲数、最大速度、软限位、跟随误差上限还是默认值：按手册用 settings 写入' for a in axes if not a.get('settings') and not a.get('motor')]
    todo += [r['axis'].split('^')[-1] + '：' + t for s in step.rows if s['step'] == '新建 NC 轴并绑定' for r in s['detail'] for t in r.get('todo', ())]
    todo += ['由现场工程师核对 PDO 映射和限值后激活、登录、使能', '在 Scope View 中打开 Scope 文件夹里的文件，手动开始记录']
    if with_visu:
        todo.append('TargetVisu 运行时需要 TF1800 许可证')
        x = pages.Ctx(pp)
        if not pages.unicode_state(x)['on'] and pages.wide_files(x):
            todo.append('画面中文激活后会乱码：' + pages.UNICODE_FIX)
    real = automation.BRIDGE_IS_REAL()
    return {'result': 'DONE', 'project': sln, 'seconds': round(time.monotonic() - t0, 1), 'steps': step.rows, 'evidence': 'NATIVE_XAE' if real else 'MOCK',
            **({'preview': pages.visu_preview(pp)} if with_visu else {}), **({'note': made['note']} if made.get('note') else {}),
            'not_verified': '编译通过不等于电机能正确运动：没有激活、没有接触驱动器', 'todo': todo}
