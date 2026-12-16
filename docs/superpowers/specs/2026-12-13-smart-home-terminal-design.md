# 小鱼智能家居终端设计规格

> 历史基线：该文档记录 v0.7.x 的 MQTT/语音底架构。v0.9.0 已新增浏览器 3D 上位机、七个虚拟电器（含扫地机器人和空气净化器）、语音控制、PIR 自动灯光、无人自动扫地和 AQI 自动净化，当前范围以根目录 `README.md` 与 `docs/PRD.md` 为准；MQTT 主题、WSS 和只读 dashboard 账号仍保持兼容。

## 目标

将原校园生活助理重构为单家庭、多终端的智能家居语音终端。ESP32-S3 通过 MQTTS 上报 DHT22、CJS-701、光敏和 PIR 数据，通过独立 WSS 完成语音交互；用户自行开发的 MQTT 上位机消费遥测。

## 架构

- 设备保持 WSS 语音连接和 MQTTS 遥测连接，二者互不阻塞。
- ECS 上部署 Mosquitto：公网 8883/TLS，本机 1883/loopback。
- 每台终端有独立 `device_id`、语音 Token 哈希和 MQTT 账号。
- 云端注册表记录房间名称；语音 Token 必须匹配注册设备。
- FastAPI 订阅家庭遥测并维护最新快照。
- 本机与房间传感器问答采用确定性回答；其他问题交给 DeepSeek。

## MQTT

```text
xiaobei/v1/homes/{home_id}/devices/{device_id}/telemetry
xiaobei/v1/homes/{home_id}/devices/{device_id}/availability
```

Telemetry 使用 schema 1、QoS 1、retain；availability 使用 `online/offline`，离线由 LWT 发布。环境周期 5 秒，PIR 变化立即发布，快照超过 15 秒视为不可用。

## 安全

- Mosquitto 禁止匿名。
- 设备只允许写自己的 telemetry/availability。
- dashboard 只允许读家庭通配主题。
- gateway 只允许读同一家庭主题，并通过 loopback 连接。
- 语音 Token、MQTT 密码和 DeepSeek Key 不进入 Git。

## 产品边界

- v0.7.x 基线不控制灯、插座、空调等外部家居设备，不提供项目内置上位机。
- v0.8.0 增加明确标注的虚拟灯/空调和浏览器 3D 上位机，但不控制真实强电设备。
- 终端屏幕继续只显示眼睛动画。
- 天气默认无锡，可配置经纬度。
- 无人机母座和校园知识库归档，不参与运行或构建。

## 验收

- 两台已注册终端可同时发布并被房间区分。
- 上位机可在 5 秒内收到周期数据，PIR 变化 1 秒内收到。
- MQTT 断开不影响语音；数据过期时语音拒绝提供旧值。
- 越权发布、错误 Token 和错误设备 ID 被拒绝。
- 全量服务端、固件测试和 ESP-IDF 编译通过。
