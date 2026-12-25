#!/usr/bin/env bash
# [NOTE] Standalone lifecycle manager for ABR (--install, --upgrade, --backup, --uninstall).
set -euo pipefail
# [NOTE] Keep ~/abr-install.sh synced with latest main during --upgrade
if [[ "${1:-}" == "--upgrade" && -z "${ABR_SELF_SYNCED:-}" ]]; then
  RAW_URL="https://raw.githubusercontent.com/deadlinkuser/abr/main/abr-install.sh"
  if curl -fsSL "$RAW_URL" -o "$HOME/abr-install.sh.tmp" 2>/dev/null && grep -q "set -euo pipefail" "$HOME/abr-install.sh.tmp"; then
    mv "$HOME/abr-install.sh.tmp" "$HOME/abr-install.sh" && chmod +x "$HOME/abr-install.sh"
    export ABR_SELF_SYNCED=1
    exec "$HOME/abr-install.sh" "$@"
  fi
  rm -f "$HOME/abr-install.sh.tmp"
fi

ACTION="${1:---install}"
IMAGE_REF="${ABR_IMAGE:-ghcr.io/deadlinkuser/abr:latest}"
DATA_DIR="${ABR_DATA_DIR:-$HOME/containers/abr}"
BACKUP_DIR="${ABR_BACKUP_DIR:-$HOME/backups/abr}"
QUADLET_FILE="$HOME/.config/containers/systemd/abr.container"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-.}")" && pwd)"

if [[ ! -f "${BASH_SOURCE[0]:-}" && ! -f "$HOME/abr-install.sh" ]]; then
    RAW_HOST="raw.githubusercontent.com"
    curl -fsSL "https://${RAW_HOST}/deadlinkuser/abr/main/abr-install.sh" -o "$HOME/abr-install.sh" && chmod +x "$HOME/abr-install.sh" || true
fi

detect_runtime() {
    if command -v podman >/dev/null 2>&1; then echo "podman"
    elif command -v docker >/dev/null 2>&1; then echo "docker"
    else echo "[ERROR] Neither Podman nor Docker was found."; exit 1; fi
}

fetch_or_build_image() {
    local runtime="$1"
    echo "[ABR] Pulling latest pre-built image ($IMAGE_REF)..."
    if "$runtime" pull "$IMAGE_REF"; then
        "$runtime" tag "$IMAGE_REF" localhost/abr:latest 2>/dev/null || true
        return 0
    fi
    if [[ -f "$SCRIPT_DIR/Containerfile" ]]; then
        echo "[WARN] Could not pull $IMAGE_REF; building locally from $SCRIPT_DIR/Containerfile..."
        local git_sha="unknown"
        [[ -d "$SCRIPT_DIR/.git" ]] && git_sha="$(git -C "$SCRIPT_DIR" rev-parse --short HEAD 2>/dev/null || echo 'unknown')"
        "$runtime" build --pull=newer --build-arg GIT_SHA="$git_sha" -t "$IMAGE_REF" -f "$SCRIPT_DIR/Containerfile" "$SCRIPT_DIR"
        "$runtime" tag "$IMAGE_REF" localhost/abr:latest 2>/dev/null || true
        return 0
    fi
    echo "[ERROR] Failed to pull $IMAGE_REF and no local Containerfile was found."; exit 1
}

backup_config() {
    [[ ! -d "$DATA_DIR/data" ]] && return 0
    mkdir -p "$BACKUP_DIR"
    local archive="$BACKUP_DIR/abr-data-$(date +%Y-%m-%d_%H%M%S).tar.gz"
    tar -czf "$archive" -C "$DATA_DIR" data
    echo "[ABR] Saved backup to: $archive"
}

