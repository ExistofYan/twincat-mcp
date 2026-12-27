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


//== DUT E_WorkDirection
TYPE E_WorkDirection :
(
    WorkDirectionNone,
    WorkDirectionBoth,
    WorkDirectionPositive,
    WorkDirectionNegative
);
END_TYPE
//--


//== DUT E_SuperpositionAbortOption
TYPE E_SuperpositionAbortOption :
(
    SUPERPOSITIONOPTION_ABORTATSTANDSTILL := 0,
    SUPERPOSITIONOPTION_RESUMEAFTERSTANDSTILL,
    SUPERPOSITIONOPTION_RESUMEAFTERMOTIONSTOP
) UINT;
END_TYPE
//--


//== DUT ST_SuperpositionOptions
TYPE ST_SuperpositionOptions :
STRUCT
    AbortOption : E_SuperpositionAbortOption;
END_STRUCT
END_TYPE
//--


//== DUT MC_TouchProbeRecordedData
TYPE MC_TouchProbeRecordedData :
STRUCT
    Counter : LREAL;
    RecordedPosition : LREAL;
    AbsolutePosition : LREAL;
    ModuloPosition : LREAL;
END_STRUCT
END_TYPE
//--


//== DUT ST_AxisComponents
TYPE ST_AxisComponents :
STRUCT
    EncoderIDs : ARRAY[1..9] OF DWORD;
    ControllerIDs : ARRAY[1..9] OF DWORD;
    DriveIDs : ARRAY[1..9] OF DWORD;
END_STRUCT
END_TYPE
//--


//== DUT E_DisableMode
TYPE E_DisableMode :
(
    DisableModeHold := 0,
    DisableModeReset := 1
);
END_TYPE
//--


//== DUT E_AxisPositionCorrectionMode
TYPE E_AxisPositionCorrectionMode :
(
    POSITIONCORRECTION_MODE_UNLIMITED,
    POSITIONCORRECTION_MODE_FAST,
    POSITIONCORRECTION_MODE_FULLLENGTH
);
END_TYPE
//--


//== DUT E_SetScalingFactorMode
TYPE E_SetScalingFactorMode :
(
    ENCODERSCALINGMODE_ABSOLUTE,
    ENCODERSCALINGMODE_RELATIVE
) UINT;
END_TYPE
//--


//== DUT E_NcIoDevice
TYPE E_NcIoDevice :
(
    NcIoDeviceDrive := 0,
    NcIoDeviceEncoder := 1
);
END_TYPE
//--


//== DUT E_NcIoOutput
TYPE E_NcIoOutput :
(
    NcIoOutputnCtrl1 := 0,
    NcIoOutputnCtrl2 := 1,
    NcIoOutputnCtrl3 := 2,
    NcIoOutputnCtrl4 := 3,
    NcIoOutputnCtrl5 := 4,
    NcIoOutputnCtrl6 := 5,
    NcIoOutputnCtrl7 := 6,
    NcIoOutputnCtrl8 := 7,
    NcIoOutputnDataOut1 := 8,
    NcIoOutputnDataOut2 := 9,
    NcIoOutputnDataOut3 := 10,
    NcIoOutputnDataOut4 := 11,
    NcIoOutputnDataOut5 := 12,
    NcIoOutputnDataOut6 := 13
);
END_TYPE
//--


//== DUT E_NcIoInput
TYPE E_NcIoInput :
(
    NcIoInputnState1 := 0,
    NcIoInputnState2 := 1,
    NcIoInputnState3 := 2,
    NcIoInputnState4 := 3,
    NcIoInputnState5 := 4,
    NcIoInputnState6 := 5,
    NcIoInputnState7 := 6,
    NcIoInputnState8 := 7,
    NcIoInputnDataIn1 := 8,
    NcIoInputnDataIn2 := 9,
    NcIoInputnDataIn3 := 10,
    NcIoInputnDataIn4 := 11,
    NcIoInputnDataIn5 := 12,
    NcIoInputnDataIn6 := 13,
    NcIoInputnDataIn7 := 14,
    NcIoInputDcInputTime := 15,
    NcIoInputDcOutputTime := 16
);
END_TYPE
//--


//== DUT E_GearInMultiMasterSyncMode
TYPE E_GearInMultiMasterSyncMode :
(
    VELOSYNC := 0,
    POSSYNC1 := 1,
    POSSYNC2 := 2
);
END_TYPE
//--


//== DUT ST_PositionCompensationTableElement
TYPE ST_PositionCompensationTableElement :
STRUCT
    Position : LREAL;
    Compensation : LREAL;
END_STRUCT
END_TYPE
//--


