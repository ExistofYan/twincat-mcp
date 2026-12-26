# 运行时：只读监视（级别 3）与运行控制（级别 4）

离线工程助手模式（默认）下，只读监视可用，级别 4 的工具全部返回 OFFLINE_MODE。先看 server_status 的 offline_mode 和 level。

## 一、只读监视（级别 3）
| 想知道 | 调用 |
|---|---|
| TwinCAT 是 Run 还是 Config，PLC 是否 RUN | ads_status() |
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

## 二、运行控制（级别 4，默认不可用）
offline_mode 为 true 时不要调用这些工具，也不要建议用户改设置来绕过。用户要下载或启动时，交付三样东西：变更差异（project_diff 或 plc_autofix 的 diff）、编译结论（verdict 和 evidence）、现场检查清单。由有权限的工程师在 XAE 中执行。

只有当用户单位自己决定关闭离线模式，并在启动服务时输入了 CONTROL，下面的工具才可用：
| 操作 | 工具 | 影响 |
|---|---|---|
| 编译、激活、下载、启动一次完成 | plc_deploy() | 运行时重启，正在运行的程序和轴会停止 |
| 只激活配置 | xae_activate() | 同上 |
| 登录下载 / 注销 | xae_plc_login() / xae_plc_logout() | 下载会停止当前程序 |
| PLC 启动、停止、复位 | ads_plc_control(action="start") 等 | 复位后非保持变量回初值 |
| 系统 Run / Config | ads_system_mode(mode="config") | Config 会停止全部实时任务 |
| 写变量 | ads_write(writes=[{"symbol":"MAIN.nSet","value":10}]) | 直接影响输出 |
| 写驱动器参数 | coe_write(slave, index, type, value) | 驱动器行为改变 |
| 从站状态 | ethercat_set_state(slave, state="OP") | 从站输出状态改变 |

调用前：先读旧值 → 说明影响（停机、输出变化、旧值 → 新值）→ 用户明确同意 → 只调用一次。离线机每次都弹窗，要现场的人点“是”。NOT_CONFIRMED、CONFIRM_TIMEOUT 不自动重试。
ads_write 的 value：BOOL 用 true/false；TIME 用毫秒或 "T#1s500ms"；枚举写整数；数组写完整列表或单个元素 name[i]；结构体逐个成员写。
保护阈值、增益、抱闸、使能不由你提议修改。
