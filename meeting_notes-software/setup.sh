#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ $EUID -eq 0 ]]; then
    echo "Run as the intended service user, without sudo; individual steps use sudo." >&2
    exit 1
fi
if [[ ! -r /proc/device-tree/model ]] || ! grep -aq 'Raspberry Pi Compute Module 4' /proc/device-tree/model; then
    echo "This installer targets Raspberry Pi OS on the CM4 meeting_notes carrier." >&2
    exit 1
fi
SERVICE_USER="$(id -un)"
sudo apt update
sudo apt install -y python3-dev python3-venv build-essential swig liblgpio-dev \
    alsa-utils ffmpeg i2c-tools curl ca-certificates
if ! command -v uv >/dev/null; then
    TEMP_INSTALL="$(mktemp -d)"
    trap 'rm -rf -- "$TEMP_INSTALL"' EXIT
    curl -LsSf https://astral.sh/uv/install.sh -o "$TEMP_INSTALL/install-uv.sh"
    sh "$TEMP_INSTALL/install-uv.sh"
    export PATH="$HOME/.local/bin:$PATH"
fi
uv sync --project "$PROJECT_DIR" --frozen --python /usr/bin/python3
sudo usermod -aG audio,gpio,i2c "$SERVICE_USER"
if [[ -f /boot/firmware/config.txt ]]; then
    BOOT_CONFIG=/boot/firmware/config.txt
elif [[ -f /boot/config.txt ]]; then
    BOOT_CONFIG=/boot/config.txt
else
    echo "Raspberry Pi boot config.txt was not found." >&2
    exit 1
fi
sudo "$PROJECT_DIR/.venv/bin/python" "$PROJECT_DIR/configure_cm4.py" \
    --boot-config "$BOOT_CONFIG" --service-file /etc/systemd/system/meeting_note.service \
    --project-dir "$PROJECT_DIR" --user "$SERVICE_USER"
if [[ ! -f "$PROJECT_DIR/.env" ]]; then
    install -m 600 "$PROJECT_DIR/.env.example" "$PROJECT_DIR/.env"
    echo "Fill in $PROJECT_DIR/.env (Mistral, Gmail and recipients)."
fi
sudo systemctl daemon-reload
sudo systemctl enable meeting_note.service
echo "Setup prepared. Reboot the CM4, then check the hardware before recording."
echo "Diagnostics: .venv/bin/python main.py --check-hardware"
echo "Local audio test: .venv/bin/python main.py --record-test 5"
echo "Logs: sudo journalctl -u meeting_note.service -f"
echo "Stop the service before diagnostics: sudo systemctl stop meeting_note.service"
