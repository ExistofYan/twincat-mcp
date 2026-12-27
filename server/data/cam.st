//== DUT MC_CAM_ID
TYPE MC_CAM_ID : UDINT; END_TYPE
//--

//== DUT MC_TableType
TYPE MC_TableType :
(
    MC_TABLETYPE_EQUIDISTANT := 10,
    MC_TABLETYPE_NONEQUIDISTANT := 11,
    MC_TABLETYPE_MOTIONFUNCTION := 22
);
END_TYPE
//--

//== DUT MC_StartMode
TYPE MC_StartMode :
(
    MC_STARTMODE_ABSOLUTE := 1,
    MC_STARTMODE_RELATIVE := 2,
    MC_STARTMODE_MASTERABS_SLAVEREL := 3,
    MC_STARTMODE_MASTERREL_SLAVEABS := 4
);
END_TYPE
//--

//== DUT MC_InterpolationType
TYPE MC_InterpolationType :
(
    MC_INTERPOLATIONTYPE_LINEAR := 0,
    MC_INTERPOLATIONTYPE_4POINT := 1,
    MC_INTERPOLATIONTYPE_SPLINE := 2,
    MC_INTERPOLATIONTYPE_SLIDINGSPLINE := 3
);
END_TYPE
//--

//== DUT MC_CamActivationMode
TYPE MC_CamActivationMode :
(
    MC_CAMACTIVATION_INSTANTANEOUS,
    MC_CAMACTIVATION_ATMASTERCAMPOS,
    MC_CAMACTIVATION_ATMASTERAXISPOS,
    MC_CAMACTIVATION_NEXTCYCLE,
    MC_CAMACTIVATION_NEXTCYCLEONCE,
    MC_CAMACTIVATION_ASSOONASPOSSIBLE,
    MC_CAMACTIVATION_OFF,
    MC_CAMACTIVATION_DELETEQUEUEDDATA,
    MC_CAMACTIVATION_ATMASTERAXISPOS_POSITVEDIRECTION,
    MC_CAMACTIVATION_ATMASTERAXISPOS_NEGATIVEDIRECTION
);
END_TYPE
//--

//== DUT MC_CamScalingMode
TYPE MC_CamScalingMode :
(
    MC_CAMSCALING_USERDEFINED,
    MC_CAMSCALING_AUTOOFFSET,
    MC_CAMSCALING_OFF
);
END_TYPE
//--

//== DUT MC_CAM_REF
TYPE MC_CAM_REF :
STRUCT
    pArray : PVOID;
    ArraySize : UDINT;
    TableType : MC_TableType;
    NoOfRows : UDINT;
    NoOfColumns : UDINT;
END_STRUCT
END_TYPE
//--

//== DUT ST_CamInOptions
TYPE ST_CamInOptions :
STRUCT
    ActivationMode : MC_CamActivationMode := MC_CAMACTIVATION_INSTANTANEOUS;
    ActivationPosition : LREAL;
    MasterScalingMode : MC_CamScalingMode := MC_CAMSCALING_USERDEFINED;
    SlaveScalingMode : MC_CamScalingMode := MC_CAMSCALING_USERDEFINED;
    InterpolationType : MC_InterpolationType := MC_INTERPOLATIONTYPE_LINEAR;
END_STRUCT
END_TYPE
//--

