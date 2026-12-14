# Archived：小北校园生活助理

小北是一个桌面式按键语音聊天机器人。ESP32-S3 负责录音、Wi-Fi、OLED 状态显示和扬声器播放；阿里云服务器上的独立 FastAPI 网关调用 DeepSeek ASR、对话和 `stella` 女声 TTS，并提供“江北大学”校园生活演示问答。

> “江北大学”是虚构演示设定，不是任何真实学校。知识库不包含真实学校电话、地址或个人资料。

## 项目目标

- 按住按键说话，松开后自动完成识别、回答和语音播放。
- 支持无锡天气、日期时间、校园信息和日常闲聊。
- 校园信息优先引用 60 条本地演示知识，资料不足时明确说明。
- API Key 只保存在云端，设备只持有独立 Bearer Token。
- 与现有 QQ Agent、SnowLuma 服务完全隔离。

## 当前实现状态

- 云端网关、DeepSeek ASR/对话/TTS 客户端、天气查询、60 条知识库和内存会话已实现。
- `/healthz`、`/readyz` 和 `/v1/device/session` WebSocket 协议已实现。
- 后端单元和模拟 WebSocket 集成测试已通过。
- ESP32-S3 固件源码已实现：I2S 麦克风/功放、SSD1315 OLED 眼睛、高电平有效按键、串口配置、Wi-Fi、WebSocket 和语音状态机。
- 已确认 ESP32-S3、INMP441、MAX98357A、扬声器和 0.96 寸 OLED 实机工作；
  按键录音、云端回答和扬声器播放链路已打通。
- 每次上电执行 NVS、OLED、音频、麦克风和配置自检；WebSocket 就绪后
  自动播放一次欢迎语“很高兴见到你”。
- 已完成嘉立创 EDA 语音机器人主板 v1.2：ESP32-S3-DevKitC-1 直接插装，
  麦克风、功放、OLED、按键和扬声器均通过排针/端子连接；原生 PCB DRC
  在最终保存重载后为 0 违规。
- 已完成无人机母座软件 v0.4：ESP32-S3 双路舵机控制、四路门限位、急停、
  ESP-NOW 加密握手、云端管理员页面和飞控端解锁门控源码。
- 已生成增大起降面积的母座概念 CAD：外框 250 × 250 × 115 mm，
  落位平台 205 × 205 mm，双门开启约 100°。
- 当前只连接了母座 ESP32-S3（COM10），舵机、限位、电源和无人机 ESP32
  尚未连接，因此无线、机械和飞行相关验收仍为未实机验证。
- 不能替代专业医疗、心理、警务或消防服务。

## 硬件

已确认主控为 **ESP32-S3-DevKitC-1 / ESP32-S3-WROOM-1**。板上没有麦克风和功放。

| 器件 | 建议型号 | 数量 |
|---|---|---:|
| 主控 | ESP32-S3-DevKitC-1 | 1 |
| 麦克风 | INMP441 I2S 数字麦克风 | 1 |
| 功放 | MAX98357A I2S 功放模块 | 1 |
| 扬声器 | 4Ω 3W 或 8Ω 2W | 1 |
| 按键 | 按下输出高电平的按键模块 | 1 |
| 显示屏 | 0.96 寸 128×64 SSD1315 I2C OLED | 1 |
| 去耦 | 470 µF 电解 + 0.1 µF 陶瓷 | 各 1 |
| 电源 | USB-C 5V 2A | 1 |
| 主板 | 小北语音机器人主板 v1.2 | 1 |

不再使用 RGB 指示灯，运行状态全部通过 OLED 眼睛表情显示。

### 嘉立创语音机器人主板 v1.2

主板工程名为 `小北语音机器人主板_20261205`。ESP32-S3-DevKitC-1 通过
2×22、2.54 mm 母排直接插在板上，板上不再单独放 USB-C；供电、烧录和串口
都使用 DevKit 自带的 USB-C。

| 项目 | 设计值 |
|---|---|
| 板框 | 100 × 80 mm，圆角 R3 |
| 安装孔 | 四角 M2.5 clearance，φ2.7 mm，内缩 5 mm |
| 叠层 | 2 层，1 oz 铜 |
| 电源 | DevKit 提供 +5V、+3V3；板上分别为 +5V、+3V3 做局部铺铜 |
| 地 | TOP/BOTTOM 双层 GND 铺铜 |
| 核心避让 | DevKit 封装及天线/USB 端 40 mil 禁铺边距 |
| 模块连接 | INMP441、MAX98357A、OLED、按键均为可插拔排针；扬声器使用 2-pin 端子 |

插装对应关系：

