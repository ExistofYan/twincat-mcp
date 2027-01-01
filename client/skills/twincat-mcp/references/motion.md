# 电机控制：MC 指令、CSP/CSV/CST、画面、Scope

用户说“控制电机、伺服、轴、使能、定位、MC 指令、CSP、CSV、CST、位置指令和位置反馈曲线”时读这份。

## 两种方式，先选一种
| | NC 方式（推荐） | 直接方式（不经 NC） |
|---|---|---|
| 谁算轨迹和位置环 | TwinCAT NC | PLC 算给定，驱动器闭环 |
| 指令 | 全部 MC_ 指令（Tc2_MC2） | CiA402 控制字、状态字、目标值 |
| CSP、CSV | MC_WriteDriveOperationMode | 0x6060 = 8、9 |
| CST | MC_TorqueControl（TwinCAT 3.1.4024 以上） | 0x6060 = 10 |
| motion_template 的部分 | nc、couple、demo | servo（带仿真电机，没有硬件也能看） |
同一台驱动器只能用一种。用户没说就用 NC；要求对比或没有硬件演示时可以两种都生成，但驱动器只链接一种。

## 最快的做法：motion_project（级别 2）
一次调用完成下面“分步流程”的全部内容，检查一项不少：任务周期 → 模板 → 源码、MC 引脚和画面检查 → 离线测试 → 编译 → 主站和驱动器 → NC 轴和绑定 → 轴参数 → TargetVisu → 清理后重新编译 → 读回链接。
- name 新建工程，或 project 给工作副本的 .sln。已有工程不给 cycle_ms 就不改周期。
- axes：每根轴 {name, drive, drive_type, channel, settings, motor}。不给 drive 是仿真轴。io：要新建的耦合器和驱动器，按顺序，parent 可写前面 io 里的名称；同名的已存在就沿用。
- settings：[{"node":"Enc","values":{"元素路径":值}}]，元素名必须先用 xae_item_xml 看过，数值来自手册。第一次不知道元素名就先不给，做完再用 xae_set_values 写，然后 xae_build。
- 用 job 提交，直接调用可能因为编译时间长而超时。
- 不通过会停在那一步，返回 failed_step、steps（每步用时）和原因。改正后用 project=…、其余参数不变再调用，已建好的会沿用，没有改过的检查、测试和第一次编译不重做；最后的清理重编和读回每次都做。用 job 时用原来的 request_key 加 retry=true。
- 确定前面没问题、只想从某步往后做：start_at=build、hardware、bind、screen 或 final。源码改过就不要用 start_at，否则会跳过离线检查。
- 新增一根轴时，程序要重新生成：加 overwrite=true，会覆盖模板对象里手工改过的内容，先问用户。
- 返回的 todo 是还没做的事，原样告诉用户；evidence=MOCK 表示模拟环境。

## PLC 直接控制驱动器：servo_project（级别 2）
不经 NC，PLC 任务 1 ms，直接读写驱动器的 PDO。一次做完新建工程、扫描、补 PDO、程序、画面、测试、编译、链接，见 SKILL.md 流程 P 第 0 条。
- 生成：GVL_Pdo（每根轴的过程数据，变量名末尾是轴号）、GVL_Drive（指令 stCmdN、参数 stParN、状态 stStateN、设置 stSetupN、SDO）、PRG_ServoAxes、PRG_Servo（由 MAIN 调用），画面 Visu_ServoMain、Visu_ServoN、Visu_ServoPdo、Visu_ServoSdo，曲线 Scope_ServoN，测试 tests/servo402.json。
- 需要的对象：6040、6041、6060、6061 和按模式的 607A、60FF、6071、6064、606C、6077。只查和补 PDO 用 pdo_setup（先 dry_run）。要 CST 时三种都查，因为停止时用 CSV 减速。
- 每根轴从仿真电机起步。bScaleChecked 没有确认就不能关掉仿真使能。每度脉冲数、限值取自手册或用户，不编。
- SDO 写入要先允许、轴要断开使能；限值、增益、保存参数、固件、PDO 对象被程序拒绝，不要绕过。
- 同一台驱动器已经接在 NC 轴上时返回 IN_USE：两种方式只选一种。
- 换 modes、axes 或重新生成用 overwrite=true，会覆盖 GVL_Drive 里改过的参数，先告诉用户。

