#!/bin/zsh
set -eu
cd "$(dirname "$0")"
if ! .venv/bin/python -c 'import fastapi, uvicorn, dotenv, websockets' 2>/dev/null; then
  python3 -m venv .venv
  .venv/bin/python -m pip install -r voice_agents_backend/requirements.txt
fi
echo "Open http://127.0.0.1:8080 in Chrome. Press Control-C to stop."
exec .venv/bin/python -m uvicorn main:app \
  --app-dir voice_agents_backend --host 127.0.0.1 --port 8080 \
  --reload --reload-dir voice_agents_backend
