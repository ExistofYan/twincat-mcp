# TwinCAT 官方功能 ↔ 本服务工具对照

依据：倍福 TE1000 Automation Interface 文档（最佳实践主题、ITcSysManager、ITcPlcIECProject 1–7、ITcPlcLibraryManager、路由、CPU 核心）与官方 ADS PowerShell 模块 TcXaeMgmt 的功能范围。级别：L0 基础，L1 工程/工作区，L2 XAE，L3 只读监视，L4 运行控制。

**L4 的功能在离线工程助手模式（默认）下不可用**，返回 OFFLINE_MODE。用 start.bat 启动并输入 CONTROL 时，只开放本机的运行命令和 io_scan。标“离线拒绝”的 L2 功能始终拒绝。

## 4.5 新增：IO 扫描绑定、C++ 编程
io_scan（L2，要输入 CONTROL：all、devices、boxes、compare）、io_bind（L2，把 IO 接到 PLC 变量和 NC 轴，读回核对）、cpp_program（L2，一次做完一个 C++ 周期模块）。激活时停在对话框会返回 XAE_DIALOG。用模拟的总线、XAE 和编译器测试过，待真机验证。

## 4.4 新增：驱动器配置
drive_info（L1，看驱动器是什么、差什么）、drive_setup（L2，识别、算标度、链接、写参数、读回）、drive_status（L3，只读现场状态并核对标度）。增益、监视限值、使能都不碰。用模拟的 XAE 测试过，待真机验证。

## 4.3 新增：TwinCAT 运行命令
激活后直接运行 PLC（plc_deploy）、Config / Run / 重启、PLC 启停和复位、引导项目，结果由 ADS 读回证明；tc_run_state 只读复查。用模拟的 TwinCAT 测试过，待真机验证。

## 4.2 修复：画面中文激活后乱码
打开和编译时自动启用 Unicode（Use Unicode strings 勾选项和编译定义 VISU_USEWSTRING），之后要重新激活并下载。STRING 变量里的中文由 visu_check 指出，改用 WSTRING。待真实 XAE 激活验证。

## 4.1 修复：XAE 崩溃自动恢复
- 崩溃后自动重开并接着做，不弹确认窗口；连续两次崩溃返回 XAE_CRASHED。xae_crash_log 归类崩溃、读转储。模拟环境测试过，没有在真实崩溃的 XAE 上验证。

## 4.0 新增：按 300 道现场题目补齐（离线和模拟环境测试过，没有在真实 XAE 或设备上验证）
| 能力 | 工具 | 级别 |
|---|---|---|
| 曲线和试验数据分析、两轮测试对比 | signal_analyze | L1 |
| 驱动器描述文件、拓扑对比、总线记录回放 | esi_read / eds_read / io_compare / bus_replay | L1 |
| 错误码和状态字、运动计算 | code_lookup / motion_calc | L0 |
| 交付检查、I/O 点表 | project_audit / io_points | L1 |
| Scope 录制和导出、条件触发记录 | scope_record / ads_watch（L3），scope_export（L1） | L1、L3 |
| 在线变更影响、线上变量和源码对比 | plc_compare(online_change=true)、ads_symbols(project=…) | L1、L3 |
| 服务分层探测、任务能否重试 | service_check、job 的 outcome | L0、L1 |
| 测试用例直接写在调用里；凸轮、探针、叠加运动、共用体、条件编译可以仿真 | st_test | L1 |
细节见 diagnosis.md。

## 3.9 修复和新增（按真实运行的反馈修改，还没有复测）
| 能力 | 工具 | 级别 |
|---|---|---|
| 只编译一个 PLC；没改过也重编 | xae_build(plc=…) / xae_build(force=true) | L2 |
| 整根轴和整个 AXIS_REF 链接 | xae_link / nc_axis_link | L2 |
| 保存并重新加载后再读树 | xae_tree(refresh=true) | L2 |
| 取消运行中的任务；同一个 key 重做 | job(action="cancel") / job(action="submit", retry=true) | L1 |
| 从某一步继续 | motion_project(start_at=…) | L2 |
| 预览列出每个框架是哪条指令 | visu_preview 的 frames | L1 |

