# 可视化画面参考（PLC 工程里的 VISUs）

适用于 TwinCAT PLC HMI（.TcVIS 画面，TargetVisu / WebVisu 显示）。TwinCAT HMI（TE2000，浏览器网页工程）是另一个产品，没有工具；用户只说“HMI”时先问清是哪一种。

目录：一 选哪个工具 · 二 控件 · 三 完整例子 · 四 属性 · 五 动作 · 六 可复用画面 · 七 下拉框和多语言 · 八 让 XAE 建客户端 · 九 检查报错 · 十 说明

## 一、选哪个工具
| 要做什么 | 工具 |
|---|---|
| 列出画面、看某个画面的控件和 id | visu_read(project) / visu_read(project, name) |
| 由变量自动排一个画面 | visu_generate(project, source, controls) |
| 按指定布局新建，或整页重写 | visu_write(project, name, elements)；重写加 overwrite=true，先问用户 |
| 加、改、删、复制、对齐控件 | visu_edit(project, name)，几种修改放一次 |
| 画面改名、复制、移除 | visu_page(project, action, name) |
| 起始画面、按窗口缩放 | visu_manager(project, start_visu="Visu_Main", best_fit=true) |
| 检查绑定、类型、重叠、引用 | visu_check(project) |
| 中文乱码 | 见下面“中文乱码” |
| 灯不显示、3.9 及以前生成的画面 | visu_manager(project, repair=true) |
| 看布局 | visu_preview(project, name)，把返回的文件告诉用户 |
| 查控件的属性名 | visu_types(type="Slider") |

写操作只对 workspace 副本有效。工程在 projects/ 或 @名称/ 下时先 project_checkout。画面管理器、全局文本列表和可视化库缺少时会自动补上，不用另外添加。

## 二、控件（type 的取值）
| 绑定 | 控件 |
|---|---|
| BOOL（variable） | Lamp、PushSwitch、PushSwitchLed、DipSwitch、PowerSwitch、RockerSwitch、RotarySwitch、Checkbox |
| 数值（variable） | Slider、SpinControl、Bar、Meter180、Meter360、ProgressBar、ComboBoxInteger |
| 文字里显示变量（text + text_variable） | Rectangle、RoundedRectangle、Ellipse、TextField、Button、Image |
| 不绑定变量 | Label、Line、GroupBox、Frame |

其他类型（Table、TabControl、Polygon、RadioButton、报警表、曲线等）可以读取、移动、删除，但不能新建，请用户在 XAE 中加。

位置单位是像素，左上角为 0,0。没给宽高就用默认尺寸。Line 用 x、y、x2、y2。

## 三、完整例子
下面的变量要换成工程里真实存在的名字，先用 plc_read 核对：
```json
{"project": "workspace/Line1/Line1.sln", "name": "Visu_Main", "elements": [
  {"type": "Label", "x": 20, "y": 10, "width": 300, "text": "输送线", "font_size": 20, "bold": true},
  {"type": "Lamp", "x": 20, "y": 60, "variable": "MAIN.bRunning", "style": "Green"},
  {"type": "Button", "x": 80, "y": 60, "text": "启动（按住）", "tap_variable": "MAIN.bStart"},
  {"type": "TextField", "x": 210, "y": 60, "width": 160, "text": "速度 %.1f", "text_variable": "MAIN.fSpeed"},
  {"type": "TextField", "x": 210, "y": 100, "width": 160, "text": "设定 %.1f", "text_variable": "MAIN.fSetSpeed",
   "actions": [{"action": "write", "min": "0", "max": "100", "input": "Numpad"}], "tooltip": "输入设定速度 (0~100)"},
  {"type": "Meter180", "x": 400, "y": 60, "variable": "MAIN.fSpeed", "scale_start": 0, "scale_end": 100}
]}
```

## 四、常用属性
- 文字：text；含 %s、%d、%.2f 时显示 text_variable 的值。text 里的格式要和变量类型一致：整数 %d，实数 %.1f，字符串 %s。
- 颜色：#RRGGBB。fill_color、frame_color、text_color；color_variable（BOOL）为 TRUE 时换成 alarm_color。
- 显示和可用：hide_variable 为 TRUE 时隐藏；disable_variable 为 TRUE 时不能操作。
- 运动：move_x_variable、move_y_variable（像素）、rotation_variable（度）。
- 刻度和量程：Slider、Bar、Meter180、Meter360 用 scale_start、scale_end、main_tick、sub_tick（后三个还有 unit）；不给 main_tick 时按量程自动取合适的间隔；ProgressBar 用 min、max；SpinControl 用 min、max、step。
- 灯和开关颜色：style，取 Yellow、Red、Green、Blue、Gray。
- 开关：mode="TOGGLE" 保持，mode="TAP" 点动。

