"""Startup regression suite for the browser-setup installer (wave 1c).

Pinned against the REAL bash functions of bootstrap/mcapp.sh and bootstrap/lib/*.sh, fakes on PATH,
temp HOME, no network:

1. ``check_install_requirements``: Debian older than 12 and under 2 GB free on / or /var/tmp are
   refused on a fresh install (exit 1, one sentence plus the next step, nothing written). Debian 12
   and 13, a missing or non-numeric VERSION_ID, a missing os-release, a failing df and an existing
   install pass. In ``main()`` it sits after ``check_userland_arch`` and before the log starts.
2. ``collect_config`` asks nothing: fresh writes only DB_PATH, the three retention keys and
   BLE_API_KEY (0600, with and without jq or python3, any umask); incomplete removes only the
   placeholder keys and keeps TLS and console keys; afterwards the state is "upgrade".
3. ``--reconfigure`` leaves the config byte-identical, exits 0 and names Settings in the browser.
4. No ``/dev/tty`` read and no ``prompt_`` function remains in mcapp.sh and its libs.

BOOTSTRAP_PREFLIGHT_MCAPP_SH and BOOTSTRAP_PREFLIGHT_LIB_DIR point the suite at older copies
(proves red on the old files).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

import bootstrap_pinning_tests as _pin

_BASH = shutil.which("bash")
_OVERRIDE = os.environ.get("BOOTSTRAP_PREFLIGHT_MCAPP_SH")
if _OVERRIDE:
    _pin._MCAPP_SH = Path(_OVERRIDE)
_LIB = Path(os.environ.get("BOOTSTRAP_PREFLIGHT_LIB_DIR") or _pin._MCAPP_SH.parent / "lib")

_FRESH_KEYS = {"DB_PATH", "PRUNE_HOURS", "PRUNE_HOURS_POS", "PRUNE_HOURS_ACK", "BLE_API_KEY"}
_PLACEHOLDER = "DK0XXX-99"
_INCOMPLETE: dict[str, object] = {
    "CALL_SIGN": _PLACEHOLDER,
    "UDP_TARGET": f"{_PLACEHOLDER}.local",
    "MESHCOM_IOT_TARGET": f"{_PLACEHOLDER}.local",
    "LAT": 48.2,
    "LONG": 16.4,
    "STAT_NAME": "Wien",
    "USER_INFO_TEXT": 'My "Node" in München',
    "TLS_ENABLED": True,
    "TLS_HOSTNAME": "mcapp.example.org",
    "CONSOLE_PORT": 2990,
    "BLE_API_KEY": "Ab3!Cd4@Ef5#Gh6z",
    "DB_PATH": "/var/lib/mcapp/messages.db",
    "PRUNE_HOURS": 720,
}


def _exe(path: Path, body: str) -> None:
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _run_bash(script: Path, env: dict[str, str]) -> tuple[int, str]:
    assert _BASH is not None
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv, _BASH is a resolved absolute path
            [_BASH, str(script)], env=env, capture_output=True, text=True, timeout=20, check=False
        )
    except subprocess.TimeoutExpired:
        return 124, "TIMEOUT (a prompt waiting for input?)"
    return proc.returncode, proc.stdout + proc.stderr


def _listing(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*")}


# ---- 1. preflight -------------------------------------------------------------------------


def _preflight(  # noqa: PLR0913 - keyword-only scenario knobs
    tmp: Path,
    name: str,
    *,
    os_release: str | None,
    root_kb: str = "9000000",
    tmp_kb: str = "9000000",
    config: bool = False,
) -> tuple[int, str, set[str]]:
    root = tmp / name
    bin_dir = root / "bin"
    bin_dir.mkdir(parents=True)
    _exe(
        bin_dir / "df",
        'dir="${@: -1}"\n'
        'if [ "$dir" = / ]; then kb="$KB_ROOT"; else kb="$KB_TMP"; fi\n'
        '[ "$kb" = FAIL ] && exit 1\n'
        'echo "Filesystem 1024-blocks Used Available Capacity Mounted"\n'
        'echo "fs 9999999 1 $kb 1% $dir"\n',
    )
    etc = root / "etc"
    etc.mkdir()
    cfg = etc / "config.json"
    if config:
        cfg.write_text("{}")
    rel = root / "os-release"
    if os_release is not None:
        rel.write_text(os_release)
    src = _pin._prepared_mcapp_sh(root, config_file=cfg)
    script = root / "run.sh"
    script.write_text(
        # Plain call under the installer's own errexit: `|| rc=$?` would switch it off and
        # hide a silent abort on a missing os-release or a failing df.
        f'set -eo pipefail\nsource "{src}"\nQUIET=true\ncheck_install_requirements\necho "RC=0"\n'
    )
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "HOME": str(root),
        "LANG": "C",
        "KB_ROOT": root_kb,
        "KB_TMP": tmp_kb,
        "MCAPP_OS_RELEASE": str(rel),
    }
    before = _listing(root)
    rc, out = _run_bash(script, env)
    rc = int(out.split("RC=")[1].split()[0]) if "RC=" in out else rc
    return rc, out, _listing(root) - before


def _preflight_cases(tmp: Path, failures: list[str]) -> None:
    def expect(name: str, want_rc: int, *, needle: str = "", **kw: object) -> None:
        rc, out, written = _preflight(tmp, name, **kw)  # type: ignore[arg-type]
        if rc != want_rc or (needle and needle not in out) or (want_rc == 0 and "ERROR" in out):
            failures.append(f"{name}: rc {rc}, want {want_rc} {needle!r}: {out!r}")
        if written:
            failures.append(f"{name} wrote {sorted(written)}")

    expect("debian11", 1, needle="Debian 11", os_release='VERSION_ID="11"\n')
    expect("debian11-next", 1, needle="Raspberry Pi OS Lite", os_release='VERSION_ID="11"\n')
    expect("debian9-dotted", 1, needle="Debian 9", os_release="VERSION_ID=9.13\n")
    expect("debian12", 0, os_release='VERSION_ID="12"\n')
    expect("debian13", 0, os_release='VERSION_ID="13"\n')
    expect("sid-no-version", 0, os_release="ID=debian\nPRETTY_NAME=sid\n")
    expect("sid-text-version", 0, os_release='VERSION_ID="sid"\n')
    expect("no-os-release", 0, os_release=None)
    expect(
        "low-root", 1, needle="MB are free on /", os_release='VERSION_ID="13"\n', root_kb="1500000"
    )
    vartmp = "/var/" + "tmp"  # the path is only matched in the refusal text
    expect("low-vartmp", 1, needle=vartmp, os_release='VERSION_ID="13"\n', tmp_kb="1500000")
    expect("df-fails", 0, os_release='VERSION_ID="13"\n', root_kb="FAIL", tmp_kb="FAIL")
    expect("exact-2gb", 0, os_release='VERSION_ID="13"\n', root_kb="2097152", tmp_kb="2097152")
    expect("existing-old", 0, os_release='VERSION_ID="11"\n', config=True, root_kb="10")


def _order_cases(failures: list[str]) -> None:
    text = _pin._MCAPP_SH.read_text(encoding="utf-8")
    main_body = text[text.index("\nmain() {") :]
    names = ("require_root", "check_userland_arch", "check_install_requirements")
    pos = [main_body.find(f"\n  {n}\n") for n in names]
    log_pos = main_body.find("\n  start_bootstrap_log\n")
    if not (0 <= pos[0] < pos[1] < pos[2] < log_pos):
        failures.append(f"main() order wrong (root, arch, preflight, log): {pos} {log_pos}")


# ---- 2. collect_config ----------------------------------------------------------------------

_CONFIG_HARNESS = """
set -eo pipefail
log_info() { :; }
log_ok() { :; }
log_warn() { echo "WARN $*" >&2; }
log_error() { echo "ERROR $*" >&2; }
umask "$UMASK"
CONFIG_DIR="$ETC"
CONFIG_FILE="$ETC/config.json"
source "$LIB/detect.sh"
source "$LIB/config.sh"
backup_config_file() { mkdir -p "$BACKUPS"; cp "$1" "$BACKUPS/$(basename "$1").copy"; }
needs_migration() { return 1; }
state_before=$(detect_install_state)
rc=0
# In a subshell with errexit live, as main() calls it; `|| RC=$?` would switch errexit off.
set +e
(set -e; collect_config "$STATE")
rc=$?
set -e
echo "RC=$rc"
echo "BEFORE=$state_before"
echo "AFTER=$(detect_install_state)"
config_has_template_values && echo "TEMPLATE=yes" || echo "TEMPLATE=no"
"""


def _config_run(  # noqa: PLR0913 - keyword-only scenario knobs
    tmp: Path,
    name: str,
    state: str,
    *,
    initial: dict[str, object] | None = None,
    tools: tuple[str, ...] = ("jq", "python3"),
    umask: str = "022",
    python_fails: bool = False,
) -> dict[str, object]:
    root = tmp / name
    etc = root / "etc"
    etc.mkdir(parents=True)
    cfg = etc / "config.json"
    if initial is not None:
        cfg.write_text(json.dumps(initial, indent=2), encoding="utf-8")
        cfg.chmod(0o644)
    common: tuple[str, ...] = (
        "mktemp",
        "mkdir",
        "cat",
        "mv",
        "chmod",
        "install",
        "head",
        "tr",
        "dirname",
    )
    common += ("rm", "cp", "basename", "grep", "chown", "id", "date")
    bin_dir = Path(_pin._minimal_path(root, common + tuple(t for t in tools if t != "python3")))
    if python_fails:
        _exe(bin_dir / "python3", "exit 1\n")
    elif "python3" in tools:
        (bin_dir / "python3").symlink_to(shutil.which("python3") or "python3")
    script = root / "run.sh"
    script.write_text(_CONFIG_HARNESS)
    env = {
        "PATH": str(bin_dir),
        "HOME": str(root),
        "TMPDIR": str(root),
        "LANG": "C",
        "ETC": str(etc),
        "LIB": str(_LIB),
        "STATE": state,
        "UMASK": umask,
        "BACKUPS": str(root / "backups"),
    }
    rc, out = _run_bash(script, env)
    kv = dict(re.findall(r"^([A-Z]+)=(.*)$", out, flags=re.MULTILINE))
    result: dict[str, object] = {"out": out, "script_rc": rc, "cfg": cfg, "root": root, **kv}
    result["data"] = json.loads(cfg.read_text()) if cfg.is_file() else None
    result["mode"] = stat.S_IMODE(cfg.stat().st_mode) if cfg.is_file() else None
    return result


def _fresh_cases(tmp: Path, failures: list[str]) -> None:
    for label, tools, umask in (
        ("jq+py", ("jq", "python3"), "022"),
        ("nojq", ("python3",), "000"),
        ("nopython", ("jq",), "077"),
        ("bare", (), "022"),
    ):
        r = _config_run(tmp, f"fresh-{label}", "fresh", tools=tools, umask=umask)
        data = r["data"]
        if r.get("RC") != "0" or not isinstance(data, dict):
            failures.append(f"fresh {label}: rc {r.get('RC')}: {r['out']!r}")
            continue
        if set(data) != _FRESH_KEYS:
            failures.append(f"fresh {label}: keys {sorted(data)}")
        key = str(data.get("BLE_API_KEY", ""))
        if len(key) != 16:
            failures.append(f"fresh {label}: BLE_API_KEY length {len(key)}")
        if r["mode"] != 0o600:
            failures.append(f"fresh {label}: mode {oct(int(str(r['mode'])))}")
        if r.get("BEFORE") != "fresh" or r.get("AFTER") != "upgrade":
            failures.append(f"fresh {label}: state {r.get('BEFORE')} -> {r.get('AFTER')}")
    # python3 present but failing: no file, never an empty key
    r = _config_run(tmp, "fresh-pyfail", "fresh", python_fails=True)
    if r.get("RC") == "0" or r["data"] is not None or "ERROR" not in str(r["out"]):
        failures.append(f"fresh with failing python3 must stop and write nothing: {r['out']!r}")


def _incomplete_cases(tmp: Path, failures: list[str]) -> None:
    for label, tools in (("jq", ("jq", "python3")), ("py", ("python3",))):
        r = _config_run(tmp, f"inc-{label}", "incomplete", initial=_INCOMPLETE, tools=tools)
        data = r["data"]
        if r.get("RC") != "0" or not isinstance(data, dict):
            failures.append(f"incomplete {label}: rc {r.get('RC')}: {r['out']!r}")
            continue
        want = {
            k: v
            for k, v in _INCOMPLETE.items()
            if k not in {"CALL_SIGN", "UDP_TARGET", "MESHCOM_IOT_TARGET"}
        }
        if data != want:
            failures.append(f"incomplete {label}: kept {data}, want {want}")
        if r["mode"] != 0o600:
            failures.append(f"incomplete {label}: mode {oct(int(str(r['mode'])))}")
        if (
            r.get("BEFORE") != "incomplete"
            or r.get("AFTER") != "upgrade"
            or r.get("TEMPLATE") != "no"
        ):
            failures.append(f"incomplete {label}: {r.get('BEFORE')} -> {r.get('AFTER')}")
        copy = Path(str(r["root"])) / "backups" / "config.json.copy"
        if not copy.is_file() or json.loads(copy.read_text()) != _INCOMPLETE:
            failures.append(f"incomplete {label}: no backup of the original")
    # neither jq nor python3: refuse, leave the file alone
    r = _config_run(tmp, "inc-bare", "incomplete", initial=_INCOMPLETE, tools=())
    if r.get("RC") == "0" or r["data"] != _INCOMPLETE:
        failures.append(
            f"incomplete without jq and python3 must refuse and keep the file: {r['out']!r}"
        )
    # a state that is already fine is left byte-identical
    r = _config_run(tmp, "upgrade", "upgrade", initial={"CALL_SIGN": "DK5EN", "X": 1})
    if r["data"] != {"CALL_SIGN": "DK5EN", "X": 1} or r.get("RC") != "0":
        failures.append(f"upgrade state changed the config: {r['out']!r}")


# ---- 3. --reconfigure ---------------------------------------------------------------------


def _reconfigure_case(tmp: Path, failures: list[str]) -> None:
    root = tmp / "reconfigure"
    root.mkdir()
    cfg = root / "config.json"
    original = json.dumps({**_INCOMPLETE, "CALL_SIGN": "DK5EN"}, indent=1)
    cfg.write_text(original)
    src = _pin._prepared_mcapp_sh(root, config_file=cfg)
    script = root / "run.sh"
    script.write_text(f'source "{src}"\nmain --reconfigure\necho "NOT-REACHED"\n')
    env = {"PATH": "/usr/bin:/bin", "HOME": str(root), "LANG": "C", "TMPDIR": str(root)}
    before = _listing(root)
    rc, out = _run_bash(script, env)
    if rc != 0 or "NOT-REACHED" in out:
        failures.append(f"--reconfigure: rc {rc}, must exit 0 early: {out!r}")
    if "Settings" not in out or "browser" not in out or "/webapp" not in out:
        failures.append(f"--reconfigure text lacks the browser pointer: {out!r}")
    if "[?]" in out or "Re-prompt" in out:
        failures.append(f"--reconfigure still talks about prompts: {out!r}")
    if cfg.read_text() != original or (_listing(root) - before):
        failures.append("--reconfigure changed the config or wrote files")


# ---- 4. static ------------------------------------------------------------------------------


def _static_cases(failures: list[str]) -> None:
    files = [_pin._MCAPP_SH, *sorted(_LIB.glob("*.sh"))]
    for f in files:
        text = f.read_text(encoding="utf-8")
        if "/dev/tty" in text:
            failures.append(f"{f.name} still reads /dev/tty")
        if re.search(r"^\s*prompt_\w+\(\)", text, flags=re.MULTILINE):
            failures.append(f"{f.name} still defines a prompt_ function")
    help_text = _pin._MCAPP_SH.read_text(encoding="utf-8")
    if "Re-prompt" in help_text or "configuration prompts" in help_text:
        failures.append("mcapp.sh help/dry-run text still mentions prompts")


def run_bootstrap_preflight_tests() -> bool:
    if _BASH is None:
        print("  SKIP: bash not found")
        return True
    failures: list[str] = []
    with tempfile.TemporaryDirectory(prefix="mcapp-preflight-") as d:
        tmp = Path(d)
        _preflight_cases(tmp, failures)
        _fresh_cases(tmp, failures)
        _incomplete_cases(tmp, failures)
        _reconfigure_case(tmp, failures)
    _order_cases(failures)
    _static_cases(failures)
    if failures:
        for f in failures:
            print(f"  FAIL: {f}")
        print(f"Bootstrap preflight tests: {len(failures)} failure(s)")
        return False
    print("Bootstrap preflight tests: all passed")
    return True


if __name__ == "__main__":
    raise SystemExit(0 if run_bootstrap_preflight_tests() else 1)
