# 运行时：只读监视（级别 3）与运行控制（级别 4）

离线工程助手模式（默认）下，只读监视可用，级别 4 的工具返回 OFFLINE_MODE；用 start.bat（或 start_control.bat）启动并输入 CONTROL 时开放其中的运行命令。先看 server_status 的 run_commands、offline_mode 和 level。

## 激活很久没有反应
1. 激活前离线机一定会先弹出“TwinCAT MCP | 激活配置”，没有人点“是”就不会开始，120 秒后返回 CONFIRM_TIMEOUT。先请用户 Alt+Tab 找这个窗口。
2. 返回 OFFLINE_MODE：这次启动没有输入 CONTROL，激活根本没有执行。
3. 返回 XAE_DIALOG：停在 XAE 的窗口上，phase 是停在哪一步。告诉用户窗口内容，由用户选，不要重新激活。
4. 返回 NOT_RUN：看 cause、this_pc 和 next；没有返回时用 tc_run_state() 看现在的状态。
5. 登录不了多半是激活没有成功：登录只能在 Run 模式做。先解决第 4 步，不要反复登录。
6. this_pc 里有 WINDOWS_11 或 HYPERVISOR：这台电脑不能运行 TwinCAT 实时运行时，改工程没有用。4024 从 4024.68 起支持 Windows 11。请电脑管理员升级 TwinCAT 或换电脑、控制器；在这台上仍可编程、编译和离线测试。
7. AI 在局域网里的另一台电脑时，确认窗口只出现在装 TwinCAT 的那台；第一次启动 start.bat 时要选 2。用户只说“没有弹窗”时先问这一点。

8. TARGET_NOT_ALLOWED 而工程本来就是本机：4.6 起 127.0.0.1.1.1 也算本机。仍然出现时，把错误里的“工程目标”和“本机”两个编号原样告诉用户。

### 4.6 起：激活和登录直接作用在 XAE 正打开的工程上
- 用户自己打开的工程（不在 workspace 里）：plc_deploy、xae_activate、xae_plc_login 直接可用，不需要副本。服务只借用这一次，做完就放开；写程序、扫描、绑定仍要用 workspace 里的工程。PLC 编译不过就不激活。
- workspace 里的工程：没有编译或编译后又改过，会自动编译；有错误返回 BUILD_FAILED，不激活。
- 几个 XAE 都开着工程：返回 XAE_AMBIGUOUS，把 candidates 的路径给用户选，再带 pid 调用。
- NO_SOLUTION 且提示读不到工程：XAE 以管理员身份运行而服务不是，请用户用同样的方式启动两者。

用户只想打开工程、写程序、编译时，不需要 CONTROL，也不要让用户去开；运行命令只在用户要激活、登录、启停或扫描时才需要。

## 一、只读监视（级别 3）
| 想知道 | 调用 |
|---|---|
| TwinCAT 是 Run 还是 Config，PLC 是否 RUN | ads_status() |
| PLC 到底有没有在运行，没有的话为什么 | tc_run_state() |
| 有哪些变量 | ads_symbols(filter="GVL_IO.*")，支持 * 和 ?，用 offset 翻页 |
| 变量现在的值 | ads_read(symbols=["MAIN.nCount","GVL_IO.bStart"])，最多 32 个 |
| 变量怎么变化 | ads_sample(symbols=["MAIN.fPos"], interval_ms=50, count=100)，最多 8 个、500 次、总时长 25 秒 |
| 结构体、枚举的布局 | ads_types(name="ST_AxisData") |
| 任务周期、执行时间、是否超周期、在线修改次数 | ads_plc_info() |
| CPU 负载、实时延迟 | rt_status() |
| 运行时加载了哪些 IO 设备 | io_devices_online() |
| 从站是否都在 OP | ethercat_status() |
| 驱动器、端子的参数 | coe_read(slave=1001, index=24673, type="SINT") |

- 符号名：MAIN.nCount、GVL_IO.bStart、MAIN.fbAxis.bInPos、MAIN.arr[3]、MAIN.stData.fPosition。
- 端口：第一个 PLC 851，第二个 852。
- local_netid（如 5.1.2.3.1.1）是 TwinCAT 的逻辑编号，不是 IP。前四段看着像 IP，也可能是电脑以前的地址。向用户说电脑 IP 时只用 pc_ipv4；两者不同是正常的，不要去改。
- TIME 以毫秒整数返回；枚举返回整数；结构体按成员展开。
- ads_sample 是软件轮询，看趋势可以，不能用来证明微秒级抖动或精确的响应时间。

### CoE 常用对象（index 用十进制）
| 对象 | 十进制 | 类型 | 含义 |
|---|---|---|---|
| 0x6040 | 24640 | UINT | 控制字 |
| 0x6041 | 24641 | UINT | 状态字 |
| 0x6060 | 24672 | SINT | 模式给定（8 = CSP） |
| 0x6061 | 24673 | SINT | 实际模式 |
| 0x6064 | 24676 | DINT | 实际位置 |
| 0x607A | 24698 | DINT | 目标位置 |
| 0x603F | 24639 | UINT | 错误码 |
| 0x1018 | 4120 | UDINT | 身份，子索引 1 厂商、2 产品、3 版本 |

slave 是 EtherCAT 地址，通常从 1001 起，见 ethercat_status。master_netid 不给时自动找第一个运行中的主站。type 可用 SINT USINT INT UINT DINT UDINT REAL LREAL STRING RAW。

