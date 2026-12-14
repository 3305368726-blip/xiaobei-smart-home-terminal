# Archived：无人机母座协议

## 1. 设备边界

- 母座：ESP32-S3，运行 ESP-IDF 固件，负责 Wi-Fi/WebSocket、舵机、门限位、
  急停和 ESP-NOW。
- 无人机：ESP32-D0WD-V3，运行 Arduino 飞控固件，负责 ESP-NOW、起飞许可门控
  和显式降落确认。
- 首版没有无人机在位传感器。母座不能根据自身传感器判断无人机是否已经落稳。

## 2. ESP-NOW 帧

所有字段使用小端序，帧固定为以下结构：

| 字段 | 长度 | 说明 |
|---|---:|---|
| `magic` | 4 | `0x5053484d` |
| `version` | 1 | 当前为 `1` |
| `type` | 1 | 消息类型 |
| `flags` | 2 | 预留 |
| `mission_id` | 4 | 一次起降任务编号 |
| `sequence` | 4 | 发送端递增序号 |
| `drone_id` | 16 | 无人机标识，不要求结尾 `\0` |
| `left_door` | 1 | 母座左门状态 |
| `right_door` | 1 | 母座右门状态 |
| `drone_state` | 1 | 无人机状态 |
| `reserved` | 1 | 预留 |
| `uptime_ms` | 4 | 发送端运行时间 |

消息类型：

| 值 | 名称 | 方向 |
|---:|---|---|
| 1 | `BEACON` | 母座广播 |
| 2 | `TAKEOFF_REQUEST` | 无人机到母座 |
| 3 | `TAKEOFF_READY` | 母座到无人机 |
| 4 | `TAKEOFF_REJECTED` | 母座到无人机 |
| 5 | `TAKEOFF_STARTED` | 无人机到母座 |
| 6 | `DISARMED` | 无人机到母座 |
| 7 | `LANDED` | 无人机到母座 |
| 8 | `DOOR_STATE` | 保留 |
| 9 | `FAULT` | 保留 |
| 10 | `PING` | 无人机到母座 |
| 11 | `PONG` | 母座到无人机 |
| 12 | `TAKEOFF_CANCEL` | 无人机到母座 |

## 3. 配对与信道

1. 母座 `espnow info` 显示 ESP32-S3 STA MAC。
2. 无人机 `mlink peer <母座MAC> <32位十六进制密钥>` 保存对端和加密密钥。
3. 无人机 `mlink` 显示自己的 STA MAC。
4. 母座 `espnow peer <无人机STA-MAC> <相同密钥>` 保存对端。
5. 双方重启后建立加密点对点链路。

母座在当前 Wi-Fi 信道每 100 ms 广播 Beacon。无人机优先尝试上次成功信道，
然后扫描 1–13 信道。扫描仅允许在未解锁且没有 QGroundControl 客户端连接时
进行；飞行中禁止扫描。

## 4. 状态机

1. 无人机收到解锁请求，保持电机零输出。
2. 无人机发送 `TAKEOFF_REQUEST`，等待最多 12 秒。
3. 母座开盖，双门开限位确认后发送 `TAKEOFF_READY`。
4. 无人机锁存本次起飞许可并执行解锁，随后发送 `TAKEOFF_STARTED`。
5. 操作员在无人机落地后先锁定。
6. 操作员执行无人机串口 `landed`。
7. 飞控要求 `landed == true` 连续 3 秒后发送 `LANDED`。
8. 母座等待 5 秒后关盖。

超时、拒绝、门故障、急停或链路丢失时不授予起飞许可。已经起飞后链路丢失
不会主动锁定无人机；母座保持开盖，等待恢复通信或人工处理。

## 5. 云端接口

- `GET /mothership`：管理页面。
- `POST /mothership/login`：JSON `{"password":"..."}`。
- `POST /mothership/logout`：注销。
- `GET /v1/mothership/status`：管理员状态。
- `POST /v1/mothership/command`：JSON `{"action":"open"|"close"}`。

写操作要求管理员会话 Cookie 和 `X-CSRF-Token`。起降任务执行期间远程手动
命令被锁定。

设备通过现有 `/v1/device/session` WebSocket 发送：

```json
{"type":"mothership_state","left":"open","right":"open","emergency":false,
 "fault":null,"espnow_online":true,"mission":"ready","drone_state":"armed"}
{"type":"mothership_ack","command_id":"cmd-123","accepted":true,"reason":null}
```

服务端发送：

```json
{"type":"mothership_command","command_id":"cmd-123","action":"open"}
```
