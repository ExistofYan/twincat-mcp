# PLC 代码：修改、编译、纠错、测试

目录：一 plc_change · 二 plc_autofix 的结果 · 三 st_test 测试文件 · 四 ST 写法约定 · 五 模板 · 六 工作副本

## 一、plc_change
```json
{"project": "DemoMachine/DemoMachine.sln",
 "changes": [
  {"op": "write", "kind": "FUNCTION_BLOCK", "name": "FB_Conveyor",
   "variables": [{"name": "bRun", "type": "BOOL", "scope": "VAR_INPUT"},
                 {"name": "nSpeed", "type": "INT", "scope": "VAR_OUTPUT"}],
   "implementation": "IF bRun THEN\n    nSpeed := 100;\nELSE\n    nSpeed := 0;\nEND_IF"},
  {"op": "update", "name": "MAIN",
   "declaration": "PROGRAM MAIN\nVAR\n    fbConveyor : FB_Conveyor;\nEND_VAR\n",
   "implementation": "fbConveyor(bRun := TRUE);"}]}
```
这个例子的 update 会把 MAIN 整段换掉。真实工程只改几行时用 patch：
```json
{"op": "patch", "name": "MAIN", "edits": [
  {"op": "replace", "old": "nCount := nCount + 1;", "new": "nCount := nCount + nStep;"},
  {"op": "var", "text": "nStep : INT := 1; // 步长"}]}
```
edits 的写法（plc_edit(file, edits) 相同，但不编译；dry_run=true 只看差异）：
| op | 必填 | 说明 |
|---|---|---|
| replace | old、new | old 必须与代码一字不差，可以多行；出现多次时多写几行，或给 count |
| lines | start、end、new | 换掉这些行，new 为空就是删除；加 expect（这些行现在的内容）可防止改错位置 |
| insert | text，加 line 或 anchor | 默认插在后面，where="before" 插在前面 |
| var | text | 加到变量区末尾，scope 默认 VAR；没有这个变量区会新建；重名会拒绝 |
| append | text | 加在末尾 |
- 默认改实现；改声明给 part="declaration"（var 不用给）。
- 行号都指修改前的行号，前面的修改不会让后面的行号错位。行号是该声明或该实现内部的行号，从 1 开始，与 plc_read 返回的文字一致。
- 有一处不符就全部不写。OBJECT_NOT_FOUND 看 closest，AMBIGUOUS 看 lines，CONFLICT 看 current，按实际文字改好后重发。

| op | 必填 | 说明 |
|---|---|---|
| write | kind, name | 新建。已存在返回 OBJECT_EXISTS；只改一部分用 update；要整个覆盖先问用户，再给 overwrite=true |
| update | name 或 file | 整段替换 declaration 和/或 implementation，没给的那段不变。member 指定方法或属性，accessor 指定 Get / Set |
| patch | name 或 file，edits | 只改几行，见下。member、accessor 同 update |
| add_member | file, kind, name | kind 为 METHOD、ACTION、PROPERTY、TRANSITION。file 是所属对象的文件，可以写 projects 路径，会自动换成副本。PROPERTY 必须给 declaration，implementation 是 Get，set_implementation 是 Set |
| remove | name 或 file | 从工程移除，文件移到 workspace/_trash |

- 带 Set 的属性：plc_change 的 add_member 加 set_implementation，或单步 plc_add_member(file, kind="PROPERTY", name="P_Speed", declaration="PROPERTY P_Speed : LREAL", implementation="P_Speed := fSpeed;", set_implementation="fSpeed := P_Speed;")。没有 Set 的属性不能再用 update 补 Set。
- 最多 20 项，按顺序执行。某项失败会停下，返回 failed_index 和已完成的 applied。前面的已经写入，修正后只重发剩下的，不要全部重发。
- build=false 只改不编译。new_copy=true 强制新建副本；默认复用同一工程最近的副本。
- variables：name 必填；type、scope（VAR_INPUT、VAR_OUTPUT、VAR_IN_OUT、VAR、VAR_TEMP、VAR_STAT、"VAR CONSTANT"、VAR_GLOBAL，默认 VAR）、init、comment、at（"%I*"、"%Q*"）。
  - ENUM 的成员：[{"name":"Idle","init":0},{"name":"Run","init":10}]，另给 base_type="INT"。
  - STRUCT 的成员不写 scope。FUNCTION 给 return_type。
