//== STRUCT ST_McCmd DUTs/Motion
// 一条 MC 指令的按钮和结果，画面上每条指令对应一个
TYPE ST_McCmd :
STRUCT
    sName         : STRING(40);      // 指令名称（画面显示）。STRING 中的汉字在画面上可能乱码，所以显示用的文字都用英文
    bExecute      : BOOL;            // 执行（按钮）或保持使能（开关）
    bDone         : BOOL;            // 完成
    bBusy         : BOOL;            // 执行中
    bActive       : BOOL;            // 正在控制轴
    bAborted      : BOOL;            // 被其他指令中止
    bError        : BOOL;            // 出错
    nErrorId      : UDINT;           // 最近一次错误号（十进制）
    bOld          : BOOL;            // 上一周期的 bExecute，内部使用
END_STRUCT
END_TYPE
//--


//== STRUCT ST_NcCommand DUTs/Motion
// 一根 NC 轴的全部指令
TYPE ST_NcCommand :
STRUCT
    Power         : ST_McCmd := (sName := 'MC_Power');
    Reset         : ST_McCmd := (sName := 'MC_Reset');
    Home          : ST_McCmd := (sName := 'MC_Home');
    SetPosition   : ST_McCmd := (sName := 'MC_SetPosition');
    JogFwd        : ST_McCmd := (sName := 'MC_Jog +');
    JogBwd        : ST_McCmd := (sName := 'MC_Jog -');
    MoveAbs       : ST_McCmd := (sName := 'MC_MoveAbsolute');
    MoveRel       : ST_McCmd := (sName := 'MC_MoveRelative');
    MoveAdd       : ST_McCmd := (sName := 'MC_MoveAdditive');
    MoveModulo    : ST_McCmd := (sName := 'MC_MoveModulo');
    MoveVelo      : ST_McCmd := (sName := 'MC_MoveVelocity');
    MoveContAbs   : ST_McCmd := (sName := 'MC_MoveContinuousAbsolute');
    MoveContRel   : ST_McCmd := (sName := 'MC_MoveContinuousRelative');
    Halt          : ST_McCmd := (sName := 'MC_Halt');
    Stop          : ST_McCmd := (sName := 'MC_Stop');
    SuperImposed  : ST_McCmd := (sName := 'MC_MoveSuperImposed');
    AbortSuper    : ST_McCmd := (sName := 'MC_AbortSuperposition');
    SetOverride   : ST_McCmd := (sName := 'MC_SetOverride');
    ExtGen        : ST_McCmd := (sName := 'MC_ExtSetPointGen');
    ModeDefault   : ST_McCmd := (sName := 'Mode: NC default');
    ModeCsp       : ST_McCmd := (sName := 'Mode: CSP (Pos1)');
    ModeCsv       : ST_McCmd := (sName := 'Mode: CSV (Velo1)');
    ModeRead      : ST_McCmd := (sName := 'MC_ReadDriveOperationMode');
    Torque        : ST_McCmd := (sName := 'MC_TorqueControl (CST)');
    ReadPar       : ST_McCmd := (sName := 'MC_ReadParameter');
    WritePar      : ST_McCmd := (sName := 'MC_WriteParameter');
    ReadBoolPar   : ST_McCmd := (sName := 'MC_ReadBoolParameter');
    WriteBoolPar  : ST_McCmd := (sName := 'MC_WriteBoolParameter');
    ReadParSet    : ST_McCmd := (sName := 'MC_ReadParameterSet');
    ReadDriveAddr : ST_McCmd := (sName := 'MC_ReadDriveAddress');
    TouchProbe    : ST_McCmd := (sName := 'MC_TouchProbe');
    AbortTrigger  : ST_McCmd := (sName := 'MC_AbortTrigger');
END_STRUCT
END_TYPE
//--


//== STRUCT ST_NcPar DUTs/Motion
// 一根 NC 轴的指令参数。单位就是 NC 轴的单位（默认值按度设定：速度 度/s，加速度 度/s²）
TYPE ST_NcPar :
STRUCT
    fOverride     : LREAL := 100.0;  // 速度倍率 0～100 %
    fPosition     : LREAL := 360.0;  // 绝对定位目标
    fDistance     : LREAL := 90.0;   // 相对定位距离
    fModuloPos    : LREAL := 90.0;   // 模数定位目标 0～360
    fVelocity     : LREAL := 180.0;  // 定位和速度运行的速度，必须大于 0
    fEndVelocity  : LREAL := 60.0;   // 连续运动到达目标后的速度
    fAcc          : LREAL := 1000.0; // 加速度
    fDec          : LREAL := 1000.0; // 减速度
    fJerk         : LREAL := 10000.0;// 加加速度
    nDirection    : INT := 1;        // 1 正向，2 最短路径，3 反向，4 当前方向
    nBufferMode   : INT := 0;        // 0 立即中止，1 缓冲，2 低速融合，3 前段速度融合，4 后段速度融合，5 高速融合
    fHomePos      : LREAL := 0.0;    // 回零后的位置
    nHomeMode     : INT := 1;        // 0 默认回零流程，1 直接设定，2 强制已校准，3 清除校准
    fSetPos       : LREAL := 0.0;    // MC_SetPosition 的位置
    bSetPosRel    : BOOL := FALSE;   // MC_SetPosition：TRUE 相对偏移，FALSE 绝对值
    nJogMode      : INT := 2;        // 0 低速，1 高速，2 自定义速度，3 寸动
    fJogVelocity  : LREAL := 30.0;   // 点动速度
    fJogStep      : LREAL := 5.0;    // 寸动距离
    fSuperDist    : LREAL := 20.0;   // 叠加运动距离
    fSuperVelo    : LREAL := 40.0;   // 叠加运动速度差
    fSuperLength  : LREAL := 360.0;  // 叠加运动可用行程
    fExtAmplitude : LREAL := 45.0;   // 外部给定：正弦峰峰值
    fExtPeriod    : LREAL := 4.0;    // 外部给定：周期（s），最小 0.5
    fTorque       : LREAL := 5.0;    // CST 目标转矩（% 额定）
    fTorqueRamp   : LREAL := 20.0;   // CST 转矩变化率（%/s）
    fTorqueVeloHi : LREAL := 100.0;  // CST 速度上限
    fTorqueVeloLo : LREAL := -100.0; // CST 速度下限
    fMaxLag       : LREAL := 5.0;    // MC_WriteParameter 写入的跟随误差上限
    bLagMonitor   : BOOL := TRUE;    // MC_WriteBoolParameter 写入的跟随误差监视开关
    bProbeWindow  : BOOL := FALSE;   // 探针：只在窗口内有效
    fProbeFirst   : LREAL := 0.0;    // 探针窗口起点
    fProbeLast    : LREAL := 360.0;  // 探针窗口终点
END_STRUCT
END_TYPE
//--


//== STRUCT ST_NcState DUTs/Motion
// 一根 NC 轴的状态，供画面和 Scope 使用
TYPE ST_NcState :
STRUCT
    sMotionState  : STRING(40);      // 运动状态文字
    sDriveMode    : STRING(40);      // 驱动器模式文字
    fSetPos       : LREAL;           // 位置指令
    fActPos       : LREAL;           // 位置反馈
    fPosDiff      : LREAL;           // 跟随误差
    fModuloPos    : LREAL;           // 模数位置
    fSetVelo      : LREAL;           // 速度指令
    fActVelo      : LREAL;           // 速度反馈
    fSetAcc       : LREAL;           // 加速度指令
    fTargetPos    : LREAL;           // 目标位置
    fSetTorque    : LREAL;           // 转矩指令
    fActTorque    : LREAL;           // 转矩反馈
    bPowerOn      : BOOL;            // 已使能
    bReady        : BOOL;            // 可以运动
    bMoving       : BOOL;            // 正在运动
    bStandStill   : BOOL;            // 静止
    bConstVelo    : BOOL;            // 匀速
    bAccelerating : BOOL;            // 加速
    bDecelerating : BOOL;            // 减速
    bInTarget     : BOOL;            // 到达目标位置
    bHomed        : BOOL;            // 已回零
    bHasJob       : BOOL;            // 有任务
    bCoupled      : BOOL;            // 已耦合
    bSoftMin      : BOOL;            // 超过软限位下限
    bSoftMax      : BOOL;            // 超过软限位上限
    bIoInvalid    : BOOL;            // IO 数据无效
    bDriveError   : BOOL;            // 驱动器故障
    bError        : BOOL;            // 轴故障
    nErrorId      : UDINT;           // 轴错误号
    bTorqueLock   : BOOL;            // 转矩模式下断开过使能，先切回 CSP 或 CSV 才能再使能
    fReadPos      : LREAL;           // MC_ReadActualPosition 的结果
    fReadVelo     : LREAL;           // MC_ReadActualVelocity 的结果
    nReadError    : DWORD;           // MC_ReadAxisError 的结果
    bStatusValid  : BOOL;            // MC_ReadStatus 数据有效
    fMaxVelocity  : LREAL;           // MC_ReadParameter 的结果：最大速度
    bLagMonitor   : BOOL;            // MC_ReadBoolParameter 的结果：跟随误差监视
    fParKp        : LREAL;           // MC_ReadParameterSet 的结果：位置环 Kv
    fParLagMax    : LREAL;           // MC_ReadParameterSet 的结果：跟随误差上限
    nDriveChannel : BYTE;            // MC_ReadDriveAddress 的结果：通道
    fProbePos     : LREAL;           // 探针记录的位置
    fCalcAcc      : LREAL;           // MC_CalcDynamicsByRampTime：0.5 s 加到设定速度需要的加速度
END_STRUCT
END_TYPE
//--


//== STRUCT ST_CoupleCommand DUTs/Motion
// 主从轴耦合指令（轴 1 为主轴，轴 2 为从轴）
TYPE ST_CoupleCommand :
STRUCT
    GearIn        : ST_McCmd := (sName := 'MC_GearIn');
    GearInDyn     : ST_McCmd := (sName := 'MC_GearInDyn');
    GearOut       : ST_McCmd := (sName := 'MC_GearOut');
    PhasingAbs    : ST_McCmd := (sName := 'MC_PhasingAbsolute');
    PhasingRel    : ST_McCmd := (sName := 'MC_PhasingRelative');
    HaltPhasing   : ST_McCmd := (sName := 'MC_HaltPhasing');
END_STRUCT
END_TYPE
//--


//== STRUCT ST_CouplePar DUTs/Motion
// 主从轴耦合参数
TYPE ST_CouplePar :
STRUCT
    fNumerator    : LREAL := 1.0;    // 速比分子
    nDenominator  : UINT := 2;       // 速比分母，不能为 0
    fGearRatio    : LREAL := 0.5;    // 动态速比（MC_GearInDyn）
    fPhaseShift   : LREAL := 30.0;   // 相位偏移
    fPhaseVelo    : LREAL := 20.0;   // 相位偏移速度
    fAcc          : LREAL := 500.0;  // 加速度
    fDec          : LREAL := 500.0;  // 减速度
    fJerk         : LREAL := 5000.0; // 加加速度
END_STRUCT
END_TYPE
//--


//== ENUM E_ServoMode DUTs/Motion
{attribute 'qualified_only'}
{attribute 'strict'}
// 驱动器运行模式，数值就是对象 0x6060 的取值
TYPE E_ServoMode :
(
    CSP := 8,                        // 周期同步位置
    CSV := 9,                        // 周期同步速度
    CST := 10                        // 周期同步转矩
) SINT;
END_TYPE
//--


