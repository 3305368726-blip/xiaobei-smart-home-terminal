# 小北智能家居终端 PRD

## 1. 产品定义

小北是一台按键式智能家居语音终端。设备采集家庭环境与人体存在状态，通过 MQTT 上报云端；云端在同一个 ECS 提供浏览器 3D 上位机，并通过 WSS 语音链路提供传感器查询、虚拟电器开关、天气、时间和简短闲聊。

## 2. 目标

- 单家庭支持多台终端，每台终端有独立身份、房间名称和凭据。
- 环境数据 5 秒上报，PIR 变化即时上报。
- 3D 上位机通过 Blender 导出的 GLB 展示两室一厅，并实时订阅云端家庭状态。
- 客厅使用真实 PIR 和光敏；主卧、次卧提供明确标注的模拟有人/偏暗输入。
- 提供客厅灯、客厅空调、主卧灯、主卧空调、次卧灯五个虚拟开关设备。
- 自动灯光：有人且偏暗开灯，无人持续 120 秒关灯，手动操作优先。
- 语音通过确定性解析器控制五个虚拟设备，支持连续追问。
- 语音回答“这里”和明确房间的传感器问题。
- 离线、无数据、数据过期时明确拒答。
- 不提供门体、门锁、舵机、无人机母座或 ESP-NOW 控制。

## 3. 范围

首版包含：

- DHT22 温湿度。
- CJS-701 甲醛、TVOC、eCO₂、AQI、温度、湿度和等效 CO。
- 光敏 ADC。
- PIR 人体状态。
- MQTT TLS、多终端注册表、房间语音查询。
- 无锡天气和可配置经纬度。
- 浏览器 3D 上位机、管理员密码登录和实时 WebSocket 快照。
- 五个虚拟电器及语音/页面开关控制。
- PIR + 光敏自动灯光、120 秒无人保持和卧室模拟输入。

首版不包含：

- 真实市电灯、插座、继电器、红外发射及空调品牌红外码控制。
- 门体、门锁、舵机和无人机母座控制。
- 历史数据库、长期统计图表或多家庭租户。
- 手机 App、唤醒词、OTA。

## 4. 数据流

1. ESP32 采集四类传感器。
2. 每 5 秒发布完整 retained 快照；PIR 变化时立即发布。
3. Mosquitto 通过 ACL 接受设备 topic 写入。
4. 云端网关订阅家庭通配主题并缓存最新快照。
5. 可选的外部 MQTT 订阅者使用只读 `dashboard` 账号读取 retained 快照。
6. `HomeController` 计算占用保持、偏暗判定和自动灯光，并维护虚拟电器状态。
7. 浏览器通过登录会话访问 `/v1/dashboard/*`，由 WebSocket 接收实时快照。
8. 语音识别后，控制指令由确定性解析器执行；本机/房间查询由网关确定性回答；其他问题由 DeepSeek 结合家庭快照和电器状态回答。
9. TTS PCM 经 WSS 返回设备播放，使用 `stella` 音色。

## 5. 接口

```text
xiaobei/v1/homes/{home_id}/devices/{device_id}/telemetry
xiaobei/v1/homes/{home_id}/devices/{device_id}/availability
```

具体 JSON 字段和 QoS/retain/LWT 规则以 README 的 MQTT 接口章节为准。

上位机接口：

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

## 6. 非功能要求

- MQTT 连接故障不能终止语音服务。
- 单设备最后快照超过 15 秒或 availability 为 offline 时不可作为当前值。
- 设备账号只能访问自己的主题；dashboard 账号只读家庭通配主题。
- 浏览器不接触 gateway MQTT 密码，只使用管理员会话 Cookie。
- 修改接口必须带 `X-Xiaobei-CSRF: 1`；登录失败 5 次后限流 5 分钟。
- 虚拟电器状态和自动灯光设置保存到 `/var/lib/xiaobei/home-state.json`。
- 日志不得包含 Token、MQTT 密码、完整对话或音频。
- 设备传感器缺失时仍应上报其他传感器和错误字段。

## 7. 验收

- 两台注册终端能够同时发布，房间名称可区分。
- 3D 上位机在 5 秒内反映周期传感器变化，PIR 变化在 1 秒内反映。
- LWT 在异常断线后显示离线。
- “这里温度”“卧室空气质量”“客厅有人吗”返回正确房间数据。
- “打开客厅灯”“关闭主卧空调”“把它关掉”等语音指令正确执行。
- 有人且偏暗自动开灯，无人 120 秒后关灯；手动开关在相同状态下保持。
- 未登录访问被拒绝，错误密码限流，日志不包含密码或 Token。
- 过期或无数据处理不得编造。
- 母座和校园知识代码不再参与运行、构建和主文档。
