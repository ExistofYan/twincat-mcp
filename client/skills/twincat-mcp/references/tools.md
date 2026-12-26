# 全部工具与参数（V3.9.2，165 个）

**粗体**是必填参数，括号里是取值范围。级别累进：启动服务时选的级别及以下的工具才会出现。某个参数的详细格式用 twincat_describe(name) 查。

路径写法：projects 下直接写相对路径（DemoMachine/DemoMachine.sln）；副本以 workspace/ 开头；外部工程目录写 @名称/文件夹/X.sln（离线机 settings.json 的 project_roots 中配置；工程代码不直接改，文件整理用 file_manage）。project 参数可以是 .sln、.tsproj 或 .plcproj。

## 级别 0 基础（12 个）

| 工具 | 参数 | 用途 |
|---|---|---|
| plc_generate_template | **kind**、**name**、variables[最多 200]、declaration、implementation、return_type、extends、implements、base_type | 生成 PLC 对象草稿（POU/GVL/DUT/接口）的声明和 TwinCAT XML |
| plc_reference | query、area、limit(1–300) | 查 PLC 和 TwinCAT 的功能、语法、属性、规则、菜单、库函数，以及本服务用哪个工具完成；都不给时列出类别 |
| mc_reference | name | 查 MC 指令（Tc2_MC2）的作用、引脚、类型、默认值、调用示例和注意事项，以及枚举和结构；不给 name 时按用途列出全部 |
| plc_snippet | kind、name | 取标准代码模板，可直接放进 plc_change |
| server_status | 无 | 检查服务版本、连接模式、开放级别、运行控制是否开启、工具数量 |
| tc_license_info | 无 | 查看离线机上的 TwinCAT 许可证文件（文件名、修改时间、能识别时给出到期日） |
| twincat_describe | **name** | 按 name 查询单个工具的参数 schema 与说明 |
| twincat_environment | 无 | 检查离线机环境：XAE 程序、DTE 注册、PowerShell、TcAdsDll、本机 AMS NetId、TwinCAT 运行模式、Build 目录、原版组件 |
| twincat_open_software | 无 | 仅打开 TwinCAT XAE Shell 窗口（不加载项目、不激活 PLC） |
| twincat_running | 无 | 检查本机 XAE Shell 进程，只报告进程数量，不返回窗口标题 |
| twincat_search | query | 按中文或英文关键词搜索当前可用的工具 |
| xae_crash_log | count(1–20) | 读取 Windows 事件日志中最近与 TcXaeShell/TwinCAT 相关的崩溃和错误记录 |

## 级别 1 工程分析、工作区（78 个）

