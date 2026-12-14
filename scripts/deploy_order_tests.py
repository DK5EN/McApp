"""Regression suite for ``bootstrap/lib/deploy.sh`` ordering and checksum rules.

D-02: the served webapp must be replaced only after ``uv sync`` succeeded.
D-09: a release download whose ``.sha256`` cannot be fetched must fail and
leave the slot untouched.

Functions are extracted by name and driven under bash with stubs and fakes on
PATH inside a temp root; nothing touches /var/www or the network.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

_BASH = shutil.which("bash")
_DEPLOY_SH = Path(__file__).resolve().parent.parent / "bootstrap" / "lib" / "deploy.sh"

_STUBS = """set -eo pipefail
log_info() { :; }
log_ok() { :; }
log_warn() { :; }
log_error() { printf 'ERR %s\\n' "$*" >&2; }
"""

_APP_DRIVER = (
    _STUBS
    + """
init_slot_layout() { :; }
get_installed_mcapp_version() { echo old; }
resolve_target_version() { echo v2; }
get_active_slot() { echo 0; }
slot_recorded_version() { echo v1; }
get_target_slot() { echo 1; }
snapshot_etc_files() { :; }
deploy_release() { mkdir -p "$3"; echo new > "$3/pyproject.toml"; }
deploy_webapp() { echo new > "$SERVED/version.html"; }
setup_python_env() {
  uv sync && mkdir -p "$1/.venv/bin" && : > "$1/.venv/bin/mcapp" && chmod +x "$1/.venv/bin/mcapp"
}
migrate_config() { :; }
deploy_shell_aliases() { :; }
write_slot_meta() { :; }
swap_current_symlink() { :; }
SLOTS_DIR="$ROOT/slots"
{function}
deploy_app false false "" v2
"""
)

_DL_DRIVER = (
    _STUBS
    + """
GITHUB_REPO=x/y
{function}
download_and_install_release v9 "$SLOT"
"""
)


def _extract(name: str) -> str:
    src = _DEPLOY_SH.read_text()
    m = re.search(rf"^{re.escape(name)}\(\) \{{\n.*?^\}}$", src, re.MULTILINE | re.DOTALL)
    if m is None:
        raise AssertionError(f"deploy.sh no longer defines `{name}()`")
    return m.group(0)


def _fake(bindir: Path, name: str, body: str) -> None:
    bindir.mkdir(exist_ok=True)
    f = bindir / name
    f.write_text("#!/bin/sh\n" + body)
    f.chmod(0o755)


def _run(
    driver: str, root: Path, bindir: Path, args: list[str] | None = None, **env: str
) -> subprocess.CompletedProcess[str]:
    assert _BASH is not None
    full = {"PATH": f"{bindir}:{os.environ['PATH']}", "ROOT": str(root), "HOME": str(root), **env}
    return subprocess.run(  # noqa: S603  # fixed bash path, temp-root fakes
        [_BASH, "-c", driver, "bash", *(args or [])],
        env=full,
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )


def _case_uv_fail_keeps_served_version() -> bool:
    ok = True
    for uv_rc, expect in ((2, "old"), (0, "new")):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            served = root / "served"
            served.mkdir()
            (served / "version.html").write_text("old\n")
            (root / "slots" / "slot-0").mkdir(parents=True)
            _fake(root / "bin", "uv", f"exit {uv_rc}\n")
            drv = _APP_DRIVER.replace("{function}", _extract("deploy_app"))
            _run(drv, root, root / "bin", SERVED=str(served))
            got = (served / "version.html").read_text().strip()
            if got != expect:
                print(f"FAIL: uv rc={uv_rc}: served version.html is {got!r}, want {expect!r}")
                ok = False
    return ok


def _case_missing_sha256_fails_closed() -> bool:
    ok = True
    for name, curl_body in (
        ("sha256 unfetchable", 'case "$*" in *.sha256*) exit 22;; esac\necho data > "$2"\n'),
        (
            "sha256 mismatch",
            'case "$*" in *.sha256*) echo 0000 x > "$2";; *) echo data > "$2";; esac\n',
        ),
    ):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            slot = root / "slot"
            slot.mkdir()
            (slot / "keep.txt").write_text("x")
            _fake(
                root / "bin",
                "curl",
                'while [ "$1" != "-o" ]; do shift; done\nshift\n'
                + curl_body.replace('"$2"', '"$1"'),
            )
            _fake(root / "bin", "sha256sum", "exit 1\n")
            drv = _DL_DRIVER.replace("{function}", _extract("download_and_install_release"))
            r = _run(drv, root, root / "bin", SLOT=str(slot))
            if r.returncode == 0 or not (slot / "keep.txt").exists():
                print(f"FAIL: {name}: rc={r.returncode}, slot kept={(slot / 'keep.txt').exists()}")
                ok = False
    return ok


def run_deploy_order_tests() -> bool:
    results = [_case_uv_fail_keeps_served_version(), _case_missing_sha256_fails_closed()]
    print("deploy_order_tests:", "PASS" if all(results) else "FAIL")
    return all(results)


if __name__ == "__main__":
    raise SystemExit(0 if run_deploy_order_tests() else 1)
