"""Code templates for topics beyond single-axis motion: coupling, EtherCAT, communication, data, structure.

Every library, block and parameter name was compared with the names stored in the libraries installed by
TwinCAT 3.1.4024 (see docs). They have not been compiled; the libraries' licences apply at run time.
"""
_HEAD = 'FUNCTION_BLOCK {name}\n'


def _fb(title, libs, decl, impl, usage, default, kind='FUNCTION_BLOCK', licence=None):
    d = {'title': title, 'libraries': libs, 'kind': kind, 'declaration': (_HEAD if kind == 'FUNCTION_BLOCK' else '') + decl.lstrip('\n'),
         'implementation': impl.lstrip('\n'), 'usage': usage, 'default': default}
    if licence:
        d['licence'] = licence
    return d


MORE = {
    'gear_coupling': _fb('电子齿轮：从轴按速比跟随主轴，带解耦', ['Tc2_MC2'], '''
VAR_INPUT
    bCouple      : BOOL;            // 保持 TRUE 耦合，FALSE 解耦
    fNumerator   : LREAL := 1.0;    // 速比分子（从轴/主轴，按各轴单位）
    nDenominator : UINT := 1;       // 速比分母
END_VAR
VAR_IN_OUT
    Master       : AXIS_REF;
    Slave        : AXIS_REF;
END_VAR
VAR_OUTPUT
    bInGear      : BOOL;
    bBusy        : BOOL;
    bError       : BOOL;
    nErrorId     : UDINT;
END_VAR
VAR
    fbGearIn     : MC_GearIn;
    fbGearOut    : MC_GearOut;
END_VAR
''', '''
fbGearIn(Master := Master, Slave := Slave, Execute := bCouple AND NOT fbGearOut.Busy,
         RatioNumerator := fNumerator, RatioDenominator := nDenominator);
fbGearOut(Slave := Slave, Execute := NOT bCouple AND Slave.Status.Coupled);

bInGear := fbGearIn.InGear;
bBusy := fbGearIn.Busy OR fbGearOut.Busy;
bError := fbGearIn.Error OR fbGearOut.Error;
IF fbGearIn.Error THEN
    nErrorId := fbGearIn.ErrorID;
ELSIF fbGearOut.Error THEN
    nErrorId := fbGearOut.ErrorID;
ELSE
    nErrorId := 0;
END_IF
''', '两轴都使能且静止时再置 bCouple。一个从轴只能由一个耦合功能块管理。解耦后从轴可能保持当前速度继续运行，需要停止时随后调用 MC_Halt 或 MC_Stop。', 'FB_GearCoupling'),

    'cam_coupling': _fb('电子凸轮：由点表生成凸轮并耦合从轴', ['Tc2_MC2', 'Tc2_MC2_Camming'], '''
VAR_INPUT
    bCouple      : BOOL;            // 上升沿登记凸轮表并耦合，FALSE 解耦
    nCamId       : MC_CAM_ID := 1;  // 工程内唯一的凸轮表编号
    bPeriodic    : BOOL := TRUE;    // 循环凸轮
END_VAR
VAR_IN_OUT
    Master       : AXIS_REF;
    Slave        : AXIS_REF;
    aTable       : ARRAY[0..36, 0..1] OF LREAL;   // 每行：主轴位置，从轴位置；主轴位置等距递增
END_VAR
VAR_OUTPUT
    bInSync      : BOOL;
    bBusy        : BOOL;
    bError       : BOOL;
    nErrorId     : UDINT;
END_VAR
VAR
    stCam        : MC_CAM_REF;
    fbSelect     : MC_CamTableSelect;
    fbCamIn      : MC_CamIn;
    fbCamOut     : MC_CamOut;
END_VAR
''', '''
stCam.pArray := ADR(aTable);
stCam.ArraySize := SIZEOF(aTable);
stCam.TableType := MC_TABLETYPE_EQUIDISTANT;
stCam.NoOfRows := 37;
stCam.NoOfColumns := 2;

fbSelect(CamTable := stCam, Execute := bCouple, Periodic := bPeriodic, CamTableID := nCamId);
fbCamIn(Master := Master, Slave := Slave, Execute := bCouple AND fbSelect.Done,
        StartMode := MC_STARTMODE_ABSOLUTE, CamTableID := nCamId);
fbCamOut(Slave := Slave, Execute := NOT bCouple AND Slave.Status.Coupled);

bInSync := fbCamIn.InSync;
bBusy := fbSelect.Busy OR fbCamIn.Busy OR fbCamOut.Busy;
bError := fbSelect.Error OR fbCamIn.Error OR fbCamOut.Error;
IF fbSelect.Error THEN
    nErrorId := fbSelect.ErrorID;
ELSIF fbCamIn.Error THEN
    nErrorId := fbCamIn.ErrorID;
ELSIF fbCamOut.Error THEN
    nErrorId := fbCamOut.ErrorID;
ELSE
    nErrorId := 0;
END_IF
''', '一个从轴只能由一个耦合功能块管理。绝对方式耦合前，从轴要先停在凸轮表对应主轴位置的从轴点上，否则会跳变。行数不是 37 时同时改数组和 NoOfRows。', 'FB_CamCoupling', licence='TF5050 NC Camming'),

    'coe_read': _fb('CoE 对象读取：读 EtherCAT 从站的一个对象字典项（最长 4 字节）', ['Tc2_EtherCAT', 'Tc2_System'], '''
VAR_INPUT
    bExecute     : BOOL;            // 上升沿读取一次
    sNetId       : T_AmsNetId;      // EtherCAT 主站的 AMS NetId
    nSlaveAddr   : UINT;            // 从站地址，如 1001
    nIndex       : WORD;            // 对象索引，如 16#603F
    nSubIndex    : BYTE;
END_VAR
VAR_OUTPUT
    bDone        : BOOL;            // 本次读取成功
    bBusy        : BOOL;
    bError       : BOOL;
    nErrId       : UDINT;
    nValue       : UDINT;           // 按对象类型再转换，如 UDINT_TO_DINT(nValue)
END_VAR
VAR
    fbRead       : FB_EcCoESdoRead;
    fTrig        : F_TRIG;
    nBuffer      : UDINT;
END_VAR
''', '''
IF bExecute AND NOT fbRead.bBusy AND NOT bBusy THEN
    nBuffer := 0;                   // 短对象只写低字节，先清零
END_IF
fbRead(sNetId := sNetId, nSlaveAddr := nSlaveAddr, nIndex := nIndex, nSubIndex := nSubIndex,
       pDstBuf := ADR(nBuffer), cbBufLen := SIZEOF(nBuffer), bExecute := bExecute, tTimeout := T#5S);
fTrig(CLK := fbRead.bBusy);
bBusy := fbRead.bBusy;
bError := fbRead.bError;
nErrId := fbRead.nErrId;
IF fTrig.Q AND NOT bError THEN
    nValue := nBuffer;
END_IF
bDone := NOT bBusy AND NOT bError AND bExecute AND (bDone OR fTrig.Q);
''', '主站 NetId 可在 IO 设备上链接 InfoData.AmsNetId 得到。SDO 走邮箱，只用于低频读取，周期数据应放进 PDO。', 'FB_CoERead'),

    'ec_diagnostics': _fb('EtherCAT 总线诊断：读取主站和全部从站状态，找出第一个异常从站', ['Tc2_EtherCAT', 'Tc2_System'], '''
VAR_INPUT
    bEnable      : BOOL := TRUE;
    sNetId       : T_AmsNetId;      // EtherCAT 主站的 AMS NetId
    tInterval    : TIME := T#1S;    // 查询周期
END_VAR
VAR_OUTPUT
    bAllOp       : BOOL;            // 全部从站处于 OP 且链路正常
    nSlaves      : UINT;            // 主站上的从站数量
    nFirstFault  : UINT;            // 第一个异常从站的序号（从 1 开始），0 表示没有
    bError       : BOOL;
    nErrId       : UDINT;
END_VAR
VAR
    fbStates     : FB_EcGetAllSlaveStates;
    aStates      : ARRAY[0..255] OF ST_EcSlaveState;
    tmr          : TON;
    fTrig        : F_TRIG;
    i            : UINT;
END_VAR
''', '''
tmr(IN := bEnable AND NOT tmr.Q, PT := tInterval);
fbStates(sNetId := sNetId, pStateBuf := ADR(aStates), cbBufLen := SIZEOF(aStates), bExecute := tmr.Q, tTimeout := T#5S);
fTrig(CLK := fbStates.bBusy);
IF fTrig.Q THEN
    bError := fbStates.bError;
    nErrId := fbStates.nErrId;
    IF NOT bError THEN
        nSlaves := fbStates.nSlaves;
        nFirstFault := 0;
        IF nSlaves > 0 THEN
            FOR i := 0 TO MIN(nSlaves, 256) - 1 DO
                // 状态字低 4 位为 8 表示 OP；其余位为错误标志；linkState 为 0 表示链路正常
                IF (aStates[i].deviceState <> 8 OR aStates[i].linkState <> 0) AND nFirstFault = 0 THEN
                    nFirstFault := i + 1;
                END_IF
            END_FOR
        END_IF
    END_IF
    bAllOp := NOT bError AND nSlaves > 0 AND nFirstFault = 0;
END_IF
''', '每周期调用。只读取状态，不切换从站状态。', 'FB_EcDiagnostics'),

    'tcp_client': _fb('TCP 客户端：保持连接，收发原始字节', ['Tc2_TcpIp', 'Tc2_System'], '''
VAR_INPUT
    bEnable      : BOOL;            // TRUE 建立并保持连接
    sRemoteHost  : STRING(15) := '192.168.0.10';
    nRemotePort  : UDINT := 5000;
    bSend        : BOOL;            // 上升沿发送 aTx 的前 nTxLen 字节
    nTxLen       : UDINT;
END_VAR
VAR_IN_OUT
    aTx          : ARRAY[0..1023] OF BYTE;
    aRx          : ARRAY[0..1023] OF BYTE;
END_VAR
VAR_OUTPUT
    bConnected   : BOOL;
    bSendBusy    : BOOL;
    bReceived    : BOOL;            // 一个周期的脉冲：aRx 中有 nRxLen 字节
    nRxLen       : UDINT;
    bError       : BOOL;
    nErrId       : UDINT;
END_VAR
VAR
    nState       : INT;
    hSocket      : T_HSOCKET;
    fbConnect    : FB_SocketConnect;
    fbClose      : FB_SocketClose;
    fbSend       : FB_SocketSend;
    fbReceive    : FB_SocketReceive;
    tmrRetry     : TON;
    tmrPoll      : TON;
    rSend        : R_TRIG;
    fReceive     : F_TRIG;
END_VAR
''', '''
bReceived := FALSE;
rSend(CLK := bSend AND bConnected);
CASE nState OF
    0:  // 未连接
        bConnected := FALSE;
        tmrRetry(IN := bEnable, PT := T#2S);
        IF tmrRetry.Q THEN
            tmrRetry(IN := FALSE);
            fbConnect(bExecute := FALSE);
            nState := 10;
        END_IF
    10: // 正在连接
        fbConnect(sSrvNetId := '', sRemoteHost := sRemoteHost, nRemotePort := nRemotePort, bExecute := TRUE, tTimeout := T#5S);
        IF NOT fbConnect.bBusy THEN
            bError := fbConnect.bError;
            nErrId := fbConnect.nErrId;
            IF fbConnect.bError THEN
                nState := 0;
            ELSE
                hSocket := fbConnect.hSocket;
                bConnected := TRUE;
                fbSend(bExecute := FALSE);
                fbReceive(bExecute := FALSE);
                nState := 20;
            END_IF
        END_IF
    20: // 已连接
        fbSend(sSrvNetId := '', hSocket := hSocket, cbLen := nTxLen, pSrc := ADR(aTx), bExecute := rSend.Q OR fbSend.bBusy, tTimeout := T#5S);
        bSendBusy := fbSend.bBusy;
        tmrPoll(IN := NOT fbReceive.bBusy AND NOT tmrPoll.Q, PT := T#20MS);
        fbReceive(sSrvNetId := '', hSocket := hSocket, cbLen := SIZEOF(aRx), pDest := ADR(aRx), bExecute := tmrPoll.Q OR fbReceive.bBusy, tTimeout := T#5S);
        fReceive(CLK := fbReceive.bBusy);
        IF fReceive.Q AND NOT fbReceive.bError AND fbReceive.nRecBytes > 0 THEN
            nRxLen := fbReceive.nRecBytes;
            bReceived := TRUE;
        END_IF
        IF fbSend.bError OR fbReceive.bError OR NOT bEnable THEN
            bError := fbSend.bError OR fbReceive.bError;
            IF fbSend.bError THEN
                nErrId := fbSend.nErrId;
            ELSIF fbReceive.bError THEN
                nErrId := fbReceive.nErrId;
            END_IF
            fbClose(bExecute := FALSE);
            nState := 30;
        END_IF
    30: // 关闭
        bConnected := FALSE;
        bSendBusy := FALSE;
        fbClose(sSrvNetId := '', hSocket := hSocket, bExecute := TRUE, tTimeout := T#5S);
        IF NOT fbClose.bBusy THEN
            nState := 0;
        END_IF
END_CASE
''', 'TCP 是字节流：一次 bReceived 可能只有半帧或含多帧，按协议的长度或结束符自己拼帧。目标机需要安装 TF6310。', 'FB_TcpClient', licence='TF6310 TCP/IP'),

    'modbus_tcp_client': _fb('Modbus TCP 客户端：周期读取保持寄存器', ['Tc2_ModbusSrv', 'Tc2_System'], '''
VAR_INPUT
    bEnable      : BOOL;
    sIPAddr      : STRING(15) := '192.168.0.20';
    nUnitID      : BYTE := 16#FF;
    nMBAddr      : WORD := 0;       // 起始寄存器，从 0 计
    nQuantity    : WORD := 10;      // 寄存器数量，最多 125
    tInterval    : TIME := T#200MS;
END_VAR
VAR_OUTPUT
    aRegs        : ARRAY[0..124] OF WORD;
    bValid       : BOOL;            // 最近一次读取成功
    bError       : BOOL;
    nErrId       : UDINT;
END_VAR
VAR
    fbRead       : FB_MBReadRegs;
    tmr          : TON;
    fTrig        : F_TRIG;
END_VAR
''', '''
tmr(IN := bEnable AND NOT fbRead.bBusy AND NOT tmr.Q, PT := tInterval);
fbRead(sIPAddr := sIPAddr, nTCPPort := 502, nUnitID := nUnitID, nQuantity := MIN(nQuantity, 125), nMBAddr := nMBAddr,
       cbLength := SIZEOF(aRegs), pDestAddr := ADR(aRegs), bExecute := tmr.Q, tTimeout := T#5S);
fTrig(CLK := fbRead.bBusy);
IF fTrig.Q THEN
    bError := fbRead.bError;
    nErrId := fbRead.nErrId;
    bValid := NOT bError;
END_IF
IF NOT bEnable THEN
    bValid := FALSE;
END_IF
''', '每周期调用；写寄存器用同库的 FB_MBWriteRegs，接口相同，源地址为 pSrcAddr。', 'FB_ModbusReader', licence='TF6250 Modbus TCP'),

    'serial_line': _fb('串口通信（EL60xx，22 字节过程数据）：发送和接收以结束符分隔的文本', ['Tc2_SerialCom'], '''
VAR_INPUT
    bSend        : BOOL;            // 上升沿发送 sTx
    sTx          : STRING;
    sSuffix      : STRING := '$R$N';   // 接收结束符
END_VAR
VAR_OUTPUT
    sRx          : STRING;
    bReceived    : BOOL;            // 一个周期的脉冲
    bSendBusy    : BOOL;
    bError       : BOOL;
END_VAR
VAR
    stIn    AT %I* : EL6inData22B;  // 链接到端子的输入过程数据
    stOut   AT %Q* : EL6outData22B; // 链接到端子的输出过程数据
    fbLine       : SerialLineControl;
    TxBuffer     : ComBuffer;
    RxBuffer     : ComBuffer;
    fbSend       : SendString;
    fbReceive    : ReceiveString;
    rSend        : R_TRIG;
END_VAR
''', '''
fbLine(Mode := SERIALLINEMODE_EL6_22B, pComIn := ADR(stIn), pComOut := ADR(stOut), SizeComIn := SIZEOF(stIn),
       TxBuffer := TxBuffer, RxBuffer := RxBuffer);

rSend(CLK := bSend);
IF rSend.Q OR fbSend.Busy THEN
    fbSend(SendString := sTx, TXbuffer := TxBuffer);
END_IF
fbReceive(Prefix := '', Suffix := sSuffix, Timeout := T#1S, Reset := FALSE, ReceivedString := sRx, RXbuffer := RxBuffer);

bReceived := fbReceive.StringReceived;
bSendBusy := fbSend.Busy;
bError := fbLine.Error OR fbSend.Error <> 0 OR fbReceive.Error <> 0;
''', '高波特率时把 SerialLineControl 放到更快的任务里。波特率等参数在端子的 CoE 对象或启动列表中设置。', 'FB_SerialLine', licence='TF6340 Serial Communication'),

    'mqtt_client': _fb('MQTT 客户端：连接、订阅一个主题、发布文本', ['Tc3_IotBase'], '''
VAR_INPUT
    bConnect     : BOOL;
    sHost        : STRING(255) := '192.168.0.30';
    nPort        : UINT := 1883;
    sSubTopic    : STRING(255);     // 订阅的主题
    sPubTopic    : STRING(255);     // 发布的主题
    sPubPayload  : STRING(255);
    bPublish     : BOOL;            // 上升沿发布一次
END_VAR
VAR_OUTPUT
    bConnected   : BOOL;
    sRxTopic     : STRING(255);
    sRxPayload   : STRING(255);
    bReceived    : BOOL;            // 一个周期的脉冲
    bError       : BOOL;
END_VAR
VAR
    fbClient     : FB_IotMqttClient;
    fbQueue      : FB_IotMqttMessageQueue;
    fbMessage    : FB_IotMqttMessage;
    bInit        : BOOL := TRUE;
    bSubscribed  : BOOL;
    rPublish     : R_TRIG;
END_VAR
''', '''
IF bInit THEN
    bInit := FALSE;
    fbClient.sHostName := sHost;
    fbClient.nHostPort := nPort;
    fbClient.ipMessageQueue := fbQueue;
END_IF

fbClient.Execute(bConnect);
bConnected := fbClient.bConnected;
bError := fbClient.bError;
bReceived := FALSE;

IF bConnected THEN
    IF NOT bSubscribed THEN
        bSubscribed := fbClient.Subscribe(sTopic := sSubTopic, eQoS := TcIotMqttQos.AtMostOnceDelivery);
    END_IF
    rPublish(CLK := bPublish);
    IF rPublish.Q THEN
        fbClient.Publish(sTopic := sPubTopic, pPayload := ADR(sPubPayload), nPayloadSize := INT_TO_UDINT(LEN(sPubPayload)),
                         eQoS := TcIotMqttQos.AtMostOnceDelivery, bRetain := FALSE, bQueue := FALSE);
    END_IF
ELSE
    bSubscribed := FALSE;
END_IF

IF fbQueue.nQueuedMessages > 0 THEN
    IF fbQueue.Dequeue(fbMessage := fbMessage) THEN
        fbMessage.GetTopic(pTopic := ADR(sRxTopic), nTopicSize := SIZEOF(sRxTopic));
        fbMessage.GetPayload(pPayload := ADR(sRxPayload), nPayloadSize := SIZEOF(sRxPayload), bSetNullTermination := TRUE);
        bReceived := TRUE;
    END_IF
END_IF
''', '不要把用户名和密码写进代码。需要加密时设置 fbClient.stTLS 的证书路径。', 'FB_MqttClient', licence='TF6701 IoT Communication'),

    'json': _fb('JSON：把数据写成 JSON 文本，并从文本读回一个数值', ['Tc3_JsonXml'], '''
VAR_INPUT
    fTemperature : LREAL;
    bRunning     : BOOL;
    sJsonIn      : STRING(255);     // 要解析的文本
END_VAR
VAR_OUTPUT
    sJsonOut     : STRING(255);     // 结果超过 255 字节时改用 CopyDocument
    fSetpoint    : LREAL;           // 取自 sJsonIn 的 "setpoint"
    bFound       : BOOL;
END_VAR
VAR
    fbWriter     : FB_JsonSaxWriter;
    fbParser     : FB_JsonDomParser;
    jsonDoc      : SJsonValue;
    jsonVal      : SJsonValue;
END_VAR
''', '''
fbWriter.ResetDocument();
fbWriter.StartObject();
fbWriter.AddKey('temperature');
fbWriter.AddLreal(fTemperature);
fbWriter.AddKey('running');
fbWriter.AddBool(bRunning);
fbWriter.EndObject();
sJsonOut := fbWriter.GetDocument();

bFound := FALSE;
jsonDoc := fbParser.ParseDocument(sJsonIn);
IF jsonDoc <> 0 THEN
    IF fbParser.HasMember(jsonDoc, 'setpoint') THEN
        jsonVal := fbParser.FindMember(jsonDoc, 'setpoint');
        fSetpoint := fbParser.GetDouble(jsonVal);
        bFound := TRUE;
    END_IF
END_IF
''', '解析会占用动态内存，只在有新文本时调用，不要每周期调用。', 'FB_JsonExample'),

    'csv_log': _fb('CSV 记录：把一行文本追加到控制器上的文件', ['Tc2_System'], '''
VAR_INPUT
    bWrite       : BOOL;            // 上升沿追加一行
    sPath        : T_MaxString := 'C:\\Temp\\log.csv';
    sText        : T_MaxString;     // 不含换行
END_VAR
VAR_OUTPUT
    bBusy        : BOOL;
    bError       : BOOL;
    nErrId       : UDINT;
END_VAR
VAR
    nState       : INT;
    hFile        : UINT;
    rTrig        : R_TRIG;
    fbOpen       : FB_FileOpen;
    fbPuts       : FB_FilePuts;
    fbClose      : FB_FileClose;
END_VAR
''', '''
rTrig(CLK := bWrite);
CASE nState OF
    0:
        IF rTrig.Q THEN
            bBusy := TRUE;
            bError := FALSE;
            nErrId := 0;
            fbOpen(bExecute := FALSE);
            nState := 10;
        END_IF
    10:
        fbOpen(sNetId := '', sPathName := sPath, nMode := FOPEN_MODEAPPEND OR FOPEN_MODETEXT, ePath := PATH_GENERIC, bExecute := TRUE);
        IF NOT fbOpen.bBusy THEN
            IF fbOpen.bError THEN
                bError := TRUE;
                nErrId := fbOpen.nErrId;
                nState := 0;
            ELSE
                hFile := fbOpen.hFile;
                fbPuts(bExecute := FALSE);
                nState := 20;
            END_IF
        END_IF
    20:
        fbPuts(sNetId := '', hFile := hFile, sLine := CONCAT(sText, '$N'), bExecute := TRUE);
        IF NOT fbPuts.bBusy THEN
            IF fbPuts.bError THEN
                bError := TRUE;
                nErrId := fbPuts.nErrId;
            END_IF
            fbClose(bExecute := FALSE);
            nState := 30;
        END_IF
    30:
        fbClose(sNetId := '', hFile := hFile, bExecute := TRUE);
        IF NOT fbClose.bBusy THEN
            nState := 0;
        END_IF
END_CASE
bBusy := nState <> 0;
''', '文件夹必须已存在。文本用 CONCAT 或 Tc2_Utilities 的 FB_FormatString 拼出。', 'FB_CsvLog'),

    'event_message': _fb('事件记录：向 TwinCAT EventLogger 发送一条消息', ['Tc3_EventLogger'], '''
VAR_INPUT
    bTrigger     : BOOL;            // 上升沿发送
    eventClass   : GUID;            // 事件类，如 TC_EVENT_CLASSES.MyEventClass
    nEventId     : UDINT;
    eSeverity    : TcEventSeverity := TcEventSeverity.Warning;
END_VAR
VAR_OUTPUT
    bError       : BOOL;
    hrErrorCode  : HRESULT;
END_VAR
VAR
    fbMessage    : FB_TcMessage;
    bCreated     : BOOL;
    rTrig        : R_TRIG;
END_VAR
''', '''
IF NOT bCreated THEN
    bCreated := TRUE;
    hrErrorCode := fbMessage.Create(eventClass := eventClass, nEventId := nEventId, eSeverity := eSeverity, ipSourceInfo := 0);
END_IF
rTrig(CLK := bTrigger);
IF rTrig.Q THEN
    hrErrorCode := fbMessage.Send(0);
END_IF
bError := FAILED(hrErrorCode);
''', '事件类在 XAE 的 SYSTEM / Type System / Event Classes 中建立（tc_system_read 可列出已有的）。需要确认的报警用 FB_TcAlarm 的 Raise 和 Clear。', 'FB_EventMessage'),

    'system_time': _fb('系统时间：周期读取控制器本地时间并输出文本', ['Tc2_Utilities', 'Tc2_System'], '''
VAR_OUTPUT
    bValid       : BOOL;
    stTime       : TIMESTRUCT;
    sTime        : STRING(24);      // 2026-12-23-08:15:30.123
END_VAR
VAR
    fbTime       : FB_LocalSystemTime := (bEnable := TRUE, dwCycle := 5);
END_VAR
''', '''
fbTime();
bValid := fbTime.bValid;
stTime := fbTime.systemTime;
sTime := SYSTEMTIME_TO_STRING(stTime);
''', '每周期调用，全工程一个实例即可。', 'FB_SystemTime'),

    'persistent_save': _fb('掉电保持数据：需要时把 PERSISTENT 变量写入文件', ['Tc2_Utilities', 'Tc2_System'], '''
VAR_INPUT
    bSave        : BOOL;            // 上升沿保存
    nPort        : UINT := 851;     // PLC 端口
END_VAR
VAR_OUTPUT
    bBusy        : BOOL;
    bError       : BOOL;
    nErrId       : UDINT;
END_VAR
VAR
    fbWrite      : WritePersistentData;
    rTrig        : R_TRIG;
END_VAR
''', '''
rTrig(CLK := bSave);
fbWrite(NETID := '', PORT := nPort, START := rTrig.Q OR fbWrite.BUSY, TMOUT := T#10S, MODE := SPDM_2PASS);
bBusy := fbWrite.BUSY;
bError := fbWrite.ERR;
nErrId := fbWrite.ERRID;
''', '变量在 VAR_GLOBAL PERSISTENT 中声明。正常停机时 TwinCAT 会自动保存，突然断电需要 UPS 或修改后立即保存。', 'FB_PersistentSave'),

    'pid': _fb('PID 控制器：抗积分饱和、微分取自实际值、手自动无扰切换', [], '''
VAR_INPUT
    bAuto        : BOOL;            // TRUE 自动，FALSE 输出手动值
    fSetpoint    : LREAL;
    fActual      : LREAL;
    fManual      : LREAL;           // 手动输出
    fKp          : LREAL;           // 比例增益，由使用者按对象整定
    fTn          : LREAL;           // 积分时间（s），0 表示不用积分
    fTv          : LREAL;           // 微分时间（s），0 表示不用微分
    fOutMin      : LREAL := 0.0;
    fOutMax      : LREAL := 100.0;
    fCycle       : LREAL := 0.01;   // 调用周期（s），必须与任务一致
END_VAR
VAR_OUTPUT
    fOut         : LREAL;
    bLimited     : BOOL;            // 输出处于限幅
END_VAR
VAR
    fError       : LREAL;
    fInt         : LREAL;
    fDiff        : LREAL;
    fLastActual  : LREAL;
    fRaw         : LREAL;
    bFirst       : BOOL := TRUE;
END_VAR
''', '''
fError := fSetpoint - fActual;
IF bFirst THEN
    fLastActual := fActual;
    bFirst := FALSE;
END_IF
IF fCycle > 0.0 THEN
    fDiff := -fKp * fTv * (fActual - fLastActual) / fCycle;
END_IF
fLastActual := fActual;

IF bAuto THEN
    fRaw := fKp * fError + fInt + fDiff;
    fOut := LIMIT(fOutMin, fRaw, fOutMax);
    bLimited := fOut <> fRaw;
    // 只在不会加深饱和时积分
    IF fTn > 0.0 AND (NOT bLimited OR (fRaw > fOutMax AND fError * fKp < 0.0) OR (fRaw < fOutMin AND fError * fKp > 0.0)) THEN
        fInt := fInt + fKp * fError * fCycle / fTn;
    END_IF
ELSE
    fOut := LIMIT(fOutMin, fManual, fOutMax);
    bLimited := fOut <> fManual;
    fInt := fOut - fKp * fError;    // 切到自动时从当前输出开始
END_IF
''', '增益默认 0，不给出整定建议。需要整定、滤波或专用算法时用 Tc2_ControllerToolbox。', 'FB_Pid'),

    'analog_scale': _fb('模拟量换算：原始值换算为工程值，带断线判断和一阶滤波', [], '''
VAR_INPUT
    nRaw         : INT;             // 端子原始值
    nRawMin      : INT := 0;
    nRawMax      : INT := 32767;
    fMin         : LREAL := 0.0;    // 对应 nRawMin 的工程值
    fMax         : LREAL := 100.0;  // 对应 nRawMax 的工程值
    fFilter      : LREAL := 0.0;    // 滤波时间常数（s），0 表示不滤波
    fCycle       : LREAL := 0.01;   // 调用周期（s）
END_VAR
VAR_OUTPUT
    fValue       : LREAL;
    bRangeError  : BOOL;            // 原始值超出量程或量程参数无效
END_VAR
VAR
    fNew         : LREAL;
    bInit        : BOOL;
END_VAR
''', '''
bRangeError := nRawMax <= nRawMin OR nRaw < nRawMin OR nRaw > nRawMax;
IF nRawMax > nRawMin THEN
    fNew := fMin + (INT_TO_LREAL(nRaw) - INT_TO_LREAL(nRawMin)) * (fMax - fMin) / (INT_TO_LREAL(nRawMax) - INT_TO_LREAL(nRawMin));
    IF NOT bInit OR fFilter <= 0.0 OR fCycle <= 0.0 THEN
        fValue := fNew;
        bInit := TRUE;
    ELSE
        fValue := fValue + (fNew - fValue) * fCycle / (fFilter + fCycle);
    END_IF
END_IF
''', '每个模拟量一个实例；bRangeError 要参与停机或报警逻辑。', 'FB_AnalogScale'),

    'step_sequence': _fb('顺序步：启动、运行、复位和步超时', [], '''
VAR_INPUT
    bStart       : BOOL;
    bStop        : BOOL;
    bReset       : BOOL;
    bStepDone    : BOOL;            // 当前步的完成条件
    nLastStep    : INT := 3;
    tStepTimeout : TIME := T#10S;
END_VAR
VAR_OUTPUT
    nStep        : INT;             // 0 空闲，1..nLastStep 运行，-1 故障
    bBusy        : BOOL;
    bDone        : BOOL;
    bError       : BOOL;
    nErrorStep   : INT;             // 超时发生在哪一步
END_VAR
VAR
    rStart       : R_TRIG;
    tmrStep      : TON;
    nOldStep     : INT;
END_VAR
''', '''
rStart(CLK := bStart);
tmrStep(IN := nStep > 0 AND nStep = nOldStep, PT := tStepTimeout);
nOldStep := nStep;

IF nStep = 0 THEN
    IF rStart.Q AND NOT bStop THEN
        bDone := FALSE;
        nStep := 1;
    END_IF
ELSIF nStep > 0 THEN
    IF bStop THEN
        nStep := 0;
    ELSIF bStepDone THEN
        IF nStep >= nLastStep THEN
            bDone := TRUE;
            nStep := 0;
        ELSE
            nStep := nStep + 1;
        END_IF
    ELSIF tmrStep.Q THEN
        nErrorStep := nStep;
        nStep := -1;
    END_IF
ELSIF bReset THEN
    nErrorStep := 0;
    nStep := 0;
END_IF
bBusy := nStep > 0;
bError := nStep < 0;
''', '外部用 CASE fbSeq.nStep OF 写每一步的动作和完成条件，把完成条件接到 bStepDone。', 'FB_StepSequence'),

    'unit_test': _fb('单元测试套件（TcUnit）', ['TcUnit'], '''
VAR
    fbScale      : FB_AnalogScale;  // 被测功能块
END_VAR
''', '''
TEST('MidScale_Gives_Half');
fbScale(nRaw := 500, nRawMin := 0, nRawMax := 1000, fMin := 0.0, fMax := 10.0);
AssertEquals_LREAL(Expected := 5.0, Actual := fbScale.fValue, Delta := 0.001, Message := 'mid scale');
TEST_FINISHED();
''', 'TcUnit 是第三方开源库（tcunit.org），要先安装；PROGRAM 中声明本套件实例并调用 TcUnit.RUN()。不装库时用本工具的 st_test。', 'FB_AnalogScale_Test'),

    'opcua_tags': {
        'title': 'OPC UA 发布变量：用属性选择对外可见的变量和读写权限', 'libraries': [], 'kind': 'GVL',
        'declaration': '''{attribute 'qualified_only'}
VAR_GLOBAL
    {attribute 'OPC.UA.DA' := '1'}
    {attribute 'OPC.UA.DA.Access' := '1'}
    fTemperature : LREAL;           // 只读

    {attribute 'OPC.UA.DA' := '1'}
    {attribute 'OPC.UA.DA.Access' := '3'}
    fSetpoint    : LREAL;           // 可读可写

    nInternal    : DINT;            // 没有属性，不发布
END_VAR
''', 'implementation': '', 'default': 'GVL_OpcUa', 'licence': 'TF6100 OPC UA',
        'usage': 'PLC 工程要在 Settings 中勾选生成 TMC 文件，服务器用符号文件过滤。写权限只给确实需要外部写入的变量，并在 PLC 中检查范围。'},
}
MORE['unit_test']['declaration'] = 'FUNCTION_BLOCK {name} EXTENDS TcUnit.FB_TestSuite\n' + MORE['unit_test']['declaration'].split('\n', 1)[1]