| 位号 | 用途 | 板上顺序 |
|---|---|---|
| `U1` | ESP32-S3-DevKitC-1 | 2×22 直插母排，模块旋转 180° 后插装 |
| `J5` | INMP441 模块 | `+3V3 / GND / GND / MIC_BCLK / MIC_WS / MIC_DATA` |
| `J3` | MAX98357A 模块 | `LRC / BCLK / DIN / NC / NC / GND / +5V` |
| `J1` | 按键模块 | `+3V3 / GND / BUTTON` |
| `J4` | MAX98357A 输出 | `SPK_P / SPK_N` |
| `J2` | 扬声器端子 | `SPK_P / SPK_N` |
| `DS1` | SSD1315 OLED | `GND / +3V3 / SCL / SDA` |

装配前必须核对实际购买模块的丝印引脚顺序。尤其 `J3` 采用的是常见
MAX98357A 七针模块顺序；不同厂家可能把 `GAIN/SD` 或电源脚位置调换，
不得只按针数直接插入。

最终制造文件：

- [Gerber 制造包](hardware/eda/xiaobei-mainboard-20261205-gerber-v1.2.zip)
- [贴装坐标 CSV](hardware/eda/xiaobei-mainboard-20261205-placement-v1.2.csv)
- [完整嘉立创 EDA 工程备份](hardware/eda/xiaobei-mainboard-20261205-final-v1.2.epro2)
- [原理图 SVG](hardware/eda/xiaobei-schematic-v1.svg)｜[PNG](hardware/eda/xiaobei-schematic-v1.png)
- [PCB 顶层预览](hardware/eda/pcb-final-v1-2-top.png)
- [PCB 底层预览](hardware/eda/pcb-final-v1-2-bottom.png)
- [EasyEDA 官方画布预览](hardware/eda/pcb-final-v1-2-official.png)
- [v1.2 验收记录](hardware/eda/verification-v1.2.md)

最终回读为 14 个器件、101 段走线、15 个过孔、4 个铺铜边界和
1 个核心禁铺区。实际铺出 4 块铜皮：TOP/BOTTOM 两块 GND、
TOP 一块 `+3V3`、TOP 一块 `+5V`。顶层优先级依次为
`+5V → +3V3 → GND`，GND 会避让两路电源铺铜。
原生 DRC 已通过；I²S DATA/WS/BCLK、OLED SDA/SCL 均完成逐焊盘铜路径抽检。

### 环境传感器只读接口 v0.6.0

| 传感器 | 信号 | ESP32-S3 |
|---|---|---|
| HC-SR501 人体红外 | OUT 高 3.3 V / 低 0 V | GPIO21 |
| 光敏模块 | AO 模拟电压 | GPIO1 / ADC1_CH0 |
| CJS-701 | UART TX | GPIO41 / UART1 RX |
| CJS-701 | UART RX | GPIO40 / UART1 TX |
| DHT22 / AM2302 | 单总线 DOUT | GPIO2 |

- HC-SR501 使用 5 V 供电。
- 光敏模块、CJS-701 使用 3.3 V 供电。
- DHT22 使用 3.3 V 供电，数据线需 5.1 kΩ 上拉到 3.3 V；模块已有上拉时不要重复添加。
- CJS-701 参数为 `9600 8N1`，18 字节帧头 `FF 07`，带累加和校验。
- DHT22 使用 RMT 测量单总线时序，采样间隔不低于 2 秒，并校验 40-bit 数据和 checksum。

### 接线

可视化接线图：[SVG](docs/wiring.svg)｜[PNG](docs/wiring-preview.png)

麦克风与功放专项图：[SVG](docs/audio-wiring.svg)｜[PNG](docs/audio-wiring-preview.png)

| 模块引脚 | ESP32-S3 |
|---|---|
| INMP441 VDD | 3.3V |
| INMP441 GND | GND |
| INMP441 SCK/BCLK | GPIO4 |
| INMP441 WS/LRCK | GPIO5 |
| INMP441 SD/DATA | GPIO6 |
| INMP441 L/R | GND，选择左声道 |
| MAX98357A VIN | 5V |
| MAX98357A GND | GND |
| MAX98357A BCLK | GPIO16 |
| MAX98357A LRC | GPIO15 |
| MAX98357A DIN | GPIO17 |
| 按键模块 VCC | 3.3V |
| 按键模块 GND | GND |
| 按键模块 OUT | GPIO7，空闲低电平，按下高电平 |
| OLED GND | GND |
| OLED VCC | 3.3V |
| OLED SCL | GPIO12 |
| OLED SDA | GPIO11 |

功放 5V 端并联 470 µF 和 0.1 µF 电容。所有器件必须共地。禁止占用 GPIO0、GPIO3、GPIO19、GPIO20、GPIO43、GPIO44、GPIO45、GPIO46 以及模组 Flash/PSRAM 专用引脚。

