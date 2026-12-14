"""Startup regression suite for ``configure_ssh_hardening`` on a root-only box (D-07, Q5).

Root-only = no account with uid 1000..65533 and a login shell in the passwd file. There the
drop-in must hold ``PermitRootLogin prohibit-password`` (key only) and a warning is printed;
with another login account it stays ``PermitRootLogin no``. sshd, ssh and systemctl are fakes.

BOOTSTRAP_SSH_ROOTONLY_LIB_DIR points the suite at another lib dir (proves red on old libs).
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
_LIB = Path(os.environ.get("BOOTSTRAP_SSH_ROOTONLY_LIB_DIR", str(_REPO / "bootstrap" / "lib")))
_BASH = shutil.which("bash")

_PRELUDE = """#!/bin/bash
set -euo pipefail
log_info() { echo "[INFO] $*"; }
log_ok() { echo "[OK] $*"; }
log_warn() { echo "[WARN] $*" >&2; }
SCRIPT_DIR="$(dirname "$LIB_DIR")"
source "$LIB_DIR/detect.sh"
source "$LIB_DIR/packages.sh"
source "$LIB_DIR/system.sh"
configure_ssh_hardening
"""

_ROOT = "root:x:0:0:root:/root:/bin/bash\ndaemon:x:1:1::/usr/sbin:/usr/sbin/nologin\n"
_CASES: dict[str, tuple[str, str]] = {
    "root-only": (_ROOT + "nobody:x:65534:65534::/:/usr/sbin/nologin\n", "prohibit-password"),
    "nologin-user": (_ROOT + "svc:x:1001:1001::/home/svc:/usr/sbin/nologin\n", "prohibit-password"),
    "login-user": (_ROOT + "pi:x:1000:1000::/home/pi:/bin/bash\n", "no"),
    # An empty shell field means /bin/sh: a login account.
    "empty-shell-user": (_ROOT + "pi:x:1000:1000::/home/pi:\n", "no"),
    # The last passwd line has no trailing newline and must still be read.
    "no-trailing-newline": (_ROOT + "pi:x:1000:1000::/home/pi:/bin/bash", "no"),
}


def _stub(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _run(tmp: Path, name: str, passwd: str) -> tuple[str, str]:
    root = tmp / name
    bin_dir = root / "bin"
    bin_dir.mkdir(parents=True)
    for stub in ("sshd", "systemctl", "ssh"):
        _stub(bin_dir, stub, "exit 0\n")
    (root / "passwd").write_text(passwd)
    script = root / "run.sh"
    script.write_text(_PRELUDE)
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "HOME": str(root),
        "LIB_DIR": str(_LIB),
        "LANG": "C",
        "MCAPP_PASSWD_FILE": str(root / "passwd"),
        "MCAPP_SSHD_CONF_DIR": str(root / "sshd.d"),
        "MCAPP_CONFIG_BACKUP_DIR": str(root / "backups"),
    }
    assert _BASH is not None
    proc = subprocess.run(  # noqa: S603 - fixed argv, _BASH is a resolved absolute path
        [_BASH, str(script)], env=env, capture_output=True, text=True, check=False
    )
    conf = root / "sshd.d" / "mcapp-hardening.conf"
    return proc.stdout + proc.stderr, conf.read_text() if conf.exists() else ""


def run_bootstrap_ssh_rootonly_tests() -> bool:
    if _BASH is None:
        print("  SKIP: bash not found")
        return True
    failures: list[str] = []
    with tempfile.TemporaryDirectory(prefix="mcapp-sshroot-") as d:
        for name, (passwd, want) in _CASES.items():
            out, conf = _run(Path(d), name, passwd)
            lines = conf.splitlines()
            if f"PermitRootLogin {want}" not in lines:
                got = [x for x in lines if x.startswith("PermitRootLogin")]
                failures.append(f"{name}: want PermitRootLogin {want}, drop-in has {got}")
            warned = "[WARN]" in out and "Root is the only login" in out
            if warned != (want != "no"):
                failures.append(f"{name}: warning mismatch: {out!r}")
            if want != "no" and "SSH key" not in out:
                failures.append(f"{name}: warning does not say root needs an SSH key: {out!r}")
    if failures:
        for f in failures:
            print(f"  FAIL: {f}")
        print(f"Bootstrap ssh root-only tests: {len(failures)} failure(s)")
        return False
    print("Bootstrap ssh root-only tests: all passed")
    return True


if __name__ == "__main__":
    raise SystemExit(0 if run_bootstrap_ssh_rootonly_tests() else 1)
