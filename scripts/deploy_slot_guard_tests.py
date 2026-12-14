"""Regression suite for D-03 (foreign UDP 1799 listener) and D-08 (slot without venv).

D-03: ``free_udp_1799`` (bootstrap/lib/port_guard.sh) kills only a listener running
from the slot tree or the old install dir, and warns about any other one.
D-08: a slot without ``.venv/bin/mcapp`` is refused by the update runner, blocked in
``SSEManager._slot_blocked_reason`` and never recorded as good by ``write_slot_meta``.

bash runs with stubs for ss/systemctl/kill on a temp PATH and a fake /proc tree
(MCAPP_PROC_ROOT); nothing real is signalled.
"""

from __future__ import annotations

import importlib.util
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

_BASH = shutil.which("bash")
_REPO = Path(__file__).resolve().parent.parent
_LIB = _REPO / "bootstrap" / "lib"

_DRIVER = """set -eo pipefail
log_info() { echo "INFO $*"; }
log_warn() { echo "WARN $*"; }
get_real_home() { echo "$HOME"; }
sleep() { :; }
kill() { echo "$@" >> "$ROOT/kills"; }
SLOTS_DIR="$HOME/mcapp-slots"
source "$LIB/port_guard.sh"
free_udp_1799
echo REACHED
"""


def _fake(bindir: Path, name: str, body: str) -> None:
    bindir.mkdir(exist_ok=True)
    f = bindir / name
    f.write_text("#!/bin/sh\n" + body)
    f.chmod(0o755)


_SS_1799 = "echo 'UNCONN 0 0 0.0.0.0:1799 0.0.0.0:* users:((\"x\",pid=4242,fd=3))'\n"


def _run_guard(
    root: Path,
    exe: str,
    cmdline: str,
    cgroup: str,
    *,
    ss_body: str = _SS_1799,
) -> tuple[str, str]:
    """Return (stdout, kill log) for a listener with the given identity.

    An empty ``exe`` creates no /proc entry (a listener that vanished after ss).
    """
    assert _BASH is not None
    if exe:
        proc = root / "proc" / "4242"
        proc.mkdir(parents=True)
        (proc / "exe").symlink_to(exe)
        (proc / "cmdline").write_bytes(cmdline.replace(" ", "\0").encode())
        (proc / "cgroup").write_text(cgroup)
    (root / "proc").mkdir(exist_ok=True)
    bindir = root / "bin"
    _fake(bindir, "ss", ss_body)
    _fake(bindir, "systemctl", "exit 1\n")
    env = {
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "HOME": str(root),
        "LIB": str(_LIB),
        "ROOT": str(root),
        "MCAPP_PROC_ROOT": str(root / "proc"),
    }
    r = subprocess.run(  # noqa: S603  # fixed bash path, temp-root fakes
        [_BASH, "-c", _DRIVER], env=env, cwd=root, capture_output=True, text=True, check=False
    )
    kills = root / "kills"
    return r.stdout + r.stderr, kills.read_text() if kills.exists() else ""


def _case_foreign_not_killed() -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        out, kills = _run_guard(
            Path(tmp), "/usr/bin/python3", "/usr/bin/python3 /opt/other/app.py",
            "0::/system.slice/otherapp.service\n",
        )  # fmt: skip
    ok = not kills and all(t in out for t in ("WARN", "4242", "otherapp.service", "/opt/other"))
    if not ok:
        print(f"FAIL: foreign listener: kills={kills!r} out={out!r}")
    return ok


def _case_stale_slot_killed() -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        slot = f"{tmp}/mcapp-slots/slot-1/.venv/bin"
        out, kills = _run_guard(
            Path(tmp), "/usr/bin/python3", f"/usr/bin/python3 {slot}/mcapp", "0::/user.slice\n"
        )
    ok = kills.strip() == "4242"
    if not ok:
        print(f"FAIL: stale slot process: kills={kills!r} out={out!r}")
    return ok