#### 按键接线

```text
按键模块 VCC ───── ESP32 3.3V
按键模块 GND ───── ESP32 GND
按键模块 OUT ───── ESP32 GPIO7

OUT 空闲：低电平
OUT 按下：高电平
```

如果使用裸按键而不是成品按键模块，应把 GPIO7 通过 `10 kΩ` 下拉到 GND，按键另一端接 3.3V。固件已启用内部下拉，外部下拉可提高抗干扰能力。

#### 功放电源去耦

```text
ESP32 5V ───────┬────── MAX98357A VIN
                │
                ├── 470 µF 电解电容 ── GND
                │   （正极接 5V）
                │
                └── 0.1 µF 陶瓷电容 ── GND

ESP32 GND ───────────── MAX98357A GND

MAX98357A +  ────────── 扬声器 +
MAX98357A -  ────────── 扬声器 -
```

MAX98357A 的输出是 BTL 差分输出，扬声器两根线都不能接 GND。470 µF 电容靠近功放 `VIN/GND` 放置，0.1 µF 尽量靠近模块电源引脚。

OLED 引脚顺序为 `GND / VCC / SCL / SDA`，默认 I2C 地址为 `0x3C`，固件也会自动尝试 `0x3D`。屏幕显示状态眼睛：待机眨眼、录音睁大、思考向上看、播放笑眼、离线闭眼、错误叉眼。

## 系统架构

```text
ESP32-S3
  │ WSS + Bearer Token
  ▼
Caddy HTTPS :443
  │ 127.0.0.1:8100
  ▼
FastAPI 网关
  ├─ DeepSeek /v1/tools/asr
  ├─ 校园知识检索
  ├─ 无锡 Open-Meteo
  ├─ DeepSeek deepseek-flash
  └─ DeepSeek /v1/tools/tts（stella / 24 kHz PCM）
```

录音为 16 kHz、16-bit、单声道 PCM；回复音频为 24 kHz、16-bit、单声道 PCM。设备不上传完整的预录音文件，而是通过 WebSocket 分块发送录音数据。服务端在内存中封装 WAV、调用 ASR，随后删除音频缓冲。

## 项目结构

```text
.
├── server/
│   ├── app/
│   │   ├── main.py           # FastAPI 与 WebSocket 协议
│   │   ├── conversation.py   # 人设、上下文和知识注入
│   │   ├── deepseek.py       # ASR、对话和 TTS 客户端
│   │   ├── knowledge.py      # 60 条校园资料和检索
│   │   ├── weather.py        # 无锡天气
│   │   ├── security.py       # Token 校验和限流
│   │   └── session.py        # 内存上下文与 WAV 封装
│   ├── data/knowledge.json
│   ├── tests/
│   └── scripts/smoke_ws.py
├── firmware/
│   ├── main/
│   │   ├── boot_selftest.c    # 上电硬件自检
│   │   └── display.c         # SSD1315 OLED 与眼睛动画
│   └── tests/test_board_config.py
├── hardware/eda/              # 嘉立创原理图、PCB、布线脚本、Gerber 与回读
├── deploy/                   # Caddy、systemd、安装脚本
└── docs/superpowers/         # 规格与实施计划
```

## 无人机母座 v0.4

母座软件面向 `160 × 160 × 25 mm` 无人机，使用顶部左右双开门。当前版本不安装
磁铁、霍尔或测距传感器，不根据 IMU 自动推断“已经落地”；飞控必须显式发送
`LANDED`，母座等待 5 秒后才关盖。

### 母座硬件接口

| 功能 | ESP32-S3 GPIO |
|---|---:|
| 左舵机 PWM | 8 |
| 右舵机 PWM | 9 |
| 左门开限位 | 10 |
| 左门关限位 | 13 |
| 右门开限位 | 14 |
| 右门关限位 | 18 |
| 急停状态，低有效 | 47 |

限位和急停输入均启用内部上拉，开关另一端接 GND。舵机必须使用独立 `5–6 V`
大电流电源，禁止从 DevKit 的 5 V 引脚取电。门开合超时为 5 秒，任一条件失败
会停止两路 PWM 并进入 `fault`。

当前只为母座单片机接线，没有舵机和限位开关时，可用串口模拟门状态：

```text
door status
door sim-open
door sim-close
```

模拟状态不写 NVS，重启即恢复 `unknown`，避免以后接上真实机构时仍误用模拟结果。

### 舵机校准

舵机脉冲通过 NVS 保存，默认关闭 `1000 us`、开启 `2000 us`：

```text
servo left close 1000
servo left open 2000
servo right close 1000
servo right open 2000
door status
door open
door close
```

