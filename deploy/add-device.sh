#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run as root." >&2
  exit 1
fi

if [[ $# -ne 2 ]]; then
  echo "usage: add-device.sh <device-id> <room-name>" >&2
  exit 2
fi

device_id="$1"
room="$2"
if [[ ! "$device_id" =~ ^[a-z0-9][a-z0-9-]{1,62}$ ]]; then
  echo "device-id must contain lowercase letters, digits and hyphens" >&2
  exit 2
fi
if [[ -z "$room" ]]; then
  echo "room-name is required" >&2
  exit 2
fi

config_root="/etc/xiaobei"
env_file="$config_root/xiaobei.env"
registry="$config_root/devices.json"
mosquitto_conf="/etc/mosquitto/mosquitto.conf"

if [[ ! -f "$env_file" || ! -f "$registry" ]]; then
  echo "Xiaobei configuration is not installed." >&2
  exit 3
fi

set -a
# shellcheck disable=SC1090
source "$env_file"
set +a

home_id="${XIAOBEI_HOME_ID:-home-01}"
public_host="${XIAOBEI_PUBLIC_HOST:-115-29-185-41.sslip.io}"
voice_token="$(openssl rand -hex 32)"
voice_hash="$(printf '%s' "$voice_token" | sha256sum | awk '{print $1}')"
mqtt_password="$(openssl rand -hex 32)"

python3 - "$registry" "$device_id" "$room" "$voice_hash" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
device_id, room, token_hash = sys.argv[2:]
data = json.loads(path.read_text(encoding="utf-8"))
if any(item["device_id"] == device_id for item in data["devices"]):
    raise SystemExit(f"device already exists: {device_id}")
data["devices"].append(
    {
        "device_id": device_id,
        "room": room,
        "voice_token_hash": token_hash,
        "enabled": True,
    }
)
temporary = path.with_suffix(".tmp")
temporary.write_text(
    json.dumps(data, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8",
)
temporary.replace(path)
PY

if [[ -f /etc/mosquitto/passwd ]]; then
  mosquitto_passwd -b /etc/mosquitto/passwd "$device_id" "$mqtt_password"
else
  mosquitto_passwd -c -b /etc/mosquitto/passwd "$device_id" "$mqtt_password"
fi

python3 - "$registry" "$home_id" /etc/mosquitto/acl <<'PY'
import json
import sys
from pathlib import Path

registry_path, home_id, acl_path = sys.argv[1:]
data = json.loads(Path(registry_path).read_text(encoding="utf-8"))
lines = []
for device in data["devices"]:
    if not device.get("enabled", True):
        continue
    device_id = device["device_id"]
    lines.extend(
        [
            f"user {device_id}",
            f"topic write xiaobei/v1/homes/{home_id}/devices/{device_id}/telemetry",
            f"topic write xiaobei/v1/homes/{home_id}/devices/{device_id}/availability",
            f"topic read xiaobei/v1/homes/{home_id}/devices/{device_id}/commands",
            "",
        ]
    )
lines.extend(
    [
        "user gateway",
        f"topic read xiaobei/v1/homes/{home_id}/devices/+/telemetry",
        f"topic read xiaobei/v1/homes/{home_id}/devices/+/availability",
        f"topic write xiaobei/v1/homes/{home_id}/devices/+/commands",
        "",
        "user dashboard",
        f"topic read xiaobei/v1/homes/{home_id}/devices/+/telemetry",
        f"topic read xiaobei/v1/homes/{home_id}/devices/+/availability",
        "",
    ]
)
Path(acl_path).write_text("\n".join(lines), encoding="utf-8")
PY

credential_file="/root/xiaobei-device-${device_id}.txt"
install -m 0600 -o root -g root /dev/null "$credential_file"
cat >"$credential_file" <<EOF
device_id=$device_id
room=$room
home_id=$home_id
voice_token=$voice_token
mqtt_uri=mqtts://$public_host:8883
mqtt_username=$device_id
mqtt_password=$mqtt_password
EOF

if systemctl is-active --quiet mosquitto; then
  systemctl reload mosquitto
fi
if systemctl is-active --quiet xiaobei.service; then
  systemctl restart xiaobei.service
fi

echo "Device credentials stored at $credential_file"