//== DUT MC_CamInfoData
TYPE MC_CamInfoData :
STRUCT
    CamTableId : MC_CAM_ID;
    TableType : MC_TableType;
    Periodic : BOOL;
    InterpolationType : MC_InterpolationType;
    NumberOfRows : UDINT;
    NumberOfColumns : UDINT;
    MasterAxisId : UDINT;
    SlaveAxisId : UDINT;
    MasterCamStartPos : LREAL;
    SlaveCamStartPos : LREAL;
    RawMasterPeriod : LREAL;
    RawSlaveStroke : LREAL;
    MasterAxisCouplingPos : LREAL;
    SlaveAxisCouplingPos : LREAL;
    MasterAbsolute : BOOL;
    SlaveAbsolute : BOOL;
    MasterOffset : LREAL;
    SlaveOffset : LREAL;
    MasterScaling : LREAL;
    SlaveScaling : LREAL;
    SumOfSlaveStrokes : LREAL;
    SumOfSuperpositionDistance : LREAL;
    ActualMasterAxisPos : LREAL;
    ActualSlaveAxisPos : LREAL;
    ActualMasterCamPos : LREAL;
    ActualSlaveCamPos : LREAL;
    ScalingPending : BOOL;
    ScalingActivationMode : MC_CamActivationMode;
    ScalingActivationPos : LREAL;
    ScalingMasterScalingMode : MC_CamScalingMode;
    ScalingSlaveScalingMode : MC_CamScalingMode;
    CamDataQueued : BOOL;
    OnlineChangeActivationMode : MC_CamActivationMode;
    OnlineChangeActivationPos : LREAL;
    OnlineChangeMasterScalingMode : MC_CamScalingMode;
    OnlineChangeSlaveScalingMode : MC_CamScalingMode;
    CamTableQueued : BOOL;
    CamExchangeCamTableID : MC_CAM_ID;
    CamExchangeActivationMode : MC_CamActivationMode;
    CamExchangeActivationPos : LREAL;
    CamExchangeMasterScalingMode : MC_CamScalingMode;
    CamExchangeSlaveScalingMode : MC_CamScalingMode;
END_STRUCT
END_TYPE
//--

//== GVL _CamData
// the tables the simplified NC holds: 8 tables of at most 1001 points
VAR_GLOBAL
    aId : ARRAY[0..7] OF UDINT;
    aRows : ARRAY[0..7] OF UDINT;
    aPeriodic : ARRAY[0..7] OF BOOL;
    aType : ARRAY[0..7] OF MC_TableType;
    aX : ARRAY[0..7, 0..1000] OF LREAL;
    aY : ARRAY[0..7, 0..1000] OF LREAL;
END_VAR
//--

//== FUNCTION _CamSlot
FUNCTION _CamSlot : INT
VAR_INPUT
    nId : UDINT;
END_VAR
VAR
    i : INT;
END_VAR
//--
_CamSlot := -1;
FOR i := 0 TO 7 DO
    IF nId <> 0 AND _CamData.aId[i] = nId THEN _CamSlot := i; RETURN; END_IF
END_FOR

//== FUNCTION _CamAt
FUNCTION _CamAt : LREAL
VAR_INPUT
    nSlot : INT; fX : LREAL;
END_VAR
VAR
    lo, hi, mid : UDINT; fPeriod, fTurns : LREAL;
END_VAR
//--
hi := _CamData.aRows[nSlot] - 1;
fPeriod := _CamData.aX[nSlot, hi] - _CamData.aX[nSlot, 0];
IF _CamData.aPeriodic[nSlot] THEN
    fTurns := LINT_TO_LREAL(LREAL_TO_LINT((fX - _CamData.aX[nSlot, 0]) / fPeriod - 0.5));
    IF fX - _CamData.aX[nSlot, 0] - fTurns * fPeriod >= fPeriod THEN fTurns := fTurns + 1.0; END_IF
    IF fX - _CamData.aX[nSlot, 0] - fTurns * fPeriod < 0.0 THEN fTurns := fTurns - 1.0; END_IF
    fX := fX - fTurns * fPeriod;
ELSE
    fX := LIMIT(_CamData.aX[nSlot, 0], fX, _CamData.aX[nSlot, hi]);
END_IF
_CamAt := fTurns * (_CamData.aY[nSlot, hi] - _CamData.aY[nSlot, 0]);
lo := 0;
WHILE hi - lo > 1 DO
    mid := (hi + lo) / 2;
    IF _CamData.aX[nSlot, mid] <= fX THEN lo := mid; ELSE hi := mid; END_IF
END_WHILE
_CamAt := _CamAt + _CamData.aY[nSlot, lo] + (_CamData.aY[nSlot, hi] - _CamData.aY[nSlot, lo]) * (fX - _CamData.aX[nSlot, lo]) / (_CamData.aX[nSlot, hi] - _CamData.aX[nSlot, lo]);

//== FUNCTION _CamStart
// takes the queued cam over as the active one
FUNCTION _CamStart : BOOL
VAR_IN_OUT
    Master : AXIS_REF; Slave : AXIS_REF;
END_VAR
VAR
    s : INT;
