#!/bin/sh
# Sets everything up on first run, then serves SafeGate on http://localhost:8000
set -e
cd "$(dirname "$0")"

[ -f .env ] || cp .env.example .env
if grep -q '^AUDIT_SECRET=$' .env; then
  secret=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
  sed -i.bak "s/^AUDIT_SECRET=$/AUDIT_SECRET=$secret/" .env && rm .env.bak
  chmod 600 .env
fi

[ -d backend/.venv ] || python3 -m venv backend/.venv
backend/.venv/bin/pip install --quiet --disable-pip-version-check -r backend/requirements.txt
[ -d frontend/node_modules ] || npm --prefix frontend ci --silent --no-fund --no-audit
npm --prefix frontend run build --silent

echo "SafeGate is starting at http://localhost:${PORT:-8000}"
cd backend && exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8000}" --log-level warning
