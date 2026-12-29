#!/bin/bash
# Start Glass Pinch. The first run sets up hand tracking in this folder.
set -euo pipefail
cd "$(dirname "$0")"
command -v adb >/dev/null || { echo "adb is missing. On Ubuntu: sudo apt install adb python3-venv" >&2; exit 1; }
if ! .venv/bin/python -c 'import mediapipe' 2>/dev/null; then
  echo "Setting up hand tracking (about 600 MB)…"
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
exec .venv/bin/python glass_pinch.py "$@"
