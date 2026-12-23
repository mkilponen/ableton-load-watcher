#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python3}"
TK="$("$PY" -c 'import tkinter; print(tkinter.TkVersion)' 2>/dev/null || true)"
HEADLESS=0
if [ -z "$TK" ]; then
  HEADLESS=1
else
  HEADLESS="$("$PY" -c 'import sys; v=float(sys.argv[1]); print(1 if v < 8.6 else 0)' "$TK")"
fi
if [ "$HEADLESS" = "1" ]; then
  echo "Tk ${TK:-missing} cannot draw the estimate window on macOS."
  echo "Python: $PY"
  echo "Not opening a window. Showing the estimate in this terminal."
  exec "$PY" "$ROOT/start.py" --headless "$@"
fi
exec "$PY" "$ROOT/start.py" "$@"
