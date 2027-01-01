<div align="center">

# TwinCAT MCP Server

**中文** | [English](README_EN.md)

**让 AI 读懂、修改和编译 TwinCAT 3 工程：从 ST 代码到操作画面，一次对话做完。**

An MCP server and Agent Skill that let AI agents read, edit, test and build TwinCAT 3 PLC projects.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Dependencies](https://img.shields.io/badge/dependencies-none-2E86AB)
![Tools](https://img.shields.io/badge/MCP_tools-194-E4572E)
![Functions](https://img.shields.io/badge/functions-574-8E44AD)
![Checks](https://img.shields.io/badge/self--checks-2190_passed_(simulated)-F3A712)
![License](https://img.shields.io/badge/license-MIT-4CAF50)

<img src="docs/images/demo_servo.webp" alt="离线模拟运行：6 轴伺服工程的机械臂、曲线和操作画面" width="100%">

**一次生成的 6 轴 CiA402 伺服工程**：29 个程序对象、9 个操作画面、11 个测试。<br>动图是它在离线模拟器里运行 13 秒：使能、六轴定位、切换到速度模式、J5 故障切断、复位回零。

</div>

> **动图怎么来的**：位置、速度、状态和切断原因由工程里的 ST 代码和自带的仿真电机逐周期算出，**不是 XAE 截图，也没有接真实电机**。机械臂只是示意。你可以用 [`examples/servo_demo`](examples/servo_demo) 自己重跑一遍，不需要装 TwinCAT。

## 有多少工具和功能

| | 数量 | 说明 |
|---|:---:|---|
| **MCP 工具** | 194 | AI 能直接调用的命令，见 [工具清单](docs/工具清单.md) |
| **PLC / TwinCAT 功能** | 574 | 按倍福文档逐项列出 1028 项，其中 574 项有工具能处理，另有 111 项只能做一部分，见 [功能总清单](docs/PLC和TwinCAT功能总清单.xlsx) |
| **可查询的库条目** | 11240 | 倍福库里的功能块、函数和类型，能查名称和所在的库 |

## 一句话生成

> 做一个 6 轴 CiA402 伺服工程，支持 CSP、CSV、CST，带操作画面，先用仿真电机

AI 一次调用：

```json
{"tool": "servo_project", "arguments": {
  "name": "Arm6", "scan": false, "simulate": 6, "modes": ["CSP", "CSV", "CST"],
  "axes": [{"name": "J1 底座"}, {"name": "J2 大臂"}, {"name": "J3 小臂"},
           {"name": "J4 前臂"}, {"name": "J5 手腕"}, {"name": "J6 法兰"}]
}}
```

| 结果（离线环境） | |
|---|---|
| 程序对象 | 29 个：状态机、仿真电机、SDO 读写、全局变量 |
| 操作画面 | 9 个，共 1036 个控件，检查 0 个错误 |
| 示波器文件 | 6 个，每根轴一个 |
| 自带测试 | 11 个全部通过 |

## 更多生成的画面

<img src="docs/images/visu_axis.webp" alt="自动生成的 NC 轴操作画面" width="100%">

`motion_project` 生成的 NC 轴画面，由 `visu_preview` 直接画出，外观以 XAE 为准。

## 功能一览

| 功能 | 能做什么 | 能做到什么程度 |
|---|---|---|
| **读懂工程** | 对象、任务、库、I/O、交叉引用、调用图 | 一次返回整个工程的概况；梯形图、FBD、SFC、CFC 可转成文字 |
| **写和改代码** | POU、功能块、GVL、DUT、方法、属性 | 一次调用完成多处修改并编译；47 个代码模板；每步可撤销 |
| **自动纠错** | 编译失败后自动修正并重新编译 | 只改能唯一确定的错误，最多 3 轮，保留前后差异 |
| **测试逻辑** | 逐周期运行 ST 源码并比对期望值 | 不需要 PLC；能按现有行为生成测试，列出没跑到的行 |
| **代码审查** | 除以 0、空指针、越界、多任务冲突等 | 60 条规则，编号对应倍福 TE1200；可统计复杂度 |
| **重构** | 改名、移动、复制对象，对比两个版本 | 按类型改名，不误改同名变量；按含义对比，指出不兼容的改动 |
| **电机控制** | MC 指令、CSP / CSV / CST、齿轮、探针 | 一次生成程序、画面、示波器工程和离线测试 |
| **操作画面** | 新建、修改、检查、预览可视化画面 | 按变量自动生成；不开 XAE 就能看布局 |
| **数据分析** | 示波器和试验数据：跟随误差、超调、重复精度、减速比、空程 | 支持 Scope 导出、CSV、XLSX；不平滑、不补数，没给限值就写“未判定” |
| **现场诊断** | 错误码、驱动器描述文件（ESI、EDS）、现场从站对比、总线记录回放 | 指出工程和现场哪里不一致，全部只读 |
| **交付检查** | 版本、缺文件、绝对路径、仿真开关、点表、在线变更的影响 | 可保存一份基准，换电脑后再比较 |
| **I/O 与总线** | EtherCAT、CANopen、PROFINET、PROFIBUS | 一次批量执行最多 200 步，先检查再执行 |
| **工程配置** | 任务周期、NC 轴、变量链接、库 | 链接后读回核对；变量映射可导出、比较、恢复 |
| **C++ 模块** | 新建模块、读写源码、增加输入输出、编译、建实例 | 编译错误对应到文件和行号。新建和编译需要完整的 Visual Studio，单独的 TcXaeShell 不行；缺什么会先列出来 |
| **伺服工程** | 扫描 IO、识别 CiA402 驱动器、补齐 PDO、绑定到 NC 轴或 PLC、CSP / CSV / CST、SDO 读写、画面 | `servo_project` 一次生成；没有硬件时先用仿真电机跑 |
| **在现有工程上改** | 直接改你打开的工程，不复制副本 | 第一次在桌面确认，并先备份整个工程 |
| **传文件** | 把 AI 电脑上的记录、归档、`.xti`、`.tcscopex` 传到 TwinCAT 电脑 | 一次性地址，核对 SHA-256，不覆盖，不收程序和脚本 |
| **运行监视** | 读变量、采样、条件触发记录、Scope 录制和导出、EtherCAT 和驱动器状态 | 只读；写变量、激活、启停默认关闭 |
| **XAE 崩溃恢复** | XAE 崩溃时自动重开并接着做；归类崩溃记录、读转储 | 连续两次就停，不无限重启；只替换服务自己启动、没有未保存内容的 XAE。处理步骤见 [XAE崩溃处理](docs/XAE崩溃处理.md) |
| **长任务** | 排队、断线找回、取消 | 用同一个编号找回结果，不重复执行 |

全部工具和参数见 [工具清单](docs/工具清单.md)，也可以看 [函数树](docs/函数树.txt) 或 [展示网站](https://twincat-mcp.netlify.app)。

## 自动纠错示例

一段漏了分号、又写错变量名的代码，`plc_autofix` 分两轮改好：

```diff
- fbDelay(IN := nLevel > 80, PT := T#2S)
+ fbDelay(IN := nLevel > 80, PT := T#2S);
  IF fbDelay.Q THEN
-     bPumpOnn := TRUE;
+     bPumpOn := TRUE;
  ELSIF nLevel < 20 THEN
      bPumpOn := FALSE;
  END_IF
```

| 轮次 | 编译错误 | 处理 |
|:---:|---|---|
| 1 | `C0006: ';' expected instead of 'IF'` | 第 1 行末尾补上 `;` |
| 2 | `C0046: Identifier 'bPumpOnn' not defined` | 改成作用域内唯一相近的 `bPumpOn` |
| 3 | 无 | 通过 |

有多种改法时它不会猜，而是停下来把选项列给你。这个例子用离线检查器运行，不是 TwinCAT 编译器的输出。

## 自动生成的直接控制画面

<img src="docs/images/visu_drive.webp" alt="CiA402 直接控制画面" width="100%">

没有硬件时，可以用自带的仿真电机跑通逻辑。

## 工作方式

```mermaid
flowchart LR
    A[你说需求] --> B[AI + Skill]
    B --> C[TwinCAT MCP]
    C --> D[工作副本<br>原工程不动]
    D --> E[离线检查和测试]
    E --> F[XAE 真实编译]
    F -->|有错误| G[自动纠错]
    G --> F
    F -->|0 错误| H[预览差异<br>人工确认后写回]
```

## 使用

需要 Windows、Python 3.10+，不用安装任何依赖。真实编译需要 TwinCAT 3.1 XAE（按 Build 4024 开发）。

```powershell
git clone https://github.com/ExistofYan/twincat-mcp.git
cd twincat-mcp
.\selftest.bat      # 模拟自检，不打开 XAE
.\diagnose.bat      # 只读检查本机环境
.\start.bat         # 启动服务：第一次选本机或局域网，以后双击直接启动
```

启动后会在 `output/` 生成客户端配置，把其中的 `twincat` 一项合并到你的 `mcp.json`：

```json
{
  "mcpServers": {
    "twincat": { "type": "streamable_http", "url": "http://127.0.0.1:8001/mcp", "timeout": 300000 }
  }
}
```

再把 `client/skills/twincat-mcp` 复制到客户端的 skills 目录。双机连接见 [离线安装与连接](docs/离线安装与连接.md)。HTTP 没有加密，只在可信的隔离网络里使用。

## 权限分级

| 级别 | 开放内容 | 默认 |
|:---:|---|---|
| L0 | 状态与资料查询 | 开 |
| L1 | 工程分析，在副本里改代码 | 本机开，局域网需选择 |
| L2 | XAE 编译与组态 | 本机开，局域网需选择 |
| L3 | 只读监视 | 本机开，局域网需选择 |
| L4 | 激活、下载、写变量、启停 | **关**，每次启动输入 `CONTROL` 才开放，会让轴动起来的操作仍要在桌面确认 |

## 测试状态

| 检查 | 结果 |
|---|---|
| 自检 2190 项（XAE 和 ADS 是**模拟**的） | 全部通过 |
| 300 道工程题（工程副本、离线仿真和合成数据） | 全部跑通，其中 283 题还要在真实环境里确认，见 [逐题结果](docs/题库300题结果.xlsx) |
| 真实 XAE | 部分功能用过并按反馈修正，修正后的版本还没有全部复测。请先运行 `onsite_check.bat` |

本工具不能代替工程师审核，不要直接用于生产设备。

## 目录

| 路径 | 内容 |
|---|---|
| `server/` | 服务源码 |
| `scripts/` | 启动脚本和 XAE 工作进程 |
| `client/` | Skill、Agent 指令、配置示例 |
| `examples/` | 6 轴伺服演示，可以自己重跑 |
| `projects/` | 自检用的虚拟示例工程 |
| `tests/` | 自检 |
| `docs/` | 工具清单、函数树、功能总清单、逐题结果、架构、安装、扩展开发 |

## 贡献者

- [童颜（Yan Tong）](https://github.com/ExistofYan)：需求、设计、开发与测试
- [Claude Code](https://claude.com/claude-code)：AI 编程协作

## 许可与致谢

MIT。画面和 Scope 的格式数据来自多个公开工程，功能清单参考了 TwinCAT-XAE-MCP（Edge Automation），详见 [第三方说明](docs/第三方说明.md)。

TwinCAT、EtherCAT、TwinSAFE 是 Beckhoff Automation GmbH 的商标，本项目不是倍福产品。
