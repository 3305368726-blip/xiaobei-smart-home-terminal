#!/usr/bin/env bash
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run as root." >&2
  exit 1
fi

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
music_root="/opt/xiaobei/music"
work_root="$(mktemp -d /tmp/xiaoyu-music.XXXXXX)"
trap 'rm -rf "$work_root"' EXIT

install -d -m 0750 -o xiaobei -g xiaobei "$music_root"
python3 "$repo_root/tools/generate_demo_music.py" \
  --output-dir "$work_root" \
  --duration 42 \
  --extension flac

for wav in "$work_root"/*.wav; do
  base="$(basename "$wav" .wav)"
  title="$(python3 - "$work_root/music_manifest.json" "$base" <<'PY'
import json
import sys

tracks = json.load(open(sys.argv[1], encoding="utf-8"))
track = next(item for item in tracks if item["track_id"] == sys.argv[2])
print(track["title"])
PY
)"
  album="$work_root/$base.flac"
  ffmpeg -hide_banner -loglevel error -y \
    -i "$wav" \
    -metadata "title=$title" \
    -metadata "artist=Xiaoyu Studio" \
    -metadata "album=Xiaoyu Original Demos" \
    -metadata "comment=Original procedural music for Xiaoyu; no third-party samples" \
    "$album"
  install -m 0640 -o xiaobei -g xiaobei "$album" "$music_root/$base.flac"
done

install -m 0640 -o xiaobei -g xiaobei \
  "$work_root/music_manifest.json" \
  "$music_root/music_manifest.json"

if systemctl is-active --quiet navidrome.service; then
  systemctl restart navidrome.service
fi

echo "Installed 3 original demo tracks to $music_root"
