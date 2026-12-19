#!/bin/bash
# config.sh - Configuration file management for McApp bootstrap
# Non-interactive: station settings (callsign, position, city) are entered in
# the browser (Settings > Station), never in the terminal.

# Length of a freshly generated BLE_API_KEY (see generate_ble_api_key()).
# migrate_config() uses this as the "looks weak/placeholder" threshold: any
# existing key shorter than this is rotated, anything at least this long is
# assumed already generated and left alone.
readonly BLE_API_KEY_LENGTH=16

#──────────────────────────────────────────────────────────────────
# CONFIG FILE MANAGEMENT
#──────────────────────────────────────────────────────────────────

# Create the config for the detected install state. Asks nothing.
#   fresh:      write a minimal config.json (no callsign, no position)
#   incomplete: drop the placeholder keys, keep everything else
# Any other state (and --reconfigure, which main() answers before this point)
# leaves the file alone. The name stays: REQUIRED_LIB_FUNCTIONS lists it.
collect_config() {
  case "${1:-}" in
    # Plain calls, not `&&`: that would switch off errexit inside the functions.
    fresh)
      write_config
      log_ok "Configuration saved to ${CONFIG_FILE}"
      ;;
    incomplete)
      strip_placeholder_keys
      log_ok "Removed placeholder values from ${CONFIG_FILE}"
      ;;
    *) log_info "Using existing configuration" ;;
  esac
}

# Remove every top-level key whose string value still holds the template
# marker (CALL_SIGN, UDP_TARGET, MESHCOM_IOT_TARGET ...) and keep all other
# keys and values (TLS and console keys, the BLE key). Back up first. jq may
# not be installed yet on a fresh system: python3 is the fallback.
strip_placeholder_keys() {
  local tmp_config
  tmp_config=$(mktemp)
  if command -v jq >/dev/null 2>&1; then
    jq --arg m "$CONFIG_TEMPLATE_MARKER" \
      'with_entries(select((.value | type == "string" and contains($m)) | not))' \
      "$CONFIG_FILE" > "$tmp_config" 2>/dev/null || : > "$tmp_config"
  elif command -v python3 >/dev/null 2>&1; then
    python3 -c '
import json, sys
d = json.load(open(sys.argv[1]))
m = sys.argv[2]
d = {k: v for k, v in d.items() if not (isinstance(v, str) and m in v)}
json.dump(d, sys.stdout, indent=2)
print()
' "$CONFIG_FILE" "$CONFIG_TEMPLATE_MARKER" > "$tmp_config" 2>/dev/null || : > "$tmp_config"
  else
    log_error "Cannot clean ${CONFIG_FILE}: neither jq nor python3 is installed. Run: sudo apt-get install -y python3, then run this installer again."
    rm -f "$tmp_config"
    return 1
  fi
  if [[ ! -s "$tmp_config" ]]; then
    log_error "Cannot clean ${CONFIG_FILE}: it is not valid JSON. Fix or remove the file, then run this installer again."
    rm -f "$tmp_config"
    return 1
  fi
  backup_config_file "$CONFIG_FILE"
  install -m 600 "$CONFIG_FILE" "${CONFIG_FILE}.bak"
  mv "$tmp_config" "$CONFIG_FILE"
  chmod 600 "$CONFIG_FILE"
  if [[ "${SUDO_USER:-root}" != "root" ]]; then
    chown "${SUDO_USER}:${SUDO_USER}" "$CONFIG_FILE"
  fi
}

# Generate a random BLE API key (BLE_API_KEY_LENGTH chars: upper, lower,
# digits, specials). Shared by write_config() (fresh installs) and
# migrate_config() (rotating a weak/placeholder key found at upgrade time) so
# there is a single implementation of "what a generated key looks like".
# python3 is not guaranteed on a fresh minimal Debian (install_packages adds it
# later), so only when it is ABSENT the key comes from /dev/urandom instead.
# A python3 that exists but fails yields empty output: callers refuse that.
generate_ble_api_key() {
  if ! command -v python3 >/dev/null 2>&1; then
    { LC_ALL=C tr -dc 'A-Za-z0-9!@#%^&*_+=-' < /dev/urandom | head -c "${BLE_API_KEY_LENGTH}"; } || true
    echo
    return 0
  fi
  python3 -c "
import secrets, string
alphabet = string.ascii_letters + string.digits + '!@#%^&*_+-='
print(''.join(secrets.choice(alphabet) for _ in range(${BLE_API_KEY_LENGTH})))
"
}

