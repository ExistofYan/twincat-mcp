# 工程配置参考（级别 2，只改工作区里的工程，改完自动保存）

子类型编号和树路径来自 TwinCAT 3 自动化接口的常见用法，不同版本可能不同，**以 xae_tree / xae_item_xml 实际看到的为准**。这里的配置只写进工程文件；没有激活之前，不影响运行时。

## 工程树根节点
| 路径 | 内容 |
|---|---|
| TIPC | PLC（TIPC^PLC1；工程节点 TIPC^PLC1^PLC1 Project；实例 TIPC^PLC1^PLC1 Instance） |
| TIRT | 实时任务（TIRT^PlcTask） |
| TIRS | 实时设置 |
| TIRC | 实时配置 |
| TINC | NC 运动（TINC^NC-Task 1 SAF^Axes^Axis 1，任务名以 xae_tree 为准） |
| TIID | IO 设备（TIID^Device 1 (EtherCAT)^Term 1 (EK1100)） |
| TIRR | 路由 |
| TIXC | C++ 工程 |
| TIRC^TcCOM Objects | TcCOM 对象 |
| TIAN | Analytics |
| TISC | TwinSAFE，只读 |

找节点：xae_tree(path="TIID", depth=2) 逐级展开，不要猜名字。

## 常用子类型（xae_add_item 的 subtype）
| 新建什么 | parent | subtype | info |
|---|---|---|---|
| 实时任务 | TIRT | 1（带过程映像为 0） | 直接用 tc_task_set(create=true) |
| NC 任务 | TINC | 1 | |
| NC 轴（标准） | TINC^NC 任务名^Axes | 1 | |
| EtherCAT 主站 | TIID | 111 | |
| EtherCAT 端子、驱动器 | 主站或耦合器路径 | 9099 | 型号，如 EK1100-0000-0017 |

其他总线、C++、TcCOM、变体见 fieldbus.md。多个节点或链接用一次 xae_batch。
优先用封装好的 nc_add_axis、io_add，它们会自己确认实际节点名。

## 改节点参数
1. xae_item_xml(path="TIRT^PlcTask") 看有哪些元素。
2. xae_set_values(path="TIRT^PlcTask", values={"TaskDef/Priority": 20})：只改给出的值，并读回核对。
3. 结构复杂、上面做不到时才用 xae_set_item_xml，只写要改的部分。
任务的周期、优先级、自动启动、核心直接用 tc_task_set。core 从 0 开始，要先在 tc_realtime 里启用，否则返回 NOT_APPLIED。

## 变量路径（xae_link 用）
- PLC 输入：TIPC^PLC1^PLC1 Instance^PlcTask Inputs^MAIN.bStart（变量声明为 AT %I*）
- PLC 输出：TIPC^PLC1^PLC1 Instance^PlcTask Outputs^MAIN.nControlWord（AT %Q*）
- 端子通道：TIID^Device 1 (EtherCAT)^Term 2 (EL1008)^Channel 1^Input
- 驱动器 PDO：主站下的驱动器^PDO 名^条目名（Control word、Target position、Status word、Position actual value）
PLC 变量要先编译一次才会出现在树里。链接后用 xae_mapping(filter="MAIN") 核对。

链接失败时返回 path_problems：exists_up_to 是路径存在到哪一级，did_you_mean 是最接近的变量。只差大小写或“.”与“^”时会自动更正，并在 corrected_paths 里说明；名称不同时不会替你猜。
取消链接：xae_link(a, b, unlink=true)；不给 b 就取消 a 的全部链接，removed 列出取消了哪些。

## 整个工程的链接：导出、比较、恢复、清除
xae_mapping_file 把全部链接存成文件，放在副本的 _export 文件夹。
1. 换硬件、重建 IO 树或批量改名之前：action="export"。
2. 改完后：action="compare", file=… 看哪些链接丢了；这一步不改工程。
3. action="import", file=…：只补上缺少的链接，读回核对。not_added 是没有建立的，多半是变量改了名，按 path_problems 用 xae_link 补。导入时如果有原来的链接消失，会放弃导入并恢复工程。
4. action="clear" 清除全部链接，先自动备份，返回 backup。清除前问用户。
TwinSAFE 链接不导出、不导入；工程里有 TwinSAFE 链接时不执行 clear。

