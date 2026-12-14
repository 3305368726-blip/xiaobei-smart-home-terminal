# 小北智能家居终端

小北是一台按键式智能家居语音终端。ESP32-S3 采集温湿度、空气质量、光照和人体存在状态，通过 MQTTS 上报给用户自写上位机；按键语音通过独立 WSS 链路完成 ASR、DeepSeek 对话和 `stella` 女声 TTS。

第一版支持单家庭、多终端。每台终端使用独立 `device_id`、语音 Token 和 MQTT 账号；云端注册表保存房间名称。项目不包含外部灯、插座等设备控制，也不内置上位机页面。

## 项目目标

- 家庭环境传感器每 5 秒上报，PIR 状态变化时立即上报。
- 上位机通过标准 MQTT TLS、QoS 1 和 retained 消息获取最新状态。
- 语音回答本机或其他已注册房间的传感器问题，并保留天气、时间和简短闲聊。
- 设备离线、传感器不可用或数据超过 15 秒时明确说明，不得编造。
- 语音 WSS 与遥测 MQTTS 独立运行，一条链路故障不得阻断另一条。

## 当前实现状态

- ESP32-S3 已实现 I2S 麦克风、MAX98357A 播放、SSD1315 OLED 眼睛、高电平按键和 Wi-Fi。
- 已接入 DHT22、CJS-701、光敏模块和 HC-SR501。
- 固件新增 MQTTS 遥测模块、LWT、retained 状态和 5 秒发布任务。
- 云端新增多终端注册表、遥测缓存、本机/房间传感器查询和 MQTT 后台订阅。
- 当前固件、服务端、部署和测试均不包含门体、门锁或舵机控制能力。
- 校园知识库和校园助理代码已归档到 `archive/campus-assistant/`。

## 系统架构

```text
ESP32-S3
  ├─ WSS + Bearer Token ──> Caddy :443 ──> FastAPI :8100
  │                                      ├─ DeepSeek ASR
  │                                      ├─ DeepSeek deepseek-flash
  │                                      └─ DeepSeek TTS
  │
  └─ MQTTS :8883 ─────────> Mosquitto
                              ├─ 用户上位机订阅遥测
                              └─ FastAPI gateway 订阅最新快照
```

录音为 16 kHz、16-bit、单声道 PCM；TTS 为 24 kHz、16-bit、单声道 PCM。传感器原始音频和完整对话正文不写入服务器磁盘。

## 硬件

| 器件 | 型号/用途 |
|---|---|
| 主控 | ESP32-S3-DevKitC-1 / ESP32-S3-WROOM-1 |
| 麦克风 | INMP441 I2S |
| 功放 | MAX98357A I2S |
| 扬声器 | 4Ω 3W 或 8Ω 2W |
| 显示 | SSD1315 0.96 寸 128×64 OLED |
| 按键 | 按下输出高电平 |
| 温湿度 | DHT22 / AM2302 |
| 空气质量 | CJS-701 |
| 光照 | 光敏模块 AO |
| 人体 | HC-SR501 |

### GPIO

| 功能 | ESP32-S3 |
|---|---:|
| INMP441 BCLK / WS / DATA | GPIO4 / GPIO5 / GPIO6 |
| MAX98357A BCLK / LRC / DIN | GPIO16 / GPIO15 / GPIO17 |
| 按键 | GPIO7，按下高电平 |
| OLED SDA / SCL | GPIO11 / GPIO12 |
| HC-SR501 OUT | GPIO21 |
| 光敏 AO | GPIO1 / ADC1_CH0 |
| CJS-701 ESP RX / TX | GPIO41 / GPIO40 |
| DHT22 DATA | GPIO2 |

接线图：

- [整机接线 SVG](docs/wiring.svg)｜[PNG](docs/wiring-preview.png)
- [麦克风与功放专项 SVG](docs/audio-wiring.svg)｜[PNG](docs/audio-wiring-preview.png)
- [固件构建、烧录与串口配置](firmware/README.md)

MAX98357A 必须使用 5V 供电，扬声器只接 `OUT+ / OUT−`，任何一端都不能接地。DHT22 数据线使用 5.1kΩ 上拉到 3.3V；模块已有上拉时不要重复添加。

### 现有语音主板 v1.2

现有 100 × 80 mm 双层板仍可作为智能家居终端底板，包含 ESP32-S3 DevKit 插装位、INMP441、MAX98357A、OLED、按键和扬声器端子。环境传感器通过板外排针接入 GPIO1/2/21/40/41。

