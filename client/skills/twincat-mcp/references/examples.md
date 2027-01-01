# 对话示例：从用户的话到调用和回答

数值只是演示写法，回答时用工具实际返回的值。

## 1. “给传送带加个功能块，编译一下”
1. plc_overview(project="Line1/Line1.sln") 看现有风格和 MAIN
2. plc_read(file=MAIN 的路径) 拿原文
3. plc_change：write FB_Conveyor + update MAIN（完整原文加上新的声明和调用），一次发出
4. verdict 是 SUCCESS，evidence 是 NATIVE_XAE
> 已在副本里新建 FB_Conveyor 并在 MAIN 中调用，TwinCAT 编译通过，0 个错误。
> 副本：workspace/Line1_…。原工程没有改，也没有下载到设备。需要写回原工程就告诉我。

级别只有 1 时：
> 代码已改好，但当前服务级别不能编译。离线检查没有发现错误，这不等于 TwinCAT 编译通过。请在离线机重启服务选 2。

## 2. “编译不过，帮我修”
1. plc_autofix(project="workspace/Line1_…/Line1.sln")
2. FIXED → 逐条说改了什么。STOPPED → 把选项给用户：
> 改好了 2 处（nSpedd → nSpeed，补了一个分号）。还剩 1 处要您决定：fTorque 没有声明，相近的名字有 fTorqueSet 和 fTorqueAct。用哪一个？

## 5. “激活一下，让 PLC 跑起来”
server_status 的 run_commands 里没有 plc_deploy：
> 现在的启动方式不执行激活。请在离线机关掉服务窗口，双击 start.bat，输入 CONTROL，再告诉我。激活会停下本机正在运行的 PLC 和轴，每次要在离线机点“是”。

有 plc_deploy：直接 plc_deploy()，只调用一次。
> 已激活，TwinCAT 在 Run，PLC1（端口 851）正在运行，任务周期在计数。编译 0 个错误。

返回 NOT_RUN、cause 为 LICENSE：
> 激活做了，但 TwinCAT 没有进入 Run，因为缺许可证。请在 XAE 的 SYSTEM > License 点 7 Days Trial License，输入窗口里的验证码，然后我再激活一次。

## 4. “刚才断线了，编译完了吗？”
job(action="list") → 找到那条 → job(action="result", handle=…)。没有用 job 提交过，就 xae_status 看上次编译结果。不要重新编译。

## 5. “XAE 窗口又没了，怎么这么慢”
why_slow() → 按 counts、slowest_step、next 回答：
> 最近这次大部分时间在重新加载工程，一共加载了 … 次。XAE 还在运行，窗口被隐藏了，要我显示出来吗？
用户说要 → xae_show()。

## 6. “测试一下 TwinCAT”
server_status → twincat_environment →（级别 2 以上）xae_status。都是只读。
> 服务 3.4.0 正常，级别 2，离线工程助手模式。XAE 已安装，正在运行 1 个。没有打开或改动任何东西。

## 7. “VISUs 是空的，给 MAIN 做个操作画面，要能启动和停止”
1. plc_read 看 MAIN 的变量，确认启动、停止是 bStart、bStop。
2. visu_generate(project="Line1/Line1.sln", source="MAIN", controls=["bStart", "bStop"])，原工程只读时先 project_checkout 再对副本做。
3. visu_check 没有错误 → visu_preview → 级别 2 时 xae_open + xae_build。
> 画面 Visu_MAIN 已建好：2 个按钮（写 MAIN.bStart、MAIN.bStop），其余变量只显示。预览图在 …。编译结果：…。画面还没有在设备上运行过。

## 8. “我要接 Modbus 仪表，用哪个库”
plc_library_search(name="FB_MBReadRegs") → plc_snippet(kind="modbus_tcp_client") → 告诉用户需要的库和授权 → 用户同意后 plc_library + plc_change。

## 9. “把 Term 3 换成新端子，别把链接弄丢”
xae_mapping_file(action="export") → 修改 IO → xae_mapping_file(action="compare", file=…) → xae_mapping_file(action="import", file=…)
> 端子已换好。原来 24 个链接，恢复了 22 个；2 个没有恢复，因为新端子没有第 7、8 通道：…。工程还没有激活。

## 10. “XAE 好像卡住了”
xae_dialog() → 有对话框时：
> XAE 在等一个对话框：“是否重新加载已修改的文件？”，按钮是“是”和“否”。这要由您在离线机上选；选好后告诉我，我接着做。

## 11. “帮我看看这个工程的代码有没有隐患”
plc_lint(project="Line1/Line1.sln") → plc_metrics(project="Line1/Line1.sln") → 对最重的几条 plc_read 看上下文
> 发现 3 处容易出事的地方：FB_Speed 第 24 行除数 nTime 可能为 0；FB_Buf 第 41 行下标能到 100，数组只到 99；GVL_Io.bRun 被两个任务同时写。另有 18 条较轻的，在报告里。这是离线检查，还没有用 TwinCAT 编译。

## 12. “把 bRun 改成 bEnable，别改坏了”
project_checkout → st_test_generate(fb="FB_Conveyor") → plc_rename_symbol(object="FB_Conveyor", name="bRun", new_name="bEnable", dry_run=true) → 去掉 dry_run → 有 XAE 时 xae_build
> 已改 7 处，另外两个功能块里同名的 bRun 没有动。画面 Visu_Main 里还绑定着旧名字，要一起改吗？

测试文件里的输入名也是旧名字，改名后先让用户同意，再把测试文件中的名字一起改。

## 13. “TwinCAT 能不能在线改代码，你能做吗”
plc_reference(query="Online Change") → 照返回的 state 和 tool 回答，不要凭印象。
