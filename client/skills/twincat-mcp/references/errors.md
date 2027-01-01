# 错误码、连接问题与常见编译错误

目录：一 连不上时分层定位 · 二 权限和参数 · 三 文件和工程 · 四 XAE · 五 编译和测试 · 六 运行时 · 七 XAE 现象 · 八 编译错误原文

## 一、连不上时分层定位
从下往上确认，说清已经验证到哪一层，不要一上来就说 TwinCAT 坏了。
| 层 | 现象 | 处理（请用户做） |
|---|---|---|
| 网络 | 端口 8001 不通 | 离线机的服务窗口是否开着；监听的 IP 对不对；网线；防火墙由管理员放行 |
| 来源限制 | 403 | 上网机实际 IP 要等于启动服务时填的上网机 IP |
| MCP 握手 | 浏览器打开 /mcp 得到 405 | 正常现象；健康检查用 /health |
| 工具列表 | 连上了但没有 xae_build | 级别太低：停止服务，重启时选更高级别 |
| XAE | 工具能用，XAE 报错 | 见第四节 |
| 工程 | 只有某个工程出错 | 见第三、五节 |

server_status 能返回，就说明前四层都通。端口 8000 是 SolidWorks 服务，不要动它。

## 二、权限和参数
| code | 处理 |
|---|---|
| INVALID_ARGS | 按 error 改参数；不确定用 twincat_describe(name) |
| TOOL_NOT_FOUND | twincat_search(query) 找正确的名字 |
| TOOL_LOCKED / LEVEL_TOO_LOW | 级别不够：请用户重启服务选更高级别；纠错和测试副本可改用 engine="offline" |
| OFFLINE_MODE | 不重试、不绕过；把差异和返回的 checklist 交给用户 |
| REQUEST_KEY_CONFLICT | 同一个 request_key 用在了不同请求上：换新的 key |
| NOT_CONFIRMED | 离线机的人点了“否”：说明后果，等用户再次明确要求 |
| CONFIRM_TIMEOUT | 没人点：请用户到离线机前再发起一次 |
| CONFIRM_BUSY | 已有确认框，等它处理完 |

## 三、文件和工程
| code | 处理 |
|---|---|
| FILE_NOT_FOUND | project_list 查正确的相对路径 |
| PROJECT_FILE | 要动的是工程内部的文件。PLC 对象用 plc_rename_object、plc_remove_object；搬整个工程就给最外层文件夹 |
| WRITE_FAILED | 看 done、failed、not_started，只重试没完成的；导出时 exported 是已生成的文件 |
| WRITE_NOT_ALLOWED | settings.json 的 writeback.enabled 为 false，请用户决定是否打开 |
| UNSAFE_ARCHIVE | 归档里有越界路径、链接或重名文件，没有解压。不要绕过，告诉用户 |
| PATH_NOT_ALLOWED | 只能用相对路径。@名称 报这个错，说明 settings.json 的 project_roots 没有配置，请用户添加并重启服务 |
| READ_ONLY | 用 plc_change（自动用副本）；要改原工程用 workspace_writeback |
| WRITE_NOT_ALLOWED | 离线机设置禁止写回或禁止写该变量，告诉用户 |
| FILE_LOCKED | 文件被 XAE 占用：xae_close → 修改 → 再编译。没保存的内容会另存到 workspace/_trash，不会丢 |
| FILE_TOO_LARGE | 超过大小限制：只放需要的工程 |
| NOT_A_PROJECT | 给的不是 .sln / .tsproj / .plcproj，或里面没有 PLC |
| NOT_A_SOURCE | 要给 .TcPOU、.TcGVL、.TcDUT、.TcIO 源文件 |
| OBJECT_EXISTS | 换名；只改一部分用 patch；覆盖要用户同意。导入 PLCopen 时看 conflicts |
| OBJECT_NOT_FOUND | plc_overview / plc_read 查真实名称 |
| GENERATED_CODE | C++ 自动生成的代码段不能直接改：用 cpp_module 再代码生成，见 cpp.md |
| IN_USE | 画面还被 Frame 或动作引用、事件类被按编号引用、C++ 文件还被 #include、变体正在使用：先改掉引用，或请用户在 XAE 中改 |
| BAD_NODE | 子类型或型号不适合这个父节点。工程已恢复，核对型号或看同类节点的 subtype 后再做 |
| NOT_APPLIED | XAE 没有接受：xae_item_xml 看元素名和格式。带 rolled_back=true 时工程已恢复 |
| SAFETY_READ_ONLY | TwinSAFE 只读，告诉用户由安全工程师在 XAE 中改，不要换工具再试 |
| CHECK_FAILED | Scope 里有变量不存在或不能画曲线：按 problems 修改后重试 |
| AMBIGUOUS | 把 candidates 列给用户选；局部修改时看 lines，多写几行让原文唯一 |
| CONFLICT | 文件后来又被改过：重新 plc_read；撤销时先问用户，同意后 force=true |
| NOT_FOUND | 原表里没有 NG 项，或没有这条记录 |
| PARSE_ERROR / ENCODING | 文件损坏或格式不支持 |
| UNCERTAIN | 改变量名时有几处判断不了属于谁，什么都没有写。把位置给用户看，确认不用改后再 force=true |
| UNKNOWN_TYPE | 结构体里有大小未知的库类型或功能块，不能算布局；请在 TwinCAT 中用 SIZEOF 核对 |
| UNSUPPORTED | FBD、LD、SFC 不能按文本修改，请用户在 XAE 中改；只想看懂用 plc_graphic_read |

