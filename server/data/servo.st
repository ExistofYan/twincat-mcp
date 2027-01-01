//== STRUCT ST_ServoSetup DUTs/Servo
// 一根轴接仿真电机还是实际驱动器
TYPE ST_ServoSetup :
STRUCT
    bSimulation   : BOOL := TRUE;    // TRUE 用仿真电机，FALSE 用实际驱动器（开关，断开使能时才切换）
    bScaleChecked : BOOL := FALSE;   // 每度脉冲数、速度单位和限值已按手册核对（开关），没有确认时实际驱动器不能使能
    fSimLoad      : LREAL := 0.0;    // 仿真电机的外部负载（% 额定）
    bSimFault     : BOOL;            // 仿真电机：触发一次故障（按钮）
    bAllowCsp     : BOOL := TRUE;    // 驱动器的 PDO 支持 CSP
    bAllowCsv     : BOOL := TRUE;    // 驱动器的 PDO 支持 CSV
    bAllowCst     : BOOL := TRUE;    // 驱动器的 PDO 支持 CST
    bBusOk        : BOOL;            // 实际驱动器在 OP 并且数据有效
    bReal         : BOOL;            // 正在使用实际驱动器
    sHint         : STRING(60);      // 不能使能的原因
END_STRUCT
END_TYPE
//--


//== STRUCT ST_SdoRow DUTs/Servo
// 常用对象表中的一行
TYPE ST_SdoRow :
STRUCT
    nIndex        : UINT;
    nSubIndex     : USINT;
    bSigned       : BOOL;
    nValue        : DINT;
    sValue        : STRING(20);      // 十六进制
    sResult       : STRING(20);
END_STRUCT
END_TYPE
//--


//== STRUCT ST_SdoCommand DUTs/Servo
// SDO 读写的输入
TYPE ST_SdoCommand :
STRUCT
    nAxis         : INT := 1;        // 轴号
    sIndex        : STRING(10) := '6041'; // 索引（十六进制）
    nSubIndex     : USINT := 0;      // 子索引
    nSize         : USINT := 2;      // 字节数 1、2 或 4
    bSigned       : BOOL := FALSE;   // 按有符号数显示
    nWriteValue   : DINT;            // 要写入的值（十进制）
    bUnlock       : BOOL;            // 允许写入（开关），写一次或 30 秒后自动关闭
    bRead         : BOOL;            // 读取（按钮）
    bWrite        : BOOL;            // 写入（按钮）
    bReadList     : BOOL;            // 读取常用对象（按钮）
END_STRUCT
END_TYPE
//--


//== STRUCT ST_SdoState DUTs/Servo
// SDO 读写的结果
TYPE ST_SdoState :
STRUCT
    bBusy         : BOOL;            // 正在执行
    bDone         : BOOL;            // 完成
    bError        : BOOL;            // 错误
    nErrorId      : UDINT;           // 错误号
    nValue        : DINT;            // 读到的值（十进制）
    sValue        : STRING(20);      // 读到的值（十六进制）
    sResult       : STRING(80);      // 结果说明
    aList         : ARRAY [1..12] OF ST_SdoRow; // 常用对象
    nListRow      : INT;             // 正在读取第几行
END_STRUCT
END_TYPE
//--


//== FUNCTION F_HexToUdint POUs/Servo/Sdo
// 十六进制文字转成数。有非法字符或超过 8 位时 bOk 为 FALSE。开头可以写 0x 或 16#
FUNCTION F_HexToUdint : UDINT
VAR_INPUT
    sText         : STRING(20);
END_VAR
VAR_OUTPUT
    bOk           : BOOL;
END_VAR
VAR
    i             : INT;
    nLen          : INT;
    nStart        : INT;
    nChar         : BYTE;
    nDigit        : UDINT;
END_VAR
//--
F_HexToUdint := 0;
nLen := LEN(sText);
nStart := 0;
IF nLen > 2 AND LEFT(sText, 2) = '0x' THEN
    nStart := 2;
ELSIF nLen > 3 AND LEFT(sText, 3) = '16#' THEN
    nStart := 3;
END_IF
bOk := nLen > nStart AND nLen - nStart <= 8;
IF NOT bOk THEN
    RETURN;