## 3.8 修复和新增
| 能力 | 工具 | 级别 |
|---|---|---|
| 看输出窗口的全部窗格 | xae_output | L2 |
| 核对本机库里类型的真实成员 | plc_library_types | L2 |
| 读改 .plcproj、.tsproj、.TcTTO、.TcVMO、.TcGTLO 等工程文件 | project_file | L1 |
| 任务周期和优先级三处一致，编译前指出不一致 | plc_task_file | L1 |
| 移除带版本的库引用；标出本机没装的库 | plc_library | L1 |
| 已装库清单，不用打开工程 | plc_libraries_installed | L2 |

## 3.7 新增：电机控制工程一次做完（没有在真实 XAE 中验证）
| 能力 | 工具 | 级别 |
|---|---|---|
| 新建、生成、检查、测试、编译、建轴、绑定、复查一次完成，带每步用时；中断后可以接着做 | motion_project | L2 |

## 3.6 新增：电机控制（没有在真实 XAE 中验证，没有接过真实驱动器）
| 能力 | 工具 | 级别 |
|---|---|---|
| 查 MC 指令的引脚、枚举、注意事项 | mc_reference | L0 |
| 检查 MC 调用：引脚、漏接轴、没调用 | mc_check | L1 |
| 一次生成全部 MC 指令、CSP/CSV/CST、画面、轴状态、Scope、测试 | motion_template | L1 |
| NC 轴 ↔ PLC ↔ 驱动器链接并核对 | nc_axis_link | L2 |
| 离线仿真 NC 轴逻辑（简化模型） | st_test | L1 |
| Scope 自动启动记录、导出数据 | 无，请用户在 Scope View 中操作 | |

## 3.5 新增：文件、归档、保存位置（没有在真实 XAE 中验证）
| 能力 | 工具 | 级别 |
|---|---|---|
| 列出登记目录里的文件 | file_list | L1 |
| 在登记目录里新建文件夹、复制、移动、改名、删除（移到回收文件夹） | file_manage，弹窗确认 | L1 |
| 打开 .tnzip、.tszip、.tpzip 归档 | project_open_archive | L1 |
| 库、归档、节点、PLCopen XML、链接文件、工程 zip 存到指定目录 | 各导出工具的 save_to，弹窗确认 | L1/L2 |
| 存成 .compiled-library | plc_save_library(compiled=true) | L2 |
| 保存 .tnzip、对象 ZIP 导入导出、彻底删除文件 | 无，请用户手动做 | |

## 3.4 新增：PLC 审查、重构、测试、速查
| 功能 | 工具 | 级别 |
|---|---|---|
| 查 PLC 和 TwinCAT 的功能、语法、属性、规则、菜单，本服务能否完成 | plc_reference | L0 |
| 代码规范和隐患 60 条，编号对应 TE1200 | plc_lint | L1 |
| 规模和复杂度 | plc_metrics | L1 |
| 结构体内存布局、对齐、填充 | plc_layout | L1 |
| 全部变量路径，保持 / 地址 / OPC UA 清单（CSV） | plc_symbols | L1 |
| 由源码生成工程说明（Markdown、HTML） | plc_doc | L1 |
| 按类型判断的变量、成员、枚举值、方法改名 | plc_rename_symbol | L1 |
| PLC 任务文件：周期、优先级、调用顺序 | plc_task_file | L1 |
| 记录现有行为生成测试；语句覆盖 | st_test_generate / st_test(coverage=true) | L1 |
| 按含义对比两个版本 | plc_compare | L1 |
| pragma 属性查看、添加、去掉 | plc_attribute | L1 |
| 工程与纯文本 .st 互转 | plc_text | L1 |
| SFC、CFC 转成文字 | plc_graphic_read | L1 |
| 检查函数、状态机、报警、配方、滤波等 18 个模板 | plc_snippet | L0 |

以上都是离线功能，在公开工程和样例上测试过，没有在真实 XAE 中编译验证。