## 接真实电机：drive_info → drive_setup（级别 2）→ 现场的人使能
drive 就是驱动器：NC 轴每个周期给目标位置，驱动器控制电机电流去跟随，再送回编码器位置。NC 轴和驱动器之间要配三样：链接、标度、工作模式。
1. drive_info(project)：驱动器是哪一类、几个通道、CSP/CSV 能不能用、接在哪根轴、todo 里是还差的事。用户问“drive 是什么”先用它再解释。
2. 向用户要四个数，缺一个都不要猜：
   | 字段 | 从哪里来 |
   |---|---|
   | counts_per_motor_rev | 驱动器手册或 0x608F；20 位编码器是 1048576，不是 20 |
   | gear_ratio | 减速机铭牌，电机转数 / 输出转数；不是整数时再给 gear_output_turns |
   | units_per_output_rev | 旋转轴 360，丝杠填导程 |
   | motor_max_rpm | 电机铭牌和驱动器限制中较小的 |
3. drive_setup(axis="Axis 1", drive="TIID^…^Drive 1", plc_variable="GVL_Axis.stAxis1", motor={…}, dry_run=true)，把 calculation 给用户核对，再去掉 dry_run。
   例：20 位编码器、减速比 101、旋转轴、3000 rpm → 标度 360 / 105906176，电机一圈 3.564356°，最大 178.217822°/s。
   - 可选：max_velocity、jog_fast、jog_slow、acceleration、deceleration、jerk、soft_min 和 soft_max、invert、mode（默认 CSP）。用户没给就不写，速度除外：超过新最大速度的点动速度会自动降下来。
   - 驱动器类型自动识别；认不出时看手册给 interface。
   - result：CONFIGURED 全部读回一致；INCOMPLETE 看 todo；PARTIAL 有没生效的，看 problems，不能说配好了。
   - 参数要在链接之后写，本工具已经按这个顺序做。手动做时也要先链接再写标度。
4. xae_build。激活用运行命令（runtime.md），使能和第一次转动只由现场的人做。把 on_site 按顺序原样给用户：第一条是不使能时手转一圈，核对位置变化的数字。
5. 现场上电后，级别 3 用 drive_status(slave=1001, counts_per_motor_rev=…)：只读状态字、模式、故障码，核对标度。scaling_matches=false 时不要使能。
增益、跟随误差上限、抱闸、转矩限制只报告现状，不建议数值，不改。倍福驱动器的电机型号在 Drive Manager 2（TE5950）里选；第三方驱动器用厂家软件。
在 motion_project 里可以给 axes=[{drive, motor:{…}}]，一次建好并配好；motor 不对会在建工程之前就停下。

## 分步流程
1. 工程：用户的工程用 project_checkout；没有工程就 tc_new_project（级别 2）。
2. motion_template(project="workspace/…/X.sln", axes=1)。默认全部部分：nc、demo、servo、visu、scope、test；axes=2 时再加 couple。先 dry_run=true 可以看清单。
   - 自动加 Tc2_Standard、Tc2_System、Tc2_MC2，在 MAIN 末尾加一行 PRG_Motion();
   - 同名对象已存在返回 OBJECT_EXISTS。只有确认是以前由本工具生成的才加 overwrite=true。
3. mc_check(project)：引脚名、漏接 Axis、没调用的功能块；列出用到和没用到的 MC 指令。
4. st_test(project, test="workspace/…/tests/motion_nc.json") 和 motion_servo.json：离线仿真，证据是 MOCK。
5. visu_check、visu_preview(name="Visu_Axis1")。
6. 级别 2：xae_open → tc_task_set(task="PlcTask", cycle_ms=2) → xae_build，verdict 为 SUCCESS 才往下。
7. nc_add_axis(name="Axis 1")，再 io_add 加主站和驱动器（型号向用户要）。
8. nc_axis_link(axis="Axis 1", plc_variable="GVL_Axis.stAxis1", drive="TIID^…^Drive 1", drive_type="CANopen-DS402")
   - PLC 要先编译过，否则找不到变量。倍福 AX5000（SoE）给 drive_type="Sercos"，倍福伺服端子不给。没有硬件就不给 drive，轴按仿真轴运行。
   - 返回 plc_linked、drive_linked；PARTIAL 说明有一边没接上，看 not_linked 和 drive_note。
   - 只给 axis 可以查看现在接了什么。
9. 轴参数：接真实驱动器用 drive_setup，一次做完第 7–9 步。单独改用 xae_item_xml 看结构，xae_set_values 写。每圈单位、脉冲数、最大速度、软限位、跟随误差上限都向用户或手册要，不要编。
10. 再 xae_build，然后 xae_visu_create(kind="target_visu") 才能全屏显示画面。
11. 交付：对象清单、画面里能写的变量、还没做的事。激活、下载、使能由现场工程师做（规则 6）。

