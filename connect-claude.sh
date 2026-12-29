#!/bin/sh
# Starts Claude Code as an outside agent that has SafeGate's six tools and nothing else.
# Start an external task on the SafeGate page first. Extra arguments go to Claude Code.
set -e
root=$(cd "$(dirname "$0")" && pwd)
if [ -z "$SAFEGATE_TOKEN" ]; then
  printf 'Paste the SafeGate token (it stays hidden): '
  trap 'stty echo' EXIT INT TERM
  stty -echo; read -r SAFEGATE_TOKEN; stty echo; echo
  trap - EXIT INT TERM
fi
export SAFEGATE_TOKEN SAFEGATE_PORT="${SAFEGATE_PORT:-8000}"
# Claude Code fills in ${...} itself, so the token is not in the command line or in a file.
config='{"mcpServers":{"safegate":{"command":"'$root'/backend/.venv/bin/python","args":["'$root'/backend/mcp_server.py"],"env":{"SAFEGATE_TOKEN":"${SAFEGATE_TOKEN}","SAFEGATE_PORT":"${SAFEGATE_PORT}"}}}}'
cd "$(mktemp -d)"  # an empty folder, away from this project's files
exec claude --restricted --strict-mcp-config --mcp-config "$config" --tools "" --allowedTools "mcp__safegate" "$@"