## 四、XAE
| code | 处理 |
|---|---|
| XAE_NOT_FOUND | twincat_environment 看是否安装、DTE 是否注册 |
| XAE_NOT_STARTED / XAE_NOT_RUNNING | xae_start()，会先复用已打开的 |
| XAE_CLOSED | XAE 被关掉了：先问用户，同意后 xae_start |
| PROJECT_LOAD_FAILED | XAE 打开了方案，但 TwinCAT 工程没加载出来，已自动恢复过。看 tries 里 XAE 的报错、changed_since_last_load；用 workspace_history、workspace_undo 撤销可疑修改；restart_xae 有内容时先请用户处理。不要原样重复调用，处理后用 xae_open(force=true) |
| PROJECT_FILE_BROKEN | 工程文件缺失或损坏，XAE 肯定打不开。看 problems 里的文件，用 workspace_undo 撤销 |
| XAE_CRASHED | XAE 自己反复崩溃，已自动重开、换慢速方式试过。不是工程错误，不要改工程，不要重试。把 error 里的崩溃特征告诉用户，调用 xae_crash_log()，请用户在离线机双击 xae_crash_check.bat，按 docs/XAE崩溃处理.md 处理；处理后用 xae_open(force=true) |
| XAE_DIED | XAE 在执行操作时崩溃，crash 里是 Windows 的记录。磁盘上的文件不受影响，没保存的内容已丢失。xae_reopened=true 表示 XAE 和工程已经自动重开：先读回核对那一步有没有做成，再决定是否再调用；没有时直接 xae_open，会自动重开、不用问用户；同一个操作第二次崩溃就停下，按 XAE_CRASHED 处理 |
| CANCELLED | 任务按要求取消了；XAE 可能还在做完当前这一步，先 xae_status |
| XAE_AMBIGUOUS | 有多个 XAE：把 candidates 给用户选，再 xae_start(pid=…) |
| XAE_OTHER_PROJECT | 那个 XAE 正开着用户自己的工程：用户要在它上面改就 project_attach()，不要另开 XAE；不同意就用副本。只是激活、登录时不需要接管，直接 xae_activate、plc_deploy 或 xae_plc_login |
| XAE_UNSAVED | 4.7 起很少出现：XAE 里没保存的文件（包括画面 TcVIS）会先自动存进工作副本，结果里有 saved_in_xae_first，可用 workspace_undo 撤销。仍返回这个错误时，说明 XAE 里和磁盘上改了同一个文件，或 XAE 存不下来：把文件名告诉用户，由用户决定，不要用 visu_edit 之类的写盘办法绕过 |
| 结果里有 encoding_repaired / not_utf8 | XAE 把工程文件存成了 GBK。读取时自动识别，打开或关闭工程时转回 UTF-8，不用处理；xae_save 和各工具的自动保存可以正常用 |
| XAE_UNREACHABLE | XAE 在运行但不应答：多半有对话框，或它以管理员身份运行而服务不是。请用户处理；用户明确要另开一个时 xae_start(new=true) |
| XAE_DIALOG | 激活或登录停在 XAE 的对话框上：把 dialogs 的标题、文字、按钮原样告诉用户，由用户在离线机选；不要重新激活。选完后用 tc_run_state 看结果 |
| NOT_RUN | TwinCAT 没有进入 Run，所以不能登录，命令没有发出：先看 cause 和 this_pc。WINDOWS_11 是 TwinCAT 版本不支持这个 Windows，HYPERVISOR 是 VBS 或 Hyper-V 在运行；都交给电脑管理员决定，不要叫用户自己关安全功能，不要重复激活。没有 cause 时用 plc_deploy |
| NOT_CONFIG | 扫描 IO 要 Config 模式：先问用户能不能停机，再给 to_config=true |
| NO_DRIVES | 总线上没有认得出的 CiA402 驱动器：看扫描结果里没有设备描述（ESI）的从站，请用户装厂家的 ESI 后重新扫描；倍福 AX5000 和伺服端子走 NC 轴 |
| PDO_MISSING | 驱动器的过程数据缺少某种模式的对象，又不能补：把缺的对象告诉用户，减少 modes，或向厂家要固件和 ESI。不要手写 PDO |
| NO_DEVICES、NO_BOXES | 没扫描到网口或从站，工程没变：把 hint 的检查项给用户 |
| CHECK_FAILED | cpp_program 的代码没通过检查，什么都没建：按 problems 改 |
| NO_ADAPTER（或激活时报 Failed to connect to network adapter） | EtherCAT 主站没有网卡：接着硬件用 io_adapter(action="set")；没有硬件用 xae_set_disabled 停用主站 |
| TYPE_UNKNOWN（0x98510003） | XAE 不认识这个设备：按 hint 看本机有没有 ESI、版本对不对；也可以在别的工程里导出 .xti 再 xae_import_item |
| CPP_NOT_READY / CPP_WIZARD_FAILED | 离线机缺 C++ 组件，看 missing。单独的 TcXaeShell 不能新建或编译 C++；安装 Visual Studio 由用户决定 |
| XAE 停在新建向导 | xae_dialog() 读取；press 下一步/完成（text 填输入框），不需要时 action="close" |
| PROJECT 编译报“无效的表达式配置” | 说明文字写进了画面输入框的对话框标题：plc_autofix(project, engine="offline")，再编译一次 |
| CALL_DIRECTLY | 运行命令不能放在 twincat_call 里，直接调用它 |
| PROGRAM_CHANGED | ads_write 等确认时 PLC 程序换了，没有写入：重新读取后再写 |
| XAE_OTHER_SESSION | XAE 里是另一个会话的工程，或这个工程正由另一个服务使用：不要关它，也不要换工程，告诉用户哪个会话在用 |
| XAE_BUSY | 上一个操作还在做、另一个 AI 会话正在用 XAE，或有对话框：不要重复发，不要重启；先做不用 XAE 的事，约 30 秒后再调用。waiting_for_person=true 时请用户去点弹窗；错误里的 dialogs 或 xae_dialog() 会说是哪个对话框 |
| TIMEOUT | 不立即重试；先 xae_dialog() 看有没有对话框，稍后 xae_status 或 job(action="list") |
| NOT_ALLOWED | 对话框的这个按钮要由人决定，或 XAE 是用户自己打开的：把标题和文字告诉用户 |
| XAE_FAILED | 看 error 和 detail（xml_error 是 XML 哪里不对，system_messages 是系统管理器的消息），再 xae_errors(level="error") |
| NO_SOLUTION | 先 plc_change 或 xae_open |
| LICENSE | 请用户在 XAE 中手动生成 7 天试用许可证（要输入验证码） |

