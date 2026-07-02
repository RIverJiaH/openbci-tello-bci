# OpenBCI SSVEP Tello Control

本项目用于搭建 OpenBCI 脑电采集、SSVEP 频率识别、Tello 无人机控制的实验链路。

## 项目结构

```text
code/   Python 源码
run/    一键启动脚本
docs/   方案文档和笔记
data/   原始数据和转换后的回放数据，本地保存，不上传 Git
logs/   离线识别和实时识别日志，本地保存，不上传 Git
.venv/  Python 虚拟环境，本地保存，不上传 Git
```

## 常用脚本

```text
run/convert_mat_to_openbci_txt.bat       将 .mat 数据转换为 OpenBCI GUI 可回放 TXT
run/start_bci_server_4freq.bat           启动 4 频率 SSVEP 识别服务
run/start_bci_server_12freq.bat          启动 12 频率数据集识别服务
run/start_raw_eeg_logger.bat             记录 OpenBCI GUI LSL 原始 EEG 数据
run/start_bci_tello_bridge_dryrun.bat    脑电指令到 Tello 控制的 dry-run 验证
run/start_bci_tello_bridge_fly.bat       脑电指令到 Tello 的真实飞行桥接
run/tello_status.bat                     查询 Tello 状态/电量
run/tello_takeoff.bat                    Tello 起飞
run/tello_land.bat                       Tello 降落
run/tello_left_30cm.bat                  Tello 左移 30cm
run/tello_right_30cm.bat                 Tello 右移 30cm
```

## 4 频率控制映射

```text
8Hz  -> forward_or_takeoff -> 起飞；已起飞时前进
10Hz -> turn_left          -> 左转
12Hz -> turn_right         -> 右转
15Hz -> back_or_land       -> 降落
```

## 环境安装

```powershell
cd C:\Users\19340\Desktop\脑机接口
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\code\requirements-bci-tello.txt
```

## 典型启动流程

1. 打开 OpenBCI GUI，使用 CYTON live 或 Playback 启动数据流。
2. 在 Networking Widget 中开启 LSL：

```text
Protocol: LSL
Data Type: TimeSeriesRaw 或 TimeSeriesFilt
Name: obci_eeg1
Type: EEG
```

3. 运行 `run/start_bci_server_4freq.bat`。
4. 先运行 `run/start_bci_tello_bridge_dryrun.bat` 验证识别结果。
5. 安全确认后运行 `run/start_bci_tello_bridge_fly.bat`。

## 注意事项

- `.venv`、`data`、`logs` 不上传 GitHub。
- 真实飞行前先检查 Tello 电量、场地安全和 dry-run 输出。
- 普通 Tello 通常一次只能连接一台 Wi-Fi；多机控制建议使用 Tello EDU 或同一路由器网络。