END_VAR
//--
s := _CamSlot(Slave._nCamQ);
Slave._nCam := Slave._nCamQ; Slave._nCamQ := 0; Slave._nCmd := Slave._nCamQCmd;
Slave._fCamMS := Slave._fCamQMS; Slave._fCamSS := Slave._fCamQSS;
Slave._fCamMO := Slave._fCamQMO; Slave._fCamSO := Slave._fCamQSO;
Slave._fCamM0 := Master._fPos; Slave._fCamS0 := Slave._fPos;
IF Slave._nCamQStart = 2 OR Slave._nCamQStart = 4 THEN Slave._fCamMO := Slave._fCamMO + Master._fPos - _CamData.aX[s, 0] * Slave._fCamMS; END_IF
IF Slave._nCamQStart = 2 OR Slave._nCamQStart = 3 OR Slave._bCamQAuto THEN
    Slave._fCamSO := Slave._fCamQSO + Slave._fPos - _CamAt(s, (Master._fPos - Slave._fCamMO) / Slave._fCamMS) * Slave._fCamSS;
    IF Slave._bCamQAuto THEN Slave._fCamSO := Slave._fCamSO - Slave._fCamQSO; END_IF
END_IF
Slave._fRatio := 1.0; Slave._bDyn := FALSE; Slave._fPhase := 0.0;
Slave._fCamOld := Master._fPos;
_CamStart := TRUE;

//== FUNCTION _CamRun
// one cycle of the coupling: the slave is on the curve for the present master position after the next tick
FUNCTION _CamRun : BOOL
VAR_IN_OUT
    Master : AXIS_REF; Slave : AXIS_REF;
END_VAR
VAR
    s : INT; x, p, fOld : LREAL;
END_VAR
//--
IF Slave._dt <= 0.0 THEN RETURN; END_IF
IF Slave._nCamQ <> 0 THEN
    s := _CamSlot(Slave._nCam);
    fOld := (Slave._fCamOld - Slave._fCamMO) / Slave._fCamMS; x := (Master._fPos - Slave._fCamMO) / Slave._fCamMS;
    p := _CamData.aX[s, _CamData.aRows[s] - 1] - _CamData.aX[s, 0];
    CASE Slave._nCamQMode OF
        MC_CAMACTIVATION_INSTANTANEOUS: _CamRun := TRUE;
        MC_CAMACTIVATION_NEXTCYCLE:
            _CamRun := LREAL_TO_LINT((fOld - _CamData.aX[s, 0]) / p - 0.5) <> LREAL_TO_LINT((x - _CamData.aX[s, 0]) / p - 0.5);
        MC_CAMACTIVATION_ATMASTERCAMPOS:
            _CamRun := LREAL_TO_LINT((fOld - Slave._fCamQAt) / p - 0.5) <> LREAL_TO_LINT((x - Slave._fCamQAt) / p - 0.5);
        MC_CAMACTIVATION_ATMASTERAXISPOS:
            _CamRun := (Slave._fCamOld - Slave._fCamQAt) * (Master._fPos - Slave._fCamQAt) <= 0.0 AND Slave._fCamOld <> Master._fPos;
        MC_CAMACTIVATION_ATMASTERAXISPOS_POSITVEDIRECTION:
            _CamRun := Slave._fCamOld < Slave._fCamQAt AND Master._fPos >= Slave._fCamQAt;
        MC_CAMACTIVATION_ATMASTERAXISPOS_NEGATIVEDIRECTION:
            _CamRun := Slave._fCamOld > Slave._fCamQAt AND Master._fPos <= Slave._fCamQAt;
    END_CASE
    IF _CamRun THEN _CamStart(Master := Master, Slave := Slave); END_IF
END_IF
s := _CamSlot(Slave._nCam);
IF s >= 0 THEN
    Slave._fMVel := (_CamAt(s, (Master._fPos - Slave._fCamMO) / Slave._fCamMS) * Slave._fCamSS + Slave._fCamSO - Slave._fPos) / Slave._dt;
END_IF
Slave._fCamOld := Master._fPos;
Slave.Status.CamTableQueued := Slave._nCamQ <> 0;

//== FB MC_CamTableSelect
FUNCTION_BLOCK MC_CamTableSelect
VAR_INPUT
    Execute : BOOL;
    Periodic : BOOL;
    CamTableID : MC_CAM_ID;