case "$ACTION" in
    --backup) backup_config; exit 0 ;;
    --uninstall)
        RUNTIME="$(detect_runtime)"
        read -r -p "Create a final backup in $BACKUP_DIR before removing? (Y/n): " DO_BAK
        [[ "${DO_BAK,,}" != "n" && "${DO_BAK,,}" != "no" ]] && backup_config
        systemctl --user disable --now abr-upgrade.path 2>/dev/null || true
        rm -f "$HOME/.config/systemd/user/abr-upgrade.path" "$HOME/.config/systemd/user/abr-upgrade.service"
        rm -f "$DATA_DIR/data/.systemd_upgrade_ready" "$DATA_DIR/data/.upgrade_requested"
        if [[ -f "$QUADLET_FILE" ]]; then
            systemctl --user stop abr.service 2>/dev/null || true
            systemctl --user disable abr.service 2>/dev/null || true
            rm -f "$QUADLET_FILE"
        fi
        systemctl --user daemon-reload 2>/dev/null || true
        "$RUNTIME" stop abr >/dev/null 2>&1 || true; "$RUNTIME" rm abr >/dev/null 2>&1 || true
        "$RUNTIME" rmi "$IMAGE_REF" localhost/abr:latest >/dev/null 2>&1 || true
        echo "[ABR] Container removed. Your data at $DATA_DIR was left untouched."; exit 0 ;;
    --upgrade)
        RUNTIME="$(detect_runtime)"; backup_config; fetch_or_build_image "$RUNTIME"
        if [[ -f "$QUADLET_FILE" ]]; then
            sed -i "s|^Image=.*|Image=$IMAGE_REF|" "$QUADLET_FILE"
            mkdir -p "$HOME/.config/systemd/user"
            cp -f "$SCRIPT_DIR/abr-install.sh" "$HOME/abr-install.sh" 2>/dev/null || true
            chmod +x "$HOME/abr-install.sh" 2>/dev/null || true
            touch "$DATA_DIR/data/.systemd_upgrade_ready"
            printf "[Unit]\nDescription=Watch for ABR Web UI upgrade requests\n\n[Path]\nPathExists=%s/data/.upgrade_requested\n\n[Install]\nWantedBy=default.target\n" "$DATA_DIR" > "$HOME/.config/systemd/user/abr-upgrade.path"
            printf "[Unit]\nDescription=Run ABR host upgrade\n\n[Service]\nType=oneshot\nExecStart=/usr/bin/env bash -c 'rm -f \"%s/data/.upgrade_requested\" && \"%s/abr-install.sh\" --upgrade'\n" "$DATA_DIR" "$HOME" > "$HOME/.config/systemd/user/abr-upgrade.service"
            systemctl --user daemon-reload; systemctl --user enable --now abr-upgrade.path; systemctl --user stop abr.service 2>/dev/null || true; "$RUNTIME" stop abr >/dev/null 2>&1 || true; "$RUNTIME" rm -f abr >/dev/null 2>&1 || true; systemctl --user start abr.service
            echo "[ABR] Upgraded and restarted abr.service."
        fi; exit 0 ;;
esac

if [[ -f "$QUADLET_FILE" || -d "$DATA_DIR/data" ]]; then
    echo "[ABR] Existing installation detected at $DATA_DIR."
    read -r -p "Switch to --upgrade to back up data and preserve your settings? (Y/n): " USE_UPG
    if [[ "${USE_UPG,,}" != "n" && "${USE_UPG,,}" != "no" ]]; then
        exec "${BASH_SOURCE[0]:-$HOME/abr-install.sh}" --upgrade
    fi
    backup_config
fi

RUNTIME="$(detect_runtime)"
read -r -p "Host data path [$DATA_DIR]: " INPUT_DATA_DIR
DATA_DIR="${INPUT_DATA_DIR:-$DATA_DIR}"; DATA_DIR="${DATA_DIR/#\~/$HOME}"
mkdir -p "$DATA_DIR/data"
WEB_PORT="8490"
read -r -p "Web GUI port [$WEB_PORT]: " INPUT_PORT; WEB_PORT="${INPUT_PORT:-8490}"
read -r -p "Allow LAN access? (y/N): " ALLOW_LAN
BIND_IP="127.0.0.1"; WEB_USER="abr"; WEB_PASS=""
if [[ "${ALLOW_LAN,,}" == "y" || "${ALLOW_LAN,,}" == "yes" ]]; then
    BIND_IP="0.0.0.0"
    read -r -p "Web GUI username [abr]: " INPUT_USER; WEB_USER="${INPUT_USER:-abr}"
    read -r -s -p "Web GUI password (blank for none): " WEB_PASS; echo ""