def _case_own_unit_not_killed() -> bool:
    """A listener in mcapp.service is left to the service restart, even from a slot path."""
    with tempfile.TemporaryDirectory() as tmp:
        slot = f"{tmp}/mcapp-slots/slot-1/.venv/bin"
        out, kills = _run_guard(
            Path(tmp), f"{slot}/python3", f"{slot}/python3 {slot}/mcapp",
            "0::/system.slice/mcapp.service\n",
        )  # fmt: skip
    ok = not kills and "REACHED" in out
    if not ok:
        print(f"FAIL: own unit listener: kills={kills!r} out={out!r}")
    return ok


def _case_no_listener_continues() -> bool:
    """Nothing on UDP 1799 (grep finds no match): returns 0 under errexit + pipefail."""
    with tempfile.TemporaryDirectory() as tmp:
        out, kills = _run_guard(
            Path(tmp), "", "", "",
            ss_body="echo 'UNCONN 0 0 0.0.0.0:5353 0.0.0.0:* users:((\"x\",pid=1,fd=3))'\n",
        )  # fmt: skip
    ok = not kills and "REACHED" in out
    if not ok:
        print(f"FAIL: no listener: kills={kills!r} out={out!r}")
    return ok


def _case_vanished_listener_continues() -> bool:
    """ss names a pid whose /proc entry is gone: no abort, nothing killed."""
    with tempfile.TemporaryDirectory() as tmp:
        out, kills = _run_guard(Path(tmp), "", "", "")
    ok = not kills and "REACHED" in out
    if not ok:
        print(f"FAIL: vanished listener: kills={kills!r} out={out!r}")
    return ok


def _target_slot(tmp: str, active: int, slots: dict[int, tuple[bool, str | None]]) -> str:
    """Run get_target_slot against a temp tree; slots maps id -> (has_venv, deployed_at/None)."""
    assert _BASH is not None
    import re

    src = (_LIB / "deploy.sh").read_text()
    fns = ""
    for name in ("get_active_slot", "get_target_slot"):
        m = re.search(rf"^{name}\(\) \{{\n.*?^\}}$", src, re.MULTILINE | re.DOTALL)
        assert m is not None, name
        fns += m.group(0) + "\n"
    root = Path(tmp)
    (root / "meta").mkdir()
    (root / "slots").mkdir()
    (root / "slots" / "current").symlink_to(f"slot-{active}")
    for i, (venv, stamp) in slots.items():
        if venv:
            exe = root / f"slots/slot-{i}/.venv/bin/mcapp"
            exe.parent.mkdir(parents=True)
            exe.write_text("#!/bin/sh\n")
            exe.chmod(0o755)
        if stamp is not None:
            (root / f"meta/slot-{i}.json").write_text(
                f'{{"version": "v{i}", "deployed_at": "{stamp}"}}'
            )
    drv = f'META_DIR="$ROOT/meta"; SLOTS_DIR="$ROOT/slots"\n{fns}get_target_slot\n'
    r = subprocess.run(  # noqa: S603  # fixed bash path, temp root
        [_BASH, "-c", drv], env={**os.environ, "ROOT": tmp}, cwd=root, capture_output=True,
        text=True, check=False,
    )  # fmt: skip
    return r.stdout.strip()


def _case_target_slot_never_active() -> bool:
    """The active slot is never the target, even when it is the oldest of three full slots."""
    ok = True
    for active in (0, 1, 2):
        with tempfile.TemporaryDirectory() as tmp:
            stamps = {i: (True, "2026-01-01T00:00:00Z" if i == active else "2026-06-01T00:00:00Z")
                      for i in range(3)}  # fmt: skip
            got = _target_slot(tmp, active, stamps)
        if got == str(active) or got not in {"0", "1", "2"}:
            print(f"FAIL: active={active} got target {got!r}")
            ok = False
    return ok