安装真实门体前必须拆除舵盘或让门自由运动，逐步校准，避免机构顶死。

### ESP-NOW 配对

母座串口显示当前 STA MAC：

```text
espnow info
```

在无人机串口写入母座 STA MAC 和双方共享的 32 位十六进制密钥：

```text
mlink peer <母座STA-MAC> <32位十六进制密钥>
mlink id drone-01
```

在母座串口写入无人机 STA MAC 和相同密钥：

```text
espnow peer <无人机STA-MAC> <32位十六进制密钥>
reboot
```

不要把无人机 `softAPmacAddress()` 当作 ESP-NOW 地址；无人机必须使用
`WiFi.macAddress()` 显示的 STA MAC。

### 起飞与降落握手

1. 操作员执行解锁请求，飞控保持电机零输出并发送 `TAKEOFF_REQUEST`。
2. 母座开盖，左右门都触发开限位后回复 `TAKEOFF_READY`。
3. 飞控收到匹配任务编号的回复后才把电机输出许可锁存并解锁。
4. 降落并锁定后，操作员通过无人机串口执行 `landed`。
5. 飞控确认落地状态稳定 3 秒后发送 `LANDED`。
6. 母座等待 5 秒再关盖；链路丢失、门故障或急停时保持开盖。

信道发现只在无人机未解锁且 QGroundControl 未连接时执行。扫描会使
`Drone_WiFi` 临时切换信道；飞行过程中禁止重新扫描。

### 云端管理员页面

部署后访问：

```text
https://115-29-185-41.sslip.io/mothership
```

首次安装会把随机管理员密码保存到
`/root/xiaobei-admin-password.txt`。设备 Token 不能登录管理页面。页面可查看
左右门、ESP-NOW、急停、故障和任务状态；起降任务中云端手动命令会被锁定。

自行配置生产环境时需要设置：

```text
XIAOBEI_ADMIN_TOKEN_HASH=<管理员密码的SHA-256>
XIAOBEI_ADMIN_COOKIE_SECURE=1
```

修改环境变量后重启 `xiaobei.service`。

### 当前未验证项

- 未连接舵机和门体，无法验证扭矩、干涉、限位安装位置和 20 次循环寿命。
- 未连接无人机 ESP32，无法验证实际信道扫描、加密配对和丢包恢复。
- 未解决无人机工程记录的电机加载掉电问题，禁止带桨试飞。
- CAD 已生成 STEP、STL、GLB 和姿态预览，但尚未实物打印和装配验证。

### 母座 CAD

模型源码与导出文件位于
`hardware/mechanical/mothership/`，详细参数见该目录的 README。

- 外框：`250 × 250 × 115 mm`
- 落位平台：`205 × 205 mm`
- 无人机包络：`160 × 160 × 25 mm`
- 平台相对无人机总横向余量：每方向 `45 mm`，单边约 `22.5 mm`
- 双门开启角：`100°`
- 关闭装配外形：`250 × 250 × 115 mm`
- 开启装配外形：约 `294.6 × 250 × 237.4 mm`
- 常规 256 × 256 × 256 mm FDM 打印机可打印单个 250 mm 壳体件

主要文件：

- `STEP/mothership_enlarged_closed.step`
- `STEP/mothership_enlarged_open.step`
- `STL/`：壳体、平台、导向框、左右门和舵机支架可单独打印
- `GLB/`：关闭与开启装配预览
- `closed-preview.png`、`open-preview.png`、`top-preview.png`

已完成包围盒、零件有效性、平台/无人机余量和装配相交检查。关闭状态及开启状态
的主要实体之间无大于 `0.001 mm³` 的干涉。FDM DFM 自动检查因本机缺少 Trimesh
联网依赖而未执行，不能标记为自动 DFM 通过。

## 云端部署

当前生产实例为阿里云杭州 ECS `i-bp17nshcvr5lxl2awblp`，公网
`115.29.185.41`，Ubuntu 22.04、2 核、4 GB 内存，运行全新账号下的独立
`xiaobei.service` 与 Caddy。不要修改 QQ Agent 的 `3210/5099/6081` 端口。

1. 把 `115.29.185.41` 转为弹性公网 IP，确保 `115-29-185-41.sslip.io` 稳定。
2. 在安全组开放 TCP 80 和 443。
3. 安装 Caddy 和 `uv`。
4. 将项目放到服务器，以 root 运行 `deploy/install.sh`。
5. 编辑 `/etc/xiaobei/xiaobei.env`，填入**新申请的独立** `DEEPSEEK_API_KEY`。
6. 重启服务并检查：

```bash
systemctl restart xiaobei
systemctl status xiaobei
curl https://115-29-185-41.sslip.io/healthz
```

