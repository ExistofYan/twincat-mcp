//== DUT MC_BufferMode
TYPE MC_BufferMode :
(
    MC_Aborting,
    MC_Buffered,
    MC_BlendingLow,
    MC_BlendingPrevious,
    MC_BlendingNext,
    MC_BlendingHigh
);
END_TYPE
//--


//== DUT MC_Direction
TYPE MC_Direction :
(
    MC_Positive_Direction := 1,
    MC_Shortest_Way := 2,
    MC_Negative_Direction := 3,
    MC_Current_Direction := 4,
    MC_Undefined_Direction := 128
);
END_TYPE
//--


//== DUT MC_HomingMode
TYPE MC_HomingMode :
(
    MC_DefaultHoming,
    MC_Direct,
    MC_ForceCalibration,
    MC_ResetCalibration
);
END_TYPE
//--


//== DUT E_JogMode
TYPE E_JogMode :
(
    MC_JOGMODE_STANDARD_SLOW,
    MC_JOGMODE_STANDARD_FAST,
    MC_JOGMODE_CONTINOUS,
    MC_JOGMODE_INCHING,
    MC_JOGMODE_INCHING_MODULO
);
END_TYPE
//--


//== DUT E_DriveOperationMode
TYPE E_DriveOperationMode :
(
    DriveOperationMode_Default := 0,
    DriveOperationMode_Torque := 1,
    DriveOperationMode_Velo1 := 2,
    DriveOperationMode_Velo2 := 3,
    DriveOperationMode_Pos1 := 4,
    DriveOperationMode_Pos2 := 5,
    DriveOperationMode_TorqueAndCommutationAngle := 6,
    DriveOperationMode_VelocityMode := 34,
    DriveOperationMode_DriveBasedHoming := 38,
    DriveOperationMode_Index0 := 100,
    DriveOperationMode_Index1 := 101,
    DriveOperationMode_Index2 := 102,
    DriveOperationMode_Index3 := 103
);
END_TYPE
//--


//== DUT E_ReadMode
TYPE E_ReadMode :
(
    READMODE_ONCE := 1,
    READMODE_CYCLIC
);
END_TYPE
//--


//== DUT E_PositionType
TYPE E_PositionType :
(
    POSITIONTYPE_ABSOLUTE := 1,
    POSITIONTYPE_RELATIVE
);
END_TYPE
//--


//== DUT E_SuperpositionMode
TYPE E_SuperpositionMode :
(
    SUPERPOSITIONMODE_VELOREDUCTION_ADDITIVEMOTION := 1,
    SUPERPOSITIONMODE_VELOREDUCTION_LIMITEDMOTION,
    SUPERPOSITIONMODE_LENGTHREDUCTION_ADDITIVEMOTION,
    SUPERPOSITIONMODE_LENGTHREDUCTION_LIMITEDMOTION,
    SUPERPOSITIONMODE_ACCREDUCTION_ADDITIVEMOTION,
    SUPERPOSITIONMODE_ACCREDUCTION_LIMITEDMOTION
);
END_TYPE
//--


//== DUT E_TouchProbe
TYPE E_TouchProbe :
(
    TouchProbe1 := 1,
    TouchProbe2,
    TouchProbe3,
    TouchProbe4,
    PlcEvent := 10
);
END_TYPE
//--


//== DUT E_SignalSource
TYPE E_SignalSource :
(
    SignalSource_Default,
    SignalSource_Input1,
    SignalSource_Input2,
    SignalSource_Input3,
    SignalSource_Input4,
    SignalSource_ZeroPulse := 128,
    SignalSource_DriveDefined
);
END_TYPE
//--


//== DUT E_SignalEdge
TYPE E_SignalEdge :
(
    RisingEdge,
    FallingEdge
) UINT;
END_TYPE
//--


//== DUT E_TouchProbeMode
TYPE E_TouchProbeMode :
(
    TOUCHPROBEMODE_SINGLE_COMPATIBILITYMODE,
    TOUCHPROBEMODE_SINGLE,
    TOUCHPROBEMODE_CONTINOUS
);
END_TYPE
//--


//== DUT MC_AxisStates
TYPE MC_AxisStates :
(
    MC_AXISSTATE_UNDEFINED,
    MC_AXISSTATE_DISABLED,
    MC_AXISSTATE_STANDSTILL,
    MC_AXISSTATE_ERRORSTOP,
    MC_AXISSTATE_STOPPING,
    MC_AXISSTATE_HOMING,
    MC_AXISSTATE_DISCRETEMOTION,
    MC_AXISSTATE_CONTINOUSMOTION,
    MC_AXISSTATE_SYNCHRONIZEDMOTION
);
END_TYPE
//--


//== DUT TRIGGER_REF
TYPE TRIGGER_REF :
STRUCT
    EncoderID : UDINT;
    TouchProbe : E_TouchProbe;
    SignalSource : E_SignalSource;
    Edge : E_SignalEdge;
    Mode : E_TouchProbeMode;
    PlcEvent : BOOL;
    ModuloPositions : BOOL;
END_STRUCT
END_TYPE
//--


//== DUT PLCTONC_AXIS_REF_CTRL
TYPE PLCTONC_AXIS_REF_CTRL :
STRUCT
    Enable : BOOL;
    FeedEnablePlus : BOOL;
    FeedEnableMinus : BOOL;
    HomingSensor : BOOL;
    AcceptBlockedDrive : BOOL;
    PlcDebugFlag : BOOL;
    NcDebugFlag : BOOL;
END_STRUCT
END_TYPE
//--


//== DUT PLCTONC_AXIS_REF
TYPE PLCTONC_AXIS_REF :
STRUCT
    ControlDWord : PLCTONC_AXIS_REF_CTRL;
    Override : UDINT;
    AxisModeRequest : UDINT;
    AxisModeDWord : UDINT;
    AxisModeLReal : LREAL;
    PositionCorrection : LREAL;
    ExtSetPos : LREAL;
    ExtSetVelo : LREAL;
    ExtSetAcc : LREAL;
    ExtSetDirection : DINT;
    ExtControllerOutput : LREAL;
    GearRatio1 : LREAL;
    GearRatio2 : LREAL;
    GearRatio3 : LREAL;
    GearRatio4 : LREAL;
    MapState : BOOL;
    PlcCycleControl : BYTE;
    PlcCycleCount : BYTE;
    ExtTorque : LREAL;
END_STRUCT
END_TYPE
//--


//== DUT NCTOPLC_AXIS_REF_STATE
TYPE NCTOPLC_AXIS_REF_STATE :
STRUCT
    Operational : BOOL;
    Homed : BOOL;
    NotMoving : BOOL;
    InPositionArea : BOOL;
    InTargetPosition : BOOL;
    Protected : BOOL;
    ErrorPropagationDelayed : BOOL;
    HasBeenStopped : BOOL;
    HasJob : BOOL;
    PositiveDirection : BOOL;
    NegativeDirection : BOOL;
    HomingBusy : BOOL;
    ConstantVelocity : BOOL;
    Compensating : BOOL;
    ExtSetPointGenEnabled : BOOL;
    PhasingActive : BOOL;
    ExternalLatchValid : BOOL;
    NewTargetPos : BOOL;
    IsDriveLimitActive : BOOL;
    ContinuousMotion : BOOL;
    ControlLoopClosed : BOOL;
    CamTableQueued : BOOL;
    CamDataQueued : BOOL;
    CamScalingPending : BOOL;
    CmdBuffered : BOOL;
    PTPmode : BOOL;
    SoftLimitMinExceeded : BOOL;
    SoftLimitMaxExceeded : BOOL;
    DriveDeviceError : BOOL;
    MotionCommandsLocked : BOOL;
    IoDataInvalid : BOOL;
    Error : BOOL;
END_STRUCT
END_TYPE
//--




//== DUT NCTOPLC_AXIS_REF_STATE2_FLAGS
TYPE NCTOPLC_AXIS_REF_STATE2_FLAGS :
STRUCT
    AvoidingCollision : BOOL;
END_STRUCT
END_TYPE
//--


//== DUT NCTOPLC_AXIS_REF_STATE2
TYPE NCTOPLC_AXIS_REF_STATE2 :
STRUCT
    Value : DWORD;
    Flags : NCTOPLC_AXIS_REF_STATE2_FLAGS;