END_VAR
VAR_IN_OUT
    CamTable : MC_CAM_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : INT; _i : UDINT; _s : INT; _x : LREAL; _d : LREAL;
END_VAR
//--
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE;
        IF CamTableID = 0 THEN ErrorID := 16#4A00;
        ELSIF CamTable.pArray = 0 THEN ErrorID := 16#4B30;
        ELSIF CamTable.TableType = MC_TABLETYPE_MOTIONFUNCTION OR CamTable.NoOfRows > 1001 THEN ErrorID := 16#EEEE;
        ELSIF CamTable.TableType <> MC_TABLETYPE_EQUIDISTANT AND CamTable.TableType <> MC_TABLETYPE_NONEQUIDISTANT THEN ErrorID := 16#4A01;
        ELSIF CamTable.NoOfRows < 2 THEN ErrorID := 16#4A02;
        ELSIF CamTable.NoOfColumns <> 2 THEN ErrorID := 16#4A03;
        ELSIF CamTable.ArraySize < CamTable.NoOfRows * CamTable.NoOfColumns * 8 THEN ErrorID := 16#4B31;
        ELSE
            _s := _CamSlot(CamTableID);
            IF _s < 0 THEN
                FOR _i := 0 TO 7 DO
                    IF _s < 0 AND _CamData.aId[_i] = 0 THEN _s := UDINT_TO_INT(_i); END_IF
                END_FOR
            END_IF
            IF _s < 0 THEN ErrorID := 16#4A11;
            ELSE
                _d := __CAMREAD(CamTable.pArray, 2) - __CAMREAD(CamTable.pArray, 0);
                FOR _i := 1 TO CamTable.NoOfRows - 1 DO
                    _x := __CAMREAD(CamTable.pArray, 2 * _i) - __CAMREAD(CamTable.pArray, 2 * _i - 2);
                    IF _x <= 0.0 THEN ErrorID := 16#4A06; EXIT; END_IF
                    IF CamTable.TableType = MC_TABLETYPE_EQUIDISTANT AND ABS(_x - _d) > 1.0E-6 * ABS(_d) THEN ErrorID := 16#4A04; EXIT; END_IF
                END_FOR
            END_IF
            IF ErrorID = 0 THEN
                FOR _i := 0 TO CamTable.NoOfRows - 1 DO
                    _CamData.aX[_s, _i] := __CAMREAD(CamTable.pArray, 2 * _i); _CamData.aY[_s, _i] := __CAMREAD(CamTable.pArray, 2 * _i + 1);
                END_FOR
                _CamData.aId[_s] := CamTableID; _CamData.aRows[_s] := CamTable.NoOfRows; _CamData.aPeriodic[_s] := Periodic; _CamData.aType[_s] := CamTable.TableType;
            END_IF
        END_IF
        Error := ErrorID <> 0; Done := NOT Error;
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_CamIn
FUNCTION_BLOCK MC_CamIn
VAR_INPUT
    Execute : BOOL;
    MasterOffset : LREAL;
    SlaveOffset : LREAL;
    MasterScaling : LREAL := 1.0;
    SlaveScaling : LREAL := 1.0;
    StartMode : MC_StartMode;
    CamTableID : MC_CAM_ID;
    BufferMode : MC_BufferMode;
    Options : ST_CamInOptions;
END_VAR
VAR_IN_OUT
    Master : AXIS_REF;
    Slave : AXIS_REF;
END_VAR
VAR_OUTPUT
    InSync : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _m : INT;