## 流程一：NC 轴 + PLC 控制（推荐）
要完整工程用 motion_project 一次做完；只要指令、画面和曲线用 motion_template，见 references/motion.md。下面是只要一个简单功能块时的做法。
1. plc_library(project, action="add", name="Tc2_MC2")
2. plc_snippet(kind="axis_control") → plc_change 写入 FB_AxisControl；MAIN 声明 axis1 : AXIS_REF; fbAxis1 : FB_AxisControl; 每周期调用 fbAxis1(Axis := axis1, bEnable := …)
3. io_add 加 EtherCAT 主站和驱动器
4. nc_add_axis(name="Axis 1")
5. 用轴的路径 xae_item_xml(path) 看结构 → xae_set_values 设换算系数、最大速度等。数值要来自用户或手册
6. 编译一次后链接：nc_axis_link(axis="Axis 1", plc_variable="MAIN.axis1", drive="TIID^…")，会读回核对；没有接上时请用户在 XAE 的轴 Settings 页用 Link To I/O 和 Link To PLC 完成
7. plc_change 或 xae_build 编译到 SUCCESS
8. 交付差异和检查清单，由现场工程师激活

## 流程二：CSP 直接给驱动器位置（不经 NC）
1. plc_snippet(kind="cia402_enable") 和 plc_snippet(kind="csp_profile") → 一次 plc_change 写入两个功能块
2. MAIN 声明：bRun : BOOL; fTarget : LREAL; fbEnable : FB_Cia402Enable; fbCsp : FB_CspProfile; nStatusWord AT %I* : UINT; nActPos AT %I* : DINT; nControlWord AT %Q* : UINT; nTargetPos AT %Q* : DINT;
3. 每周期：
```
fbEnable(bEnable := bRun, nStatusWord := nStatusWord);
nControlWord := fbEnable.nControlWord;
fbCsp(bEnable := fbEnable.bOperational, nActPosition := nActPos, fTarget := fTarget, fCycle := 0.01);
nTargetPos := fbCsp.nSetPosition;
```
4. fCycle 必须等于任务周期（秒）。用 tc_task_set 改周期时同步改。
5. 编译后把四个变量链接到驱动器 PDO：0x6041 状态字、0x6064 实际位置、0x6040 控制字、0x607A 目标位置。
6. 驱动器模式 0x6060 = 8（CSP）在驱动器的 Startup 里设，请用户在 XAE 中确认。
7. 分辨率按手册换算，例如 24 位编码器一圈 16777216 脉冲。fVmax、fAcc 的单位是脉冲/s、脉冲/s²，默认值只是示例。

## 目标平台
tc_project_options() 读取；tc_project_options(platform="x64") 设置。平台要和目标机的 Windows 与运行时一致，不确定就问用户。改后要 xae_build(clean=true)。

## IO
- 手动加：io_add(kind="ethercat_master", name="Device 1 (EtherCAT)") → io_add(kind="box", name="Term 1 (EK1100)", parent="TIID^Device 1 (EtherCAT)", product="EK1100-0000-0017")。
- 插入位置：before 写同一父节点下已有节点的名称。返回 placed=false 表示 XAE 自己排了序。
- 型号写成 EL1008-latest，会从本机设备描述里取最新版本，product 返回实际用的版本；客户有指定版本时按指定的写。
- 扫描现场设备用 io_scan，要用 start.bat 启动（见 fieldbus.md）。不能扫描时让用户给拓扑清单或已有的 .xti，手动加或 xae_import_item 导入；手动加的 IO 一样可以用 io_bind 绑定。
- 复用：xae_export_item(path, file_name)，IO 和轴导出 .xti，PLC 导出 .tpzip；再 xae_import_item(parent, file)。

## 其它
- 实时核心：tc_realtime(action="get") 看，action="set" 只改工程。apply_to_target=true 会写目标机，离线模式下拒绝。
- PLCopen XML：plc_export_plcopen(file_name, selection="POUs.MAIN") / plc_import_plcopen(file, on_conflict="stop")。先用 stop 看有没有同名对象（OBJECT_EXISTS 会列出来），再由用户选 replace（覆盖）、rename 或 skip。
- 安装库文件：plc_library_install(file="workspace/X/My.library")，离线机弹窗确认，默认不覆盖同版本。plc_libraries_installed 的 repositories 列出仓库。本服务不卸载库，也不改仓库设置。
- 独立文件：tc_project_options(path="TIID^Device 1 (EtherCAT)", own_file=true) 把节点存到单独的文件，多人用版本管理时冲突更少；不给 own_file 只读取。
- 只清理：xae_build(clean_only=true)。清理后没有编译结论，要再编译。
- 存成库：plc_save_library(file_name)；install=true 会改变本机库仓库，需要弹窗确认。
- 目标：xae_set_target(netid="local")；离线模式下不能指向其它设备。

## 不能自动完成的
- 生成 7 天试用许可证（要在 XAE 中输入验证码）
- 驱动器内部参数整定（要厂家软件，由工程师做）
- 添加远程 ADS 路由（要对方机器的账号密码，由用户在 XAE 中做）