END_STRUCT
END_TYPE
//--


//== DUT NCTOPLC_AXIS_REF_STATE3_FLAGS
TYPE NCTOPLC_AXIS_REF_STATE3_FLAGS :
STRUCT
    TouchProbe1InputState : BOOL;
    TouchProbe2InputState : BOOL;
END_STRUCT
END_TYPE
//--


//== DUT NCTOPLC_AXIS_REF_STATE3
TYPE NCTOPLC_AXIS_REF_STATE3 :
STRUCT
    Value : DWORD;
    Flags : NCTOPLC_AXIS_REF_STATE3_FLAGS;
END_STRUCT
END_TYPE
//--


//== DUT NCTOPLC_AXIS_REF_CAMCOUPLINGSTATE
TYPE NCTOPLC_AXIS_REF_CAMCOUPLINGSTATE :
STRUCT
    CamActivationPending : BOOL;
    CamDeactivationPending : BOOL;
    CamActive : BOOL;
    CamDataQueued : BOOL;
    CamScalingPending : BOOL;
END_STRUCT
END_TYPE
//--


//== DUT NCTOPLC_AXIS_REF
TYPE NCTOPLC_AXIS_REF :
STRUCT
    StateDWord : NCTOPLC_AXIS_REF_STATE;
    ErrorCode : UDINT;
    AxisState : UDINT;
    AxisModeConfirmation : UDINT;
    HomingState : UDINT;
    CoupleState : UDINT;
    SvbEntries : UDINT;
    SafEntries : UDINT;
    AxisId : UDINT;
    OpModeDWord : DWORD;
    ActPos : LREAL;
    ModuloActPos : LREAL;
    ActiveControlLoopIndex : UINT;
    ControlLoopIndex : UINT;
    ModuloActTurns : DINT;
    ActVelo : LREAL;
    PosDiff : LREAL;
    SetPos : LREAL;
    SetVelo : LREAL;
    SetAcc : LREAL;
    TargetPos : LREAL;
    ModuloSetPos : LREAL;
    ModuloSetTurns : DINT;
    CmdNo : UINT;
    CmdState : UINT;
    SetJerk : LREAL;
    SetTorque : LREAL;
    ActTorque : LREAL;
    StateDWord2 : NCTOPLC_AXIS_REF_STATE2;
    StateDWord3 : NCTOPLC_AXIS_REF_STATE3;
    TouchProbeState : DWORD;
    TouchProbeCounter : DWORD;
    CamCouplingState : NCTOPLC_AXIS_REF_CAMCOUPLINGSTATE;
    CamCouplingTableID : ARRAY[0..7] OF UINT;
    ActTorqueDerivative : LREAL;
    SetTorqueDerivative : LREAL;
    AbsPhasingPos : LREAL;
    TorqueOffset : LREAL;
    ActPosWithoutPosCorrection : LREAL;
    ActAcc : LREAL;
    DcTimeStamp : UDINT;
    UserData : LREAL;
END_STRUCT
END_TYPE
//--


//== DUT ST_AxisStatus
TYPE ST_AxisStatus :
STRUCT
    UpdateTaskIndex : BYTE;
    UpdateCycleTime : LREAL;
    CycleCounter : UDINT;
    NcCycleCounter : UDINT;
    MotionState : MC_AxisStates;
    Error : BOOL;
    ErrorId : UDINT;
    ErrorStop : BOOL;
    Disabled : BOOL;
    Stopping : BOOL;
    StandStill : BOOL;
    DiscreteMotion : BOOL;
    ContinuousMotion : BOOL;
    SynchronizedMotion : BOOL;
    Homing : BOOL;
    ConstantVelocity : BOOL;
    Accelerating : BOOL;
    Decelerating : BOOL;
    Operational : BOOL;
    ControlLoopClosed : BOOL;
    HasJob : BOOL;
    HasBeenStopped : BOOL;
    NewTargetPosition : BOOL;
    InPositionArea : BOOL;
    InTargetPosition : BOOL;
    ProtectedMode : BOOL;
    Homed : BOOL;
    HomingBusy : BOOL;
    MotionCommandsLocked : BOOL;
    SoftLimitMinExceeded : BOOL;
    SoftLimitMaxExceeded : BOOL;
    Moving : BOOL;
    PositiveDirection : BOOL;
    NegativeDirection : BOOL;
    NotMoving : BOOL;
    Compensating : BOOL;
    ExtSetPointGenEnabled : BOOL;
    PhasingActive : BOOL;
    ExternalLatchValid : BOOL;
    CamDataQueued : BOOL;
    CamTableQueued : BOOL;
    CamScalingPending : BOOL;
    CmdBuffered : BOOL;
    PTPmode : BOOL;
    DriveDeviceError : BOOL;
    IoDataInvalid : BOOL;
    ErrorPropagationDelayed : BOOL;
    DriveLimitActive : BOOL;
    Coupled : BOOL;
    OpMode : ST_AxisOpModes;
    NcApplicationRequest : BOOL;
END_STRUCT
END_TYPE
//--


//== DUT ST_AxisParameterSet
TYPE ST_AxisParameterSet :
STRUCT
    AxisId : DWORD;
    nAxisType : E_NcAxisType;
    sAxisName : STRING(31);
    fAxisCycleTime : LREAL;
    bEnablePositionAreaControl : WORD;
    fPositionAreaControlRange : LREAL;
    bEnableMotionControl : WORD;
    fMotionControlTime : LREAL;
    bEnableLoop : WORD;
    fLoopDistance : LREAL;
    bEnableTargetPosControl : WORD;
    fTargetPosControlRange : LREAL;
    fTargetPosControlTime : LREAL;
    fVeloMaximum : LREAL;
    fRefVeloSearch : LREAL;
    fRefVeloSync : LREAL;
    fVeloSlowManual : LREAL;
    fVeloFastManual : LREAL;
    fMotionControlRange : LREAL;
    bEnablePEHTimeControl : WORD;
    fPEHControlTime : LREAL;
    bEnableBacklashCompensation : WORD;
    fBacklash : LREAL;
    sAmsNetId : T_AmsNetId;
    nPort : WORD;
    nChnNo : WORD;
    fAcceleration : LREAL;
    fDeceleration : LREAL;
    fJerk : LREAL;
    nEncId : DWORD;
    nEncType : E_NcEncoderType;
    sEncName : STRING(31);
    fEncOffset : LREAL;
    bEncIsInverse : WORD;
    fEncModuloFactor : LREAL;
    nEncMode : DWORD;
    bEncEnableSoftEndMinControl : WORD;
    bEncEnableSoftEndMaxControl : WORD;
    fEncSoftEndMin : LREAL;
    fEncSoftEndMax : LREAL;
    nEncMaxIncrement : DWORD;
    nEncRefSoftSyncMask : DWORD;
    bEncEnablePosCorrection : WORD;
    nEncReferenceSystem : DWORD;
    fEncPosCorrectionFilterTime : LREAL;
    bEncRefSearchInverse : UINT;
    bEncRefSyncInverse : UINT;
    nEncRefMode : UDINT;
    fEncRefPosition : LREAL;
    nCtrlId : DWORD;
    nCtrlType : DWORD;
    sCtrlName : STRING(31);
    bCtrlEnablePosDiffControl : WORD;
    bCtrlEnableVeloDiffControl : WORD;
    fCtrlPosDiffMax : LREAL;
    fCtrlPosDiffMaxTime : LREAL;
    fCtrlPosKp : LREAL;
    fCtrlPosTn : LREAL;
    fCtrlPosTv : LREAL;
    fCtrlPosTd : LREAL;
    fCtrlPosExtKp : LREAL;
    fCtrlPosExtVelo : LREAL;
    fCtrlAccKa : LREAL;
    nDriveId : DWORD;
    nDriveType : E_NcDriveType;
    sDriveName : STRING(31);
    bDriveIsInverse : WORD;
    nDriveControlDWord : DWORD;
    fDriveVeloReferenz : LREAL;
    fDriveOutputReferenz : LREAL;
    fDriveOutputScalingAcc : LREAL;
    fDriveOutputScalingTorque : LREAL;
    fDriveInputScalingTorque : LREAL;
    fDriveInputFiltertimeTorque : LREAL;
    fDriveInputFiltertimeTorqueDerivative : LREAL;
    fAccelerationMax : LREAL;
    fDecelerationMax : LREAL;