//== ENUM E_ServoTrip DUTs/Motion
{attribute 'qualified_only'}
{attribute 'strict'}
// PLC 主动切断使能的原因
TYPE E_ServoTrip :
(
    None := 0,
    DriveFault := 1,                 // 驱动器报故障
    Lag := 2,                        // 跟随误差过大
    OverSpeed := 3,                  // 超速
    Communication := 4,              // 总线数据无效
    ModeTimeout := 5,                // 模式切换超时
    EnableTimeout := 6,              // 使能超时
    Parameter := 7                   // 参数不合理
) INT;
END_TYPE
//--


//== STRUCT ST_PdoIn DUTs/Motion
// 驱动器 -> PLC 的过程数据（CiA402）
TYPE ST_PdoIn :
STRUCT
    nStatusWord   : UINT;            // 0x6041 状态字
    nActPosition  : DINT;            // 0x6064 实际位置（脉冲）
    nActVelocity  : DINT;            // 0x606C 实际速度
    nActTorque    : INT;             // 0x6077 实际转矩（千分之一额定）
    nModeDisplay  : SINT;            // 0x6061 当前模式
    nErrorCode    : UINT;            // 0x603F 错误码
END_STRUCT
END_TYPE
//--


//== STRUCT ST_PdoOut DUTs/Motion
// PLC -> 驱动器的过程数据（CiA402）
TYPE ST_PdoOut :
STRUCT
    nControlWord  : UINT;            // 0x6040 控制字
    nTargetPos    : DINT;            // 0x607A 目标位置（脉冲）
    nTargetVelo   : DINT;            // 0x60FF 目标速度
    nTargetTorque : INT;             // 0x6071 目标转矩（千分之一额定）
    nMode         : SINT;            // 0x6060 运行模式
END_STRUCT
END_TYPE
//--


//== STRUCT ST_ServoCommand DUTs/Motion
// CiA402 直接控制的指令
TYPE ST_ServoCommand :
STRUCT
    bEnable       : BOOL;            // 使能（开关）
    bReset        : BOOL;            // 故障复位（按钮）
    bHalt         : BOOL;            // 减速停止（按钮）
    bSetZero      : BOOL;            // 当前位置设为 0（按钮，断开使能时有效）
    bModeCsp      : BOOL;            // 切换到 CSP（按钮）
    bModeCsv      : BOOL;            // 切换到 CSV（按钮）
    bModeCst      : BOOL;            // 切换到 CST（按钮）
    bMoveAbs      : BOOL;            // CSP：绝对定位（按钮）
    bMoveRel      : BOOL;            // CSP：相对定位（按钮）
    bJogFwd       : BOOL;            // CSP/CSV：正向点动（按住）
    bJogBwd       : BOOL;            // CSP/CSV：反向点动（按住）
    bRunVelo      : BOOL;            // CSV：按设定速度运行（开关）
    bRunTorque    : BOOL;            // CST：输出设定转矩（开关）
END_STRUCT
END_TYPE
//--


//== STRUCT ST_ServoPar DUTs/Motion
// CiA402 直接控制的参数。标注“按手册”的必须按实际电机和驱动器修改
TYPE ST_ServoPar :
STRUCT
    fCountsPerUnit : LREAL := 364.088888888889; // 每度的脉冲数，按手册（例：17 位编码器 131072 / 360）
    fVeloScale    : LREAL := 1.0;    // 0x60FF 和 0x606C 的单位相对 脉冲/s 的倍数，按手册
    fPosition     : LREAL := 360.0;  // 绝对定位目标（度）
    fDistance     : LREAL := 90.0;   // 相对定位距离（度）
    fVelocity     : LREAL := 360.0;  // 定位速度（度/s）
    fAcc          : LREAL := 2000.0; // 加速度（度/s²）
    fDec          : LREAL := 2000.0; // 减速度（度/s²）
    fJogVelocity  : LREAL := 60.0;   // 点动速度（度/s）
    fTargetVelo   : LREAL := 180.0;  // CSV 设定速度（度/s）
    fTargetTorque : LREAL := 3.0;    // CST 设定转矩（% 额定）
    fTorqueRamp   : LREAL := 20.0;   // CST 转矩变化率（%/s）
    fMaxTorque    : LREAL := 50.0;   // CST 转矩上限（% 额定），按手册
    fMaxVelo      : LREAL := 1000.0; // 速度上限（度/s），按手册
    fTorqueVeloLimit : LREAL := 400.0; // CST 速度限制（度/s）
    bSoftLimit    : BOOL := TRUE;    // 软限位有效
    fSoftMin      : LREAL := -7200.0;// 软限位下限（度）
    fSoftMax      : LREAL := 7200.0; // 软限位上限（度）
    fMaxLag       : LREAL := 30.0;   // 跟随误差上限（度）
    fInPosWindow  : LREAL := 0.1;    // 到位窗口（度）
    fStandstill   : LREAL := 1.0;    // 低于这个速度算静止（度/s）
END_STRUCT
END_TYPE
//--


//== STRUCT ST_ServoState DUTs/Motion
// CiA402 直接控制的状态，供画面和 Scope 使用
TYPE ST_ServoState :
STRUCT
    sState        : STRING(40);      // CiA402 状态文字
    sMode         : STRING(40);      // 当前模式文字
    sTrip         : STRING(60);      // 切断原因文字
    bOperational  : BOOL;            // 已使能
    bFault        : BOOL;            // 驱动器故障
    bTrip         : BOOL;            // PLC 已切断使能
    bModeOk       : BOOL;            // 驱动器已确认当前模式
    bSwitching    : BOOL;            // 正在切换模式
    bMoving       : BOOL;            // 正在运动
    bInPosition   : BOOL;            // 到位（CSP）
    bLimited      : BOOL;            // 速度或位置限制正在起作用
    fSetPos       : LREAL;           // 位置指令（度）
    fActPos       : LREAL;           // 位置反馈（度）
    fPosDiff      : LREAL;           // 跟随误差（度）
    fSetVelo      : LREAL;           // 速度指令（度/s）
    fActVelo      : LREAL;           // 速度反馈（度/s）
    fSetTorque    : LREAL;           // 转矩指令（% 额定）
    fActTorque    : LREAL;           // 转矩反馈（% 额定）
    nErrorCode    : UINT;            // 驱动器错误码
END_STRUCT
END_TYPE
//--


//== GVL GVL_Servo GVLs/Motion
{attribute 'qualified_only'}
// CiA402 直接控制用的过程数据，接驱动器的 PDO。使用仿真电机时可以不链接
VAR_GLOBAL
    nStatusWord   AT %I* : UINT;     // 0x6041 状态字
    nActPosition  AT %I* : DINT;     // 0x6064 实际位置
    nActVelocity  AT %I* : DINT;     // 0x606C 实际速度
    nActTorque    AT %I* : INT;      // 0x6077 实际转矩
    nModeDisplay  AT %I* : SINT;     // 0x6061 当前模式
    nErrorCode    AT %I* : UINT;     // 0x603F 错误码
    bWcState      AT %I* : BOOL;     // 驱动器的 WcState，TRUE 表示数据无效
    nControlWord  AT %Q* : UINT;     // 0x6040 控制字
    nTargetPos    AT %Q* : DINT;     // 0x607A 目标位置
    nTargetVelo   AT %Q* : DINT;     // 0x60FF 目标速度
    nTargetTorque AT %Q* : INT;      // 0x6071 目标转矩
    nMode         AT %Q* : SINT;     // 0x6060 运行模式
END_VAR
//--


//== FUNCTION F_McResult POUs/Motion/NC
// 把功能块的输出写到画面用的 ST_McCmd。bLatch=TRUE 时，完成和中止保持显示到下一次执行
FUNCTION F_McResult : BOOL
VAR_IN_OUT
    stCmd         : ST_McCmd;
END_VAR
VAR_INPUT
    bDone         : BOOL;
    bBusy         : BOOL;
    bActive       : BOOL;
    bAborted      : BOOL;
    bError        : BOOL;
    nErrorId      : UDINT;
    bLatch        : BOOL;
END_VAR
//--
IF stCmd.bExecute AND NOT stCmd.bOld THEN
    stCmd.bDone := FALSE;                    // 新的一次执行，清除上次的结果
    stCmd.bAborted := FALSE;
    stCmd.bError := FALSE;
    stCmd.nErrorId := 0;
END_IF
stCmd.bOld := stCmd.bExecute;
stCmd.bBusy := bBusy;
stCmd.bActive := bActive;
IF bLatch THEN
    stCmd.bDone := stCmd.bDone OR bDone;
    stCmd.bAborted := stCmd.bAborted OR bAborted;
    stCmd.bError := stCmd.bError OR bError;
ELSE
    stCmd.bDone := bDone;
    stCmd.bAborted := bAborted;
    stCmd.bError := bError;
END_IF
IF bError THEN
    stCmd.nErrorId := nErrorId;
END_IF
F_McResult := stCmd.bError;

//== FUNCTION_BLOCK FB_NcAxisControl POUs/Motion/NC
// 一根 NC 轴的全部 MC 指令（Tc2_MC2）。每个 PLC 周期调用一次
FUNCTION_BLOCK FB_NcAxisControl
VAR_INPUT
    fCycle        : LREAL := 0.002;  // 任务周期（s），用于外部位置给定
END_VAR
VAR_IN_OUT
    Axis          : AXIS_REF;        // 链接到 NC 轴
    stCmd         : ST_NcCommand;
    stPar         : ST_NcPar;
    stState       : ST_NcState;
END_VAR
VAR
    fbPower       : MC_Power;
    fbReset       : MC_Reset;
    fbHome        : MC_Home;
    fbSetPosition : MC_SetPosition;
    fbJog         : MC_Jog;
    fbMoveAbs     : MC_MoveAbsolute;
    fbMoveRel     : MC_MoveRelative;
    fbMoveAdd     : MC_MoveAdditive;
    fbMoveModulo  : MC_MoveModulo;
    fbMoveVelo    : MC_MoveVelocity;
    fbMoveContAbs : MC_MoveContinuousAbsolute;
    fbMoveContRel : MC_MoveContinuousRelative;
    fbHalt        : MC_Halt;
    fbStop        : MC_Stop;
    fbSuper       : MC_MoveSuperImposed;
    fbAbortSuper  : MC_AbortSuperposition;
    fbSetOverride : MC_SetOverride;
    fbExtEnable   : MC_ExtSetPointGenEnable;
    fbExtDisable  : MC_ExtSetPointGenDisable;
    fbWriteMode   : MC_WriteDriveOperationMode;
    fbReadMode    : MC_ReadDriveOperationMode;
    fbTorque      : MC_TorqueControl;
    fbReadStatus  : MC_ReadStatus;
    fbReadPos     : MC_ReadActualPosition;
    fbReadVelo    : MC_ReadActualVelocity;
    fbReadError   : MC_ReadAxisError;
    fbReadPar     : MC_ReadParameter;
    fbWritePar    : MC_WriteParameter;
    fbReadBoolPar : MC_ReadBoolParameter;
    fbWriteBoolPar: MC_WriteBoolParameter;
    fbReadParSet  : MC_ReadParameterSet;
    fbReadDrvAddr : MC_ReadDriveAddress;
    fbTouchProbe  : MC_TouchProbe;
    fbAbortTrig   : MC_AbortTrigger;
    fbCalcDyn     : MC_CalcDynamicsByRampTime;
    stParSet      : ST_AxisParameterSet;
    stTrigger     : TRIGGER_REF;
    eBuffer       : MC_BufferMode;
    eDirection    : MC_Direction;
    eHomeMode     : MC_HomingMode;
    eJogMode      : E_JogMode;
    eModeReq      : E_DriveOperationMode;
    nModeButton   : INT;             // 上次按的模式按钮：1 默认，2 CSP，3 CSV
    bModeExec     : BOOL;
    bPowerReq     : BOOL;
    bTorqueUsed   : BOOL;            // 使用过转矩模式，还没有确认切回
    bExtRun       : BOOL;            // 外部给定正在输出
    fExtCenter    : LREAL;
    fExtAmp       : LREAL;
    fExtTper      : LREAL;
    fExtTime      : LREAL;
    fExtOmega     : LREAL;
    fExtPos       : LREAL;
    fExtVelo      : LREAL;
    fExtAcc       : LREAL;
    nExtDir       : DINT;