安装脚本会生成设备 Token，原文只保存为 `/root/xiaobei-device-token.txt`，服务端只保存 SHA-256 哈希。不要把 Token 写入 Git 或截图。

## 本地开发与测试

所有下载依赖会优先使用 `D:\DevCache\uv-cache`。

```powershell
$env:UV_CACHE_DIR='D:\DevCache\uv-cache'
$env:UV_PYTHON_INSTALL_DIR='D:\DevCache\uv-python'
uv run --project server pytest server\tests firmware\tests -v
uv run --project server ruff check server
```

启动本地网关前设置环境变量：

```powershell
$env:XIAOBEI_DEVICE_ID='xiaobei-01'
$env:XIAOBEI_DEVICE_TOKEN='local-development-token'
$env:DEEPSEEK_API_KEY='REPLACE_WITH_KEY'
uv run --project server uvicorn app.main:app --port 8100
```

需要真实语音测试时：

```powershell
$env:XIAOBEI_DEVICE_TOKEN='与服务端配置一致的设备Token'
uv run --project server python server\scripts\smoke_ws.py --url wss://115-29-185-41.sslip.io/v1/device/session
```

该脚本会上传 1 秒静音并实际调用云端服务，可能产生 API 费用。

## 固件配置与烧录

固件默认使用 ESP-IDF 5.x。PlatformIO 的缓存目录可放在 D 盘：

```powershell
$env:PLATFORMIO_CORE_DIR='D:\DevCache\platformio'
$env:UV_CACHE_DIR='D:\DevCache\uv-cache'
$env:UV_PYTHON_INSTALL_DIR='D:\DevCache\uv-python'
$env:PYTHONUTF8='1'
$env:PYTHONIOENCODING='utf-8'
uv tool run --python 3.12 platformio run --project-dir D:\DevCache\xiaobei-mothership-build-20261209
uv tool run --python 3.12 platformio device monitor --project-dir D:\DevCache\xiaobei-mothership-build-20261209 -b 115200
```

ESP-IDF/PlatformIO 在中文路径下可能把 Kconfig 和链接脚本按 GBK 解码，导致构建失败。本项目推荐把源码镜像到纯英文目录后再构建：

```powershell
robocopy .\firmware D:\DevCache\xiaobei-mothership-build-20261209 /E /XD .pio
```

当前可烧录文件位于
`D:\DevCache\xiaobei-mothership-build-20261209\.pio\build\esp32-s3-devkitc-1\firmware.bin`。
修改源码后重新执行 `robocopy` 和 `platformio run`。完整离线 PlatformIO
工具链位于 `D:\DevCache\platformio`。

首次启动如果不完整，串口会进入配置模式。依次输入：

```text
wifi <SSID> <PASSWORD>
server wss://115-29-185-41.sslip.io/v1/device/session
device xiaobei-01 <设备Token>
speaker
show
reboot
```

`show` 只显示 Token 是否已设置，不显示 Token 原文。
`speaker` 会绕过 Wi-Fi、麦克风和云端 TTS，直接播放三声音阶用于硬件自检。
`gaincheck` 会回读数字增益和限幅结果，用于确认音量修改已烧录。
`tonecheck 4` 播放 4 秒不间断 1 kHz 单音，用于区分本地 I²S 和网络抖动。
`queuecheck 4` 用突发分块模拟网络抖动，经正式环形缓冲播放连续单音。

硬件诊断命令：

```text
button
buttonwatch 10
mic 5
streamtest 3
gaincheck
tonecheck 4
queuecheck 4
pir
light
air
airparse
dht
sensors
```

- `button` 显示 GPIO7 当前电平；高电平表示按下。
- `buttonwatch 10` 监测 10 秒内的按下与松开变化。
- `mic 5` 采集 5 秒 INMP441 数据，并输出峰值、RMS 和采样帧数。
- `streamtest 3` 使用正式录音任务采集 3 秒音频，但不连接 Wi-Fi。
- `pir` 读取 HC-SR501 当前数字电平。
- `light` 读取光敏模块 ADC 原始值和估算毫伏值。
- `air` 显示 CJS-701 最新环境数据。
- `airparse` 使用说明书示例帧验证 CJS-701 协议解析。
- `dht` 显示 DHT22 最新温度和湿度。
- `sensors` 汇总四路环境传感器状态。

## 设备 WebSocket 协议

连接：`wss://115-29-185-41.sslip.io/v1/device/session`

认证：`Authorization: Bearer <设备Token>`

客户端事件：

```json
{"type":"hello","protocol":1,"device_id":"xiaobei-01","fw_version":"0.6.0"}
{"type":"utterance_start","turn_id":"turn-1"}
{"type":"utterance_end","turn_id":"turn-1","duration_ms":3200}
{"type":"utterance_cancel","turn_id":"turn-1"}
{"type":"clear_conversation"}
{"type":"greeting_request"}
```

