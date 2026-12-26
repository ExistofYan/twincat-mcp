//== DUT PlcTaskSystemInfo
TYPE PlcTaskSystemInfo :
STRUCT
    ObjId : OTCID;
    CycleTime : UDINT;
    Priority : UINT;
    AdsPort : UINT;
    CycleCount : UDINT;
    DcTaskTime : LINT;
    LastExecTime : UDINT;
    FirstCycle : BOOL;
    CycleTimeExceeded : BOOL;
    InCallAfterOutputUpdate : BOOL;
    RTViolation : BOOL;
END_STRUCT
END_TYPE
//--

//== GVL TwinCAT_SystemInfoVarList
VAR_GLOBAL
    _AppInfo : PlcAppSystemInfo;
    _TaskInfo : ARRAY[1..20] OF PlcTaskSystemInfo;
END_VAR
//--

//== FB GETCURTASKINDEX
FUNCTION_BLOCK GETCURTASKINDEX
VAR_OUTPUT
    index : BYTE;
END_VAR
//--
index := 1;