END_STRUCT
END_TYPE
//--


//== DUT ST_DriveAddress
TYPE ST_DriveAddress :
STRUCT
    NetID : T_AmsNetId;
    NetIdBytes : T_AmsNetIdArr;
    SlaveAddress : T_AmsPort;
    Channel : BYTE;
    NcDriveId : DWORD;
    NcDriveIndex : DWORD;
    NcDriveType : E_NcDriveType;
    NcEncoderId : DWORD;
    NcEncoderIndex : DWORD;
    NcEncoderType : E_NcEncoderType;
    NcAxisId : DWORD;
    NcAxisType : E_NcAxisType;
    TcDriveObjectId : DWORD;
    TcEncoderObjectId : DWORD;
    TcAxisObjectId : DWORD;
END_STRUCT
END_TYPE
//--


//== FB AXIS_REF
FUNCTION_BLOCK AXIS_REF
VAR_INPUT
    PlcToNc : PLCTONC_AXIS_REF;
END_VAR
VAR_OUTPUT
    NcToPlc : NCTOPLC_AXIS_REF;
    ADS : ST_AdsAddress;
    Status : ST_AxisStatus;
    DriveAddress : ST_DriveAddress;
END_VAR
VAR
    // the simplified NC model behind st_test
    _tOld : TIME; _bInit : BOOL; _dt : LREAL;
    _bPower : BOOL; _nOn : INT; _bOn : BOOL; _nError : UDINT; _fOvr : LREAL := 100.0;
    _nKind : INT;                    // 0 none, 1 position, 2 velocity, 3 stop, 4 slave, 5 external, 6 torque
    _nCmd : UDINT; _nDone : UDINT; _nLast : UDINT; _bLock : BOOL;
    _fTarget : LREAL; _fV : LREAL; _fA : LREAL; _fD : LREAL; _fEnd : LREAL; _bReached : BOOL; _bPass : BOOL;
    _nQ : UDINT; _nQKind : INT; _fQTarget : LREAL; _fQV : LREAL; _fQA : LREAL; _fQD : LREAL; _fQEnd : LREAL; _bQPass : BOOL;
    _fPos : LREAL; _fVel : LREAL; _fAcc : LREAL; _fGoal : LREAL; _fDist : LREAL; _fUp : LREAL; _fDn : LREAL; _fStep : LREAL;
    _fRatio : LREAL; _fMVel : LREAL; _nMaster : UDINT;
    _bHomed : BOOL := FALSE; _fOffset : LREAL; _nMode : DINT; _nModeWant : DINT; _nModeWait : INT;
    _fTorque : LREAL; _fTqGoal : LREAL; _fTqRamp : LREAL; _fLo : LREAL; _fHi : LREAL;
    _bExt : BOOL; _fMaxLag : LREAL := 5.0; _bLagMon : BOOL := TRUE; _nTurns : LREAL;
END_VAR
//--
ReadStatus();

//== ACTION AXIS_REF.ReadStatus

//--
_Tick();
Status.Error := _nError <> 0;
Status.ErrorId := _nError;
Status.ErrorStop := _nError <> 0;
Status.Disabled := NOT _bOn AND _nError = 0;
Status.Operational := _bOn;
Status.ControlLoopClosed := _bOn;
Status.HasJob := _nKind <> 0;
Status.Moving := ABS(_fVel) > 1.0E-6;
Status.NotMoving := NOT Status.Moving;
Status.PositiveDirection := _fVel > 1.0E-6;
Status.NegativeDirection := _fVel < -1.0E-6;
Status.Accelerating := _fAcc * _fVel > 1.0E-6;
Status.Decelerating := _fAcc * _fVel < -1.0E-6;
Status.ConstantVelocity := Status.Moving AND NOT Status.Accelerating AND NOT Status.Decelerating;
Status.Homed := _bHomed;
Status.Coupled := _nKind = 4;
Status.ExtSetPointGenEnabled := _bExt;
Status.InTargetPosition := Status.NotMoving AND ABS(_fTarget - _fPos) < 0.01;
Status.InPositionArea := Status.InTargetPosition;
Status.CmdBuffered := _nQ <> 0;
Status.StandStill := _bOn AND _nError = 0 AND _nKind = 0 AND Status.NotMoving AND NOT _bLock;
Status.Stopping := _nKind = 3 OR _bLock;
Status.DiscreteMotion := _nKind = 1;
Status.ContinuousMotion := _nKind = 2 OR _nKind = 6;
Status.SynchronizedMotion := _nKind = 4 OR _nKind = 5;
Status.CycleCounter := Status.CycleCounter + 1;
IF Status.ErrorStop THEN Status.MotionState := MC_AxisStates.MC_AXISSTATE_ERRORSTOP;
ELSIF Status.Disabled THEN Status.MotionState := MC_AxisStates.MC_AXISSTATE_DISABLED;
ELSIF Status.Stopping THEN Status.MotionState := MC_AxisStates.MC_AXISSTATE_STOPPING;
ELSIF Status.DiscreteMotion THEN Status.MotionState := MC_AxisStates.MC_AXISSTATE_DISCRETEMOTION;
ELSIF Status.ContinuousMotion THEN Status.MotionState := MC_AxisStates.MC_AXISSTATE_CONTINOUSMOTION;
ELSIF Status.SynchronizedMotion THEN Status.MotionState := MC_AxisStates.MC_AXISSTATE_SYNCHRONIZEDMOTION;
ELSE Status.MotionState := MC_AxisStates.MC_AXISSTATE_STANDSTILL; END_IF

//== METHOD AXIS_REF._Tick
METHOD _Tick : BOOL
VAR_INPUT
END_VAR
//--
IF NOT _bInit THEN _tOld := TIME(); _bInit := TRUE; END_IF
IF TIME() <> _tOld THEN
    _dt := TIME_TO_LREAL(TIME() - _tOld) / 1000.0;
    _tOld := TIME();
    // drive: enable takes 3 cycles, a mode change 3 cycles
    IF _bPower AND _nError = 0 THEN _nOn := MIN(_nOn + 1, 3); ELSE _nOn := 0; END_IF
    _bOn := _nOn >= 3;
    IF _nMode <> _nModeWant THEN
        _nModeWait := _nModeWait + 1;
        IF _nModeWait >= 3 THEN _nMode := _nModeWant; _nModeWait := 0; END_IF
    END_IF
    IF NOT _bOn THEN
        IF _nKind <> 0 AND _nKind <> 4 THEN _nKind := 0; _nCmd := 0; END_IF
        _nQ := 0; _bExt := FALSE; _fVel := 0.0; _fAcc := 0.0; _fTorque := 0.0;
    ELSE
        _fUp := _fA * _dt; _fDn := _fD * _dt; _fStep := _fVel; _fGoal := 0.0;
        CASE _nKind OF
            1:
                _fDist := _fTarget - _fPos;
                IF _fDn > 0.0 THEN
                    _fGoal := MIN(_fV * _fOvr / 100.0, _fDn * (SQRT(0.25 + 2.0 * ABS(_fDist) / (_fDn * _dt)) - 0.5), ABS(_fDist) / _dt);
                    IF _bPass THEN _fGoal := MIN(_fV * _fOvr / 100.0, SQRT(_fEnd * _fEnd + 2.0 * _fD * ABS(_fDist))); END_IF
                END_IF
                IF _fDist < 0.0 THEN _fGoal := -_fGoal; END_IF
            2: _fGoal := _fV * _fOvr / 100.0;
            4: _fVel := _fMVel * _fRatio;
        END_CASE
        IF _nKind = 6 THEN
            _fTorque := LIMIT(_fTorque - _fTqRamp * _dt, _fTqGoal, _fTorque + _fTqRamp * _dt);
            _fVel := LIMIT(_fLo, _fVel + (_fTorque * 20.0 - _fVel) * _dt, _fHi);
        ELSIF _nKind <> 4 AND _nKind <> 5 THEN
            _fTorque := 0.0;
            IF _fVel > 0.0 THEN _fVel := LIMIT(_fVel - _fDn, _fGoal, _fVel + _fUp);
            ELSIF _fVel < 0.0 THEN _fVel := LIMIT(_fVel - _fUp, _fGoal, _fVel + _fDn);
            ELSE _fVel := LIMIT(-_fUp, _fGoal, _fUp); END_IF
        END_IF
        IF _nKind <> 5 THEN _fPos := _fPos + _fVel * _dt; END_IF
        _fAcc := (_fVel - _fStep) / _dt;
        _bReached := FALSE;
        CASE _nKind OF
            1:
                IF _bPass AND _fDist * (_fTarget - _fPos) <= 0.0 THEN
                    _nDone := _nCmd; _nKind := 2; _bReached := TRUE;
                    IF _fDist >= 0.0 THEN _fV := _fEnd; ELSE _fV := -_fEnd; END_IF
                ELSIF NOT _bPass AND ABS(_fTarget - _fPos) < 1.0E-7 AND ABS(_fVel) <= _fDn * 1.01 THEN
                    _fPos := _fTarget; _fVel := 0.0; _nDone := _nCmd; _nKind := 0; _nCmd := 0;
                END_IF
            2: _bReached := ABS(_fVel - _fGoal) < 1.0E-6;
            3: IF ABS(_fVel) < 1.0E-9 THEN _nDone := _nCmd; _nKind := 0; _nCmd := 0; END_IF
            6: _bReached := ABS(_fTorque - _fTqGoal) < 1.0E-6;
        END_CASE
        IF _nQ <> 0 AND (_nKind = 0 OR _bReached AND _nKind = 2) THEN
            _nCmd := _nQ; _nKind := _nQKind; _fTarget := _fQTarget; _fV := _fQV; _fA := _fQA; _fD := _fQD; _fEnd := _fQEnd; _bPass := _bQPass; _nQ := 0;
        END_IF
    END_IF
