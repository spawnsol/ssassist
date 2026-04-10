#!/bin/bash
# Run this once on the Droplet as root
set -e

echo "=== Spawn Assistant Server Setup ==="

# 1. System deps
apt-get update && apt-get install -y \
  docker.io docker-compose git curl \
  certbot python3-certbot-nginx \
  --no-install-recommends

# 2. Start Docker
systemctl enable docker && systemctl start docker

# 3. SSL certificate (nginx must not be running yet)
certbot certonly --standalone \
  -d assistant.spawnconsulting.com \
  --non-interactive --agree-tos \
  -m milos@spawnconsulting.com

# 4. Clone repo
cd /opt
git clone https://github.com/spawnconsulting/spawn-assistant.git || true
cd spawn-assistant

# 5. Copy env (you upload .env.server as .env manually)
echo ""
echo ">>> Upload your .env file to /opt/spawn-assistant/.env then run deploy.sh"
echo "=== Setup complete ==="