# Write the fresh-install config atomically: storage, retention and the BLE
# key only. Callsign, position, city and node target are set in the browser.
write_config() {
  # Ensure config directory exists
  mkdir -p "$CONFIG_DIR"

  # Generate random BLE API key. An empty key would switch BLE auth off, so
  # anything but a full-length key stops the install before a file is written.
  local ble_api_key
  ble_api_key=$(generate_ble_api_key) || ble_api_key=""
  if [[ "${#ble_api_key}" -ne "$BLE_API_KEY_LENGTH" ]]; then
    log_error "Could not generate the BLE API key (python3 failed). Run: sudo apt-get install -y python3, then run this installer again."
    return 1
  fi

  local tmp_config
  tmp_config=$(mktemp)

  cat > "$tmp_config" << EOF
{
  "DB_PATH": "/var/lib/mcapp/messages.db",
  "PRUNE_HOURS": 720,
  "PRUNE_HOURS_POS": 192,
  "PRUNE_HOURS_ACK": 192,

  "BLE_API_KEY": "${ble_api_key}"
}
EOF

  # Validate JSON before writing (skip if jq not yet installed on fresh system)
  if command -v jq >/dev/null 2>&1; then
    if ! jq '.' "$tmp_config" >/dev/null 2>&1; then
      log_error "Generated config is invalid JSON"
      rm -f "$tmp_config"
      return 1
    fi
  elif command -v python3 >/dev/null 2>&1; then
    if ! python3 -c "import json; json.load(open('$tmp_config'))" 2>/dev/null; then
      log_error "Generated config is invalid JSON"
      rm -f "$tmp_config"
      return 1
    fi
  fi

  # Backup existing config if present. Contains BLE_API_KEY in clear, so
  # create the backup at 0600 directly rather than cp-then-chmod: `cp` onto a
  # nonexistent destination does not preserve mode, it creates at
  # 0666 & ~umask (0644 under the common 022 umask), which would leave the
  # secret world-readable, if only for the window before a follow-up chmod.
  if [[ -f "$CONFIG_FILE" ]]; then
    backup_config_file "$CONFIG_FILE"
    install -m 600 "$CONFIG_FILE" "${CONFIG_FILE}.bak"
  fi

  # Atomic move. 600, not 640: this file holds BLE_API_KEY in clear and both
  # McApp services run as the owning user, so group-read buys nothing but
  # exposure.
  mv "$tmp_config" "$CONFIG_FILE"
  chmod 600 "$CONFIG_FILE"

  # Ensure the service user can read the config (script runs as root via sudo)
  local run_user="${SUDO_USER:-root}"
  if [[ "$run_user" != "root" ]]; then
    chown "$run_user:$run_user" "$CONFIG_FILE"
  fi
}