END_VAR
//--
Master._Tick();
Slave._Tick();
IF Execute AND NOT _e THEN
    CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    _m := Options.ActivationMode;
    IF Options.InterpolationType <> MC_INTERPOLATIONTYPE_LINEAR THEN ErrorID := 16#EEEE; END_IF
    IF Slave._nKind <> 4 AND _m <> MC_CAMACTIVATION_INSTANTANEOUS AND _m <> MC_CAMACTIVATION_DELETEQUEUEDDATA THEN ErrorID := 16#EEEE; END_IF
    IF ErrorID = 0 THEN
        IF NOT Slave._bOn THEN ErrorID := 16#422A;
        ELSIF Slave._bLock OR Slave._bExt THEN ErrorID := 16#4B08;
        ELSIF _m = MC_CAMACTIVATION_DELETEQUEUEDDATA THEN Slave._nCamQ := 0; Slave._nCamQCmd := 0;
        ELSIF _m = MC_CAMACTIVATION_NEXTCYCLEONCE OR _m = MC_CAMACTIVATION_ASSOONASPOSSIBLE OR _m = MC_CAMACTIVATION_OFF THEN ErrorID := 16#EEEE;
        ELSIF _CamSlot(CamTableID) < 0 THEN ErrorID := 16#4A00;
        ELSIF MasterScaling = 0.0 OR SlaveScaling = 0.0 THEN ErrorID := 16#4A17;
        ELSE
            IF Slave._nKind = 4 AND Slave._nCam = 0 THEN ErrorID := 16#4B05;
            ELSIF Slave._nKind <> 4 AND ABS(Slave._fVel) > 1.0E-9 THEN ErrorID := 16#EEEE;
            ELSE
                Slave._nLast := Slave._nLast + 1; _n := Slave._nLast;
                Slave._nCamQ := CamTableID; Slave._nCamQCmd := _n; Slave._nCamQMode := _m; Slave._fCamQAt := Options.ActivationPosition;
                Slave._fCamQMO := MasterOffset; Slave._fCamQSO := SlaveOffset; Slave._fCamQMS := MasterScaling; Slave._fCamQSS := SlaveScaling; Slave._nCamQStart := StartMode; Slave._bCamQAuto := Options.SlaveScalingMode = MC_CAMSCALING_AUTOOFFSET;
                Busy := TRUE;
                IF Slave._nKind <> 4 THEN Slave._nKind := 4; Slave._fMVel := 0.0; _CamStart(Master := Master, Slave := Slave); END_IF
            END_IF
        END_IF
    END_IF
    Error := ErrorID <> 0;
ELSIF NOT Execute AND NOT Busy AND NOT InSync THEN Error := FALSE; ErrorID := 0; CommandAborted := FALSE; END_IF
IF _n <> 0 THEN
    IF Slave._nKind <> 4 OR _n <> Slave._nCmd AND (_n <> Slave._nCamQCmd OR Slave._nCamQ = 0) THEN
        Busy := FALSE; InSync := FALSE; CommandAborted := TRUE; _n := 0;
        IF Slave._nKind <> 4 THEN Slave._nCam := 0; Slave._nCamQ := 0; Slave.Status.CamTableQueued := FALSE; END_IF
    ELSE
        IF Slave._nCmd = _n OR Slave._nCamQ <> 0 AND Slave._nCamQCmd = _n THEN _CamRun(Master := Master, Slave := Slave); END_IF
        InSync := Slave._nCmd = _n; Busy := NOT InSync;
    END_IF
END_IF
Active := Busy;
_e := Execute;

//== FB MC_CamExchange
FUNCTION_BLOCK MC_CamExchange
VAR_INPUT
    Execute : BOOL;
    ActivationMode : MC_CamActivationMode := MC_CAMACTIVATION_INSTANTANEOUS;
    ActivationPosition : LREAL;
    CamTableID : MC_CAM_ID;
    ReferenceCamTableID : MC_CAM_ID;
    Scaling : ST_CamScalingData;
    Options : ST_CamExchangeOptions;
END_VAR
VAR_IN_OUT
    Master : AXIS_REF;
    Slave : AXIS_REF;
END_VAR
VAR_OUTPUT
    InSync : BOOL;
    Busy : BOOL;
    Active : BOOL;
    CommandAborted : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _m : INT;