//== DUT ST_PositionCompensationTableParameter
TYPE ST_PositionCompensationTableParameter :
STRUCT
    MinPosition : LREAL;
    MaxPosition : LREAL;
    NoOfTableElements : UDINT;
    Direction : E_WorkDirection := E_WorkDirection.WorkDirectionBoth;
    Modulo : BOOL;
END_STRUCT
END_TYPE
//--


//== DUT ST_NcPositionConversionOptions
TYPE ST_NcPositionConversionOptions :
STRUCT
    SubIndex : UINT;
    CtrlMask : UINT;
END_STRUCT
END_TYPE
//--


//== DUT ST_SetEncoderScalingOptions
TYPE ST_SetEncoderScalingOptions :
STRUCT
    SelectEncoderIndex : BOOL;
    EncoderIndex : UINT;
END_STRUCT
END_TYPE
//--


//== DUT ST_ReinitializeEncoderOptions
TYPE ST_ReinitializeEncoderOptions :
STRUCT
    SelectEncoderIndex : BOOL;
    EncoderIndex : UINT;
END_STRUCT
END_TYPE
//--


//== DUT ST_GearInMultiMasterOptions
TYPE ST_GearInMultiMasterOptions :
STRUCT
    AdvancedSlaveDynamics : BOOL;
    SyncMode : E_GearInMultiMasterSyncMode;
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
    _fLagT : LREAL := 0.0; _fLag : LREAL;          // following error of a real drive, off by default: set _fLagT (s) in a test
    _fScale : LREAL := 0.0001; _fCorr : LREAL;
    // movement on top of the base movement: 1 MC_MoveSuperImposed, 2 phasing
    _nSup : UDINT; _nSupKind : INT; _nSupLast : UDINT; _nSupDone : UDINT; _fSup : LREAL; _fSupGoal : LREAL; _fSupV : LREAL; _fSupA : LREAL; _fSupD : LREAL; _fSupVel : LREAL; _fSupTo : LREAL; _fSupWay : LREAL; _fPhase : LREAL;
    // a test sets these by hand: signal at the probe input, restart of the controller, number of control loops, no drive below the axis, NC input word
    _bProbe : BOOL; _bRestart : BOOL; _nLoops : UINT := 1; _bNoDrive : BOOL; _nNcIn : DWORD;
    _bArmed : BOOL; _bDisarm : BOOL; _nLoop : UINT; _nNcOut : DWORD; _fMaxLagStored : LREAL := 5.0; _bLagMonStored : BOOL := TRUE; _bStatic : BOOL; _bDyn : BOOL;
    // cam plate (Tc2_MC2_Camming): active table with offsets and scales, and the one that waits for its activation
    _nCam : UDINT; _fCamMO : LREAL; _fCamSO : LREAL; _fCamMS : LREAL := 1.0; _fCamSS : LREAL := 1.0; _fCamM0 : LREAL; _fCamS0 : LREAL; _fCamOld : LREAL;
    _nCamQ : UDINT; _nCamQCmd : UDINT; _nCamQMode : INT; _fCamQAt : LREAL; _fCamQMO : LREAL; _fCamQSO : LREAL; _fCamQMS : LREAL; _fCamQSS : LREAL; _nCamQStart : INT; _bCamQAuto : BOOL;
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
    IF _bRestart THEN _fMaxLag := _fMaxLagStored; _bLagMon := _bLagMonStored; _bRestart := FALSE; END_IF     // only persistent values survive
    // drive: enable takes 3 cycles, a mode change 3 cycles
    IF _bPower AND _nError = 0 THEN _nOn := MIN(_nOn + 1, 3); ELSE _nOn := 0; END_IF
    _bOn := _nOn >= 3;
    IF _nMode <> _nModeWant THEN
        _nModeWait := _nModeWait + 1;
        IF _nModeWait >= 3 THEN _nMode := _nModeWant; _nModeWait := 0; END_IF
    END_IF
    IF NOT _bOn THEN
        IF _nKind <> 0 AND _nKind <> 4 THEN _nKind := 0; _nCmd := 0; END_IF
        _nQ := 0; _bExt := FALSE; _fVel := 0.0; _fAcc := 0.0; _fTorque := 0.0; _nSup := 0; _fSupVel := 0.0;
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
        _bStatic := ABS(_fVel) < 1.0E-9;
        IF _nSup <> 0 THEN
            IF _nSupKind = 1 AND _bStatic OR _nSupKind = 2 AND _nKind <> 4 THEN _nSup := 0; _fSupVel := 0.0;     // base movement at standstill, or no longer coupled
            ELSE
                _fUp := _fSupA * _dt; _fDn := _fSupD * _dt; _fSupTo := _fSupGoal - _fSup;
                _fSupWay := MIN(_fSupV, _fDn * (SQRT(0.25 + 2.0 * ABS(_fSupTo) / (_fDn * _dt)) - 0.5), ABS(_fSupTo) / _dt);
                IF _nSupKind = 1 AND _fSupTo < 0.0 THEN _fSupWay := MIN(_fSupWay, ABS(_fVel)); END_IF                // it can stop the axis, not turn it round
                IF _fSupTo < 0.0 THEN _fSupWay := -_fSupWay; END_IF
                IF _fSupVel > 0.0 THEN _fSupVel := LIMIT(_fSupVel - _fDn, _fSupWay, _fSupVel + _fUp);
                ELSIF _fSupVel < 0.0 THEN _fSupVel := LIMIT(_fSupVel - _fUp, _fSupWay, _fSupVel + _fDn);
                ELSE _fSupVel := LIMIT(-_fUp, _fSupWay, _fUp); END_IF
                _fSup := _fSup + _fSupVel * _dt; _fPos := _fPos + _fSupVel * _dt;
                IF _nKind = 1 THEN _fTarget := _fTarget + _fSupVel * _dt; END_IF
                IF _nSupKind = 2 THEN _fPhase := _fPhase + _fSupVel * _dt; END_IF
                IF ABS(_fSupGoal - _fSup) < 1.0E-7 AND ABS(_fSupVel) <= _fDn * 1.01 THEN
                    IF _nSupKind = 2 THEN _fPhase := _fPhase + _fSupGoal - _fSup; END_IF
                    _fSup := _fSupGoal; _fSupVel := 0.0; _nSupDone := _nSup; _nSup := 0;
                END_IF
            END_IF
        END_IF
        _fAcc := (_fVel - _fStep) / _dt;
        IF _fLagT > 0.0 THEN
            _fLag := _fLag + (_fVel + _fSupVel) * _dt - _fLag * MIN(_dt / _fLagT, 1.0);
            IF _bLagMon AND ABS(_fLag) > _fMaxLag THEN _nError := 16#4550; END_IF
        ELSE _fLag := 0.0; END_IF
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
NcToPlc.SetPos := _fPos; NcToPlc.ActPos := _fPos - _fLag; NcToPlc.PosDiff := _fLag; NcToPlc.SetVelo := _fVel + _fSupVel; NcToPlc.ActVelo := _fVel + _fSupVel; NcToPlc.SetAcc := _fAcc;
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

