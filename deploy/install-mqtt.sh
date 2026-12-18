#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run as root." >&2
  exit 1
fi

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
config_root="/etc/xiaobei"
env_file="$config_root/xiaobei.env"
registry="$config_root/devices.json"

install -d -m 0750 -o root -g xiaobei "$config_root"

if ! command -v mosquitto >/dev/null 2>&1 ||
   ! command -v mosquitto_passwd >/dev/null 2>&1; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y mosquitto mosquitto-clients
fi
install -d -m 0750 -o root -g mosquitto /etc/mosquitto/certs

set -a
# shellcheck disable=SC1090
source "$env_file"
set +a

home_id="${XIAOBEI_HOME_ID:-home-01}"
public_host="${XIAOBEI_PUBLIC_HOST:-115-29-185-41.sslip.io}"

if [[ ! -f "$registry" ]]; then
  legacy_device_id="${XIAOBEI_DEVICE_ID:-xiaobei-01}"
  legacy_hash="${XIAOBEI_DEVICE_TOKEN_HASH:-}"
  if [[ ! "$legacy_hash" =~ ^[0-9a-fA-F]{64}$ ]]; then
    legacy_token="$(openssl rand -hex 32)"
    legacy_hash="$(printf '%s' "$legacy_token" | sha256sum | awk '{print $1}')"
    install -m 0600 -o root -g root /dev/null "/root/xiaobei-device-${legacy_device_id}.token"
    printf '%s\n' "$legacy_token" > "/root/xiaobei-device-${legacy_device_id}.token"
  fi
  python3 - "$registry" "$home_id" "$legacy_device_id" "$legacy_hash" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
home_id, device_id, token_hash = sys.argv[2:]
path.write_text(
    json.dumps(
        {
            "schema": 1,
            "home_id": home_id,
            "devices": [
                {
                    "device_id": device_id,
                    "room": "默认房间",
                    "voice_token_hash": token_hash,
                    "enabled": True,
                }
            ],
        },
        ensure_ascii=False,
        indent=2,
    )
    + "\n",
    encoding="utf-8",
)
PY
  chown root:xiaobei "$registry"
  chmod 0640 "$registry"
fi

if [[ ! -f /etc/mosquitto/passwd ]]; then
  gateway_password="$(openssl rand -hex 32)"
  mosquitto_passwd -c -b /etc/mosquitto/passwd gateway "$gateway_password"
  install -m 0600 -o root -g root /dev/null /root/xiaobei-mqtt-gateway-password.txt
  printf '%s\n' "$gateway_password" > /root/xiaobei-mqtt-gateway-password.txt
else
  gateway_password="$(grep '^XIAOBEI_MQTT_GATEWAY_PASSWORD=' "$env_file" | cut -d= -f2- || true)"
  if [[ -z "$gateway_password" || "$gateway_password" == replace_with_* ]]; then
    gateway_password="$(openssl rand -hex 32)"
    mosquitto_passwd -b /etc/mosquitto/passwd gateway "$gateway_password"
    install -m 0600 -o root -g root /dev/null /root/xiaobei-mqtt-gateway-password.txt
    printf '%s\n' "$gateway_password" > /root/xiaobei-mqtt-gateway-password.txt
  fi
fi
mosquitto_passwd -b /etc/mosquitto/passwd gateway "$gateway_password"

if grep -q '^XIAOBEI_MQTT_GATEWAY_PASSWORD=' "$env_file"; then
  sed -i "s#^XIAOBEI_MQTT_GATEWAY_PASSWORD=.*#XIAOBEI_MQTT_GATEWAY_PASSWORD=$gateway_password#" "$env_file"
else
  printf 'XIAOBEI_MQTT_GATEWAY_PASSWORD=%s\n' "$gateway_password" >> "$env_file"
fi

if [[ -f /root/xiaobei-mqtt-dashboard-password.txt ]]; then
  dashboard_password="$(cat /root/xiaobei-mqtt-dashboard-password.txt)"
else
  dashboard_password="$(openssl rand -hex 32)"
  install -m 0600 -o root -g root /dev/null /root/xiaobei-mqtt-dashboard-password.txt
  printf '%s\n' "$dashboard_password" > /root/xiaobei-mqtt-dashboard-password.txt
fi
mosquitto_passwd -b /etc/mosquitto/passwd dashboard "$dashboard_password"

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

