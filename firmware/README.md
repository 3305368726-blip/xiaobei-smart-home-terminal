# 小鱼智能家居终端固件

本目录是 ESP32-S3 终端固件。固件负责 I2S 录音与播放、语音 WSS 会话、ST7735 TFT
数据总览/眼睛表情/中文回答三页、音乐 PCM 播放、Wi-Fi 管理、DHT22/CJS-701/光敏/PIR 的
MQTTS 遥测，以及由客厅灯状态驱动的 GPIO42 3.3V 小灯泡和由扫地机器人运动状态驱动的
GPIO47 MG90S 5V 舵机 PWM。
完整硬件、云端架构和部署说明见项目根目录的 `README.md`。

## 目标平台

- ESP32-S3-DevKitC-1 / ESP32-S3-WROOM-1。
- 实际板卡为 16 MB Flash + 8 MB Octal PSRAM；当前镜像头按 8 MB Flash 构建，已启用 8 MB PSRAM。
- ESP-IDF 5.5.0，PlatformIO。
- MQTTS 遥测与 WSS 语音使用两条独立连接。

## 构建

不要把中文工程路径直接交给 ESP-IDF 工具链。先同步到英文缓存目录：

```powershell
$src='C:\Users\liu\Documents\ChatGPT\天问聊天机器人\firmware'
$dst='D:\DevCache\xiaobei-build'
robocopy $src $dst /E
$env:PLATFORMIO_CORE_DIR='D:\DevCache\platformio'
$env:UV_CACHE_DIR='D:\DevCache\uv-cache'
$env:UV_PYTHON_INSTALL_DIR='D:\DevCache\uv-python'
uv tool run --python 3.12 platformio run --project-dir $dst
```

修改 `sdkconfig.defaults` 后，需先备份或移除构建目录中旧的 `sdkconfig.esp32-s3-devkitc-1`，再重新运行 PlatformIO，否则旧的生成配置不会自动被新默认值覆盖。

构建产物位于：

```text
D:\DevCache\xiaobei-build\.pio\build\esp32-s3-devkitc-1\
```

## 烧录

烧录前确认设备对应的 USB 串口，例如 `COM10`。以下命令只写 bootloader、
分区表和应用程序，不擦除 NVS，因此已保存的 Wi-Fi、设备 Token、Home ID 和
MQTT 凭据会保留：

```powershell
& 'D:\DevData\platformio\penv\Scripts\python.exe' `
  'D:\DevData\platformio\packages\tool-esptoolpy\esptool.py' `
  --chip esp32s3 --port COM10 --baud 460800 `
  --before default-reset --after hard-reset `
  write-flash --flash-mode dio --flash-freq 80m --flash-size 8MB --no-progress `
  0x0 bootloader.bin `
  0x8000 partitions.bin `
  0x10000 firmware.bin
