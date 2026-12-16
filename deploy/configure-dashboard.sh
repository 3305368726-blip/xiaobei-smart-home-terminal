#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run as root." >&2
  exit 1
fi

env_file="/etc/xiaobei/xiaobei.env"
server_root="/opt/xiaobei/server"
python_bin="$server_root/.venv/bin/python"
password_file="/root/xiaobei-dashboard-password.txt"
generate=false

if [[ "${1:-}" == "--generate" ]]; then
  generate=true
elif [[ $# -gt 0 ]]; then
  echo "usage: configure-dashboard.sh [--generate]" >&2
  exit 2
fi

if [[ ! -f "$env_file" ]]; then
  echo "Xiaobei configuration is not installed: $env_file" >&2
  exit 3
fi
if [[ ! -x "$python_bin" ]]; then
  echo "Xiaobei Python environment is not installed: $python_bin" >&2
  exit 3
fi

existing_hash="$(grep '^XIAOBEI_DASHBOARD_PASSWORD_HASH=' "$env_file" | cut -d= -f2- || true)"
if [[ -n "$existing_hash" && "$existing_hash" != replace_with_* ]]; then
  echo "Dashboard password is already configured."
  exit 0
fi

if [[ "$generate" == true ]]; then
  password="$(openssl rand -hex 16)"
  umask 077
  printf '%s\n' "$password" > "$password_file"
  chmod 0600 "$password_file"
  echo "Dashboard password stored at $password_file"
else
  read -rsp "New dashboard admin password: " password
  echo
  read -rsp "Confirm dashboard admin password: " confirmation
  echo
  if [[ "$password" != "$confirmation" ]]; then
    echo "Passwords do not match." >&2
    exit 2
  fi
  if [[ ${#password} -lt 8 ]]; then
    echo "Password must contain at least 8 characters." >&2
    exit 2
  fi
fi

password_hash="$(
  cd "$server_root"
  printf '%s' "$password" | "$python_bin" -m app.dashboard_auth hash
)"
unset password confirmation 2>/dev/null || true

python3 - "$env_file" "$password_hash" <<'PY'
import secrets
import sys
from pathlib import Path

env_path = Path(sys.argv[1])
password_hash = sys.argv[2]
lines = env_path.read_text(encoding="utf-8").splitlines()
updated_hash = False
updated_secret = False
result = []
for line in lines:
    if line.startswith("XIAOBEI_DASHBOARD_PASSWORD_HASH="):
        result.append(f"XIAOBEI_DASHBOARD_PASSWORD_HASH='{password_hash}'")
        updated_hash = True
    elif line.startswith("XIAOBEI_SESSION_SECRET="):
        if not line.split("=", 1)[1] or line.endswith("replace_with_session_secret"):
            result.append(f"XIAOBEI_SESSION_SECRET='{secrets.token_hex(32)}'")
            updated_secret = True
        else:
            result.append(line)
            updated_secret = True
    else:
        result.append(line)
if not updated_hash:
    result.append(f"XIAOBEI_DASHBOARD_PASSWORD_HASH='{password_hash}'")
if not updated_secret:
    result.append(f"XIAOBEI_SESSION_SECRET='{secrets.token_hex(32)}'")
env_path.write_text("\n".join(result) + "\n", encoding="utf-8")
PY

chown root:xiaobei "$env_file"
chmod 0640 "$env_file"

if systemctl is-active --quiet xiaobei.service; then
  systemctl restart xiaobei.service
fi