- [Gerber](hardware/eda/xiaobei-mainboard-20261205-gerber-v1.2.zip)
- [嘉立创 EDA 工程](hardware/eda/xiaobei-mainboard-20261205-final-v1.2.epro2)
- [PCB 顶面](hardware/eda/pcb-final-v1-2-top.png)
- [原理图](hardware/eda/xiaobei-schematic-v1.png)

## MQTT 接口

### Topic

```text
xiaobei/v1/homes/{home_id}/devices/{device_id}/telemetry
xiaobei/v1/homes/{home_id}/devices/{device_id}/availability
```

- `telemetry`：QoS 1、retained。
- `availability`：QoS 1、retained，值为 `online` 或 `offline`；离线由 LWT 发布。
- 环境值每 5 秒发布；PIR 变化和启动时立即发布。
- 上位机订阅示例：

```text
xiaobei/v1/homes/home-01/devices/+/telemetry
xiaobei/v1/homes/home-01/devices/+/availability
```

### Telemetry JSON

```json
{
  "schema": 1,
  "home_id": "home-01",
  "device_id": "living-room-01",
  "seq": 42,
  "uptime_ms": 123456,
  "reason": "periodic",
  "sensors": {
    "dht22": {
      "valid": true,
      "temperature_c": 23.4,
      "humidity_pct": 51.2,
      "age_ms": 800,
      "error": null
    },
    "cjs701": {
      "valid": true,
      "hcho_mg_m3": 0.012,
      "tvoc_mg_m3": 0.135,
      "eco2_ppm": 620,
      "temperature_c": 24.1,
      "humidity_pct": 48.0,
      "aqi": 35,
      "eco_ppm": 2.5,
      "age_ms": 900,
      "error": null
    },
    "light": {
      "valid": true,
      "raw": 1420,
      "millivolts": 1144,
      "error": null
    },
    "motion": {
      "valid": true,
      "detected": false,
      "error": null
    }
  }
}
```

`reason` 为 `boot`、`periodic` 或 `motion_change`。传感器无效时 `valid=false`，数值字段为 `null`，`error` 为 ESP-IDF 错误名。

上位机订阅示例见 [docs/upper-computer-mqtt.md](docs/upper-computer-mqtt.md)。

## 多终端注册表

云端注册表默认位于 `/etc/xiaobei/devices.json`：

```json
{
  "schema": 1,
  "home_id": "home-01",
  "devices": [
    {
      "device_id": "living-room-01",
      "room": "客厅",
      "voice_token_hash": "<SHA-256>",
      "enabled": true
    }
  ]
}
```

新增终端：

```bash
sudo deploy/add-device.sh bedroom-01 卧室
```

脚本会生成语音 Token、MQTT 密码和 ACL，并把设备部署信息写入：

```text
/root/xiaobei-device-bedroom-01.txt
```

Token 和密码不能提交到 Git、README 或聊天记录。

## 设备串口配置

首次配置依次输入：

```text
wifi <ssid> <password>
server wss://115-29-185-41.sslip.io/v1/device/session
device living-room-01 <voice-token>
home home-01
mqtt mqtts://115-29-185-41.sslip.io:8883 living-room-01 <mqtt-password>
show
reboot
```

`show` 只显示 `device_token=(set)` 和 `mqtt_password=(set)`，不输出原文。

## 云端部署

服务器为阿里云杭州 ECS `i-bp17nshcvr5lxl2awblp`，公网 `115.29.185.41`，Ubuntu 22.04。

1. 安全组开放 TCP `80`、`443` 和 `8883`。
2. 将源码上传到服务器。
3. 确认 `/etc/xiaobei/xiaobei.env` 中填写独立 DeepSeek Key。
4. 执行 `sudo bash deploy/install.sh`。
5. 检查 Caddy、Mosquitto 和 `xiaobei.service`。

部署脚本会：

- 安装 Mosquitto。
- 将 8883 配置为 TLS，1883 仅监听 loopback。
- 生成 gateway、dashboard 和每台终端凭据。
- 生成主题 ACL，设备只能发布自己的主题。
- 复用 Caddy 自动续期的同域证书，通过每小时 systemd timer 同步到 Mosquitto。

敏感凭据位置：

```text
/root/xiaobei-mqtt-dashboard-password.txt
/root/xiaobei-mqtt-gateway-password.txt
/root/xiaobei-device-<device-id>.txt
```

上位机 MQTT 用户名为 `dashboard`，密码保存在
`/root/xiaobei-mqtt-dashboard-password.txt`。上位机账号只读。

## 语音查询

