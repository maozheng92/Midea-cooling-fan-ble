# Midea Lighting ble

这是美的照明 HOMLUX 小程序中 **凉霸** 的 Home Assistant 自定义集成。设备通过 **蓝牙** 通信，状态来自设备广播或 GATT 通知，而不是只做乐观开关。

This is a custom Home Assistant integration for the Midea 凉霸 (cooling fan) controlled by the 美的照明HOMLUX mini program over Bluetooth.

## 安装 / Install

1. 把 `custom_components/midea_coolbath` 复制到 Home Assistant 配置目录的 `custom_components/`。
2. 确认主机或蓝牙代理已启用 Bluetooth。
3. 重启 Home Assistant。
4. 在 **设置 → 设备与服务 → 添加集成** 中选择 **Midea Lighting ble**，或等待蓝牙自动发现。

Copy `custom_components/midea_coolbath` into your Home Assistant `custom_components` folder, enable Bluetooth, restart, then add the integration.

## 蓝牙要求 / Bluetooth

- 状态回读依赖 BLE 广播。V2 凉霸使用厂商 ID `0x06A8`。空闲时设备会重复发送相同状态包；集成按每一包刷新在线状态，避免长时间不操控后实体变为不可用。
- 控制指令优先走 GATT（服务 UUID 前缀 `0000AAAA`）。写完后保持连接约 5 秒，这期间再操作会复用同一条连接。5 秒没有新指令后断开约 2 秒，让设备恢复状态广播，实体遥控同步开关，然后再重新保持连接。若暂时找不到可连接设备，会先主动扫描再重试。
- 只有 GATT 连不上时，才由本机蓝牙适配器发送加密广播命令帧 + END 帧。
- ESPHome Bluetooth proxy 可以扫描和 GATT 连接，但通常不能替 HA 主机发射控制广播。广播回退需要支持 LE Advertising 的本地 BlueZ 适配器。

## 实体 / Entities

设备名称默认 **凉霸**。V2 广播不携带商品型号，协议型号是占位符 `0`；这类设备在 Home Assistant 中显示为 **凉霸 B3P**，制造商仍为 **美的**。V1 设备信息继续带上真实型号字节（如 `03`/`07`/`23`/`63`/`e7`）。连接方式为蓝牙。首页开关对应灯光实体 **照明**。

实体按 `package-remoter/cool-bath` 的 `getFunSupport` 创建。每台设备都会有风扇（速度对应强吹风、弱吹风）、照明、待机、强吹风/弱吹风按钮，以及在线/蓝牙/信号/吹风档位。其余实体只在对应能力位为真时创建：

| 能力来源 | 规则 |
| --- | --- |
| V2 `functionDes` 非空 | 第 1 字节 bit0 换气、bit1 摆风、bit5 夜灯、bit6 负离子；第 2 字节 bit0 除味。`getFunSupport` 仍把温度标为支持，但 cool-bath 页不显示温度 |
| V1 且 `functionDes` 为空 | 型号字节 bit1 摆风、bit5 夜灯、bit6 负离子、bit7 除味、bit0 温度；换气恒为支持。cool-bath 页同样不显示温度 |
| `functionDes` 与型号都空 | 不猜测商品型号；只保留始终显示的强吹风、弱吹风、开机/待机、照明 |
| V1 型号 `07` / `e7` | 主包 `deviceConfig` 摇杆亮度；cool-bath 页本身没有亮度按钮 |

夜灯与照明在 cool-bath 页是两个独立开关，命令分别是 `BATH_NIGHT_LAMP`（8）和 `BATH_LAMP`（6），状态位也分开。有夜灯能力时，集成把这两档收进 `light.照明`：请求亮度 ≤128 走夜灯，>128 走照明；`turn_on` 不带亮度时打开照明。两档互切时先打开目标灯，等状态回读后若另一档仍亮再关掉，避免先关灯再开。状态属性仍回读 `bath_lamp` 与 `bath_night_lamp`。协议没有夜灯亮度步进，因此不把 `BATH_BRIGHT` 或亮度加减用在这两档上。

V1 `e7` 同时具备夜灯位和摇杆亮度。把 Home Assistant 亮度改成夜灯/照明两档会丢掉 `BATH_BRIGHT` 与 `BATH_BRIGHT_PLUS`/`MINUS`，所以 `e7` 保持原来的亮度路径，并继续创建 `switch.夜灯`。V1 `07` 有亮度、无夜灯，不受影响。

| 实体 | 何时创建 |
| --- | --- |
| `fan.凉霸` | 始终。速度对应强吹风、弱吹风，不把这两档做成预设。有换气能力时预设为换气。有摆风能力时暴露 oscillating（摆风）。摆风状态来自广播和 GATT 通知里的 `BATH_SWING`（cool-bath `updateView` 同一字段），切换发送 `BATH_SWING`。关闭发送待机 |
| `light.照明` | 始终。无夜灯时为开关。有夜灯且不是 V1 `07`/`e7` 时为两档亮度：低档 `BATH_NIGHT_LAMP`（亮度 128），高档 `BATH_LAMP`（亮度 255）。V1 `07`/`e7` 仍用 `BATH_BRIGHT` 与亮度加减 |
| `switch.负离子` / `换气` / `除味` | 对应能力位为真 |
| `switch.夜灯` | 仅 V1 `e7`：该型号同时有夜灯和真实亮度加减，夜灯不能并进亮度滑条 |
| `button.待机` / `强吹风` / `弱吹风` | 始终 |
| `button.亮度+` / `亮度-` | 仅 V1 `07`/`e7` |
| `sensor.吹风档位` / `信号强度` | 始终，状态回读 |
| `sensor.换气档位` / `除味档位` / `照明亮度` | 对应能力或亮度支持 |
| `sensor.环境温度` | 不创建。cool-bath 页没有温度显示；`getFunSupport` 的 temperature 位不会让页面画出温度。升级后会去掉已登记的 `环境温度` 实体。不把 `BATH_TEMPERATURE` 或其它字节当成室温 |
| `binary_sensor.在线` / `蓝牙连接` | 始终 |

商品名凉霸 B3P 不是协议型号，也不会从型号字节 `0` 反推能力。V1 看广播型号字节，V2 看 `functionDes`。延时关、上下/左右摆风、风随人动、风避人吹没有出现在 cool-bath 的能力规则里，因此不创建这些实体。状态解析仍保留这些字段。

浴霸功能不在本集成中：干燥、安心沐浴、弱暖、强暖、取暖、温度加减、设定温度、雷达、设置。恢复出厂 `FACTORY` 只出现在型号 `07`/`e7` 的摇杆中键，未做成用户实体。
