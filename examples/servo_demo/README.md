# 6 轴伺服演示

README 顶部的动图由这里的脚本生成，不需要 TwinCAT，也不连接设备。

1. `python examples/servo_demo/record.py`：在 `workspace/DemoArm` 生成 6 轴 CiA402 伺服工程，检查画面，跑自带的 11 个测试，再用离线模拟器按 1 ms 周期运行 13 秒，写出 `data.json`。会删除并重建 `workspace/DemoArm`。
2. 在本文件夹执行 `npm i three@0.188.0 playwright`，再 `node render.js`：把每一帧画成 PNG（英文版设 `LANG2=en`）。
3. `ffmpeg -framerate 12 -i f/%04d.png -vf scale=1080:-1 -c:v libwebp_anim -q:v 62 -loop 0 demo_servo.webp`

位置、速度、状态字和切断原因都来自工程里的 ST 代码和自带的仿真电机。机械臂只是示意，由算出的关节位置驱动。画面是生成的 `Visu_ServoMain` 的离线预览，不是 XAE 截图。