录音音频使用 WebSocket 二进制帧。服务端事件包括 `ready`、`state`、`asr_final`、`response_text`、`audio_start`、`audio_end`、`conversation_cleared` 和 `error`。回复音频使用 24 kHz、16-bit、单声道 little-endian PCM 二进制帧。

`greeting_request` 每次连接只接受一次。服务端使用固定文本“很高兴见到你”
调用 TTS，并以 `turn_id=boot-greeting` 下发音频。固件每次重新上电最多发出
一次请求，断线重连不会重复播报。

## 关键参数

| 参数 | 默认值 |
|---|---|
| 录音采样率 | 16000 Hz |
| 录音格式 | signed 16-bit mono PCM |
| 最短录音 | 500 ms |
| 最长录音 | 15000 ms |
| 回复采样率 | 24000 Hz |
| 扬声器数字增益 | 2.0×（+6 dB），带 int16 饱和限幅 |
| 播放抖动缓冲 | 64 KiB PCM，约 1.37 秒，独立 Core 1 播放任务 |
| I²S TX DMA | 8 × 256 帧，约 85 ms |
| DeepSeek 模型 | `deepseek-flash` |
| TTS 音色 | `stella` |
| 对话上下文 | 内存 6 轮 |
| 会话空闲过期 | 1800 秒 |
| 每设备限流 | 5 次/分钟，120 次/天 |
| 天气位置 | 无锡，31.4912, 120.3119 |
| 知识库 | 60 条虚构演示资料 |
| OLED | SSD1315，128×64，I2C 0x3C/0x3D |

## 隐私与安全

- 原始录音不写入服务器磁盘。
- 对话历史只保存在网关内存，网关重启或 30 分钟无交互后清空。
- 日志不记录音频、完整回答、Token 或 API Key。
- API Key 使用独立于 QQ 机器人的新 Key。
- 设备和服务端之间必须使用 HTTPS/WSS；固件使用 ESP-IDF CA bundle 验证证书。
- 知识库、README 和测试中不得出现真实校园电话、地址或个人信息。

## 禁止事项

- 不要把 DeepSeek Key 写入固件、README、Git 或截图。
- 不要把设备 Token 提交到仓库。
- 不要修改或停止现有 QQ Agent、SnowLuma 服务来给本项目腾端口。
- 不要把虚构的“江北大学”资料当成真实学校官方信息对外发布。
- 不要让机器人以官方身份提供医疗、心理、警务或消防结论。
- 不要在未确认扬声器功率和电源余量时直接接更高功率音箱。

## 版本历史

### v0.1.0 — 2026-11-28

- 建立 PRD、设计规格和实施计划。
- 实现 FastAPI 网关、DeepSeek ASR/对话/TTS、无锡天气、60 条校园知识和 WebSocket 协议。
- 实现 ESP32-S3 I2S 音频、RGB 状态灯、按键、串口配置、Wi-Fi 和语音状态机源码。
- 建立 Caddy、systemd 和安装脚本。
- 实机音频和云端联调等待采购 INMP441、MAX98357A、扬声器与电源。

### v0.2.0 — 2026-12-02

- 新增 0.96 寸 SSD1315 OLED，使用 GPIO11=SDA、GPIO12=SCL。
- 新增待机、录音、思考、播放、离线和错误六种眼睛表情。
- 屏幕缺失或 I2C 通信失败时不影响语音聊天主流程。

### v0.2.1 — 2026-12-05

- 云端迁移到新阿里云 ECS (`i-bp17nshcvr5lxl2awblp`) 和
  `115.29.185.41`。
- 使用 `wss://115-29-185-41.sslip.io/v1/device/session` 作为设备入口。
- 复用 ESP32 原设备 Token，仅更新服务端 Token 哈希，不要求设备重新配网。
- ESP32 只需通过串口重新执行一次 `server wss://115-29-185-41.sslip.io/v1/device/session`，无需更换 Token 或重新烧录固件。
- 使用独立 RAM 子账号与 Workbench 最小权限完成远程部署。
- 验证 Let’s Encrypt 证书、公网 HTTPS、WSS 鉴权以及真实
  DeepSeek TTS→ASR→对话→TTS 链路。

### v0.2.2 — 2026-12-05

- 移除 RGB 指示灯，释放 GPIO8、GPIO9 和 GPIO10。
- 按键改为高电平有效；GPIO7 内部下拉，按下时读取高电平。
- 将麦克风 DMA 缓冲移出任务栈，解决录音开始时因栈溢出重启的问题。
- 为 TTS PCM 增加跨 WebSocket 分片的字节拼接，修复奇数字节分片被拒绝和音频中断。
- 实机排查确认功放/扬声器接线松脱会导致 I2S 写入成功但无声。
- 更新按键和功放电源去耦接线说明。