END_VAR
VAR CONSTANT
    cTwoPi        : LREAL := 6.28318530717959;
END_VAR
//--
// ---------- 1. 刷新轴状态，每周期一次 ----------
Axis.ReadStatus();

// ---------- 2. 画面上的选项转换为库的枚举 ----------
CASE stPar.nBufferMode OF
    1: eBuffer := MC_BufferMode.MC_Buffered;
    2: eBuffer := MC_BufferMode.MC_BlendingLow;
    3: eBuffer := MC_BufferMode.MC_BlendingPrevious;
    4: eBuffer := MC_BufferMode.MC_BlendingNext;
    5: eBuffer := MC_BufferMode.MC_BlendingHigh;
ELSE
    eBuffer := MC_BufferMode.MC_Aborting;
END_CASE
CASE stPar.nDirection OF
    2: eDirection := MC_Direction.MC_Shortest_Way;
    3: eDirection := MC_Direction.MC_Negative_Direction;
    4: eDirection := MC_Direction.MC_Current_Direction;
ELSE
    eDirection := MC_Direction.MC_Positive_Direction;
END_CASE
CASE stPar.nHomeMode OF
    0: eHomeMode := MC_HomingMode.MC_DefaultHoming;
    2: eHomeMode := MC_HomingMode.MC_ForceCalibration;
    3: eHomeMode := MC_HomingMode.MC_ResetCalibration;
ELSE
    eHomeMode := MC_HomingMode.MC_Direct;
END_CASE
CASE stPar.nJogMode OF
    0: eJogMode := E_JogMode.MC_JOGMODE_STANDARD_SLOW;
    1: eJogMode := E_JogMode.MC_JOGMODE_STANDARD_FAST;
    3: eJogMode := E_JogMode.MC_JOGMODE_INCHING;
ELSE
    eJogMode := E_JogMode.MC_JOGMODE_CONTINOUS;
END_CASE

// ---------- 3. 使能、复位、位置设定 ----------
// 在转矩模式下断开过使能时，先确认已切回位置或速度模式，再允许使能（倍福手册的安全提示）
stState.bTorqueLock := bTorqueUsed AND NOT fbPower.Status;
bPowerReq := stCmd.Power.bExecute AND NOT stState.bTorqueLock;
fbPower(Axis := Axis, Enable := bPowerReq, Enable_Positive := bPowerReq, Enable_Negative := bPowerReq, Override := LIMIT(0.0, stPar.fOverride, 100.0));
F_McResult(stCmd := stCmd.Power, bDone := fbPower.Status, bBusy := fbPower.Busy, bActive := fbPower.Active, bAborted := FALSE, bError := fbPower.Error, nErrorId := fbPower.ErrorID, bLatch := FALSE);

fbReset(Axis := Axis, Execute := stCmd.Reset.bExecute);
F_McResult(stCmd := stCmd.Reset, bDone := fbReset.Done, bBusy := fbReset.Busy, bActive := fbReset.Busy, bAborted := FALSE, bError := fbReset.Error, nErrorId := fbReset.ErrorID, bLatch := TRUE);

fbHome(Axis := Axis, Execute := stCmd.Home.bExecute, Position := stPar.fHomePos, HomingMode := eHomeMode);
F_McResult(stCmd := stCmd.Home, bDone := fbHome.Done, bBusy := fbHome.Busy, bActive := fbHome.Active, bAborted := fbHome.CommandAborted, bError := fbHome.Error, nErrorId := fbHome.ErrorID, bLatch := TRUE);

fbSetPosition(Axis := Axis, Execute := stCmd.SetPosition.bExecute, Position := stPar.fSetPos, Mode := stPar.bSetPosRel);
F_McResult(stCmd := stCmd.SetPosition, bDone := fbSetPosition.Done, bBusy := fbSetPosition.Busy, bActive := fbSetPosition.Busy, bAborted := FALSE, bError := fbSetPosition.Error, nErrorId := fbSetPosition.ErrorID, bLatch := TRUE);

// ---------- 4. 点动 ----------
// 两个方向同时按下时都不执行
fbJog(Axis := Axis, JogForward := stCmd.JogFwd.bExecute AND NOT stCmd.JogBwd.bExecute,
      JogBackwards := stCmd.JogBwd.bExecute AND NOT stCmd.JogFwd.bExecute, Mode := eJogMode, Position := stPar.fJogStep,
      Velocity := stPar.fJogVelocity, Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk);
F_McResult(stCmd := stCmd.JogFwd, bDone := fbJog.Done, bBusy := fbJog.Busy, bActive := fbJog.Busy, bAborted := fbJog.CommandAborted, bError := fbJog.Error, nErrorId := fbJog.ErrorID, bLatch := FALSE);
F_McResult(stCmd := stCmd.JogBwd, bDone := fbJog.Done, bBusy := fbJog.Busy, bActive := fbJog.Busy, bAborted := fbJog.CommandAborted, bError := fbJog.Error, nErrorId := fbJog.ErrorID, bLatch := FALSE);

// ---------- 5. 定位和速度运动 ----------
fbMoveAbs(Axis := Axis, Execute := stCmd.MoveAbs.bExecute, Position := stPar.fPosition, Velocity := stPar.fVelocity,
          Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk, BufferMode := eBuffer);
F_McResult(stCmd := stCmd.MoveAbs, bDone := fbMoveAbs.Done, bBusy := fbMoveAbs.Busy, bActive := fbMoveAbs.Active, bAborted := fbMoveAbs.CommandAborted, bError := fbMoveAbs.Error, nErrorId := fbMoveAbs.ErrorID, bLatch := TRUE);

fbMoveRel(Axis := Axis, Execute := stCmd.MoveRel.bExecute, Distance := stPar.fDistance, Velocity := stPar.fVelocity,
          Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk, BufferMode := eBuffer);
F_McResult(stCmd := stCmd.MoveRel, bDone := fbMoveRel.Done, bBusy := fbMoveRel.Busy, bActive := fbMoveRel.Active, bAborted := fbMoveRel.CommandAborted, bError := fbMoveRel.Error, nErrorId := fbMoveRel.ErrorID, bLatch := TRUE);

fbMoveAdd(Axis := Axis, Execute := stCmd.MoveAdd.bExecute, Distance := stPar.fDistance, Velocity := stPar.fVelocity,
          Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk, BufferMode := eBuffer);
F_McResult(stCmd := stCmd.MoveAdd, bDone := fbMoveAdd.Done, bBusy := fbMoveAdd.Busy, bActive := fbMoveAdd.Active, bAborted := fbMoveAdd.CommandAborted, bError := fbMoveAdd.Error, nErrorId := fbMoveAdd.ErrorID, bLatch := TRUE);

fbMoveModulo(Axis := Axis, Execute := stCmd.MoveModulo.bExecute, Position := stPar.fModuloPos, Velocity := stPar.fVelocity,
             Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk, Direction := eDirection, BufferMode := eBuffer);
F_McResult(stCmd := stCmd.MoveModulo, bDone := fbMoveModulo.Done, bBusy := fbMoveModulo.Busy, bActive := fbMoveModulo.Active, bAborted := fbMoveModulo.CommandAborted, bError := fbMoveModulo.Error, nErrorId := fbMoveModulo.ErrorID, bLatch := TRUE);

fbMoveVelo(Axis := Axis, Execute := stCmd.MoveVelo.bExecute, Velocity := stPar.fVelocity, Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk,
           Direction := eDirection, BufferMode := eBuffer);
F_McResult(stCmd := stCmd.MoveVelo, bDone := fbMoveVelo.InVelocity, bBusy := fbMoveVelo.Busy, bActive := fbMoveVelo.Active, bAborted := fbMoveVelo.CommandAborted, bError := fbMoveVelo.Error, nErrorId := fbMoveVelo.ErrorID, bLatch := TRUE);

fbMoveContAbs(Axis := Axis, Execute := stCmd.MoveContAbs.bExecute, Position := stPar.fPosition, Velocity := stPar.fVelocity,
              EndVelocity := stPar.fEndVelocity, Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk, BufferMode := eBuffer);
F_McResult(stCmd := stCmd.MoveContAbs, bDone := fbMoveContAbs.InEndVelocity, bBusy := fbMoveContAbs.Busy, bActive := fbMoveContAbs.Active, bAborted := fbMoveContAbs.CommandAborted, bError := fbMoveContAbs.Error, nErrorId := fbMoveContAbs.ErrorID, bLatch := TRUE);

fbMoveContRel(Axis := Axis, Execute := stCmd.MoveContRel.bExecute, Distance := stPar.fDistance, Velocity := stPar.fVelocity,
              EndVelocity := stPar.fEndVelocity, Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk, BufferMode := eBuffer);
F_McResult(stCmd := stCmd.MoveContRel, bDone := fbMoveContRel.InEndVelocity, bBusy := fbMoveContRel.Busy, bActive := fbMoveContRel.Active, bAborted := fbMoveContRel.CommandAborted, bError := fbMoveContRel.Error, nErrorId := fbMoveContRel.ErrorID, bLatch := TRUE);

// ---------- 6. 停止 ----------
// MC_Halt 停下后可以立即接收新指令；MC_Stop 在按钮松开之前锁住轴
fbHalt(Axis := Axis, Execute := stCmd.Halt.bExecute, Deceleration := stPar.fDec, Jerk := stPar.fJerk);
F_McResult(stCmd := stCmd.Halt, bDone := fbHalt.Done, bBusy := fbHalt.Busy, bActive := fbHalt.Active, bAborted := fbHalt.CommandAborted, bError := fbHalt.Error, nErrorId := fbHalt.ErrorID, bLatch := TRUE);
fbStop(Axis := Axis, Execute := stCmd.Stop.bExecute, Deceleration := stPar.fDec, Jerk := stPar.fJerk);
F_McResult(stCmd := stCmd.Stop, bDone := fbStop.Done, bBusy := fbStop.Busy, bActive := fbStop.Active, bAborted := fbStop.CommandAborted, bError := fbStop.Error, nErrorId := fbStop.ErrorID, bLatch := TRUE);

// ---------- 7. 叠加运动和倍率 ----------
fbSuper(Axis := Axis, Execute := stCmd.SuperImposed.bExecute, Mode := E_SuperpositionMode.SUPERPOSITIONMODE_VELOREDUCTION_ADDITIVEMOTION,
        Distance := stPar.fSuperDist, VelocityDiff := stPar.fSuperVelo, Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk,
        VelocityProcess := stPar.fVelocity, Length := stPar.fSuperLength);
F_McResult(stCmd := stCmd.SuperImposed, bDone := fbSuper.Done, bBusy := fbSuper.Busy, bActive := fbSuper.Active, bAborted := fbSuper.CommandAborted, bError := fbSuper.Error, nErrorId := fbSuper.ErrorID, bLatch := TRUE);
fbAbortSuper(Axis := Axis, Execute := stCmd.AbortSuper.bExecute);
F_McResult(stCmd := stCmd.AbortSuper, bDone := fbAbortSuper.Done, bBusy := fbAbortSuper.Busy, bActive := fbAbortSuper.Busy, bAborted := FALSE, bError := fbAbortSuper.Error, nErrorId := fbAbortSuper.ErrorID, bLatch := TRUE);

