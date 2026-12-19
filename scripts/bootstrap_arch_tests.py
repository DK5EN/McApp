"""Startup regression suite for ``check_userland_arch`` (bootstrap/mcapp.sh), item 7.

A fresh install on a 32-bit userland (``dpkg --print-architecture`` = armhf, armel, i386) must
stop with one clear sentence and a non-zero exit before anything is written. Pinned against the
REAL bash function, dpkg faked on PATH:

1. armhf, armel, i386 on a fresh box: exit 1, text names Raspberry Pi OS Lite (64-bit), no file.
2. arm64 and amd64 pass; a missing dpkg and a failing dpkg pass.
3. armhf with an existing config only warns and continues (``--converge``, update runner).
4. In ``main()`` the check sits after ``require_root`` and before ``start_bootstrap_log``.

BOOTSTRAP_ARCH_MCAPP_SH points the suite at another mcapp.sh (proves red on the old file).
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

import bootstrap_pinning_tests as _pin

_BASH = shutil.which("bash")
_OVERRIDE = os.environ.get("BOOTSTRAP_ARCH_MCAPP_SH")
if _OVERRIDE:
    _pin._MCAPP_SH = Path(_OVERRIDE)

_DRIVER = 'QUIET=true\nrc=0\ncheck_userland_arch || rc=$?\necho "RC=$rc"\n'


def _run(tmp: Path, name: str, arch: str | None, config: bool) -> tuple[int, str, list[str]]:
    """Run the function; return (rc, output, files written besides the harness)."""
    root = tmp / name
    bin_dir = root / "bin"
    bin_dir.mkdir(parents=True)
    if arch is not None:
        dpkg = bin_dir / "dpkg"
        body = "exit 3\n" if arch == "FAIL" else f"echo {arch}\n"
        dpkg.write_text("#!/bin/bash\n" + body)
        dpkg.chmod(dpkg.stat().st_mode | stat.S_IXUSR)
    cfg = root / "etc" / "config.json"
    cfg.parent.mkdir()
    if config:
        cfg.write_text("{}")
    src = _pin._prepared_mcapp_sh(root, config_file=cfg)
    script = root / "run.sh"
    script.write_text(f'source "{src}"\n{_DRIVER}')
    # Neither macOS nor the CI image ships dpkg in /usr/bin:/bin, so "missing" is real.
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(root), "LANG": "C"}
    assert _BASH is not None
    proc = subprocess.run(  # noqa: S603 - fixed argv, _BASH is a resolved absolute path
        [_BASH, str(script)], env=env, capture_output=True, text=True, check=False
    )
    out = proc.stdout + proc.stderr
    rc = int(out.split("RC=")[1].split()[0]) if "RC=" in out else proc.returncode
    before = {"bin", "etc", "run.sh", "mcapp_under_test.sh"}
    written = [p.name for p in root.iterdir() if p.name not in before]
    written += [p.name for p in cfg.parent.iterdir() if p != cfg]
    return rc, out, written


def run_bootstrap_arch_tests() -> bool:
    if _BASH is None:
        print("  SKIP: bash not found")
        return True
    failures: list[str] = []
    with tempfile.TemporaryDirectory(prefix="mcapp-arch-") as d:
        tmp = Path(d)
        for arch in ("armhf", "armel", "i386"):
            rc, out, written = _run(tmp, f"fresh-{arch}", arch, False)
            if rc != 1:
                failures.append(f"{arch} fresh: rc {rc}, expected 1: {out!r}")
            elif "Raspberry Pi OS Lite (64-bit)" not in out or arch not in out:
                failures.append(f"{arch} fresh: text lacks the next step: {out!r}")
            if written:
                failures.append(f"{arch} fresh wrote {written}")
        for name, dp in (("arm64", "arm64"), ("amd64", "amd64"), ("nodpkg", None)):
            rc, out, _ = _run(tmp, name, dp, False)
            if rc != 0 or "ERROR" in out:
                failures.append(f"{name} should pass: rc {rc}, {out!r}")
        rc, out, _ = _run(tmp, "faildpkg", "FAIL", False)
        if rc != 0:
            failures.append(f"failing dpkg should pass: rc {rc}, {out!r}")
        rc, out, _ = _run(tmp, "armhf-existing", "armhf", True)
        if rc != 0 or "WARN" not in out or "ERROR" in out:
            failures.append(f"armhf with config must warn and continue: rc {rc}, {out!r}")
    text = _pin._MCAPP_SH.read_text(encoding="utf-8")
    main_body = text[text.index("\nmain() {") :]
    pos = [main_body.find(f"\n  {n}\n") for n in ("require_root", "check_userland_arch")]
    log_pos = main_body.find("\n  start_bootstrap_log\n")
    if not (0 <= pos[0] < pos[1] < log_pos):
        failures.append(f"main() order wrong (root, check, log): {pos} {log_pos}")
    if failures:
        for f in failures:
            print(f"  FAIL: {f}")
        print(f"Bootstrap arch tests: {len(failures)} failure(s)")
        return False
    print("Bootstrap arch tests: all passed")
    return True


if __name__ == "__main__":
    raise SystemExit(0 if run_bootstrap_arch_tests() else 1)
