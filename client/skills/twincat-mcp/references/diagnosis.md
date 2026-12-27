# 数据分析、驱动器、现场诊断和交付（4.0 新增）

目录：一 曲线和测试数据 · 二 驱动器和总线 · 三 运动计算 · 四 Scope 录制和导出 · 五 监视 · 六 交付检查 · 七 服务自身 · 八 新模板 · 九 现场问题怎么查

数据文件都只读。signal_analyze 不平滑、不补数；限值、额定转矩、减速比要由用户给，没有就写“未判定”或缺哪一项。结果里 evidence 为 MOCK 或 simulated=true 的，不能说成实测。

## 一、曲线和测试数据：signal_analyze（级别 1）
signal_analyze(file="@d/rec.csv", analyses=[{"type": "tracking", "cmd": "SetPos", "fb": "ActPos"}, {"type": "info"}])。支持 Scope 导出的 CSV、普通 CSV、XLSX，一次可放多项；report=true 另存带曲线图的报告。
| 用户问 | type |
|---|---|
| 有没有丢样、冻结、饱和 | info |
| 跟随误差、超调、稳定时间、延迟 | tracking、step、delay |
| 谁先发生、哪个条件没成立 | events（可带 chain） |
| 只看故障前后 | trigger（column、level、pre、post） |
| 重复定位、频谱、稳态、温升 | repeat、spectrum、steady、trend |
| 减速比、传动误差、空程、刚度、阻力矩、效率、低速波动 | ratio、backlash、stiffness、friction、efficiency、ripple |
| 速度反馈单位或方向不对 | velocity |
| 两次记录差多少 | compare（other_file） |
| 按限值判定 | judge；没有 low、high 时只会得到“未判定” |
| 两轮回归测试比较 | rounds：key 试项列、column 结果列、low_column、high_column、columns 条件列、other_file 上一轮。方法变了的不要说成产品变化；没做的试项不算通过 |

## 二、驱动器和总线
| 用户要什么 | 调用 |
|---|---|
| 看驱动器的 PDO、模式、DC，和工程比对 | esi_read(file, project, box) |
| CANopen 的 EDS，和 PDO 映射比对 | eds_read |
| 现场从站和工程不一致 | io_compare(file, actual=ethercat_status 的从站列表) |
| 查错误码、状态字 | code_lookup(items=[{"code": "0x4655", "kind": "nc"}])。同一个数字在不同来源含义不同，先确认 kind |
| 回放总线记录 | bus_replay；CANopen 加 eds=[{"node": 1, "file": …}] 译成数值，csv=true 存表格后可用 signal_analyze |

## 三、运动计算：motion_calc（级别 0）
kind：scaling、convert、modulo、move、stop、sync、cam、path、torque、limits。只计算，不写参数，不建议增益。分清电机侧和输出侧：同一轴上 90° 就是 0.25 圈。

## 四、Scope 录制和导出
- scope_read(file, project)：核对曲线变量是否还在、采样时间、最短能看到的变化。
- scope_edit(replace=[{"old": "stAxis1", "new": "stAxis2"}], all_channels=true, save_as="新名称")：把一套图换到另一根轴。
- scope_record(action="record", scope="Pos", seconds=10, file_name="Run1", to_csv=true)（级别 3）：开始、停止、保存、导出，逐步核对文件。返回 NOT_SAVED 说明没有数据，不能说录好了。
- scope_export(file="x.svdx")：转成 CSV，需要本机装 TwinCAT Scope。
- Scope 自带的触发器没有公开的设置方法：用 signal_capture 模板在 PLC 里触发，或录完用 trigger 截取。

## 五、监视（级别 3，只读）
- ads_watch：条件满足时记录前后数据。ads_symbols(project="…")：线上变量和源码对比，找出没下载、没被调用、被隐藏的变量。

## 六、交付检查
| 用户要什么 | 调用 |
|---|---|
| 交付、归档、换电脑前检查 | project_audit(project, save=true)；以后用 baseline 比较。查版本、缺文件、绝对路径、留下的仿真和旁路开关 |
| I/O 点表核对或生成变量 | io_points |
| 在线变更会影响什么 | plc_compare(before, after, online_change=true)：只能下载的改动、会被复制的实例、要重新赋值的指针、要重新取句柄的客户端。能不能在线变更以 XAE 的对话框为准，本服务不执行 |
| 上线步骤和回退 | plc_reference(area="delivery") |
| 列出画面绑定的全部变量，文字放不放得下 | visu_check(index=true)、visu_check(text_fit=true, screen=[1024, 768]) |
强制值只存在于运行时，离线看不到，要提醒用户在 XAE 的强制列表里核对。

## 七、服务自身
- service_check()：从 Python 到 XAE 逐层探测，给出第一层失败；UNKNOWN 是没有检查，不是正常。service_check(action="tools")：工具清单和处理函数位置。
- why_slow()：每个工具的首次、中位数、P95 耗时和失败次数。
- job 的结果带 outcome：category 说明是暂时忙、需要人处理、程序要修正、参数错误还是结果未知；只有 retryable=true 才用同一个 key 加 retry=true 重做；结果未知时先读回。
- 建节点返回 OBJECT_EXISTS，或 nc_add_axis 返回 existing=true：上一次请求已经成功，直接用返回的路径。

## 八、新模板（plc_snippet）
start_permit 启动许可（条件恢复后要重新授权）、alarm_list 报警列表（首个报警、重复计数、不刷屏）、signal_capture 触发采集、record_batch 分批记录、csv_rotate 日志换文件、store_forward 断线补传、byte_frame 拆帧。start_permit 是普通程序联锁，不能代替安全回路。

## 九、现场问题怎么查
| 用户说 | 顺序 |
|---|---|
| 今天开机轴号变了 | project_audit(baseline) → ads_symbols(project) → 看画面页码变量；分清装错工程还是选错页面 |
| 相对定位偶尔多走一段 | 按命令号数上升沿和接收次数（st_test 复现双发）→ 看距离基准 |
| 正转看起来是反的 | 逐层列符号：指令、比例因子、驱动极性、减速机、观察方向。不要直接翻转极性试 |
| 换同型号驱动不进 OP | io_compare 看修订 → esi_read 看 PDO → code_lookup 查 AL 码 |
| 显示成功但没有波形 | scope_record 的返回：没启动、没触发、没数据、没保存、导出失败，取第一个 |
| 零点每次断电都偏 | 用原始计数和偏置逐次复算，看偏置是否重复叠加 |
| 急停恢复后自己走 | 只在仿真里复现，用 start_permit 改；现场由安全人员复核 |
| 显示零转矩但还有力 | 不能由显示推断没有危险能量；先做机械固定，再查是指令还是测量 |
