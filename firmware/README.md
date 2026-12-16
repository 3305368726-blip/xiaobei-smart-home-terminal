# 小北智能家居终端固件

本目录是 ESP32-S3 终端固件。固件负责 I2S 录音与播放、语音 WSS 会话、ST7735 TFT
眼睛动画、Wi-Fi 管理，以及 DHT22、CJS-701、光敏和 PIR 的 MQTTS 遥测。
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
  write-flash --flash-mode dio --flash-freq 80m --flash-size 8MB --verify `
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
- 遥测每 5 秒发布一次，PIR 状态变化立即发布。
- MQTT 断线不能终止 WSS 语音；WSS 断线也不能终止传感器遥测。
- 设备通过 MQTT LWT 发布 retained `offline`。

## 测试

```powershell
$env:UV_CACHE_DIR='D:\DevCache\uv-cache'
$env:UV_PYTHON_INSTALL_DIR='D:\DevCache\uv-python'
uv run --project server pytest firmware\tests -q
```

固件契约测试禁止门体控制、舵机、ESP-NOW 或母座代码进入活动构建。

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

## 版本历史

### 与 v0.8.1 上位机配套的固件 — 2026-12-16

- 显示驱动由 SSD1315 I²C OLED 替换为 ST7735S SPI TFT。
- 分辨率更新为 128×160，SPI 时钟 20 MHz，RGB565 黑底白眼睛。
- 增加 ST7735S 初始化、分块 DMA 刷新和 6 种状态动画适配。
- 服务端与固件契约测试 `97 passed`；前端 TypeScript/Vite 构建通过。
- 启用 8 MB Octal PSRAM（80 MHz）和 `CONFIG_MBEDTLS_EXTERNAL_MEM_ALLOC`，修复 TLS 内存分配失败。
- 实机通过 WSS 认证并收到 `server_ready` 与开场语音；MQTTS 已连接，availability 和 telemetry 上报正常。
- v0.8.1 的 3D 上位机、自动灯光和无人自动扫地复用现有 PIR/光敏 MQTTS 遥测，不修改 GPIO，也不要求重新烧录；固件握手版本保持 `0.7.1`。

### v0.7.1 — 2026-12-13

- 语音 Hello 固件版本更新为 `0.7.1`。
- 明确门体、门锁和舵机控制不属于智能家居终端。
- 完整测试 `68 passed`；固件 RAM 使用 23.6%，Flash 使用 35.3%。

### v0.7.0 — 2026-12-13

- 新增 MQTTS 遥测、LWT、retained 状态和 5 秒发布周期。
- 新增 DHT22、CJS-701、光敏 ADC 和 PIR。
- 产品从校园生活助理重定位为智能家居终端。

### 已放弃方案

- 设备只通过语音网关桥接 MQTT：遥测会受语音连接影响，改为独立 MQTTS。
- MQTT 明文或匿名公网连接：改为 TLS 8883、独立账号和 ACL。
- 设备直连大模型及本地 TTS：密钥和算力要求不适合本终端，语音仍在云端完成。
- 舵机门体和无人机母座：不属于智能家居终端，禁止重新进入活动固件。