- kind：PROGRAM、FUNCTION_BLOCK、FUNCTION、GVL、STRUCT、ENUM、UNION、ALIAS、INTERFACE、PARAMETER_LIST（库参数列表，变量都是常量，引用这个库的工程可以改初值）。
- 接口的属性用 plc_add_member 的 accessors="get"、"set" 或 "both"，接口里不写实现。
- TRANSITION 是 SFC 的转换条件，implementation 只写一个 BOOL 表达式，如 "bStart AND NOT bError"。它的文件格式还没有用真实 XAE 核对过，写完要编译。
- FBD、LD、SFC 不能按文本修改，返回 UNSUPPORTED 时请用户在 XAE 中改。

返回里要看的：workspace（副本位置）、files（相对原件的增减行数）、build.verdict、build.verdict_reason、build.evidence、build.items、build.static_hints、build.load_mode。

| verdict | 意思 | 下一步 |
|---|---|---|
| SUCCESS | 本次编译输出确认成功 | 测逻辑或汇报 |
| FAILED | 有错误 | plc_autofix 或手工改 |
| UNKNOWN | 没读到编译输出，或有跳过的工程 | xae_build(clean=true) 一次，仍不行就告诉用户 |
| NOT_RUN | 全部工程被跳过 | 请用户确认解决方案配置里 PLC 工程勾选了编译 |

## 二、plc_autofix 的结果
common_fixes 是编译之前一次改好的通病，列出文件、处数和原因；其余错误在 rounds 里。
会自动改：唯一相近的拼写（变量、类型、成员）、缺 GVL 前缀、缺分号、恢复被删掉的声明和被改掉的类型、无损的类型转换。
不会改：意图不唯一、会丢数据的转换、业务逻辑、库版本。

| status | 意思 | 怎么回答 |
|---|---|---|
| CLEAN | 本来就没有错误 | 说明没有修改 |
| FIXED | 改好并重新编译通过 | 逐条说改了什么（rounds 里的 fixes），给出 diff 要点 |
| STOPPED | 剩下的错误需要人决定，或到了轮数上限 | 把 stopped_on 的 error、why、options 列给用户选 |
| LOGIC_FAILED | 编译通过，冻结的测试不通过 | 给出失败的期望值和实际值；不改测试 |
| TEST_NOT_RUN | 测试没能运行 | 说明原因 |
| UNKNOWN / NOT_RUN | 编译没有结论 | 按上表处理 verdict |
| BLOCKED | XAE 忙、关闭或出错 | 看 reason 里的错误码，查 errors.md |
| CONFLICT | 文件或测试在过程中被别人改了 | 保留人工修改，问用户后再运行 |

- 用户同意加标准库后再给 allow_library=true。
- 只写在副本里，可以用 workspace_undo 撤销。报告在返回的 report 路径。
- engine="offline" 的 FIXED 也只是 MOCK，要说“离线检查器已没有错误，还没有用 TwinCAT 编译”。
- 离线检查器不认识全部库符号，例如 Tc2_MC2 的 MC_DefaultHoming、MC_Negative_Direction 会被报成“没有声明”。这类 MC_ 开头的名字先看库有没有引用，再以 XAE 编译为准，不要据此新建变量或改代码。
- 返回 CUSTOM_BUILD_EVENT：工程带自定义编译命令，会在本机执行程序。把 events 给用户看，由用户决定，不要自动编译。

