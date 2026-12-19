#!/bin/bash
# Fresh install of the WORKING TREE in a new OrbStack machine, through the piped
# install path, with no terminal attached (a leftover /dev/tty read must fail).
# Nothing is published: a curl shim inside the machine serves the local tarball
# instead of the GitHub release asset. Everything else (apt, uv) is really downloaded.
#
#   run.sh build            build the webapp and the tarball into $OUT
#   run.sh install          create the machine and run the installer
#   run.sh check            print services, /health and /api/station
#   run.sh delete           delete the machine created by this script
#
# Env: MACHINE (mcapp-fresh), DISTRO (debian:trixie), OUT (/tmp/mcapp-fresh-install)
set -euo pipefail

MACHINE="${MACHINE:-mcapp-fresh}"
DISTRO="${DISTRO:-debian:trixie}"
OUT="${OUT:-/tmp/mcapp-fresh-install}"
TAG="v9.9.9-dev.1"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
WEBAPP="${WEBAPP_DIR:-$(dirname "$ROOT")/webapp}"

in_machine() { orb -m "$MACHINE" -u root "$@"; }

build() {
  mkdir -p "$OUT"
  (cd "$WEBAPP" && npm run build:strict)
  echo "$TAG" > "$WEBAPP/dist/version.html"
  # release.sh publishes when run, so only its build_tarball function is used.
  local fn
  fn="$(sed -n '/^build_tarball() {/,/^}/p' "$ROOT/scripts/release.sh")"
  (
    cd "$OUT"
    PROJECT_DIR="$ROOT" WEBAPP_DIR="$WEBAPP" bash -c '
      set -euo pipefail
      log_info() { echo "$*" >&2; }; log_warn() { echo "WARN $*" >&2; }; log_error() { echo "ERROR $*" >&2; }
      _CLEANUP_TMPDIR=""; _CLEANUP_TARBALL=""
      eval "$1"
      build_tarball "$2" true
    ' _ "$fn" "$TAG"
  )
  mv "$ROOT/mcapp-${TAG}.tar.gz" "$OUT/"
  (cd "$OUT" && shasum -a 256 "mcapp-${TAG}.tar.gz" > "mcapp-${TAG}.tar.gz.sha256")
  ls -la "$OUT"
}

install() {
  if grep -qx "$MACHINE" <<< "$(orb list -q)"; then
    echo "Machine $MACHINE exists already. Run '$0 delete' first." >&2
    exit 1
  fi
  orb create "$DISTRO" "$MACHINE"
  # Raspberry Pi OS Lite ships these; a minimal machine image may not.
  in_machine bash -c 'apt-get update -qq && apt-get install -y -qq curl python3 sudo ca-certificates >/dev/null'
  in_machine mkdir -p /opt/fresh
  in_machine cp "/mnt/mac$OUT/mcapp-${TAG}.tar.gz" "/mnt/mac$OUT/mcapp-${TAG}.tar.gz.sha256" /opt/fresh/
  in_machine cp "/mnt/mac$ROOT/bootstrap/mcapp.sh" /opt/fresh/
  in_machine tee /usr/local/bin/curl >/dev/null <<'SHIM'
#!/bin/bash
# Test shim: only McApp release assets come from /opt/fresh.
args=()
for a in "$@"; do
  case "$a" in
    https://github.com/DK5EN/McApp/releases/download/*) a="file:///opt/fresh/${a##*/}" ;;
  esac
  args+=("$a")
done
exec /usr/bin/curl "${args[@]}"
SHIM
  in_machine chmod 755 /usr/local/bin/curl
  [[ "$(in_machine bash -c 'command -v curl')" == /usr/local/bin/curl ]]
  # As the normal login user through sudo, like a person does it.
  orb -m "$MACHINE" setsid -w bash -c \
    "cat /opt/fresh/mcapp.sh | sudo bash -s -- --tag $TAG" < /dev/null 2>&1 | tee "$OUT/install.log"
}

check() {
  in_machine bash -c '
    systemctl is-active mcapp caddy
    echo "config keys:"; python3 -c "import json; print(sorted(json.load(open(\"/etc/mcapp/config.json\"))))"
    /usr/bin/curl --noproxy '\''*'\'' -fsS http://127.0.0.1:2981/health; echo
    /usr/bin/curl --noproxy '\''*'\'' -fsS http://127.0.0.1:2981/api/station; echo
    hostname -I'
}

case "${1:-}" in
  build | install | check) "$1" ;;
  delete) orb delete -f "$MACHINE" ;;
  *) sed -n '2,15p' "$0"; exit 2 ;;
esac
