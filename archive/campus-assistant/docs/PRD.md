# Archived：“小北”校园生活助理 PRD

## 1. 产品定义

- 产品名称：小北
- 定位：桌面式、按键说话的校园生活助理
- 演示学校：虚构的“江北大学”
- 天气城市：无锡
- 主控：ESP32-S3-DevKitC-1 / ESP32-S3-WROOM-1
- 声音：DeepSeek `stella` 温和女声
- 文档版本：1.0
- 更新日期：2026-11-28

## 2. 背景与目标

设备通过按键录音，云端完成 DeepSeek ASR、DeepSeek `deepseek-flash` 对话和 DeepSeek TTS。回答通过 I2S 功放和扬声器播放。校园信息优先使用本地虚构资料库，资料不足时不得编造。

首版目标：

- 按键说话，松开后自动完成识别、回答和语音播放。
- 支持无锡天气、日期时间、江北大学演示信息和适量闲聊。
- 回答简洁，通常 1–4 句。
- 设备不保存云服务 API Key。
- 与现有 QQ Agent、SnowLuma 服务完全隔离。

## 3. 范围

首版包含：

- 按键说话，最大 15 秒。
- 16 kHz、16-bit、单声道录音。
- 24 kHz、16-bit、单声道回复音频。
- 云端 ASR、对话和 TTS。
- 60 条虚构校园知识。
- 串口配置、Wi-Fi 自动重连。
- 0.96 寸 SSD1315 I2C OLED，显示随状态变化的眼睛动画。
- 单个个人设备使用。

首版不包含：

- 唤醒词、全双工自然打断、手机 App、网页管理后台。
- 电池、充电管理、本地大模型、本地 TTS。
- OTA 自动升级、音乐播放、智能家居控制。

## 4. 用户故事

- 用户按住按键问天气，小北播报无锡温度、体感和降雨概率。
- 用户询问图书馆或食堂时间，小北引用江北大学演示资料回答。
- 用户连续追问，小北能使用当前会话最近 6 轮上下文。
- 播放时再次按键，设备立即停止播放并开始新录音。
- 长按 5 秒取消当前录音并清空本次会话。
- 网络断开时 OLED 显示离线眼睛，恢复后设备自动重连。

## 5. 硬件

必需器件：

| 器件 | 型号 |
|---|---|
| 主控 | ESP32-S3-DevKitC-1，已有 |
| 麦克风 | INMP441 |
| 功放 | MAX98357A |
| 扬声器 | 4Ω 3W 或 8Ω 2W |
| 交互 | 按下输出高电平的按键模块 |
| 电源 | USB-C 5V 2A |
| 电源去耦 | 470 µF + 0.1 µF |

默认接线：

| 功能 | GPIO |
|---|---|
| INMP441 BCLK / WS / DATA | 4 / 5 / 6 |
| MAX98357A BCLK / LRC / DIN | 15 / 16 / 17 |
| 按键，按下输出高电平 | 7 |
| OLED SDA / SCL | GPIO11 / GPIO12 |
| OLED 供电 | 3.3V，地址 0x3C 或 0x3D |

## 6. 系统架构

```text
ESP32-S3
  │ WSS + Bearer Token
  ▼
Caddy HTTPS 443
  │
FastAPI 127.0.0.1:8100
  ├─ DeepSeek ASR
  ├─ 校园知识检索
  ├─ 无锡 Open-Meteo
  ├─ DeepSeek 对话
  └─ DeepSeek TTS
```

服务器为 Ubuntu 22.04，现有 ECS 公网 IP `115.29.185.41`。项目使用独立系统用户、独立目录和独立 systemd 服务，不修改现有 `3210/5099/6081` 端口。

## 7. 接口与协议

连接：`wss://115-29-185-41.sslip.io/v1/device/session`

认证：`Authorization: Bearer <设备Token>`

客户端事件：

- `hello`
- `utterance_start`
- `utterance_end`
- `utterance_cancel`
- `clear_conversation`

服务端事件：

- `ready`
- `state`
- `asr_final`
- `response_text`
- `audio_start`
- `audio_end`
- `conversation_cleared`
- `error`

录音使用二进制 PCM；回复音频使用 24 kHz signed 16-bit little-endian mono PCM。

## 8. 云端服务

- ASR：`POST https://api.deepseek.com/v1/tools/asr`
- 对话：`POST https://api.deepseek.com/chat/completions`，模型 `deepseek-flash`
- TTS：`POST https://api.deepseek.com/v1/tools/tts`，`voice_id=stella`、`format=pcm`
- 天气：Open-Meteo，无锡 `31.4912, 120.3119`
- 时间：服务器 `Asia/Shanghai`

生产服务使用一支独立 DeepSeek API Key；设备使用独立随机 Bearer Token。服务端只保存设备 Token 的 SHA-256 哈希。

## 9. 隐私、安全与限额

- 原始录音不落盘，ASR 完成后释放内存。
- 对话历史仅保存在网关内存，最多 6 轮。
- 30 分钟无交互或网关重启后清空上下文。
- 日志不记录音频、完整对话、Token 或 API Key。
- 每设备限制 5 次/分钟、120 次/天。
- 连续 3 次服务失败后冷却 30 秒。
- 单轮最长 90 秒，超时和 TTS 中断不得产生残缺回复播放。
- 涉及紧急风险时提示 120、110 或 119，不冒充专业服务。

## 10. 验收标准

1. 安静环境固定普通话测试集识别准确率不低于 90%。
2. 网络正常时，松开按键后 8 秒内开始播放，完整回复通常不超过 20 秒。
3. 20 条固定校园问题至少 90% 命中正确资料。
4. 未命中知识库时明确说明暂无江北大学正式资料。
5. 连续运行 2 小时无死机或内存持续增长。
6. 网络恢复后自动重连，无需重新上电。
7. 播放中按键可立即打断；长按 5 秒清空当前上下文。
8. 客户端、日志和 README 中不存在真实 API Key 或设备 Token。
