#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOKEN_FILE="$ROOT_DIR/.secrets/app-server-token"
MODEL="${1:-}"

if [[ -z "$MODEL" ]]; then
  echo "Usage: ./scripts/test-responses.sh <agent-name-or-id>" >&2
  exit 1
fi
if [[ ! -s "$TOKEN_FILE" ]]; then
  echo "Run ./scripts/setup.sh first." >&2
  exit 1
fi

payload="$(MODEL="$MODEL" python3 -c 'import json, os; print(json.dumps({"model": os.environ["MODEL"], "input": "Reply with exactly: Responses API works", "stream": True}))')"

curl -fsS -N --max-time 120 \
  -H "Authorization: Bearer $(<"$TOKEN_FILE")" \
  -H "Content-Type: application/json" \
  -d "$payload" \
  http://127.0.0.1:4500/v1/responses
