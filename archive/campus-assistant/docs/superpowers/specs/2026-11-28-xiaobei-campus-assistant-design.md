# Archived：小北校园生活助理设计规格

## 目标

构建一个桌面式 ESP32-S3 按键语音聊天机器人。设备负责录音、联网、状态灯和扬声器播放；云端 FastAPI 网关负责 DeepSeek ASR、校园知识检索、无锡天气、DeepSeek 对话和 DeepSeek `stella` 女声 TTS。

## 固定决策

- 演示学校为虚构的“江北大学”，天气城市为无锡。
- 设备为 ESP32-S3-DevKitC-1，按键说话，不做唤醒词和电池。
- 录音为 16 kHz、16-bit、单声道 PCM，最长 15 秒。
- 回复音频为 DeepSeek TTS 输出的 24 kHz、16-bit、单声道 PCM。
- 对话上下文只保存在内存，最多 6 轮，30 分钟无交互后清空。
- API Key 只存在服务器 `/etc/xiaobei/`；设备只持有独立 Bearer Token。
- 网关独立运行在 `127.0.0.1:8100`，Caddy 对外提供 HTTPS。
- 原始录音不落盘，日志不记录完整文本、音频、Token 或 API Key。
- 校园知识库包含 60 条虚构演示资料，没有命中时必须明确说明不是正式资料。

## 设备接口

连接：`wss://<host>/v1/device/session`

认证：`Authorization: Bearer <device-token>`

客户端文本事件：`hello`、`utterance_start`、`utterance_end`。

客户端二进制帧：16 kHz signed 16-bit little-endian mono PCM。

服务端文本事件：`ready`、`state`、`asr_final`、`response_text`、`audio_start`、`audio_end`、`error`。

服务端二进制帧：24 kHz signed 16-bit little-endian mono PCM。

## 云端接口

- `POST https://api.deepseek.com/v1/tools/asr`
- `POST https://api.deepseek.com/chat/completions`，模型 `deepseek-flash`
- `POST https://api.deepseek.com/v1/tools/tts`，`voice_id=stella`、`format=pcm`
- Open-Meteo 无锡天气：`31.4912, 120.3119`

## 验收

- 后端单元与集成测试通过。
- 60 条知识资料的固定问答命中率至少 90%。
- WebSocket 模拟设备可完成音频上传、事件顺序、PCM 播放和错误处理。
- 固件工程可用 ESP-IDF 构建，硬件未接入时至少通过静态检查和配置校验。
- 部署文件不包含真实密钥，README 解释接线、参数、运行、测试和已知失败方案。
