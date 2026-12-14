"""Startup regression suite for ``remove_bloat_packages`` (bootstrap/lib/system.sh), D-04/D-10.

The camera stack is purged only when ``apt-get -s purge`` shows nothing else going with it.
Pinned here against the REAL bash function with apt-get, dpkg and apt-mark faked on PATH:

1. python3-picamera2 depends on the stack: no real purge, a warning names it.
2. A clean simulation purges exactly the installed names.
3. No ``apt-get autoremove`` ever runs (any case).
4. Nothing installed: no apt-get call; a failing simulation: no purge.

BOOTSTRAP_BLOAT_LIB_DIR points the suite at another lib dir (proves red on the old libs).
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
_LIB = Path(os.environ.get("BOOTSTRAP_BLOAT_LIB_DIR", str(_REPO / "bootstrap" / "lib")))
_BASH = shutil.which("bash")

_PRELUDE = """#!/bin/bash
set -euo pipefail
log_info() { echo "[INFO] $*"; }
log_ok() { echo "[OK] $*"; }
log_warn() { echo "[WARN] $*" >&2; }
SCRIPT_DIR="$(dirname "$LIB_DIR")"
source "$LIB_DIR/system.sh"
remove_bloat_packages
"""

_DPKG = 'for p in $INSTALLED; do [ "$p" = "${2:-}" ] && echo "ii  $p 1 arm64 x"; done; exit 0\n'
_APT_GET = (
    'echo "apt-get $*" >> "$CALLS"\n'
    'if [ "$1" = "-s" ]; then\n'
    '  [ -n "${SIM_FAIL:-}" ] && exit 100\n'
    '  echo "Reading package lists..."; echo "Building dependency tree..."\n'
    '  for p in $SIM; do echo "${SIM_VERB:-Purg} $p [1.4.2-1]"; done\n'
    "fi\nexit 0\n"
)


def _stub(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _run(tmp: Path, name: str, extra: dict[str, str]) -> tuple[str, str]:
    root = tmp / name
    bin_dir = root / "bin"
    bin_dir.mkdir(parents=True)
    _stub(bin_dir, "dpkg", _DPKG)
    _stub(bin_dir, "apt-get", _APT_GET)
    _stub(bin_dir, "apt-mark", "echo python3-picamera2\n")
    script = root / "run.sh"
    script.write_text(_PRELUDE)
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "HOME": str(root),
        "LIB_DIR": str(_LIB),
        "CALLS": str(root / "calls.log"),
        "LANG": "C",
        **extra,
    }
    assert _BASH is not None
    proc = subprocess.run(  # noqa: S603 - fixed argv, _BASH is a resolved absolute path
        [_BASH, str(script)], env=env, capture_output=True, text=True, check=False
    )
    calls = Path(env["CALLS"])
    return proc.stdout + proc.stderr, calls.read_text() if calls.exists() else ""


def run_bootstrap_bloat_tests() -> bool:
    if _BASH is None:
        print("  SKIP: bash not found")
        return True
    failures: list[str] = []
    cam = "rpicam-apps-core libcamera-ipa"
    with tempfile.TemporaryDirectory(prefix="mcapp-bloat-") as d:
        tmp = Path(d)
        out, calls = _run(tmp, "dep", {"INSTALLED": cam, "SIM": f"{cam} python3-picamera2"})
        if "apt-get purge" in calls:
            failures.append(f"purge ran although python3-picamera2 depends on it: {calls!r}")
        if "python3-picamera2" not in out or "[WARN]" not in out:
            failures.append(f"no warning naming python3-picamera2: {out!r}")
        if "autoremove" in calls:
            failures.append(f"autoremove ran in the dependent case: {calls!r}")
        out, calls = _run(tmp, "clean", {"INSTALLED": cam, "SIM": cam})
        if "apt-get purge -y -qq rpicam-apps-core libcamera-ipa" not in calls:
            failures.append(f"clean simulation did not purge the named packages: {calls!r}")
        if "autoremove" in calls:
            failures.append(f"autoremove ran in the clean case: {calls!r}")
        out, calls = _run(
            tmp,
            "dep-remv",
            {"INSTALLED": cam, "SIM": f"{cam} python3-picamera2", "SIM_VERB": "Remv"},
        )
        if "apt-get purge" in calls:
            failures.append(f"purge ran on a Remv-form simulation with a dependent: {calls!r}")
        out, calls = _run(tmp, "none", {"INSTALLED": ""})
        if calls:
            failures.append(f"apt-get called with nothing installed: {calls!r}")
        out, calls = _run(tmp, "simfail", {"INSTALLED": cam, "SIM_FAIL": "1"})
        if "apt-get purge" in calls:
            failures.append(f"purge ran after a failed simulation: {calls!r}")
    if failures:
        for f in failures:
            print(f"  FAIL: {f}")
        print(f"Bootstrap bloat tests: {len(failures)} failure(s)")
        return False
    print("Bootstrap bloat tests: all passed")
    return True


if __name__ == "__main__":
    raise SystemExit(0 if run_bootstrap_bloat_tests() else 1)
