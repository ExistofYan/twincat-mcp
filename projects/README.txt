只放允许分析的工程副本（整个解决方案文件夹，含 .sln）。这里的文件永远只读。
自检样例，请保留：
  DemoCounter.TcPOU、DemoMachine   手写的文本样例，用于分析
  ReducerQualityDemo               减速机判定示例，含 10 个冻结用例
  JointSampleDemo                      虚拟样本检查，含 12 个冻结用例；全部是虚拟输入，没有映射 IO，阈值是测试示例，不是产品保护值
这几个样例是文本工程，XAE 可能打不开；真实编译测试请用 tc_new_project 新建工程（onsite_check.bat 会自动这样做）。
需要修改时用 project_checkout 复制到 workspace 再改。
局域网模式下，开放级别 1 及以上才允许对端读取本文件夹。