def _check(name, title, typ, inputs, body):
    return {'title': title, 'libraries': [], 'kind': 'FUNCTION', 'default': name, 'fixed_name': True,
            'declaration': f'// 编译器自动调用，名称和参数不能改\nFUNCTION {name} : {typ}\nVAR_INPUT\n' + ''.join(f'    {i};\n' for i in inputs) + 'END_VAR\n', 'implementation': body,
            'usage': '加入工程后，编译器会在每处对应的操作前调用它，不需要自己调用。会增加周期时间。它只防止停机，不代表程序正确：调试时请记录触发次数并找到原因。不检查的对象加 {attribute \'no_check\'}。'}


def _range(name, typ):
    return _check(name, f'隐含检查：子范围类型越界时限制到边界（{typ}）', typ, [f'value : {typ}', f'lower : {typ}', f'upper : {typ}'],
                  f'IF value < lower THEN\n    {name} := lower;\nELSIF value > upper THEN\n    {name} := upper;\nELSE\n    {name} := value;\nEND_IF\n')


def _div(name, typ):
    zero, one = ('0.0', '1.0') if 'REAL' in typ else ('0', '1')
    return _check(name, f'隐含检查：除数为 0 时改用 1（{typ}）', typ, [f'divisor : {typ}'], f'IF divisor = {zero} THEN\n    {name} := {one};\nELSE\n    {name} := divisor;\nEND_IF\n')


