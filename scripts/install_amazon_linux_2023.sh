#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/s3-files-sample-file-manager-app}"
SERVICE_USER="${SERVICE_USER:-ec2-user}"

sudo dnf update -y
sudo dnf install -y python3 python3-pip python3-devel

cd "$APP_DIR"
python3 -m venv .venv
".venv/bin/pip" install --upgrade pip
".venv/bin/pip" install -r requirements.txt

sudo chown -R "$SERVICE_USER":"$SERVICE_USER" "$APP_DIR"

echo "Install complete. Copy systemd/s3-files-file-manager.service to /etc/systemd/system/ and start the service."
