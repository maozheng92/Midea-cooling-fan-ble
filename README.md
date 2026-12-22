# 美的凉霸 Home Assistant 集成

这是美的照明 HOMLUX 小程序中 **凉霸** 的 Home Assistant 自定义集成。设备通过 **蓝牙** 通信，状态来自设备广播或 GATT 通知，而不是只做乐观开关。

This is a custom Home Assistant integration for the Midea 凉霸 (cooling fan) controlled by the 美的照明HOMLUX mini program over Bluetooth.

## 安装 / Install

1. 把 `custom_components/midea_coolbath` 复制到 Home Assistant 配置目录的 `custom_components/`。
2. 确认主机或蓝牙代理已启用 Bluetooth。
3. 重启 Home Assistant。
4. 在 **设置 → 设备与服务 → 添加集成** 中选择 **Midea Cool Bath**，或等待蓝牙自动发现。

Copy `custom_components/midea_coolbath` into your Home Assistant `custom_components` folder, enable Bluetooth, restart, then add the integration.

## 蓝牙要求 / Bluetooth

- 状态回读依赖 BLE 广播。V2 凉霸使用厂商 ID `0x06A8`。
- 控制指令与小程序相同：优先 GATT（服务 UUID 前缀 `0000AAAA`），否则由本机蓝牙适配器发送加密广播命令帧 + END 帧。
- ESPHome Bluetooth proxy 可以扫描和 GATT 连接，但通常不能替 HA 主机发射控制广播。广播控制需要支持 LE Advertising 的本地 BlueZ 适配器。

## 实体 / Entities

设备名称默认 **凉霸**，连接方式为蓝牙。首页开关对应灯光实体 **照明**。

| 实体 | 功能 |
| --- | --- |
| `fan.凉霸` | 强吹风、吹风、换气；关闭发送待机 |
| `light.照明` | 照明开关；亮度来自状态回读 |
| `switch.摆风` / `夜灯` / `负离子` / `换气` | 对应状态位与开关命令 |
| `button.待机` / `亮度+` / `亮度-` / `强吹风` / `吹风` | 小程序中的相对或模式命令 |
| `sensor.照明亮度` 等 | 亮度、档位、延时关、环境温度、RSSI |
| `binary_sensor.在线` / `蓝牙连接` | 最近是否收到该设备蓝牙状态 |

未在当前主包中恢复的分包页面细节见集成说明：`package-remoter/cool-bath` 不在本次 `__APP__.wxapkg` 主包内，因此页面级交互以主包协议、设备配置和状态解析为准。