| 工具 | 参数 | 用途 |
|---|---|---|
| build_test_copy | project、engine=xae\|offline | 把工程复制成新的测试副本并编译一次，不修改原工程 |
| cpp_edit | **file**、edits[最多 50]、content、expect_sha256、dry_run=true\|false | 改 C++ 源码（.cpp、.h）：只改几行或重写整个文件；自动生成段受保护；返回差异和实时代码提示 |
| cpp_file | **action**=create\|add\|remove\|rename、**project**、**name**、content、new_name | C++ 工程增加、登记、移除、改名源文件，同步 .vcxproj 和 .filters |
| cpp_module | **project**、module、**steps**[最多 50]、dry_run=true\|false | 改 C++ 模块的输入、输出、参数（.tmc）；之后 cpp_project(action="codegen") 再编译 |
| cpp_read | project、file、function、start、end、search | 读 C++ 工程：给 project 列出源文件、类、函数、模块输入输出和参数；给 file 返回代码（可只读一个函数或几行）；给 search 搜索 |
| fieldbus_catalog | file、access_point、search、limit(1–1000) | 现场总线设备目录：不给参数时列出 fieldbus_add 支持的全部种类和本机的 GSD/GSDML 文件；给出 GSDML 文件时列出其设备接入点（ModuleIdentNum |
| io_catalog | **search**、vendor、limit(1–500) | 在本机 TwinCAT 的 EtherCAT 设备描述（ESI）中查找设备：型号、产品号、版本、名称和所在文件 |
| io_read | **file**、box、limit(1–2000) | 读取 I/O 配置 |
| job | **action**=submit\|wait\|result\|list\|cancel、tool、args、request_key、handle、wait_s(0–60)、retry=true\|false | 长任务收据：submit 提交（必须给 request_key），wait 等待并看进度，result 取结果，list 列出，cancel 取消（运行中的在当前步骤结束或等待 XAE 时停下）；retry=true 用同一个 key 重做失败或取消的 |
| nc_read | **file**、axis、limit(1–255) | 读取工程文件中的 NC 轴：类型、编码器与驱动器、已改动的参数（速度、加速度、软限位、跟随误差、标度、齿隙等）、与 I/O 和 PLC 的链接，并列出配置问题 |
| plc_add_member | **file**、**kind**=METHOD\|ACTION\|PROPERTY\|TRANSITION、**name**、declaration、implementation、set_implementation、accessors=get\|set\|both | 给工作区中的功能块/程序/接口添加 METHOD、ACTION、PROPERTY 或 TRANSITION；接口属性用 accessors 说明有 get、set 或两者 |
| plc_attribute | **file**、action=list\|set\|remove、name、value、variable、member | 查看、添加、去掉 pragma 属性；添加前核对名字和适用对象 |
| plc_autofix | **project**、test、max_rounds(1–3)、budget_s(10–3600)、engine=xae\|offline、allow_library=true\|false | 编译并自动纠错：先保存基线，真实编译，只对“唯一确定”的错误做最小修改（拼写、缺前缀、缺分号、恢复被删的声明/类型、无损转换），再编译和复测；同一错误最多 3 轮 |
| plc_callgraph | **project** | PLC 调用关系：任务→程序、程序/功能块→实例化的功能块、调用的函数和方法、使用的 GVL；列出未被引用的 POU |
| plc_change | **project**、**changes**[最多 20]、build=true\|false、new_copy=true\|false、max_errors(1–200) | 一次完成“改代码 → 编译”：自动复用（或新建）该工程的工作副本，按顺序执行多项修改，然后在 XAE 中加载并编译（需 L2），返回改动统计和编译错误（附出错处代码） |
| plc_check | **file** | 静态检查（规则，不是编译）：类型不匹配（整数缩窄、浮点赋给整数、常数越界、转换函数用错类型）、块配对、重复/未使用变量、功能块实例未调用、条件误用 :=、CASE 缺 ELSE、F |
| plc_compare | **before**、**after**、limit(1–1000) | 按含义对比两个工程或版本，区分注释与逻辑，标出影响调用方、保持数据、布局的改动 |
| plc_copy_object | **project**、**name**、new_name、folder、from_project、with_dependencies=true\|false | 复制 PLC 对象为新名字；from_project 从另一个工程复制，with_dependencies=true 连同它用到的对象 |
| plc_doc | **project**、format=md\|html、objects[最多 200]、private=true\|false | 由源码生成工程说明（md 或 html）；只写源码里有的内容，缺注释的单独列出 |
| plc_edit | **file**、**edits**[最多 50]、member、accessor=Get\|Set、dry_run=true\|false | 只改 PLC 代码中的几行（替换、改行、插入、加变量、追加），全部核对后一次写入，返回差异 |
| plc_graphic_read | **file**、member | LD、FBD、SFC、CFC 转成文字；只读 |
| plc_layout | **project**、type、pointer_bytes(4–8) | 结构体、共用体的成员偏移、大小、对齐和填充字节；不给 type 时列出全部 |
| plc_library | **project**、**action**=list\|add\|remove、name、version、vendor | PLC 库引用：list 查看；add 添加（如运动控制 Tc2_MC2）；remove 移除 |
| plc_library_types | **library**、**types**[最多 20]、members[最多 200]、compile | 核对本机已装库里类型的真实成员：先查 .tmc，没有就新建临时工程让编译器回答；完成后恢复原工程（级别 2） |
| plc_library_search | name、library、limit(1–1000) | 查找某个功能块、函数或类型在哪个 PLC 库中（如 FB_SocketConnect、MC_GearIn） |
| plc_lint | **project**、rules[最多 80]、objects[最多 200]、all=true\|false、limits、limit(1–1000) | 代码规范和隐患（编号同 TE1200）；默认只报容易出错的，all=true 加风格类，命名检查写 rules=["NAME"] |
| mc_check | **project** | 检查 MC 指令的引脚名、类型、漏接 Axis、声明了没调用；列出用到和没用到的指令 |
| plc_metrics | **project**、sort=complexity\|cognitive\|nesting\|statements\|lines\|variables、limit(1–1000) | 每个对象的行数、圈复杂度、认知复杂度、嵌套、变量数，找出最复杂的对象 |
| plc_overview | **project** | 一次看懂工程：对象清单、任务与调用的程序、库、TwinCAT 版本与目标、IO 设备与链接数、静态检查摘要 |
| plc_project_settings | **project**、company、title、version、author、description、default_namespace、released=true\|false、compiler_defines[最多 40]、generate_tpy=true\|false | PLC 工程属性：不带其他参数时读取；给出参数时修改工作区工程的公司、标题、版本、作者、说明、命名空间、发布标志、编译定义和 TPY 生成 |
| plc_project_tree | **project** | 列出 PLC 工程结构：全部 POU/GVL/DUT/接口（类型、语言、方法、继承）、任务及其调用的程序、库引用 |
| plc_read | **file**、member、part=declaration\|implementation\|get\|set\|file、start、end | 读取 PLC 源文件：声明、ST 实现，以及方法/动作/属性的代码；长代码用 part 和 start、end 按行读 |
| plc_remove_object | **project**、**file** | 从工作区 PLC 工程移除一个对象：从 .plcproj 注销，并把文件移到 workspace/_trash/（不删除） |
| plc_rename_object | **project**、**name**、new_name、folder | 改名（同时更新文件名、plcproj 和全部引用）或用 folder 移到另一个文件夹；移动时 GUID 和内容不变 |
| plc_rename_symbol | **project**、**object**、**name**、**new_name**、dry_run=true\|false、force=true\|false | 按类型判断归属，改变量、成员、枚举值、方法、属性名和全部引用；先 dry_run |
| plc_search | **project**、**text**、case_sensitive=true\|false、regex=true\|false、limit(1–1000) | 在整个 PLC 工程的代码和注释中搜索文字，regex=true 时用正则，返回文件、对象、行号和该行代码 |
| plc_symbols | **project**、filter=all\|persistent\|io\|opcua\|constant、text、depth(0–8)、limit(1–2000) | 全部变量路径（展开成员），可只看保持、带地址、OPC UA、常量；完整清单写成 CSV |
| project_file | **file**、action=read\|find\|replace、start、end、find、edits=[{old、new、count}]、dry_run | 读取或修改工程文件原文（.plcproj .tsproj .xti .sln .TcTTO .TcVMO .TcGTLO 等）；TwinSAFE 只读 |
| plc_task_file | **project**、task、cycle_ms(0.05–60000)、priority(1–62)、calls[最多 50] | 查看或修改 .TcTTO 任务：周期、优先级、调用列表（整体替换） |
| plc_text | **project**、**action**=export\|import、folder、dry_run=true\|false | 工程导出成 .st 文本文件，改完再导入工作副本；冲突时整批拒绝 |
| plc_textlist | **project**、action=list\|read\|write\|translate、name、languages[最多 12]、rows[最多 1000]、folder | 文本列表和图片池：list 列出；read 读取一个列表（多语言、id、文字）；write 新建或整体改写一个文本列表（下拉框、动态文字、多语言）；translate 给全局文本列 |
| plc_update_code | **file**、declaration、implementation、member、accessor=Get\|Set | 修改工作区中已有 PLC 对象的声明和/或 ST 实现；member 指定方法/动作/属性，accessor 指定属性的 Get/Set |
| plc_variables | **file** | 提取 VAR 区变量：名称、类型、作用域、AT 地址、初值、行号，最多 500 条 |
| plc_write_object | **project**、**kind**、**name**、declaration、variables[最多 200]、implementation、folder、overwrite=true\|false、return_type、extends、implements、base_type | 在工作区 PLC 工程中新建（或 overwrite=true 时覆盖）POU/GVL/DUT/接口/库参数列表：写入文件并登记到 .plcproj |
| plc_xref | **project**、**name**、limit(1–1000) | 变量/符号交叉引用：在整个 PLC 工程中查找 name 出现的位置，标注声明、读、写、调用、参数名 |
| file_list | **path**、filter、recursive=true\|false、max_items(1–2000) | 列出文件夹里的全部文件和子文件夹，含大小和修改时间 |
| file_manage | **action**=mkdir\|copy\|move\|trash、**items**[{**path**、to}，最多 100]、dry_run=true\|false、allow_project_files=true\|false | 在登记目录 @名称/ 里新建文件夹、复制、移动或改名、移到回收文件夹；不覆盖；桌面弹窗确认一次 |
| project_open_archive | **file**、name、make_sln=true\|false | 把 .tnzip、.tszip、.tpzip、.zip 解压成新的工作副本 |
| project_checkout | **source**、name | 把 projects/ 或外部工程目录（@名称/…）中的工程文件夹（或 .sln）复制到 workspace/ 形成可修改的工作副本 |
| project_diff | **before**、**after** | 对比两个文件（可一个在 projects、一个在 workspace），返回 unified diff 前 12000 字符 |
| project_list | area、folder | 列出 projects、workspace 或外部目录里的 TwinCAT 文件和 .sln |
| project_summary | **file** | 解析 sln、tsproj、plcproj 或 PLC 源文件，给出类型、引用和文件指纹 |
| review_twincat_project | **project**、limit(1–500) | 只读核查工程：任务周期、信号方向、单位、映射 |
| run_regression | project、test | 运行测试工程的 ST 逻辑回归（模拟） |
| safety_read | **file** | 列出 TwinSAFE 工程内容：安全组、网络、功能块、变量、别名设备（FSoE 地址、连接号、看门狗时间）和校验和 |
| scope_create | **project**、**name**、**charts**[最多 12]、netid、port(1–65535)、sample_ms、record_s(1–86400)、overwrite=true\|false | 按 PLC 变量生成 Scope View 工程（.tcscopex），检查每个变量存在且能画曲线（数值或 BOOL） |
| scope_edit | **file**、project、charts[最多 12]、rename[最多 12]、netid、port(1–65535)、sample_ms | 往已有 Scope 工程加曲线、加图表、图表改名；原有曲线不变 |
| scope_read | **file** | 读取 Scope View 工程（.tcscopex）：图表、曲线对应的变量、数据类型、目标、采样时间和记录时长 |
| st_test | **project**、**test**、coverage=true\|false | 按测试文件逐周期运行 ST 并比对期望值（MOCK）；coverage=true 列出没跑到的行 |
| st_test_generate | **project**、**fb**、file、cycle_ms(1–1000)、cycles(1–1000) | 为功能块记录现有行为，生成 st_test 测试文件；不代表行为正确 |
| tc_config | **file**、limit(1–2000) | 读取 TwinCAT 系统配置（tsproj/xti）：版本、目标 NetId、实时任务、PLC 实例与过程映像变量、IO 设备/端子树、变量链接（映射） |
| tc_event_class | **file**、**name**、text、**events**[最多 200] | 在工作区工程的类型系统中新建或补充 EventLogger 事件类（报警和消息文字） |
| tc_system_read | **file**、limit(1–2000) | 读取 SYSTEM 部分：TcCOM 模块（C++、Simulink 等）、手动选择的授权、工程变体、事件类和 C++/Vision/Analytics 工程清单 |
| visu_check | **project**、name | 检查可视化：绑定的变量是否存在、类型是否合适、占位符是否匹配、Frame 传参、引用的画面、文本 id、重叠和越界，以及管理器和库是否齐全 |
| visu_edit | **project**、**name**、add[最多 200]、update[最多 200]、remove[最多 200]、copy[最多 100]、align、interface[最多 40] | 修改已有画面：add 加控件，update 按 id 改属性，remove 删控件，copy 复制，align 对齐或等距分布，interface 改接口变量 |
| visu_generate | **project**、**source**、name、controls[最多 100]、include[最多 200]、title、columns(1–4)、overwrite=true\|false | 从 PLC 变量自动生成操作画面：给程序、GVL 或功能块名（功能块会生成带接口的可复用画面），按类型和名字排成 状态灯 / 按钮和开关 / 设定值 / 显示值 四组 |
| motion_template | **project**、parts[nc、couple、demo、servo、visu、scope、test]、axes(1–8)、call_from、overwrite=true\|false、dry_run=true\|false | 一次生成电机控制：全部 MC 指令、CSP/CSV/CST、操作画面、轴状态画面、Scope YT 图、离线测试；写之前先检查 |
| visu_manager | **project**、start_visu、best_fit=true\|false、touch=true\|false、input_with_limits=true\|false、repair=true、unicode=true | 可视化管理器，也用来修复中文乱码（unicode）和已有画面的字体、灯样式（repair）：不给修改项时读取设置（起始画面、样式、缩放、TargetVisu/WebVisu 客户端）；可修改起始画面、缩放和输入设置 |
| visu_page | **project**、**action**=rename\|copy\|remove、**name**、new_name | 整个画面的操作：rename 重命名（同时更新 Frame、切换画面动作和起始画面里的引用）、copy 复制成新画面、remove 移除（文件移到 workspace/_trash |
| visu_preview | **project**、name、svg=true\|false | 把画面画成预览图（HTML/SVG，存到 output 文件夹）：看布局、文字和绑定变量，不需要 XAE；frames 列出每个框架的参数和显示的名称 |
| visu_read | **project**、name、full=true\|false | 读取 PLC 工程的可视化：不给 name 时列出全部画面、管理器、文本列表和图片池；给 name 时列出该画面的接口和每个控件（id、位置、文字、绑定变量、动作） |
| visu_types | type | 可视化控件目录：可新建的控件类型、每种控件的属性、鼠标动作和用法 |
| visu_write | **project**、**name**、**elements**[最多 300]、interface[最多 40]、folder、overwrite=true\|false | 新建一个可视化画面（或 overwrite=true 重写）：给出控件列表和可选接口变量，写成 .TcVIS 并登记到工程；缺少的可视化管理器、全局文本列表和可视化库会一起补上 |
| why_slow | last(1–300) | 解释“上次为什么这么慢/窗口为什么消失”：最慢的步骤排名（等人确认的时间单独列出）、是否重复启动或重新加载、XAE 与窗口时间线、现在卡在哪里、接下来怎么恢复 |
| workspace_delete | **workspace** | 删除一个不再需要的工作副本：移到 workspace/_trash（不是真删除） |
| workspace_export | **workspace**、save_to | 把一个工作副本打包成 zip，放到离线机工具包的 output 文件夹，便于拷走或交给他人在 XAE 中打开 |
| workspace_history | **workspace** | 查看工作副本的修改历史（每次工具调用一步，最近 50 步）：时间、工具、改动的文件 |
| workspace_list | 无 | 列出 workspace/ 中的工作副本：来源、检出时间、解决方案文件 |
| workspace_undo | **workspace**、steps(1–50)、force=true\|false | 撤销工作副本最近的 steps 步修改，包括通过本服务对工程树做的修改（IO、任务、链接、导入）；XAE 会重新加载 |
| workspace_writeback | **workspace**、apply=true\|false、target、skip_build_check=true\|false | 把副本写回原工程或 target；默认只预览 |

