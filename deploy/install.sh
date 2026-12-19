#!/usr/bin/env bash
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
install -d -m 0755 /var/www/certbot
install -d -o "$service_user" -g "$service_user" "$install_root/server"

rsync -a --delete \
  --exclude '.git' \
  --exclude '.venv' \
  --exclude '__pycache__' \
  --exclude '.pytest_cache' \
  "$repo_root/server/" "$install_root/server/"
chown -R "$service_user:$service_user" "$install_root/server"
chmod -R u=rwX,g=rX,o= "$install_root/server"

if [[ ! -f "$config_root/xiaobei.env" ]]; then
  install -m 0640 -o root -g "$service_user" \
    "$repo_root/deploy/xiaobei.env.example" "$config_root/xiaobei.env"
fi

if grep -q '^DEEPSEEK_API_KEY=replace_with_dedicated_deepseek_key$' \
  "$config_root/xiaobei.env"; then
  echo "Set DEEPSEEK_API_KEY in $config_root/xiaobei.env before starting." >&2
  exit 2
fi

if [[ ! -f "$config_root/home.json" ]]; then
  install -m 0640 -o root -g "$service_user" \
    "$repo_root/deploy/home.example.json" "$config_root/home.json"
fi

if [[ ! -d "$repo_root/web/dist" ]]; then
  echo "Build the web dashboard first: cd web && npm ci && npm run build" >&2
  exit 4
fi
install -d -m 0755 -o "$service_user" -g "$service_user" "$install_root/web"
rsync -a --delete "$repo_root/web/dist/" "$install_root/web/"
chown -R "$service_user:$service_user" "$install_root/web"
chmod -R u=rwX,g=rX,o=rX "$install_root/web"

if ! command -v caddy >/dev/null 2>&1; then
  echo "Install Caddy first: https://caddyserver.com/docs/install" >&2
  exit 3
fi
if ! command -v uv >/dev/null 2>&1; then
  echo "Install uv first: https://docs.astral.sh/uv/" >&2
  exit 3
fi

if [[ ! -f /usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc ]]; then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y fonts-noto-cjk
fi
if [[ ! -f /usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc ]]; then
  echo "Install fonts-noto-cjk before starting Xiaobei." >&2
  exit 5
fi

install -m 0644 "$repo_root/deploy/Caddyfile" /etc/caddy/Caddyfile
systemctl enable --now caddy
systemctl reload caddy

bash "$repo_root/deploy/install-mqtt.sh"

cd "$install_root/server"
runuser -u "$service_user" -- env \
  UV_PYTHON_INSTALL_DIR="$install_root/runtime" \
  UV_CACHE_DIR="$install_root/.cache/uv" \
  uv python install 3.12
runuser -u "$service_user" -- env \
  UV_PYTHON_INSTALL_DIR="$install_root/runtime" \
  UV_CACHE_DIR="$install_root/.cache/uv" \
  uv sync --frozen --no-dev --python 3.12

install -m 0644 "$repo_root/deploy/xiaobei.service" /etc/systemd/system/xiaobei.service
systemctl daemon-reload
systemctl enable xiaobei.service
systemctl restart xiaobei.service

echo "Xiaobei smart-home gateway installed on 127.0.0.1:8100."
echo "Add terminals with: $repo_root/deploy/add-device.sh <device-id> <room>"