- “这里多少度”“本机空气质量怎么样”：查询当前发起会话的终端。
- “卧室温度多少”“客厅有人吗”：按注册表中的房间名称查询对应终端。
- 终端离线、没有快照或快照超过 15 秒：回答“数据暂时不可用”。
- 其他问题交给 DeepSeek，家庭传感器快照作为上下文注入。
- 天气默认无锡，可通过 `WEATHER_LATITUDE`、`WEATHER_LONGITUDE` 和 `WEATHER_LOCATION_NAME` 修改。

## 本地开发与测试

```powershell
$env:UV_CACHE_DIR='D:\DevCache\uv-cache'
$env:UV_PYTHON_INSTALL_DIR='D:\DevCache\uv-python'
uv run --project server pytest server\tests firmware\tests -v
uv run --project server ruff check server
```

固件构建：

```powershell
$env:PLATFORMIO_CORE_DIR='D:\DevCache\platformio'
uv tool run --python 3.12 platformio run --project-dir D:\DevCache\xiaobei-build
```

构建前将 `firmware/` 同步到 `D:\DevCache\xiaobei-build`，避免中文路径导致 ESP-IDF 工具链问题。

## 关键参数

| 参数 | 默认值 |
|---|---|
| MQTT TLS 端口 | 8883 |
| MQTT 内部端口 | 127.0.0.1:1883 |
| 遥测周期 | 5 秒 |
| PIR 即时发布 | 是 |
| 遥测 QoS | 1 |
| Telemetry retained | 是 |
| LWT | `offline`，retained QoS 1 |
| 数据陈旧阈值 | 15 秒 |
| Home ID | `home-01` |
| 录音 | 16 kHz / s16le / mono |
| TTS | 24 kHz / s16le / mono |
| DeepSeek 模型 | `deepseek-flash` |
| TTS 音色 | `stella` |

## 安全与隐私

- MQTT 禁止匿名，设备与上位机账号分离。
- 设备 ACL 只能写自己的 telemetry/availability。
- dashboard 账号只能读取当前家庭的主题通配。
- API Key、语音 Token 和 MQTT 密码不进入固件源码或 Git。
- 对话历史只保存在内存，30 分钟无交互后清除。
- 原始录音不落盘；日志不记录 Token、密码、完整对话或音频。

## 禁止事项

- 不要把 `/root/xiaobei-device-*.txt` 内容提交到仓库。
- 不要把 MQTT 8883 改成匿名或明文公网监听。
- 不要允许设备账号订阅或发布其他家庭、其他终端主题。
- 不要把过期传感器值当成当前状态回答。
- 不要在未确认供电能力时提高扬声器功率。

## 版本历史

### v0.7.1 — 2026-12-13

- 删除门体、门锁和舵机控制的产品功能入口、主文档导航与构建引用。
- 智能家居终端仅保留环境感知、MQTTS 遥测和语音查询，不提供任何门的开关操作。
- 增加并保留固件约束测试，禁止门体控制或舵机代码重新进入活动构建。
- 服务端与固件版本号统一为 `0.7.1`；测试共 `68 passed`，Ruff 检查通过，ESP32-S3 固件编译通过。

### v0.7.0 — 2026-12-13

- 产品从校园生活助理重定位为智能家居终端。
- 新增单家庭多终端注册表、语音 Token 匹配和房间标签。
- 新增 MQTTS 8883、ACL、LWT、retained 遥测、5 秒周期和 PIR 即时上报。
- 新增 DHT22、CJS-701、光敏和 PIR 统一 JSON 快照。
- 语音新增本机/指定房间传感器查询和 15 秒陈旧数据拒答。
- 云端删除校园知识检索和无人机母座管理页。
- 母座固件、协议、CAD 与校园助理代码归档保留。
- 服务端与固件测试共 `68 passed`，Ruff 检查和 ESP32-S3 固件编译通过。

### 已归档历史

- [校园生活助理 README](archive/campus-assistant/README.md)

### 已放弃或未采用方案

- **Home Assistant 接入**：第一版上位机由用户自行开发，选择直接 MQTT JSON，减少额外平台依赖。
- **MQTT over WebSocket**：需要额外 Caddy/Mosquitto 转发配置；选择标准 MQTTS 8883。
- **设备只连 WSS、由云端桥接 MQTT**：设备连接少，但遥测依赖语音网关；最终采用双通道独立链路。
- **全屋单一保留状态**：多终端订阅和离线判断不清晰；改为每设备 telemetry/availability。
- **MQTT 匿名或明文公网连接**：无法接受凭据与传感器泄露风险；改为 TLS、独立账号和 ACL。
- **无人机母座与门体控制**：已放弃，不进入智能家居终端构建、部署或产品文档导航。
- **校园知识库**：产品重新定位后退出运行路径，已归档。
