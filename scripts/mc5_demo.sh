#!/usr/bin/env bash
# MeshCom 5 demo on this Mac: fake node (DK5EN-97) + McApp backend + webapp dev server, loopback only.
#
#   scripts/mc5_demo.sh start [--speed BYTES_PER_S] [--autoplay a,b|none] [--listen 4|5]   # Ctrl-C stops
#   scripts/mc5_demo.sh stop                       # from another shell
#   scripts/mc5_demo.sh play chat|objects|emcom|refuse_fail|mc4_midway
#   scripts/mc5_demo.sh status
#   scripts/mc5_demo.sh backend DIR BLE_PORT ORIGIN   # only the backend, in the foreground (mc5_e2e.py)
#
# Everything lives in a fresh /tmp/mc5-demo.XXXXXX (config, database, object store, secret key, logs);
# nothing in /etc, /var or the home directory is touched. The backend gets a guard against every
# non-loopback connection, UDP is off, there is no push, no QRZ, no server link and no blocklist fetch.
# Environment: MC5_FRONTEND (default ../webapp-mc5), MC5_PYTHON (default .venv/bin/python).
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FRONTEND="${MC5_FRONTEND:-$REPO/../webapp-mc5}"
PY="${MC5_PYTHON:-$REPO/.venv/bin/python}"
BLE_PORT="${MC5_BLE_PORT:-18081}"
API_PORT=2981 # fixed in src/mcapp/config_loader.py (SSE_PORT)
WEB_PORT=5197
ORIGIN="http://127.0.0.1:$WEB_PORT"
POINTER=/tmp/mc5-demo.run

die() { echo "mc5_demo: $*" >&2; exit 1; }

port_free() { ! lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

kill_tree() { # only processes this script started
  local pid="$1" child
  for child in $(pgrep -P "$pid" 2>/dev/null || true); do kill_tree "$child"; done
  kill "$pid" 2>/dev/null || true
}

write_launcher() { # $1 = dir
  mkdir -p "$1/bin"
  cat >"$1/bin/launch_backend.py" <<'PYEOF'
"""McApp for the MeshCom 5 demo: temporary config, state under one directory, loopback only."""
import asyncio
import json
import os
import socket
import sys
from pathlib import Path

root, ble_port, origins = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
for sub in ("home", "state", "wire", "data"):
    (root / sub).mkdir(parents=True, exist_ok=True)
config = root / "config.json"
config.write_text(json.dumps({
    "CALL_SIGN": os.environ.get("MC5_CALL", "DK5EN-97"),
    "MESHCOM_IOT_TARGET": "127.0.0.1",
    "DB_PATH": str(root / "data" / "messages.db"),
    "WIRE_LOG_ENABLED": False,
    "WIRE_LOG_DIR": str(root / "wire"),
    "BLE_MODE": "remote",
    "BLE_API_KEY": "demo",
    "node_admin": {"allowed_origins": origins.split(",")},
}))
os.environ.update({  # before the first mcapp import: some paths are read at import time
    "HOME": str(root / "home"),
    "XDG_STATE_HOME": str(root / "state"),
    "MCAPP_ENV": "dev",
    "MCAPP_RUNTIME_STATE": str(root / "state" / "runtime.json"),
    "MCAPP_SECRET_KEY_PATH": str(root / "state" / "secret.key"),
    "MESHCOM_VAPID_PATH": str(root / "state" / "vapid.json"),
    "MCAPP_BLE_URL": f"http://127.0.0.1:{ble_port}",
    "MCAPP_TRUSTED_ORIGINS": origins,
    "MCAPP_INTERNET_FEED_URL": "http://127.0.0.1:9",
})

LOCAL = ("127.0.0.1", "::1", "localhost")


def _refuse(addr: object) -> None:
    if isinstance(addr, tuple) and addr and addr[0] not in LOCAL:
        raise OSError(f"mc5 demo: connection outside the loopback refused: {addr[0]}")


def _guard(name: str) -> None:
    real = getattr(socket.socket, name)

    def guarded(self: socket.socket, *args: object) -> object:
        _refuse(args[-1] if args else None)
        return real(self, *args)

    setattr(socket.socket, name, guarded)


for _name in ("connect", "connect_ex", "sendto"):
    _guard(_name)
_real_getaddrinfo = socket.getaddrinfo


def _getaddrinfo(host: object, *args: object, **kwargs: object) -> object:
    if host not in (None, "", *LOCAL):
        raise socket.gaierror(f"mc5 demo: name lookup refused: {host}")
    return _real_getaddrinfo(host, *args, **kwargs)  # type: ignore[arg-type]


socket.getaddrinfo = _getaddrinfo  # type: ignore[assignment]

from mcapp import config_loader, main, udp_handler  # noqa: E402
from mcapp.commands.handler import CommandHandler  # noqa: E402


async def _no_udp(self: object) -> None:
    return None


async def _no_blocklist_fetch(self: object, url: str = "", stop_event: asyncio.Event | None = None) -> None:
    await (stop_event or asyncio.Event()).wait()


config_loader.Config._get_default_path = staticmethod(lambda: config)  # type: ignore[method-assign]
udp_handler.UDPHandler.start_listening = _no_udp  # type: ignore[method-assign]
CommandHandler.load_sperrliste = _no_blocklist_fetch  # type: ignore[method-assign]
main.SSE_PORT = int(os.environ.get("MC5_API_PORT", "2981"))  # mc5_two_nodes.py runs two backends
main.run()
PYEOF
}

cmd_backend() { # DIR BLE_PORT ORIGIN
  [ $# -eq 3 ] || die "usage: backend DIR BLE_PORT ORIGIN"
  write_launcher "$1"
  cd "$REPO"
  exec "$PY" -I "$1/bin/launch_backend.py" "$1" "$2" "$3"
}

cmd_start() {
  local speed=1000 autoplay="chat,emcom,objects" listen=5
  while [ $# -gt 0 ]; do
    case "$1" in
      --speed) speed="$2"; shift 2 ;;
      --autoplay) autoplay="$2"; shift 2 ;;
      --listen) listen="$2"; shift 2 ;;
      *) die "unknown option $1" ;;
    esac
  done
  [ "$autoplay" = none ] && autoplay=""
  [ -x "$PY" ] || die "no python at $PY (run uv sync in $REPO, or set MC5_PYTHON)"
  [ -d "$FRONTEND/node_modules" ] || die "no node_modules in $FRONTEND (npm ci there)"
  if [ -f "$POINTER" ] && kill -0 "$(cut -d' ' -f1 "$POINTER")" 2>/dev/null; then
    die "a demo runs already: $(cat "$POINTER"); stop it first"
  fi
  for p in "$BLE_PORT" "$API_PORT" "$WEB_PORT"; do port_free "$p" || die "port $p is in use"; done

  local dir pids=()
  dir="$(mktemp -d /tmp/mc5-demo.XXXXXX)"
  echo "$$ $dir" >"$POINTER"
  cleanup() {
    trap - INT TERM EXIT
    local pid
    for pid in "${pids[@]:-}"; do [ -n "$pid" ] && kill_tree "$pid"; done
    wait 2>/dev/null || true
    rm -f "$POINTER"
    rm -rf "$dir"
    echo "mc5_demo: stopped"
  }
  trap 'exit 0' INT
  trap 'exit 0' TERM
  trap cleanup EXIT

  cd "$REPO"
  "$PY" scripts/mc5_fake_node.py --port "$BLE_PORT" --speed "$speed" --listen "$listen" \
    --autoplay "$autoplay" >"$dir/fake_node.log" 2>&1 &
  pids+=("$!")
  local n=0
  until curl -sf "http://127.0.0.1:$BLE_PORT/health" >/dev/null 2>&1; do
    n=$((n + 1)); [ "$n" -lt 100 ] || die "fake node did not start, see $dir/fake_node.log"
    sleep 0.2
  done

  bash "$REPO/scripts/mc5_demo.sh" backend "$dir" "$BLE_PORT" "$ORIGIN" >"$dir/backend.log" 2>&1 &
  pids+=("$!")
  n=0
  until curl -sf "http://127.0.0.1:$API_PORT/api/mc5/state" >/dev/null 2>&1; do
    n=$((n + 1)); [ "$n" -lt 150 ] || die "backend did not start, see $dir/backend.log"
    sleep 0.2
  done

  (cd "$FRONTEND" && exec npx vite --host 127.0.0.1 --port "$WEB_PORT" --strictPort) \
    >"$dir/frontend.log" 2>&1 &
  pids+=("$!")
  n=0
  until curl -sf "$ORIGIN/webapp/" >/dev/null 2>&1; do
    n=$((n + 1)); [ "$n" -lt 150 ] || die "frontend did not start, see $dir/frontend.log"
    sleep 0.2
  done

  cat <<EOF

