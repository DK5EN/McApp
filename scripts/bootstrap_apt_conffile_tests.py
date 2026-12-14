"""Regression suite for D-05: install_apt_deps must pass dpkg conffile options.

Drives the REAL install_apt_deps() from bootstrap/lib/packages.sh with fake
apt-get / systemd-run on PATH that record argv. Both apt-get calls (upgrade and
install) must carry --force-confdef and --force-confold, through the
systemd-run path and the inline path.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_PACKAGES = _ROOT / "bootstrap" / "lib" / "packages.sh"
_OPTS = ["-o", "Dpkg::Options::=--force-confdef", "-o", "Dpkg::Options::=--force-confold"]

_DRIVER = r"""
set -u
log_info() { :; }; log_ok() { :; }; log_error() { :; }; log_warn() { :; }
source "$PKG"
wait_for_apt_lock() { :; }; ensure_apt_swap() { :; }; remove_apt_swap() { :; }
snapshot_link_state() { :; }; hold_network_packages() { :; }
unhold_network_packages() { :; }; configure_locale() { :; }
install_apt_deps
"""


def _run(mode: str, tmp: Path) -> list[list[str]]:
    bindir = tmp / "bin"
    bindir.mkdir()
    rec = tmp / "argv.log"
    # Records "<tool>\t<args joined by US>" per call.
    body = (
        '#!/bin/bash\nprintf "%s" "$(basename "$0")" >> "$REC"\n'
        'for a in "$@"; do printf "\\x1f%s" "$a" >> "$REC"; done\n'
        'printf "\\n" >> "$REC"\nexit 0\n'
    )
    names = ["apt-get", "systemd-run"] if mode == "systemd" else ["apt-get"]
    for n in names:
        f = bindir / n
        f.write_text(body)
        f.chmod(0o755)
    runtime = tmp / "run"
    runtime.mkdir()
    env = {
        **os.environ,
        "PATH": f"{bindir}:/usr/bin:/bin",
        "REC": str(rec),
        "PKG": str(_PACKAGES),
        "MCAPP_BOOTSTRAP_LOG": str(tmp / "b.log"),
        "MCAPP_SYSTEMD_RUNTIME_DIR": str(runtime if mode == "systemd" else tmp / "absent"),
    }
    subprocess.run(  # noqa: S603 - fixed argv, absolute bash
        ["/bin/bash", "-c", _DRIVER], env=env, check=False, capture_output=True
    )
    if not rec.exists():
        return []
    return [ln.split("\x1f") for ln in rec.read_text().splitlines()]


def _check(mode: str) -> bool:
    ok = True
    with tempfile.TemporaryDirectory() as t:
        calls = _run(mode, Path(t))
    # In systemd mode the apt command is an argument of systemd-run.
    apt = []
    for c in calls:
        if c[0] == "apt-get":
            apt.append(c[1:])
        elif c[0] == "systemd-run" and "apt-get" in c:
            apt.append(c[c.index("apt-get") + 1 :])
    for verb in ("upgrade", "install"):
        match = [a for a in apt if a and a[0] == verb]
        if not match:
            print(f"FAIL [{mode}] no apt-get {verb} call seen: {calls}")
            ok = False
            continue
        args = match[0]
        for i in range(0, len(_OPTS), 2):
            pair = _OPTS[i : i + 2]
            if not any(args[j : j + 2] == pair for j in range(len(args))):
                print(f"FAIL [{mode}] apt-get {verb} lacks {pair[1]}: {args}")
                ok = False
    return ok


def run_bootstrap_apt_conffile_tests() -> bool:
    results = [_check("systemd"), _check("inline")]
    ok = all(results)
    print("bootstrap_apt_conffile_tests:", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    sys.exit(0 if run_bootstrap_apt_conffile_tests() else 1)