END_IF
NcToPlc.SetPos := _fPos; NcToPlc.ActPos := _fPos; NcToPlc.SetVelo := _fVel; NcToPlc.ActVelo := _fVel; NcToPlc.SetAcc := _fAcc;
NcToPlc.TargetPos := _fTarget; NcToPlc.SetTorque := _fTorque; NcToPlc.ActTorque := _fTorque; NcToPlc.ErrorCode := _nError;
_nTurns := LINT_TO_LREAL(LREAL_TO_LINT(_fPos / 360.0 - 0.5));
NcToPlc.ModuloActPos := _fPos - 360.0 * _nTurns; NcToPlc.ModuloSetPos := NcToPlc.ModuloActPos;
NcToPlc.StateDWord.Operational := _bOn; NcToPlc.StateDWord.Homed := _bHomed; NcToPlc.StateDWord.Error := _nError <> 0; NcToPlc.StateDWord.NotMoving := ABS(_fVel) < 1.0E-6;
NcToPlc.StateDWord.HasJob := _nKind <> 0;
_Tick := TRUE;

//== METHOD AXIS_REF._Start
METHOD _Start : UDINT
VAR_INPUT
    nKind : INT; fTarget : LREAL; fV : LREAL; fA : LREAL; fD : LREAL; fEnd : LREAL; bPass : BOOL; bBuffer : BOOL;
END_VAR
//--
_Start := 0;
IF NOT _bOn OR _nError <> 0 OR _bLock OR _bExt OR (_nKind = 4 AND nKind <> 3) THEN RETURN; END_IF
IF fA <= 0.0 THEN fA := 1000.0; END_IF
IF fD <= 0.0 THEN fD := 1000.0; END_IF
_nLast := _nLast + 1;
IF bBuffer AND _nKind <> 0 THEN
    IF _nQ <> 0 THEN _nLast := _nLast - 1; RETURN; END_IF
    _nQ := _nLast; _nQKind := nKind; _fQTarget := fTarget; _fQV := fV; _fQA := fA; _fQD := fD; _fQEnd := fEnd; _bQPass := bPass;
ELSE
    _nQ := 0; _nCmd := _nLast; _nKind := nKind; _fTarget := fTarget; _fV := fV; _fA := fA; _fD := fD; _fEnd := fEnd; _bPass := bPass; _bReached := FALSE;
END_IF
_Start := _nLast;

//== FB MC_MoveAbsolute
FUNCTION_BLOCK MC_MoveAbsolute
VAR_INPUT
    Execute : BOOL;
    Position : LREAL;
    Velocity : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_MoveOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e AND NOT Busy THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    
    _n := 0;
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4241;
    ELSE _n := Axis._Start(1, Position, Velocity, Acceleration, Deceleration, 0.0, FALSE, BufferMode <> MC_BufferMode.MC_Aborting); END_IF
    IF _n = 0 AND NOT Error THEN Error := TRUE; ErrorID := 16#4225; END_IF
    Busy := NOT Error;
ELSIF NOT Execute AND NOT Busy THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
END_IF
IF Busy THEN
    Active := _n = Axis._nCmd;
    Done := _n = Axis._nDone;
    IF Done AND TRUE THEN Busy := FALSE; Active := FALSE;
    ELSIF NOT Active AND _n <> Axis._nQ THEN Busy := FALSE; Done := FALSE; CommandAborted := TRUE; END_IF
END_IF
_e := Execute;

//== FB MC_MoveRelative
FUNCTION_BLOCK MC_MoveRelative
VAR_INPUT
    Execute : BOOL;
    Distance : LREAL;
    Velocity : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_MoveOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e AND NOT Busy THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    
    _n := 0;
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4241;
    ELSE _n := Axis._Start(1, Axis._fPos + Distance, Velocity, Acceleration, Deceleration, 0.0, FALSE, BufferMode <> MC_BufferMode.MC_Aborting); END_IF
    IF _n = 0 AND NOT Error THEN Error := TRUE; ErrorID := 16#4225; END_IF
    Busy := NOT Error;
ELSIF NOT Execute AND NOT Busy THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
END_IF
IF Busy THEN
    Active := _n = Axis._nCmd;
    Done := _n = Axis._nDone;
    IF Done AND TRUE THEN Busy := FALSE; Active := FALSE;
    ELSIF NOT Active AND _n <> Axis._nQ THEN Busy := FALSE; Done := FALSE; CommandAborted := TRUE; END_IF
END_IF
_e := Execute;

//== FB MC_MoveAdditive
FUNCTION_BLOCK MC_MoveAdditive
VAR_INPUT
    Execute : BOOL;
    Distance : LREAL;
    Velocity : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_MoveOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e AND NOT Busy THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    IF Axis._nKind = 1 THEN _f := Axis._fTarget; ELSE _f := Axis._fPos; END_IF
    _n := 0;
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4241;
    ELSE _n := Axis._Start(1, _f + Distance, Velocity, Acceleration, Deceleration, 0.0, FALSE, BufferMode <> MC_BufferMode.MC_Aborting); END_IF
    IF _n = 0 AND NOT Error THEN Error := TRUE; ErrorID := 16#4225; END_IF
    Busy := NOT Error;
ELSIF NOT Execute AND NOT Busy THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
END_IF
IF Busy THEN
    Active := _n = Axis._nCmd;
    Done := _n = Axis._nDone;
    IF Done AND TRUE THEN Busy := FALSE; Active := FALSE;
    ELSIF NOT Active AND _n <> Axis._nQ THEN Busy := FALSE; Done := FALSE; CommandAborted := TRUE; END_IF
END_IF
_e := Execute;

//== FB MC_MoveModulo
FUNCTION_BLOCK MC_MoveModulo
VAR_INPUT
    Execute : BOOL;
    Position : LREAL;
    Velocity : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    Direction : MC_Direction;
    BufferMode : MC_BufferMode;
    Options : ST_MoveOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e AND NOT Busy THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    _f := Position - Axis.NcToPlc.ModuloActPos;
    IF Direction = MC_Direction.MC_Positive_Direction AND _f < -1.0E-6 THEN _f := _f + 360.0;
    ELSIF Direction = MC_Direction.MC_Negative_Direction AND _f > 1.0E-6 THEN _f := _f - 360.0;
    ELSIF Direction = MC_Direction.MC_Shortest_Way THEN IF _f > 180.0 THEN _f := _f - 360.0; ELSIF _f < -180.0 THEN _f := _f + 360.0; END_IF END_IF
    _n := 0;
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4241;
    ELSE _n := Axis._Start(1, Axis._fPos + _f, Velocity, Acceleration, Deceleration, 0.0, FALSE, BufferMode <> MC_BufferMode.MC_Aborting); END_IF
    IF _n = 0 AND NOT Error THEN Error := TRUE; ErrorID := 16#4225; END_IF
    Busy := NOT Error;
