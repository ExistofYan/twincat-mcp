# 其他主题：该用哪个工具，哪些还没有

file 参数可以是 .sln 或 .tsproj；下表除注明外都是级别 1，不启动 XAE，证据是 SOURCE_ONLY。

目录：一 按工程树查 · 二 代码模板 · 三 事件和报警 · 四 Scope · 五 库 · 六 梯形图 · 七 没有工具的主题

## 一、按工程树查
| 节点 | 看 | 改 |
|---|---|---|
| SYSTEM | tc_system_read（TcCOM、授权、变体、事件类）、tc_license_info | tc_event_class；变体 tc_variant（级别 2）；任务和实时用 tc_task_set、tc_realtime（级别 2） |
| MOTION | nc_read（参数、链接、问题）、mc_reference、mc_check | 整个工程一次做完用 motion_project（级别 2）；分步：motion_template；nc_add_axis、xae_set_values、nc_axis_link（级别 2）。见 motion.md |
| PLC | plc_overview、plc_read、visu_read、plc_graphic_read | plc_change、visu_write、visu_edit、plc_project_settings |
| SAFETY | safety_read | 没有，也不会提供 |
| C++ | cpp_read（源码、类、函数、模块描述）；tc_system_read 列出模块 | cpp_edit、cpp_file、cpp_module（见 cpp.md）；cpp_project、tc_module（级别 2） |
| ANALYTICS | tc_system_read 列出工程 | tc_analytics（级别 2） |
| VISION | tc_system_read 只列出工程 | 没有 |
| I/O | io_read（加 box 看 PDO 和启动列表）、io_catalog、fieldbus_catalog | io_add、fieldbus_add、fieldbus_config、xae_link、xae_batch（级别 2） |

- nc_read 只列出工程里**改过**的参数，没列出的是默认值。它给出配置问题，不给调参建议；用户问增益该设多少时，说明由负责人根据设备决定。
- io_catalog 读这台电脑上的设备描述文件。查不到就请用户向厂商要 ESI 文件，不要编产品号。
- safety_read 列出安全组、功能块、FSoE 地址和看门狗时间。不要说安全工程“正确”或“合格”，要由有资格的安全工程师验证。

## 二、代码模板（plc_snippet，级别 0）
| 需要 | kind |
|---|---|
| NC 轴、齿轮、凸轮 | axis_control、gear_coupling、cam_coupling |
| 不经 NC 的驱动器 | csp_profile、cia402_enable；三种模式都要时用 motion_template(parts=["servo"]) |
| EtherCAT | coe_read、ec_diagnostics |
| 通信 | tcp_client、modbus_tcp_client、serial_line、mqtt_client、opcua_tags |
| 数据和文件 | json、csv_log、persistent_save、system_time |
| 工艺 | pid、analog_scale、step_sequence、blink |
| 联锁、报警、记录 | start_permit、alarm_list、signal_capture、record_batch、csv_rotate、store_forward、byte_frame |
| 事件、测试 | event_message、unit_test |

返回里有 declaration、implementation、libraries、licence 和用法。步骤：取模板 → 把 libraries 逐个 plc_library(project, action="add", name=…) → 一次 plc_change 写入 → 编译。有 licence 时告诉用户要买哪个授权。pid 模板的参数留给用户填，不要替用户定。

## 三、事件和报警文字
1. tc_event_class(file, name="MachineEvents", events=[{"id": 1, "name": "DoorOpen", "text": "门 {0} 打开", "severity": "Error"}])
2. plc_snippet(kind="event_message") → 代码里用 TC_EVENTS.MachineEvents.DoorOpen。
返回 IN_USE 说明这个事件类被别处按编号引用，请用户在 XAE 的 Type System 里改。

## 四、Scope
scope_create(project, name="Motor", charts=[{"name": "速度", "signals": [{"symbol": "MAIN.fSpeed"}]}]) 生成 .tcscopex；录制用 scope_record（级别 3），或由用户在 Scope View 里按记录。变量要是数值或 BOOL；返回 CHECK_FAILED 时按 problems 改。scope_create 本身不会开始记录，也不会连接控制器。给已有的 Scope 工程加曲线：scope_edit(file, project, charts=[{"name": "速度", "signals": [{"symbol": "MAIN.fSet"}]}])，图表名已有就往里加，没有就新建；rename 给图表改名。原有曲线不变。只想马上看几个数时，级别 3 用 ads_sample。

## 五、库
plc_library_search(name="MC_GearIn") 告诉你在哪个库；plc_library_search(library="Tc2_MC2") 列出库内容。source 为 bundled_index 表示只在内置目录里找到，本机不一定装了，用 plc_libraries_installed（级别 2）确认。固定版本用 plc_library_lock（级别 2）。用户给了 .library 文件要安装：plc_library_install（级别 2，桌面确认）。

## 六、梯形图和功能块图
plc_graphic_read(file) 返回每个网络的等价表达式。用户要改成 ST 时：把读到的逻辑写成新的 ST 对象，用 st_test 比对关键情况，再让用户决定是否替换。SFC 返回步骤、动作、转换条件、分支和跳转；CFC 按执行顺序返回调用和赋值。

## 七、没有工具的主题（直接告诉用户）
CANopen 的 PDO 映射和 SDO 启动列表、EtherCAT 从站的 DC 设置、C++ 驱动发布和签名、TwinCAT Vision、Analytics Workbench 工程、TwinCAT HMI（TE2000）、CNC 和机器人组态、安全工程修改、图形语言修改、Scope 自带的触发器。可以帮用户写 PLC 侧的 ST 代码，配置部分请用户在 XAE 中做。