说明文字：一律写在控件的 tooltip，不写进输入框的对话框标题。标题在 XAE 里是表达式，文字写进去会报“无效的表达式配置”；只有变量名（如 GVL_Text.sTitle）才能作标题。旧画面用 plc_autofix 一次改好。

## 五、动作
| 需要 | 写法 |
|---|---|
| 按住为 TRUE，松开为 FALSE | "tap_variable": "MAIN.bStart" |
| 点一下取反 | "toggle_variable": "MAIN.bAuto" |
| 弹出输入框 | "actions": [{"action": "write", "min": "0", "max": "100"}] |
| 换画面 | "actions": [{"action": "open_visu", "visu": "Visu_Setup"}] |
| 执行一句 ST | "actions": [{"action": "st", "code": "MAIN.nCount := 0;"}] |
| 切换语言 | "actions": [{"action": "language", "language": "English"}] |

启动、停止这类命令优先用 tap_variable，不用 toggle_variable，避免画面断开时命令一直保持。画面按钮不能代替急停和安全功能；用户要“急停按钮”时说明这一点。

## 六、可复用画面（同一个功能块有多个实例）
1. visu_generate(project, source="FB_Motor") 生成带接口的画面 Visu_FB_Motor。
2. 在主画面里每个实例放一个 Frame："visu": "Visu_FB_Motor"，"params": {"fbMotor": "MAIN.fbMotor1"}。接口变量名以 visu_read 返回的为准。

## 七、下拉框和多语言
- 下拉框：plc_textlist(project, action="write", name="Modes", rows=[{"id": "0", "text": "手动"}, {"id": "1", "text": "自动"}])，控件写 "type": "ComboBoxInteger"，"variable"，"text_list": "Modes"。
- 画面上的静态文字补译文：plc_textlist(project, action="read") 看现有文字 → plc_textlist(project, action="translate", languages=["English"], rows=…)。

## 八、让 XAE 建客户端（级别 2）
画面要在控制器屏幕或浏览器里显示，工程里要有客户端对象：xae_visu_create(kind="target_visu") 或 xae_visu_create(kind="web_visu")。XAE 会同时建立 VISU_TASK。显示客户端通常需要 TF1800（TargetVisu）或 TF1810（WebVisu）授权，请用户确认。运行和下载属于规则 6，由现场工程师做。

## 九、检查报错怎么改
| 提示 | 处理 |
|---|---|
| 变量不存在 | plc_read 核对名字；全名要带程序或 GVL 名，如 MAIN.bStart |
| 类型不合适 | 灯和开关要 BOOL，仪表和滑块要数值；换控件或换变量，不要为此改 PLC 变量类型 |
| 占位符不匹配 | 改 text 里的 %d、%.1f、%s |
| Frame 缺参数 | visu_read 看目标画面的接口，补 params |
| 重叠或越界 | visu_edit 的 align，或改 x、y |
| IN_USE | 画面还被 Frame 或动作引用，先用 visu_edit 改掉引用 |

## 十、汇报时说清楚
- 新建或改了哪个画面，哪些控件会**写**变量（逐个列出变量名）。
- 预览是示意图，外观以 XAE 为准。
- 没有真实编译（NATIVE_XAE）就不要说画面可用；第一次在这台电脑上用时，请用户在 XAE 里打开画面看一眼。

## 中文乱码
编辑器里正常、激活后显示成 Öá 这类字符，说明工程没有启用 Unicode。服务 4.2 起自动处理，不需要用户在 XAE 里勾选：
1. xae_build：发现画面有中文就写好 Use Unicode strings 勾选项和编译定义 VISU_USEWSTRING，重新加载并清理重编，返回 unicode_enabled。只想改文件时用 visu_manager(project, repair=true)，它也会修字体和灯样式。
2. visu_check：没有乱码相关的问题。提示“STRING 变量里有中文”时，把该变量改成 WSTRING，中文改用双引号，例如 wsText : WSTRING(40) := "运行"。
3. 编译 0 错误后，请用户重新激活并下载，再看画面。只做在线修改不会生效。
勾选项存在 .plcproj 里。管理器文件 .TcVMO 里的 UseUnicodeStrings 总是 Undefined，不要据此判断，也不要去改它。