//== METHOD AXIS_REF._Add
METHOD _Add : UDINT
VAR_INPUT
    nKind : INT; fWay : LREAL; fV : LREAL; fA : LREAL; fD : LREAL;
END_VAR
//--
_Add := 0;
IF NOT _bOn OR _nError <> 0 OR _bLock THEN RETURN; END_IF
IF fA <= 0.0 THEN fA := 1000.0; END_IF
IF fD <= 0.0 THEN fD := 1000.0; END_IF
_nSupLast := _nSupLast + 1; _nSup := _nSupLast; _nSupKind := nKind;
_fSup := 0.0; _fSupGoal := fWay; _fSupV := fV; _fSupA := fA; _fSupD := fD;
_Add := _nSup;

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
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4221;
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
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4221;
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
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4221;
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
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4221;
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
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4221;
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
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4221;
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
    IF Velocity <= 0.0 THEN Error := TRUE; ErrorID := 16#4221;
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
    IF FALSE THEN Error := TRUE; ErrorID := 16#4221;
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
    _k : LREAL; _tMax : LREAL; _fStart : LREAL;
END_VAR
//--
Axis._Tick();
IF Execute AND NOT _e AND NOT Busy THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0; Warning := FALSE; WarningID := 0;
    ActualAcceleration := SEL(Acceleration > 0.0, 1000.0, Acceleration); ActualDeceleration := SEL(Deceleration > 0.0, 1000.0, Deceleration);
    _k := (1.0 / ActualAcceleration + 1.0 / ActualDeceleration) / 2.0;
    IF Mode = E_SuperpositionMode.SUPERPOSITIONMODE_ACCREDUCTION_ADDITIVEMOTION OR Mode = E_SuperpositionMode.SUPERPOSITIONMODE_ACCREDUCTION_LIMITEDMOTION OR Options.AbortOption <> E_SuperpositionAbortOption.SUPERPOSITIONOPTION_ABORTATSTANDSTILL THEN Error := TRUE; ErrorID := 16#EEEE;
    ELSIF VelocityDiff <= 0.0 OR VelocityProcess <= 0.0 OR Length <= 0.0 THEN Error := TRUE; ErrorID := 16#4B06;
    ELSE
        // time while the axis covers Length; with a limited movement the added distance is part of Length
        IF Mode = E_SuperpositionMode.SUPERPOSITIONMODE_VELOREDUCTION_LIMITEDMOTION OR Mode = E_SuperpositionMode.SUPERPOSITIONMODE_LENGTHREDUCTION_LIMITEDMOTION THEN _tMax := MAX(Length - Distance, 0.0) / VelocityProcess; ELSE _tMax := Length / VelocityProcess; END_IF
        _f := _tMax * _tMax - 4.0 * _k * ABS(Distance);
        IF _f >= 0.0 THEN ActualVelocityDiff := (_tMax - SQRT(_f)) / (2.0 * _k); ELSE ActualVelocityDiff := _tMax / (2.0 * _k); END_IF
        ActualDistance := Distance;
        IF _f < 0.0 OR ActualVelocityDiff > VelocityDiff THEN                            // not enough length: as far as it gets
            ActualVelocityDiff := MIN(ActualVelocityDiff, VelocityDiff);
            ActualDistance := ActualVelocityDiff * _tMax - _k * ActualVelocityDiff * ActualVelocityDiff;
            IF Distance < 0.0 THEN ActualDistance := -ActualDistance; END_IF
            Warning := TRUE; WarningID := 16#4243;
        ELSIF Mode = E_SuperpositionMode.SUPERPOSITIONMODE_LENGTHREDUCTION_ADDITIVEMOTION OR Mode = E_SuperpositionMode.SUPERPOSITIONMODE_LENGTHREDUCTION_LIMITEDMOTION THEN ActualVelocityDiff := VelocityDiff; END_IF
        _fStart := Axis._fPos;
        _n := Axis._Add(1, ActualDistance, ActualVelocityDiff, ActualAcceleration, ActualDeceleration);
        IF _n = 0 THEN Error := TRUE; ErrorID := 16#4225; END_IF
    END_IF
    Busy := NOT Error;
