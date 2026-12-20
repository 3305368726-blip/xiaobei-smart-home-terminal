# 上位机 MQTT 接入

项目内置的 3D 上位机不直接连接 MQTT，而是在浏览器通过 FastAPI 的 `/v1/dashboard/*` 登录接口访问家庭状态。本文档面向需要自行开发外部 MQTT 监控程序的情况，`dashboard` 账号仍为只读。

## 连接参数

```text
Host: 115-29-185-41.sslip.io
Port: 8883
TLS: 是，校验公共 CA
Username: dashboard
Password: /root/xiaobei-mqtt-dashboard-password.txt
```

`dashboard` 账号只读，不能发布或控制设备。

云端网关另外向设备发布客厅灯状态消息：

```text
xiaobei/v1/homes/home-01/devices/{device_id}/commands
```

设备账号只读订阅自己的 `commands` 主题，`dashboard` 账号没有该主题权限。
当前 `commands` retained 消息使用 `schema: 2`，在 `outputs` 中同时给出
`living_light` 和 `vacuum_servo` 状态，分别控制 GPIO42 小灯泡和 GPIO47 MG90S 舵机；
`presence.off_delay_seconds` 向设备同步无人保持时间。

## 订阅主题

```text
xiaobei/v1/homes/home-01/devices/+/telemetry
xiaobei/v1/homes/home-01/devices/+/availability
```

建议 QoS 1。两类主题都是 retained，上位机启动后应立即收到每台设备最后一条消息。

## Python 示例

```python
import json
import ssl
import paho.mqtt.client as mqtt

HOST = "115-29-185-41.sslip.io"
PORT = 8883
USERNAME = "dashboard"
PASSWORD = "从受保护凭据文件读取"


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code != 0:
        raise RuntimeError(reason_code)
    client.subscribe("xiaobei/v1/homes/home-01/devices/+/telemetry", qos=1)
    client.subscribe("xiaobei/v1/homes/home-01/devices/+/availability", qos=1)


def on_message(client, userdata, message):
    text = message.payload.decode("utf-8")
    if message.topic.endswith("/telemetry"):
        payload = json.loads(text)
        print(payload["device_id"], payload["sensors"])
    else:
        print(message.topic, text)


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
client.username_pw_set(USERNAME, PASSWORD)
client.tls_set(cert_reqs=ssl.CERT_REQUIRED)
client.on_connect = on_connect
client.on_message = on_message
client.connect(HOST, PORT, keepalive=30)
client.loop_forever()
```

## 数据处理建议

- 以 `(device_id, seq)` 去重 QoS 1 的重复消息。
- 用本地接收时间入库；消息内 `uptime_ms` 只用于设备重启和诊断。
- `availability=offline` 时把设备标为离线，不要继续把 retained 快照当成实时值。
- `telemetry` 超过 15 秒未更新时，上位机应把设备标为“数据陈旧”。
- `sensors.*.valid=false` 时展示 `error`，不要显示旧值。
- 上位机显示客厅有人/无人状态时使用 `sensors.motion.raw_detected`，与设备 TFT 数据页一致；每次收到 `raw_detected=true` 后至少保持 3 秒有人，防止短脉冲造成界面闪烁。
- 扫地机器人等需要避免抖动的自动化逻辑使用 `sensors.motion.occupied`；它保留 300 ms 抗抖和默认 120 秒无人延时。`detected` 是抗抖后的瞬时触发诊断值。
