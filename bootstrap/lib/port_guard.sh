#!/bin/bash
# port_guard.sh - free UDP 1799 of a stale McApp, never of a foreign service (D-03)
# MCAPP_PROC_ROOT overrides /proc so the tests can use a fake process tree.

# Print "<pid>" of the first listener on UDP 1799, or nothing. Always returns 0:
# mcapp.sh runs under errexit + pipefail and grep exits 1 when nothing listens.
_udp_1799_pid() {
  ss -ulnp 2>/dev/null | grep ':1799\b' | sed -n 's/.*pid=\([0-9][0-9]*\).*/\1/p' | head -1 || true
}

# Kill the listener only when it runs from the slot tree or the old install
# directory; otherwise warn with pid, unit and command line and leave it alone.
free_udp_1799() {
  local pid proc="${MCAPP_PROC_ROOT:-/proc}" exe cmd unit where
  pid=$(_udp_1799_pid)
  [[ -n "$pid" ]] || return 0
  exe=$(readlink "${proc}/${pid}/exe" 2>/dev/null || true)
  cmd=$({ tr '\0' ' ' < "${proc}/${pid}/cmdline"; } 2>/dev/null || true)
  unit=$(sed -n 's|.*/\([^/]*\.service\).*|\1|p' "${proc}/${pid}/cgroup" 2>/dev/null | head -1 || true)
  [[ -n "$unit" ]] || unit=$(systemctl status "$pid" 2>/dev/null | head -1 || true)
  # Managed by our own unit: enable_and_start_services restarts it.
  [[ "$unit" == *"mcapp.service"* ]] && return 0
  for where in "${SLOTS_DIR:-$(get_real_home)/mcapp-slots}/" "$(get_real_home)/mcapp/"; do
    if [[ "$exe" == "$where"* || "$cmd" == *"$where"* ]]; then
      log_info "  Killing stale McApp on UDP port 1799 (PID $pid)..."
      kill "$pid" 2>/dev/null || true
      sleep 1
      return 0
    fi
  done
  log_warn "  UDP port 1799 is held by a foreign process, not killed: pid=${pid} unit=${unit:-unknown} cmd=${cmd:-${exe:-unknown}}"
}