ELSIF NOT Execute AND NOT Busy THEN Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0; Warning := FALSE; WarningID := 0; END_IF
IF Busy THEN
    Active := Axis._nSup = _n; Done := Axis._nSupDone = _n; ActualLength := ABS(Axis._fPos - _fStart);
    IF NOT Active THEN Busy := FALSE; CommandAborted := NOT Done; END_IF
END_IF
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
        IF Axis._nSupKind = 1 THEN Axis._nSup := 0; Axis._fSupVel := 0.0; END_IF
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
        IF ParameterNumber = MC_AxisParameter.AxisMaxPosLagValue THEN Axis._fMaxLag := Value; Axis._fMaxLagStored := Value; ELSE Error := TRUE; ErrorID := 16#EEEE; END_IF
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
        IF ParameterNumber = MC_AxisParameter.AxisEnPositionLagMonitoring THEN Axis._bLagMon := Value; Axis._bLagMonStored := Value; ELSE Error := TRUE; ErrorID := 16#EEEE; END_IF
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
        AxisComponents.EncoderIDs[1] := 1; AxisComponents.ControllerIDs[1] := 1; IF Axis._bNoDrive THEN AxisComponents.DriveIDs[1] := 0; ELSE AxisComponents.DriveIDs[1] := 1; END_IF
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
        IF Axis._bNoDrive THEN Error := TRUE; ErrorID := 16#4B06; ELSE DriveAddress.NcAxisId := 1; DriveAddress.NcDriveId := 1; DriveAddress.NcEncoderId := 1; DriveAddress.Channel := 0; Axis.DriveAddress := DriveAddress; END_IF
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
    _wOld : BOOL;
END_VAR
//--
Axis._Tick();
IF TriggerInput.TouchProbe = E_TouchProbe.PlcEvent THEN _w := TriggerInput.PlcEvent; ELSE _w := Axis._bProbe XOR TriggerInput.Edge = E_SignalEdge.FallingEdge; END_IF
IF Execute AND NOT _e AND NOT Busy THEN
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorId := 0;
    IF Axis._bArmed THEN Error := TRUE; ErrorId := 16#4B06;                     // a cycle is still running, abort it first
    ELSIF TriggerInput.Mode = E_TouchProbeMode.TOUCHPROBEMODE_CONTINOUS THEN Error := TRUE; ErrorId := 16#EEEE;
    ELSE Busy := TRUE; Axis._bArmed := TRUE; Axis._bDisarm := FALSE; END_IF
ELSIF Busy THEN
    IF Axis._bDisarm THEN Busy := FALSE; CommandAborted := TRUE; Axis._bArmed := FALSE; Axis._bDisarm := FALSE;
    ELSIF _w AND NOT _wOld THEN
        IF TriggerInput.ModuloPositions THEN _f := Axis.NcToPlc.ModuloActPos; ELSE _f := Axis.NcToPlc.ActPos; END_IF
        IF NOT WindowOnly OR _f >= FirstPosition AND _f <= LastPosition THEN
            RecordedPosition := _f; RecordedData.Counter := 1.0; RecordedData.RecordedPosition := _f; RecordedData.AbsolutePosition := Axis.NcToPlc.ActPos; RecordedData.ModuloPosition := Axis.NcToPlc.ModuloActPos;
            Busy := FALSE; Done := TRUE; Axis._bArmed := FALSE;
        END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorId := 0; END_IF
