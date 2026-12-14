#!/bin/bash
# bloat_guard.sh - purge the camera stack only when nothing else goes with it (D-04, D-10),
# and tell a root-only box from one with another login account (D-07).
# MCAPP_PASSWD_FILE overrides /etc/passwd for the offline tests.

# purge_bloat_guarded "<allowed names, space separated>" pkg...
# Simulates `apt-get -s purge` first. Anything the simulation would remove outside the
# allowed list (an operator's python3-picamera2, say) skips the purge and warns by name.
# Never autoremove: only the named packages are ever purged. Returns 0 when it purged.
purge_bloat_guarded() {
  local allowed=" $1 " sim extra="" line name
  shift
  (($# > 0)) || return 0
  if ! sim=$(DEBIAN_FRONTEND=noninteractive apt-get -s purge "$@" 2>/dev/null); then
    log_warn "  Cannot simulate the purge of: $*; left installed"
    return 1
  fi
  local manual
  manual=" $(apt-mark showmanual 2>/dev/null | tr '\n' ' ') "
  while IFS= read -r line; do
    # `apt-get -s purge` prints "Purg <pkg> [ver]"; `-s remove` prints "Remv".
    [[ "$line" == Purg\ * || "$line" == Remv\ * ]] || continue
    name="${line#* }"
    name="${name%% *}"
    name="${name%%:*}"
    [[ "$allowed" == *" ${name} "* ]] && continue
    [[ "$manual" == *" ${name} "* ]] && name="${name} (installed manually)"
    extra="${extra:+${extra}, }${name}"
  done <<< "$sim"
  if [[ -n "$extra" ]]; then
    log_warn "  Not purging $*: it would also remove ${extra}"
    return 1
  fi
  DEBIAN_FRONTEND=noninteractive apt-get purge -y -qq "$@" 2>/dev/null || return 1
}

# True when root is the only account that can log in: no uid >= 1000 (below 65534)
# with a shell other than nologin/false/sync. An empty shell field means /bin/sh, so it
# counts as a login. Authorized keys of such a user are not needed to decide; a user
# without a login shell cannot take over from root.
ssh_root_only_box() {
  local passwd="${MCAPP_PASSWD_FILE:-/etc/passwd}" name _ uid _ _ _ shell
  while IFS=: read -r name _ uid _ _ _ shell || [[ -n $name ]]; do
    [[ "$uid" =~ ^[0-9]+$ ]] || continue
    ((uid >= 1000 && uid < 65534)) || continue
    case "$shell" in */nologin | */false | */sync) continue ;; esac
    return 1
  done < "$passwd"
  return 0
}

# ssh_root_login_policy <drop-in text>: prints the text, with `PermitRootLogin no` turned
# into `prohibit-password` (and a warning on stderr) on a root-only box (Q5).
ssh_root_login_policy() {
  if ssh_root_only_box; then
    log_warn "  Root is the only login account: root login stays allowed, but only with an SSH key (password login for root is refused). Create a user, then re-run."
    printf '%s' "${1//PermitRootLogin no/PermitRootLogin prohibit-password}"
  else
    printf '%s' "$1"
  fi
}
