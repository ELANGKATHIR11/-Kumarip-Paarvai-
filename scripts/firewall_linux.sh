#!/usr/bin/env bash
# KKH-25 Local Host Firewall Hardening (Linux / UFW)
# Default-deny inbound; allow only SSH, HTTP, and HTTPS. Keep DB (5432) and API (8000) internal.
set -euo pipefail

if ! command -v ufw >/dev/null 2>&1; then
  echo "ufw not installed. Install with: sudo apt-get install -y ufw" >&2
  exit 1
fi

sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp comment "SSH admin"
sudo ufw allow 80/tcp comment "HTTP redirect"
sudo ufw allow 443/tcp comment "HTTPS TLS"
sudo ufw deny 5432/tcp comment "Block external PostgreSQL"
sudo ufw deny 8000/tcp comment "Block direct API bypass"
sudo ufw --force enable
sudo ufw status verbose