_wOld := _w; _e := Execute;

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
        IF Axis._bArmed THEN Axis._bDisarm := TRUE; END_IF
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
        IF EncoderIndex >= Axis._nLoops THEN Error := TRUE; ErrorID := 16#4B06; ELSE Axis._nLoop := EncoderIndex; END_IF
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
IF NOT Slave._bOn THEN Error := TRUE; ErrorID := 16#4225; ELSE Slave._nLast := Slave._nLast + 1; _n := Slave._nLast; Slave._nCmd := _n; Slave._nKind := 4; Slave._fPhase := 0.0; Slave._bDyn := FALSE; Slave._fRatio := RatioNumerator / UINT_TO_LREAL(MAX(RatioDenominator, 1)); Busy := TRUE; END_IF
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
IF NOT Slave._bOn THEN Error := TRUE; ErrorID := 16#4225; ELSE Slave._nLast := Slave._nLast + 1; _n := Slave._nLast; Slave._nCmd := _n; Slave._nKind := 4; Slave._fPhase := 0.0; Slave._bDyn := TRUE; Slave._fRatio := GearRatio; Busy := TRUE; END_IF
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
    _bUpdate : BOOL; _fWant : LREAL; _fFrom : LREAL;
END_VAR
//--
Slave._Tick();
IF Execute AND NOT _e AND NOT Busy OR Busy AND _bUpdate AND PhaseShift <> _fWant THEN
    IF NOT Busy THEN _bUpdate := ContinuousUpdate; _fFrom := Slave._fPhase; END_IF
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0; _fWant := PhaseShift;
    IF Slave._nKind <> 4 THEN Error := TRUE; ErrorID := 16#4225;                // not coupled
    ELSIF Slave._bDyn THEN Error := TRUE; ErrorID := 16#4B06;                    // not possible with MC_GearInDyn
    ELSIF Velocity < 0.01 THEN Error := TRUE; ErrorID := 16#4221;
    ELSE _n := Slave._Add(2, PhaseShift - Slave._fPhase, Velocity, Acceleration, Deceleration); IF _n = 0 THEN Error := TRUE; ErrorID := 16#4225; END_IF END_IF
    Busy := NOT Error;
ELSIF NOT Execute AND NOT Busy THEN Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0; END_IF
IF Busy THEN
    Active := Slave._nSup = _n; Done := Slave._nSupDone = _n;
    AbsolutePhaseShift := Slave._fPhase;
    IF NOT Active THEN Busy := FALSE; CommandAborted := NOT Done; END_IF
END_IF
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
    _bUpdate : BOOL; _fWant : LREAL; _fFrom : LREAL;
END_VAR
//--
Slave._Tick();
IF Execute AND NOT _e AND NOT Busy OR Busy AND _bUpdate AND PhaseShift <> _fWant THEN
    IF NOT Busy THEN _bUpdate := ContinuousUpdate; _fFrom := Slave._fPhase; END_IF
    Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0; _fWant := PhaseShift;
    IF Slave._nKind <> 4 THEN Error := TRUE; ErrorID := 16#4225;                // not coupled
    ELSIF Slave._bDyn THEN Error := TRUE; ErrorID := 16#4B06;                    // not possible with MC_GearInDyn
    ELSIF Velocity < 0.01 THEN Error := TRUE; ErrorID := 16#4221;
    ELSE _n := Slave._Add(2, PhaseShift - (Slave._fPhase - _fFrom), Velocity, Acceleration, Deceleration); IF _n = 0 THEN Error := TRUE; ErrorID := 16#4225; END_IF END_IF
    Busy := NOT Error;
ELSIF NOT Execute AND NOT Busy THEN Done := FALSE; CommandAborted := FALSE; Error := FALSE; ErrorID := 0; END_IF
IF Busy THEN
    Active := Slave._nSup = _n; Done := Slave._nSupDone = _n;
    CoveredPhaseShift := Slave._fPhase - _fFrom;
    IF NOT Active THEN Busy := FALSE; CommandAborted := NOT Done; END_IF
END_IF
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
        IF Slave._nSupKind = 2 THEN Slave._nSup := 0; Slave._fSupVel := 0.0; END_IF
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_BacklashCompensation
FUNCTION_BLOCK MC_BacklashCompensation
VAR_INPUT
    Enable : BOOL;
    Backlash : LREAL;
    CompensationInPositiveDirection : BOOL;
    Ramp : LREAL;
    DisableMode : E_DisableMode;
    Options : ST_BacklashCompensationOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Enabled : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    CurrentBacklash : LREAL;
    Limiting : BOOL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