ELSIF NOT Execute AND NOT Busy THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
END_IF
IF Busy THEN
    Active := _n = Axis._nCmd;
    Done := _n = Axis._nDone;
    IF Done AND TRUE THEN Busy := FALSE; Active := FALSE;
    ELSIF NOT Active AND _n <> Axis._nQ THEN Busy := FALSE; Done := FALSE; CommandAborted := TRUE; END_IF
END_IF
_e := Execute;

//== FB MC_MoveVelocity
FUNCTION_BLOCK MC_MoveVelocity
VAR_INPUT
    Execute : BOOL;
    Velocity : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    Direction : MC_Direction := MC_Direction.MC_Positive_Direction;
    BufferMode : MC_BufferMode;
    Options : ST_MoveOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    InVelocity : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e AND NOT Busy THEN
    InVelocity := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    _f := Velocity; IF Direction = MC_Direction.MC_Negative_Direction OR (Direction = MC_Direction.MC_Current_Direction AND Axis._fVel < 0.0) THEN _f := -_f; END_IF
    _n := 0;
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4241;
    ELSE _n := Axis._Start(2, 0.0, _f, Acceleration, Deceleration, 0.0, FALSE, BufferMode <> MC_BufferMode.MC_Aborting); END_IF
    IF _n = 0 AND NOT Error THEN Error := TRUE; ErrorID := 16#4225; END_IF
    Busy := NOT Error;
ELSIF NOT Execute AND NOT Busy THEN
    InVelocity := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
END_IF
IF Busy THEN
    Active := _n = Axis._nCmd;
    InVelocity := _n = Axis._nCmd AND Axis._bReached;
    IF InVelocity AND FALSE THEN Busy := FALSE; Active := FALSE;
    ELSIF NOT Active AND _n <> Axis._nQ THEN Busy := FALSE; InVelocity := FALSE; CommandAborted := TRUE; END_IF
END_IF
_e := Execute;

//== FB MC_MoveContinuousAbsolute
FUNCTION_BLOCK MC_MoveContinuousAbsolute
VAR_INPUT
    Execute : BOOL;
    Position : LREAL;
    Velocity : LREAL;
    EndVelocity : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_MoveOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    InEndVelocity : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e AND NOT Busy THEN
    InEndVelocity := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    
    _n := 0;
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4241;
    ELSE _n := Axis._Start(1, Position, Velocity, Acceleration, Deceleration, EndVelocity, TRUE, BufferMode <> MC_BufferMode.MC_Aborting); END_IF
    IF _n = 0 AND NOT Error THEN Error := TRUE; ErrorID := 16#4225; END_IF
    Busy := NOT Error;
ELSIF NOT Execute AND NOT Busy THEN
    InEndVelocity := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
END_IF
IF Busy THEN
    Active := _n = Axis._nCmd;
    InEndVelocity := _n = Axis._nCmd AND Axis._bReached;
    IF InEndVelocity AND FALSE THEN Busy := FALSE; Active := FALSE;
    ELSIF NOT Active AND _n <> Axis._nQ THEN Busy := FALSE; InEndVelocity := FALSE; CommandAborted := TRUE; END_IF
END_IF
_e := Execute;

//== FB MC_MoveContinuousRelative
FUNCTION_BLOCK MC_MoveContinuousRelative
VAR_INPUT
    Execute : BOOL;
    Distance : LREAL;
    Velocity : LREAL;
    EndVelocity : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_MoveOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    InEndVelocity : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e AND NOT Busy THEN
    InEndVelocity := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    
    _n := 0;
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4241;
    ELSE _n := Axis._Start(1, Axis._fPos + Distance, Velocity, Acceleration, Deceleration, EndVelocity, TRUE, BufferMode <> MC_BufferMode.MC_Aborting); END_IF
    IF _n = 0 AND NOT Error THEN Error := TRUE; ErrorID := 16#4225; END_IF
    Busy := NOT Error;
ELSIF NOT Execute AND NOT Busy THEN
    InEndVelocity := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
END_IF
IF Busy THEN
    Active := _n = Axis._nCmd;
    InEndVelocity := _n = Axis._nCmd AND Axis._bReached;
    IF InEndVelocity AND FALSE THEN Busy := FALSE; Active := FALSE;
    ELSIF NOT Active AND _n <> Axis._nQ THEN Busy := FALSE; InEndVelocity := FALSE; CommandAborted := TRUE; END_IF
END_IF
_e := Execute;

//== FB MC_Halt
FUNCTION_BLOCK MC_Halt
VAR_INPUT
    Execute : BOOL;
    Deceleration : LREAL;
    Jerk : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_MoveOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e AND NOT Busy THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    IF Axis._nModeWant = 1 THEN Axis._nModeWant := 0; END_IF
    _n := 0;
    IF FALSE THEN Error := TRUE; ErrorID := 16#4241;
    ELSE _n := Axis._Start(3, Axis._fPos, 0.0, 0.0, Deceleration, 0.0, FALSE, BufferMode <> MC_BufferMode.MC_Aborting); END_IF
    IF _n = 0 AND NOT Error THEN Error := TRUE; ErrorID := 16#4225; END_IF
    Busy := NOT Error;
ELSIF NOT Execute AND NOT Busy THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
END_IF
IF Busy THEN
    Active := _n = Axis._nCmd;
    Done := _n = Axis._nDone;
    IF Done AND TRUE THEN Busy := FALSE; Active := FALSE;
    ELSIF NOT Active AND _n <> Axis._nQ THEN Busy := FALSE; Done := FALSE; CommandAborted := TRUE; END_IF
END_IF
_e := Execute;

//== FB MC_Stop
FUNCTION_BLOCK MC_Stop
VAR_INPUT
    Execute : BOOL;
    Deceleration : LREAL;
    Jerk : LREAL;
    Options : ST_MoveOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN
    Error := FALSE; ErrorID := 0; Done := FALSE; CommandAborted := FALSE;
    IF Axis._nModeWant = 1 THEN Axis._nModeWant := 0; END_IF
    _n := Axis._Start(3, Axis._fPos, 0.0, 0.0, Deceleration, 0.0, FALSE, FALSE);
    IF _n = 0 THEN Error := TRUE; ErrorID := 16#4225; ELSE Busy := TRUE; Active := TRUE; Axis._bLock := TRUE; END_IF
END_IF
IF Busy THEN
    Done := Done OR _n = Axis._nDone;
    IF NOT Execute AND Done THEN Busy := FALSE; Active := FALSE; Axis._bLock := FALSE; END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_Power
FUNCTION_BLOCK MC_Power
VAR_INPUT
    Enable : BOOL;
    Enable_Positive : BOOL;
    Enable_Negative : BOOL;
    Override : LREAL := 100.0;
    BufferMode : MC_BufferMode;
    Options : ST_PowerOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Status : BOOL;
    Busy : BOOL;
    Active : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._bPower := Enable; Axis._fOvr := LIMIT(0.0, Override, 100.0);
Axis._Tick();
Status := Axis._bOn AND Enable; Busy := Enable; Active := Status; Error := Axis._nError <> 0; ErrorID := Axis._nError;

//== FB MC_Reset
FUNCTION_BLOCK MC_Reset
VAR_INPUT
    Execute : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Axis._nError := 0; Axis._bLock := FALSE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_SetPosition
FUNCTION_BLOCK MC_SetPosition
VAR_INPUT
    Execute : BOOL;
    Position : LREAL;
    Mode : BOOL;
    Options : ST_SetPositionOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        IF Mode THEN Axis._fPos := Axis._fPos + Position; ELSE Axis._fPos := Position; END_IF Axis._fTarget := Axis._fPos;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_Home
