# 上位机 MQTT 接入

## 连接参数

```text
Host: 115-29-185-41.sslip.io
Port: 8883
TLS: 是，校验公共 CA
Username: dashboard
Password: /root/xiaobei-mqtt-dashboard-password.txt
```

`dashboard` 账号只读，不能发布或控制设备。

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