Error := Enable AND Backlash < 0.0; IF Error THEN ErrorID := 16#4B06; ELSE ErrorID := 0; END_IF
Enabled := Enable AND NOT Error; Busy := Enabled;
// the correction is applied in one direction of travel only and stays when the axis stands still
IF Enabled THEN
    IF Axis._fVel > 1.0E-6 THEN _f := SEL(CompensationInPositiveDirection, 0.0, Backlash);
    ELSIF Axis._fVel < -1.0E-6 THEN _f := SEL(CompensationInPositiveDirection, -Backlash, 0.0); END_IF
ELSIF DisableMode = E_DisableMode.DisableModeReset THEN _f := 0.0; END_IF
Limiting := Enabled AND ABS(_f - CurrentBacklash) > 1.0E-9;
IF Limiting AND Ramp > 0.0 THEN CurrentBacklash := CurrentBacklash + LIMIT(-Ramp * Axis._dt, _f - CurrentBacklash, Ramp * Axis._dt); ELSE CurrentBacklash := _f; END_IF
Limiting := Enabled AND ABS(_f - CurrentBacklash) > 1.0E-9;

//== FB MC_TableBasedPositionCompensation
FUNCTION_BLOCK MC_TableBasedPositionCompensation
VAR_INPUT
    Enable : BOOL;
    pTable : POINTER TO ST_PositionCompensationTableElement;
    TableSize : UDINT;
    TableParameter : ST_PositionCompensationTableParameter;
    Ramp : LREAL;
    DisableMode : E_DisableMode;
    Options : ST_PositionCompensationOptions;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Enabled : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    CurrentCorrection : LREAL;
    Limiting : BOOL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
Error := Enable AND (pTable = 0 OR TableParameter.NoOfTableElements < 2 OR TableParameter.MaxPosition <= TableParameter.MinPosition OR TableSize < TableParameter.NoOfTableElements * 16);
IF Error THEN ErrorID := 16#4B06; ELSE ErrorID := 0; END_IF
Enabled := Enable AND NOT Error; Busy := Enabled;
IF Enabled THEN
    // equidistant table, linear between two entries, no correction outside of it
    _f := (Axis._fPos - TableParameter.MinPosition) / (TableParameter.MaxPosition - TableParameter.MinPosition) * UDINT_TO_LREAL(TableParameter.NoOfTableElements - 1);
    IF _f < 0.0 OR _f > UDINT_TO_LREAL(TableParameter.NoOfTableElements - 1) THEN _f := 0.0;
    ELSE
        _n := MIN(LREAL_TO_UDINT(_f - 0.5), TableParameter.NoOfTableElements - 2);
        _f := pTable[_n].Compensation + (pTable[_n + 1].Compensation - pTable[_n].Compensation) * (_f - UDINT_TO_LREAL(_n));
    END_IF
    IF TableParameter.Direction = E_WorkDirection.WorkDirectionNone OR (TableParameter.Direction = E_WorkDirection.WorkDirectionPositive AND Axis._fVel < -1.0E-6)
        OR (TableParameter.Direction = E_WorkDirection.WorkDirectionNegative AND Axis._fVel > 1.0E-6) THEN _f := 0.0; END_IF
ELSIF DisableMode = E_DisableMode.DisableModeReset THEN _f := 0.0; ELSE _f := CurrentCorrection; END_IF
Limiting := Enabled AND ABS(_f - CurrentCorrection) > 1.0E-9;
IF Limiting AND Ramp > 0.0 THEN CurrentCorrection := CurrentCorrection + LIMIT(-Ramp * Axis._dt, _f - CurrentCorrection, Ramp * Axis._dt); ELSE CurrentCorrection := _f; END_IF
Limiting := Enabled AND ABS(_f - CurrentCorrection) > 1.0E-9;

//== FB MC_PositionCorrectionLimiter
FUNCTION_BLOCK MC_PositionCorrectionLimiter
VAR_INPUT
    Enable : BOOL;
    PositionCorrectionValue : LREAL;
    CorrectionMode : E_AxisPositionCorrectionMode;
    Acceleration : LREAL;
    CorrectionLength : LREAL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    Limiting : BOOL;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Axis._Tick();