END_VAR
//--
Master._Tick();
Slave._Tick();
IF Execute AND NOT _e THEN
    CommandAborted := FALSE; Error := FALSE; ErrorID := 0;
    _m := ActivationMode;
    IF Slave._nKind <> 4 THEN ErrorID := 16#EEEE; END_IF
    IF ErrorID = 0 THEN
        IF NOT Slave._bOn THEN ErrorID := 16#422A;
        ELSIF Slave._bLock OR Slave._bExt THEN ErrorID := 16#4B08;
        ELSIF _m = MC_CAMACTIVATION_DELETEQUEUEDDATA THEN Slave._nCamQ := 0; Slave._nCamQCmd := 0;
        ELSIF _m = MC_CAMACTIVATION_NEXTCYCLEONCE OR _m = MC_CAMACTIVATION_ASSOONASPOSSIBLE OR _m = MC_CAMACTIVATION_OFF THEN ErrorID := 16#EEEE;
        ELSIF _CamSlot(CamTableID) < 0 THEN ErrorID := 16#4A00;
        ELSIF Slave._fCamMS = 0.0 OR Slave._fCamSS = 0.0 THEN ErrorID := 16#4A17;
        ELSE
            IF Slave._nKind = 4 AND Slave._nCam = 0 THEN ErrorID := 16#4B05;
            ELSIF Slave._nKind <> 4 AND ABS(Slave._fVel) > 1.0E-9 THEN ErrorID := 16#EEEE;
            ELSE
                Slave._nLast := Slave._nLast + 1; _n := Slave._nLast;
                Slave._nCamQ := CamTableID; Slave._nCamQCmd := _n; Slave._nCamQMode := _m; Slave._fCamQAt := ActivationPosition;
                Slave._fCamQMO := Slave._fCamMO; Slave._fCamQSO := Slave._fCamSO; Slave._fCamQMS := Slave._fCamMS; Slave._fCamQSS := Slave._fCamSS; Slave._nCamQStart := 1; Slave._bCamQAuto := FALSE;
                Busy := TRUE;
                IF Slave._nKind <> 4 THEN Slave._nKind := 4; Slave._fMVel := 0.0; _CamStart(Master := Master, Slave := Slave); END_IF
            END_IF
        END_IF
    END_IF
    Error := ErrorID <> 0;
ELSIF NOT Execute AND NOT Busy AND NOT InSync THEN Error := FALSE; ErrorID := 0; CommandAborted := FALSE; END_IF
IF _n <> 0 THEN
    IF Slave._nKind <> 4 OR _n <> Slave._nCmd AND (_n <> Slave._nCamQCmd OR Slave._nCamQ = 0) THEN
        Busy := FALSE; InSync := FALSE; CommandAborted := TRUE; _n := 0;
        IF Slave._nKind <> 4 THEN Slave._nCam := 0; Slave._nCamQ := 0; Slave.Status.CamTableQueued := FALSE; END_IF
    ELSE
        IF Slave._nCmd = _n OR Slave._nCamQ <> 0 AND Slave._nCamQCmd = _n THEN _CamRun(Master := Master, Slave := Slave); END_IF
        InSync := Slave._nCmd = _n; Busy := NOT InSync;
    END_IF
END_IF
Active := Busy;
_e := Execute;

//== FB MC_CamOut
FUNCTION_BLOCK MC_CamOut
VAR_INPUT
    Execute : BOOL;
    Options : ST_CamOutOptions;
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
    _e : BOOL; _n : UDINT;
END_VAR
//--
Slave._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE;
        IF Slave._nKind = 4 THEN
            Done := TRUE; Slave._nCam := 0; Slave._nCamQ := 0; Slave.Status.CamTableQueued := FALSE;
            Slave._nCmd := 0; Slave._fV := Slave._fVel; Slave._fA := 1000.0; Slave._fD := 1000.0;
            IF ABS(Slave._fVel) < 1.0E-9 THEN Slave._nKind := 0; ELSE Slave._nKind := 2; END_IF
        ELSE Error := TRUE; ErrorID := 16#424D; END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_CamScaling
FUNCTION_BLOCK MC_CamScaling
VAR_INPUT
    Execute : BOOL;
    ActivationMode : MC_CamActivationMode;
    ActivationPosition : LREAL;
    MasterScalingMode : MC_CamScalingMode;
    SlaveScalingMode : MC_CamScalingMode;
    MasterOffset : LREAL;
    SlaveOffset : LREAL;
    MasterScaling : LREAL := 1.0;
    SlaveScaling : LREAL := 1.0;
END_VAR
VAR_IN_OUT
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
    _e : BOOL; _n : UDINT; _x : LREAL; _s : INT;