def _case_target_slot_venvless_is_empty() -> bool:
    """A slot with meta but no .venv/bin/mcapp is reusable ahead of a complete older one."""
    with tempfile.TemporaryDirectory() as tmp:
        got = _target_slot(
            tmp, 0,
            {0: (True, "2026-06-01T00:00:00Z"), 1: (True, "2026-01-01T00:00:00Z"),
             2: (False, "2026-09-01T00:00:00Z")},
        )  # fmt: skip
    ok = got == "2"
    if not ok:
        print(f"FAIL: venv-less slot 2 should be target, got {got!r}")
    return ok


def _case_meta_not_good_without_venv() -> bool:
    assert _BASH is not None
    src = (_LIB / "deploy.sh").read_text()
    import re

    m = re.search(r"^write_slot_meta\(\) \{\n.*?^SLOTEOF\n\}$", src, re.MULTILINE | re.DOTALL)
    if m is None:
        print("FAIL: write_slot_meta not found")
        return False
    ok = True
    for venv, want in ((False, "incomplete"), (True, "active")):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "meta").mkdir()
            if venv:
                (root / "slots/slot-1/.venv/bin").mkdir(parents=True)
                (root / "slots/slot-1/.venv/bin/mcapp").write_text("#!/bin/sh\n")
                (root / "slots/slot-1/.venv/bin/mcapp").chmod(0o755)
            drv = f'META_DIR="$ROOT/meta"; SLOTS_DIR="$ROOT/slots"\n{m.group(0)}\n'
            drv += "write_slot_meta 1 v1 active\n"
            subprocess.run(  # noqa: S603  # fixed bash path, temp root
                [_BASH, "-c", drv], env={**os.environ, "ROOT": tmp}, cwd=root, check=False
            )
            text = (root / "meta/slot-1.json").read_text()
            if f'"status": "{want}"' not in text:
                print(f"FAIL: venv={venv}: meta {text!r}, want status {want}")
                ok = False
    return ok


def _case_runner_and_sse_refuse() -> bool:
    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        slot = root / "slot-1"
        slot.mkdir()
        (slot / "pyproject.toml").write_text("")
        spec = importlib.util.spec_from_file_location(
            "update_runner_t", _REPO / "scripts" / "update-runner.py"
        )
        assert spec is not None
        assert spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        sys.modules["update_runner_t"] = mod
        spec.loader.exec_module(mod)
        mod.SLOTS_DIR = root
        mod.get_slot_meta = lambda _s: {"version": "v1"}
        mod.slot_schema_version = lambda _s: 50
        mod.db_schema_version = lambda: 50
        sys.path.insert(0, str(_REPO / "src"))
        from mcapp.sse_handler import SSEManager

        for with_venv in (False, True):
            if with_venv:
                (slot / ".venv" / "bin").mkdir(parents=True)
                (slot / ".venv" / "bin" / "mcapp").write_text("")
            runner = mod._validate_activation_target(1, 0)
            sse = SSEManager._slot_blocked_reason(1, 50, 50, pathlib.Path(slot))
            if (runner is None) != with_venv or (sse is None) != with_venv:
                print(f"FAIL: venv={with_venv}: runner={runner!r} sse={sse!r}")
                ok = False
    return ok