Error := FALSE; ErrorID := 0; Busy := Enable;
IF Enable THEN
    CASE CorrectionMode OF
        E_AxisPositionCorrectionMode.POSITIONCORRECTION_MODE_UNLIMITED: Axis._fCorr := PositionCorrectionValue;
        E_AxisPositionCorrectionMode.POSITIONCORRECTION_MODE_FAST:
            IF Acceleration > 0.0 THEN _f := Acceleration * Axis._dt * Axis._dt; Axis._fCorr := Axis._fCorr + LIMIT(-_f, PositionCorrectionValue - Axis._fCorr, _f); ELSE Error := TRUE; ErrorID := 16#4B06; END_IF
        E_AxisPositionCorrectionMode.POSITIONCORRECTION_MODE_FULLLENGTH:
            // spread over the travelled way
            IF CorrectionLength > 0.0 THEN
                _f := ABS(Axis._fVel) * Axis._dt / CorrectionLength * MAX(ABS(PositionCorrectionValue), 1.0E-9);
                Axis._fCorr := Axis._fCorr + LIMIT(-_f, PositionCorrectionValue - Axis._fCorr, _f);
            ELSE Error := TRUE; ErrorID := 16#4B06; END_IF
    END_CASE
END_IF
Busy := Enable AND NOT Error;
Limiting := Busy AND ABS(PositionCorrectionValue - Axis._fCorr) > 1.0E-9;

//== FB MC_OverrideFilter
FUNCTION_BLOCK MC_OverrideFilter
VAR_INPUT
    OverrideValueRaw : DINT;
    LowerOverrideThreshold : DINT := 0;
    UpperOverrideThreshold : DINT := 32767;
    OverrideSteps : UDINT := 200;
    OverrideRecoveryTime : TIME := T#150MS;
END_VAR
VAR_OUTPUT
    OverrideValueFiltered : DWORD;
    OverridePercentFiltered : LREAL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL; _nWant : UDINT; _nNow : UDINT; _tStart : TIME;
END_VAR
//--
Error := OverrideSteps <= 1 OR LowerOverrideThreshold >= UpperOverrideThreshold;
IF Error THEN ErrorID := 16#4B06; ELSE
    ErrorID := 0;
    _f := DINT_TO_LREAL(LIMIT(LowerOverrideThreshold, OverrideValueRaw, UpperOverrideThreshold) - LowerOverrideThreshold) / DINT_TO_LREAL(UpperOverrideThreshold - LowerOverrideThreshold);
    _n := LREAL_TO_UDINT(_f * UDINT_TO_LREAL(OverrideSteps));       // the step the raw value is in
    IF _n <> _nWant THEN _nWant := _n; _tStart := TIME(); END_IF
    IF _nWant <> _nNow AND (TIME() - _tStart >= OverrideRecoveryTime OR _nWant = 0 OR _nWant = OverrideSteps) THEN _nNow := _nWant; END_IF
    OverridePercentFiltered := UDINT_TO_LREAL(_nNow) * 100.0 / UDINT_TO_LREAL(OverrideSteps);
    OverrideValueFiltered := LREAL_TO_DWORD(OverridePercentFiltered * 10000.0);
END_IF

//== FB MC_ConvertIncPosToPos
FUNCTION_BLOCK MC_ConvertIncPosToPos
VAR_INPUT
    Axis : AXIS_REF;
    IncPos : UDINT;
    Options : ST_NcPositionConversionOptions;
END_VAR
VAR_OUTPUT
    Valid : BOOL;
    Position : LREAL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Valid := Axis._fScale > 0.0; Error := NOT Valid;
IF Valid THEN Position := UDINT_TO_LREAL(IncPos) * Axis._fScale; ErrorID := 0; ELSE ErrorID := 16#4B06; END_IF

//== FB MC_ConvertPosToIncPos
FUNCTION_BLOCK MC_ConvertPosToIncPos
VAR_INPUT
    Axis : AXIS_REF;
    Position : LREAL;
    Options : ST_NcPositionConversionOptions;
END_VAR
VAR_OUTPUT
    Valid : BOOL;
    IncPos : UDINT;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _w : BOOL; _f : LREAL;
END_VAR
//--
Valid := Axis._fScale > 0.0 AND Position >= 0.0 AND Position / MAX(Axis._fScale, 1.0E-12) <= 4294967295.0; Error := NOT Valid;
IF Valid THEN IncPos := LREAL_TO_UDINT(Position / Axis._fScale); ErrorID := 0; ELSE ErrorID := 16#4B06; END_IF

//== FUNCTION MC_SetAcceptBlockedDriveSignal
FUNCTION MC_SetAcceptBlockedDriveSignal : BOOL
VAR_INPUT
    Enable : BOOL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
//--
Axis.PlcToNc.ControlDWord.AcceptBlockedDrive := Enable;
MC_SetAcceptBlockedDriveSignal := Enable;