END_VAR
//--
Slave._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE;
        IF Slave._nKind <> 4 OR Slave._nCam = 0 THEN ErrorID := 16#4B05;
        ELSIF ActivationMode <> MC_CAMACTIVATION_INSTANTANEOUS THEN ErrorID := 16#EEEE;
        ELSIF MasterScaling = 0.0 OR SlaveScaling = 0.0 THEN ErrorID := 16#4A17;
        ELSE
            _s := _CamSlot(Slave._nCam); _x := (Slave._fCamOld - Slave._fCamMO) / Slave._fCamMS;
            CASE MasterScalingMode OF
                MC_CAMSCALING_USERDEFINED: Slave._fCamMS := MasterScaling; Slave._fCamMO := MasterOffset;
                MC_CAMSCALING_AUTOOFFSET: Slave._fCamMS := MasterScaling; Slave._fCamMO := Slave._fCamOld - _x * MasterScaling;
            END_CASE
            CASE SlaveScalingMode OF
                MC_CAMSCALING_USERDEFINED: Slave._fCamSS := SlaveScaling; Slave._fCamSO := SlaveOffset;
                MC_CAMSCALING_AUTOOFFSET: Slave._fCamSS := SlaveScaling; Slave._fCamSO := Slave._fPos - _CamAt(_s, (Slave._fCamOld - Slave._fCamMO) / Slave._fCamMS) * SlaveScaling;
            END_CASE
        END_IF
        Error := ErrorID <> 0; Done := NOT Error;
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;

//== FB MC_CamInfo
FUNCTION_BLOCK MC_CamInfo
VAR_INPUT
    Execute : BOOL;
    AtMasterPosition : BOOL;
    MasterPosition : LREAL;
END_VAR
VAR_IN_OUT
    Slave : AXIS_REF;
END_VAR
VAR_OUTPUT
    Done : BOOL;
    Busy : BOOL;
    Error : BOOL;
    ErrorID : UDINT;
    CamInfo : MC_CamInfoData;
END_VAR
VAR
    _e : BOOL; _n : UDINT; _s : INT; _m : LREAL; _p : LREAL; _r : UDINT;
END_VAR
//--
Slave._Tick();
IF Execute AND NOT _e THEN Busy := TRUE; Done := FALSE; Error := FALSE; ErrorID := 0; _n := 0;
ELSIF Busy THEN
    _n := _n + 1;
    IF _n >= 2 THEN
        Busy := FALSE; _s := _CamSlot(Slave._nCam);
        IF Slave._nKind <> 4 OR _s < 0 THEN Error := TRUE; ErrorID := 16#4B05;
        ELSE
            Done := TRUE; _r := _CamData.aRows[_s]; _m := SEL(AtMasterPosition, Slave._fCamOld, MasterPosition);
            CamInfo.CamTableId := Slave._nCam; CamInfo.TableType := _CamData.aType[_s]; CamInfo.Periodic := _CamData.aPeriodic[_s];
            CamInfo.NumberOfRows := _r; CamInfo.NumberOfColumns := 2;
            CamInfo.MasterCamStartPos := _CamData.aX[_s, 0]; CamInfo.SlaveCamStartPos := _CamData.aY[_s, 0];
            _p := _CamData.aX[_s, _r - 1] - _CamData.aX[_s, 0];
            CamInfo.RawMasterPeriod := _p; CamInfo.RawSlaveStroke := _CamData.aY[_s, _r - 1] - _CamData.aY[_s, 0];
            CamInfo.MasterAxisCouplingPos := Slave._fCamM0; CamInfo.SlaveAxisCouplingPos := Slave._fCamS0;
            CamInfo.MasterOffset := Slave._fCamMO; CamInfo.SlaveOffset := Slave._fCamSO; CamInfo.MasterScaling := Slave._fCamMS; CamInfo.SlaveScaling := Slave._fCamSS;
            CamInfo.ActualMasterAxisPos := _m; CamInfo.ActualMasterCamPos := (_m - Slave._fCamMO) / Slave._fCamMS;
            CamInfo.ActualSlaveCamPos := _CamAt(_s, CamInfo.ActualMasterCamPos); CamInfo.ActualSlaveAxisPos := CamInfo.ActualSlaveCamPos * Slave._fCamSS + Slave._fCamSO;
            CamInfo.CamTableQueued := Slave._nCamQ <> 0; CamInfo.CamExchangeCamTableID := Slave._nCamQ;
            CamInfo.CamExchangeActivationMode := Slave._nCamQMode; CamInfo.CamExchangeActivationPos := Slave._fCamQAt;
        END_IF
    END_IF
ELSIF NOT Execute THEN Done := FALSE; Error := FALSE; ErrorID := 0; END_IF
_e := Execute;
