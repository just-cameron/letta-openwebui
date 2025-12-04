# Chat Letta

This is a fork of Open WebUI customized for Letta integration.

## Development

### Backend (Python)
```bash
cd backend
source ../.venv/bin/activate  # or use `ac` alias
./dev.sh  # runs on port 8080
```

### Frontend (SvelteKit)
```bash
npm run dev  # runs on port 5173
```

Run both simultaneously for local development. Frontend proxies API calls to backend.

### Key Files
- `backend/functions/letta_agents.py` - Letta pipe function (main integration)
- `backend/open_webui/config.py` - Configuration including OAuth providers
- `backend/open_webui/utils/oauth.py` - OAuth handling

## Git Workflow

- Create feature branches, submit PRs to `main`
- Do not push directly to `main`
- No Claude attribution in commits

## Letta Pipe

The Letta integration is in `backend/functions/letta_agents.py`. Users configure:
- `LETTA_API_KEY` - Required, get from app.letta.com
- `LETTA_BASE_URL` - Default: https://app.letta.com (use localhost:8283 for local)
- `LETTA_AGENT_ID` - Optional, specify a single agent instead of listing all