END_IF
FOR i := nStart TO nLen - 1 DO
    nChar := sText[i];
    IF nChar >= 48 AND nChar <= 57 THEN              // 0..9
        nDigit := BYTE_TO_UDINT(nChar) - 48;
    ELSIF nChar >= 65 AND nChar <= 70 THEN           // A..F
        nDigit := BYTE_TO_UDINT(nChar) - 55;
    ELSIF nChar >= 97 AND nChar <= 102 THEN          // a..f
        nDigit := BYTE_TO_UDINT(nChar) - 87;
    ELSE
        bOk := FALSE;
        F_HexToUdint := 0;
        RETURN;
    END_IF
    F_HexToUdint := F_HexToUdint * 16 + nDigit;
END_FOR

//== FUNCTION F_NetIdToText POUs/Servo/Sdo
// 6 个字节的 AMS NetId 转成文字，如 5.1.2.3.1.1
FUNCTION F_NetIdToText : STRING(23)
VAR_INPUT
    aNetId        : ARRAY [0..5] OF BYTE;
END_VAR
VAR
    i             : INT;
END_VAR
//--
F_NetIdToText := BYTE_TO_STRING(aNetId[0]);
FOR i := 1 TO 5 DO
    F_NetIdToText := CONCAT(CONCAT(F_NetIdToText, '.'), BYTE_TO_STRING(aNetId[i]));
END_FOR

//== FUNCTION F_UdintToHex POUs/Servo/Sdo
// 数转成十六进制文字，如 0x1A00
FUNCTION F_UdintToHex : STRING(20)
VAR_INPUT
    nValue        : UDINT;
    nDigits       : INT;             // 至少几位
END_VAR
VAR
    nRest         : UDINT;
    nDone         : INT;
END_VAR
VAR CONSTANT
    cDigits       : STRING(16) := '0123456789ABCDEF';
END_VAR
//--
F_UdintToHex := '';
nRest := nValue;
nDone := 0;
WHILE nDone < 8 AND (nRest > 0 OR nDone < nDigits OR nDone = 0) DO
    F_UdintToHex := CONCAT(MID(cDigits, 1, UDINT_TO_INT(nRest MOD 16) + 1), F_UdintToHex);
    nRest := nRest / 16;
    nDone := nDone + 1;
END_WHILE
F_UdintToHex := CONCAT('0x', F_UdintToHex);

//== FUNCTION F_SdoToDint POUs/Servo/Sdo
// 按长度和符号解释 SDO 的原始值
FUNCTION F_SdoToDint : DINT
VAR_INPUT
    nRaw          : UDINT;
    nSize         : USINT;
    bSigned       : BOOL;
END_VAR
//--
CASE nSize OF
    1:
        IF bSigned THEN
            F_SdoToDint := SINT_TO_DINT(UDINT_TO_SINT(nRaw));
        ELSE
            F_SdoToDint := USINT_TO_DINT(UDINT_TO_USINT(nRaw));
        END_IF
    2:
        IF bSigned THEN
            F_SdoToDint := INT_TO_DINT(UDINT_TO_INT(nRaw));
        ELSE
            F_SdoToDint := UINT_TO_DINT(UDINT_TO_UINT(nRaw));
        END_IF
ELSE
    F_SdoToDint := UDINT_TO_DINT(nRaw);
END_CASE

//== FUNCTION F_SdoWriteBlocked POUs/Servo/Sdo
// 画面上不允许写的对象：0 可以写，1 由过程数据控制，2 保护限值、停止方式和调节器增益，3 保存、恢复出厂和固件
FUNCTION F_SdoWriteBlocked : INT
VAR_INPUT
    nIndex        : UINT;
END_VAR
//--
CASE nIndex OF
    16#6040, 16#6060, 16#6071, 16#607A, 16#60FF:
        F_SdoWriteBlocked := 1;
    16#605A..16#605E, 16#6065..16#6068, 16#6072, 16#6073, 16#607D, 16#607F, 16#6080, 16#6085, 16#60C5, 16#60C6, 16#60E0, 16#60E1, 16#60F6, 16#60F9, 16#60FB:
        F_SdoWriteBlocked := 2;
    16#1010, 16#1011, 16#1F50..16#1F5F:
        F_SdoWriteBlocked := 3;
ELSE
    F_SdoWriteBlocked := 0;
END_CASE

//== FUNCTION_BLOCK FB_SdoSim POUs/Servo/Sdo
// 仿真驱动器的对象字典，没有硬件时用来试画面和逻辑
FUNCTION_BLOCK FB_SdoSim
VAR_INPUT
    bWrite        : BOOL;
    nIndex        : UINT;
    nSubIndex     : USINT;
    nWriteValue   : UDINT;
