#!/usr/bin/env bash
# Archived campus-assistant installer.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run as root." >&2
  exit 1
fi

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
install_root="/opt/xiaobei"
config_root="/etc/xiaobei"
service_user="xiaobei"

if ! id "$service_user" >/dev/null 2>&1; then
  useradd --system --home "$install_root" --shell /usr/sbin/nologin "$service_user"
fi

install -d -o "$service_user" -g "$service_user" "$install_root"
install -d -o "$service_user" -g "$service_user" "$install_root/runtime"
install -d -o "$service_user" -g "$service_user" "$install_root/.cache"
install -d -o "$service_user" -g "$service_user" "$install_root/.cache/uv"
install -d -m 0750 -o root -g "$service_user" "$config_root"

rsync -a --delete \
  --exclude '.git' \
  --exclude '.venv' \
  --exclude '__pycache__' \
  --exclude '.pytest_cache' \
  "$repo_root/server/" "$install_root/server/"
chown -R "$service_user:$service_user" "$install_root/server"

if [[ ! -f "$config_root/xiaobei.env" ]]; then
  install -m 0640 -o root -g "$service_user" \
    "$repo_root/deploy/xiaobei.env.example" "$config_root/xiaobei.env"
  device_token="$(openssl rand -hex 32)"
  token_hash="$(printf '%s' "$device_token" | sha256sum | awk '{print $1}')"
  sed -i "s/^XIAOBEI_DEVICE_TOKEN_HASH=.*/XIAOBEI_DEVICE_TOKEN_HASH=$token_hash/" \
    "$config_root/xiaobei.env"
  install -m 0600 -o root -g root /dev/null /root/xiaobei-device-token.txt
  printf '%s\n' "$device_token" > /root/xiaobei-device-token.txt
  echo "Device token stored at /root/xiaobei-device-token.txt"
  admin_password="$(openssl rand -hex 32)"
  admin_hash="$(printf '%s' "$admin_password" | sha256sum | awk '{print $1}')"
  sed -i "s/^XIAOBEI_ADMIN_TOKEN_HASH=.*/XIAOBEI_ADMIN_TOKEN_HASH=$admin_hash/" \
    "$config_root/xiaobei.env"
  install -m 0600 -o root -g root /dev/null /root/xiaobei-admin-password.txt
  printf '%s\n' "$admin_password" > /root/xiaobei-admin-password.txt
  echo "Administrator password stored at /root/xiaobei-admin-password.txt"
fi

if ! grep -Eq '^XIAOBEI_ADMIN_TOKEN_HASH=[0-9a-fA-F]{64}$' "$config_root/xiaobei.env"; then
  admin_password="$(openssl rand -hex 32)"
  admin_hash="$(printf '%s' "$admin_password" | sha256sum | awk '{print $1}')"
  if grep -q '^XIAOBEI_ADMIN_TOKEN_HASH=' "$config_root/xiaobei.env"; then
    sed -i "s/^XIAOBEI_ADMIN_TOKEN_HASH=.*/XIAOBEI_ADMIN_TOKEN_HASH=$admin_hash/" \
      "$config_root/xiaobei.env"
  else
    printf 'XIAOBEI_ADMIN_TOKEN_HASH=%s\n' "$admin_hash" >> "$config_root/xiaobei.env"
  fi
  install -m 0600 -o root -g root /dev/null /root/xiaobei-admin-password.txt
  printf '%s\n' "$admin_password" > /root/xiaobei-admin-password.txt
  echo "Administrator password stored at /root/xiaobei-admin-password.txt"
fi

if ! grep -q '^XIAOBEI_ADMIN_COOKIE_SECURE=' "$config_root/xiaobei.env"; then
  printf 'XIAOBEI_ADMIN_COOKIE_SECURE=1\n' >> "$config_root/xiaobei.env"
fi

if grep -q '^DEEPSEEK_API_KEY=replace_with_dedicated_deepseek_key$' \
  "$config_root/xiaobei.env"; then
  echo "Set DEEPSEEK_API_KEY in $config_root/xiaobei.env before starting." >&2
  exit 2
fi

cd "$install_root/server"
if ! command -v uv >/dev/null 2>&1; then
  echo "Install uv first: https://docs.astral.sh/uv/" >&2
  exit 3
fi
runuser -u "$service_user" -- env \
  UV_PYTHON_INSTALL_DIR="$install_root/runtime" \
  UV_CACHE_DIR="$install_root/.cache/uv" \
  uv python install 3.12
runuser -u "$service_user" -- env \
  UV_PYTHON_INSTALL_DIR="$install_root/runtime" \
  UV_CACHE_DIR="$install_root/.cache/uv" \
  uv sync --frozen --no-dev --python 3.12

install -m 0644 "$repo_root/deploy/xiaobei.service" /etc/systemd/system/xiaobei.service
install -m 0644 "$repo_root/deploy/Caddyfile" /etc/caddy/Caddyfile
systemctl daemon-reload
systemctl enable --now xiaobei.service
systemctl reload caddy

echo "Xiaobei gateway installed on 127.0.0.1:8100."
echo "Copy only /root/xiaobei-device-token.txt to the device provisioning console."