def _load_runner(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, _REPO / "scripts" / "update-runner.py")
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _case_rollback_skips_venvless() -> bool:
    """E-16: a newer venv-less slot is not a rollback candidate; the older good one is."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for i, venv in ((0, True), (1, False)):
            (root / f"slot-{i}").mkdir()
            if venv:
                (root / f"slot-{i}/pyproject.toml").write_text("")
                (root / f"slot-{i}/.venv/bin").mkdir(parents=True)
                (root / f"slot-{i}/.venv/bin/mcapp").write_text("")
        mod = _load_runner("update_runner_e16")
        mod.SLOTS_DIR = root
        mod.get_active_slot = lambda: 2
        stamps = {0: "2026-01-01", 1: "2026-06-01", 2: "2026-07-01"}
        mod.get_slot_meta = lambda i: {"version": f"v{i}", "deployed_at": stamps[i]}
        mod.slot_schema_version = lambda _s: 50
        mod.db_schema_version = lambda: 50
        got = mod.get_rollback_slot()
        reason = mod.slot_block_reason(1)
    ok = got == 0 and reason is not None and "mcapp" in reason
    if not ok:
        print(f"FAIL: rollback picked {got!r}, venv-less block reason {reason!r}")
    return ok


def _deploy_app_run(venv: bool) -> tuple[int, str]:
    """Run deploy_app with every step stubbed; return (rc, log of the later steps)."""
    assert _BASH is not None
    import re

    src = (_LIB / "deploy.sh").read_text()
    m = re.search(r"^deploy_app\(\) \{\n.*?^\}$", src, re.MULTILINE | re.DOTALL)
    assert m is not None
    with tempfile.TemporaryDirectory() as tmp:
        mk = (
            "mkdir -p $1/.venv/bin; : > $1/.venv/bin/mcapp; chmod 755 $1/.venv/bin/mcapp"
            if venv
            else ":"
        )
        drv = f"""set -eo pipefail
log_info() {{ :; }}; log_warn() {{ :; }}; log_error() {{ echo "ERR $*"; }}
SLOTS_DIR="$ROOT/slots"; export MCAPP_OLD_VERSION=""
init_slot_layout() {{ :; }}; get_installed_mcapp_version() {{ echo v0; }}
resolve_target_version() {{ echo v9; }}; get_active_slot() {{ echo 0; }}
slot_recorded_version() {{ echo v0; }}; get_target_slot() {{ echo 1; }}
snapshot_etc_files() {{ :; }}; migrate_config() {{ :; }}; deploy_shell_aliases() {{ :; }}
deploy_release() {{ mkdir -p "$3"; : > "$3/pyproject.toml"; }}
setup_python_env() {{ {mk}; }}
deploy_webapp() {{ echo webapp >> "$ROOT/log"; }}
write_slot_meta() {{ echo meta >> "$ROOT/log"; }}
swap_current_symlink() {{ echo swap >> "$ROOT/log"; }}
{m.group(0)}
rc=0; deploy_app v9 || rc=$?
echo "rc=$rc"
"""
        r = subprocess.run(  # noqa: S603  # fixed bash path, temp root
            [_BASH, "-c", drv], env={**os.environ, "ROOT": tmp}, cwd=tmp, capture_output=True,
            text=True, check=False,
        )  # fmt: skip
        log = Path(tmp, "log").read_text() if Path(tmp, "log").exists() else ""
        rc = int(r.stdout.rsplit("rc=", 1)[1].split()[0]) if "rc=" in r.stdout else -1
        return rc, log + r.stdout


def _case_deploy_requires_venv() -> bool:
    """E-15: no .venv/bin/mcapp after the env setup -> rc 1, webapp/meta/swap never run."""
    rc, out = _deploy_app_run(venv=False)
    ok = rc == 1 and "webapp" not in out and "swap" not in out and "meta" not in out
    rc2, out2 = _deploy_app_run(venv=True)
    ok2 = rc2 == 0 and "swap" in out2
    if not (ok and ok2):
        print(f"FAIL: no-venv rc={rc} out={out!r}; venv rc={rc2} out={out2!r}")
    return ok and ok2


def run_deploy_slot_guard_tests() -> bool:
    results = [
        _case_foreign_not_killed(),
        _case_stale_slot_killed(),
        _case_own_unit_not_killed(),
        _case_no_listener_continues(),
        _case_vanished_listener_continues(),
        _case_target_slot_never_active(),
        _case_target_slot_venvless_is_empty(),
        _case_meta_not_good_without_venv(),
        _case_runner_and_sse_refuse(),
        _case_rollback_skips_venvless(),
        _case_deploy_requires_venv(),
    ]
    print("deploy_slot_guard_tests:", "PASS" if all(results) else "FAIL")
    return all(results)


if __name__ == "__main__":
    raise SystemExit(0 if run_deploy_slot_guard_tests() else 1)