## 三、st_test 测试文件
两种给法：直接 st_test(project, fb="FB_Conveyor", cases=[…])，加 save_as 存成文件；或用工程文件夹里已有的 .json（test="Line1/tests/axis_cases.json"），st_test 不改它。要自动记录现有行为用 st_test_generate（见 plc-tools.md）。
```json
{"fb": "FB_Conveyor", "cycle_ms": 10,
 "cases": [
  {"id": "01", "title": "启动后有速度",
   "steps": [
    {"set": {"bRun": false}, "cycles": 1, "expect": {"nSpeed": 0}},
    {"set": {"bRun": true}, "cycles": 1, "expect": {"nSpeed": 100}}]},
  {"id": "02", "title": "停止后归零", "continue": true,
   "steps": [{"set": {"bRun": false}, "cycles": 1, "expect": {"nSpeed": 0}}]}]}
```
- fb 是要测的功能块；测程序时不写 fb，写 "program": "MAIN"，变量用全名如 GVL_IO.bStart。
- set 写输入，cycles 是运行几个周期，expect 在周期之后比对。变量可以写到成员和数组元素：Sample.Speed、arr[3]。
- 每个用例默认从上电状态开始；"continue": true 接着上一个用例。
- 小数默认必须几乎相等，需要误差时在该步加 "tolerance": 0.01。枚举可以写成员名。TIME 写毫秒整数或 "T#1s500ms"，日期写 "DT#2026-12-31-23:59:59"。
- 模拟反馈卡住：步骤里加 "stuck": {"变量": 值}，这几个周期内变量一直保持该值。
- 要看过程：record=["变量", …] 每周期记录一行，存成 CSV，可用 signal_analyze 分析。
- 共用体、按字节指针、不同类型之间的 MEMCPY、条件编译（{IF defined (…)}）都能仿真。
- 同时测多个实例，在步骤里加 "instance": "A"。
- 支持标准定时器、计数器、边沿和触发器，字符串函数，以及继承、接口、指针、__NEW 等语法，范围见 plc-tools.md 第十节。用到运动库、ADS 等无法模拟的内容时，该用例是 NOT_RUN，不算通过。
- 值得写的用例：上电第一周期、上升沿只算一次、边界值（刚好等于、差一点）、复位、超时、计数上限。
- 期望值来自需求，不是从当前代码的输出抄来的。

## 四、ST 写法约定
先看现有代码的风格，照着写。没有风格时：FB_ F_ E_ ST_ GVL_ I_；变量 b n f s t fb st e。

**数据类型是最常见的编译错误来源：**
- 位置、脉冲、编码器计数用 DINT（范围更大用 LINT）；计数器用 UDINT 或 DINT；INT 只用于确定不超过 ±32767 的值。
- 速度、加速度、比例等中间量用 LREAL；写回整数要显式转换：nPos := LREAL_TO_DINT(fPos);
- 大类型不能直接赋给小类型（DINT → INT），浮点不能直接赋给整数，都会报 Cannot convert type。
- 转换函数要对上源类型：DINT 用 DINT_TO_LREAL，不是 INT_TO_LREAL。
- 带类型的常数：UDINT#1、DINT#33554432。

**逻辑：**
- 功能块实例（尤其 TON、R_TRIG）每个周期都要调用，不要放进可能不执行的 IF 里。
- CASE 写 ELSE；除法先判断除数；浮点不用 = 比较；数组下标先判断范围。
- GVL 带 qualified_only 时写 GVL_名.变量。
- 动设备的代码要有使能条件、超时和故障出口。保护阈值用用户给的值，没给就标“待确定”。

## 五、模板 plc_snippet
| kind | 默认名 | 需要的库 | 用途 |
|---|---|---|---|
| axis_control | FB_AxisControl | Tc2_MC2 | NC 轴使能、回零、定位、点动、停止；要全部 MC 指令和画面用 motion_template |
| csp_profile | FB_CspProfile | 无 | 不经 NC，按周期输出 CSP 目标位置 |
| cia402_enable | FB_Cia402Enable | 无 | 驱动器使能状态机（0x6040 / 0x6041） |
| blink | FB_Blink | 无 | 闪烁 |

其余 36 个用 plc_snippet() 列出，3.4 新增的 18 个见 plc-tools.md 第八节。

把返回的 kind、name、declaration、implementation 原样放进 plc_change 的 write。libraries 不为空时先 plc_library 添加。模板返回 compiled=false，要经过编译才算数。
只要草稿、不写文件时用 plc_generate_template。

## 六、工作副本
- 修改都在 workspace/工程名_日期_时间/ 里，路径以 workspace/ 开头。
- 一次工具调用是历史里的一步，保留最近 50 步。XAE 自己保存的配置（IO、轴）不在这个历史里。
- workspace_writeback 默认只预览。apply=true 要求该副本 0 错误编译，离线机弹窗，原文件备份到 output\backups。
- skip_build_check=true 只在用户知道没有编译过、仍明确要求时使用。
- 不要的副本用 workspace_delete，会移到 _trash，不是真删除。