```

偏移固定为：

| 偏移 | 文件 |
|---:|---|
| `0x0` | `bootloader.bin` |
| `0x8000` | `partitions.bin` |
| `0x10000` | `firmware.bin` |

不要执行 `erase-flash`，也不要向 NVS 区写入静态镜像，否则会清除设备配置。

## 串口配置

首次配置或更换云端地址时，通过 USB 串口输入：

```text
wifi <ssid> <password>
server wss://115-29-185-41.sslip.io/v1/device/session
device xiaobei-01 <voice-token>
home home-01
mqtt mqtts://115-29-185-41.sslip.io:8883 xiaobei-01 <mqtt-password>
show
reboot
```

`show` 只显示凭据是否已设置，不输出 Token 或密码原文。凭据保存在 NVS，
不得写入源码、README、Git 或聊天记录。

## 自检

- 启动自检会检查 I2S、麦克风、功放、ST7735 TFT 和传感器初始化结果。
- 按键按下为高电平。
- 遥测每 5 秒发布一次，PIR 抗抖触发或稳定占用状态变化立即发布。
- PIR 连续高电平达到 300 ms 才确认运动，并按云端 `presence.off_delay_seconds` 保持稳定占用状态；数据页、MQTT 遥测和云端统一读取该状态，原始电平仅用于诊断。
- 设备订阅 `xiaobei/v1/homes/{home_id}/devices/{device_id}/commands`，解析 `schema: 2`
  的 `outputs.living_light` 和 `outputs.vacuum_servo`，分别控制 GPIO42 与 GPIO47；QoS 1、
  retained，重连后自动恢复当前状态。固件仍兼容旧的 `schema: 1` 客厅灯消息和过渡字段
  `vacuum_motor`。
- MQTT 断线不能终止 WSS 语音；WSS 断线也不能终止传感器遥测。
- 设备通过 MQTT LWT 发布 retained `offline`。
- WSS 使用 8 KB 任务栈、3 秒重连、8 秒网络/发送超时、5 秒 Ping、10 秒 Pong 超时和 TCP Keepalive；Wi-Fi 启动后调用 `esp_wifi_set_ps(WIFI_PS_NONE)` 关闭省电。
- 每轮录音先写入 480 KB PSRAM 缓冲，由独立 `voice_tx` 任务按 640 字节分块发送；播放缓冲为 PSRAM 中的 1 MB 静态 `xStreamBuffer`。
- TFT 默认显示真实传感器总览和各房间设备状态；原眼睛表情渲染保留；普通对话自动显示云端渲染的中文回答页，播放结束后 30 秒回到进入回答页前的普通页面。
- 支持语音和串口在 `data`、`face`、`answer` 三页之间切换；手动选择的模式不自动返回。
- 回答位图固定为 128×136、1-bit、2176 字节，最多 4 页，存入 PSRAM；每 4 秒翻页。Base64、尺寸、页数或轮次不合法时丢弃，不中断语音。

## 测试

```powershell
$env:UV_CACHE_DIR='D:\DevCache\uv-cache'
$env:UV_PYTHON_INSTALL_DIR='D:\DevCache\uv-python'
uv run --project server pytest firmware\tests -q
```

固件契约测试禁止门体、门锁、无人机母座或 ESP-NOW 代码进入活动构建；GPIO47 上的 MG90S 扫地模拟舵机属于允许组件。

## 显示接线

当前显示为 ST7735S 1.8 寸 128×160 SPI TFT：

| TFT 引脚 | ESP32-S3 |
|---|---:|
| GND | GND |
| VCC | 3.3V |
| SCL | GPIO12（SPI SCLK） |
| SDA | GPIO11（SPI MOSI） |
| RST | GPIO13 |
| DC | GPIO14 |
| CS | GPIO18 |
| BLK | 3.3V |

`VCC` 禁止接 5V；`SCL/SDA` 是 SPI 信号，不是 I²C。

## 传感器接线速查

| 模块 | 模块引脚 | ESP32-S3 | 备注 |
|---|---|---:|---|
| CJS-701 | VCC / GND | 3.3V / GND | 3.3V 供电，共地 |
| CJS-701 | 模块 TX | GPIO40 | **交叉连接**，ESP RX / UART1 |
| CJS-701 | 模块 RX | GPIO41 | **交叉连接**，ESP TX / UART1 |
| DHT22（当前未接） | VCC / GND / DATA | 3.3V / GND / GPIO2 | DATA 需 5.1kΩ 上拉到 3.3V |
| 光敏模块 | VCC / GND / AO | 3.3V / GND / GPIO1 | ADC1_CH0 |
| HC-SR501 | VCC / GND / OUT | 5V / GND / GPIO21 | 人体红外 |
| 客厅灯小灯泡 | 正极 / 负极 | GPIO42 / GND | 3.3V 小灯泡，高电平点亮；不接市电 |
| MG90S 扫地模拟舵机 | 信号 / 电源 / GND | GPIO47 / 5V / GND | 50Hz PWM；舵机电源不要接 3.3V |

HC-SR501 的 `VCC` 必须接 5V，不能接 3.3V。模块最低工作电压为 4.5V，接 3.3V 会周期性误触发；其板载 `7133-1`、`22 µF`、`103` 和 `104` 已构成去耦，不需要重复加外部电源电容。

完整接线图和检查说明见根目录 `README.md` 与 `docs/wiring.svg`。

设备串口可用以下只读命令检查 CJS-701：

```text
air        # 最新解析值
airdiag    # UART 收包字节、有效帧、校验错误、末尾原始字节
airparse   # 用示例帧验证解析器
sensors    # PIR、光照、CJS-701、DHT22 总览
pir        # 原始电平、抗抖触发、稳定占用、上次运动年龄和无人保持时间
bulb       # 查看小灯泡 GPIO42 当前输出状态
bulb on    # 手动点亮小灯泡
bulb off   # 手动熄灭小灯泡
servo      # 查看舵机状态：SWEEP 或 CENTER
servo on   # 开始 800–2200µs 往复摆动
servo off  # 回到 1500µs 中位
mic 5      # 采集 5 秒并输出麦克风 peak、rms、frames
streamtest 3 # 运行正常麦克风采集任务 3 秒
wstest 100 20 # 直接发送 100 个 640 字节 WebSocket 帧，诊断 TLS/TCP 上行
screen      # 查询当前 TFT 页面
screen face # 切换到保留的眼睛表情页
screen data # 切换到传感器和设备状态总览页
screen answer # 显示最近一次回答
```

当前实机诊断：CJS-701 的 UART 已对调为 TX→GPIO40、RX→GPIO41，`airdiag` 为 `rx_bytes=90 / valid_frames=5 / checksum_errors=0`，实时读到 AQI 14、eCO₂ 421 ppm、TVOC 0.044 mg/m³、甲醛 0.009 mg/m³、温度 25.71°C、湿度 31.21%；DHT22 当前未接，因此无效属预期。

## 版本历史

### v0.9.8 修订 — 2026-12-20 PIR 显示 3 秒保持

- 新增 `PIR_DISPLAY_HOLD_MS 3000` 和 `pir_sensor_display_occupied()`：TFT 每次看到 `raw_detected=1` 后至少保持 `YES` 3 秒。
- 显示保持与稳定占用分离；MQTT、云端自动化和扫地机器人继续使用 300 ms 抗抖与 120 秒无人保持的 `occupied`。
- 串口 `pir` 输出新增 `display` 字段，可分别观察原始值、3 秒显示保持值和稳定占用值。

### v0.9.8 修订 — 2026-12-20 PIR 显示与自动化拆分

- TFT 数据页改为直接显示 `pir_sensor_raw_detected()`：HC-SR501 输出回到低电平时屏幕立即显示 `NO`。
- MQTT 继续上报 `pir_sensor_occupied()` 的稳定占用状态，云端扫地机器人自动化保持 300 ms 抗抖与 120 秒无人延时；云端上位机的客厅有人/无人显示改为跟随 `raw_detected`。
- 串口 `pir`/`sensors` 继续同时输出 `pir_raw` 和 `occupied`，便于分别诊断原始电平与稳定占用。

### v0.9.8 修订 — 2026-12-20

- PIR 增加 300 ms 连续高电平抗抖和本地稳定占用状态；默认无人保持 120 秒，并由云端 `presence.off_delay_seconds` 动态同步。
- MQTT `motion` 增加 `raw_detected`、`occupied`、`last_motion_age_ms` 和 `off_delay_ms`；`detected` 现在表示抗抖后的运动触发。
- TFT 数据页改为显示稳定占用状态，串口 `pir`/`sensors` 同时输出原始触发和稳定状态，便于区分传感器抖动与真实运动。
- 实机复核确认 HC-SR501 必须接 5V；3.3V 欠压会导致约 1 秒高电平与约 2.5 秒封锁时间循环的误触发，改接 5V 后无人采样不再触发。

### v0.9.8 — 2026-12-14

- 新增 `DISPLAY_PAGE_ANSWER` 和 `answer_screen.c/.h`：在 PSRAM 中用双缓冲保存最多 4 页回答位图，校验轮次、尺寸、页码和 2176 字节固定长度。
- `voice_session.c` 解析 `response_text.show_as_answer`、`display_page` 和 `display_action`；使用 mbedTLS 解码 Base64，非法数据只记录错误码。
- 新增 `screen_mode.c/.h`：普通回答自动进入回答页，`audio_end` 排空播放缓冲后 30 秒返回进入回答页前的普通页面；语音或串口手动选择后取消自动返回。
- 回答页每 4 秒翻页；原 `render_frame`、`draw_open_eye`、`draw_arc` 和数据页代码完整保留。
- 串口命令增加 `screen answer`；语音“显示数据页 / 显示表情 / 显示刚才的回答”等确定性指令由云端解析后下发 `display_action`。
- 音乐播放采用独立 `+12 dB` 数字增益，TTS 和提示音保持 `+6 dB`；停止音乐或音乐自然结束后自动恢复语音增益。
- 固件握手版本更新为 `0.9.8`。已知未采用方案：在固件内置完整中文字库会占用大量 Flash，改为云端用 Noto Sans CJK 渲染位图。

### v0.9.7 — 2026-12-14

- 新增 `music_player.c/.h` 和 `VOICE_MUSIC` 状态，支持流式 PCM 音乐播放、停止与按键打断。
- 云端 `/v1/music/stream/{track_id}` 通过 `ffmpeg` 转成 24 kHz 单声道 s16le PCM，固件复用 I2S 扬声器链路播放。
- 固件握手版本更新为 `0.9.7`。

### v0.9.6 — 2026-12-18

- 新增 TFT 数据总览页 `render_data_frame`，显示 CJS-701、DHT22、光敏、PIR、联网/语音状态和七个虚拟设备状态。
- 新增 `font5x7.c` 点阵字体模块和 RGB565 彩色文本绘制；超过 15 秒的传感器数据或未连接 MQTT 的设备状态显示 `--`。
- 原眼睛表情绘制函数 `render_frame`、`draw_open_eye`、`draw_arc` 等完整保留；默认页为 `DISPLAY_PAGE_DATA`，串口 `screen [data|face]` 可切换。
- 解析云端 `commands` 中的 `appliances` 快照，支持 `living_light`、`living_ac`、`master_light`、`master_ac`、`second_light`、`robot_vacuum`、`air_purifier`。
- 固件握手版本更新为 `0.9.6`；服务端/固件测试 `119 passed`，固件编译通过。

### v0.9.5 — 2026-12-18

- 语音录音改为 PSRAM 整轮缓冲（480 KB）加独立 `voice_tx` 分块发送任务；断线后保留当前录音，重连后重发同一 `turn_id`。
- WebSocket 任务栈从 4 KB 增至 8 KB，重连/网络超时调整为 3 秒/8 秒，增加 Ping/Pong 和 TCP Keepalive；固件握手版本更新为 `0.9.5`。
- WebSocket 任务实测剩余栈约 488 字节且 64 KB 播放缓冲在一轮 100–200 KB TTS 音频下发时会阻塞回调；改为 PSRAM 显式分配的 1 MB 静态 `xStreamBuffer`。
- 关闭 Wi-Fi 省电（`WIFI_PS_NONE`），减少手机热点下持续 TLS 音频传输停顿。
- 新增 `wstest [frames] [ms]` 串口传输诊断命令；实机验证真实按键录音、ASR、对话和 111 KB TTS 完整播放。
- 固件测试 `30 passed`，全部服务端/固件测试 `117 passed`，ESP32-S3 固件编译、烧录和运行通过。

### v0.9.4 — 2026-12-18

- 新增 GPIO47 50Hz LEDC PWM 输出和 MG90S 5V 舵机模块 `vacuum_servo.c`，增加串口命令 `servo [on|off]`。
- 扫地机器人运动时舵机以 800–2200µs 往复摆动，停止时回到 1500µs 中位。
- MQTT 命令支持 `schema: 2` 整体输出快照，同时同步 `living_light` 与 `vacuum_servo`；兼容旧客厅灯命令和 `vacuum_motor` 字段。
- 修复 Wi-Fi 断线重连事件位未消费、已连接后仍重复调用 `esp_wifi_connect()` 的问题。
- 固件握手版本更新为 `0.9.4`；服务端与固件契约测试 `112 passed`。

### v0.9.3 — 2026-12-18

- 新增 GPIO42 高电平输出的小灯泡和 `living_light.c` 模块。
- MQTT 客户端连接后订阅设备 `commands` 主题，解析 `living_light` retained JSON 命令。
- 新增串口诊断命令 `bulb [on|off]`。
- 固件握手版本更新为 `0.9.3`；服务端与固件契约测试 `109 passed`，固件编译通过。

### 与 v0.9.0 上位机配套的固件 — 2026-12-16

- 显示驱动由 SSD1315 I²C OLED 替换为 ST7735S SPI TFT。
- 分辨率更新为 128×160，SPI 时钟 20 MHz，RGB565 黑底白眼睛。
- 增加 ST7735S 初始化、分块 DMA 刷新和 6 种状态动画适配。
- 服务端与固件契约测试 `101 passed`；前端 TypeScript/Vite 构建通过。
- 启用 8 MB Octal PSRAM（80 MHz）和 `CONFIG_MBEDTLS_EXTERNAL_MEM_ALLOC`，修复 TLS 内存分配失败。
- 实机通过 WSS 认证并收到 `server_ready` 与开场语音；MQTTS 已连接，availability 和 telemetry 上报正常。
- 新增 `airdiag` 只读诊断命令和 CJS-701 UART 收包/帧校验统计。
- v0.9.0 已烧录带 `airdiag` 固件；Wi-Fi、Token、MQTT 等 NVS 配置保留，固件握手版本保持 `0.7.1`。

### v0.7.1 — 2026-12-13

- 语音 Hello 固件版本更新为 `0.7.1`。
- 明确门体、门锁和舵机控制不属于智能家居终端。
- 完整测试 `68 passed`；固件 RAM 使用 23.6%，Flash 使用 35.3%。

### v0.7.0 — 2026-12-13

- 新增 MQTTS 遥测、LWT、retained 状态和 5 秒发布周期。
- 新增 DHT22、CJS-701、光敏 ADC 和 PIR。
- 产品从校园生活助理重定位为智能家居终端。

### 已放弃方案

- 保持 Wi-Fi 默认省电模式：手机热点下持续 TLS 音频传输易出现停顿和 TLS 错误，改为 `WIFI_PS_NONE`。
- 启用 `CONFIG_ESP_WS_CLIENT_SEPARATE_TX_LOCK=y`：实测发送音频会立即出现 TLS 错误，已撤回。
- 在麦克风回调内直接发送 WebSocket：会阻塞音频采集，改为 PSRAM 录音缓冲加独立发送任务。
- 使用默认 4 KB WebSocket 任务栈和 64 KB 播放缓冲：TTS 大块下发时阻塞回调且栈余量不足，改为 8 KB 栈和 1 MB PSRAM 静态缓冲。
- 使用动态 `xStreamBufferCreate` 创建 1 MB 缓冲：启动报 `ESP_ERR_NO_MEM`，改为 `heap_caps_malloc` PSRAM 加 `xStreamBufferCreateStatic`。
- 设备只通过语音网关桥接 MQTT：遥测会受语音连接影响，改为独立 MQTTS。
- MQTT 明文或匿名公网连接：改为 TLS 8883、独立账号和 ACL。
- 设备直连大模型及本地 TTS：密钥和算力要求不适合本终端，语音仍在云端完成。
- 舵机门体和无人机母座：不属于智能家居终端，禁止重新进入活动固件。
