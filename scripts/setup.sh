#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$ROOT_DIR/.env"
SECRETS_DIR="$ROOT_DIR/.secrets"
TOKEN_FILE="$SECRETS_DIR/app-server-token"

for command_name in docker openssl letta; do
  if ! command -v "$command_name" >/dev/null 2>&1; then
    echo "Missing required command: $command_name" >&2
    exit 1
  fi
done

if ! docker compose version >/dev/null 2>&1; then
  echo "Docker Compose v2 is required (docker compose)." >&2
  exit 1
fi

if [[ -e "$ENV_FILE" || -e "$TOKEN_FILE" ]]; then
  echo "Setup already exists. Remove .env and .secrets/ to regenerate it." >&2
  exit 1
fi

mkdir -p "$SECRETS_DIR"
chmod 700 "$SECRETS_DIR"

app_server_token="$(openssl rand -hex 32)"
webui_secret_key="$(openssl rand -hex 32)"

printf '%s\n' "$app_server_token" > "$TOKEN_FILE"
chmod 600 "$TOKEN_FILE"

cat > "$ENV_FILE" <<EOF
APP_SERVER_TOKEN=$app_server_token
WEBUI_SECRET_KEY=$webui_secret_key
OPENWEBUI_HOST=127.0.0.1
OPENWEBUI_PORT=3000
OPENWEBUI_IMAGE=ghcr.io/open-webui/open-webui:v0.11.0
WEBUI_AUTH=False
ENABLE_SIGNUP=False
EOF
chmod 600 "$ENV_FILE"

cat <<'EOF'
Setup complete.

Next:
  Terminal 1: ./scripts/start-letta.sh
  Terminal 2: docker compose up -d
  Verify:     ./scripts/verify.sh
  Open:       http://localhost:3000
EOF
