#!/usr/bin/env bash
# yapper.sh — Linux/macOS shell helper for Mattermost WebSocket Yapper
# Usage:
#   ./yapper.sh start    # launch yapper as a background process
#   ./yapper.sh stop     # terminate the background process
#   ./yapper.sh status   # check if yapper is running
#   ./yapper.sh run      # run in the foreground (for debugging)

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="${PYTHON:-python3}"
PID_FILE="$SCRIPT_DIR/yapper.pid"
LOG_FILE="$SCRIPT_DIR/yapper.log"

pid_running() {
    kill -0 "$1" 2>/dev/null
}

read_pid() {
    if [[ -f "$PID_FILE" ]]; then
        cat "$PID_FILE"
    fi
}

case "${1:-}" in
    run)
        exec "$PYTHON" "$SCRIPT_DIR/yapper.py"
        ;;
    start)
        PID="$(read_pid)"
        if [[ -n "$PID" ]] && pid_running "$PID"; then
            echo "Yapper is already running (PID $PID)."
            exit 0
        fi

        nohup "$PYTHON" "$SCRIPT_DIR/yapper.py" >> "$LOG_FILE" 2>&1 &
        echo $! > "$PID_FILE"
        echo "Yapper started (PID $!). Logs: $LOG_FILE"
        ;;
    stop)
        PID="$(read_pid)"
        if [[ -z "$PID" ]]; then
            echo "Yapper is not running (no PID file)."
            exit 0
        fi
        if ! pid_running "$PID"; then
            echo "PID $PID is not running. Cleaning up stale PID file."
            rm -f "$PID_FILE"
            exit 0
        fi

        kill "$PID"
        # Wait briefly for exit
        for _ in $(seq 1 10); do
            sleep 0.5
            pid_running "$PID" || break
        done
        rm -f "$PID_FILE"
        echo "Yapper stopped (PID $PID)."
        ;;
    status)
        PID="$(read_pid)"
        if [[ -n "$PID" ]] && pid_running "$PID"; then
            echo "✅ Yapper is running (PID $PID)."
        elif [[ -n "$PID" ]]; then
            echo "⚠️  PID file exists ($PID) but process is not running. Run 'stop' to clean up."
        else
            echo "❌ Yapper is not running."
        fi
        ;;
    *)
        echo "Usage: $0 {start|stop|status|run}"
        exit 1
        ;;
esac