while IFS=$'\t' read -r device_id room; do
  credential_file="/root/xiaobei-device-${device_id}.txt"
  if [[ -f "$credential_file" ]]; then
    device_password="$(grep '^mqtt_password=' "$credential_file" | cut -d= -f2- || true)"
  else
    device_password="$(openssl rand -hex 32)"
    voice_token_value="(preserve-existing-device-token)"
    if [[ -f "/root/xiaobei-device-${device_id}.token" ]]; then
      voice_token_value="$(cat "/root/xiaobei-device-${device_id}.token")"
    elif [[ "$device_id" == "${XIAOBEI_DEVICE_ID:-xiaobei-01}" &&
            -f /root/xiaobei-device-token.txt ]]; then
      voice_token_value="$(cat /root/xiaobei-device-token.txt)"
    fi
    install -m 0600 -o root -g root /dev/null "$credential_file"
    cat >"$credential_file" <<EOF
device_id=$device_id
room=$room
home_id=$home_id
voice_token=$voice_token_value
mqtt_uri=mqtts://$public_host:8883
mqtt_username=$device_id
mqtt_password=$device_password
EOF
  fi
  if [[ -z "$device_password" ]]; then
    echo "Missing MQTT password for $device_id" >&2
    exit 4
  fi
  mosquitto_passwd -b /etc/mosquitto/passwd "$device_id" "$device_password"
done < <(python3 - "$registry" <<'PY'
import json
import sys
from pathlib import Path

for device in json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["devices"]:
    print(f"{device['device_id']}\t{device['room']}")
PY
)

cat >/usr/local/sbin/xiaobei-mqtt-cert-sync <<EOF
#!/usr/bin/env bash
set -euo pipefail
cert_dir="/var/lib/caddy/.local/share/caddy/certificates/acme-v02.api.letsencrypt.org-directory/$public_host"
cert_file="\$cert_dir/$public_host.crt"
key_file="\$cert_dir/$public_host.key"
if [[ ! -s "\$cert_file" || ! -s "\$key_file" ]]; then
  echo "Caddy certificate is not available in \$cert_dir" >&2
  exit 1
fi
changed=false
if ! cmp -s "\$cert_file" /etc/mosquitto/certs/fullchain.pem; then
  install -m 0644 -o mosquitto -g mosquitto "\$cert_file" /etc/mosquitto/certs/fullchain.pem
  changed=true
fi
if ! cmp -s "\$key_file" /etc/mosquitto/certs/privkey.pem; then
  install -m 0600 -o mosquitto -g mosquitto "\$key_file" /etc/mosquitto/certs/privkey.pem
  changed=true
fi
if [[ "\$changed" == true ]]; then
  systemctl reload mosquitto || systemctl restart mosquitto
fi
EOF
chmod 0755 /usr/local/sbin/xiaobei-mqtt-cert-sync

cat >/etc/systemd/system/xiaobei-mqtt-cert-sync.service <<'EOF'
[Unit]
Description=Sync Caddy TLS certificate to Mosquitto
After=caddy.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/xiaobei-mqtt-cert-sync
EOF

cat >/etc/systemd/system/xiaobei-mqtt-cert-sync.timer <<'EOF'
[Unit]
Description=Daily Xiaobei Mosquitto certificate sync

[Timer]
OnCalendar=hourly
Persistent=true

[Install]
WantedBy=timers.target
EOF

/usr/local/sbin/xiaobei-mqtt-cert-sync
systemctl daemon-reload
systemctl enable --now xiaobei-mqtt-cert-sync.timer

install -m 0644 "$repo_root/deploy/mosquitto.conf" /etc/mosquitto/conf.d/xiaobei.conf
if [[ -f /etc/mosquitto/mosquitto.conf ]] &&
   ! grep -Eq '^[[:space:]]*include_dir[[:space:]]+/etc/mosquitto/conf\.d[[:space:]]*$' \
     /etc/mosquitto/mosquitto.conf; then
  printf '\ninclude_dir /etc/mosquitto/conf.d\n' >> /etc/mosquitto/mosquitto.conf
fi

chown mosquitto:mosquitto /etc/mosquitto/passwd /etc/mosquitto/acl
chmod 0640 /etc/mosquitto/passwd /etc/mosquitto/acl
systemctl enable mosquitto
systemctl restart mosquitto
echo "MQTT dashboard password: /root/xiaobei-mqtt-dashboard-password.txt"
