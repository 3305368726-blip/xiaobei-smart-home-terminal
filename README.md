# 小鱼智能家居终端

小鱼是一台按键式智能家居语音终端，演示家庭为“婉瑜的家”。ESP32-S3 采集温湿度、空气质量、光照和人体存在状态，通过 MQTTS 上报云端；ST7735S TFT 默认显示真实传感器读数和各房间设备状态，对话时自动显示小鱼的中文回答，同时保留可切换的眼睛表情页。云端提供浏览器 3D 上位机和原创演示音乐，按键语音通过独立 WSS 链路完成 ASR、DeepSeek 对话和 `stella` 女声 TTS。客厅灯状态会同步到设备 GPIO42 上的 3.3V 小灯泡，扫地机器人移动状态会同步到 GPIO47 的 MG90S 5V 舵机 PWM。

第一版支持单家庭、多终端。每台终端使用独立 `device_id`、语音 Token 和 MQTT 账号；云端注册表保存房间名称。当前版本在“婉瑜的家”两室一厅 Blender/Three.js 3D 上位机中提供三盏灯、两台空调、一台扫地机器人和一台空气净化器，共七个虚拟电器，并支持语音开关、PIR 自动灯光、无人自动扫地和空气质量差自动净化；仍未接入真实灯具、插座、空调红外、实体扫地机器人或实体空气净化器。

## 项目目标

- 家庭环境传感器每 5 秒上报，PIR 稳定占用状态变化时立即上报。
- 浏览器 3D 上位机显示房间、传感器、在线状态和虚拟电器，并实时同步云端状态、客厅小灯泡和扫地机器人模拟舵机。
- 设备 128×160 TFT 默认显示 CJS-701、DHT22、光敏、PIR 稳定占用状态，以及客厅、主卧、次卧七台虚拟设备的开关状态。
- 普通语音对话生成回答后自动切到回答页；播放结束 30 秒后回到进入回答页前的普通页面，默认是数据页。
- 支持语音切换“数据页 / 表情页 / 回答页”，手动切换的模式不会自动返回。
- 客厅使用真实 PIR 和光敏数据；主卧、次卧使用明确标注的模拟有人/偏暗输入。
- 语音和页面可控制客厅灯、客厅空调、主卧灯、主卧空调、次卧灯、扫地机器人、空气净化器；控制经由确定性解析器执行。
- 所有房间均确认无人时自动启动扫地机器人，任一房间检测到有人时自动停止。
- CJS-701 空气质量有效且 AQI 达到阈值时自动启动空气净化器，空气质量恢复后自动关闭。
- 语音回答本机或其他已注册房间的传感器问题，并保留天气、时间和简短闲聊。
- 设备离线、传感器不可用或数据超过 15 秒时明确说明，不得编造。
- 语音 WSS 与遥测 MQTTS 独立运行，一条链路故障不得阻断另一条。

## 当前实现状态

- ESP32-S3 已实现 I2S 麦克风、MAX98357A 播放、ST7735S TFT 数据总览/表情/回答三页、高电平按键和 Wi-Fi。
- 已启用板载 8 MB Octal PSRAM，mbedTLS 使用 PSRAM 内存；v0.9.5 关闭 Wi-Fi 省电、将 WebSocket 任务栈扩到 8 KB，并使用 1 MB PSRAM 静态音频缓冲，真实按键录音、ASR、对话、TTS 接收与播放已实机完整跑通。
- MQTTS 客户端和服务器 8883 服务已部署；迁移到新 ECS 后必须在安全组放行入方向 TCP 8883，否则设备会连接超时，但 WSS 语音链路仍可独立工作。
- 已接入 DHT22、CJS-701、光敏模块和 HC-SR501。
- PIR 原始输出先经过 300 ms 连续高电平抗抖，再进入稳定占用状态；设备屏幕、MQTT 遥测和云端的“有人”使用同一状态，云端把可配置的无人延时同步给设备，避免屏幕先变无人或重复计算保持时间。
- 固件新增 MQTTS 遥测模块、LWT、retained 状态和 5 秒发布任务。
- 云端新增多终端注册表、遥测缓存、本机/房间传感器查询和 MQTT 后台订阅。
- 当前固件、服务端、部署和测试均不包含门体、门锁或无人机母座控制能力；GPIO47 上的 MG90S 舵机只用于模拟扫地机器人运动。
- 已新增 Blender 两室一厅开顶模型、GLB 导出和浏览器 3D 控制台。
- 已新增虚拟电器状态机、120 秒无人保持、偏暗自动开灯、手动优先和状态持久化。
- 已新增扫地机器人虚拟设备：全家无人自动清扫、有人自动停止、支持语音/页面手动启停和 3D 动画。
- 已新增空气净化器虚拟设备：AQI 达到默认阈值 100 时自动开启，恢复后自动关闭，并支持语音/页面手动启停和 3D 风扇动画。
- 已将语音助手名称由“小北”改为“小鱼”，上位机场景名改为“婉瑜的家”。
- 已修正 3D 模型：空调贴墙安装并增加背墙，次卧椅子增加四条腿。
- 固件新增只读串口诊断命令 `airdiag`，用于检查 CJS-701 UART 收包字节、有效帧和校验错误。
- 已新增语音确定性开关控制、连续追问以及主卧/次卧模拟演示。
- 已新增管理员密码登录、HttpOnly/Secure 会话 Cookie、登录限流和 CSRF 请求头检查。
- 固件新增 `GPIO42` 高电平输出小灯泡，并订阅 MQTT `commands` 主题；上位机或语音改变“客厅灯”时，设备同步点亮或熄灭小灯泡。
- 固件在 `GPIO47` 输出 50Hz PWM 控制 MG90S 舵机；扫地机器人应运动时舵机左右摆动，停止或回充时回到中位。
- 固件 TFT 默认页显示真实传感器数据与七台虚拟设备状态；对话回答由云端渲染为 128×136 单色位图下发，回答页每 4 秒翻页；原表情绘制代码完整保留。
- 已新增音乐播放：Navidrome `0.65.0` 提供三首原创无版权演示曲，网关通过 `ffmpeg` 转成 24 kHz 单声道 PCM 下发，支持语音“播放音乐 / 暂停音乐 / 继续播放 / 下一首 / 停止音乐”。
- 已修正空调风扇旋转方向并缩小叶片旋转半径，消除了旋转穿模；主卧、次卧及客厅的“有人”标记和文字锚点已移到空地，不再与床、墙体或其他家具相交。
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
                              ├─ FastAPI gateway 订阅最新快照
                              └─ FastAPI gateway 发布小灯泡与扫地舵机控制状态