## 级别 2 XAE 编译与工程配置（53 个）

| 工具 | 参数 | 用途 |
|---|---|---|
| cpp_project | **action**=create\|add_module\|open\|codegen\|build、name、project、template、file、config=Release\|Debug、platform、max_items(1–500) | TwinCAT C++ 工程 |
| fieldbus_add | **kind**、**name**、parent、data_type、file、module_ident、box_flags[最多 3]、dap_number(0–1000)、position(0–5000)、address(0–255)、subtype(0–100000) | 添加现场总线对象：CANopen、PROFINET、PROFIBUS、DeviceNet 的主站/从站接口、站点和模块，EAP 网络变量（发布/订阅）以及节点中的变量 |
| fieldbus_config | **action**=address\|baudrate\|dbc_import\|resources\|claim、**path**、address(0–255)、kbit(10–1000)、file、extended=true\|false、multiplexed=true\|false、keep_unchanged=true\|false、as_slaves=true\|false、index(1–64) | 配置现场总线对象：address 设站地址或节点号；baudrate 设 CANopen 主站波特率；dbc_import 向 CANopen 主站导入 DBC 文件；resour |
| io_add | **kind**=ethercat_master\|box、**name**、parent、product、subtype、before | 手动添加 IO：kind="ethercat_master" 在 TIID 下加 EtherCAT 主站；kind="box" 在主站或耦合器下加端子/驱动器（product 为型 |
| io_add_found | **index**(0–100)、**name** | 把 io_scan(target="devices") 找到的第 index 个设备加入工程 |
| io_scan | **target**=devices\|boxes、device | 扫描 IO：target="devices" 扫描本机的 IO 设备（如 EtherCAT 主站网卡），target="boxes" 扫描某个设备下的端子/驱动器并加入工程 |
| motion_project | name 或 project、axes=[{name、drive、drive_type、channel、settings}]（最多 8）、io=[{name、product、parent}]（最多 20）、master、parts、cycle_ms(0.05–100)、overwrite=true\|false、start_at(build\|hardware\|bind\|screen\|final) | 电机控制工程一次做完：新建、生成、检查、离线测试、编译、建驱动器和轴、绑定、写参数、重新编译、读回；返回每步用时，失败停在那一步，可接着做。用 job 提交 |
| nc_add_axis | **name**、nc_task、subtype(0–1000) | 新建 NC 轴，没有 NC 任务时自动新建 |
| nc_axis_link | **axis**、plc_variable、drive、drive_type(CANopen-DS402)、channel(0–15)、plc | NC 轴 ↔ PLC 的 AXIS_REF ↔ 驱动器，读回映射核对；只给 axis 时查看现有链接 |
| plc_check_all | plc、max_items(1–500) | 在 XAE 中对 PLC 工程执行“检查全部对象”（比编译更全面，也检查未被调用的对象），返回错误列表 |
| plc_export_plcopen | **file_name**、selection、plc、save_to | 把 PLC 对象导出为 PLCopen XML（放在当前工作副本的 _export 文件夹），用于交换或备份 |
| plc_import_plcopen | **file**、plc、on_conflict=stop\|replace\|rename\|skip、selection、keep_folders=true\|false | 把工作区中的 PLCopen XML 文件导入当前 PLC 工程；on_conflict 决定同名对象怎么办 |
| plc_libraries_installed | filter、plc、limit(1–3000) | 列出离线机库仓库中已安装的 PLC 库（名称、版本、厂商）和库仓库的位置 |
| plc_library_install | **file**、repository、overwrite=true\|false、plc | 安装库文件（.library / .compiled-library）到本机库仓库；桌面弹窗确认，默认不覆盖 |
| plc_library_lock | **action**=list\|set\|freeze、name、library、version、vendor、plc | PLC 库版本锁定：list 列出占位符实际使用的版本；set 把占位符固定到指定版本；freeze 把一个或全部占位符固定到当前版本（避免换电脑或升级后版本变化） |
| plc_save_library | **file_name**、install=true\|false、plc、compiled=true\|false、save_to | 把 PLC 工程另存为库（.library；compiled=true 时 .compiled-library，放在工作副本 _export 中） |
| plc_static_analysis | plc、max_items(1–500) | 运行 PLC 静态分析（编码规范、命名、复杂度等，需要 TE1200 许可证），结果进入错误列表 |
| plc_task_assign | task、task_ref、plc | 把 PLC 的任务引用绑定到某个实时任务；不给 task 时读取当前绑定 |
| tc_analytics | **action**=list\|add\|delete、kind=logger\|stream、name | ANALYTICS 部分：add 添加数据记录器（logger，把变量写到文件或 MQTT）或 StreamHelper（stream）；list 列出；delete 删除 |
| tc_module | **action**=list\|add\|symbols\|task、name、module、path、parameters=true\|false、data_areas=true\|false、enable=true\|false、task、context(0–63) | TcCOM 模块（C++、Simulink 等生成的实时模块）：list 列出实例和对象号；add 按类 GUID 或模块名添加实例；symbols 打开参数和数据区的 ADS 符 |
| tc_new_project | name、plc_name、add_to_open=true\|false | 用 XAE 自带模板新建工程（含 PLC），放在 workspace 下并打开；add_to_open=true 在已打开的方案中再加一个 PLC |
| tc_project_options | platform=x86\|x64、path、own_file=true\|false | 读取或设置目标平台（x86 / x64）；给 path 时读取或设置该节点是否存成独立文件（own_file），便于版本管理 |
| tc_realtime | **action**=get\|set、max_cpus(1–256)、isolated_cpus(0–256)、affinity、cpus[最多 64]、apply_to_target=true\|false | 实时核心配置：action="get" 读取（在线时含目标机 CPU 信息）；action="set" 修改工程中的核心数、隔离核心、亲和掩码、各核心负载上限/基准时间 |
| tc_routes | **action**=list\|search、search、wait_s(1–30) | ADS 路由：action="list" 列出本机静态路由；action="search" 广播搜索网络中的 TwinCAT 设备并等待应答（离线模式拒绝） |
| tc_save_archive | **file_name**、save_to | 把 TwinCAT 工程（含 PLC、IO、轴）保存为归档 .tszip，放在工作副本 _export 中；不含 HMI、Scope 等其它工程 |
| tc_task_set | **task**、cycle_ms(0.05–10000)、priority(1–255)、auto_start=true\|false、core(0–63)、create=true\|false、with_image=true\|false | 修改或新建（create=true）实时任务：周期、优先级、自动启动、核心、过程映像 |
| tc_variant | **action**=get\|define\|remove\|select\|disable\|enable、variants[最多 50]、groups[最多 50]、remove_groups[最多 50]、variant、path | 工程变体（同一工程的多种机型配置）：get 查看；define 增加；select 切换；remove 删除变体或变体组；disable/enable 设置某个节点在某个变体中是否启用 |
| xae_add_item | **parent**、**name**、**subtype**、info、before | 在工程树中新建节点（通用）：任务、NC 任务/轴、IO 设备/端子、PLC 等 |
| xae_batch | **steps**[最多 200]、stop_on_error=true\|false | 一次执行多个工程树修改：add、box、fieldbus、set、xml、link、unlink、rename、delete、disable、enable |
| xae_build | clean=true\|false、clean_only=true\|false、max_items(1–500)、plc、force=true\|false | 编译当前解决方案（含 PLC），返回错误/警告列表；clean_only=true 只清理；plc 只编译一个 PLC；force=true 没改过也编译 |
| xae_close | save=true\|false | 关闭 XAE 中的当前解决方案（XAE 窗口保留） |
| xae_delete_item | **path** | 删除工程树中的一个节点（只影响工作区工程，未激活前不影响运行时） |
| xae_dialog | action=read\|press、button、title、pid | 读取 XAE 对话框的标题、文字和按钮；press 只允许唯一的“确定/关闭”或“取消”，且只在本服务启动的 XAE 中 |
| xae_output | pane、filter、max_chars(200–100000) | 读取 XAE 输出窗口的全部窗格 |
| xae_errors | max_items(1–500)、level=error\|warning\|message、text | 读取 XAE 错误列表：先错误，再警告、消息；可按种类和文字过滤，并返回系统管理器的最近消息 |
| xae_export_item | **path**、**file_name**、save_to | 把工程树中的一个节点导出为模板文件：IO 设备、端子、NC 轴导出为 .xti；PLC 导出为 .tpzip |
| xae_helpers | 无 | 诊断：TwinCAT 互操作库是否找到、各类型化辅助是否可用（链接、引导项目、PLCopen 依赖它们） |
| xae_import_item | **parent**、**file**、name | 把模板文件导入到工程树：.xti（IO 设备、端子、轴）导入到 parent 下；.tpzip / .plcproj（PLC 工程）导入到 TIPC |
| xae_item_xml | **path**、max_chars | 导出工程树节点的 XML 描述（只读，用于查看 IO/任务/PLC 设置细节） |
| xae_link | **a**、b、unlink=true\|false | 链接两个工程树变量；unlink=true 取消链接，不给 b 时取消 a 的全部链接。路径不存在时返回最接近的变量。a 给 NC 轴、b 给 AXIS_REF 变量时自动分两个方向整体链接 |
| xae_mapping | filter、limit(1–3000) | 列出当前工程中的全部变量链接（映射），可按文字过滤 |
| xae_mapping_file | **action**=export\|compare\|import\|clear、file_name、file、save_to | 整个工程的变量链接：export 导出、compare 比较、import 导入并核对、clear 先备份再清除 |
| xae_open | **solution**、force=true\|false | 在 XAE 中打开工作区里的 .sln |
| xae_quit | close_xae=true\|false | 断开 XAE 自动化（结束工作进程），XAE 窗口保留，下次 xae_start 会直接复用 |
| xae_rename_item | **path**、**name** | 重命名工程树中的节点 |
| xae_save | 无 | 保存 XAE 中当前解决方案的全部修改（只会写工作区） |
| xae_set_item_xml | **path**、**xml** | 把一段 XML 直接写入工程树节点（ConsumeXml，高级用法） |
| xae_set_target | **netid** | 设置工程的目标系统 NetId |
| xae_set_values | **path**、**values** | 修改工程树节点的参数：先读出该节点 XML，按“元素路径: 新值”定位（如 {"TaskDef/CycleTime": 100000}），只把这些值写回，再读出核对 |
| xae_show | 无 | 显示或恢复 XAE 窗口（从隐藏或最小化恢复，不抢占键盘焦点） |
| xae_start | visible=true\|false、attach=true\|false、pid、new=true\|false | 确保 XAE 自动化可用：优先复用离线机上已打开的 XAE（不会接管正在编辑其它工程的 XAE），没有才新建（新建时按设置弹窗确认） |
| xae_status | 无 | XAE 状态（不会启动 XAE，XAE 卡住时也能返回）：分层状态、正在控制的窗口和工程、所有 TcXaeShell 进程、上次编译、是否有操作卡住 |
| xae_tree | path、depth(0–4)、max_nodes(1–1000)、paths[最多 200]、refresh=true\|false | 浏览工程树，根节点 TIPC TIID TIRT TINC 等；paths 一次核对多个路径是否存在；refresh=true 先保存并重新加载 |
| xae_visu_create | **kind**=manager\|visu\|target_visu\|web_visu\|text_list\|image_pool、name、folder、plc | 让已打开的 XAE 自己创建可视化对象 |