MeshCom 5 demo is running (own node DK5EN-97, partners DK5EN-98 and DK5EN-99)

  URL        $ORIGIN/webapp/
  First time: Settings > McApp address (wsProxyIP) = 127.0.0.1:$API_PORT, then reload.
              (The dev server has no proxy: an empty address becomes 127.0.0.1 without the port.)
  Scenarios  scripts/mc5_demo.sh play chat|objects|emcom|refuse_fail|mc4_midway
  EMCOM      confirm a key of DK5EN-98 in Settings > MeshCom 5 keys: the signed messages become
             "confirmed" or "wrong key"; fingerprints: curl -s localhost:$API_PORT/api/mc5/keys
  Speed      $speed bytes/s over the air (a 12 kB image takes about 12 s)
  Logs       $dir/{fake_node,backend,frontend}.log
  Stop       Ctrl-C here, or: scripts/mc5_demo.sh stop

EOF
  while :; do
    for pid in "${pids[@]}"; do
      kill -0 "$pid" 2>/dev/null || die "process $pid ended, see $dir/*.log"
    done
    sleep 1
  done
}

cmd_stop() {
  [ -f "$POINTER" ] || die "no demo is running"
  local pid
  pid="$(cut -d' ' -f1 "$POINTER")"
  if kill -0 "$pid" 2>/dev/null; then kill -TERM "$pid"; else rm -f "$POINTER"; echo "stale pointer removed"; fi
}

cmd_play() {
  [ $# -eq 1 ] || die "usage: play SCENARIO"
  curl -sf -X POST -H 'content-type: application/json' -d "{\"scenario\": \"$1\"}" \
    "http://127.0.0.1:$BLE_PORT/sim/play" || die "no demo running, or unknown scenario"
  echo
}

cmd_status() {
  curl -sf "http://127.0.0.1:$BLE_PORT/sim/state" || die "no demo running"
  echo
  curl -sf "http://127.0.0.1:$API_PORT/api/mc5/state" || true
  echo
}

case "${1:-}" in
  start) shift; cmd_start "$@" ;;
  stop) cmd_stop ;;
  play) shift; cmd_play "$@" ;;
  status) cmd_status ;;
  backend) shift; cmd_backend "$@" ;;
  *) sed -n '2,10p' "${BASH_SOURCE[0]}"; exit 2 ;;
esac