// 与 MC_Power 的 Override 使用同一个倍率，两者写的是同一个 NC 变量
fbSetOverride(Axis := Axis, Enable := stCmd.SetOverride.bExecute, VelFactor := LIMIT(0.0, stPar.fOverride, 100.0) / 100.0);
F_McResult(stCmd := stCmd.SetOverride, bDone := fbSetOverride.Enabled, bBusy := fbSetOverride.Busy, bActive := fbSetOverride.Busy, bAborted := FALSE, bError := fbSetOverride.Error, nErrorId := fbSetOverride.ErrorID, bLatch := FALSE);

// ---------- 8. 外部位置给定：正弦往复 ----------
// 静止时打开开关开始；关闭后走完当前周期回到起点，速度为 0 时再退出
IF stCmd.ExtGen.bExecute AND NOT bExtRun AND fbPower.Status AND Axis.Status.StandStill AND NOT Axis.Status.ExtSetPointGenEnabled THEN
    fExtCenter := Axis.NcToPlc.SetPos;
    fExtAmp := stPar.fExtAmplitude;
    fExtTper := MAX(stPar.fExtPeriod, 0.5);
    fExtOmega := cTwoPi / fExtTper;
    fExtTime := 0.0;
    bExtRun := TRUE;
END_IF
IF Axis.Status.Error OR NOT fbPower.Status THEN
    bExtRun := FALSE;
    stCmd.ExtGen.bExecute := FALSE;
END_IF
IF bExtRun THEN
    fExtTime := fExtTime + fCycle;
    IF fExtTime >= fExtTper THEN
        fExtTime := fExtTime - fExtTper;
        IF NOT stCmd.ExtGen.bExecute THEN
            fExtTime := 0.0;
            bExtRun := FALSE;                    // 已回到起点且速度为 0，本周期输出最后一个点
        END_IF
    END_IF
    fExtPos := fExtCenter + 0.5 * fExtAmp * (1.0 - COS(fExtOmega * fExtTime));
    fExtVelo := 0.5 * fExtAmp * fExtOmega * SIN(fExtOmega * fExtTime);
    fExtAcc := 0.5 * fExtAmp * fExtOmega * fExtOmega * COS(fExtOmega * fExtTime);
    IF fExtVelo > 0.0 THEN
        nExtDir := 1;
    ELSIF fExtVelo < 0.0 THEN
        nExtDir := -1;
    ELSE
        nExtDir := 0;
    END_IF
    MC_ExtSetPointGenFeed(Position := fExtPos, Velocity := fExtVelo, Acceleration := fExtAcc, Direction := nExtDir, Axis := Axis);
END_IF
fbExtEnable(Axis := Axis, Execute := bExtRun, Position := fExtCenter, PositionType := E_PositionType.POSITIONTYPE_ABSOLUTE);
fbExtDisable(Axis := Axis, Execute := Axis.Status.ExtSetPointGenEnabled AND NOT bExtRun);
F_McResult(stCmd := stCmd.ExtGen, bDone := Axis.Status.ExtSetPointGenEnabled, bBusy := bExtRun, bActive := Axis.Status.ExtSetPointGenEnabled, bAborted := FALSE,
           bError := fbExtEnable.Error OR fbExtDisable.Error, nErrorId := SEL(fbExtEnable.Error, fbExtDisable.ErrorID, fbExtEnable.ErrorID), bLatch := FALSE);

// ---------- 9. 驱动器模式：CSP、CSV、CST ----------
// CSP 和 CSV 用 MC_WriteDriveOperationMode 切换，只在静止时执行；CST 由 MC_TorqueControl 自动切换
IF NOT bModeExec THEN
    IF stCmd.ModeDefault.bExecute THEN
        eModeReq := E_DriveOperationMode.DriveOperationMode_Default;
        nModeButton := 1;
    ELSIF stCmd.ModeCsp.bExecute THEN
        eModeReq := E_DriveOperationMode.DriveOperationMode_Pos1;
        nModeButton := 2;
    ELSIF stCmd.ModeCsv.bExecute THEN
        eModeReq := E_DriveOperationMode.DriveOperationMode_Velo1;
        nModeButton := 3;
    END_IF
END_IF
bModeExec := (stCmd.ModeDefault.bExecute OR stCmd.ModeCsp.bExecute OR stCmd.ModeCsv.bExecute) AND (bModeExec OR Axis.Status.NotMoving);
fbWriteMode(Axis := Axis, Execute := bModeExec, DriveOperationMode := eModeReq);
F_McResult(stCmd := stCmd.ModeDefault, bDone := fbWriteMode.Done AND nModeButton = 1, bBusy := fbWriteMode.Busy AND nModeButton = 1, bActive := fbWriteMode.Busy AND nModeButton = 1,
           bAborted := FALSE, bError := fbWriteMode.Error AND nModeButton = 1, nErrorId := fbWriteMode.ErrorID, bLatch := TRUE);
F_McResult(stCmd := stCmd.ModeCsp, bDone := fbWriteMode.Done AND nModeButton = 2, bBusy := fbWriteMode.Busy AND nModeButton = 2, bActive := fbWriteMode.Busy AND nModeButton = 2,
           bAborted := FALSE, bError := fbWriteMode.Error AND nModeButton = 2, nErrorId := fbWriteMode.ErrorID, bLatch := TRUE);
F_McResult(stCmd := stCmd.ModeCsv, bDone := fbWriteMode.Done AND nModeButton = 3, bBusy := fbWriteMode.Busy AND nModeButton = 3, bActive := fbWriteMode.Busy AND nModeButton = 3,
           bAborted := FALSE, bError := fbWriteMode.Error AND nModeButton = 3, nErrorId := fbWriteMode.ErrorID, bLatch := TRUE);

fbTorque(Axis := Axis, Execute := stCmd.Torque.bExecute, ContinuousUpdate := TRUE, Relative := FALSE, Torque := stPar.fTorque, TorqueRamp := stPar.fTorqueRamp,
         VelocityLimitHigh := stPar.fTorqueVeloHi, VelocityLimitLow := stPar.fTorqueVeloLo, BufferMode := MC_BufferMode.MC_Aborting);
F_McResult(stCmd := stCmd.Torque, bDone := fbTorque.InTorque, bBusy := fbTorque.Busy, bActive := fbTorque.Active, bAborted := fbTorque.CommandAborted, bError := fbTorque.Error, nErrorId := fbTorque.ErrorID, bLatch := TRUE);
IF fbTorque.Active THEN
    bTorqueUsed := TRUE;
END_IF

// 模式变化后自动读回，确认驱动器实际所处的模式
fbReadMode(Axis := Axis, Execute := stCmd.ModeRead.bExecute OR fbWriteMode.Done OR fbTorque.Active OR (bTorqueUsed AND (fbHalt.Done OR fbStop.Done)));
F_McResult(stCmd := stCmd.ModeRead, bDone := fbReadMode.Done, bBusy := fbReadMode.Busy, bActive := fbReadMode.Busy, bAborted := FALSE, bError := fbReadMode.Error, nErrorId := fbReadMode.ErrorID, bLatch := TRUE);
IF fbReadMode.Done THEN
    CASE fbReadMode.DriveOperationMode OF
        E_DriveOperationMode.DriveOperationMode_Torque: stState.sDriveMode := 'CST torque';
        E_DriveOperationMode.DriveOperationMode_Velo1, E_DriveOperationMode.DriveOperationMode_Velo2: stState.sDriveMode := 'CSV velocity';
        E_DriveOperationMode.DriveOperationMode_Pos1, E_DriveOperationMode.DriveOperationMode_Pos2: stState.sDriveMode := 'CSP position';
        E_DriveOperationMode.DriveOperationMode_Default: stState.sDriveMode := 'NC default';
    ELSE
        stState.sDriveMode := 'Other mode';
    END_CASE
    IF NOT fbTorque.Active AND fbReadMode.DriveOperationMode <> E_DriveOperationMode.DriveOperationMode_Torque THEN
        bTorqueUsed := FALSE;
    END_IF
ELSIF fbReadMode.Error THEN
    stState.sDriveMode := 'Read failed';
END_IF

// ---------- 10. 读取和参数 ----------
fbReadStatus(Axis := Axis, Enable := TRUE);
stState.bStatusValid := fbReadStatus.Valid;
fbReadPos(Axis := Axis, Enable := TRUE);
stState.fReadPos := fbReadPos.Position;
fbReadVelo(Axis := Axis, Enable := TRUE);
stState.fReadVelo := fbReadVelo.ActualVelocity;
fbReadError(Axis := Axis, Enable := TRUE);
stState.nReadError := fbReadError.AxisErrorID;

fbReadPar(Axis := Axis, Enable := stCmd.ReadPar.bExecute, ParameterNumber := MC_AxisParameter.AxisMaxVelocity, ReadMode := E_ReadMode.READMODE_CYCLIC);
IF fbReadPar.Valid THEN
    stState.fMaxVelocity := fbReadPar.Value;
END_IF
F_McResult(stCmd := stCmd.ReadPar, bDone := fbReadPar.Valid, bBusy := fbReadPar.Busy, bActive := fbReadPar.Busy, bAborted := FALSE,
           bError := fbReadPar.Error, nErrorId := fbReadPar.ErrorID, bLatch := FALSE);

fbWritePar(Axis := Axis, Execute := stCmd.WritePar.bExecute, ParameterNumber := MC_AxisParameter.AxisMaxPosLagValue, Value := stPar.fMaxLag);
F_McResult(stCmd := stCmd.WritePar, bDone := fbWritePar.Done, bBusy := fbWritePar.Busy, bActive := fbWritePar.Busy, bAborted := FALSE, bError := fbWritePar.Error, nErrorId := fbWritePar.ErrorID, bLatch := TRUE);

fbReadBoolPar(Axis := Axis, Enable := stCmd.ReadBoolPar.bExecute, ParameterNumber := MC_AxisParameter.AxisEnPositionLagMonitoring, ReadMode := E_ReadMode.READMODE_CYCLIC);
IF fbReadBoolPar.Valid THEN
    stState.bLagMonitor := fbReadBoolPar.Value;
END_IF
F_McResult(stCmd := stCmd.ReadBoolPar, bDone := fbReadBoolPar.Valid, bBusy := fbReadBoolPar.Busy, bActive := fbReadBoolPar.Busy, bAborted := FALSE,
           bError := fbReadBoolPar.Error, nErrorId := fbReadBoolPar.ErrorID, bLatch := FALSE);

fbWriteBoolPar(Axis := Axis, Execute := stCmd.WriteBoolPar.bExecute, ParameterNumber := MC_AxisParameter.AxisEnPositionLagMonitoring, Value := stPar.bLagMonitor);
F_McResult(stCmd := stCmd.WriteBoolPar, bDone := fbWriteBoolPar.Done, bBusy := fbWriteBoolPar.Busy, bActive := fbWriteBoolPar.Busy, bAborted := FALSE, bError := fbWriteBoolPar.Error, nErrorId := fbWriteBoolPar.ErrorID, bLatch := TRUE);

fbReadParSet(Parameter := stParSet, Axis := Axis, Execute := stCmd.ReadParSet.bExecute);
F_McResult(stCmd := stCmd.ReadParSet, bDone := fbReadParSet.Done, bBusy := fbReadParSet.Busy, bActive := fbReadParSet.Busy, bAborted := FALSE, bError := fbReadParSet.Error, nErrorId := fbReadParSet.ErrorID, bLatch := TRUE);
IF fbReadParSet.Done THEN
    stState.fParKp := stParSet.fCtrlPosKp;
    stState.fParLagMax := stParSet.fCtrlPosDiffMax;
END_IF