## 级别 3 只读监视（10 个）

| 工具 | 参数 | 用途 |
|---|---|---|
| ads_plc_info | port(800–899) | PLC 应用与任务信息（来自 TwinCAT_SystemInfoVarList）：工程名、编译/下载时间、在线修改次数、引导数据、各任务周期、上次执行时间、是否超周期、超周期计数 |
| ads_read | **symbols**[最多 32]、port(800–899) | 读取 PLC 变量当前值（最多 32 个） |
| ads_sample | **symbols**[最多 8]、interval_ms(20–5000)、count(2–500)、port(800–899) | 按固定间隔采样 PLC 变量（最多 8 个、500 次、总时长 25 秒），返回时间序列与数值统计（最小/最大/平均/变化次数） |
| ads_status | port(800–899) | 读取本机 TwinCAT 运行时状态：AMS NetId、系统 Run/Config、PLC 状态（RUN/STOP）、设备名与版本 |
| ads_symbols | filter、port(800–899)、limit(1–2000)、offset | 列出 PLC 符号表（变量名、类型、大小、注释） |
| ads_types | **name**、port(800–899) | 查看 PLC 数据类型的布局（结构体成员、偏移、大小、数组维度、枚举/别名的基类型） |
| coe_read | **slave**(1–65535)、**index**(0–65535)、subindex(0–255)、type、size(1–1024)、master_netid | 读取 EtherCAT 从站（驱动器/端子）的 CoE 对象，如 0x6060 运行模式、0x6061 实际模式、0x1018 身份、0x603F 错误码 |
| ethercat_status | master_netid、limit(1–512) | EtherCAT 在线诊断：主站状态位、从站数量、每个从站的地址、状态（OP/SAFEOP/PREOP/INIT）、错误标志、厂商号/产品号/版本 |
| io_devices_online | 无 | 运行时中加载的 IO 设备（名称、类型、设备 AMS NetId） |
| rt_status | 无 | 实时系统状态：TwinCAT CPU 负载（%）、实时延迟（当前/最大/报警限，µs）、Windows/实时核心数与亲和掩码、CPU 频率 |