## 五、编译和测试
| code | 处理 |
|---|---|
| NO_CHANGES | 上次失败后没改过代码：先改；确需重编用 xae_build(force=true)，全部重编用 clean=true |
| BUILD_REQUIRED / BUILD_FAILED | 先编译到 SUCCESS（激活、登录会自动编译，返回 BUILD_FAILED 时按 build 里的错误修） |
| BUILD_UNPROVEN | 没有依据证明通过：看 verdict_reason，xae_build(clean=true) |
| CUSTOM_BUILD_EVENT | 工程带自定义编译命令：把 events 给用户看，由用户决定 |
| TEST_CRASHED | 回归测试没有正常结束：把 log 告诉用户 |

## 六、运行时
| code | 处理 |
|---|---|
| ADS_UNAVAILABLE | twincat_environment 看 TcAdsDll |
| RUNTIME_UNREACHABLE | ads_status：可能是 Config 模式或没有下载程序 |
| SYMBOL_NOT_FOUND | ads_symbols(filter=…) 找名称；GVL 变量带前缀 |
| VALUE_INVALID / TYPE_UNSUPPORTED | 按提示改值；结构体写成员 |
| TARGET_NOT_ALLOWED | xae_set_target(netid="local")。AMS NetId 不是 IP，不要按电脑的 IP 拼一个 NetId，也不要改 NetId |
| ADS_ERROR / INTERNAL | 原样报告 code、error、ads_code |

