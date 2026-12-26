# TwinCAT MCP Server

让 AI Agent 读懂、修改和编译 TwinCAT 3 工程的 MCP 服务，附配套 Agent Skill。
An MCP server (with a companion Agent Skill) that lets AI agents read, edit and build TwinCAT 3 projects.

- **165 个工具**：PLC 编程、可视化、I/O 与现场总线组态、NC 轴、变量映射、编译与自动纠错
- **只用 Python 标准库**：不需要 pip 安装任何依赖
- **不直接改原工程**：修改只发生在工作副本，可撤销；写回前要求编译 0 错误并由人确认
- **自动纠错**：编译失败时修正能唯一确定的错误并重新编译，最多 3 轮
- **默认离线模式**：激活、下载、启停、写变量等设备操作默认关闭

## 测试状态

自检 904 项通过，XAE 和 ADS 都是**模拟**的。部分功能在真实 XAE 上用过并按反馈修正，修正后的版本还没有全部在真机复测。使用前请运行 `onsite_check.bat`。本工具不能代替工程师审核，不要用于生产设备。

## 使用

需要 Windows、Python 3.10+。真实编译需要 TwinCAT 3.1 XAE（按 Build 4024 开发）。

```powershell
git clone https://github.com/ExistofYan/twincat-mcp.git
cd twincat-mcp
.\selftest.bat      # 模拟自检，不打开 XAE
.\diagnose.bat      # 只读检查本机环境
.\start_local.bat   # 启动本机服务
```

启动后会在 `output/` 生成客户端配置，把其中的 `twincat` 一项合并到你的 `mcp.json`：

```json
{
  "mcpServers": {
    "twincat": { "type": "streamable_http", "url": "http://127.0.0.1:8001/mcp", "timeout": 300000 }
  }
}
```

双机连接见 [docs/离线安装与连接.md](docs/离线安装与连接.md)。HTTP 没有加密，只在可信的隔离网络里使用。

## 级别

启动时选择开放到哪一级：L0 状态与查询，L1 工程分析与修改，L2 XAE 编译与组态，L3 只读监视，L4 运行控制（默认禁用）。

## Skill

把 `client/skills/twincat-mcp` 复制到客户端的 skills 目录。

## 目录

| 路径 | 内容 |
|---|---|
| `server/` | 服务源码 |
| `scripts/` | 启动脚本和 XAE 工作进程 |
| `client/` | Skill、Agent 指令、配置示例 |
| `projects/` | 自检用的虚拟示例工程 |
| `tests/` | 自检 |
| `docs/` | 工具清单、架构、安装、扩展开发 |

## 许可与致谢

MIT。画面和 Scope 的格式数据来自多个公开工程，功能清单参考了 TwinCAT-XAE-MCP（Edge Automation），详见 [docs/第三方说明.md](docs/第三方说明.md)。

TwinCAT、EtherCAT、TwinSAFE 是 Beckhoff Automation GmbH 的商标，本项目不是倍福产品。
