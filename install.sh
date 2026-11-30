#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$HOME/containers/abr"
QUADLET_DIR="$HOME/.config/containers/systemd"
mkdir -p "$APP_DIR/data" "$QUADLET_DIR"
podman build -t localhost/abr:latest .

EXTRA_VOLS=""
[ -d "/mnt" ] && EXTRA_VOLS="$EXTRA_VOLS"$'\n'"Volume=/mnt:/mnt:Z"
[ -d "/media" ] && EXTRA_VOLS="$EXTRA_VOLS"$'\n'"Volume=/media:/media:Z"

cat << EOF > "$QUADLET_DIR/abr.container"
[Unit]
Description=ABR — Automatic Batch Renamer
After=network-online.target

[Container]
Image=localhost/abr:latest
ContainerName=abr
PublishPort=8490:8490
Environment=ABR_DEFAULT_DIR=$HOME
Volume=$APP_DIR/data:/data:Z
Volume=$HOME:$HOME:Z$EXTRA_VOLS

[Service]
Restart=always

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user restart abr.service
echo "ABR running on http://127.0.0.1:8490 (full tree rooted at $HOME)"
