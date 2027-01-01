# 现场总线、批量操作、C++、TcCOM、变体、库版本（级别 2）

全部只改工作区里的工程，自动保存，不接触总线。证据：在模拟环境测试；调用的接口名已和 3.1.4024 的 TCatSysManagerLib 核对；没有在真实 XAE 中运行过。做完用 xae_tree、xae_item_xml 读回核对，再请用户在 XAE 里看一眼。

目录：一 批量 · 二 CANopen · 三 PROFINET · 四 PROFIBUS 和 DeviceNet · 五 网络变量 · 六 C++ 和 TcCOM · 七 变体 · 八 Analytics · 九 库版本 · 十 不做的

## 扫描 IO 并绑定到 NC 和 PLC（级别 2）
1. 前提：离线机用 start.bat 启动并输入 CONTROL；从站上电，网线插在主站网口；TwinCAT 在 Config 模式。返回 OFFLINE_MODE 就告诉用户怎么启动，不要用 xae_item_xml、xae_batch 绕。
2. io_scan(target="all")：找网口 → 加入主站 → 扫描全部从站 → 给出 drives 和 io_channels。
   | code | 怎么办 |
   |---|---|
   | NOT_CONFIG | TwinCAT 在 Run。先问用户现场能不能停，同意后加 to_config=true（会停掉 PLC、NC 和 IO） |
   | AMBIGUOUS | 有几个网口：把 found 给用户选，再给 index |
   | NO_DEVICES、NO_BOXES | 没扫到，工程没变：把 hint 里的检查项给用户，不要反复扫 |
   | OBJECT_EXISTS | 工程里已有从站：用 target="compare" 看差别，不要删掉重来 |
   返回 no_description 说明缺设备描述文件（ESI），要向厂家要 .xml。
3. io_bind(dry_run=true) 给用户看 io 和 axes 两张表，再去掉 dry_run。
   - 每个 IO 通道生成一个变量（默认 GVL_IO；已有手写的 GVL_IO 时用 GVL_IoBind），注释写着端子和通道。
   - 自己起名或接到已有变量：points=[{"io": "TIID^…^Channel 1^Input", "var": "bEStop"}]；带点的（GVL_Hand.bStart）是已有变量。只接列出的加 auto=false。
   - 驱动器：drives=[{"drive": "Drive 5", "axis": "J1", "axis_ref": "GVL_Axis.stAxis1", "motor": {…}}]。motor 的四个数向用户要（见 motion.md），没有就先不给，todo 会写明还没有标度，这时不能使能。
   - 状态位、控制位默认不绑定，要就给 include="all"。
4. result=BOUND 才是全部读回一致；PARTIAL 看 failed 和 axes 里的 problems。NOTHING_TO_BIND 是都已经接好。
5. 名称对不对要现场逐点核对接线。扫描后 TwinCAT 停在 Config，要运行得激活（runtime.md）。

## 一、批量：xae_batch
一次最多 200 步，先检查全部步骤再执行，最后保存一次。
| op | 必填 | 说明 |
|---|---|---|
| add | parent、name、subtype | 通用新建，info 可选；before 指定插在哪个节点前 |
| box | parent、name、product | EtherCAT 端子，product 如 EL1008-0000-0017 或 EL1008-latest；before 同上 |
| set | path、values | 同 xae_set_values |
| link / unlink | a、b | 变量链接；链接完会从映射读回。unlink 不给 b 就取消 a 的全部链接 |
| rename、delete、disable、enable | path（rename 还要 name） | |
| fieldbus | kind、name 等 | 与 fieldbus_add 的参数相同，开始前先检查 |
| xml | path、xml | 把一段 XML 写入节点，同 xae_set_item_xml；优先用 set |

例：
xae_batch(steps=[
 {"op": "box", "parent": "TIID^Device 1 (EtherCAT)", "name": "Term 1 (EK1100)", "product": "EK1100-0000-0017"},
 {"op": "box", "parent": "TIID^Device 1 (EtherCAT)^Term 1 (EK1100)", "name": "Term 2 (EL1008)", "product": "EL1008-0000-0017"},
 {"op": "link", "a": "TIPC^PLC1^PLC1 Instance^PlcTask Inputs^MAIN.bStart", "b": "TIID^Device 1 (EtherCAT)^Term 1 (EK1100)^Term 2 (EL1008)^Channel 1^Input"}])

看返回：failed 大于 0 时逐条看 results；links_not_read_back 不为空时用 xae_mapping 核对。返回 BAD_NODE 时工程已恢复到调用之前，改正那一步后重发全部步骤。PLC 变量要先编译一次才能链接。