fbReadDrvAddr(Axis := Axis, Execute := stCmd.ReadDriveAddr.bExecute);
F_McResult(stCmd := stCmd.ReadDriveAddr, bDone := fbReadDrvAddr.Done, bBusy := fbReadDrvAddr.Busy, bActive := fbReadDrvAddr.Busy, bAborted := FALSE, bError := fbReadDrvAddr.Error, nErrorId := fbReadDrvAddr.ErrorID, bLatch := TRUE);
IF fbReadDrvAddr.Done THEN
    stState.nDriveChannel := fbReadDrvAddr.DriveAddress.Channel;
    stTrigger.EncoderID := DWORD_TO_UDINT(fbReadDrvAddr.DriveAddress.NcEncoderId);
END_IF

fbCalcDyn(Velocity := stPar.fVelocity, RampTime := 0.5, Stiffness := 0.5);
stState.fCalcAcc := fbCalcDyn.Acceleration;

// ---------- 11. 探针（需要支持锁存的编码器或驱动器） ----------
stTrigger.TouchProbe := E_TouchProbe.TouchProbe1;
stTrigger.SignalSource := E_SignalSource.SignalSource_Default;
stTrigger.Edge := E_SignalEdge.RisingEdge;
stTrigger.Mode := E_TouchProbeMode.TOUCHPROBEMODE_SINGLE;
stTrigger.ModuloPositions := FALSE;
fbTouchProbe(Axis := Axis, TriggerInput := stTrigger, Execute := stCmd.TouchProbe.bExecute, WindowOnly := stPar.bProbeWindow,
             FirstPosition := stPar.fProbeFirst, LastPosition := stPar.fProbeLast);
F_McResult(stCmd := stCmd.TouchProbe, bDone := fbTouchProbe.Done, bBusy := fbTouchProbe.Busy, bActive := fbTouchProbe.Busy, bAborted := fbTouchProbe.CommandAborted, bError := fbTouchProbe.Error, nErrorId := fbTouchProbe.ErrorID, bLatch := TRUE);
IF fbTouchProbe.Done THEN
    stState.fProbePos := fbTouchProbe.RecordedPosition;
END_IF
fbAbortTrig(Axis := Axis, TriggerInput := stTrigger, Execute := stCmd.AbortTrigger.bExecute);
F_McResult(stCmd := stCmd.AbortTrigger, bDone := fbAbortTrig.Done, bBusy := fbAbortTrig.Busy, bActive := fbAbortTrig.Busy, bAborted := FALSE, bError := fbAbortTrig.Error, nErrorId := fbAbortTrig.ErrorID, bLatch := TRUE);

// ---------- 12. 状态输出 ----------
CASE Axis.Status.MotionState OF
    MC_AxisStates.MC_AXISSTATE_DISABLED: stState.sMotionState := 'Disabled';
    MC_AxisStates.MC_AXISSTATE_STANDSTILL: stState.sMotionState := 'Standstill';
    MC_AxisStates.MC_AXISSTATE_ERRORSTOP: stState.sMotionState := 'ErrorStop';
    MC_AxisStates.MC_AXISSTATE_STOPPING: stState.sMotionState := 'Stopping';
    MC_AxisStates.MC_AXISSTATE_HOMING: stState.sMotionState := 'Homing';
    MC_AxisStates.MC_AXISSTATE_DISCRETEMOTION: stState.sMotionState := 'Discrete motion';
    MC_AxisStates.MC_AXISSTATE_CONTINOUSMOTION: stState.sMotionState := 'Continuous motion';
    MC_AxisStates.MC_AXISSTATE_SYNCHRONIZEDMOTION: stState.sMotionState := 'Synchronized motion';
ELSE
    stState.sMotionState := 'Unknown';
END_CASE
stState.fSetPos := Axis.NcToPlc.SetPos;
stState.fActPos := Axis.NcToPlc.ActPos;
stState.fPosDiff := Axis.NcToPlc.PosDiff;
stState.fModuloPos := Axis.NcToPlc.ModuloActPos;
stState.fSetVelo := Axis.NcToPlc.SetVelo;
stState.fActVelo := Axis.NcToPlc.ActVelo;
stState.fSetAcc := Axis.NcToPlc.SetAcc;
stState.fTargetPos := Axis.NcToPlc.TargetPos;
stState.fSetTorque := Axis.NcToPlc.SetTorque;
stState.fActTorque := Axis.NcToPlc.ActTorque;
stState.bPowerOn := fbPower.Status;
stState.bError := Axis.Status.Error;
stState.nErrorId := Axis.Status.ErrorId;
stState.bReady := fbPower.Status AND NOT Axis.Status.Error;
stState.bMoving := Axis.Status.Moving;
stState.bStandStill := Axis.Status.NotMoving;
stState.bConstVelo := Axis.Status.ConstantVelocity;
stState.bAccelerating := Axis.Status.Accelerating;
stState.bDecelerating := Axis.Status.Decelerating;
stState.bInTarget := Axis.Status.InTargetPosition;
stState.bHomed := Axis.Status.Homed;
stState.bHasJob := Axis.Status.HasJob;
stState.bCoupled := Axis.Status.Coupled;
stState.bSoftMin := Axis.Status.SoftLimitMinExceeded;
stState.bSoftMax := Axis.Status.SoftLimitMaxExceeded;
stState.bIoInvalid := Axis.Status.IoDataInvalid;
stState.bDriveError := Axis.Status.DriveDeviceError;

//== FUNCTION_BLOCK FB_NcCoupling POUs/Motion/NC
// 主从轴耦合：电子齿轮和相位偏移（Tc2_MC2）
FUNCTION_BLOCK FB_NcCoupling
VAR_IN_OUT
    Master        : AXIS_REF;
    Slave         : AXIS_REF;
    stCmd         : ST_CoupleCommand;
    stPar         : ST_CouplePar;
END_VAR
VAR
    fbGearIn      : MC_GearIn;
    fbGearInDyn   : MC_GearInDyn;
    fbGearOut     : MC_GearOut;
    fbPhasingAbs  : MC_PhasingAbsolute;
    fbPhasingRel  : MC_PhasingRelative;
    fbHaltPhasing : MC_HaltPhasing;
END_VAR
//--
// 分母为 0 时不执行
fbGearIn(Master := Master, Slave := Slave, Execute := stCmd.GearIn.bExecute AND stPar.nDenominator > 0, RatioNumerator := stPar.fNumerator,
         RatioDenominator := stPar.nDenominator, Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk);
F_McResult(stCmd := stCmd.GearIn, bDone := fbGearIn.InGear, bBusy := fbGearIn.Busy, bActive := fbGearIn.Active, bAborted := fbGearIn.CommandAborted, bError := fbGearIn.Error, nErrorId := fbGearIn.ErrorID, bLatch := TRUE);

// 动态速比：开关打开期间可以随时改 fGearRatio。关闭开关不会解除耦合，解除用 MC_GearOut
fbGearInDyn(Master := Master, Slave := Slave, Enable := stCmd.GearInDyn.bExecute, GearRatio := stPar.fGearRatio, Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk);
F_McResult(stCmd := stCmd.GearInDyn, bDone := fbGearInDyn.InGear, bBusy := fbGearInDyn.Busy, bActive := fbGearInDyn.Active, bAborted := fbGearInDyn.CommandAborted, bError := fbGearInDyn.Error, nErrorId := fbGearInDyn.ErrorID, bLatch := FALSE);

// 解除耦合后，从轴保持当时的速度继续运行，需要再用 MC_Halt 停止
fbGearOut(Slave := Slave, Execute := stCmd.GearOut.bExecute);
F_McResult(stCmd := stCmd.GearOut, bDone := fbGearOut.Done, bBusy := fbGearOut.Busy, bActive := fbGearOut.Busy, bAborted := FALSE, bError := fbGearOut.Error, nErrorId := fbGearOut.ErrorID, bLatch := TRUE);

fbPhasingAbs(Master := Master, Slave := Slave, Execute := stCmd.PhasingAbs.bExecute, PhaseShift := stPar.fPhaseShift, Velocity := stPar.fPhaseVelo, Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk);
F_McResult(stCmd := stCmd.PhasingAbs, bDone := fbPhasingAbs.Done, bBusy := fbPhasingAbs.Busy, bActive := fbPhasingAbs.Active, bAborted := fbPhasingAbs.CommandAborted, bError := fbPhasingAbs.Error, nErrorId := fbPhasingAbs.ErrorID, bLatch := TRUE);
fbPhasingRel(Master := Master, Slave := Slave, Execute := stCmd.PhasingRel.bExecute, PhaseShift := stPar.fPhaseShift, Velocity := stPar.fPhaseVelo, Acceleration := stPar.fAcc, Deceleration := stPar.fDec, Jerk := stPar.fJerk);
F_McResult(stCmd := stCmd.PhasingRel, bDone := fbPhasingRel.Done, bBusy := fbPhasingRel.Busy, bActive := fbPhasingRel.Active, bAborted := fbPhasingRel.CommandAborted, bError := fbPhasingRel.Error, nErrorId := fbPhasingRel.ErrorID, bLatch := TRUE);
fbHaltPhasing(Master := Master, Slave := Slave, Execute := stCmd.HaltPhasing.bExecute, Deceleration := stPar.fDec, Jerk := stPar.fJerk);
F_McResult(stCmd := stCmd.HaltPhasing, bDone := fbHaltPhasing.Done, bBusy := fbHaltPhasing.Busy, bActive := fbHaltPhasing.Active, bAborted := fbHaltPhasing.CommandAborted, bError := fbHaltPhasing.Error, nErrorId := fbHaltPhasing.ErrorID, bLatch := TRUE);

//== FUNCTION_BLOCK FB_NcDemo POUs/Motion/NC
// 自动演示：使能、设零点、绝对定位、相对定位、速度运行、停止、回到 0
FUNCTION_BLOCK FB_NcDemo
VAR_INPUT
    bStart        : BOOL;            // 启动（上升沿）
    bStop         : BOOL;            // 停止（上升沿）
END_VAR
VAR_IN_OUT
    stCmd         : ST_NcCommand;
    stPar         : ST_NcPar;
    stState       : ST_NcState;
END_VAR
VAR_OUTPUT
    bRunning      : BOOL;
    sStep         : STRING(60);
END_VAR
VAR
    nStep         : INT;             // 0 空闲
    nOld          : INT;
    fbStart       : R_TRIG;
    fbStop        : R_TRIG;
    fbTimeout     : TON;
    fbWait        : TON;
    stSaved       : ST_NcPar;        // 演示前的参数，结束后恢复
END_VAR
//--
fbStart(CLK := bStart);
fbStop(CLK := bStop);
IF fbStart.Q AND nStep = 0 AND NOT stState.bError THEN
    stSaved := stPar;
    stPar.fOverride := 100.0;
    stPar.nBufferMode := 0;
    stPar.nDirection := 1;
    stPar.nHomeMode := 1;
    stPar.fHomePos := 0.0;
    stPar.fVelocity := 180.0;
    stPar.fAcc := 1000.0;
    stPar.fDec := 1000.0;
    stPar.fJerk := 10000.0;
    nStep := 10;
END_IF