## 3.3 新增：C++ 源码、任务、库安装、对象搬移
| 功能 | 工具 | 级别 |
|---|---|---|
| 读 C++ 源码、类、函数、模块输入输出和参数 | cpp_read | L1 |
| 改 C++ 源码；新建、登记、移除、改名源文件 | cpp_edit / cpp_file | L1 |
| 加 C++ 模块的输入、输出、参数、数据区 | cpp_module → cpp_project(action="codegen") | L1 / L2 |
| C++ 编译错误对应到工作区文件和行号 | cpp_project(action="build") | L2 |
| 移动对象到别的文件夹；从别的工程复制对象和它用到的对象 | plc_rename_object(folder) / plc_copy_object(from_project) | L1 |
| 库参数列表、接口属性、转换（SFC） | plc_write_object / plc_add_member | L1 |
| 按行读长代码；正则搜索 | plc_read(part, start, end) / plc_search(regex=true) | L1 |
| 往已有 Scope 工程加曲线、加图表 | scope_edit | L1 |
| 新建任务（可带过程映像）、自动启动、指定核心 | tc_task_set | L2 |
| 同一方案再加一个 PLC | tc_new_project(add_to_open=true) | L2 |
| 安装库文件（桌面确认）、列出库仓库 | plc_library_install / plc_libraries_installed | L2 |
| 节点存成独立文件 | tc_project_options(path, own_file) | L2 |
| 只清理；读取 PLC 绑定的任务；一次核对多个树路径 | xae_build(clean_only=true) / plc_task_assign() / xae_tree(paths) | L2 |
| 删除变体；批量里加总线对象和写 XML | tc_variant(action="remove") / xae_batch | L2 |
| 当前打开的文档、选中项、PLC 是否已登录 | xae_status | L2 |

以上在模拟环境测试过，没有在真实 XAE 中验证；C++ 没有经过编译器。

## 3.2 新增：对话框、局部修改、链接文件、工程树撤销
| 功能 | 工具 | 级别 |
|---|---|---|
| 读取 XAE 对话框，按下无需决定的按钮 | xae_dialog | L2 |
| 错误优先的错误列表、系统消息、按种类和文字过滤 | xae_errors(level, text) | L2 |
| 只改几行代码 | plc_edit / plc_change 的 patch | L1 |
| 导入 PLCopen 时处理同名对象 | plc_import_plcopen(on_conflict) | L2 |
| 链接导出、比较、恢复、清除；取消一个变量的全部链接 | xae_mapping_file / xae_link(unlink=true) | L2 |
| 撤销 IO、任务、链接、导入等工程树修改 | workspace_undo | L1（重新加载 L2） |
| 端子插入位置、最新版本端子 | io_add / xae_add_item / xae_batch 的 before、“型号-latest” | L2 |
| 目标平台 x86 / x64 | tc_project_options | L2 |

执行操作时，本服务启动的 XAE 会临时进入静默模式，少弹对话框；用户自己打开的 XAE 不受影响（settings.json 的 xae.silent_mode）。以上在模拟环境测试过，没有在真实 XAE 中验证。

## 3.1 新增：可视化与其他主题
| 功能 | 工具 | 级别 |
|---|---|---|
| 控件目录 | visu_types | L1 |
| 读画面、检查、预览图 | visu_read / visu_check / visu_preview | L1 |
| 新建、修改、复制、重命名、移除画面 | visu_write / visu_edit / visu_page | L1 |
| 由变量自动生成画面 | visu_generate | L1 |
| 可视化管理器：起始画面、缩放 | visu_manager | L1 |
| 文本列表、多语言、下拉框内容 | plc_textlist | L1 |
| 让 XAE 建管理器、TargetVisu、WebVisu、图片池 | xae_visu_create | L2 |
| NC 轴参数和配置问题 | nc_read | L1 |
| EtherCAT 从站、PDO、启动列表；设备型号查询 | io_read / io_catalog | L1 |
| TcCOM、授权、变体、事件类；新建事件类 | tc_system_read / tc_event_class | L1 |
| TwinSAFE 工程清单（只读） | safety_read | L1 |
| Scope View 工程读取和生成 | scope_read / scope_create | L1 |
| 梯形图、功能块图转文字 | plc_graphic_read | L1 |
| 功能块在哪个库；工程属性 | plc_library_search / plc_project_settings | L1 |

这些文件都没有在真实 XAE 或 Scope View 中打开验证过，直到用户运行 onsite_check.bat 并通过。

## 3.0 新增：自动纠错
| 功能 | 工具 | 级别 |
|---|---|---|
| 核对 PLC 工程里的信号、周期、映射 | review_twincat_project | L1 |
| 编译并自动纠错 | plc_autofix | L1（真实编译 L2） |
| 逐周期测试 ST 逻辑 | st_test | L1 |
| 建测试副本、跑回归 | build_test_copy / run_regression | L1 |
| 长任务、断线找回 | job | L1 |
| 解释为什么慢、窗口去哪了 | why_slow | L1 |
| 显示被隐藏的 XAE 窗口 | xae_show | L2 |