## 级别 4 运行控制（离线工程助手模式下全部拒绝）（9 个）

| 工具 | 参数 | 用途 |
|---|---|---|
| ads_plc_control | **action**=start\|stop\|reset、port(800–899) | 启动、停止或复位 PLC（端口 851 等） |
| ads_system_mode | **mode**=run\|config | 切换本机 TwinCAT 为 Run（重启运行时，按上次激活的配置运行）或 Config（停止全部实时任务） |
| ads_write | **writes**[最多 16]、port(800–899) | 写 PLC 变量（最多 16 个，一次弹窗确认） |
| coe_write | **slave**(1–65535)、**index**(0–65535)、subindex(0–255)、**type**、size(1–1024)、master_netid、**value** | 写 EtherCAT 从站 CoE 对象（如把 0x6060 设为 8 = CSP） |
| ethercat_set_state | **slave**(1–65535)、**state**=INIT\|PREOP\|SAFEOP\|OP、master_netid | 请求 EtherCAT 从站切换状态（INIT/PREOP/SAFEOP/OP），用于故障后恢复 |
| plc_deploy | plc、start=true\|false、boot_project=true\|false | 一次完成部署：需要时先编译（必须 0 错误）→ 离线机弹窗确认一次 → 激活配置并重启运行时 → 登录下载并启动 PLC → 返回运行状态 |
| xae_activate | boot_project=true\|false | 激活配置并重启 TwinCAT 运行时（可同时生成并启用引导项目） |
| xae_plc_login | plc、start=true\|false | 登录 PLC 并下载当前程序，start=true 时随后启动 |
| xae_plc_logout | plc | 从 PLC 注销（不影响 PLC 运行状态） |