## 写 MC 代码的规则
- 引脚名、枚举名先查 mc_reference(name="MC_MoveAbsolute")，不凭记忆写。注意手册原文的拼写：MC_JOGMODE_CONTINOUS、MC_AXISSTATE_CONTINOUSMOTION 就是少一个 U。
- 每根轴一个 AXIS_REF，每周期先调用 Axis.ReadStatus()。功能块每周期都要调用，用 Execute 控制启动。
- 位置指令 Axis.NcToPlc.SetPos，位置反馈 ActPos，跟随误差 PosDiff；速度 SetVelo、ActVelo；转矩 SetTorque、ActTorque。
- MC_Halt 停下后能马上接新指令；MC_Stop 在 Execute 松开前锁住轴。
- 从轴解除耦合（MC_GearOut）后会保持当时的速度继续走，要再 MC_Halt。
- 用过 MC_TorqueControl 后，断开使能时驱动器可能仍在转矩模式。先切回 CSP 或 CSV 并读回确认，再使能。模板里已经这样做（bTorqueLock）。
- CoE 驱动器切换模式需要 PDO 里有 0x6060 和 0x6061；CSV 要 0x60FF，CST 要 0x6071，还要转矩和速度的反馈。没有映射时切换不会生效。
- 画面显示用的 STRING 用英文。STRING 里的汉字在画面上可能乱码；控件上的固定文字可以用中文。

## 模板里有什么
| 对象 | 作用 |
|---|---|
| FB_NcAxisControl | 一根轴的全部指令，命令在 GVL_Motion.stCmd1，参数在 stPar1，状态在 stState1 |
| FB_NcCoupling、FB_NcDemo | 齿轮和相位；轴 1 自动演示（会运动） |
| FB_ServoCia402、FB_ServoEnable、FB_MotionProfile | 直接方式的三种模式、使能状态机、曲线；故障、跟随误差、超速、通信中断时切断使能 |
| FB_ServoSim | 仿真电机，只用于演示和测试。GVL_Motion.bSimulation=FALSE 才用实际驱动器 |
| Visu_Axis1、Visu_Axis1_State | 每条指令一个按钮，带完成、忙、中止、错误灯和错误号；全部参数和状态 |
| Visu_Couple、Visu_Drive | 耦合和演示；CSP/CSV/CST 直接控制 |
| Scope_Axis1.tcscopex、Scope_Drive.tcscopex | YT 图：位置指令与反馈在同一张图，另有跟随误差、速度、转矩 |

每条指令一个 ST_McCmd：写 bExecute 启动，读 bDone、bBusy、bAborted、bError、nErrorId。

## 直接方式接实际驱动器
把 GVL_Servo 的变量用 xae_link 逐个接到 PDO：0x6041、0x6064、0x606C、0x6077、0x6061、0x603F、WcState 和 0x6040、0x607A、0x60FF、0x6071、0x6060。ST_ServoPar 里每度脉冲数、速度单位倍数、速度和转矩上限必须按手册改。

## 离线仿真的范围
st_test 里的 NC 轴是简化模型：梯形速度、没有加加速度、没有真实驱动器和负载，位置反馈等于位置指令。能查指令逻辑、顺序、互锁、模式切换，不能查跟随误差、到位时间、转矩大小。
叠加运动、相位、探针、多主轴齿轮、凸轮（选表、耦合、解耦、换表、缩放、读表）都已有简化仿真。仍没有仿真的返回错误号 61166（16#EEEE）：默认回零、大部分参数号、部分叠加模式、连续探针、MC_ReinitializeEncoder、凸轮运动函数。这不是 TwinCAT 的错误号，说明要到真实 XAE 里试。

## 没有收录的指令
步进和自动整定类、MC_TableBasedPositionCompensation、MC_BacklashCompensation、MC_PositionCorrectionLimiter、MC_OverrideFilter、MC_SetEncoderScalingFactor、MC_WriteNcIoOutput 等少用指令。检查时不会误报，也不会检查引脚。凸轮用 plc_snippet(kind="cam_coupling")，引脚来自 TF5050 手册，还没有对照本机的库。
mc_reference(target="4024.53") 列出这个版本的库里没有的指令，例如 MC_ReadNcIoInput、MC_ReadStopInfo、MC_ReinitializeEncoder。mc_check 会指出放在 IF 里、不能保证每个周期调用的指令。
MC_ReadAxisComponents 和 MC_ExtSetPointGenFeedWithTorque 的引脚名在手册中不一致或没有逐项核对，用前请在 XAE 库管理器里看一眼。

## 说清楚没有验证的部分
模板和画面在真实 XAE 上编译过，手动补上 VisuDialogs 后是 0 错误。nc_axis_link 在 3.8 的真实运行中失败，3.9 已修，还没有复测；Scope 文件没有在真实环境打开过；没有接过真实驱动器。第一次用时先在测试工程里编译，再看画面和 Scope。