## 工程与 PLC 项目
| 官方功能 | 工具 | 级别 |
|---|---|---|
| 新建 TwinCAT 工程 / 由模板创建 PLC 工程 | tc_new_project | L2 |
| 打开已有工程（含用户电脑上配置的工程目录） | project_list(area="@d") → plc_change / project_checkout → xae_open | L1/L2 |
| 保存回原工程 | workspace_writeback（预览、备份、弹窗确认） | L1 |
| 撤销 | workspace_history / workspace_undo | L1 |
| PLC 工程导出为 .tpzip / 由 .tpzip 创建 | xae_export_item / xae_import_item | L2 |
| 方案归档 .tszip（SaveAsArchive） | tc_save_archive | L2 |
| 另存为库（SaveAsLibrary）并安装 | plc_save_library | L2 |
| 检查全部对象（CheckAllObjects） | plc_check_all | L2 |
| 静态分析（RunStaticAnalysis，需 TE1200） | plc_static_analysis | L2 |
| PLCopen XML 导入/导出 | plc_import_plcopen / plc_export_plcopen | L2 |
| 引导项目、自启动 | plc_deploy / xae_activate(boot_project) / xae_plc_command(command="boot_project") | L4 |
| 登录、下载、启动、停止、注销 | plc_deploy / xae_plc_login / ads_plc_control / xae_plc_logout | L4 |
| 复位、冷复位、初始值复位 | ads_plc_control(action="reset") / xae_plc_command(command="reset_cold") | L4 |
| 编译与错误列表 | plc_change / xae_build / xae_errors | L2 |
| 目标平台、目标 NetId | tc_project_options / xae_set_target | L2（只允许 local，其它离线拒绝） |

## PLC 对象与代码
| 官方功能 | 工具 | 级别 |
|---|---|---|
| 新建/修改 POU、GVL、DUT、接口 | plc_change / plc_write_object / plc_update_code | L1 |
| 方法、动作、属性、转换 | plc_add_member | L1 |
| 重命名（连带引用）、移动、复制对象 | plc_rename_object / plc_copy_object | L1 |
| 声明区 / 实现区读写 | plc_read / plc_update_code | L1 |
| 结构、调用关系、交叉引用、搜索 | plc_overview / plc_project_tree / plc_callgraph / plc_xref / plc_search | L1 |
| 标准代码模板 | plc_snippet（47 个模板） | L0 |

## 库
| 官方功能 | 工具 | 级别 |
|---|---|---|
| 添加库 / 占位符、移除引用、查看引用 | plc_library | L1 |
| 扫描已安装的库（ScanLibraries） | plc_libraries_installed | L2 |
| 安装库到仓库（InstallLibrary） | plc_library_install(file)；本工程用 plc_save_library(file_name, install=true) | L2 |

## 任务与实时
| 官方功能 | 工具 | 级别 |
|---|---|---|
| 新建任务（可带过程映像） | tc_task_set(create=true) | L2 |
| 周期、优先级、自动启动、核心 | tc_task_set | L2 |
| PLC 绑定任务（ITcPlcTaskReference） | plc_task_assign | L2 |
| CPU 核心、隔离核心、负载上限、基准时间（TIRS） | tc_realtime（写入目标机需 L4） | L2/L4 |
| CPU 负载、实时延迟（Get-RTimePerformance / Latency） | rt_status | L3 |
| 任务执行时间与超周期 | ads_plc_info | L3 |

## IO 与 EtherCAT
| 官方功能 | 工具 | 级别 |
|---|---|---|
| 扫描设备、扫描端子、和工程对比 | io_scan / io_add_found | L2（要输入 CONTROL，仅本机） |
| 把 IO 绑定到 PLC 变量和 NC 轴 | io_bind | L2 |
| C++ 周期模块一次做完 | cpp_program | L2 |
| 添加 EtherCAT 主站、端子、驱动器 | io_add / xae_add_item | L2 |
| 离线到在线（地址信息） | io_add_found（写入 AddressInfo） | L2 |
| 变量链接 / 取消链接、映射信息、映射导入导出 | xae_link / xae_mapping / xae_mapping_file | L2 |
| 设备导出/导入 .xti | xae_export_item / xae_import_item | L2 |
| 在线 IO 设备列表（Get-IoDevice） | io_devices_online | L3 |
| EtherCAT 主站与从站状态（Get-EcMaster / Get-EcBoxes） | ethercat_status | L3 |
| 从站状态切换 | ethercat_set_state | L4 |
| CoE 参数读写 | coe_read / coe_write | L3 / L4 |