fi
fetch_or_build_image "$RUNTIME"
"$RUNTIME" stop abr >/dev/null 2>&1 || true; "$RUNTIME" rm abr >/dev/null 2>&1 || true
EXTRA_VOLS=""
[[ -d "/mnt" ]] && EXTRA_VOLS="$EXTRA_VOLS"$'\n'"Volume=/mnt:/mnt:Z"
[[ -d "/media" ]] && EXTRA_VOLS="$EXTRA_VOLS"$'\n'"Volume=/media:/media:Z"
if [[ "$RUNTIME" == "podman" && "$(uname -s)" == "Linux" ]]; then
    mkdir -p "$(dirname "$QUADLET_FILE")" "$HOME/.config/systemd/user"
    cp -f "$SCRIPT_DIR/abr-install.sh" "$HOME/abr-install.sh" 2>/dev/null || true
    chmod +x "$HOME/abr-install.sh" 2>/dev/null || true
    touch "$DATA_DIR/data/.systemd_upgrade_ready"
    cat > "$QUADLET_FILE" <<QEOF
[Unit]
Description=ABR — Automatic Batch Renamer
After=network-online.target

[Container]
Image=$IMAGE_REF
ContainerName=abr
DNS=1.1.1.1
DNS=9.9.9.9
PublishPort=$BIND_IP:$WEB_PORT:8490
Environment=ABR_DEFAULT_DIR=$HOME
Volume=$DATA_DIR/data:/data:Z
Volume=$HOME:$HOME:Z$EXTRA_VOLS
$( [[ -n "$WEB_PASS" ]] && printf "Environment=ABR_WEB_USER=%s\nEnvironment=ABR_WEB_PASSWORD=%s\n" "$WEB_USER" "$WEB_PASS" )

[Service]
Restart=on-failure

[Install]
WantedBy=default.target
QEOF
    printf "[Unit]\nDescription=Watch for ABR Web UI upgrade requests\n\n[Path]\nPathExists=%s/data/.upgrade_requested\n\n[Install]\nWantedBy=default.target\n" "$DATA_DIR" > "$HOME/.config/systemd/user/abr-upgrade.path"
    printf "[Unit]\nDescription=Run ABR host upgrade\n\n[Service]\nType=oneshot\nExecStart=/usr/bin/env bash -c 'rm -f \"%s/data/.upgrade_requested\" && \"%s/abr-install.sh\" --upgrade'\n" "$DATA_DIR" "$HOME" > "$HOME/.config/systemd/user/abr-upgrade.service"
    systemctl --user daemon-reload; systemctl --user enable --now abr-upgrade.path; systemctl --user restart abr.service
    loginctl enable-linger "$USER" 2>/dev/null || true
else
    RUN_ARGS=(-d --name abr --restart unless-stopped -p "$BIND_IP:$WEB_PORT:8490" -e "ABR_DEFAULT_DIR=$HOME" -v "$DATA_DIR/data:/data" -v "$HOME:$HOME")
    [[ -n "$WEB_PASS" ]] && RUN_ARGS+=(-e "ABR_WEB_USER=$WEB_USER" -e "ABR_WEB_PASSWORD=$WEB_PASS")
    "$RUNTIME" run "${RUN_ARGS[@]}" "$IMAGE_REF" >/dev/null
fi
LAN_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo ""
echo "=========================================="
echo "  ABR is ready!                           "
echo "  This computer: http://127.0.0.1:$WEB_PORT"
if [[ "$BIND_IP" == "0.0.0.0" && -n "$LAN_IP" ]]; then
    echo "  LAN devices:   http://$LAN_IP:$WEB_PORT"
else
    echo "  LAN access:    Disabled (localhost only — re-run installer and answer 'y' to enable)"
fi
echo "  (Use http://, not https://)             "
echo "=========================================="
