# PLC 深入工具（3.4 新增）

目录：一 查功能和语法 · 二 查隐患和规范 · 三 重构（改名、对比、任务） · 四 变量、布局、文档 · 五 自动生成测试 · 六 属性 · 七 用文本编辑器改 · 八 新模板 · 九 图形语言 · 十 离线检查的范围

这些工具都离线运行，不启动 XAE，不连接设备，级别 1（plc_reference 是 0）。检查和仿真的证据是 MOCK，最终以 XAE 编译为准。

## 一、查功能和语法：plc_reference
- 用户问“TwinCAT 有没有某个功能”“这个运算符怎么用”“你能不能做”，先查它，不要凭记忆回答：plc_reference(query="__NEW")、plc_reference(query="掉电保持")。
- 不带参数返回 16 个类别和数量；area="attribute" 列出一类。
- 类别：type、literal、operator、statement、scope、pou、attribute、pragma、graphic、check、rule、menu、tree、automation、ads、product；标准库的功能块名也能查到在哪个库。
- 每条的 state：有工具 / 部分 / 没有 / 不做，tool 写明用哪个工具或为什么不做。照实转告，不要把“部分”说成“支持”。

## 二、查隐患和规范：plc_lint、plc_metrics
1. plc_lint(project) 默认只报容易出错的规则（除以 0、空指针、越界、多任务写同一变量、执行不到的代码、CASE 缺枚举值等）。编号与 TE1200 相同。
2. 代码审查时加 all=true；只查几条 rules=["SA0040","SA0039"]；命名规则要写 rules=["NAME"]。
3. plc_metrics(project) 给出最复杂的对象，用来决定先看哪里、先拆哪个。
4. 完整结果在返回的 report 里。回答时先说最可能出事的几条（文件、行号、为什么），不要把上百条全部列出。
5. plc_lint 是线索：没有报告不等于没有问题，也不等于 TE1200 不报告。装了 TE1200 且级别是 2 时，再用 plc_static_analysis。
6. 需要在运行时拦住除 0、越界、空指针：用 plc_snippet 的 check_* 模板（见八）。

## 三、重构
**改一个变量、成员、枚举值或方法的名字** → plc_rename_symbol(project="workspace/…", object="FB_Axis", name="bOld", new_name="bNew", dry_run=true) 先看会改哪些地方，再去掉 dry_run。
- 它按类型判断归属，同名的别的变量不动。不要用搜索替换代替它。
- 返回 UNCERTAIN：有几处判断不了归属。把位置给用户看；用户确认那几处不用改时才 force=true。
- 返回的 warnings 会提醒画面、IO 链接、HMI 里的名字要另改：画面用 visu_edit，链接先 xae_mapping_file 导出。
- 改对象（POU、DUT、GVL）自己的名字用 plc_rename_object。

**重构前后有没有改坏** → 改之前 st_test_generate，改之后 st_test 同一个文件，再 plc_compare(before="Line1/Line1.sln", after="workspace/…/Line1.sln")。
plc_compare 区分“只改注释或空格”和“逻辑改变”，并标出会影响调用方、掉电保持数据、内存布局的改动。交付前用它写改动说明。

**任务周期、优先级、调用顺序** → plc_task_file(project) 查看；plc_task_file(project, task="PlcTask", cycle_ms=2, calls=["MAIN","P_Io"]) 修改。calls 是整个列表，漏写的程序就不再执行。它改的是 PLC 工程里的 .TcTTO；系统任务仍用 tc_task_set（级别 2）。周期是设备行为，改之前先得到用户给的数值。

## 四、变量、布局、文档
| 用户要什么 | 调用 |
|---|---|
| 变量表、点表、给 HMI 或 OPC UA 的清单 | plc_symbols(project)，CSV 在返回的 file |
| 哪些变量掉电保持 / 有硬件地址 / 开放给 OPC UA | plc_symbols(project, filter="persistent" / "io" / "opcua") |
| 上位机结构体对不上、ADS 读出来错位 | plc_layout(project, type="ST_Data")，对照偏移和填充；x86 运行时加 pointer_bytes=4 |
| 写一份工程说明 | plc_doc(project, format="html")；缺注释的对象会单独列出，不要替用户编用途 |