//== FB MC_SetEncoderScalingFactor
FUNCTION_BLOCK MC_SetEncoderScalingFactor
VAR_INPUT
    Execute : BOOL;
    ScalingFactor : LREAL;
    Mode : E_SetScalingFactorMode;
    Options : ST_SetEncoderScalingOptions;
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
        IF ScalingFactor <= 0.0 THEN Error := TRUE; ErrorID := 16#4B06;
        ELSIF Mode = E_SetScalingFactorMode.ENCODERSCALINGMODE_ABSOLUTE THEN Axis._fScale := ScalingFactor; ELSE Axis._fScale := Axis._fScale * ScalingFactor; END_IF
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_WriteNcIoOutput
FUNCTION_BLOCK MC_WriteNcIoOutput
VAR_INPUT
    Execute : BOOL;
    Device : E_NcIoDevice := E_NcIoDevice.NcIoDeviceDrive;
    NcIoOutput : E_NcIoOutput := E_NcIoOutput.NcIoOutputnCtrl1;
    BitSelectMask : DWORD := 0;
    BitValues : DWORD;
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
        Axis._nNcOut := (Axis._nNcOut AND NOT BitSelectMask) OR (BitValues AND BitSelectMask);
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_ReadNcIoInput
FUNCTION_BLOCK MC_ReadNcIoInput
VAR_INPUT
    Execute : BOOL;
    Device : E_NcIoDevice := E_NcIoDevice.NcIoDeviceDrive;
    NcIoInput : E_NcIoInput := E_NcIoInput.NcIoInputnState1;
    BitSelectMask : DWORD := 0;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    BitValues : DWORD;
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
        BitValues := Axis._nNcIn AND BitSelectMask;
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_ReadStopInfo
FUNCTION_BLOCK MC_ReadStopInfo
VAR_INPUT
    Execute : BOOL;
    Deceleration : LREAL;
    Jerk : LREAL;
END_VAR
VAR_IN_OUT
    Axis : AXIS_REF;
END_VAR
VAR_OUTPUT
    StopDistance : LREAL;
    StopTime : LREAL;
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
        _f := Deceleration; IF _f <= 0.0 THEN _f := Axis._fD; END_IF
        IF _f <= 0.0 THEN _f := 1000.0; END_IF
        StopTime := ABS(Axis._fVel) / _f; StopDistance := Axis._fVel * Axis._fVel / (2.0 * _f);
        IF Error THEN Done := FALSE; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_ReinitializeEncoder
FUNCTION_BLOCK MC_ReinitializeEncoder
VAR_INPUT
    Execute : BOOL;
    Options : ST_ReinitializeEncoderOptions;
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

//== FB MC_GearInMultiMaster
FUNCTION_BLOCK MC_GearInMultiMaster
VAR_INPUT
    Master1 : REFERENCE TO AXIS_REF;
    Master2 : REFERENCE TO AXIS_REF;
    Master3 : REFERENCE TO AXIS_REF;
    Master4 : REFERENCE TO AXIS_REF;
    Enable : BOOL;
    GearRatio1 : LREAL;
    GearRatio2 : LREAL;
    GearRatio3 : LREAL;
    GearRatio4 : LREAL;
    Acceleration : LREAL;
    Deceleration : LREAL;
    Jerk : LREAL;
    BufferMode : MC_BufferMode;
    Options : ST_GearInMultiMasterOptions;
END_VAR
VAR_IN_OUT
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
Slave._Tick();
IF Enable AND NOT _e THEN
    CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    IF NOT Slave._bOn THEN Error := TRUE; ErrorID := 16#4225;
    ELSIF NOT __ISVALIDREF(Master1) THEN Error := TRUE; ErrorID := 16#4B06;
    ELSE Slave._nLast := Slave._nLast + 1; _n := Slave._nLast; Slave._nCmd := _n; Slave._nKind := 4; Slave._fPhase := 0.0; Slave._bDyn := FALSE; Slave._fRatio := 1.0; Busy := TRUE; END_IF
ELSIF NOT Enable THEN Error := FALSE; ErrorID := 0; CommandAborted := FALSE; END_IF
IF Busy THEN
    IF Slave._nCmd <> _n OR Slave._nKind <> 4 THEN Busy := FALSE; CommandAborted := TRUE;
    ELSE
        _f := 0.0;
        IF __ISVALIDREF(Master1) THEN Master1._Tick(); _f := _f + Master1._fVel * GearRatio1; END_IF
        IF __ISVALIDREF(Master2) THEN Master2._Tick(); _f := _f + Master2._fVel * GearRatio2; END_IF
        IF __ISVALIDREF(Master3) THEN Master3._Tick(); _f := _f + Master3._fVel * GearRatio3; END_IF
        IF __ISVALIDREF(Master4) THEN Master4._Tick(); _f := _f + Master4._fVel * GearRatio4; END_IF
        Slave._fMVel := _f;
    END_IF
END_IF
Active := Busy; InGear := Busy;
_e := Enable;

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