END_VAR
VAR_IN_OUT
    stIn          : ST_PdoIn;        // 仿真电机的反馈，用来回答状态类对象
END_VAR
VAR_OUTPUT
    nValue        : UDINT;
    nErrId        : UDINT;           // 与驱动器的 SDO 中止码相同：16#06020000 对象不存在
END_VAR
VAR
    aIndex        : ARRAY [1..9] OF UINT := [16#1001, 16#1018, 16#1018, 16#1018, 16#6502, 16#608F, 16#608F, 16#6083, 16#6084];
    aSub          : ARRAY [1..9] OF USINT := [0, 1, 2, 3, 0, 1, 2, 0, 0];
    aValue        : ARRAY [1..9] OF UDINT := [0, 16#999, 16#402, 1, 16#3A0, 131072, 1, 2000, 2000];
    i             : INT;
END_VAR
//--
nErrId := 0;
nValue := 0;
IF NOT bWrite AND nSubIndex = 0 THEN
    CASE nIndex OF
        16#603F: nValue := UINT_TO_UDINT(stIn.nErrorCode); RETURN;
        16#6041: nValue := UINT_TO_UDINT(stIn.nStatusWord); RETURN;
        16#6061: nValue := SINT_TO_UDINT(stIn.nModeDisplay) AND 16#FF; RETURN;
        16#6064: nValue := DINT_TO_UDINT(stIn.nActPosition); RETURN;
        16#606C: nValue := DINT_TO_UDINT(stIn.nActVelocity); RETURN;
        16#6077: nValue := INT_TO_UDINT(stIn.nActTorque) AND 16#FFFF; RETURN;
    END_CASE
END_IF
FOR i := 1 TO 9 DO
    IF aIndex[i] = nIndex AND aSub[i] = nSubIndex THEN
        IF bWrite THEN
            IF nIndex < 16#6083 THEN
                nErrId := 16#06010002;       // 只读对象
            ELSE
                aValue[i] := nWriteValue;
            END_IF
        END_IF
        nValue := aValue[i];
        RETURN;
    END_IF
END_FOR
nErrId := 16#06020000;

//== FUNCTION_BLOCK FB_DriveSdo POUs/Servo/Sdo
// 对一台驱动器读或写一个对象（1、2 或 4 字节）。bExecute 上升沿启动，一次只执行一个
FUNCTION_BLOCK FB_DriveSdo
VAR_INPUT
    bExecute      : BOOL;
    bWrite        : BOOL;            // FALSE 读，TRUE 写
    bSimulation   : BOOL;            // TRUE 时访问仿真字典，不上总线
    sNetId        : STRING(23);      // EtherCAT 主站的 AMS NetId
    nSlaveAddr    : UINT;            // 从站地址，如 1001
    nIndex        : UINT;
    nSubIndex     : USINT;
    nSize         : USINT;           // 1、2 或 4
    nWriteValue   : UDINT;
END_VAR
VAR_IN_OUT
    stIn          : ST_PdoIn;        // 仿真用
END_VAR
VAR_OUTPUT
    bBusy         : BOOL;
    bDone         : BOOL;            // 成功，bExecute 为 FALSE 后清除
    bError        : BOOL;
    nErrId        : UDINT;
    nValue        : UDINT;           // 读到的原始值
END_VAR
VAR
    fbStart       : R_TRIG;
    fbRead        : FB_EcCoESdoRead;
    fbWrite       : FB_EcCoESdoWrite;
    fbSim         : FB_SdoSim;
    nStep         : INT;
    nBuffer       : UDINT;
END_VAR
//--
fbStart(CLK := bExecute);
IF nStep = 0 AND fbStart.Q THEN
    bDone := FALSE;
    bError := FALSE;
    nErrId := 0;
    IF nSize <> 1 AND nSize <> 2 AND nSize <> 4 THEN
        bError := TRUE;
        nErrId := 16#06070010;               // 长度不符
    ELSIF bSimulation THEN
        nStep := 30;
    ELSIF bWrite THEN
        nStep := 20;
    ELSE
        nStep := 10;
    END_IF
END_IF
IF NOT bExecute AND nStep = 0 THEN
    bDone := FALSE;
    bError := FALSE;
END_IF

CASE nStep OF
    10:                                      // 先给 FALSE，下一周期给上升沿
        nBuffer := 0;                        // 短对象只写低字节
        fbRead(bExecute := FALSE);
        nStep := 11;
    11:
        fbRead(sNetId := sNetId, nSlaveAddr := nSlaveAddr, nIndex := UINT_TO_WORD(nIndex), nSubIndex := USINT_TO_BYTE(nSubIndex),
               pDstBuf := ADR(nBuffer), cbBufLen := USINT_TO_UDINT(nSize), bExecute := TRUE, tTimeout := T#5S);
        IF NOT fbRead.bBusy THEN
            bError := fbRead.bError;
            nErrId := fbRead.nErrId;
            bDone := NOT bError;
            IF bDone THEN
                nValue := nBuffer;
            END_IF
            nStep := 0;
        END_IF
    20:
        nBuffer := nWriteValue;
        fbWrite(bExecute := FALSE);
        nStep := 21;
    21:
        fbWrite(sNetId := sNetId, nSlaveAddr := nSlaveAddr, nIndex := UINT_TO_WORD(nIndex), nSubIndex := USINT_TO_BYTE(nSubIndex),
                pSrcBuf := ADR(nBuffer), cbBufLen := USINT_TO_UDINT(nSize), bExecute := TRUE, tTimeout := T#5S);
        IF NOT fbWrite.bBusy THEN
            bError := fbWrite.bError;
            nErrId := fbWrite.nErrId;
            bDone := NOT bError;
            nStep := 0;
        END_IF
    30:
        fbSim(bWrite := bWrite, nIndex := nIndex, nSubIndex := nSubIndex, nWriteValue := nWriteValue, stIn := stIn);
        nErrId := fbSim.nErrId;
        bError := nErrId <> 0;
        bDone := NOT bError;
        IF bDone THEN
            nValue := fbSim.nValue;
        END_IF
        nStep := 0;
END_CASE
bBusy := nStep <> 0;

//== FUNCTION_BLOCK FB_SdoPanel POUs/Servo/Sdo
// 画面上的 SDO 读写：检查输入、写保护，单个读写和常用对象表
FUNCTION_BLOCK FB_SdoPanel
VAR_INPUT
    nAxes         : INT;             // 轴的数量
    bAxisEnabled  : BOOL;            // 所选轴已使能或正在使能，此时不允许写
    bSimulation   : BOOL;
    bBusOk        : BOOL;            // 邮箱可以使用：已链接到驱动器
    sNetId        : STRING(23);
    nSlaveAddr    : UINT;
END_VAR
VAR_IN_OUT
    stCmd         : ST_SdoCommand;
    stState       : ST_SdoState;
    stIn          : ST_PdoIn;
END_VAR
VAR
    fbSdo         : FB_DriveSdo;
    trigRead      : R_TRIG;
    trigWrite     : R_TRIG;
    trigList      : R_TRIG;
    fbUnlock      : TON;
    bStart        : BOOL;
    bWriting      : BOOL;
    bInit         : BOOL;
    bHexOk        : BOOL;
    nHex          : UDINT;
    nIndex        : UINT;
    nSub          : USINT;
    nLen          : USINT;
    bSign         : BOOL;
    nValue        : UDINT;
    nBlocked      : INT;
    nAxisOld      : INT;
    i             : INT;
END_VAR
VAR CONSTANT
    cRows         : INT := 12;
END_VAR
VAR
    aIndex        : ARRAY [1..12] OF UINT := [16#1018, 16#1018, 16#1018, 16#1001, 16#603F, 16#6041, 16#6061, 16#6502, 16#6064, 16#6077, 16#608F, 16#608F];
    aSub          : ARRAY [1..12] OF USINT := [1, 2, 3, 0, 0, 0, 0, 0, 0, 0, 1, 2];
    aSize         : ARRAY [1..12] OF USINT := [4, 4, 4, 1, 2, 2, 1, 4, 4, 2, 4, 4];
    aSigned       : ARRAY [1..12] OF BOOL := [FALSE, FALSE, FALSE, FALSE, FALSE, FALSE, TRUE, FALSE, TRUE, TRUE, FALSE, FALSE];
END_VAR
//--
stCmd.nAxis := LIMIT(1, stCmd.nAxis, nAxes);
IF NOT bInit OR (stCmd.nAxis <> nAxisOld AND NOT fbSdo.bBusy) THEN
    FOR i := 1 TO cRows DO                   // 换轴后旧值作废
        stState.aList[i].nIndex := aIndex[i];
        stState.aList[i].nSubIndex := aSub[i];
        stState.aList[i].bSigned := aSigned[i];
        stState.aList[i].nValue := 0;
        stState.aList[i].sValue := '';
        stState.aList[i].sResult := '';
    END_FOR
    stState.nListRow := 0;
    nAxisOld := stCmd.nAxis;
    bInit := TRUE;
ELSIF fbSdo.bBusy OR stState.nListRow > 0 THEN
    stCmd.nAxis := nAxisOld;                 // 执行中不换轴
END_IF

fbUnlock(IN := stCmd.bUnlock, PT := T#30S);
IF fbUnlock.Q THEN
    stCmd.bUnlock := FALSE;
END_IF
trigRead(CLK := stCmd.bRead);
trigWrite(CLK := stCmd.bWrite);
trigList(CLK := stCmd.bReadList);

IF NOT bStart AND NOT fbSdo.bBusy AND stState.nListRow = 0 AND (trigRead.Q OR trigWrite.Q OR trigList.Q) THEN
    stState.bDone := FALSE;
    stState.bError := FALSE;
    stState.nErrorId := 0;
    nHex := F_HexToUdint(sText := stCmd.sIndex, bOk => bHexOk);
    nBlocked := F_SdoWriteBlocked(UDINT_TO_UINT(nHex));
    IF NOT bSimulation AND NOT bBusOk THEN
        stState.bError := TRUE;
        stState.sResult := 'No mailbox: AdsAddr is not linked or the slave is not ready';
    ELSIF trigList.Q THEN
        stState.nListRow := 1;
        stState.sResult := 'Reading list';
    ELSIF NOT bHexOk OR nHex < 16#1000 OR nHex > 16#FFFF THEN
        stState.bError := TRUE;
        stState.sResult := 'Index is not valid, enter hex, e.g. 6041';
    ELSIF stCmd.nSize <> 1 AND stCmd.nSize <> 2 AND stCmd.nSize <> 4 THEN
        stState.bError := TRUE;
        stState.sResult := 'Size must be 1, 2 or 4 bytes';
    ELSIF trigWrite.Q AND NOT stCmd.bUnlock THEN
        stState.bError := TRUE;
        stState.sResult := 'Writing is locked, switch it on first';
    ELSIF trigWrite.Q AND bAxisEnabled THEN
        stState.bError := TRUE;
        stState.sResult := 'Axis is enabled, writing is not allowed';
    ELSIF trigWrite.Q AND nBlocked = 1 THEN
        stState.bError := TRUE;
        stState.sResult := 'This object is controlled by process data';
    ELSIF trigWrite.Q AND nBlocked > 1 THEN
        stState.bError := TRUE;
        stState.sResult := 'Protected object: limits, gains, store or firmware';
    ELSE
        nIndex := UDINT_TO_UINT(nHex);
        nSub := stCmd.nSubIndex;
        nLen := stCmd.nSize;
        bSign := stCmd.bSigned;
        nValue := DINT_TO_UDINT(stCmd.nWriteValue);
        bWriting := trigWrite.Q;
        bStart := TRUE;
        stState.sResult := SEL(bWriting, 'Reading', 'Writing');
    END_IF
    IF trigWrite.Q THEN
        stCmd.bUnlock := FALSE;              // 每次写入都要重新打开
    END_IF
END_IF

IF stState.nListRow > 0 AND NOT bStart THEN  // 表中的下一行
    nIndex := aIndex[stState.nListRow];
    nSub := aSub[stState.nListRow];
    nLen := aSize[stState.nListRow];
    bSign := aSigned[stState.nListRow];
    bWriting := FALSE;
    bStart := TRUE;
    fbSdo(bExecute := FALSE, stIn := stIn);
END_IF

fbSdo(bExecute := bStart, bWrite := bWriting, bSimulation := bSimulation, sNetId := sNetId, nSlaveAddr := nSlaveAddr, nIndex := nIndex, nSubIndex := nSub, nSize := nLen, nWriteValue := nValue, stIn := stIn);
IF bStart AND (fbSdo.bDone OR fbSdo.bError) THEN
    bStart := FALSE;
    IF stState.nListRow > 0 THEN
        i := stState.nListRow;
        IF fbSdo.bDone THEN
            stState.aList[i].nValue := F_SdoToDint(nRaw := fbSdo.nValue, nSize := nLen, bSigned := bSign);
            stState.aList[i].sValue := F_UdintToHex(nValue := fbSdo.nValue, nDigits := USINT_TO_INT(nLen) * 2);
            stState.aList[i].sResult := 'OK';
        ELSE
            stState.aList[i].sValue := '';
            stState.aList[i].sResult := F_UdintToHex(nValue := fbSdo.nErrId, nDigits := 4);
        END_IF
        IF i >= cRows THEN
            stState.nListRow := 0;
            stState.bDone := TRUE;
            stState.sResult := 'List finished';
        ELSE
            stState.nListRow := i + 1;
        END_IF
    ELSE
        stState.bDone := fbSdo.bDone;
        stState.bError := fbSdo.bError;
        stState.nErrorId := fbSdo.nErrId;
        IF fbSdo.bError THEN
            stState.sResult := CONCAT('Refused, error ', F_UdintToHex(nValue := fbSdo.nErrId, nDigits := 4));
        ELSIF bWriting THEN
            stState.sResult := 'Written, read it back to check';
        ELSE
            stState.nValue := F_SdoToDint(nRaw := fbSdo.nValue, nSize := nLen, bSigned := bSign);
            stState.sValue := F_UdintToHex(nValue := fbSdo.nValue, nDigits := USINT_TO_INT(nLen) * 2);
            stState.sResult := 'Read OK';
        END_IF
    END_IF
    fbSdo(bExecute := FALSE, stIn := stIn);
END_IF
stState.bBusy := bStart OR stState.nListRow > 0;

//== FUNCTION_BLOCK FB_ServoAxis POUs/Servo
// 一根轴：CiA402 控制，加上仿真电机和实际驱动器之间的切换
FUNCTION_BLOCK FB_ServoAxis
VAR_INPUT
    fCycle        : LREAL;           // 任务周期（s）
    stReal        : ST_PdoIn;        // 实际驱动器的反馈
    bRealOk       : BOOL;            // 实际驱动器在 OP 并且数据有效
END_VAR
VAR_IN_OUT
    stCmd         : ST_ServoCommand;
    stPar         : ST_ServoPar;
    stState       : ST_ServoState;
    stSetup       : ST_ServoSetup;
END_VAR
VAR_OUTPUT
    stOut         : ST_PdoOut;       // 给实际驱动器；仿真时控制字和目标都是 0
    stIn          : ST_PdoIn;        // 正在使用的反馈
END_VAR
VAR
    fbServo       : FB_ServoCia402;
    fbSim         : FB_ServoSim;
    bSimActive    : BOOL := TRUE;
END_VAR
//--
// 只有断开使能时才能在仿真和实际驱动器之间切换
IF NOT stCmd.bEnable AND NOT stState.bOperational THEN
    bSimActive := stSetup.bSimulation;
ELSE
    stSetup.bSimulation := bSimActive;
END_IF
stSetup.bReal := NOT bSimActive;
stSetup.bBusOk := bRealOk;

// 使能前的检查
stSetup.sHint := '';
IF NOT bSimActive THEN
    IF NOT bRealOk THEN
        stSetup.sHint := 'Drive is not in OP or the data is invalid';
    ELSIF NOT stSetup.bScaleChecked THEN
        stSetup.sHint := 'Check scaling and limits, then confirm';
    END_IF
    IF NOT stSetup.bScaleChecked THEN
        stCmd.bEnable := FALSE;
    END_IF
END_IF

// PDO 里没有的模式不能选
stCmd.bModeCsp := stCmd.bModeCsp AND (bSimActive OR stSetup.bAllowCsp);
stCmd.bModeCsv := stCmd.bModeCsv AND (bSimActive OR stSetup.bAllowCsv);
stCmd.bModeCst := stCmd.bModeCst AND (bSimActive OR stSetup.bAllowCst);

IF bSimActive THEN
    fbSim(stOut := fbServo.stOut, fCycle := fCycle, fLoad := stSetup.fSimLoad, bFault := stSetup.bSimFault);
    stIn := fbSim.stIn;
ELSE
    stIn := stReal;
END_IF
fbServo(fCycle := fCycle, bComOk := bSimActive OR bRealOk, stIn := stIn, stCmd := stCmd, stPar := stPar, stState := stState);

IF bSimActive THEN                           // 仿真时不向实际驱动器输出
    stOut.nControlWord := 0;
    stOut.nTargetPos := stReal.nActPosition;
    stOut.nTargetVelo := 0;
    stOut.nTargetTorque := 0;
    stOut.nMode := 8;
ELSE
    stOut := fbServo.stOut;
END_IF