## 二、CANopen（EL6751）
1. fieldbus_add(kind="canopen_master", name="Device 2 (EL6751)")
2. fieldbus_config(action="baudrate", path="TIID^Device 2 (EL6751)", kbit=500)
3. 有 DBC：fieldbus_config(action="dbc_import", path=…, file="workspace/X/net.dbc")。没有：fieldbus_add(kind="canopen_node", name="Node 5", parent="TIID^Device 2 (EL6751)", address=5)
4. xae_tree 看节点下的 PDO 变量 → xae_batch 链接。
波特率、节点号、COB-ID 要取自用户的资料。

## 三、PROFINET
1. fieldbus_catalog() 看本机有哪些 GSDML；没有时请用户把厂商文件放进 TwinCAT\3.1\Config\Io\Profinet 或工作区。
2. fieldbus_catalog(file="xxx.xml")：access_points 是接入点（module_ident），modules 是模块和序号。加 access_point 只列这个接入点能用的模块。
3. fieldbus_add(kind="profinet_controller", name="PN 控制器")；倍福端子用 profinet_controller_el6631 等。
4. fieldbus_add(kind="profinet_box", name="站 1", parent="TIID^PN 控制器", file="xxx.xml", module_ident="0x00000003")
5. 模块加在站点的 API 节点下：先 xae_tree(path="TIID^PN 控制器^站 1", depth=2) 找到它，再 fieldbus_add(kind="module", name="Slot 1", parent=…, position=序号)。
第三方站点用子类型 9121，编号取自 TwinCAT 2 的官方表；创建失败时请用户在 XAE 里手动加一个，再用 xae_tree 看它的 subtype，用 subtype 参数覆盖。

## 四、PROFIBUS、DeviceNet
- fieldbus_add(kind="profibus_master", name=…) → fieldbus_add(kind="profibus_box", name="站 44", file="xxx.gsd", parent=…, address=44)；倍福耦合器用 profibus_bk3120。
- 改站地址：fieldbus_config(action="address", path=…, address=45)。返回 NOT_APPLIED 就看 xae_item_xml 里的地址元素，用 xae_set_values 改。
- DeviceNet 同样：devicenet_master、devicenet_box。

## 五、网络变量（EAP）
fieldbus_add(kind="eap", name="EAP") → kind="eap_publisher" 或 "eap_subscriber"，parent 为 EAP → kind="variable"，parent 为发布端或订阅端，data_type="INT"。
任务的过程映像变量也用 kind="variable"，parent 为 TIRT^任务名^Inputs 或 ^Outputs；任务要带过程映像（tc_task_set(create=true, with_image=true)）。

## 六、C++ 和 TcCOM
- cpp_project(action="create", name="Drv") → add_module(project="Drv", name="Mod") → codegen → build。需要 XAE 所在电脑装有 Visual Studio 的 C++ 组件和 WDK；只有 TcXaeShell 时 create 会失败，如实告诉用户。
- 模块代码（.cpp、.h）和输入、输出、参数用 cpp_read、cpp_edit、cpp_file、cpp_module，见 cpp.md。
- 返回 CUSTOM_BUILD_EVENT：工程编译时会执行别的程序，把 events 给用户看，由用户自己在 XAE 里编译。
- TcCOM 实例：tc_module(action="add", name="Obj1", module="类 GUID 或模块名") → tc_module(action="task", path=…, task="PlcTask") → 需要 ADS 读参数时 tc_module(action="symbols", path=…)。

## 七、变体
tc_variant(action="define", variants=["Small", "Large"]) → tc_variant(action="disable", variant="Small", path="TIID^…^Term 5") → 编译前 tc_variant(action="select", variant="Large")。disable 会先切到该变体再切回来。删除：tc_variant(action="remove", variants=["Small"], remove_groups=[…])；当前选中的变体返回 IN_USE，先切到别的。

## 八、Analytics
tc_analytics(action="add", kind="logger", name="Log1") 只建记录器。记什么、写到哪里在 XAE 里设，或用 xae_item_xml 看到元素后 xae_set_values。运行要 TF3500 授权。

## 九、库版本
plc_library_lock(action="list") 看占位符现在解析到哪个版本；action="set", name="Tc2_MC2", version="3.3.52.0" 固定一个；action="freeze" 固定全部。版本必须已经安装，用 plc_libraries_installed 查。换版本后要重新编译并复测。

## 十、不做的
把工程下载到设备、发布 C++ 驱动、签名证书、修改 TwinSAFE（任何工具都返回 SAFETY_READ_ONLY）。
