#!/bin/bash
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is required. Install it from https://www.python.org/downloads/"
  exit 1
fi
python3 lairiat_server.py &
SERVER_PID=$!
sleep 2
if command -v open >/dev/null 2>&1; then
  open "http://127.0.0.1:8765"
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "http://127.0.0.1:8765"
fi
echo "Lairiat is running at http://127.0.0.1:8765 (Ctrl+C to stop)"
wait $SERVER_PID
