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
| `switch.摆风` / `夜灯` / `负离子` / `换气` | V1/V2 状态位与开关命令 |
| `switch.干燥` / `安心沐浴` / `弱暖` / `强暖` / `取暖` | type 40 状态解析与 `remoter.js` 命令 |
| `switch.除味` / `上下摆风` / `左右摆风` / `风随人动` / `风避人吹` | V2 状态位与命令 |
| `switch.延时关` | 命令 14；V2 状态 `BATH_DELAY_CLOSE` 大于 0 时为开 |
| `button.待机` / `亮度+` / `亮度-` / `强吹风` / `吹风` / `吹风模式` | 相对或模式命令 |
| `button.延时关` / `温度+` / `温度-` / `雷达` / `设置` / `查询状态` | 主包命令表中的命令；延时没有时长档位 |
| `sensor.照明亮度` 等 | 亮度、档位、延时关、除味档位、设定温度、环境温度、RSSI |
| `binary_sensor.在线` / `蓝牙连接` | 最近是否收到该设备蓝牙状态 |

`package-remoter/cool-bath` 不在本次 `__APP__.wxapkg` 主包内。主包只给出命令号和状态字段，没有延时关的时长选项，也没有雷达、设置、除味、摆风方向这些页面文案。恢复出厂 `FACTORY` 只出现在型号 `07`/`e7` 的摇杆中键，未做成用户实体。