## 五、自动生成测试：st_test_generate
- 改没有测试的旧代码前先用它：st_test_generate(project="workspace/…", fb="FB_Conveyor") 会逐个改变输入并记下现在的输出，写成 tests/FB_Conveyor.recorded.json。
- 期望值只代表“现在是这样”，不代表“正确”。对用户说“已固定现有行为”，不说“测试通过证明逻辑正确”。
- coverage 返回哪些行没有跑到；需要时按需求补写用例，再 st_test(…, coverage=true) 看剩下的。
- UNSUPPORTED：功能块用了运动、ADS、通信等不能模拟的功能块，或指向硬件。只能在 XAE 或设备上测。
- 有意改变行为后，旧文件会 FAIL。让用户确认新行为，再换一个 file 名重新生成，不要覆盖旧文件来换通过。

## 六、属性：plc_attribute
plc_attribute(file) 查看；action="set", name="pack_mode", value="1" 加在对象上；variable="nCount" 加在变量上。
名字不存在或不适合这种对象时会拒绝，用 plc_reference(area="attribute") 查正确名字。改 pack_mode 会改变内存布局，改完用 plc_layout 核对，并提醒用户上位机要同步。

## 七、用文本编辑器改：plc_text
plc_text(project, action="export") 每个对象导出成一个 .st 文件，适合给人看、做 Git 对比或大面积修改。改完 plc_text(project="workspace/…", action="import", dry_run=true) 看改动，再正式导入。导出后工程又变过、或标记行被破坏时会整批拒绝，此时重新导出。几行的小改动仍用 plc_change。

## 八、新模板 plc_snippet（共 47 个）
| kind | 用途 |
|---|---|
| check_bounds、check_div_dint / lint / real / lreal、check_range_signed / unsigned、check_lrange_signed / unsigned、check_pointer | TwinCAT 会自动调用的检查函数，名字固定，每个 PLC 工程一份 |
| state_machine | 带超时、故障出口的状态机 |
| alarm | 报警：延时、确认、复位 |
| ramp、lowpass、moving_average | 斜坡、低通、滑动平均 |
| ring_buffer、recipe | 环形缓冲、配方 |
| start_permit、alarm_list、signal_capture、record_batch、csv_rotate、store_forward、byte_frame | 4.0 新增：启动许可、报警列表、触发采集、分批记录、CSV 换文件、断线补传、字节流拆帧，说明见 diagnosis.md 第八节 |
| fb_lifecycle | FB_init、FB_reinit、FB_exit；返回里的 members 要逐个用 plc_change 的 add_member 加上 |

检查函数会改变出错时的行为（例如越界时改用边界值），并增加每次访问的时间。加之前告诉用户，由用户决定，不要顺手加进生产工程。

## 九、图形语言
plc_graphic_read(file) 现在能读 LD、FBD、SFC（步骤、动作、转换、分支、跳转）和 CFC（按执行顺序的调用和赋值）。都只读。要改就请用户在 XAE 中改，或经用户同意重写成 ST。

## 十、离线检查和仿真的范围
- plc_check、plc_autofix(engine="offline")、st_test 现在支持：继承、接口、方法、属性、SUPER^、THIS^、__NEW、__QUERYINTERFACE、__TRY、指针、引用、可变长数组、LINT/ULINT、日期时间、位访问、JMP。
- 不支持的（通信、ADS、ANY、__XADD、直接写硬件地址等）会明说 UNSUPPORTED 或 NOT_RUN，不会当作通过。逐项状态查 plc_reference。
- 共用体、按字节指针、条件编译从 4.0 起能仿真；运动指令用简化的轴模型，见 motion.md。
- 较大的工程第一次仿真要先翻译代码，约半秒；之后每个周期更快。