## 七、XAE 现象
- **开了又关、窗口变多**：先 why_slow() 看时间线。常见原因是用别的服务或脚本启动、结束了 XAE。只用 xae_start / plc_change。
- **窗口不见了**：xae_status 看窗口状态。被隐藏时，用户要求就 xae_show；进程已退出就 xae_crash_log 查原因：有崩溃记录可以直接再开，没有记录是用户关的，先问。
- **版本号对不上**：TwinCAT 版本（3.1.4024.x）和各文件的文件版本（3.1.0.xxxx）是两套编号，不同不代表不匹配。看 xae_crash_log 的 components 里编译日期是否接近。不要建议只替换一个 DLL。
- **长时间没有响应**：XAE 有对话框或正在编译。用 xae_dialog() 看内容。确认卡死时 xae_quit() 只断开连接，不关窗口，之后 xae_start 重新接上。
- **attached=true**：复用了已打开的 XAE，是正常的。
- 每次都重新加载工程：看 build.load_mode，把多处修改合并成一次 plc_change。

## 八、编译错误原文
| 错误原文 | 原因与修法 |
|---|---|
| Cannot convert type 'DINT' to type 'INT' | 大类型赋给小类型：目标改用大类型，或确认不会溢出后写 DINT_TO_INT |
| Cannot convert type 'LREAL' to type 'DINT' | 浮点赋给整数：LREAL_TO_DINT(…) |
| Identifier 'xxx' not defined | 没声明、拼写错、缺 GVL 前缀，或库没引用 |
| Type 'xxx' not defined / Unknown type | 名字错，或库没引用（MC_Power 需要 Tc2_MC2） |
| Function block 'xxx' must be called | 用 实例(参数) 的方式调用 |
| ';' expected / Unexpected token | 缺分号，或 IF、CASE、FOR 没有正确结束 |
| 库无法解析、Could not open library | plc_libraries_installed 看是否安装；版本由用户决定 |
