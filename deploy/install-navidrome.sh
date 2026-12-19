#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run as root." >&2
  exit 1
fi

navidrome_version="${NAVIDROME_VERSION:-0.65.0}"
install_root="/opt/navidrome"
data_root="/var/lib/navidrome"
music_root="/opt/xiaobei/music"
config_root="/etc/navidrome"
password_file="/root/xiaobei-navidrome-password.txt"
archive="/tmp/navidrome_${navidrome_version}_linux_amd64.tar.gz"
archive_sha256="27a0509daa301c42a8e2b72acbec5152ac549b53f34f882eb48354c68ee7a3e8"

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y ffmpeg ca-certificates curl

if ! id xiaobei >/dev/null 2>&1; then
  echo "Xiaobei service user is missing; deploy the Xiaobei server first." >&2
  exit 1
fi
if ! id navidrome >/dev/null 2>&1; then
  useradd --system --home "$data_root" --shell /usr/sbin/nologin navidrome
fi

install -d -m 0750 -o xiaobei -g xiaobei "$music_root"
install -d -m 0750 -o navidrome -g navidrome "$data_root"
install -d -m 0750 -o navidrome -g navidrome "$data_root/cache"
install -d -m 0750 -o root -g navidrome "$config_root"

mkdir -p "$install_root"
if [[ ! -x "$install_root/navidrome" ]]; then
  if [[ ! -f "$archive" ]] || ! echo "$archive_sha256  $archive" | sha256sum -c - >/dev/null 2>&1; then
    curl -fL "https://github.com/navidrome/navidrome/releases/download/v${navidrome_version}/navidrome_${navidrome_version}_linux_amd64.tar.gz" \
      -o "$archive"
  fi
  echo "$archive_sha256  $archive" | sha256sum -c -
  tar -xzf "$archive" -C "$install_root"
  if [[ ! -x "$install_root/navidrome" ]]; then
    binary_path="$(find "$install_root" -maxdepth 2 -type f -name navidrome | head -n 1)"
    if [[ -z "$binary_path" ]]; then
      echo "Navidrome binary was not found in the release archive." >&2
      exit 2
    fi
    install -m 0755 "$binary_path" "$install_root/navidrome"
  fi
  chmod 0755 "$install_root/navidrome"
fi

if [[ ! -f "$password_file" ]]; then
  install -m 0600 -o root -g root /dev/null "$password_file"
  openssl rand -hex 12 > "$password_file"
fi
admin_password="$(cat "$password_file")"

cat > "$config_root/navidrome.env" <<EOF
ND_ADDRESS=127.0.0.1
ND_PORT=4533
ND_BASEURL=/music
ND_MUSICFOLDER=$music_root
ND_DATAFOLDER=$data_root
ND_CACHEFOLDER=$data_root/cache
ND_LOGLEVEL=info
ND_SCANSCHEDULE=@every 30m
ND_DEVAUTOCREATEADMINPASSWORD=$admin_password
EOF
chown root:navidrome "$config_root/navidrome.env"
chmod 0640 "$config_root/navidrome.env"

cat > /etc/systemd/system/navidrome.service <<'EOF'
[Unit]
Description=Navidrome private music server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=navidrome
Group=navidrome
SupplementaryGroups=xiaobei
WorkingDirectory=/opt/navidrome
EnvironmentFile=/etc/navidrome/navidrome.env
ExecStart=/opt/navidrome/navidrome
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
LockPersonality=true
ReadWritePaths=/var/lib/navidrome

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable navidrome.service
systemctl restart navidrome.service

for _ in $(seq 1 20); do
  if curl -fsS http://127.0.0.1:4533/music/ >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

if ! systemctl is-active --quiet navidrome.service; then
  echo "Navidrome failed to start." >&2
  exit 3
fi

echo "Navidrome ${navidrome_version} is running on 127.0.0.1:4533/music"
echo "Navidrome admin password: $password_file"
