# AmazingHand Windows 上位机

窗口左侧显示摄像头，右侧显示拇指、食指、中指和无名指的弯曲百分比，底部显示 CANopen 报文。程序使用 OpenCV、MediaPipe 和 PySide6，并直接读取仓库根目录的 [project.xdd](../project.xdd)。

## 安装与启动

1. 安装 **64 位 Python 3.12**，安装时保留 Windows 的 `py` 启动器。摄像头用于手势识别，发送测试帧只需要电脑。
2. 克隆完整分支，或在 GitHub 选择 `team/dev` 后下载 ZIP 并解压。保留 `host` 与 `project.xdd` 的相对位置。
3. 双击 **[start_hand_console.cmd](start_hand_console.cmd)**。首次启动需要联网。脚本会在 `host` 下创建 `.venv`，安装依赖并下载 Google 的预训练手部模型。

也可以在 PowerShell 里手动安装和运行。下面假设已把仓库克隆到 `G:\AmazingHand-team`。

```powershell
cd G:\AmazingHand-team\host
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
.\.venv\Scripts\python.exe -B .\hand_console_qt.py
```

摄像头编号默认为 `0`。如有多个摄像头，可以指定编号。

```powershell
.\.venv\Scripts\python.exe -B .\hand_console_qt.py --camera 1
```

## 验证四指收发

1. 点击 **进入手势模式**。日志应显示启动节点的 NMT 命令和模式切换。
2. 点击 **发送测试帧**。发送和反馈记录都应显示 `0 / 750 / 0 / 0`，对应食指弯曲 75%。
3. 点击 **开启摄像头**，勾选 **跟随手势发送**。只弯食指时，第二个数应上升。整只手移出画面后，暂停发送新的四指目标。
4. 点击 **切回待机**，结束自动发送。点击 **清空记录** 可重新观察报文。

## 和对象字典的对应关系

下表按默认节点号 `1` 展示。程序通过 `--node-id` 可指定其他模拟节点号，报文 ID 随字典中的 `$NODEID` 重新计算。固件当前的 CAN 波特率为 **500 kbit/s**。

| 方向 | CAN ID | 对象与数据 |
| --- | --- | --- |
| 电脑 → 模拟节点 | `0x000` | NMT 启动，数据为 `01 01` |
| 电脑 → 模拟节点 | `0x301` | RPDO2，`0x2010:00`。模式 `0` 为待机，`1` 为手势模式 |
| 电脑 → 模拟节点 | `0x201` | RPDO1，`0x2001:02` 至 `0x2004:02`。四个小端有符号 16 位整数 |
| 模拟节点 → 电脑 | `0x181` | TPDO1，`0x2001:01` 至 `0x2004:01`。四个小端有符号 16 位整数 |

本项目按 **0～1000 的弯曲量**解释四指数据，`0` 为伸直，`1000` 为完全弯曲。模拟反馈回传的是执行指令值。

当前程序运行在虚拟 CAN 里。虚拟节点按 PDO 已启用的配置工作。实板联调时，需要在固件中启用对应的 RPDO 和 TPDO，接上 USB-CAN 适配器，并验证 STM32 的 PWM 换算和超时处理。普通三线 SG90 的机械角度需要额外传感器才能实测。