FUNCTION_BLOCK MC_Home
VAR_INPUT
    Execute : BOOL;
    Position : LREAL := 0.0;
    HomingMode : MC_HomingMode;
    BufferMode : MC_BufferMode;
    Options : ST_HomingOptions;
    bCalibrationCam : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        CASE HomingMode OF
            MC_HomingMode.MC_Direct: Axis._fPos := Position; Axis._fTarget := Position; Axis._bHomed := TRUE;
            MC_HomingMode.MC_ForceCalibration: Axis._bHomed := TRUE;
            MC_HomingMode.MC_ResetCalibration: Axis._bHomed := FALSE;
        ELSE Error := TRUE; ErrorID := 16#EEEE; END_CASE
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_WriteDriveOperationMode
FUNCTION_BLOCK MC_WriteDriveOperationMode
VAR_INPUT
    Execute : BOOL;
    DriveOperationMode : E_DriveOperationMode;
    Options : ST_DriveOperationModeOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Axis._nModeWant := DriveOperationMode; Axis._nMode := Axis._nModeWant;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_ReadDriveOperationMode
FUNCTION_BLOCK MC_ReadDriveOperationMode
VAR_INPUT
    Execute : BOOL;
    Options : ST_DriveOperationModeOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    DriveOperationMode : E_DriveOperationMode;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        DriveOperationMode := Axis._nMode;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_MoveSuperImposed
FUNCTION_BLOCK MC_MoveSuperImposed
VAR_INPUT
    Execute : BOOL;
    Mode : E_SuperpositionMode;
    Distance : LREAL;
    VelocityDiff : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    VelocityProcess : LREAL;
    Length : LREAL;
    Options : ST_SuperpositionOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    Warning : BOOL;
    WarningID : UDINT;
    ActualVelocityDiff : LREAL;
    ActualDistance : LREAL;
    ActualLength : LREAL;
    ActualAcceleration : LREAL;
    ActualDeceleration : LREAL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Error := TRUE; ErrorID := 16#EEEE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_AbortSuperposition
FUNCTION_BLOCK MC_AbortSuperposition
VAR_INPUT
    Execute : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Error := TRUE; ErrorID := 16#EEEE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_WriteParameter
FUNCTION_BLOCK MC_WriteParameter
VAR_INPUT
    Execute : BOOL;
    ParameterNumber : MC_AxisParameter;
    Value : LREAL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        IF ParameterNumber = MC_AxisParameter.AxisMaxPosLagValue THEN Axis._fMaxLag := Value; ELSE Error := TRUE; ErrorID := 16#EEEE; END_IF
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_WriteBoolParameter
FUNCTION_BLOCK MC_WriteBoolParameter
VAR_INPUT
    Execute : BOOL;
    ParameterNumber : MC_AxisParameter;
    Value : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        IF ParameterNumber = MC_AxisParameter.AxisEnPositionLagMonitoring THEN Axis._bLagMon := Value; ELSE Error := TRUE; ErrorID := 16#EEEE; END_IF
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_WriteParameterPersistent
FUNCTION_BLOCK MC_WriteParameterPersistent
VAR_INPUT
    Execute : BOOL;
    ParameterNumber : MC_AxisParameter;
    Value : LREAL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Error := TRUE; ErrorID := 16#EEEE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_WriteBoolParameterPersistent
FUNCTION_BLOCK MC_WriteBoolParameterPersistent
VAR_INPUT
    Execute : BOOL;
    ParameterNumber : MC_AxisParameter;
    Value : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Error := TRUE; ErrorID := 16#EEEE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_ReadParameterSet
FUNCTION_BLOCK MC_ReadParameterSet
VAR_INPUT
    Execute : BOOL;
END_VAR
VAR_IN_OUT
    Parameter : ST_AxisParameterSet;
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Parameter.fVeloMaximum := 2000.0; Parameter.fCtrlPosKp := 1.0; Parameter.fCtrlPosDiffMax := Axis._fMaxLag; Parameter.fAcceleration := 1000.0; Parameter.fDeceleration := 1000.0;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_ReadAxisComponents
FUNCTION_BLOCK MC_ReadAxisComponents
VAR_INPUT
    Execute : BOOL;
END_VAR
VAR_IN_OUT
    AxisComponents : ST_AxisComponents;
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Error := TRUE; ErrorID := 16#EEEE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_ReadDriveAddress
FUNCTION_BLOCK MC_ReadDriveAddress
VAR_INPUT
    Execute : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : DWORD;
    DriveAddress : ST_DriveAddress;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Error := TRUE; ErrorID := 16#EEEE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_TouchProbe
FUNCTION_BLOCK MC_TouchProbe
VAR_INPUT
    Execute : BOOL;
    WindowOnly : BOOL;
    FirstPosition : LREAL;
    LastPosition : LREAL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
    TriggerInput : TRIGGER_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorId : UDINT;
    RecordedPosition : LREAL;
    RecordedData : MC_TouchProbeRecordedData;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Error := TRUE; ErrorID := 16#EEEE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_AbortTrigger
FUNCTION_BLOCK MC_AbortTrigger
VAR_INPUT
    Execute : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
    TriggerInput : TRIGGER_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Error := TRUE; ErrorID := 16#EEEE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_SelectControlLoop
FUNCTION_BLOCK MC_SelectControlLoop
VAR_INPUT
    Execute : BOOL;
    EncoderIndex : UINT;
    SelectType : E_SelectControlLoopType;
    SyncValue : LREAL;
    ExtSetPointGen : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Error := TRUE; ErrorID := 16#EEEE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_ExtSetPointGenEnable
FUNCTION_BLOCK MC_ExtSetPointGenEnable
VAR_INPUT
    Execute : BOOL;
    Position : LREAL;
    PositionType : E_PositionType;
    Options : ST_ExtSetPointEnableOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    Enabled : BOOL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        IF Axis._bOn AND Axis._nKind = 0 THEN Axis._bExt := TRUE; Axis._nKind := 5; Enabled := TRUE; ELSE Error := TRUE; ErrorID := 16#4225; END_IF
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_ExtSetPointGenDisable
FUNCTION_BLOCK MC_ExtSetPointGenDisable
VAR_INPUT
    Execute : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    Enabled : BOOL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Axis._bExt := FALSE; Axis._fVel := 0.0; IF Axis._nKind = 5 THEN Axis._nKind := 0; END_IF Enabled := FALSE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FUNCTION MC_ExtSetPointGenFeed
FUNCTION MC_ExtSetPointGenFeed : BOOL
VAR_INPUT
    Position : LREAL;
    Velocity : LREAL;
    Acceleration : LREAL;
    Direction : DINT;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
//--
IF Axis._bExt THEN Axis._fPos := Position; Axis._fVel := Velocity; Axis._fAcc := Acceleration; Axis._fTarget := Position; END_IF
MC_ExtSetPointGenFeed := FALSE;

//== FUNCTION MC_ExtSetPointGenFeedWithTorque
FUNCTION MC_ExtSetPointGenFeedWithTorque : BOOL
VAR_INPUT
    Position : LREAL;
    Velocity : LREAL;
    Acceleration : LREAL;
    TorqueOffset : LREAL;
    Direction : DINT;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
//--
IF Axis._bExt THEN Axis._fPos := Position; Axis._fVel := Velocity; Axis._fAcc := Acceleration; Axis._fTarget := Position; END_IF
MC_ExtSetPointGenFeedWithTorque := FALSE;

//== FB MC_ReadActualPosition
FUNCTION_BLOCK MC_ReadActualPosition
VAR_INPUT
    Enable : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Valid : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    Position : LREAL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
Busy := Enable; Valid := Enable; Error := FALSE; ErrorID := 0;
IF Enable THEN Position := Axis._fPos; END_IF

//== FB MC_ReadActualVelocity
FUNCTION_BLOCK MC_ReadActualVelocity
VAR_INPUT
    Enable : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Valid : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    ActualVelocity : LREAL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
Busy := Enable; Valid := Enable; Error := FALSE; ErrorID := 0;
IF Enable THEN ActualVelocity := Axis._fVel; END_IF

//== FB MC_ReadAxisError
FUNCTION_BLOCK MC_ReadAxisError
VAR_INPUT
    Enable : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Valid : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    AxisErrorID : DWORD;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
Busy := Enable; Valid := Enable; Error := FALSE; ErrorID := 0;
IF Enable THEN AxisErrorID := UDINT_TO_DWORD(Axis._nError); END_IF