### v0.3.0 — 2026-12-05

- 新建嘉立创工程 `小北语音机器人主板_20261205`，完成原理图和 PCB。
- 板框定为 100 × 80 mm、R3 圆角、四角 M2.5 安装孔，处于常见
  100 × 100 mm 低成本大板尺寸档内。
- ESP32-S3-DevKitC-1 改为直接插装，不在主板上重复设置 USB-C。
- 保留 INMP441、MAX98357A、SSD1315 OLED、按键和扬声器模块的可插拔连接。
- 完成双层 GND、+3V3、+5V 铺铜和手工避障布线。
- 将 `U1`、`J3` 的位号丝印转正，最终导出标记为 v1.1。
- 最终保存、重载后的嘉立创原生 DRC 为 0 违规；Gerber、贴装坐标和
  `.epro2` 工程备份均已导出。

### v0.3.1 — 2026-12-05

- 修正顶层铺铜优先级：`+5V=0`、`+3V3=1`、`GND=2`。
- `+5V` 和 `+3V3` 现已实际生成顶层铜皮，GND 在顶层自动避让。
- 底层继续保留整板 GND 铺铜。
- 重建后 4 块铜皮全部生成，原生 DRC 仍为 0 违规，并重新导出
  Gerber、贴装坐标和 `.epro2`。

### v0.4.0 — 2026-12-09

- 新增母座左右双门舵机、四路限位、急停和 5 秒动作超时控制。
- 新增母座 ESP32-S3 ESP-NOW 加密点对点链路、自动信道发现和任务状态机。
- 新增飞控端 `mothership_link.ino`，统一遥控、MAVLink 和 CLI 解锁入口。
- 新增云端管理员登录、母座状态页、CSRF 防护和远程开合命令。
- 新增串口舵机校准、门状态模拟和 ESP-NOW 配对命令。
- 母座固件在 ESP-IDF 5.5.0 下编译通过：RAM 约 20.6%，Flash 约 34.3%。
- 服务端 46 项测试通过，Ruff 检查通过；硬件和无人机端仍待实机验证。

### v0.4.1 — 2026-12-10

- 将母座外框从 240 mm 档扩大到 `250 × 250 × 115 mm`。
- 将落位平台扩大到 `205 × 205 mm`，无人机单边横向余量约 `22.5 mm`。
- 生成参数化 build123d 模型及关闭、开启、俯视预览。
- 导出关闭/开启 STEP、GLB 和独立部件 STL。
- 修正舵机支架与底板、开启门与壳体的装配相交。
- 自动 FDM DFM 因网络无法安装 Trimesh 依赖而未执行，不能视为通过。

### v0.4.2 — 2026-12-10

- 修复 CAD 0.11.17 的内核环境，离线恢复 build123d 0.13.0。
- `cad run`、模型构建和正式预览快照均已通过。
- 保留原空内核目录备份，避免不可恢复覆盖。
- CAD 内核修复记录已写入母座机械目录 README。

### v0.4.3 — 2026-12-10

- 进一步修复并统一 CAD 0.11.23 内核，现有 build123d 0.13.0、命令行和服务端版本一致。
- PATH 中的 `cad` 命令已升级为 0.11.23。
- 建模、正式快照和 Codex 内部 CAD 查看器调用均可离线启动。
- 保留旧 0.11.17 工具环境和两个空内核目录的备份。

### v0.5.0 — 2026-12-11

- 新增上电自检，检查 NVS、OLED、音频、麦克风和设备配置，并输出串口报告。
- WebSocket 首次就绪后请求并播放一次欢迎语“很高兴见到你”。
- 增加 `greeting_request` 协议、每连接一次限制及服务端 TTS 音频流。
- 修复松键后的录音尾包竞态：先退出录制状态再停止麦克风，避免
  `unexpected_audio` 将成功播放后的固件置为错误状态。
- 服务端 52 项测试、Ruff 和 ESP32-S3 编译通过；RAM 20.6%，Flash 34.3%。
- 已知失败方案：仅把 `audio_mic_stop()` 放在 `utterance_end` 前仍无法阻止
  已进入回调的尾包，因此改为提前切换状态由回调主动丢弃。

### v0.5.1 — 2026-12-11

- 扬声器输出新增 2.0 倍数字增益（约 +6 dB）。
- PCM 增益增加 int16 饱和限幅，避免 2 倍放大后发生数值回绕和爆音。
- 新增 `gaincheck` 串口诊断；已通过真实硬件测试：
  `0,2000,-2000,32767,-32768,32767,-32768`。