浏览器
  └─ HTTPS :443 ──> Caddy
                     ├─ /opt/xiaobei/web（Blender GLB + Three.js 上位机）
                     ├─ /music ──> Navidrome 127.0.0.1:4533
                     └─ /v1/* ──> FastAPI :8100
                                    ├─ Dashboard 登录与控制 API
                                    ├─ HomeController（虚拟电器/自动灯光）
                                    ├─ DeepSeek ASR / 对话 / TTS
                                    ├─ 回答位图渲染（Pillow + Noto Sans CJK）
                                    ├─ Navidrome PCM 音乐流
                                    └─ 语音 WSS 与 HomeController 共用状态
```

录音为 16 kHz、16-bit、单声道 PCM；TTS 为 24 kHz、16-bit、单声道 PCM。传感器原始音频和完整对话正文不写入服务器磁盘。

## 项目结构

| 目录 | 内容 |
|---|---|
| `firmware/` | ESP32-S3 ESP-IDF 固件、ST7735 眼睛动画、音频、语音会话和 MQTTS 遥测 |
| `server/app/` | FastAPI 语音网关、MQTT 订阅、家庭状态机、自动灯光、语音指令解析和上位机 API |
| `server/tests/` | 服务端、鉴权、自动灯光、语音指令、3D 资产契约和 WebSocket 测试 |
| `web/` | Vite + TypeScript + Three.js 3D 上位机 |
| `web/blender/` | Blender 构建脚本、`.blend` 源模型和场景节点校验脚本 |
| `web/public/models/` | 浏览器加载的 `xiaobei_apartment.glb` |
| `hardware/eda/` | 当前自制扩展板和历史主板的嘉立创 EDA Pro 工程、Gerber、原理图与 PCB 预览 |
| `deploy/` | systemd、Caddy、Mosquitto、家庭布局和管理员密码配置脚本 |
| `docs/` | 接线图、PRD、历史设计规格和 MQTT 示例 |
| `archive/` | 校园生活助理和旧母座方案归档，不参与当前运行 |

## 硬件

| 器件 | 型号/用途 |
|---|---|
| 主控 | ESP32-S3-DevKitC-1 / ESP32-S3-WROOM-1 N16R8（16 MB Flash + 8 MB PSRAM） |
| 麦克风 | INMP441 I2S |
| 功放 | MAX98357A I2S |
| 扬声器 | 4Ω 3W 或 8Ω 2W |
| 显示 | ST7735S 1.8 寸 128×160 SPI TFT |
| 按键 | 按下输出高电平 |
| 温湿度 | DHT22 / AM2302 |
| 空气质量 | CJS-701 |
| 光照 | 光敏模块 AO |
| 人体 | HC-SR501 |
| 状态灯泡 | 3.3V LED 小灯泡，高电平点亮，GPIO 直接驱动 |
| 扫地模拟舵机 | MG90S 5V 舵机；信号接 GPIO47，电源接 5V 并与 ESP32 共地 |

本版本没有增加继电器、强电模块、空调红外发射管、实体扫地机器人、实体空气净化器或第二块 ESP32-S3。七个灯具/空调/扫地机/净化器仍为 3D 上位机中的虚拟设备，不能直接控制真实市电或家电；新增实体输出只有镜像“客厅灯”的 3.3V 小灯泡和镜像扫地机器人运动状态的 MG90S 舵机。

### GPIO

| 模块 | 模块引脚 | ESP32-S3 | 说明 |
|---|---|---:|---|
| INMP441 | SCK / WS / SD | GPIO4 / GPIO5 / GPIO6 | I2S 麦克风，3.3V 供电 |
| MAX98357A | BCLK / LRC / DIN | GPIO16 / GPIO15 / GPIO17 | I2S 功放，5V 供电 |
| 按键 | OUT | GPIO7 | 空闲低、按下高；模块 VCC 接 3.3V |
| ST7735S TFT | SCL / SDA / RST / DC / CS | GPIO12 / GPIO11 / GPIO13 / GPIO14 / GPIO18 | VCC、BLK 接 3.3V；SCL/SDA 是 SPI，不是 I²C |
| HC-SR501 | OUT | GPIO21 | 模块 VCC 接 5V，GND 共地 |
| 光敏模块 | AO | GPIO1 / ADC1_CH0 | 模块 VCC 接 3.3V，GND 共地 |
| CJS-701 | TX → ESP RX | GPIO40 | **交叉连接**：模块 TX 接 GPIO40 |
| CJS-701 | RX ← ESP TX | GPIO41 | **交叉连接**：模块 RX 接 GPIO41；三线模块只接 TX |
| DHT22 / AM2302 | DATA | GPIO2 | DATA 需 5.1kΩ 上拉到 3.3V；模块已有上拉则不要重复加 |
| 客厅灯状态小灯泡 | 正极 / 负极 | GPIO42 / GND | 3.3V 小灯泡，高电平点亮；仅模拟客厅灯，不驱动市电 |
| MG90S 扫地模拟舵机 | 信号 / 电源 / GND | GPIO47 / 5V / GND | 50Hz PWM；电源建议使用独立 5V，与 ESP32 共地 |

HC-SR501 的 `VCC` **必须接 5V，不能接 3.3V**。该模块使用 `7133-1` 稳压器，说明书给出的最低工作电压为 `4.5V`；接 3.3V 会因压差不足周期性误触发，表现为无人时仍反复显示有人。模块板载 `22 µF`、`103` 和 `104` 去耦，不需要在电源脚重复并联大电容。

### 传感器接线检查顺序

1. 所有模块的 `GND` 必须与 ESP32-S3 共地。
2. CJS-701 使用 `9600 8N1`、18 字节主动上传帧（帧头 `FF 07`）：模块 `TX` 必须接 **GPIO40**，模块 `RX` 接 **GPIO41**；如果 TX/RX 接成同向，ESP32 会收不到任何字节。
3. CJS-701 按当前接线使用 3.3V 供电；若模块供电不足或未上电，`airdiag` 会显示 `rx_bytes=0`。
4. DHT22 的 `DATA` 接 GPIO2，且必须有 5.1kΩ 上拉到 3.3V；只接数据线不加上拉通常会出现 `ESP_ERR_TIMEOUT`。
5. 光敏 `AO` 接 GPIO1，HC-SR501 `OUT` 接 GPIO21，不要与 UART 引脚混接。
6. 小灯泡正极接 GPIO42、负极接 GND；固件按高电平点亮控制，不要用 GPIO 直接驱动超过 3.3V 或大电流负载。
7. MG90S 舵机信号线接 GPIO47，电源接 5V、GND 与 ESP32 共地；GPIO47 只输出 3.3V PWM 信号，不能给舵机供电，也不要把舵机接 3.3V。

串口只读诊断命令：

```text
air        # 显示 CJS-701 最新解析值
airdiag    # 显示 UART 收包字节、有效帧、校验错误和末尾原始字节
airparse   # 用说明书示例帧验证解析逻辑
dht        # 显示 DHT22 最新温湿度
sensors    # 一次显示 PIR、光照、CJS-701、DHT22 状态
pir        # 显示 PIR 原始电平、抗抖触发、稳定占用状态和剩余保持时间
mic [seconds]  # 测量 INMP441 峰值、RMS 和采样帧数
streamtest [seconds] # 运行正常麦克风任务并诊断音频采集
wstest [frames] [ms] # 直接上传 640 字节 WebSocket 帧，诊断 TLS/TCP 上行
screen [data|face|answer] # 查看或切换 TFT 数据总览页/表情页/最近回答页
bulb [on|off]  # 查看或手动控制 GPIO42 客厅小灯泡
servo [on|off] # 查看或手动控制 GPIO47 扫地模拟舵机
```

2026-12-16 实机检查结果：CJS-701 按 TX→GPIO40、RX→GPIO41 接线后恢复正常，`airdiag` 显示 `rx_bytes=90 / valid_frames=5 / checksum_errors=0`，实时数据为 AQI 14、eCO₂ 421 ppm、TVOC 0.044 mg/m³、甲醛 0.009 mg/m³、温度 25.71°C、湿度 31.21%；光照和 PIR 正常；温湿度传感器当前未接，因此 DHT22 无效属于预期。

### 设备屏幕

- 默认页面：`XIAOYU` 状态栏、CJS-701 温湿度、DHT22、AQI/eCO₂、甲醛/TVOC、光照、PIR、客厅/主卧/次卧灯光与空调、扫地机器人、空气净化器、Wi-Fi 与 MQTT 状态。
- 主卧、次卧及扫地机/净化器状态来自云端 retained `commands` 快照；MQTT 未连接或尚未收到快照时显示 `--` 和 `WAIT CLOUD MQTT:8883`，不会把旧数据伪装成当前状态。
- 表情页完整保留，串口执行 `screen face` 可切换；执行 `screen data` 返回数据页，`screen answer` 显示最近回答，当前页面可用 `screen` 查询。
- 回答页顶部显示 `XIAOYU ANSWER` 和当前语音状态，正文由云端使用 Noto Sans CJK 渲染成 128×136、1-bit、2176 字节位图，每页 Base64 后约 2904 字节，最多 4 页；屏幕每 4 秒自动翻页。
- 普通对话收到 `response_text` 后自动切到回答页；`audio_end` 且播放缓冲排空后开始 30 秒倒计时，返回进入回答页前的普通页面。默认返回数据页；如果之前手动选了表情页，则返回表情页。
- 语音“显示数据页 / 切换到数据模式 / 显示传感器数据”切换到数据页，“显示表情 / 切换到表情模式 / 显示眼睛”切换到表情页，“显示刚才的回答 / 切换到回答模式”显示最近回答。语音切换这一轮只播报确认语，不闪回答页；手动选择的模式不自动返回。
- 云端字体缺失或位图渲染失败时仍继续 TTS 播报，回答页显示 `NO TEXT BITMAP`；非法 Base64、尺寸或页数在固件端丢弃。

接线图：

- [整机接线 SVG](docs/wiring.svg)｜[PNG](docs/wiring-preview.png)
- [麦克风与功放专项 SVG](docs/audio-wiring.svg)｜[PNG](docs/audio-wiring-preview.png)
- [固件构建、烧录与串口配置](firmware/README.md)

MAX98357A 必须使用 5V 供电，扬声器只接 `OUT+ / OUT−`，任何一端都不能接地。DHT22 数据线使用 5.1kΩ 上拉到 3.3V；模块已有上拉时不要重复添加。CJS-701 的 TX/RX 必须与 ESP32 交叉连接，不能把模块 TX 接到 GPIO41。

ST7735 TFT 的 `VCC` 和 `BLK` 接 3.3V，`GND` 与 ESP32-S3 共地。模块上的 `SCL`、`SDA` 在本屏上是 SPI 时钟和 MOSI 数据线，不是 I²C 总线；禁止给 `VCC` 接 5V。

### 当前自制扩展板

当前硬件使用后续绘制、已将 ESP32-S3 全部可用 GPIO 引出的自制 PCB，8 针 ST7735 TFT 接口按上表连接并固定 `BLK=3.3V`。

- [当前自制扩展板嘉立创 EDA Pro 工程（2026-12-19）](hardware/eda/xiaobei-mainboard-20261219.epro)

该 `.epro` 为嘉立创 EDA Pro 的完整工程文件，可导入或直接用嘉立创 EDA Pro 打开。

### 历史语音主板 v1.2

仓库内 100 × 80 mm 双层板 v1.2 仅为历史资料，其 4 针 OLED 座不兼容当前 ST7735 TFT，不能直接插接新屏。

- [Gerber](hardware/eda/xiaobei-mainboard-20261205-gerber-v1.2.zip)
- [嘉立创 EDA 工程](hardware/eda/xiaobei-mainboard-20261205-final-v1.2.epro2)
- [PCB 顶面](hardware/eda/pcb-final-v1-2-top.png)
- [原理图](hardware/eda/xiaobei-schematic-v1.png)

## MQTT 接口

### Topic

```text
xiaobei/v1/homes/{home_id}/devices/{device_id}/telemetry
xiaobei/v1/homes/{home_id}/devices/{device_id}/availability
xiaobei/v1/homes/{home_id}/devices/{device_id}/commands
```

- `telemetry`：QoS 1、retained。
- `availability`：QoS 1、retained，值为 `online` 或 `offline`；离线由 LWT 发布。
- `commands`：QoS 1、retained，由云端网关发布，设备账号只读订阅；同步虚拟电器状态、`living_light`、扫地 `vacuum_servo` 和 PIR 无人保持时间。
- 环境值每 5 秒发布；PIR 抗抖触发或稳定占用状态变化、以及启动时立即发布。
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
      "raw_detected": false,
      "detected": false,
      "occupied": true,
      "last_motion_age_ms": 38000,
      "off_delay_ms": 120000,
      "error": null
    }
  }
}
```

`reason` 为 `boot`、`periodic` 或 `motion_change`。`raw_detected` 是最近的原始 GPIO 采样，`detected` 是连续 300 ms 确认后的运动触发，`occupied` 是按 `off_delay_ms` 保持的稳定占用状态。设备 TFT 数据页和云端上位机的客厅有人/无人状态都使用 `raw_detected`，每次收到高电平后至少保持 3 秒“有人”；扫地机器人自动化使用 `occupied`，继续遵守 120 秒无人保持。传感器无效时 `valid=false`，数值字段为 `null`，`error` 为 ESP-IDF 错误名。

### Command JSON

```json
{
  "schema": 2,
  "outputs": {
    "living_light": true,
    "vacuum_servo": false
  },
  "appliances": {
    "living_light": true,
    "living_ac": false,
    "master_light": false,
    "master_ac": false,
    "second_light": false,
    "robot_vacuum": false,
    "air_purifier": false
  },
  "presence": {
    "off_delay_seconds": 120
  }
}
```

云端在任意虚拟电器状态、PIR 无人延时变化及重连后发布整份状态快照。`outputs` 用于控制 GPIO42 小灯泡和 GPIO47 MG90S 舵机；`appliances` 用于设备 TFT 显示七个房间/家电状态；`presence.off_delay_seconds` 让设备本地保持与云端自动逻辑相同的无人时间。固件仍兼容旧的 `schema: 1` 客厅灯消息、没有 `presence` 的旧命令和过渡字段 `vacuum_motor`。`dashboard` MQTT 账号仍为只读，不能发布控制命令。

上位机订阅示例见 [docs/upper-computer-mqtt.md](docs/upper-computer-mqtt.md)。

## 3D 上位机与虚拟电器

- 场景房间：客厅、主卧、次卧。
- 可控虚拟设备：客厅灯、客厅空调、主卧灯、主卧空调、次卧灯、扫地机器人、空气净化器；仅支持开关/启停，不支持温度模式或真实红外码。
- 客厅：`xiaobei-01` 的真实 PIR 和光敏数据；传感器离线或超过 15 秒视为不可用。客厅灯开关同时驱动设备 GPIO42 小灯泡。
- 客厅温湿度：使用 CJS-701 帧内的 `temperature_c` 和 `humidity_pct`，不再依赖当前未接的 DHT22。
- 主卧、次卧：上位机提供“有人/无人”和“偏暗/偏亮”模拟开关；温湿度分别使用模拟值 `24.0°C / 52%`、`23.5°C / 50%`。当前光敏模块越亮 ADC 越低，因此模拟值为偏暗 `2800`、偏亮 `700`；AQI、eCO₂、TVOC 和甲醛使用配置中的模拟值，页面明确标记为模拟演示。
- 真实房间离线或数据超过 15 秒时，页面不再保留旧温湿度、AQI 或光照 ADC，而是统一显示“不可用”；模拟房间始终显示一致的模拟读数。
- 3D 房间照明跟随“偏暗/偏亮”状态：偏暗时降低房间材质亮度和补光，偏亮时恢复；该变化独立于灯具开关，便于直接看到模拟输入效果。
- 占用保持：真实 PIR 确认到运动后标记有人；连续达到当前无人保持时间（默认 120 秒）无运动后变为无人。设备屏幕与云端使用同一稳定状态，持续时间不足 300 毫秒的孤立电气脉冲不会刷新状态。HC-SR501 本质上检测运动而非呼吸或静止人体，长时间完全静止仍可能变为无人；需要真正静态存在检测时应更换毫米波人体存在传感器。主卧、次卧的演示开关立即切换有人/无人。
- 自动灯光：有人且偏暗时自动开灯；真实房间无人持续 120 秒后自动关灯，模拟房间切换为无人后立即关灯；手动开关立即生效，并在本次占用/明暗状态不变期间不被自动逻辑覆盖。
- 自动扫地：所有房间占用状态都可用且均为无人时自动启动扫地机器人；任一房间变为有人时自动停止。任一房间传感器不可用时不自动启动。手动操作在本次全家有人/无人状态不变期间优先。
- 实体联动：`robot_vacuum` 为开启时 GPIO47 输出 800–2200µs 的往复 PWM，3D 扫地机器人移动且 MG90S 舵机左右摆动；关闭或回充时舵机回到 1500µs 中位。
- 自动净化：CJS-701 数据有效且 AQI 达到阈值（默认 100）时自动启动空气净化器；AQI 低于阈值后自动关闭；传感器不可用时不自动启动。手动操作在本次空气质量状态不变期间优先。
- 光敏阈值：当前模块为反向输出，默认 ADC `1500`、`above`（ADC 高于阈值为暗），可在页面修改；首次部署应按真实环境明暗读数校准。
- 状态持久化：虚拟电器状态和自动灯光参数保存在 `/var/lib/xiaobei/home-state.json`；服务重启后恢复，瞬时有人状态重新计算。
- 3D 模型：Blender 脚本生成“婉瑜的家”两室一厅开顶模型并导出 GLB；固定节点包括 `appliance_*`、`light_*_glow`、`ac_*_fan`、`vacuum_robot_led`、`purifier_air_led`、`purifier_air_fan`、`occupancy_*_marker` 和 `label_*`。扫地机器人启动时在客厅移动并旋转，停止后回到充电座位置；空气净化器开启时状态灯发光并旋转顶部风扇；空调风扇按修正后的方向正转，旋转扫掠范围位于外壳内。

### 上位机接口

```text
GET  /v1/dashboard/auth
POST /v1/dashboard/login
POST /v1/dashboard/logout
GET  /v1/dashboard/state
POST /v1/dashboard/appliances/{appliance_id}/state
POST /v1/dashboard/rooms/{room_id}/simulation
PATCH /v1/dashboard/automation
WS   /v1/dashboard/stream
```

- 登录使用管理员密码的 scrypt 哈希；浏览器保存 HttpOnly、Secure、SameSite=Strict 会话 Cookie。
- 所有修改接口必须携带 `X-Xiaobei-CSRF: 1`；未启用 CORS，浏览器不会收到 MQTT 凭据。
- `/etc/xiaobei/home.json` 保存房间、设备映射和六个电器定义；`deploy/home.example.json` 是默认模板。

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
2. 在本地构建上位机：`cd web && npm ci && npm run build`。
3. 将源码（包含 `web/dist`）上传到服务器。
4. 确认 `/etc/xiaobei/xiaobei.env` 中填写独立 DeepSeek Key。
5. 执行 `sudo bash deploy/install.sh`。
6. 首次部署运行 `sudo bash deploy/configure-dashboard.sh` 设置管理员密码；自动部署可使用 `--generate`，密码只保存在 `/root/xiaobei-dashboard-password.txt`。
7. 核对 `/etc/xiaobei/home.json`，并用 `sudo python3 deploy/apply-smart-home-layout.py /etc/xiaobei/devices.json /etc/xiaobei/home.json` 将设备房间名称同步为布局中的“客厅”等名称。
8. 检查 Caddy、Mosquitto 和 `xiaobei.service`，访问 `https://115-29-185-41.sslip.io/`。

升级已有部署时，先备份 `/etc/xiaobei/home.json`，再用新版 `deploy/home.example.json` 更新电器列表，确保包含 `robot_vacuum` 和 `air_purifier`。

部署脚本会：

- 安装 Mosquitto。
- 将 8883 配置为 TLS，1883 仅监听 loopback。
- 生成 gateway、dashboard 和每台终端凭据。
- 生成主题 ACL，设备只能发布自己的主题。
- 复用 Caddy 自动续期的同域证书，通过每小时 systemd timer 同步到 Mosquitto。
- 将 `web/dist` 安装到 `/opt/xiaobei/web`，由 Caddy 在同一 HTTPS 域名提供页面。
- 安装 `/etc/xiaobei/home.json`，为虚拟电器、自动灯光和状态持久化提供配置。
- 通过 systemd `StateDirectory=xiaobei` 创建 `/var/lib/xiaobei/`。

敏感凭据位置：

```text
/root/xiaobei-mqtt-dashboard-password.txt
/root/xiaobei-mqtt-gateway-password.txt
/root/xiaobei-device-<device-id>.txt
/root/xiaobei-dashboard-password.txt（仅 `--generate` 模式生成）
```

上位机 MQTT 用户名为 `dashboard`，密码保存在
`/root/xiaobei-mqtt-dashboard-password.txt`。上位机账号只读。

## 语音查询

- “这里多少度”“本机空气质量怎么样”：查询当前发起会话的终端。
- “卧室温度多少”“客厅有人吗”：按注册表中的房间名称查询对应终端。
- 终端离线、没有快照或快照超过 15 秒：回答“数据暂时不可用”。
- 支持语音控制：“打开客厅灯”“关闭主卧空调”“把次卧灯关掉”；省略房间时默认当前设备所在房间；连续追问“把它关掉”使用当前会话最近控制的设备。
- 支持扫地机器人语音控制：“启动扫地机器人”“开始扫地”“停止扫地”“回充”“扫地机器人状态”。
- 支持空气净化器语音控制：“打开空气净化器”“启动净化器”“净化空气”“停止净化”“空气净化器状态”。
- 控制指令由确定性解析器执行，DeepSeek 不能直接执行开关动作；闲聊和环境问答才交给 DeepSeek。
- 其他问题交给 DeepSeek，家庭传感器快照和虚拟电器状态作为上下文注入。
- 天气默认无锡，可通过 `WEATHER_LATITUDE`、`WEATHER_LONGITUDE` 和 `WEATHER_LOCATION_NAME` 修改。

## 本地开发与测试

```powershell
$env:UV_CACHE_DIR='D:\DevCache\uv-cache'
$env:UV_PYTHON_INSTALL_DIR='D:\DevCache\uv-python'
uv run --project server pytest server\tests firmware\tests -v
uv run --project server ruff check server
```

上位机与 Blender 模型：

```powershell
cd web
npm ci
npm test
npm run build
cd ..
& 'D:\develop\blender\blender.exe' --background --factory-startup --python web\blender\build_apartment.py
& 'D:\develop\blender\blender.exe' --background --factory-startup --python web\blender\validate_scene.py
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
| 设备命令行发布检查周期 | 0.2 秒 |
| 遥测 QoS | 1 |
| Telemetry retained | 是 |
| LWT | `offline`，retained QoS 1 |
| 数据陈旧阈值 | 15 秒 |
| Home ID | `home-01` |
| 录音 | 16 kHz / s16le / mono |
| TTS | 24 kHz / s16le / mono |
| 数字输出增益 | 语音 `+6 dB`（2×），音乐 `+12 dB`（4×），采样饱和限幅 |
| 单轮录音 PSRAM 缓冲 | 480 KB（15 秒） |
| 播放 PSRAM 缓冲 | 1 MB 静态 `xStreamBuffer` |
| WebSocket 任务栈 | 8 KB |
| WebSocket 重连/发送超时 | 3 秒 / 8 秒 |
| WebSocket Ping / Pong 超时 | 5 秒 / 10 秒 |
| Wi-Fi 省电 | 关闭（`WIFI_PS_NONE`） |
| TFT 默认页面 | 数据总览（表情/回答页可语音或 `screen` 切换） |
| TFT 刷新周期 | 数据页 200 ms、表情页 80 ms、回答页 150 ms |
| TFT 回答位图 | 128×136、1-bit、2176 字节，最多 4 页，每 4 秒翻页 |
| 回答页自动返回 | 播放结束后 30 秒，返回进入回答页前的普通页面 |
| DeepSeek 模型 | `deepseek-flash` |
| TTS 音色 | `stella` |
| 3D 场景 | 婉瑜的家、两室一厅、3 灯 + 2 空调 + 1 扫地机器人 + 1 空气净化器 |
| 自动开灯阈值 | ADC `1500`，`above`（反向光敏模块，可在页面修改） |
| 无人关灯延时 | 120 秒 |
| 自动扫地 | 开启；全家无人启动，任一房间有人停止 |
| 自动净化 | 开启；AQI >= 100 启动，AQI < 100 关闭 |
| 光敏数据陈旧阈值 | 15 秒 |
| 管理员会话 | HttpOnly + Secure + SameSite=Strict，默认 12 小时 |
| 上位机状态文件 | `/var/lib/xiaobei/home-state.json` |
| 家庭布局文件 | `/etc/xiaobei/home.json` |
| 客厅灯状态小灯泡 | GPIO42，高电平点亮 |
| MG90S 扫地模拟舵机 | GPIO47，50Hz PWM，800–2200µs 摆动，1500µs 中位 |

## 安全与隐私

- MQTT 禁止匿名，设备与上位机账号分离。
- 设备 ACL 只能写自己的 telemetry/availability，只能读自己的 `commands`。
- dashboard 账号只能读取当前家庭的主题通配。
- 3D 上位机使用独立管理员密码哈希登录，密码不以明文写入仓库或 `xiaobei.env`。
- 会话 Cookie 仅通过 HTTPS 传输；修改接口必须带 `X-Xiaobei-CSRF: 1`。
- 登录失败超过 5 次后限流 5 分钟；浏览器从不接触 gateway MQTT 密码。
- API Key、语音 Token 和 MQTT 密码不进入固件源码或 Git。
- 真实强电控制、继电器、空调红外码和实体扫地机不在本版本范围内；页面明确标注所有可开关设备为虚拟设备。客厅小灯泡和扫地模拟舵机只镜像虚拟状态。
- 扫地机器人仍是 3D 场景中的虚拟设备，不代表已经连接真实扫地机；GPIO47 只输出舵机 PWM 信号，舵机电源必须来自 5V。
- 空气净化器是 3D 场景中的虚拟设备，不代表已经连接真实净化器。
- 对话历史只保存在内存，30 分钟无交互后清除。
- 原始录音不落盘；日志不记录 Token、密码、完整对话或音频。
- 回答位图只保存在设备 PSRAM 内存中，不落盘；服务端日志只记录渲染错误类型，不记录回答全文。

## 禁止事项

- 不要把 `/root/xiaobei-device-*.txt` 内容提交到仓库。
- 不要把 MQTT 8883 改成匿名或明文公网监听。
- 不要允许设备账号订阅或发布其他家庭、其他终端主题。
- 不要把过期传感器值当成当前状态回答。
- 不要在未确认供电能力时提高扬声器功率。
- 不要把 ST7735 TFT 的 VCC 接 5V，也不要把其 SCL/SDA 当成 I²C 接线。
- 不要把虚拟灯、虚拟空调描述成已经控制真实家电。
- 不要把虚拟扫地机器人描述成已经控制真实扫地机器人。
- 不要把 GPIO42 或 GPIO47 直接连接到需要超过 GPIO 驱动电流的灯泡或电机；MG90S 必须使用 5V 电源并共地。
- 不要把虚拟空气净化器描述成已经控制真实空气净化器。
- 不要把管理员密码、会话密钥或 `/root/xiaobei-dashboard-password.txt` 提交到 Git。
- 不要在固件中塞入完整中文字库；128×160 屏幕中文由云端渲染位图，避免占用大量 Flash。
- 不要让浏览器直接获取 gateway MQTT 密码，也不要绕过登录 Cookie 或 CSRF 请求头。
- 不要允许 DeepSeek 输出直接执行电器开关；所有控制必须经过确定性指令解析器。

## 版本历史

### v0.9.8 修订 — 2026-12-20 PIR 显示 3 秒保持

- 设备 TFT 新增独立显示保持：任意一次 `raw_detected=1` 后，`pir_sensor_display_occupied()` 至少保持 3 秒为真，原始信号短暂消失时不会立即闪成 `NO`。
- 云端上位机客厅 `occupancy.present` 同步增加 3 秒显示保持；稳定 `occupied` 状态和扫地机器人 120 秒无人保持逻辑保持不变。
- 串口 `pir` 命令增加 `display` 字段，便于区分原始电平、显示保持和稳定占用三种状态。

### v0.9.8 修订 — 2026-12-20 PIR 显示与自动化拆分

- 固件新增 `pir_sensor_raw_detected()`，TFT 数据页直接显示 HC-SR501 原始输出；原始电平变低后立即显示 `NO`，不再等待 120 秒保持。
- 云端上位机客厅 `occupancy.present` 同步改为显示 `raw_detected`，与设备 TFT 数据页一致；扫地机器人自动启动继续读取稳定 `occupied` 状态并保持 120 秒延时，避免提前启动。
- MQTT 遥测继续同时发布原始、触发和稳定占用三种诊断值；更新固件/服务端测试与 MQTT 文档，明确显示状态和自动化状态已经拆分。

### v0.9.8 修订 — 2026-12-20 光敏方向

- 按实机光敏模块修正自动灯光方向：光照越强 ADC 越低，默认改为 `dark_when=above`，即 ADC 高于 `1500` 判为偏暗。
- 主卧、次卧模拟光照改为偏暗 `2800`、偏亮 `700`，与真实模块方向一致。
- 更新上位机默认选项和 README 说明；全量测试、Ruff、前端测试与构建通过。

### v0.9.8 修订 — 2026-12-20 PIR 占用保持

- 修复 HC-SR501 原始电平直接驱动屏幕和遥测、运动脉冲结束后立即显示“无人”的问题。
- 固件对 PIR 增加 300 ms 连续高电平抗抖，并维护统一的稳定占用状态；设备数据页改为显示该状态，原始电平只在遥测和串口诊断中保留。
- 云端 `commands` 快照新增 `presence.off_delay_seconds`，把上位机配置的无人保持时间同步到设备；新固件通过 `motion.occupied` 上报稳定状态，云端不在其上重复叠加 120 秒保持，同时继续兼容旧固件。
- 修复人体状态在屏幕、云端和上位机之间不一致的问题；ESP32-S3 固件编译通过。
- 实机复核确认 HC-SR501 必须使用 5V：此前误接 3.3V 时探头罩住仍每约 3–4 秒误触发；改接 5V 并完成 1 分钟初始化后，25 秒采样为 0 次触发，状态恢复为无人。模块板载去耦已满足要求，无需外加电源电容。

### v0.9.8 修订 — 2026-12-20

- 修复真实终端离线或数据过期后仍显示旧温湿度、AQI 和光照 ADC 的问题；离线时这些指标统一返回空值，上位机显示“不可用”。
- 主卧、次卧补齐模拟光照 ADC、AQI、eCO₂、TVOC 和甲醛数据；语音问答与上位机使用同一份模拟数据并标注“模拟数据”。
- 修复“偏亮/偏暗”演示控制只改变文字和自动灯光规则、3D 画面无变化的问题；房间补光和材质亮度现在直接跟随明暗状态。
- 服务端与固件测试 `166 passed`，Ruff、前端测试、TypeScript 和 Vite 构建通过。

### v0.9.8 — 2026-12-14

- 新增 TFT 回答页 `DISPLAY_PAGE_ANSWER`，普通对话收到 `response_text` 后自动显示小鱼的中文回答。
- 云端新增 Pillow + Noto Sans CJK 渲染器，把回答排版为最多 4 页的 128×136 单色位图，通过 `display_page` WebSocket 文本事件下发；单页仍小于固件 4096 字节文本缓冲。
- 新增 `display_action` 语音动作、`show_as_answer` 标记和确定性屏幕指令：数据页、表情页、回答页均可通过语音或串口切换。
- 回答播放结束后 30 秒自动返回进入回答页前的普通页面；手动语音/串口模式取消自动返回。多页回答每 4 秒翻页。
- 原数据总览页和眼睛表情页完整保留；回答位图只存放在 PSRAM，不写入磁盘，日志不记录回答全文。
- 音乐播放使用独立 `+12 dB` 数字增益，语音回复保持 `+6 dB`；音乐结束、停止或切换回语音时恢复语音增益。
- 安装脚本增加 `fonts-noto-cjk`，版本统一更新为 `0.9.8`；服务端/固件测试、Ruff、前端测试、Vite 构建和 ESP32-S3 固件编译通过。
- 已知未采用方案：把完整中文字库直接放入 ESP32 固件会显著增加 Flash 占用，因此改为云端渲染位图；字体或渲染失败时保留 TTS 并显示 `NO TEXT BITMAP`。

### v0.9.7 — 2026-12-14

- 云服务器新增 Navidrome `0.65.0` 音乐服务和三首原创无版权演示曲，Caddy 增加 `/music` 反向代理。
- 网关新增鉴权音乐流 `/v1/music/stream/{track_id}`，通过 `ffmpeg` 转为 24 kHz、单声道、s16le PCM 下发。
- 固件新增独立音乐播放任务，支持语音播放、暂停、继续、下一首、停止；播放音乐时按键可停止音乐并开始新一轮录音。
- 版本统一更新为 `0.9.7`。音乐源不采用受版权保护的 `.ncm` 文件，也不使用绕过版权保护的解密工具。

### v0.9.6 — 2026-12-18

- ST7735S TFT 默认页改为实时数据总览：显示 CJS-701 温湿度/AQI/eCO₂/甲醛/TVOC、DHT22、光敏 ADC、PIR、Wi-Fi/MQTT 和语音状态。
- 新增房间设备状态区：客厅、主卧、次卧灯光与空调，以及扫地机器人、空气净化器状态；MQTT 未连接或未收到快照时明确显示 `--`。
- 云端 retained MQTT `schema: 2` 命令增加 `appliances` 完整状态快照，任意虚拟电器变化都会触发更新；固件保留对旧 `outputs` 命令的兼容。
- 完整保留原有眼睛表情绘制函数，新增 `DISPLAY_PAGE_DATA` / `DISPLAY_PAGE_FACE` 两页和串口命令 `screen [data|face]`。
- 新增 5×7 ASCII 字体模块 `font5x7.c`；固件与服务端/前端版本更新为 `0.9.6`；全部 119 项测试与构建通过。

### v0.9.5 — 2026-12-18

- 修复真实按键语音链路：录音 PCM 先写入 480 KB PSRAM 整轮缓冲，由独立 `voice_tx` 任务按 640 字节分块上传，断线后重连可重发同一 `turn_id`，麦克风回调不再阻塞于网络发送。
- 关闭 Wi-Fi 省电模式（`WIFI_PS_NONE`），缩短 WebSocket 重连/网络超时并增加 Ping/Pong 与 TCP Keepalive；WebSocket 任务栈从 4 KB 提升到 8 KB。
- 播放缓冲改为显式分配在 PSRAM 中的 1 MB 静态 `xStreamBuffer`，避免整段 TTS 下发时阻塞 WebSocket 回调；实机验证按键录音、ASR、对话和 111 KB TTS 完整接收播放。
- 新增只读串口诊断命令 `wstest [frames] [ms]`，用于在真实音频链路之外单独诊断 WebSocket TLS/TCP 上行。
- 服务端增加音频字节进度日志；固件握手版本更新为 `0.9.5`，服务端和前端版本同步为 `0.9.5`；全部 117 项服务端/固件测试、Ruff、前端测试和 Vite 构建通过。

### v0.9.4 — 2026-12-18

- 新增 MG90S 5V 扫地模拟舵机控制：`GPIO47` 输出 50Hz LEDC PWM，扫地机器人运动时以 800–2200µs 左右摆动，停止时回到 1500µs 中位；增加串口命令 `servo [on|off]`。
- MQTT `commands` 升级为 `schema: 2` 的整体输出快照，同时同步 `living_light` 和 `vacuum_servo`，避免 retained 消息互相覆盖；固件保留旧客厅灯命令兼容。
- 修复 Wi-Fi 断线后事件位未清零、已连接后仍每 3 秒重复调用 `esp_wifi_connect()` 的问题；热点恢复后可稳定重连。
- 接线说明与预览图增加 MG90S 舵机 5V 供电、共地和 PWM 信号接线提示。
- 服务端与固件契约测试 `112 passed`，Ruff、前端测试和 TypeScript/Vite 构建通过。

### v0.9.3 — 2026-12-18

- 新增实体 3.3V 小灯泡输出：`GPIO42` 高电平点亮，对应上位机“客厅灯”，并增加串口调试命令 `bulb [on|off]`。
- 新增 MQTT `commands` 主题：网关按客厅灯状态发布 retained 控制消息，设备只读订阅并同步小灯泡；同步更新 Mosquitto 设备、gateway ACL。
- 修正空调风扇旋转方向为正转，收紧叶片与轮毂尺寸并前移风扇平面；Blender 校验新增扫掠半径与外壳间隙检查。
- 将客厅、主卧、次卧“有人”标记和文字锚点移至无家具空地，Blender 校验新增标记与家具/墙体穿模检查。
- 服务端与固件契约测试 `109 passed`，Ruff、前端测试、TypeScript/Vite 构建和 Blender 场景校验通过。

### v0.9.2 — 2026-12-17

- 修复演示控制从“有人”切到“无人”后仍被 120 秒保持逻辑锁住的问题；模拟房间现在立即生效。
- 修复右上角时间在状态无变化时停止刷新：前端按服务器时间偏移每秒本地更新，WebSocket 同时每秒发送心跳快照。
- 服务端与固件契约测试 `104 passed`，Ruff 检查通过。

### v0.9.1 — 2026-12-16

- 客厅温湿度改为读取 CJS-701 的 `temperature_c` 和 `humidity_pct`。
- 主卧使用模拟温湿度 `24.0°C / 52%`，次卧使用 `23.5°C / 50%`；后续修订版本补齐了模拟空气质量与光照数据。
- 语音温湿度问答、DeepSeek 家庭环境上下文和 3D 上位机统一使用同一份数据。
- 服务端与固件契约测试 `103 passed`，Ruff 检查通过。

### v0.9.0 — 2026-12-16

- 语音助手名称更新为“小鱼”，3D 上位机场景名称更新为“婉瑜的家”。
- 新增空气净化器虚拟设备、Blender 模型、页面/语音控制和自动净化规则。
- 新增 CJS-701 AQI 自动净化：达到阈值启动、恢复后关闭，传感器不可用时不自动启动。
- 修正 3D 模型：空调贴合墙面并增加背墙支撑，次卧椅子增加四条腿。
- 固件新增只读 `airdiag` 诊断命令，输出 CJS-701 UART 收包字节、有效帧、校验错误和末尾原始字节。
- CJS-701 UART 调整为 TX→GPIO40、RX→GPIO41，实机恢复采集（AQI 14、eCO₂ 421 ppm、TVOC 0.044 mg/m³、甲醛 0.009 mg/m³）；修复 `airparse` 示例帧覆盖实时数据的问题。
- 服务端与固件契约测试 `101 passed`，前端测试、Ruff、TypeScript/Vite 构建和 Blender 校验通过。

### v0.8.1 — 2026-12-16

- 新增客厅虚拟扫地机器人和 Blender 3D 模型节点、状态灯及清扫路径动画。
- 新增全家占用判断：所有房间确认无人时自动启动，任一房间有人时自动停止，传感器不可用时不启动。
- 新增语音“启动扫地机器人 / 开始扫地 / 停止扫地 / 回充 / 扫地机器人状态”和页面手动启停。
- 新增自动扫地开关、手动优先保持和状态持久化。
- 服务端与固件契约测试 `97 passed`，前端测试通过，Ruff、TypeScript/Vite 构建和 Blender 校验通过。

### v0.8.0 — 2026-12-16

- 显示由 SSD1315 0.96 寸 128×64 I²C OLED 更换为 ST7735S 1.8 寸 128×160 SPI TFT。
- 新增 GPIO12/11/18/14/13 的 SPI、CS、DC、RST 引脚分配，背光 `BLK` 固定接 3.3V。
- 眼睛动画改为 128×160 RGB565 黑底白眼睛，保留待机、录音、思考、播放、离线和错误六种状态。
- 全量测试 `93 passed`（服务端与固件契约）及前端 `1 passed`，Ruff 和 TypeScript/Vite 构建通过。
- 启用 8 MB Octal PSRAM（80 MHz）并将 mbedTLS 内存放在 PSRAM，修复 TLS `MBEDTLS_ERR_SSL_ALLOC_FAILED`。
- 实机验证 Wi-Fi、WSS 认证、`server_ready`、开场问候、TTS 音频接收，以及 MQTTS 在线状态和遥测 JSON 上报。
- 新增 Blender 两室一厅开顶模型、GLB 导出和 Three.js 浏览器 3D 上位机。
- 新增客厅、主卧、次卧三盏虚拟灯及客厅、主卧两台虚拟空调，共 5 个可控设备。
- 新增真实 PIR/光敏自动灯光、120 秒无人保持、手动优先、卧室模拟有人/明暗和状态持久化。
- 新增语音确定性控制、连续追问、管理员密码登录、会话 Cookie、CSRF 校验和登录限流。
- 最新固件仍以 `fw_version 0.7.1` 握手；v0.8.0 的 3D 上位机不需要重新烧录固件。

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
- **Blender 作为云服务器运行程序**：Blender 用于制作和导出 GLB，实际页面由 Three.js 在浏览器渲染。
- **浏览器直连 MQTT 控制设备**：会把 broker 凭据暴露到前端；改为浏览器只访问 FastAPI 会话接口。
- **首版接入强电继电器和空调红外发射**：需要额外硬件、具体空调品牌红外码和强电安全设计；首版使用明确标注的虚拟电器。
- **用大模型直接解析并执行开关**：存在误操作和幻觉风险；控制由确定性中文指令解析器执行。
- **单块 ESP32 采集三个真实房间 PIR**：首版没有额外布线和第二/第三块终端；客厅用真实 PIR，两个卧室明确标注为模拟输入。
- **MQTT over WebSocket**：需要额外 Caddy/Mosquitto 转发配置；选择标准 MQTTS 8883。
- **设备只连 WSS、由云端桥接 MQTT**：设备连接少，但遥测依赖语音网关；最终采用双通道独立链路。
- **保持 ESP32 默认 Wi-Fi 省电模式**：持续 TLS 音频上行/下行时容易出现长停顿和 TLS 读错误；改为 `WIFI_PS_NONE`。
- **启用 WebSocket 独立发送锁**：`CONFIG_ESP_WS_CLIENT_SEPARATE_TX_LOCK=y` 在当前 `esp_websocket_client` 上会导致音频发送立即出现 TLS 错误，已撤回。
- **在麦克风回调中直接发送 WebSocket**：会阻塞 I2S 采集并放大网络抖动；改为 PSRAM 整轮缓冲和独立 `voice_tx` 任务。
- **64 KB 播放缓冲配合默认 4 KB WebSocket 任务栈**：一轮 TTS 音频约 100–200 KB，会阻塞网络回调且任务栈仅剩约 488 字节；改为 1 MB PSRAM 静态缓冲和 8 KB 任务栈。
- **用动态 `xStreamBufferCreate` 分配 1 MB**：启动时因内部堆分配限制返回 `ESP_ERR_NO_MEM`；改为 `heap_caps_malloc(..., MALLOC_CAP_SPIRAM)` 加 `xStreamBufferCreateStatic`。
- **全屋单一保留状态**：多终端订阅和离线判断不清晰；改为每设备 telemetry/availability。
- **MQTT 匿名或明文公网连接**：无法接受凭据与传感器泄露风险；改为 TLS、独立账号和 ACL。
- **GPIO 直接驱动 3.3V 直流电机**：GPIO 无法安全提供电机电流且缺少续流保护；改为 MG90S 5V 舵机，由 GPIO47 输出 50Hz PWM 信号并使用 5V 独立供电。
- **无人机母座与门体控制**：已放弃，不进入智能家居终端构建、部署或产品文档导航。
- **校园知识库**：产品重新定位后退出运行路径，已归档。