//== FB MC_ReadParameter
FUNCTION_BLOCK MC_ReadParameter
VAR_INPUT
    Enable : BOOL;
    ParameterNumber : MC_AxisParameter;
    ReadMode : E_ReadMode;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Valid : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : DWORD;
    Value : LREAL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
Busy := Enable; Valid := Enable; Error := FALSE; ErrorID := 0;
IF Enable THEN IF ParameterNumber = MC_AxisParameter.AxisMaxPosLagValue THEN Value := Axis._fMaxLag; ELSIF ParameterNumber = MC_AxisParameter.AxisMaxVelocity THEN Value := 2000.0; ELSE Valid := FALSE; Error := TRUE; ErrorID := 16#EEEE; END_IF END_IF

//== FB MC_ReadBoolParameter
FUNCTION_BLOCK MC_ReadBoolParameter
VAR_INPUT
    Enable : BOOL;
    ParameterNumber : MC_AxisParameter;
    ReadMode : E_ReadMode;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Valid : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    Value : BOOL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
Busy := Enable; Valid := Enable; Error := FALSE; ErrorID := 0;
IF Enable THEN IF ParameterNumber = MC_AxisParameter.AxisEnPositionLagMonitoring THEN Value := Axis._bLagMon; ELSE Valid := FALSE; Error := TRUE; ErrorID := 16#EEEE; END_IF END_IF

//== FB MC_ReadStatus
FUNCTION_BLOCK MC_ReadStatus
VAR_INPUT
    Enable : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Valid : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    ErrorStop : BOOL;
    Disabled : BOOL;
    Stopping : BOOL;
    StandStill : BOOL;
    DiscreteMotion : BOOL;
    ContinuousMotion : BOOL;
    SynchronizedMotion : BOOL;
    Homing : BOOL;
    ConstantVelocity : BOOL;
    Accelerating : BOOL;
    Decelerating : BOOL;
    Status : ST_AxisStatus;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
Busy := Enable; Valid := Enable; Error := FALSE; ErrorID := 0;
IF Enable THEN Axis.ReadStatus(); Status := Axis.Status; ErrorStop := Axis.Status.ErrorStop; Disabled := Axis.Status.Disabled; Stopping := Axis.Status.Stopping; StandStill := Axis.Status.StandStill; DiscreteMotion := Axis.Status.DiscreteMotion; ContinuousMotion := Axis.Status.ContinuousMotion; SynchronizedMotion := Axis.Status.SynchronizedMotion; Homing := Axis.Status.Homing; ConstantVelocity := Axis.Status.ConstantVelocity; Accelerating := Axis.Status.Accelerating; Decelerating := Axis.Status.Decelerating; END_IF

//== FB MC_SetOverride
FUNCTION_BLOCK MC_SetOverride
VAR_INPUT
    Enable : BOOL;
    VelFactor : LREAL := 1.0;
    AccFactor : LREAL := 1.0;
    JerkFactor : LREAL := 1.0;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Enabled : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
IF Enable THEN Axis._fOvr := LIMIT(0.0, VelFactor, 1.0) * 100.0; END_IF
Enabled := Enable; Busy := Enable;

//== FB MC_CalcDynamicsByRampTime
FUNCTION_BLOCK MC_CalcDynamicsByRampTime
VAR_INPUT
    Velocity : LREAL;
    RampTime : LREAL;
    Stiffness : LREAL;
END_VAR
VAR_OUTPUT
    Error : BOOL;
    ErrorID : UDINT;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Error := RampTime <= 0.0;
IF NOT Error THEN Acceleration := ABS(Velocity) / RampTime * (1.0 + LIMIT(0.0, 1.0 - Stiffness, 1.0)); Deceleration := Acceleration; Jerk := 4.0 * Acceleration / RampTime; END_IF

//== FB MC_Jog
FUNCTION_BLOCK MC_Jog
VAR_INPUT
    JogForward : BOOL;
    JogBackwards : BOOL;
    Mode : E_JogMode;
    Position : LREAL;
    Velocity : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
_w := JogForward XOR JogBackwards;
IF _w AND NOT _e THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    CASE Mode OF
        E_JogMode.MC_JOGMODE_STANDARD_SLOW: _f := 10.0;
        E_JogMode.MC_JOGMODE_STANDARD_FAST: _f := 50.0;
    ELSE _f := Velocity; END_CASE
    IF Mode = E_JogMode.MC_JOGMODE_INCHING THEN
        IF JogForward THEN _n := Axis._Start(1, Axis._fPos + Position, _f, Acceleration, Deceleration, 0.0, FALSE, FALSE);
        ELSE _n := Axis._Start(1, Axis._fPos - Position, _f, Acceleration, Deceleration, 0.0, FALSE, FALSE); END_IF
    ELSE
        IF JogBackwards THEN _f := -_f; END_IF
        _n := Axis._Start(2, 0.0, _f, Acceleration, Deceleration, 0.0, FALSE, FALSE);
    END_IF
    Error := _n = 0; IF Error THEN ErrorID := 16#4225; END_IF
    Busy := NOT Error; Active := Busy;
ELSIF NOT _w AND _e AND Busy AND Mode <> E_JogMode.MC_JOGMODE_INCHING AND Axis._nCmd = _n THEN
    _n := Axis._Start(3, Axis._fPos, 0.0, 0.0, Deceleration, 0.0, FALSE, FALSE);
ELSIF NOT _w AND NOT Busy THEN Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0; END_IF
IF Busy THEN
    IF Axis._nDone = _n THEN Busy := FALSE; Active := FALSE; Done := TRUE;
    ELSIF Axis._nCmd <> _n THEN Busy := FALSE; Active := FALSE; CommandAborted := TRUE; END_IF
END_IF
_e := _w;

//== FB MC_TorqueControl
FUNCTION_BLOCK MC_TorqueControl
VAR_INPUT
    Execute : BOOL;
    ContinuousUpdate : BOOL;
    Relative : BOOL;
    Torque : LREAL;
    TorqueRamp : LREAL;
    VelocityLimitHigh : LREAL;
    VelocityLimitLow : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_TorqueControlOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    InTorque : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e THEN
    CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    _n := Axis._Start(6, 0.0, 0.0, 0.0, 0.0, 0.0, FALSE, FALSE);
    Error := _n = 0; IF Error THEN ErrorID := 16#4225; END_IF
    Busy := NOT Error;
    IF Busy THEN Axis._nModeWant := 1; Axis._nMode := 1; Axis._fTqGoal := Torque; Axis._fTqRamp := TorqueRamp; Axis._fHi := VelocityLimitHigh; Axis._fLo := VelocityLimitLow; END_IF
ELSIF Busy AND ContinuousUpdate THEN
    Axis._fTqGoal := Torque; Axis._fTqRamp := TorqueRamp; Axis._fHi := VelocityLimitHigh; Axis._fLo := VelocityLimitLow;
ELSIF NOT Execute AND NOT Busy THEN CommandAborted := FALSE; Error := FALSE; ErrorID := 0; END_IF
Active := Busy AND Axis._nCmd = _n;
IF Busy AND NOT Active THEN Busy := FALSE; CommandAborted := TRUE; END_IF
InTorque := Active AND Axis._bReached;
_e := Execute;

//== FB MC_GearIn
FUNCTION_BLOCK MC_GearIn
VAR_INPUT
    Execute : BOOL;
    RatioNumerator : LREAL;
    RatioDenominator : UINT;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_GearInOptions;
END_VAR
VAR_IN_OUT
    Master : AXIS_REF;
    Slave : AXIS_REF;
END_VAR
VAR_OUTPUT
    InGear : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Master._Tick();
Slave._Tick();
IF Execute AND NOT _e THEN CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
IF NOT Slave._bOn THEN Error := TRUE; ErrorID := 16#4225; ELSE Slave._nLast := Slave._nLast + 1; _n := Slave._nLast; Slave._nCmd := _n; Slave._nKind := 4; Slave._fRatio := RatioNumerator / UINT_TO_LREAL(MAX(RatioDenominator, 1)); Busy := TRUE; END_IF
ELSIF NOT Execute THEN Error := FALSE; ErrorID := 0; CommandAborted := FALSE; END_IF
IF Busy THEN
    IF Slave._nCmd <> _n OR Slave._nKind <> 4 THEN Busy := FALSE; CommandAborted := TRUE; ELSE Slave._fMVel := Master._fVel;  END_IF