- 固件完整测试 14/14 通过，ESP32-S3 编译、烧录和 `speaker` 自检通过。
- 当前构建工具链位于 `D:\DevCache\platformio`，构建目录为
  `D:\DevCache\xiaobei-mothership-build-20261209`。

### v0.5.2 — 2026-12-11

- 新增 64 KiB PCM 环形缓冲，可吸收约 1.37 秒网络到达抖动。
- WebSocket 二进制回调不再直接阻塞写 I²S，改为投递到独立 Core 1
  高优先级播放任务。
- I²S TX DMA 从默认 6 × 240 帧提升到 8 × 256 帧（约 85 ms）。
- `audio_speaker_stream_finish()` 会等待队列播放完毕再关闭功放，避免截尾。
- 新增 `tonecheck` 连续单音和 `queuecheck` 突发分块诊断。
- 硬件验证：`tonecheck 4` 为连续单音；`queuecheck 4` 返回
  `result=ESP_OK queued_bytes=192000 capacity=65536`。
- 真实 Wi‑Fi/TTS 欢迎语已完成端到端播放，队列排空无超时。

### v0.6.0 — 2026-12-12

- 新增 HC-SR501 人体红外数字读取，GPIO21。
- 新增光敏模块 AO 模拟读取，GPIO1 / ADC1_CH0。
- 新增 CJS-701 UART 自主上传解析：`9600 8N1`、18 字节协议、
  累加和校验，GPIO41=ESP RX、GPIO40=ESP TX。
- 新增 DHT22/AM2302 单总线温湿度读取，GPIO2，基于 RMT 测量脉宽，
  2 秒采样间隔并校验 checksum。
- 新增 `pir`、`light`、`air`、`airparse`、`dht`、`sensors` 串口读取命令。
- 固件测试 14/14 通过，ESP32-S3 编译通过；硬件烧录与实物传感器验证
  需在接入对应传感器后执行。

### 已放弃或未采用方案

- **天问开发板方案**：原计划用天问板输出声音，但会增加串口/音频协同复杂度，最终由 ESP32-S3 直接驱动 I2S 功放。
- **本地 GPT-SoVITS TTS**：需要 Windows 电脑、GPU 和反向隧道，不适合独立桌面设备；改为 DeepSeek 云端 `stella`。
- **ESP32 直连云厂商 API**：会把 API Key 暴露在固件，也无法统一编排 ASR、知识库和 TTS；改为独立云网关。
- **仅 REST 一次性上传**：实现简单，但录音占内存且首段语音延迟较高；保留为故障降级方向，不作为目标协议。
- **2 核 4 GB 云服务器本地部署大型 ASR/TTS**：缺少 GPU，成本和延迟不可控；使用云端服务。
- **单色/RGB 状态灯**：增加额外 GPIO、电阻和结构复杂度；最终使用 OLED 眼睛统一显示状态。
- **100 × 70 mm 初始板框**：DevKit 的 USB 插头和天线净空偏紧，最终改为
  100 × 80 mm；仍处于 100 × 100 mm 低成本档。
- **首轮嘉立创自动布线**：生成约 90 段铜线后出现 3 条间距错误和
  12 条 GND 未连接，方案已废弃并保留在
  `hardware/eda/小北主板_自动布线失败备份.epro2`。
- **首轮 107 步手工布线**：仍有 9 条间距错误，集中在按键斜线穿越
  I²S 竖线、地过孔贴信号线和 I²C 交叉处；通过第二轮 22 步外科式改线后清零。
- **WebSocket 回调直接写 I²S**：默认 DMA 只有约 60 ms，网络分块到达不均时
  会断音；已改为 64 KiB 环形缓冲加独立播放任务。
- **直接焊 ESP32-S3 裸模组**：会增加 USB、供电、复位、下载和天线设计风险，
  与当前实机 DevKit 不兼容；本版采用 DevKit 直插载板。
- **磁铁+霍尔和双 ToF 在位检测**：首版暂不安装物理在位传感器，改为飞控显式
  发送起降状态；后续接真实机构时再评估。
- **根据 `landed` 自动关盖**：现有飞控的 `landed` 只是“电机停止且加速度接近
  1g”，无法可靠区分正常落地和空中异常；改为显式 `landed` 命令。
- **路由器固定单信道**：不要求长期固定路由器信道，改为地面阶段自动扫描
  母座 Beacon；飞行中禁止扫描，防止 QGroundControl 掉线。
- **ESP-NOW 使用 SoftAP MAC**：ESP-NOW 使用 STA 接口，SoftAP MAC 不能作为
  对端地址；改为分别打印并配置 STA MAC。
