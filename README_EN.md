<div align="center">

# TwinCAT MCP Server

[中文](README.md) | **English**

**Let an AI agent read, edit, test and build TwinCAT 3 projects, from ST code to operator screens.**

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Dependencies](https://img.shields.io/badge/dependencies-none-2E86AB)
![Tools](https://img.shields.io/badge/MCP_tools-194-E4572E)
![Functions](https://img.shields.io/badge/functions-574-8E44AD)
![Checks](https://img.shields.io/badge/self--checks-2190_passed_(simulated)-F3A712)
![License](https://img.shields.io/badge/license-MIT-4CAF50)

<img src="docs/images/demo_servo_en.webp" alt="Offline simulation: arm, curves and operator screen of a 6-axis servo project" width="100%">

**A 6-axis CiA402 servo project generated in one go**: 29 program objects, 9 operator screens, 11 tests.<br>The animation shows 13 seconds in the offline simulator: enable, six-axis positioning, switch to velocity mode, a fault on J5, reset and return to zero.

</div>

> **Where the animation comes from**: positions, velocities, states and trip reasons are calculated cycle by cycle from the project's ST code and its built-in simulated motors. **It is not an XAE screenshot and no real motor was connected.** The arm is only an illustration. Run it again yourself with [`examples/servo_demo`](examples/servo_demo); TwinCAT is not needed. Generated screens are in Chinese.

## How many tools and functions

| | Count | Notes |
|---|:---:|---|
| **MCP tools** | 194 | Commands the AI can call, see the [tool list](docs/工具清单.md) (Chinese) |
| **PLC / TwinCAT functions** | 574 | 1028 items are listed from the Beckhoff documentation; tools handle 574 of them and cover another 111 in part. See the [feature list](docs/PLC和TwinCAT功能总清单.xlsx) (Chinese) |
| **Library entries** | 11240 | Function blocks, functions and types of the Beckhoff libraries that can be looked up by name |

## One sentence, one project

> Make a 6-axis CiA402 servo project with CSP, CSV and CST and operator screens, on simulated motors first

The AI makes one call:

```json
{"tool": "servo_project", "arguments": {
  "name": "Arm6", "scan": false, "simulate": 6, "modes": ["CSP", "CSV", "CST"],
  "axes": [{"name": "J1"}, {"name": "J2"}, {"name": "J3"}, {"name": "J4"}, {"name": "J5"}, {"name": "J6"}]
}}
```

| Result (offline) | |
|---|---|
| Program objects | 29: state machine, simulated motor, SDO access, global variables |
| Operator screens | 9 with 1036 controls, 0 errors found |
| Scope files | 6, one per axis |
| Built-in tests | 11, all passed |

## More generated screens

<img src="docs/images/visu_axis.webp" alt="Generated operator screen for an NC axis" width="100%">

An NC axis screen from `motion_project`, drawn by `visu_preview`. The final look is decided by XAE.

## Features

| Feature | What it does | How far it goes |
|---|---|---|
| **Understanding projects** | Objects, tasks, libraries, I/O, cross-references, call graph | One call returns an overview of the whole project; LD, FBD, SFC and CFC can be turned into text |
| **Writing and editing code** | POUs, function blocks, GVLs, DUTs, methods, properties | One call makes several edits and builds; 47 code templates; every step can be undone |
| **Automatic error fixing** | Corrects the code after a failed build and builds again | Only fixes errors with a single certain answer, up to 3 rounds, and keeps the diff |
| **Logic tests** | Runs ST source cycle by cycle and compares it with expected values | No PLC needed; can generate tests from existing behaviour and list the lines that never ran |
| **Code review** | Division by zero, null pointers, out-of-range access, multi-task conflicts | 60 rules numbered after Beckhoff TE1200; complexity metrics |
| **Refactoring** | Rename, move and copy objects, compare two versions | Renames by type, so variables that share a name are left alone; compares by meaning and points out breaking changes |
| **Motion control** | MC function blocks, CSP / CSV / CST, gearing, touch probe | Generates the program, screens, a Scope project and offline tests together |
| **Operator screens** | Create, edit, check and preview visualizations | Generated from variables; check the layout without opening XAE |
| **Data analysis** | Scope and test data: following error, overshoot, repeatability, gear ratio, backlash | Reads Scope exports, CSV and XLSX; no smoothing or filling in, and no verdict unless you give the limits |
| **Field diagnosis** | Error codes, drive description files (ESI, EDS), comparison with the slaves on site, bus recording replay | Shows where the project and the machine differ; read-only |
| **Handover check** | Versions, missing files, absolute paths, simulation switches, I/O lists, effects of an online change | Can save a baseline to compare with on another computer |
| **I/O and fieldbus** | EtherCAT, CANopen, PROFINET, PROFIBUS | Up to 200 steps in one batch, all checked before any is executed |
| **Project configuration** | Task cycles, NC axes, variable links, libraries | Reads links back after linking; mappings can be exported, compared and restored |
| **C++ modules** | Create modules, read and edit source, add inputs and outputs, build, create instances | Build errors point to file and line. Creating and building needs a full Visual Studio, TcXaeShell alone is not enough; missing parts are listed first |
| **Servo projects** | I/O scan, CiA402 drive detection, PDO completion, binding to NC axes or the PLC, CSP / CSV / CST, SDO access, screens | Generated in one call by `servo_project`; runs on a simulated motor first when there is no hardware |
| **Working on an existing project** | Edits the project you have open, without a copy | Confirmed once on the desktop, and the whole project is backed up first |
| **File transfer** | Sends records, archives, `.xti` and `.tcscopex` files from the AI's computer to the TwinCAT computer | One-time address, SHA-256 check, no overwriting, no programs or scripts |
| **Runtime monitoring** | Read variables, sampling, triggered recording, Scope recording and export, EtherCAT state | Read-only; writing variables, activation and start/stop are off by default |
| **XAE crash recovery** | Reopens XAE after a crash and carries on; groups crash records and reads dumps | Stops after two crashes; only replaces an XAE it started itself with nothing unsaved. Steps for the machine: [XAE崩溃处理](docs/XAE崩溃处理.md) (Chinese) |
| **Long jobs** | Queueing, recovery after a lost connection, cancelling | Results are retrieved with the same key, so nothing runs twice |

All tools and parameters are in the [tool list](docs/工具清单.md) (Chinese). There is also a [demo website](https://twincat-mcp.netlify.app).

## Automatic error fixing

This code is missing a semicolon and misspells a variable. `plc_autofix` corrected it in two rounds:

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

| Round | Build error | Fix |
|:---:|---|---|
| 1 | `C0006: ';' expected instead of 'IF'` | Added `;` at the end of line 1 |
| 2 | `C0046: Identifier 'bPumpOnn' not defined` | Changed to `bPumpOn`, the only similar name in scope |
| 3 | None | Passed |

When there is more than one possible fix it does not guess. It stops and lists the options. This example ran in the offline checker, so it is not output from the TwinCAT compiler.

## Generated direct-control screen

<img src="docs/images/visu_drive.webp" alt="CiA402 direct control screen" width="100%">

Without hardware, you can run the logic against the built-in simulated motor.

## How it works

```mermaid
flowchart LR
    A[Your request] --> B[AI + Skill]
    B --> C[TwinCAT MCP]
    C --> D[Working copy<br>original untouched]
    D --> E[Offline checks and tests]
    E --> F[Real build in XAE]
    F -->|errors| G[Automatic fixes]
    G --> F
    F -->|0 errors| H[Preview the diff<br>write back after approval]
```

## Getting started

You need Windows and Python 3.10+. There are no packages to install. Real builds need TwinCAT 3.1 XAE (developed for Build 4024).

```powershell
git clone https://github.com/ExistofYan/twincat-mcp.git
cd twincat-mcp
.\selftest.bat      # simulated self-check, does not open XAE
.\diagnose.bat      # read-only check of this computer
.\start.bat         # start the server: choose local or LAN the first time, later just double-click
```

The server writes a client configuration to `output/`. Merge its `twincat` entry into your `mcp.json`:

```json
{
  "mcpServers": {
    "twincat": { "type": "streamable_http", "url": "http://127.0.0.1:8001/mcp", "timeout": 300000 }
  }
}
```

Then copy `client/skills/twincat-mcp` into your client's skills folder. The Skill and the server's messages are written in Chinese. For a two-computer setup, see [offline installation and connection](docs/离线安装与连接.md) (Chinese). The HTTP traffic is not encrypted, so use it only on a trusted, isolated network.

## Permission levels

| Level | What it opens | Default |
|:---:|---|---|
| L0 | Status and reference lookups | On |
| L1 | Project analysis, editing code in a copy | On locally; chosen at start-up on a LAN |
| L2 | XAE builds and configuration | On locally; chosen at start-up on a LAN |
| L3 | Read-only monitoring | On locally; chosen at start-up on a LAN |
| L4 | Activate, download, write variables, start/stop | **Off**; opened only by typing `CONTROL` at each start, and actions that can move an axis still need confirmation on the desktop |

## Test status

| Check | Result |
|---|---|
| 2190 self-checks (XAE and ADS are **simulated**) | All passed |
| 300 engineering tasks (project copies, offline simulation and made-up data) | All ran through; 283 of them still need a check in a real environment. See the [results](docs/题库300题结果.xlsx) (Chinese) |
| Real XAE | Some features were used and corrected from the feedback; the corrected version has not been fully retested. Run `onsite_check.bat` first |

This tool does not replace review by an engineer. Do not use it directly on production equipment.

## Layout

| Path | Contents |
|---|---|
| `server/` | Server source |
| `scripts/` | Launch scripts and the XAE worker |
| `client/` | Skill, agent instructions, sample configuration |
| `examples/` | 6-axis servo demo that you can run again |
| `projects/` | Virtual sample projects used by the self-check |
| `tests/` | Self-checks |
| `docs/` | Tool list, function tree, feature list, task results, architecture, installation, extension guide |

## Contributors

- [Yan Tong](https://github.com/ExistofYan): requirements, design, development and testing
- [Claude Code](https://claude.com/claude-code): AI pair programming

## License and credits

MIT. Format data for screens and Scope comes from several public projects, and the feature list drew on TwinCAT-XAE-MCP (Edge Automation). See the [third-party notices](docs/第三方说明.md).

TwinCAT, EtherCAT and TwinSAFE are trademarks of Beckhoff Automation GmbH. This project is not a Beckhoff product.