### 上线后诊断顺序（全部只读）
1. ads_status：系统和 PLC 状态。
2. rt_status：CPU 负载、最大延迟是否接近报警限。
3. ads_plc_info：上次执行时间占周期的比例、超周期计数是否增长。
4. ethercat_status：有没有不在 OP 的从站，看它的错误标志和身份。
5. coe_read：0x6061 实际模式、0x6041 状态字、0x603F 错误码。
6. 把发现写成结论和检查清单交给用户。恢复操作由现场工程师做。

## 二、运行命令（级别 4）
两种开启方式：
- **start.bat + 输入 CONTROL**（每次启动都要输入；start_control.bat 效果相同）：只开放下表前半部分的运行命令，只对本机 TwinCAT。这是用户要“激活并运行”时的正常做法。
- 用户单位自己关闭 offline_mode 并在启动时输入 CONTROL：写驱动器等也可用。不要建议用户这样做。

没有开启时，交付三样东西：变更差异、编译结论（verdict 和 evidence）、现场检查清单，并说明可以重新双击 start.bat 并输入 CONTROL 开启。

| 操作 | 工具 | 影响 |
|---|---|---|
| 编译、激活、重启、运行 PLC 一步完成 | plc_deploy() | 运行时重启，正在运行的程序和轴会停止 |
| 激活 XAE 里正打开的工程 | xae_activate() | 同上；run_plc=false 只激活和重启。没有 PLC 也可以 |
| 切到 Config／Run，重启 | ads_system_mode(mode="config")、run、restart | Config 会停止全部实时任务；restart 加载上次激活的配置，不下载新程序 |
| PLC 启动、停止、复位、重新启动 | ads_plc_control(action="start") 等 | 复位后非保持变量回初值 |
| 冷复位、初始值复位、生成引导项目 | xae_plc_command(command="reset_cold") 等 | reset_origin 清掉保持变量，并删除控制器上的程序 |
| 登录下载／注销 | xae_plc_login() / xae_plc_logout() | 一般不需要，plc_deploy 会自己处理 |
| 复查（只读） | tc_run_state() | 无 |

### 结果怎么看
success=true 才能说“PLC 已经在运行”。依据是 ADS 读回：系统 Run、PLC RUN、任务周期计数在增加。
| verdict | 说明 | 怎么做 |
|---|---|---|
| RUNNING | 程序在执行 | 说明各 PLC 的端口和状态 |
| SYSTEM_ONLY / READY | 没有 PLC / 按要求没有启动 | 照实说 |
| NOT_RUN | 没有进入 Run | 看 cause：LICENSE 请人在 XAE 生成 7 天试用许可证并输入验证码；RT_CLOCK（4115）、RT_CONFLICT（4132）交给电脑管理员；IO 先停用没有硬件的设备 |
| NOT_RESTARTED | 没有重启，跑的还是旧程序 | 请人看 XAE 有没有没点的对话框 |
| DOWNLOAD_FAILED | 下载没有成功，可能还是旧程序 | 同上 |
| PLC_NOT_LOADED / PLC_STOPPED | 没有程序 / 没有启动 | 按 next |
| PLC_CRASHED | 一运行就停，程序异常 | 用 st_test 查除零、空指针、越界。不要反复启动 |
| NOT_EXECUTING | 显示 RUN 但周期不走 | 可能停在断点，或任务没有挂程序 |
| UNKNOWN | 读不到 ADS | 不能证明，请人看图标是否为绿色 |

TIMEOUT 多半是 XAE 停在对话框：请人处理后用 tc_run_state 看结果，不要马上重复激活。

### 只有关闭 offline_mode 后才有
| 操作 | 工具 | 影响 |
|---|---|---|
| 写变量 | ads_write(writes=[{"symbol":"MAIN.nSet","value":10}]) | 直接影响输出 |
| 写驱动器参数 | coe_write(slave, index, type, value) | 驱动器行为改变 |
| 从站状态 | ethercat_set_state(slave, state="OP") | 从站输出状态改变 |

调用前：先读旧值 → 说明影响（停机、输出变化、旧值 → 新值）→ 用户明确同意 → 只调用一次。离线机每次都弹窗，要现场的人点“是”。NOT_CONFIRMED、CONFIRM_TIMEOUT 不自动重试。
ads_write（输入 CONTROL 后可用，不需要关闭 offline_mode）：
- 要改的变量一次给全，最多 24 个，离线机只弹一次窗。名称不确定先用 ads_symbols 查。
- 结果看两项：verified=true 是写进去了；kept=false 是程序又改了它。命令位被程序自己复位是正常的；其他变量用 plc_xref 找到赋值处，改它的来源，不要反复写。
- 返回里有 attention 的变量可能让轴动作或改变保护，转告用户。安全功能的变量返回 SAFETY_READ_ONLY，不要换别的名字去写。
- 只写用户点名的变量和值。重启或下载后回到初值；用户要长期保留时用 plc_change 改初值。要恢复，把 old 再写回去。
- PROGRAM_CHANGED：等确认时程序换了，什么也没写，重新读取后再来一次。

value：BOOL 用 true/false；TIME 用毫秒或 "T#1s500ms"；枚举写名称或整数；数组写完整列表或单个元素 name[i]；结构体逐个成员写。
保护阈值、增益、抱闸、使能不由你提议修改。