# Migrate config to add missing fields (for upgrades)
migrate_config() {
  if [[ ! -f "$CONFIG_FILE" ]]; then
    return 0
  fi

  log_info "Checking config for missing fields..."

  local updated=false
  local tmp_config
  tmp_config=$(mktemp)

  cp "$CONFIG_FILE" "$tmp_config"

  # Add missing fields with defaults
  local -A defaults=(
    ["PRUNE_HOURS"]=720
    ["PRUNE_HOURS_POS"]=192
    ["PRUNE_HOURS_ACK"]=192
  )

  # `key` MUST be declared local: config.sh is sourced into mcapp.sh's shell,
  # so an undeclared loop variable leaks into every caller's scope and silently
  # clobbers any `key` they were holding across the deploy_app() call.
  local key
  for key in "${!defaults[@]}"; do
    local value="${defaults[$key]}"
    local current
    current=$(jq -r ".${key} // \"__MISSING__\"" "$tmp_config" 2>/dev/null)

    if [[ "$current" == "__MISSING__" ]]; then
      log_info "  Adding missing field: ${key}"

      # Handle different types
      if [[ "$value" == "true" ]] || [[ "$value" == "false" ]] || [[ "$value" =~ ^[0-9]+$ ]]; then
        jq ".${key} = ${value}" "$tmp_config" > "${tmp_config}.new" && mv "${tmp_config}.new" "$tmp_config"
      else
        jq ".${key} = \"${value}\"" "$tmp_config" > "${tmp_config}.new" && mv "${tmp_config}.new" "$tmp_config"
      fi
      updated=true
    fi
  done

  # Rotate a weak/placeholder BLE_API_KEY. This is separate from the
  # missing-fields loop above because it isn't "add if absent" — it must
  # also replace a key that IS present but too weak to have been generated
  # by generate_ble_api_key() (e.g. the hand-written "test-dev-key"
  # placeholder that predates that code and would otherwise survive every
  # upgrade forever, since the loop above only fills in what's missing).
  #
  # Rotation criteria: missing, OR shorter than BLE_API_KEY_LENGTH (covers
  # both "" and any hand-typed short/weak value). A key that is already
  # BLE_API_KEY_LENGTH chars or longer is assumed to already be a generated
  # key and is left untouched — rotating a good key on every deploy would be
  # a silent, recurring BLE outage, which is exactly the failure mode this
  # migration exists to prevent, not reintroduce.
  #
  # Decision on "disabled" vs "" (both make _api_key_valid() treat auth as
  # off): only the literal string "disabled" is exempted from rotation.
  # Nobody ends up with "disabled" by accident — an operator has to type it
  # on purpose to intentionally run the BLE service unauthenticated, and
  # silently rotating that into an enforcing key would break their working
  # setup on the next deploy. An empty string has no such deliberate-choice
  # signal — it's just what an unset/blank field collapses to — so it is
  # treated the same as "missing" and IS rotated.
  local current_ble_key
  current_ble_key=$(jq -r '.BLE_API_KEY // "__MISSING__"' "$tmp_config" 2>/dev/null)

  if [[ "$current_ble_key" != "disabled" ]] && {
       [[ "$current_ble_key" == "__MISSING__" ]] || [[ "${#current_ble_key}" -lt "$BLE_API_KEY_LENGTH" ]]
     }; then
    # Generate FIRST and only commit a key of exactly the promised length.
    # generate_ble_api_key() shells out to python3; if that ever fails, an
    # empty value would be worse than the weak key it replaced — ble_service
    # reads an empty BLE_SERVICE_API_KEY as "auth off" (see _api_key_valid),
    # and "" is again shorter than BLE_API_KEY_LENGTH, so the rotation would
    # re-arm and thrash on every subsequent deploy. Keep the old key instead.
    # (`local` is on its own line on purpose: `local x=$(cmd)` swallows cmd's
    # exit status, so the `||` below would never see a failure.)
    local new_ble_key
    new_ble_key=$(generate_ble_api_key) || new_ble_key=""
    if [[ "${#new_ble_key}" -ne "$BLE_API_KEY_LENGTH" ]]; then
      log_warn "  Could not generate a BLE_API_KEY (python3 unavailable?) — keeping the existing value"
    else
      log_info "  Rotating weak/placeholder BLE_API_KEY"
      jq --arg key "$new_ble_key" '.BLE_API_KEY = $key' "$tmp_config" > "${tmp_config}.new" \
        && mv "${tmp_config}.new" "$tmp_config"
      updated=true
    fi
  fi

  if [[ "$updated" == "true" ]]; then
    # Same reasoning as write_config()'s backup: contains BLE_API_KEY in
    # clear, and cp-then-chmod would leave it briefly world-readable under a
    # 022 umask. install -m 600 creates it at the right mode directly.
    backup_config_file "$CONFIG_FILE"
    install -m 600 "$CONFIG_FILE" "${CONFIG_FILE}.bak"
    mv "$tmp_config" "$CONFIG_FILE"
    # mv inherits tmp_config's mode from mktemp rather than any mode we
    # declare, so it would otherwise be nondeterministic: make it explicit
    # and match write_config()'s 600 instead of depending on mktemp's default.
    chmod 600 "$CONFIG_FILE"
    # Preserve ownership for the service user
    local run_user="${SUDO_USER:-root}"
    if [[ "$run_user" != "root" ]]; then
      chown "$run_user:$run_user" "$CONFIG_FILE"
    fi
    log_ok "Config migrated successfully"
  else
    rm -f "$tmp_config"
    log_info "Config is up to date"
  fi
}