## 现场总线和其他组态（见 fieldbus.md）
| 官方功能 | 工具 | 级别 |
|---|---|---|
| CANopen、PROFINET、PROFIBUS、DeviceNet、EAP 的主站、站点、变量 | fieldbus_add | L2 |
| 站地址、波特率、DBC 导入、绑定硬件 | fieldbus_config | L2 |
| GSDML 接入点和模块清单 | fieldbus_catalog | L1 |
| 批量新建、改参数、链接 | xae_batch | L2 |
| C++ 工程、TMC 代码生成、单独编译 | cpp_project | L2 |
| C++ 源码、模块描述（.tmc） | cpp_read / cpp_edit / cpp_file / cpp_module | L1 |
| TcCOM 实例、任务绑定、ADS 符号 | tc_module | L2 |
| 工程变体 | tc_variant | L2 |
| Analytics 数据记录器、StreamHelper | tc_analytics | L2 |
| 库占位符固定版本 | plc_library_lock | L2 |

## 运动控制（NC）
| 官方功能 | 工具 | 级别 |
|---|---|---|
| 新建 NC 任务、轴 | nc_add_axis | L2 |
| 轴参数（ProduceXml / ConsumeXml） | xae_item_xml → xae_set_values | L2 |
| 轴导出/导入 .xti | xae_export_item / xae_import_item | L2 |
| 轴链接驱动器与 PLC | nc_axis_link（单条用 xae_link） | L2 |
| 轴状态 | ads_read（MAIN.axis.NcToPlc.*） | L3 |

## 系统与运行时
| 官方功能 | 工具 | 级别 |
|---|---|---|
| 激活配置并运行 PLC | plc_deploy / xae_activate | L4 |
| Run / Config 切换、重启（Set-AdsState、Restart-TwinCAT） | ads_system_mode | L4 |
| 运行状态复查 | tc_run_state | L3 |
| ADS 状态、版本、NetId | ads_status / twincat_environment | L3/L0 |
| 符号、数据类型、读写变量（Get-TcSymbol / Read/Write-TcValue） | ads_symbols / ads_types / ads_read / ads_sample / ads_write | L3/L4 |
| 路由列表、广播搜索（Get-AdsRoute） | tc_routes | L2（搜索离线拒绝） |
| 许可证文件 | tc_license_info | L0 |
| XAE 崩溃记录 | xae_crash_log | L0 |
| 通用工程树（TcCOM 模块、网络变量等） | xae_tree / xae_item_xml / xae_add_item / xae_set_values / xae_set_item_xml / xae_delete_item / xae_rename_item | L2 |

## 官方接口不支持或本服务不做的（如实告诉用户）
- 在线修改（Online Change）：自动化接口没有公开命令，由工程师在 XAE 中做；改之前可用 plc_compare(online_change=true) 看影响。
- TwinCAT Scope：能生成、读取、录制和导出；自带触发器没有公开的设置方法，用 signal_capture 模板或录后截取代替。录制只在模拟环境测过。
- 安全工程（TwinSAFE）：只读清单，不提供修改，也不判断安全逻辑。
- C++ 驱动发布和签名（会用到证书）、TwinCAT HMI（TE2000）、Vision、CNC、机器人：没有工具。PLC 可视化（VISUs）和 TwinCAT HMI 是两种产品，用户说“HMI”时先问清是哪一种。
- 生成 7 天试用许可证：需要人输入验证码。
- 添加远程 ADS 路由：需要远程机器的用户名和密码，按安全规则由用户在 XAE 中操作。
- 远程文件操作、启动进程、重启 Windows（Copy-AdsFile / Start-AdsProcess / Restart-AdsComputer）：出于安全不提供。
- IO FreeRun（Set-IoFreeRun）：会直接驱动输出，不提供。
- CANopen 的 PDO 映射和 SDO 启动列表、EtherCAT 从站的 DC 设置：没有专用工具。等有了真实 XAE 导出的样例再加；现在请用户在 XAE 中设，或用 xae_item_xml 看清结构后 xae_set_values。
- 任意 XAE 菜单命令、卸载库、改库仓库设置：不提供，后果无法事先判断。
- CAN Trace 的二进制 BLF：未接入，请先另存为 ASC 或 CSV。
- FBD、LD、SFC、CFC 都能读成文字，但不能修改；修改请在 XAE 中做，或经用户同意改写成 ST。
- 判定产品合格、给出保护阈值或增益：不做，由负责人决定。