// 每一步先发出指令，等结果，再松开指令
fbTimeout(IN := nStep <> 0 AND nStep < 90 AND nStep = nOld, PT := T#20S);
fbWait(IN := nStep = 55 AND nStep = nOld, PT := T#2S);
nOld := nStep;
IF nStep <> 0 AND nStep < 90 THEN
    IF fbStop.Q THEN
        sStep := 'Stopped by user';
        nStep := 90;
    ELSIF stState.bError THEN
        sStep := 'Axis error';
        nStep := 90;
    ELSIF fbTimeout.Q THEN
        sStep := 'Step timeout';
        nStep := 90;
    END_IF
END_IF

CASE nStep OF
    0:
        ;
    10:
        sStep := '1 MC_Power';
        stCmd.Power.bExecute := TRUE;
        IF stState.bReady THEN
            nStep := 20;
        END_IF
    20:
        sStep := '2 MC_Home';
        stCmd.Home.bExecute := TRUE;
        IF stCmd.Home.bOld AND stCmd.Home.bDone THEN
            stCmd.Home.bExecute := FALSE;
            nStep := 30;
        ELSIF stCmd.Home.bOld AND stCmd.Home.bError THEN
            sStep := 'MC_Home failed';
            nStep := 90;
        END_IF
    30:
        sStep := '3 MC_MoveAbsolute 360';
        stPar.fPosition := 360.0;
        stCmd.MoveAbs.bExecute := TRUE;
        IF stCmd.MoveAbs.bOld AND stCmd.MoveAbs.bDone THEN
            stCmd.MoveAbs.bExecute := FALSE;
            nStep := 40;
        ELSIF stCmd.MoveAbs.bOld AND (stCmd.MoveAbs.bError OR stCmd.MoveAbs.bAborted) THEN
            sStep := 'MC_MoveAbsolute failed';
            nStep := 90;
        END_IF
    40:
        sStep := '4 MC_MoveRelative -180';
        stPar.fDistance := -180.0;
        stCmd.MoveRel.bExecute := TRUE;
        IF stCmd.MoveRel.bOld AND stCmd.MoveRel.bDone THEN
            stCmd.MoveRel.bExecute := FALSE;
            nStep := 50;
        ELSIF stCmd.MoveRel.bOld AND (stCmd.MoveRel.bError OR stCmd.MoveRel.bAborted) THEN
            sStep := 'MC_MoveRelative failed';
            nStep := 90;
        END_IF
    50:
        sStep := '5 MC_MoveVelocity';
        stCmd.MoveVelo.bExecute := TRUE;
        IF stCmd.MoveVelo.bOld AND stCmd.MoveVelo.bDone THEN
            nStep := 55;
        ELSIF stCmd.MoveVelo.bOld AND (stCmd.MoveVelo.bError OR stCmd.MoveVelo.bAborted) THEN
            sStep := 'MC_MoveVelocity failed';
            nStep := 90;
        END_IF
    55:
        IF fbWait.Q THEN
            stCmd.MoveVelo.bExecute := FALSE;
            nStep := 60;
        END_IF
    60:
        sStep := '6 MC_Halt';
        stCmd.Halt.bExecute := TRUE;
        IF stCmd.Halt.bOld AND stCmd.Halt.bDone THEN
            stCmd.Halt.bExecute := FALSE;
            nStep := 70;
        ELSIF stCmd.Halt.bOld AND stCmd.Halt.bError THEN
            sStep := 'MC_Halt failed';
            nStep := 90;
        END_IF
    70:
        sStep := '7 MC_MoveAbsolute 0';
        stPar.fPosition := 0.0;
        stCmd.MoveAbs.bExecute := TRUE;
        IF stCmd.MoveAbs.bOld AND stCmd.MoveAbs.bDone THEN
            stCmd.MoveAbs.bExecute := FALSE;
            stPar := stSaved;
            sStep := 'Finished';
            nStep := 0;
        ELSIF stCmd.MoveAbs.bOld AND (stCmd.MoveAbs.bError OR stCmd.MoveAbs.bAborted) THEN
            sStep := 'MC_MoveAbsolute failed';
            nStep := 90;
        END_IF
    90:
        // 中断：松开全部运动指令，减速停止一次，恢复参数
        stCmd.Home.bExecute := FALSE;
        stCmd.MoveAbs.bExecute := FALSE;
        stCmd.MoveRel.bExecute := FALSE;
        stCmd.MoveVelo.bExecute := FALSE;
        stCmd.Halt.bExecute := FALSE;
        nStep := 91;
    91:
        stCmd.Halt.bExecute := TRUE;
        nStep := 92;
    92:
        stCmd.Halt.bExecute := FALSE;
        stPar := stSaved;
        nStep := 0;
END_CASE
bRunning := nStep <> 0;

//== FUNCTION_BLOCK FB_MotionProfile POUs/Motion/Drive
// 位置和速度给定：梯形曲线，正好停在目标，不超过软限位
FUNCTION_BLOCK FB_MotionProfile
VAR_INPUT
    bEnable       : BOOL;            // FALSE 时跟随 fStartPos 和 fStartVelo
    fStartPos     : LREAL;           // 启动位置；bFollow=TRUE 时为实际位置
    fStartVelo    : LREAL;           // 启动速度
    bFollow       : BOOL;            // TRUE：位置取实际值，只算速度（CSV 用）
    bVeloMode     : BOOL;            // TRUE 速度方式，FALSE 位置方式
    fTarget       : LREAL;           // 位置方式的目标
    fVeloCmd      : LREAL;           // 速度方式的目标速度，带方向
    fVmax         : LREAL;           // 速度上限
    fAcc          : LREAL;           // 加速度
    fDec          : LREAL;           // 减速度
    fCycle        : LREAL;           // 任务周期（s）
    bLimit        : BOOL;            // 软限位有效
    fMin          : LREAL;
    fMax          : LREAL;
END_VAR
VAR_OUTPUT
    fPos          : LREAL;           // 位置给定
    fVelo         : LREAL;           // 速度给定
    bDone         : BOOL;            // 位置方式：给定已到目标；速度方式：达到目标速度
    bLimited      : BOOL;            // 软限位正在限制运动
END_VAR
VAR
    bInit         : BOOL;
    fDist         : LREAL;
    fGoal         : LREAL;
    fWish         : LREAL;
    fUp           : LREAL;
    fDown         : LREAL;
    fDt           : LREAL;           // 每周期最大减速量
END_VAR
//--
bLimited := FALSE;
IF NOT bEnable OR NOT bInit THEN
    fPos := fStartPos;
    fVelo := fStartVelo;
    bDone := FALSE;
    bInit := bEnable;
    RETURN;
END_IF
IF fCycle <= 0.0 OR fAcc <= 0.0 OR fDec <= 0.0 THEN
    fVelo := 0.0;                            // 参数无效时不运动
    bDone := FALSE;
    RETURN;
END_IF
IF bFollow THEN
    fPos := fStartPos;
END_IF
fDt := fDec * fCycle;

// 本周期希望的速度
IF bVeloMode THEN
    fGoal := LIMIT(-fVmax, fVeloCmd, fVmax);
ELSE
    fDist := fTarget - fPos;
    IF bLimit THEN
        fDist := LIMIT(fMin, fTarget, fMax) - fPos;
    END_IF
    IF ABS(fDist) < 1.0E-9 AND ABS(fVelo) <= fDt THEN
        fPos := fPos + fDist;
        fVelo := 0.0;
        bDone := TRUE;
        RETURN;
    END_IF
    IF fDist >= 0.0 THEN
        fGoal := MIN(fVmax, F_StopVelocity(fDist, fDec, fCycle));
    ELSE
        fGoal := -MIN(fVmax, F_StopVelocity(-fDist, fDec, fCycle));
    END_IF
END_IF
fWish := fGoal;
IF bLimit THEN
    fGoal := MIN(fGoal, F_StopVelocity(fMax - fPos, fDec, fCycle));
    fGoal := MAX(fGoal, -F_StopVelocity(fPos - fMin, fDec, fCycle));
    bLimited := bVeloMode AND fGoal <> fWish;
END_IF

// 加速和减速分别限制
IF fVelo > 0.0 THEN
    fUp := fAcc * fCycle;
    fDown := fDt;
ELSIF fVelo < 0.0 THEN
    fUp := fDt;
    fDown := fAcc * fCycle;
ELSE
    fUp := fAcc * fCycle;
    fDown := fUp;
END_IF
fVelo := LIMIT(fVelo - fDown, fGoal, fVelo + fUp);
IF NOT bFollow THEN
    fPos := fPos + fVelo * fCycle;
END_IF
bDone := bVeloMode AND ABS(fVelo - fWish) < 1.0E-6;

//== FUNCTION F_StopVelocity POUs/Motion/Drive
// 距离 fDist 内按 fDec 正好能停住的最大速度，已按周期离散计算
FUNCTION F_StopVelocity : LREAL
VAR_INPUT
    fDist         : LREAL;           // 剩余距离，小于等于 0 时返回 0
    fDec          : LREAL;           // 减速度
    fCycle        : LREAL;           // 任务周期（s）
END_VAR
//--
IF fDist <= 0.0 OR fDec <= 0.0 OR fCycle <= 0.0 THEN
    F_StopVelocity := 0.0;
    RETURN;
END_IF
F_StopVelocity := fDec * fCycle * (SQRT(0.25 + 2.0 * fDist / (fDec * fCycle * fCycle)) - 0.5);
F_StopVelocity := MIN(F_StopVelocity, fDist / fCycle);

//== FUNCTION_BLOCK FB_ServoEnable POUs/Motion/Drive
// CiA402 使能状态机：由状态字得到控制字
FUNCTION_BLOCK FB_ServoEnable
VAR_INPUT
    bEnable       : BOOL;            // TRUE 使能，FALSE 断开
    bQuickStop    : BOOL;            // TRUE 时执行驱动器的快速停止
    bReset        : BOOL;            // 故障复位（上升沿）
    nStatusWord   : UINT;            // 0x6041
END_VAR
VAR_OUTPUT
    nControlWord  : UINT;            // 0x6040
    bOperational  : BOOL;            // Operation enabled
    bFault        : BOOL;
    sState        : STRING(40);
END_VAR
VAR
    fbResetEdge   : R_TRIG;
    fbResetPulse  : TP;
END_VAR
//--
fbResetEdge(CLK := bReset);
fbResetPulse(IN := fbResetEdge.Q, PT := T#100MS);        // 保持 100 ms，保证驱动器能看到
bFault := (nStatusWord AND 16#0008) <> 0;
bOperational := (nStatusWord AND 16#006F) = 16#0027;

IF bFault THEN
    sState := 'Fault';
ELSIF bOperational THEN
    sState := 'Operation enabled';
ELSIF (nStatusWord AND 16#006F) = 16#0007 THEN
    sState := 'Quick stop active';
ELSIF (nStatusWord AND 16#006F) = 16#0023 THEN
    sState := 'Switched on';
ELSIF (nStatusWord AND 16#006F) = 16#0021 THEN
    sState := 'Ready to switch on';
ELSIF (nStatusWord AND 16#004F) = 16#0040 THEN
    sState := 'Switch on disabled';
ELSE
    sState := 'Not ready';
END_IF

IF bFault THEN
    nControlWord := SEL(fbResetPulse.Q, UINT#0, UINT#16#0080);
ELSIF bQuickStop THEN
    nControlWord := 16#0002;
ELSIF NOT bEnable THEN
    nControlWord := 0;
ELSIF (nStatusWord AND 16#006F) = 16#0021 THEN
    nControlWord := 16#0007;
ELSIF (nStatusWord AND 16#006F) = 16#0023 OR bOperational THEN
    nControlWord := 16#000F;
ELSIF (nStatusWord AND 16#006F) = 16#0007 THEN
    nControlWord := 0;                                    // 快速停止之后先回到禁止接通
ELSE
    nControlWord := 16#0006;
END_IF

//== FUNCTION_BLOCK FB_ServoCia402 POUs/Motion/Drive
// 不经过 NC，直接用 CiA402 过程数据控制一台伺服，支持 CSP、CSV、CST 三种模式
FUNCTION_BLOCK FB_ServoCia402
VAR_INPUT
    fCycle        : LREAL;           // 任务周期（s）
    bComOk        : BOOL;            // 总线数据有效
    stIn          : ST_PdoIn;        // 驱动器反馈
END_VAR
VAR_IN_OUT
    stCmd         : ST_ServoCommand;
    stPar         : ST_ServoPar;
    stState       : ST_ServoState;
END_VAR
VAR_OUTPUT
    stOut         : ST_PdoOut;       // 发给驱动器
    eTrip         : E_ServoTrip;     // 切断原因
END_VAR
VAR
    fbEnable      : FB_ServoEnable;
    fbProfile     : FB_MotionProfile;
    fbEnableTime  : TON;
    fbModeTime    : TON;
    fbStopTime    : TON;
    fbQuickTime   : TON;
    trigReset     : R_TRIG;
    trigAbs       : R_TRIG;
    trigRel       : R_TRIG;
    trigHalt      : R_TRIG;
    trigZero      : R_TRIG;
    bFirst        : BOOL := TRUE;
    bPower        : BOOL;            // 向驱动器请求使能
    bEnableOld    : BOOL;
    bSwitching    : BOOL;            // 切换模式：先在 CSV 下减速到 0
    bStopping     : BOOL;            // 断开使能前先减速
    bRun          : BOOL;            // 已使能且模式已确认
    bParOk        : BOOL;
    eMode         : E_ServoMode := E_ServoMode.CSP;
    eModeReq      : E_ServoMode := E_ServoMode.CSP;
    nRawOld       : DINT;
    nDelta        : LINT;
    nPos64        : LINT;            // 展开后的位置，计数器溢出后仍然连续
    nZero64       : LINT;            // 零点
    fActPos       : LREAL;
    fActVelo      : LREAL;
    fTarget       : LREAL;
    bHasTarget    : BOOL;            // 定位进行中
    fVeloCmd      : LREAL;
    fSetTorque    : LREAL;           // 斜坡后的转矩
    fOutTorque    : LREAL;           // 经过速度限制的转矩
    fGoalTorque   : LREAL;
    fScale        : LREAL;
    fBrakeDist    : LREAL;
END_VAR
//--
// ---------- 1. 参数检查和反馈换算 ----------
bParOk := fCycle > 0.0 AND stPar.fCountsPerUnit > 0.0 AND stPar.fVeloScale > 0.0 AND stPar.fAcc > 0.0 AND stPar.fDec > 0.0 AND stPar.fMaxVelo > 0.0
          AND stPar.fTorqueVeloLimit > 0.0 AND stPar.fSoftMax > stPar.fSoftMin;
IF bFirst THEN
    nRawOld := stIn.nActPosition;
    nPos64 := DINT_TO_LINT(stIn.nActPosition);
    bFirst := FALSE;
END_IF
IF bComOk THEN
    nDelta := DINT_TO_LINT(stIn.nActPosition) - DINT_TO_LINT(nRawOld);
    IF nDelta > 2147483647 THEN              // 32 位计数器反向溢出
        nDelta := nDelta - 4294967296;
    ELSIF nDelta < -2147483647 THEN          // 32 位计数器正向溢出
        nDelta := nDelta + 4294967296;
    END_IF
    nPos64 := nPos64 + nDelta;
    nRawOld := stIn.nActPosition;
END_IF
IF bParOk THEN
    fActPos := LINT_TO_LREAL(nPos64 - nZero64) / stPar.fCountsPerUnit;
    fActVelo := DINT_TO_LREAL(stIn.nActVelocity) / stPar.fVeloScale / stPar.fCountsPerUnit;
END_IF

// ---------- 2. 使能、监视和切断 ----------
trigReset(CLK := stCmd.bReset);
trigZero(CLK := stCmd.bSetZero);
IF trigReset.Q THEN
    eTrip := E_ServoTrip.None;
END_IF
IF trigZero.Q AND NOT bPower AND NOT fbEnable.bOperational THEN
    nZero64 := nPos64;
    fActPos := 0.0;
END_IF

IF eTrip = E_ServoTrip.None THEN
    IF NOT bParOk AND stCmd.bEnable THEN
        eTrip := E_ServoTrip.Parameter;
    ELSIF NOT bComOk AND (bPower OR stCmd.bEnable) THEN
        eTrip := E_ServoTrip.Communication;
    ELSIF fbEnable.bFault AND (bPower OR stCmd.bEnable) THEN
        eTrip := E_ServoTrip.DriveFault;
    ELSIF fbEnable.bOperational AND ABS(fActVelo) > 1.5 * stPar.fMaxVelo THEN
        eTrip := E_ServoTrip.OverSpeed;
    ELSIF bRun AND eMode = E_ServoMode.CSP AND ABS(fbProfile.fPos - fActPos) > stPar.fMaxLag THEN
        eTrip := E_ServoTrip.Lag;
    ELSIF fbModeTime.Q THEN
        eTrip := E_ServoTrip.ModeTimeout;
    ELSIF fbEnableTime.Q THEN
        eTrip := E_ServoTrip.EnableTimeout;
    END_IF
END_IF

IF eTrip <> E_ServoTrip.None THEN
    stCmd.bEnable := FALSE;                  // 复位后需要重新打开使能，不会自动启动
    bPower := FALSE;
    bStopping := FALSE;
ELSIF stCmd.bEnable AND NOT bEnableOld THEN
    bPower := TRUE;
    bStopping := FALSE;
    stCmd.bRunVelo := FALSE;                 // 使能时不带入旧的运行指令
    stCmd.bRunTorque := FALSE;
    bHasTarget := FALSE;
ELSIF NOT stCmd.bEnable AND bPower THEN
    bStopping := fbEnable.bOperational;
    fbStopTime(IN := bStopping, PT := T#10S);
    IF NOT bStopping OR fbStopTime.Q OR (ABS(fActVelo) < stPar.fStandstill AND ABS(fbProfile.fVelo) < 1.0E-6 AND eMode <> E_ServoMode.CST AND NOT bSwitching) THEN
        bPower := FALSE;
        bStopping := FALSE;
    END_IF
END_IF
IF NOT bStopping THEN
    fbStopTime(IN := FALSE);
END_IF
bEnableOld := stCmd.bEnable;

fbQuickTime(IN := eTrip <> E_ServoTrip.None, PT := T#2S);
fbEnable(bEnable := bPower, bQuickStop := eTrip <> E_ServoTrip.None AND NOT fbQuickTime.Q AND (fbEnable.bOperational OR (stIn.nStatusWord AND 16#006F) = 16#0007),
         bReset := stCmd.bReset, nStatusWord := stIn.nStatusWord);
fbEnableTime(IN := bPower AND NOT fbEnable.bOperational, PT := T#5S);

// ---------- 3. 模式选择 ----------
IF stCmd.bModeCsp THEN
    eModeReq := E_ServoMode.CSP;
ELSIF stCmd.bModeCsv THEN
    eModeReq := E_ServoMode.CSV;
ELSIF stCmd.bModeCst THEN
    eModeReq := E_ServoMode.CST;
END_IF
trigHalt(CLK := stCmd.bHalt);
IF trigHalt.Q THEN
    stCmd.bRunVelo := FALSE;
    stCmd.bRunTorque := FALSE;
    bHasTarget := FALSE;
END_IF
// 转矩模式不能自己停住：停止、断开使能和接近软限位时，转到 CSV 减速
IF eMode = E_ServoMode.CST AND fbEnable.bOperational THEN
    fBrakeDist := fActVelo * fActVelo / (2.0 * MAX(stPar.fDec, 1.0E-6)) + ABS(fActVelo) * fCycle * 10.0;
    IF trigHalt.Q OR bStopping OR (stPar.bSoftLimit AND ((fActVelo > stPar.fStandstill AND fActPos + fBrakeDist >= stPar.fSoftMax)
       OR (fActVelo < -stPar.fStandstill AND fActPos - fBrakeDist <= stPar.fSoftMin))) THEN
        eModeReq := E_ServoMode.CSV;
    END_IF
END_IF

IF NOT fbEnable.bOperational THEN
    eMode := eModeReq;                       // 未使能时直接切换
    bSwitching := FALSE;
ELSIF eModeReq <> eMode AND NOT bSwitching THEN
    bSwitching := TRUE;                      // 使能时先在 CSV 下减速到 0，再切到目标模式
    eMode := E_ServoMode.CSV;
    stCmd.bRunVelo := FALSE;
    stCmd.bRunTorque := FALSE;
    bHasTarget := FALSE;
ELSIF bSwitching AND bRun AND fbProfile.fVelo = 0.0 AND ABS(fActVelo) < stPar.fStandstill THEN
    eMode := eModeReq;
    bSwitching := FALSE;
END_IF
bRun := fbEnable.bOperational AND bPower AND stIn.nModeDisplay = eMode;
fbModeTime(IN := fbEnable.bOperational AND bPower AND stIn.nModeDisplay <> eMode, PT := T#2S);

// ---------- 4. 运动指令 ----------
trigAbs(CLK := stCmd.bMoveAbs);
trigRel(CLK := stCmd.bMoveRel);
fVeloCmd := 0.0;
IF bRun AND NOT bSwitching AND NOT bStopping THEN
    IF stCmd.bJogFwd XOR stCmd.bJogBwd THEN
        fVeloCmd := SEL(stCmd.bJogFwd, -ABS(stPar.fJogVelocity), ABS(stPar.fJogVelocity));
        bHasTarget := FALSE;
        stCmd.bRunVelo := FALSE;
    ELSIF eMode = E_ServoMode.CSP THEN
        IF trigAbs.Q THEN
            fTarget := stPar.fPosition;
            bHasTarget := TRUE;
        ELSIF trigRel.Q THEN
            fTarget := fbProfile.fPos + stPar.fDistance;
            bHasTarget := TRUE;
        END_IF
    ELSIF eMode = E_ServoMode.CSV AND stCmd.bRunVelo THEN
        fVeloCmd := stPar.fTargetVelo;
    END_IF
ELSE
    bHasTarget := FALSE;
    IF NOT bRun THEN
        stCmd.bRunVelo := FALSE;
        stCmd.bRunTorque := FALSE;
    END_IF
END_IF

// ---------- 5. 给定值 ----------
// 位置和速度给定。模式没有确认时跟随实际值，确认后从实际值平滑开始
fbProfile(bEnable := bRun AND eMode <> E_ServoMode.CST, fStartPos := fActPos, fStartVelo := SEL(eMode = E_ServoMode.CSV, 0.0, fActVelo), bFollow := eMode = E_ServoMode.CSV,
          bVeloMode := NOT bHasTarget, fTarget := fTarget, fVeloCmd := fVeloCmd,
          fVmax := SEL(bHasTarget, stPar.fMaxVelo, MIN(ABS(stPar.fVelocity), stPar.fMaxVelo)), fAcc := stPar.fAcc, fDec := stPar.fDec, fCycle := fCycle,
          bLimit := stPar.bSoftLimit, fMin := stPar.fSoftMin, fMax := stPar.fSoftMax);

// 转矩给定：先按斜坡变化，再按速度限制减小
fGoalTorque := 0.0;
IF bRun AND eMode = E_ServoMode.CST AND stCmd.bRunTorque AND NOT bStopping THEN
    fGoalTorque := LIMIT(-ABS(stPar.fMaxTorque), stPar.fTargetTorque, ABS(stPar.fMaxTorque));
END_IF
IF bRun AND eMode = E_ServoMode.CST THEN
    fSetTorque := LIMIT(fSetTorque - ABS(stPar.fTorqueRamp) * fCycle, fGoalTorque, fSetTorque + ABS(stPar.fTorqueRamp) * fCycle);
ELSE
    fSetTorque := 0.0;
END_IF
fScale := 1.0;
IF fSetTorque * fActVelo > 0.0 THEN          // 转矩在加速时才限制
    fScale := LIMIT(0.0, (stPar.fTorqueVeloLimit - ABS(fActVelo)) / (0.2 * stPar.fTorqueVeloLimit), 1.0);
END_IF
fOutTorque := fSetTorque * fScale;

// ---------- 6. 输出 ----------
stOut.nControlWord := fbEnable.nControlWord;
stOut.nMode := eMode;
IF bParOk THEN
    IF bRun AND eMode = E_ServoMode.CSP THEN
        stOut.nTargetPos := LINT_TO_DINT(LREAL_TO_LINT(fbProfile.fPos * stPar.fCountsPerUnit) + nZero64);
    ELSE
        stOut.nTargetPos := stIn.nActPosition;
    END_IF
    IF eMode = E_ServoMode.CSV AND fbEnable.bOperational AND bPower THEN
        stOut.nTargetVelo := LREAL_TO_DINT(LIMIT(-2147483000.0, fbProfile.fVelo * stPar.fCountsPerUnit * stPar.fVeloScale, 2147483000.0));
    ELSE
        stOut.nTargetVelo := 0;
    END_IF
END_IF
stOut.nTargetTorque := LREAL_TO_INT(LIMIT(-32000.0, fOutTorque * 10.0, 32000.0));

// ---------- 7. 状态 ----------
stState.sState := fbEnable.sState;
CASE eMode OF
    E_ServoMode.CSP: stState.sMode := 'CSP position';
    E_ServoMode.CSV: stState.sMode := 'CSV velocity';
    E_ServoMode.CST: stState.sMode := 'CST torque';
END_CASE
CASE eTrip OF
    E_ServoTrip.None: stState.sTrip := 'None';
    E_ServoTrip.DriveFault: stState.sTrip := 'Drive fault, see error code';
    E_ServoTrip.Lag: stState.sTrip := 'Position lag too large';
    E_ServoTrip.OverSpeed: stState.sTrip := 'Overspeed';
    E_ServoTrip.Communication: stState.sTrip := 'Fieldbus data invalid';
    E_ServoTrip.ModeTimeout: stState.sTrip := 'Mode not confirmed, check 0x6060 / 0x6061';
    E_ServoTrip.EnableTimeout: stState.sTrip := 'Enable timeout, check mains and STO';
    E_ServoTrip.Parameter: stState.sTrip := 'Invalid parameter';
END_CASE
stState.bOperational := fbEnable.bOperational;
stState.bFault := fbEnable.bFault;
stState.bTrip := eTrip <> E_ServoTrip.None;
stState.bModeOk := bRun;
stState.bSwitching := bSwitching;
stState.bMoving := ABS(fActVelo) >= stPar.fStandstill;
stState.bInPosition := bRun AND eMode = E_ServoMode.CSP AND bHasTarget AND fbProfile.bDone AND ABS(fbProfile.fPos - fActPos) <= stPar.fInPosWindow;
stState.bLimited := fbProfile.bLimited OR fScale < 1.0;
stState.fSetPos := SEL(bRun AND eMode = E_ServoMode.CSP, fActPos, fbProfile.fPos);
stState.fActPos := fActPos;
stState.fPosDiff := stState.fSetPos - fActPos;
stState.fSetVelo := SEL(bRun AND eMode <> E_ServoMode.CST, 0.0, fbProfile.fVelo);
stState.fActVelo := fActVelo;
stState.fSetTorque := fOutTorque;
stState.fActTorque := INT_TO_LREAL(stIn.nActTorque) / 10.0;
stState.nErrorCode := stIn.nErrorCode;

//== FUNCTION_BLOCK FB_ServoSim POUs/Motion/Drive
// 仿真伺服：CiA402 状态机加电机模型。没有硬件时代替真实驱动器，只用于演示和测试
FUNCTION_BLOCK FB_ServoSim
VAR_INPUT
    stOut         : ST_PdoOut;       // PLC 发给驱动器的数据
    fCycle        : LREAL;           // 任务周期（s）
    fLoad         : LREAL;           // 外部负载（% 额定）
    bFault        : BOOL;            // 触发故障（上升沿）
END_VAR
VAR_OUTPUT
    stIn          : ST_PdoIn;        // 驱动器反馈
END_VAR
VAR
    nState        : INT := 1;        // 1 禁止接通，2 准备接通，3 已接通，4 已使能，5 快速停止，6 故障
    nModeDelay    : INT;
    trigFault     : R_TRIG;
    trigReset     : R_TRIG;
    nTargetOld    : DINT;
    fPos          : LREAL;           // 脉冲
    fVelo         : LREAL;           // 脉冲/s
    fVeloRef      : LREAL;
    fTorque       : LREAL;           // % 额定
    fAccel        : LREAL;
    fFeed         : LREAL;
    fStep         : LREAL;
    i             : INT;
END_VAR
VAR CONSTANT
    cAccRated     : LREAL := 3.64E6; // 额定转矩下的加速度（脉冲/s²）
    cPosGain      : LREAL := 50.0;   // 位置环增益（1/s）
    cVeloGain     : LREAL := 300.0;  // 速度环增益（1/s）
    cFriction     : LREAL := 1.0;    // 粘性摩擦（1/s）
    cMaxTorque    : LREAL := 300.0;  // 峰值转矩（% 额定）
END_VAR
//--
// ---------- CiA402 状态机 ----------
trigFault(CLK := bFault);
trigReset(CLK := (stOut.nControlWord AND 16#0080) <> 0);
IF trigFault.Q THEN
    nState := 6;
    stIn.nErrorCode := 16#7300;
END_IF
CASE nState OF
    1:
        IF (stOut.nControlWord AND 16#0087) = 16#0006 THEN
            nState := 2;
        END_IF
    2:
        IF (stOut.nControlWord AND 16#0082) = 0 THEN
            nState := 1;
        ELSIF (stOut.nControlWord AND 16#0087) = 16#0007 THEN
            nState := 3;
        END_IF
    3:
        IF (stOut.nControlWord AND 16#0082) = 0 THEN
            nState := 1;
        ELSIF (stOut.nControlWord AND 16#008F) = 16#000F THEN
            nState := 4;
        ELSIF (stOut.nControlWord AND 16#0087) = 16#0006 THEN
            nState := 2;
        END_IF
    4:
        IF (stOut.nControlWord AND 16#0082) = 0 THEN
            nState := 1;
        ELSIF (stOut.nControlWord AND 16#0086) = 16#0002 THEN
            nState := 5;
        END_IF
    5:
        IF (stOut.nControlWord AND 16#0082) = 0 OR ABS(fVelo) < 100.0 THEN
            nState := 1;
        END_IF
    6:
        IF trigReset.Q THEN
            nState := 1;
            stIn.nErrorCode := 0;
        END_IF
END_CASE
CASE nState OF
    1: stIn.nStatusWord := 16#0250;
    2: stIn.nStatusWord := 16#0231;
    3: stIn.nStatusWord := 16#0233;
    4: stIn.nStatusWord := 16#0237;
    5: stIn.nStatusWord := 16#0217;
    6: stIn.nStatusWord := 16#0218;
END_CASE

// 模式延时 3 个周期后确认，模拟真实驱动器
IF stOut.nMode <> stIn.nModeDisplay THEN
    nModeDelay := nModeDelay + 1;
    IF nModeDelay >= 3 THEN
        stIn.nModeDisplay := stOut.nMode;
        nModeDelay := 0;
    END_IF
ELSE
    nModeDelay := 0;
END_IF

// ---------- 电机和三环，每周期细分 10 步 ----------
fStep := fCycle / 10.0;
fFeed := 0.0;
IF fCycle > 0.0 THEN
    fFeed := DINT_TO_LREAL(stOut.nTargetPos - nTargetOld) / fCycle;
END_IF
nTargetOld := stOut.nTargetPos;
FOR i := 1 TO 10 DO
    fTorque := 0.0;
    IF nState = 4 AND stIn.nModeDisplay = 10 THEN
        fTorque := INT_TO_LREAL(stOut.nTargetTorque) / 10.0;
    ELSIF nState = 4 OR nState = 5 THEN
        IF nState = 5 THEN
            fVeloRef := 0.0;
        ELSIF stIn.nModeDisplay = 8 THEN
            fVeloRef := 0.9 * fFeed + cPosGain * (DINT_TO_LREAL(stOut.nTargetPos) - fPos);
        ELSE
            fVeloRef := DINT_TO_LREAL(stOut.nTargetVelo);
        END_IF
        fTorque := cVeloGain * (fVeloRef - fVelo) / cAccRated * 100.0;
    END_IF
    fTorque := LIMIT(-cMaxTorque, fTorque, cMaxTorque);
    IF nState = 4 OR nState = 5 THEN
        fAccel := (fTorque - fLoad) / 100.0 * cAccRated - cFriction * fVelo;
    ELSE
        fAccel := -20.0 * fVelo;             // 未使能：抱闸，很快停住
    END_IF
    fVelo := fVelo + fAccel * fStep;
    fPos := fPos + fVelo * fStep;
END_FOR
stIn.nActPosition := LREAL_TO_DINT(fPos);
stIn.nActVelocity := LREAL_TO_DINT(fVelo);
stIn.nActTorque := LREAL_TO_INT(fTorque * 10.0);

//== PROGRAM PRG_Drive POUs/Motion/Drive
// CiA402 直接控制：CSP、CSV、CST。用 GVL_Motion.bSimulation 选择仿真电机或实际驱动器
PROGRAM PRG_Drive
VAR_INPUT
    fCycle        : LREAL := 0.002;  // 任务周期（s）
END_VAR
VAR
    fbServo       : FB_ServoCia402;
    fbSim         : FB_ServoSim;
    stIn          : ST_PdoIn;
    bSimActive    : BOOL := TRUE;
END_VAR
//--
// 只有断开使能时才能在仿真和实际驱动器之间切换
IF NOT GVL_Motion.stServoCmd.bEnable AND NOT GVL_Motion.stServoState.bOperational THEN
    bSimActive := GVL_Motion.bSimulation;
ELSE
    GVL_Motion.bSimulation := bSimActive;
END_IF

IF bSimActive THEN
    fbSim(stOut := fbServo.stOut, fCycle := fCycle, fLoad := GVL_Motion.fSimLoad, bFault := GVL_Motion.bSimFault);
    stIn := fbSim.stIn;
ELSE
    stIn.nStatusWord := GVL_Servo.nStatusWord;
    stIn.nActPosition := GVL_Servo.nActPosition;
    stIn.nActVelocity := GVL_Servo.nActVelocity;
    stIn.nActTorque := GVL_Servo.nActTorque;
    stIn.nModeDisplay := GVL_Servo.nModeDisplay;
    stIn.nErrorCode := GVL_Servo.nErrorCode;
END_IF

fbServo(fCycle := fCycle, bComOk := bSimActive OR NOT GVL_Servo.bWcState, stIn := stIn, stCmd := GVL_Motion.stServoCmd, stPar := GVL_Motion.stServoPar, stState := GVL_Motion.stServoState);

// 仿真时不向实际驱动器输出
GVL_Servo.nControlWord := SEL(bSimActive, fbServo.stOut.nControlWord, UINT#0);
GVL_Servo.nTargetPos := SEL(bSimActive, fbServo.stOut.nTargetPos, GVL_Servo.nActPosition);
GVL_Servo.nTargetVelo := SEL(bSimActive, fbServo.stOut.nTargetVelo, DINT#0);
GVL_Servo.nTargetTorque := SEL(bSimActive, fbServo.stOut.nTargetTorque, INT#0);
GVL_Servo.nMode := fbServo.stOut.nMode;