END_IF
Active := Busy; InGear := Busy;
_e := Execute;

//== FB MC_GearInDyn
FUNCTION_BLOCK MC_GearInDyn
VAR_INPUT
    Enable : BOOL;
    GearRatio : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_GearInDynOptions;
END_VAR
VAR_IN_OUT
    Master : AXIS_REF;
    Slave : AXIS_REF;
END_VAR
VAR_OUTPUT
    InGear : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Master._Tick();
Slave._Tick();
IF Enable AND NOT _e THEN CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
IF NOT Slave._bOn THEN Error := TRUE; ErrorID := 16#4225; ELSE Slave._nLast := Slave._nLast + 1; _n := Slave._nLast; Slave._nCmd := _n; Slave._nKind := 4; Slave._fRatio := GearRatio; Busy := TRUE; END_IF
ELSIF NOT Enable THEN Error := FALSE; ErrorID := 0; CommandAborted := FALSE; END_IF
IF Busy THEN
    IF Slave._nCmd <> _n OR Slave._nKind <> 4 THEN Busy := FALSE; CommandAborted := TRUE; ELSE Slave._fMVel := Master._fVel; IF Enable THEN Slave._fRatio := GearRatio; END_IF END_IF
END_IF
Active := Busy; InGear := Busy;
_e := Enable;

//== FB MC_GearOut
FUNCTION_BLOCK MC_GearOut
VAR_INPUT
    Execute : BOOL;
    Options : ST_GearOutOptions;
END_VAR
VAR_IN_OUT
    Slave : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Slave._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        IF Slave._nKind = 4 THEN Slave._nKind := 2; Slave._nCmd := 0; Slave._fV := Slave._fVel; Slave._fA := 1000.0; Slave._fD := 1000.0; ELSE Error := TRUE; ErrorID := 16#4225; END_IF
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_PhasingAbsolute
FUNCTION_BLOCK MC_PhasingAbsolute
VAR_INPUT
    Execute : BOOL;
    ContinuousUpdate : BOOL;
    PhaseShift : LREAL;
    Velocity : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_PhasingOptions;
END_VAR
VAR_IN_OUT
    Master : AXIS_REF;
    Slave : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    AbsolutePhaseShift : LREAL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Slave._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Error := TRUE; ErrorID := 16#EEEE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_PhasingRelative
FUNCTION_BLOCK MC_PhasingRelative
VAR_INPUT
    Execute : BOOL;
    ContinuousUpdate : BOOL;
    PhaseShift : LREAL;
    Velocity : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_PhasingOptions;
END_VAR
VAR_IN_OUT
    Master : AXIS_REF;
    Slave : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    CoveredPhaseShift : LREAL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Slave._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Error := TRUE; ErrorID := 16#EEEE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_HaltPhasing
FUNCTION_BLOCK MC_HaltPhasing
VAR_INPUT
    Execute : BOOL;
    Deceleration : LREAL;
    Jerk : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_PhasingOptions;
END_VAR
VAR_IN_OUT
    Master : AXIS_REF;
    Slave : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Slave._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; Done := TRUE;
        Error := TRUE; ErrorID := 16#EEEE;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== DUT MC_AxisParameter
TYPE MC_AxisParameter :
(
    CommandedPosition,
    SWLimitPos,
    SWLimitNeg,
    EnableLimitPos,
    EnableLimitNeg,
    EnablePosLagMonitoring,
    MaxPositionLag,
    MaxVelocitySystem,
    MaxVelocityAppl,
    ActualVelocity,
    CommandedVelocity,
    MaxAccelerationSystem,
    MaxAccelerationAppl,
    MaxDecelerationSystem,
    MaxDecelerationAppl,
    MaxJerkSystem,
    MaxJerkAppl,
    AxisId,
    AxisVeloManSlow,
    AxisVeloManFast,
    AxisVeloMax,
    AxisAcc,
    AxisDec,
    AxisJerk,
    MaxJerk,
    AxisMaxVelocity,
    AxisRapidTraverseVelocity,
    AxisManualVelocityFast,
    AxisManualVelocitySlow,
    AxisCalibrationVelocityForward,
    AxisCalibrationVelocityBackward,
    AxisJogIncrementForward,
    AxisJogIncrementBackward,
    AxisEnMinSoftPosLimit,
    AxisMinSoftPosLimit,
    AxisEnMaxSoftPosLimit,
    AxisMaxSoftPosLimit,
    AxisEnPositionLagMonitoring,
    AxisMaxPosLagValue,
    AxisMaxPosLagFilterTime,
    AxisEnPositionRangeMonitoring,
    AxisPositionRangeWindow,
    AxisEnTargetPositionMonitoring,
    AxisTargetPositionWindow,
    AxisTargetPositionMonitoringTime,
    AxisEnInTargetTimeout,
    AxisInTargetTimeout,
    AxisEnMotionMonitoring,
    AxisMotionMonitoringWindow,
    AxisMotionMonitoringTime,
    AxisDelayTimeVeloPosition,
    AxisEnLoopingDistance,
    AxisLoopingDistance,
    AxisBacklash,
    AxisEnDataPersistence,
    AxisRefVeloOnRefOutput,
    AxisOverrideType,
    AxisEncoderScalingFactor,
    AxisEncoderOffset,
    AxisEncoderDirectionInverse,
    AxisEncoderMask,
    AxisEncoderModuloValue,
    AxisModuloToleranceWindow,
    AxisEnablePosCorrection,
    AxisPosCorrectionFilterTime,
    AxisUnitInterpretation,
    AxisMotorDirectionInverse,
    AxisCycleTime,
    AxisFastStopSignalType,
    AxisFastAcc,
    AxisFastDec,
    AxisFastJerk,
    AxisEncoderScalingNumerator,
    AxisEncoderScalingDenominator,
    AxisMaximumAcceleration,
    AxisMaximumDeceleration,
    AxisVeloJumpFactor,
    AxisToleranceBallAuxAxis,
    AxisMaxPositionDeviationAuxAxis,
    AxisErrorPropagationMode,
    AxisErrorPropagationDelay,
    AxisCoupleSlaveToActualValues,
    AxisAllowMotionCmdToSlaveAxis,
    AxisAllowMotionCmdToExtSetAxis,
    AxisEncoderSubMask,
    AxisEncoderReferenceSystem,
    AxisEncoderPositionFilterPT1,
    AxisEncoderVelocityFilterPT1,
    AxisEncoderAccelerationFilterPT1,
    AxisEncoderMode,
    AxisEncoderHomingInvDirCamSearch,
    AxisEncoderHomingInvDirSyncSearch,
    AxisEncoderHomingCalibValue,
    AxisEncoderReferenceMode,
    AxisRefVeloOutputRatio,
    AxisDrivePositionOutputScaling,
    AxisDriveVelocityOutputScaling,
    AxisDriveVelocityOutputDelay,
    AxisDriveMinOutputLimitation,
    AxisDriveMaxOutputLimitation,
    AxisTorqueInputScaling,
    AxisTorqueInputFilterPT1,
    AxisTorqueDerivationInputFilterPT1,
    AxisTorqueOutputScaling,
    AxisTorqueOutputDelay,
    AxisAccelerationOutputScaling,
    AxisAccelerationOutputDelay,
    AxisDrivePosOutputSmoothFilterType,
    AxisDrivePosOutputSmoothFilterTime,
    AxisDrivePosOutputSmoothFilterOrder,
    AxisDriveMode,
    AxisDriftCompensationOffset,
    AxisPositionControlKv,
    AxisCtrlVelocityPreCtrlWeight,
    AxisControllerMode,
    AxisCtrlAutoOffset,
    AxisCtrlAutoOffsetTimer,
    AxisCtrlAutoOffsetLimit,
    AxisSlaveCouplingControlKcp,
    AxisCtrlOutputLimit,
    AxisTargetPosition,
    AxisRemainingTimeToGo,
    AxisRemainingDistanceToGo,
    AxisMcSetPositionOffset,
    AxisGearRatio,
    NcSafCycleTime,
    NcSvbCycleTime
);
END_TYPE
//--