MORE.update({
    'check_bounds': _check('CheckBounds', '隐含检查：数组下标越界时改用边界值', 'DINT', ['index : DINT', 'lower : DINT', 'upper : DINT'],
                           'IF index < lower THEN\n    CheckBounds := lower;\nELSIF index > upper THEN\n    CheckBounds := upper;\nELSE\n    CheckBounds := index;\nEND_IF\n'),
    'check_div_dint': _div('CheckDivDInt', 'DINT'), 'check_div_lint': _div('CheckDivLInt', 'LINT'), 'check_div_real': _div('CheckDivReal', 'REAL'), 'check_div_lreal': _div('CheckDivLReal', 'LREAL'),
    'check_range_signed': _range('CheckRangeSigned', 'DINT'), 'check_range_unsigned': _range('CheckRangeUnsigned', 'UDINT'),
    'check_lrange_signed': _range('CheckLRangeSigned', 'LINT'), 'check_lrange_unsigned': _range('CheckLRangeUnsigned', 'ULINT'),
    'check_pointer': _check('CheckPointer', '隐含检查：指针为空时停在可查的位置（框架）', 'POINTER TO BYTE', ['ptToTest : POINTER TO BYTE', 'iSize : DINT', 'iGran : DINT', 'bWrite : BOOL'],
                            '// 这里只能识别空指针；地址范围的检查要按工程补充\nIF ptToTest = 0 THEN\n    CheckPointer := 0;\nELSE\n    CheckPointer := ptToTest;\nEND_IF\n'),

    'lowpass': _fb('一阶低通滤波（PT1），可变周期，首次直接取当前值', [], """
VAR_INPUT
    fIn          : LREAL;
    fTimeConst   : LREAL := 0.1;    // 时间常数（s），0 表示不滤波
    fCycle       : LREAL := 0.01;   // 调用周期（s），必须与任务一致
    bReset       : BOOL;            // 重新从当前值开始
END_VAR
VAR_OUTPUT
    fOut         : LREAL;
END_VAR
VAR
    bRunning     : BOOL;
END_VAR
""", """
IF bReset OR NOT bRunning OR fTimeConst <= 0.0 OR fCycle <= 0.0 THEN
    fOut := fIn;
    bRunning := TRUE;
ELSE
    fOut := fOut + (fIn - fOut) * fCycle / (fTimeConst + fCycle);
END_IF
""", '滤波会带来约一个时间常数的滞后；保护和急停信号不要经过滤波。', 'FB_LowPass'),

    'moving_average': _fb('滑动平均，窗口 1～100 个周期', [], """
VAR_INPUT
    fIn          : LREAL;
    nWindow      : UINT := 10;      // 窗口长度（周期数），改变后重新开始
    bReset       : BOOL;
END_VAR
VAR_OUTPUT
    fOut         : LREAL;
    bFull        : BOOL;            // 窗口已经填满
END_VAR
VAR CONSTANT
    MAX_WINDOW   : UINT := 100;
END_VAR
VAR
    aValues      : ARRAY[0..MAX_WINDOW - 1] OF LREAL;
    nSize        : UINT;
    nNext        : UINT;
    nCount       : UINT;
    fSum         : LREAL;
    i            : UINT;
END_VAR
""", """
IF bReset OR nSize <> LIMIT(1, nWindow, MAX_WINDOW) THEN
    nSize := LIMIT(1, nWindow, MAX_WINDOW);
    nNext := 0;
    nCount := 0;
END_IF
aValues[nNext] := fIn;
nNext := (nNext + 1) MOD nSize;
nCount := MIN(nCount + 1, nSize);
// 每个周期重新求和，不会积累舍入误差
fSum := 0.0;
FOR i := 0 TO nCount - 1 DO
    fSum := fSum + aValues[i];
END_FOR
fOut := fSum / nCount;
bFull := nCount = nSize;
""", '窗口越长越平滑，滞后约为窗口的一半。', 'FB_MovingAverage'),

    'ramp': _fb('斜坡：给定值按上升和下降速率变化', [], """
VAR_INPUT
    fTarget      : LREAL;
    fRateUp      : LREAL := 1.0;    // 每秒最多增加多少，必须大于 0
    fRateDown    : LREAL := 1.0;    // 每秒最多减少多少，必须大于 0
    fCycle       : LREAL := 0.01;   // 调用周期（s）
    bHold        : BOOL;            // 停在当前值
END_VAR
VAR_OUTPUT
    fOut         : LREAL;
    bAtTarget    : BOOL;
    bError       : BOOL;            // 速率或周期无效
END_VAR
""", """
bError := fRateUp <= 0.0 OR fRateDown <= 0.0 OR fCycle <= 0.0;
IF NOT bError AND NOT bHold THEN
    IF fTarget > fOut THEN
        fOut := MIN(fTarget, fOut + fRateUp * fCycle);
    ELSE
        fOut := MAX(fTarget, fOut - fRateDown * fCycle);
    END_IF
END_IF
bAtTarget := fOut = fTarget;
""", '用于给定值，不能代替驱动器或 NC 的加速度限制。', 'FB_Ramp'),

    'alarm': _fb('报警：延时触发、锁存、确认后消失，记录次数', ['Tc2_Standard'], """
VAR_INPUT
    bCondition   : BOOL;            // 故障条件
    tDelay       : TIME := T#100MS; // 条件持续多久才报警
    bAck         : BOOL;            // 确认（上升沿）
END_VAR
VAR_OUTPUT
    bAlarm       : BOOL;            // 锁存：条件消失并确认后才复位
    bActive      : BOOL;            // 条件现在仍存在
    nCount       : UDINT;           // 触发次数
END_VAR
VAR
    fbDelay      : TON;
    fbAck        : R_TRIG;
    bAcked       : BOOL;
END_VAR
""", """
fbDelay(IN := bCondition, PT := tDelay);
fbAck(CLK := bAck);
bActive := fbDelay.Q;
IF bActive AND NOT bAlarm THEN
    bAlarm := TRUE;
    bAcked := FALSE;
    nCount := nCount + 1;
END_IF
IF fbAck.Q THEN
    bAcked := bAlarm;
END_IF
IF bAlarm AND bAcked AND NOT bActive THEN
    bAlarm := FALSE;
END_IF
""", '安全停机由安全回路完成，不能依赖这个功能块。', 'FB_Alarm'),

    'signal_capture': _fb('触发采集：在 PLC 里连续记录，触发时保留前后各一段，一个周期都不漏', [], """
VAR_INPUT
    bArm         : BOOL;            // 上升沿：清空并开始记录
    bTrigger     : BOOL;            // 上升沿：触发时刻
    fValue1      : LREAL;
    fValue2      : LREAL;
    nPost        : DINT := 100;     // 触发后再记多少个周期，其余位置留给触发前
    nTimeout     : UDINT := 0;      // 等待触发的最多周期数，0 不限
END_VAR
VAR_OUTPUT
    bArmed       : BOOL;
    bDone        : BOOL;            // 采集完成，aOut1、aOut2 可读
    bTimeout     : BOOL;            // 没有等到触发
    nCount       : DINT;            // 有效样本数
    nTriggerAt   : DINT;            // 触发样本在 aOut 中的下标
    aOut1        : ARRAY[0..999] OF LREAL;   // 按时间先后排好
    aOut2        : ARRAY[0..999] OF LREAL;
END_VAR
VAR CONSTANT
    SIZE         : DINT := 1000;
END_VAR
VAR
    aRing1       : ARRAY[0..999] OF LREAL;
    aRing2       : ARRAY[0..999] OF LREAL;
    rArm         : R_TRIG;
    rTrigger     : R_TRIG;
    nHead        : DINT;            // 下一个写入位置
    nLeft        : DINT;
    nWait        : UDINT;
    nCopy        : DINT := -1;
    bHit         : BOOL;
    i            : DINT;
END_VAR
""", """rArm(CLK := bArm);
rTrigger(CLK := bTrigger);
IF rArm.Q THEN
    bArmed := TRUE;
    bDone := FALSE;
    bTimeout := FALSE;
    bHit := FALSE;
    nCount := 0;
    nHead := 0;
    nWait := 0;
    nCopy := -1;
END_IF
IF bArmed THEN
    aRing1[nHead] := fValue1;
    aRing2[nHead] := fValue2;
    nHead := (nHead + 1) MOD SIZE;
    nCount := MIN(nCount + 1, SIZE);
    IF NOT bHit THEN
        nWait := nWait + 1;
        IF rTrigger.Q THEN
            bHit := TRUE;
            nLeft := LIMIT(0, nPost, SIZE - 1);
        ELSIF nTimeout > 0 AND nWait >= nTimeout THEN
            bTimeout := TRUE;
            bArmed := FALSE;
        END_IF
    ELSE
        nLeft := nLeft - 1;
    END_IF
    IF bHit AND nLeft <= 0 THEN
        bArmed := FALSE;
        nTriggerAt := nCount - 1 - LIMIT(0, nPost, SIZE - 1);
        nCopy := 0;
    END_IF
ELSIF nCopy >= 0 THEN               // 分几个周期排好顺序，不拉长任务
    FOR i := 1 TO 200 DO
        IF nCopy < nCount THEN
            aOut1[nCopy] := aRing1[(nHead - nCount + nCopy + SIZE) MOD SIZE];
            aOut2[nCopy] := aRing2[(nHead - nCount + nCopy + SIZE) MOD SIZE];
            nCopy := nCopy + 1;
        END_IF
    END_FOR
    IF nCopy >= nCount THEN
        nCopy := -1;
        bDone := TRUE;
    END_IF
END_IF
""", '每个 PLC 周期调用一次；样本间隔就是任务周期。用 csv_log 或 record_batch 把 aOut 写成文件，再用 signal_analyze 分析。', 'FB_SignalCapture'),

    'byte_frame': _fb('字节流拆帧：帧头、长度、数据、CRC16，能处理半包、粘包和坏帧', [], """
VAR_INPUT
    nIn          : DINT;            // 本周期新收到的字节数
    aIn          : ARRAY[0..255] OF BYTE;
    nHeader      : BYTE := 16#AA;
END_VAR
VAR_OUTPUT
    bFrame       : BOOL;            // 一个周期的脉冲：aData 中有一帧
    nData        : DINT;
    aData        : ARRAY[0..63] OF BYTE;
    nFrames      : UDINT;           // 好帧
    nCrcErrors   : UDINT;
    nSkipped     : UDINT;           // 为重新对齐丢掉的字节
    nOverflow    : UDINT;           // 缓冲放不下的字节
END_VAR
VAR CONSTANT
    SIZE         : DINT := 512;
    DATA_MAX     : DINT := 64;
END_VAR
VAR
    aBuf         : ARRAY[0..511] OF BYTE;
    nBuf         : DINT;
    nLen         : DINT;
    nUse         : DINT;
    nCrc         : WORD;
    i            : DINT;
    k            : DINT;
END_VAR
""", """// 帧格式：帧头 1 字节、数据长度 1 字节、数据、CRC16（Modbus 算法，低字节在前，从帧头算起）
bFrame := FALSE;
FOR i := 0 TO nIn - 1 DO
    IF nBuf < SIZE THEN
        aBuf[nBuf] := aIn[i];
        nBuf := nBuf + 1;
    ELSE
        nOverflow := nOverflow + 1;
    END_IF
END_FOR
nUse := 0;                          // 每周期最多取出一帧，剩下的下个周期处理
WHILE NOT bFrame AND nBuf - nUse >= 2 DO
    nLen := BYTE_TO_DINT(aBuf[nUse + 1]);
    IF aBuf[nUse] <> nHeader OR nLen = 0 OR nLen > DATA_MAX THEN
        nUse := nUse + 1;
        nSkipped := nSkipped + 1;
    ELSIF nBuf - nUse < nLen + 4 THEN
        EXIT;                       // 半包：等后面的字节
    ELSE
        nCrc := 16#FFFF;
        FOR i := 0 TO nLen + 1 DO
            nCrc := nCrc XOR BYTE_TO_WORD(aBuf[nUse + i]);
            FOR k := 1 TO 8 DO
                IF (nCrc AND 16#0001) <> 0 THEN
                    nCrc := SHR(nCrc, 1) XOR 16#A001;
                ELSE
                    nCrc := SHR(nCrc, 1);
                END_IF
            END_FOR
        END_FOR
        IF WORD_TO_BYTE(nCrc) = aBuf[nUse + nLen + 2] AND WORD_TO_BYTE(SHR(nCrc, 8)) = aBuf[nUse + nLen + 3] THEN
            nData := nLen;
            FOR i := 0 TO nLen - 1 DO
                aData[i] := aBuf[nUse + 2 + i];
            END_FOR
            nUse := nUse + nLen + 4;
            nFrames := nFrames + 1;
            bFrame := TRUE;
        ELSE
            nCrcErrors := nCrcErrors + 1;
            nUse := nUse + 1;       // 从下一个字节重新找帧头
            nSkipped := nSkipped + 1;
        END_IF
    END_IF
END_WHILE
IF nUse > 0 THEN
    FOR i := nUse TO nBuf - 1 DO
        aBuf[i - nUse] := aBuf[i];
    END_FOR
    nBuf := nBuf - nUse;
END_IF
""", '每个周期调用一次；没有新数据时 nIn 给 0。校验算法、帧头和长度字节以设备手册为准。', 'FB_ByteFrame'),

    'store_forward': _fb('断线缓存和补传：带序号，等对方确认后才删除，补传的数据有标记', [], """
VAR_INPUT
    bOnline      : BOOL;            // 连接正常
    bPut         : BOOL;            // 每个上升沿存入一条
    fValue       : LREAL;
    nTime        : ULINT;           // 采样时刻
    bAck         : BOOL;            // 对方确认
    nAckSeq      : UDINT;           // 确认的序号
    tRetry       : TIME := T#2S;    // 多久没有确认就重发同一条
END_VAR
VAR_OUTPUT
    bSend        : BOOL;            // 一个周期的脉冲：发出下面这一条
    nSeq         : UDINT;           // 对方按序号去重
    fOut         : LREAL;
    nTimeOut     : ULINT;
    bBackfill    : BOOL;            // 断线期间存下的历史数据，不能当实时值用
    nWaiting     : DINT;            // 还没有确认的条数
    nLost        : UDINT;           // 缓存满而丢弃的最旧数据
END_VAR
VAR CONSTANT
    SIZE         : DINT := 200;
END_VAR
VAR
    aValue       : ARRAY[0..199] OF LREAL;
    aTime        : ARRAY[0..199] OF ULINT;
    aSeq         : ARRAY[0..199] OF UDINT;
    aOld         : ARRAY[0..199] OF BOOL;
    nHead        : DINT;
    nNext        : UDINT := 1;
    n            : DINT;
    bWaitAck     : BOOL;
    tmrRetry     : TON;
    rPut         : R_TRIG;
END_VAR
""", """bSend := FALSE;
rPut(CLK := bPut);
IF rPut.Q THEN
    IF nWaiting = SIZE THEN
        nHead := (nHead + 1) MOD SIZE;
        nWaiting := nWaiting - 1;
        nLost := nLost + 1;
        bWaitAck := FALSE;
    END_IF
    n := (nHead + nWaiting) MOD SIZE;
    aValue[n] := fValue;
    aTime[n] := nTime;
    aSeq[n] := nNext;
    aOld[n] := NOT bOnline;
    nNext := nNext + 1;
    nWaiting := nWaiting + 1;
END_IF
IF NOT bOnline THEN
    bWaitAck := FALSE;
    FOR n := 0 TO nWaiting - 1 DO   // 断线时还没确认的都算历史数据
        aOld[(nHead + n) MOD SIZE] := TRUE;
    END_FOR
END_IF
IF bAck AND bWaitAck AND nWaiting > 0 AND nAckSeq = aSeq[nHead] THEN
    nHead := (nHead + 1) MOD SIZE;
    nWaiting := nWaiting - 1;
    bWaitAck := FALSE;
END_IF
tmrRetry(IN := bWaitAck, PT := tRetry);
IF tmrRetry.Q THEN
    bWaitAck := FALSE;
    tmrRetry(IN := FALSE);
END_IF
IF bOnline AND NOT bWaitAck AND nWaiting > 0 THEN
    bSend := TRUE;
    bWaitAck := TRUE;
    nSeq := aSeq[nHead];
    fOut := aValue[nHead];
    nTimeOut := aTime[nHead];
    bBackfill := aOld[nHead];
END_IF
""", '把 bSend 接到 tcp_client 或 mqtt_client 的发送，收到确认报文时给 bAck 和序号。接收方按序号去重，看到 bBackfill 的数据只存档。', 'FB_StoreForward'),

    'record_batch': _fb('分批记录：两块缓冲轮换，写文件慢或出错时不影响控制任务，丢了多少看得见', [], """
VAR_INPUT
    bAdd         : BOOL;            // TRUE 的每个周期存一行
    aRow         : ARRAY[1..4] OF LREAL;
    bFlush       : BOOL;            // 上升沿：没有满的也交出去
    bWritten     : BOOL;            // 写文件的功能块报告：这一批已写完
    bFailed      : BOOL;            // 写文件的功能块报告：这一批写失败
    nRetryMax    : UINT := 3;
END_VAR
VAR_OUTPUT
    bBatch       : BOOL;            // 有一批等待写入：aOut 的前 nOut 行
    nOut         : DINT;
    nBatch       : UDINT;           // 批号
    nTry         : UINT;            // 第几次写这一批
    nLost        : UDINT;           // 丢失的行数
    bAlarm       : BOOL;            // 有数据丢失或写入失败
    aOut         : ARRAY[0..99, 1..4] OF LREAL;
END_VAR
VAR CONSTANT
    ROWS         : DINT := 100;
END_VAR
VAR
    aFill        : ARRAY[0..99, 1..4] OF LREAL;
    nFill        : DINT;
    rFlush       : R_TRIG;
    rWritten     : R_TRIG;
    rFailed      : R_TRIG;
    bWant        : BOOL;
    k            : INT;
END_VAR
""", """rFlush(CLK := bFlush);
rWritten(CLK := bWritten);
rFailed(CLK := bFailed);
IF bBatch AND rWritten.Q THEN
    bBatch := FALSE;
ELSIF bBatch AND rFailed.Q THEN
    bAlarm := TRUE;
    IF nTry >= nRetryMax THEN
        nLost := nLost + DINT_TO_UDINT(nOut);
        bBatch := FALSE;
    ELSE
        nTry := nTry + 1;           // 同一批再写一次
    END_IF
END_IF
IF bAdd THEN
    IF nFill < ROWS THEN
        FOR k := 1 TO 4 DO
            aFill[nFill, k] := aRow[k];
        END_FOR
        nFill := nFill + 1;
    ELSE
        nLost := nLost + 1;         // 两块都满：只计数，不等待
        bAlarm := TRUE;
    END_IF
END_IF
bWant := bWant OR rFlush.Q;
IF NOT bBatch AND nFill > 0 AND (nFill = ROWS OR bWant) THEN
    aOut := aFill;
    nOut := nFill;
    nFill := 0;
    nBatch := nBatch + 1;
    nTry := 1;
    bBatch := TRUE;
    bWant := FALSE;
END_IF
""", '控制任务里只调用这个功能块；写文件（csv_log 或 FB_FileWrite）放在低优先级任务里。每次写完或失败给一个脉冲。', 'FB_RecordBatch'),

    'start_permit': _fb('启动许可：逐项条件、首个拒绝原因、条件恢复后要重新授权', [], """
VAR_INPUT
    aOk          : ARRAY[1..16] OF BOOL;    // 每一项条件，TRUE 表示满足（急停和门的状态只读自安全系统）
    nUsed        : INT := 16;               // 使用前几项
    bRequest     : BOOL;                    // 上升沿：请求许可
    bRevoke      : BOOL;                    // 主动收回：换操作员、退出维护、远程失联
END_VAR
VAR_OUTPUT
    bReady       : BOOL;                    // 所有条件都满足，但还没有许可
    bPermit      : BOOL;                    // 已许可；任一条件丢失立即收回，条件恢复不会自动给回
    nMissing     : WORD;                    // 现在不满足的条件：第 0 位是第 1 项
    nRefused     : INT;                     // 上一次请求被哪一项拒绝，0 表示没有被拒绝
    nLostBy      : INT;                     // 许可是因为哪一项丢失的，-1 表示主动收回
    nGrant       : UDINT;                   // 第几次许可：把它写进运动请求，旧号码的请求不再有效
END_VAR
VAR
    rRequest     : R_TRIG;
    i            : INT;
    nFirst       : INT;
    bArmed       : BOOL;
END_VAR
""", """rRequest(CLK := bRequest);
nMissing := 0;
nFirst := 0;
FOR i := 1 TO LIMIT(0, nUsed, 16) DO
    IF NOT aOk[i] THEN
        nMissing := nMissing OR SHL(WORD#1, i - 1);
        IF nFirst = 0 THEN
            nFirst := i;
        END_IF
    END_IF
END_FOR
IF nUsed < 1 THEN
    nFirst := 1;                            // 没有配置条件时不许可
END_IF
IF bPermit AND (nFirst > 0 OR bRevoke) THEN
    bPermit := FALSE;
    nLostBy := SEL(nFirst > 0, -1, nFirst);
END_IF
IF rRequest.Q AND bArmed THEN               // 上电时已经按着的按钮不算请求
    nRefused := nFirst;
    IF nFirst = 0 AND NOT bRevoke AND NOT bPermit THEN
        bPermit := TRUE;
        nGrant := nGrant + 1;
        nLostBy := 0;
    END_IF
END_IF
bArmed := bArmed OR NOT bRequest;
bReady := nFirst = 0 AND NOT bPermit;
""", '这是普通程序的联锁，不能代替安全回路。bPermit 接到使能条件；收到许可后仍要有单独的运动命令。', 'FB_StartPermit'),

    'alarm_list': _fb('报警列表：首个报警、重复计数、发生/确认/消失分别记录，报警风暴时不刷屏', [], """
VAR_INPUT
    aActive      : ARRAY[1..32] OF BOOL;    // 故障条件，编号就是报警号
    bAck         : BOOL;                    // 上升沿：确认现有的全部报警
    nTime        : ULINT;                   // 当前时刻，例如 F_GetSystemTime()
    nQuiet       : ULINT := 50000000;       // 消失后这么久之内再次发生只计数，不新增显示（单位同 nTime，默认 5 s）
END_VAR
VAR_OUTPUT
    nFirst       : INT;                     // 这一轮的首个报警；全部消失并确认后清零
    nShown       : UDINT;                   // 应该提示的新报警次数
    nOpen        : INT;                     // 没有消失或没有确认的个数
    aCount       : ARRAY[1..32] OF UDINT;   // 每个报警发生的次数，被抑制的也算
    aRaised      : ARRAY[1..32] OF ULINT;   // 最近一次发生、确认、消失的时刻
    aAcked       : ARRAY[1..32] OF ULINT;
    aCleared     : ARRAY[1..32] OF ULINT;
    aOpen        : ARRAY[1..32] OF BOOL;
    aLogId       : ARRAY[0..199] OF INT;    // 原始事件：报警号，不受抑制影响
    aLogKind     : ARRAY[0..199] OF INT;    // 1 发生，2 确认，3 消失
    aLogTime     : ARRAY[0..199] OF ULINT;
    nLog         : UDINT;                   // 事件总数；最新一条在 (nLog - 1) MOD 200
END_VAR
VAR
    aLast        : ARRAY[1..32] OF BOOL;
    aSeen        : ARRAY[1..32] OF BOOL;    // 已确认
    rAck         : R_TRIG;
    i            : INT;
    k            : INT;
    nPlace       : DINT;
END_VAR
""", """rAck(CLK := bAck);
nOpen := 0;
FOR i := 1 TO 32 DO
    FOR k := 1 TO 3 DO                      // 先发生，再确认，最后消失
        IF (k = 1 AND aActive[i] AND NOT aLast[i]) OR (k = 2 AND rAck.Q AND aOpen[i] AND NOT aSeen[i]) OR (k = 3 AND aLast[i] AND NOT aActive[i]) THEN
            nPlace := UDINT_TO_DINT(nLog MOD 200);
            aLogId[nPlace] := i;
            aLogKind[nPlace] := k;
            aLogTime[nPlace] := nTime;
            nLog := nLog + 1;
            CASE k OF
                1:
                    IF aCount[i] = 0 OR nTime - aCleared[i] > nQuiet THEN
                        nShown := nShown + 1;
                        aSeen[i] := FALSE;
                    END_IF
                    aCount[i] := aCount[i] + 1;
                    aRaised[i] := nTime;
                    aOpen[i] := TRUE;
                    IF nFirst = 0 THEN
                        nFirst := i;
                    END_IF
                2:
                    aSeen[i] := TRUE;
                    aAcked[i] := nTime;
                3:
                    aCleared[i] := nTime;
            END_CASE
        END_IF
    END_FOR
    aLast[i] := aActive[i];
    IF aOpen[i] AND aSeen[i] AND NOT aActive[i] THEN
        aOpen[i] := FALSE;
    END_IF
    IF aOpen[i] THEN
        nOpen := nOpen + 1;
    END_IF
END_FOR
IF nOpen = 0 THEN
    nFirst := 0;
END_IF
""", '同一周期内同时发生的报警按编号从小到大排序，把可能的根本原因排在前面。事件要长期保存时，用 record_batch 或 event_message 模板写出。', 'FB_AlarmList'),

    'csv_rotate': _fb('CSV 日志：按日期和行数换文件，重启后不覆盖旧文件，字段按 CSV 规则加引号', [], """
VAR_INPUT
    bRow         : BOOL;                    // TRUE 的每个周期生成一行
    dtNow        : DT;                      // 控制器本地时间，例如来自 system_time 模板
    sFolder      : STRING(100) := 'C:\\Temp\\';
    sPrefix      : STRING(30) := 'log';
    sHead        : STRING(200) := 'seq,time,part,torque_Nm,result';  // 表头，写明单位
    aField       : ARRAY[1..6] OF STRING(40);
    nFields      : INT := 1;
    nMaxRows     : UDINT := 10000;          // 一个文件最多几行
END_VAR
VAR_OUTPUT
    sPath        : STRING(200);             // 这一行写入哪个文件
    sLine        : STRING(255);             // 一行文本，不含换行
    bNewFile     : BOOL;                    // TRUE：先写 sHead，再写 sLine
    bTooLong     : BOOL;                    // 一行放不下，已截断
    nRows        : UDINT;                   // 当前文件的行数
    nSeq         : UDINT;                   // 单调递增的行号，时间被调整时仍能排序
END_VAR
VAR
    sTime        : STRING(30);
    sDay         : STRING(10);
    sPart        : STRING(100);
    i            : INT;
    k            : INT;
END_VAR
""", """bNewFile := FALSE;
IF bRow THEN
    sTime := DELETE(DT_TO_STRING(dtNow), 3, 1);     // 去掉 'DT#'
    IF sPath = '' OR LEFT(sTime, 10) <> sDay OR nRows >= nMaxRows THEN
        sDay := LEFT(sTime, 10);
        sPart := sTime;                             // 文件名里不能有冒号
        WHILE FIND(sPart, ':') > 0 DO
            sPart := DELETE(sPart, 1, FIND(sPart, ':'));
        END_WHILE
        sPath := CONCAT(CONCAT(CONCAT(CONCAT(sFolder, sPrefix), '_'), sPart), CONCAT(CONCAT('_', UDINT_TO_STRING(nSeq)), '.csv'));
        nRows := 0;
        bNewFile := TRUE;
    END_IF
    nSeq := nSeq + 1;
    nRows := nRows + 1;
    sLine := CONCAT(CONCAT(UDINT_TO_STRING(nSeq), ','), sTime);
    bTooLong := FALSE;
    FOR i := 1 TO LIMIT(0, nFields, 6) DO
        sPart := aField[i];
        IF FIND(sPart, ',') > 0 OR FIND(sPart, '"') > 0 THEN
            k := 1;
            WHILE k <= LEN(sPart) DO
                IF MID(sPart, 1, k) = '"' THEN
                    sPart := INSERT(sPart, '"', k);
                    k := k + 1;
                END_IF
                k := k + 1;
            END_WHILE
            sPart := CONCAT(CONCAT('"', sPart), '"');
        END_IF
        bTooLong := bTooLong OR LEN(sLine) + LEN(sPart) + 1 > 254;
        sLine := CONCAT(CONCAT(sLine, ','), sPart);
    END_FOR
END_IF
""", '把 sPath 和 sLine 交给 csv_log 模板写入（低优先级任务）。文件夹必须已存在；中文路径能否打开取决于控制器的代码页，要在目标机上核对。', 'FB_CsvRotate'),

    'ring_buffer': _fb('环形缓冲：先进先出，写满时可选拒绝或覆盖最旧的数据', [], """
VAR_INPUT
    bOverwrite   : BOOL;            // 写满时覆盖最旧的数据
END_VAR
VAR_OUTPUT
    nCount       : UDINT;
    nLost        : UDINT;           // 被拒绝或覆盖的数量
END_VAR
VAR CONSTANT
    SIZE         : UDINT := 64;
END_VAR
VAR
    aData        : ARRAY[0..SIZE - 1] OF LREAL;
    nHead        : UDINT;           // 下一个读出的位置
    bPush        : BOOL;
    bPop         : BOOL;
    fIn          : LREAL;
    fOut         : LREAL;
    bOk          : BOOL;
END_VAR
""", """
// 每次调用执行一次：先读后写
bOk := FALSE;
IF bPop AND nCount > 0 THEN
    fOut := aData[nHead];
    nHead := (nHead + 1) MOD SIZE;
    nCount := nCount - 1;
    bOk := TRUE;
END_IF
IF bPush THEN
    IF nCount = SIZE THEN
        nLost := nLost + 1;
        IF bOverwrite THEN
            nHead := (nHead + 1) MOD SIZE;
            nCount := nCount - 1;
        END_IF
    END_IF
    IF nCount < SIZE THEN
        aData[(nHead + nCount) MOD SIZE] := fIn;
        nCount := nCount + 1;
        bOk := TRUE;
    END_IF
END_IF
bPush := FALSE;
bPop := FALSE;
""", '建议用 plc_add_member 加方法 Push、Pop 来设置 bPush/fIn 和 bPop。只能在一个任务中使用；两个任务之间交换数据要加互斥。', 'FB_RingBuffer'),

    'state_machine': _fb('状态机：空闲、启动、运行、停止、故障，带超时和进入动作', ['Tc2_Standard'], """
VAR_INPUT
    bStart       : BOOL;
    bStop        : BOOL;
    bReset       : BOOL;
    bReady       : BOOL;            // 启动条件已完成（反馈）
    bFault       : BOOL;            // 外部故障
    tTimeout     : TIME := T#5S;    // 启动和停止的最长时间
END_VAR
VAR_OUTPUT
    bRunning     : BOOL;
    bError       : BOOL;
    nErrorState  : INT;             // 出错时所在的状态
    nState       : INT;             // 0 空闲 10 启动 20 运行 30 停止 90 故障
END_VAR
VAR
    nLast        : INT := -1;
    bEntry       : BOOL;            // 进入新状态后的第一个周期
    fbTimeout    : TON;
END_VAR
""", """
bEntry := nState <> nLast;
nLast := nState;
fbTimeout(IN := NOT bEntry AND (nState = 10 OR nState = 30), PT := tTimeout);

CASE nState OF
    0:
        IF bStart AND NOT bStop THEN
            nState := 10;
        END_IF
    10:
        IF bStop THEN
            nState := 30;
        ELSIF bReady THEN
            nState := 20;
        END_IF
    20:
        IF bStop THEN
            nState := 30;
        END_IF
    30:
        IF NOT bReady THEN
            nState := 0;
        END_IF
    90:
        IF bReset AND NOT bFault THEN
            nState := 0;
        END_IF
ELSE
    nState := 90;
END_CASE

IF nState <> 90 AND (bFault OR fbTimeout.Q) THEN
    nErrorState := nState;
    nState := 90;
END_IF
bRunning := nState = 20;
bError := nState = 90;
""", '输出由外部按 nState 决定。改成枚举：先建 E_State，再把数字换成 E_State.xxx。', 'FB_StateMachine'),

    'recipe': {'title': '配方：断电保持的多组参数，切换前检查范围', 'libraries': [], 'kind': 'FUNCTION_BLOCK', 'default': 'FB_Recipe',
               'declaration': """FUNCTION_BLOCK {name}
VAR_INPUT
    nSelect      : UINT := 1;       // 配方号 1～20
    bLoad        : BOOL;            // 上升沿：取出配方
    bSave        : BOOL;            // 上升沿：保存当前值
END_VAR
VAR_IN_OUT
    fSpeed       : LREAL;           // 当前使用的参数
    fPosition    : LREAL;
END_VAR
VAR_OUTPUT
    bError       : BOOL;            // 配方号或数值超出范围，没有执行
END_VAR
VAR CONSTANT
    COUNT        : UINT := 20;
    SPEED_MAX    : LREAL := 1000.0;
    POSITION_MAX : LREAL := 10000.0;
END_VAR
VAR
    bLastLoad    : BOOL;
    bLastSave    : BOOL;
END_VAR
VAR PERSISTENT
    aSpeed       : ARRAY[1..COUNT] OF LREAL;
    aPosition    : ARRAY[1..COUNT] OF LREAL;
END_VAR
""", 'implementation': """IF (bLoad AND NOT bLastLoad) OR (bSave AND NOT bLastSave) THEN
    bError := nSelect < 1 OR nSelect > COUNT;
    IF NOT bError THEN
        IF bSave THEN
            bError := fSpeed < 0.0 OR fSpeed > SPEED_MAX OR ABS(fPosition) > POSITION_MAX;
            IF NOT bError THEN
                aSpeed[nSelect] := fSpeed;
                aPosition[nSelect] := fPosition;
            END_IF
        ELSE
            fSpeed := aSpeed[nSelect];
            fPosition := aPosition[nSelect];
        END_IF
    END_IF
END_IF
bLastLoad := bLoad;
bLastSave := bSave;
""", 'usage': '断电保持数据在正常关机时写入；意外断电需要 UPS 或 persistent_save 模板。设备运动时不要切换配方。'},

    'fb_lifecycle': {'title': '功能块生命周期：FB_init、FB_reinit、FB_exit 三个方法的写法', 'libraries': [], 'kind': 'FUNCTION_BLOCK', 'default': 'FB_Lifecycle',
                     'declaration': 'FUNCTION_BLOCK {name}\nVAR\n    nId          : UDINT;\n    bReady       : BOOL;\nEND_VAR\n', 'implementation': '',
                     'members': [
                         {'kind': 'METHOD', 'name': 'FB_init', 'implementation': '// 每次下载和初始化时调用；bInCopyCode 为 TRUE 表示在线修改中的复制\nTHIS^.nId := nIdent;\nbReady := NOT bInCopyCode;\n',
                          'declaration': 'METHOD FB_init : BOOL\nVAR_INPUT\n    bInitRetains : BOOL;            // 系统固定参数\n    bInCopyCode  : BOOL;            // 系统固定参数\n    nIdent       : UDINT;           // 自己的参数：fb : FB_Lifecycle(nIdent := 1);\nEND_VAR\n'},
                         {'kind': 'METHOD', 'name': 'FB_reinit', 'implementation': '// 在线修改把旧实例复制到新位置之后调用：重新设置指针和引用\nbReady := TRUE;\n', 'declaration': 'METHOD FB_reinit : BOOL\n'},
                         {'kind': 'METHOD', 'name': 'FB_exit', 'implementation': '// 下载、复位或在线修改之前调用：释放 __NEW 的内存、关闭句柄\nbReady := FALSE;\n',
                          'declaration': 'METHOD FB_exit : BOOL\nVAR_INPUT\n    bInCopyCode  : BOOL;            // TRUE 表示随后会复制实例\nEND_VAR\n'}],
                     'usage': '先写入功能块，再把 members 里的三个方法逐个用 plc_change 的 add_member 加入。FB_init 中不要访问其他实例，那时它们可能还没有初始化。'},
})
