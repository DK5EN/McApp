"""Regression suite for ssl-tunnel-setup.sh config.json rewrites (E-17, advisor M1/S6).

``update_mcapp_config`` and ``remove_tls`` rewrite /etc/mcapp/config.json, a file
that holds secrets. Both must (a) back it up BEFORE the write, (b) write through a
temp file in the same directory that starts as a copy of the original (owner and
mode survive; a plain mktemp + mv leaves it 0600 owned by the caller) and replace
it by rename, so a killed run never leaves a truncated file, (c) leave the config
byte-identical and no stray temp file when jq fails, and (d) restart mcapp after
the TLS settings were written so the origin guard learns the new name.

bash runs on a temp PATH with a systemctl stub that records its argv and a jq
wrapper that records the backup folder at call time; nothing real is touched.
"""

from __future__ import annotations

import re
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

_BASH = shutil.which("bash")
_JQ = shutil.which("jq")
_SCRIPT = Path(__file__).resolve().parent.parent / "bootstrap" / "ssl-tunnel-setup.sh"
_ORIGINAL = '{"a": 1, "TLS_ENABLED": false, "TLS_HOSTNAME": "old"}'


def _extract(text: str, name: str) -> str | None:
    m = re.search(rf"^{name}\(\) \{{\n.*?^\}}$", text, re.MULTILINE | re.DOTALL)
    return m.group(0) if m else None


def _backup_fn(text: str) -> str | None:
    m = re.search(
        r"# BEGIN local backup_config_file fallback\n(.*?)# END local backup_config_file fallback",
        text,
        re.DOTALL,
    )
    return m.group(1) if m else None


def _run_case(entry: str, *, jq_fails: bool) -> dict[str, object] | None:
    """Run `entry` (update_mcapp_config / remove_tls) in bash; return observations."""
    assert _BASH is not None
    assert _JQ is not None
    text = _SCRIPT.read_text()
    funcs = [_backup_fn(text), _extract(text, "rewrite_mcapp_config"), _extract(text, entry)]
    if entry == "update_mcapp_config" and funcs[1] is None and "rewrite_mcapp_config" in text:
        return None
    if funcs[0] is None or funcs[2] is None:
        print(f"FAIL: {entry} or the backup fallback not found")
        return None
    body = "\n".join(f for f in funcs if f)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        bindir = root / "bin"
        bindir.mkdir()
        stub = bindir / "systemctl"
        stub.write_text('#!/bin/sh\necho "$@" >> "$ROOT/systemctl.log"\n')
        stub.chmod(0o755)
        jq = bindir / "jq"
        if jq_fails:
            jq.write_text("#!/bin/sh\necho jq-broke >&2\nexit 1\n")
        else:
            jq.write_text(
                '#!/bin/sh\nls "$ROOT/backups" > "$ROOT/backups_at_jq.txt" 2>&1\n'
                f'exec "{_JQ}" "$@"\n'
            )
        jq.chmod(0o755)
        confdir = root / "etc"
        confdir.mkdir()
        cfg = confdir / "config.json"
        cfg.write_text(_ORIGINAL)
        cfg.chmod(0o640)
        drv = (
            "set -eo pipefail\n"
            'log_ok() { :; }; log_info() { :; }; log_warn() { echo "WARN $*"; }\n'
            f'MCAPP_CONFIG="$ROOT/etc/config.json"; MCAPP_CONFIG_BACKUP_DIR="$ROOT/backups"\n'
            "PROVIDER=duckdns; TLS_HOSTNAME=x.example.org\n"
            'CADDY_SERVICE="$ROOT/caddy.service"; CLOUDFLARED_SERVICE="$ROOT/cf.service"\n'
            f"{body}\n{entry}\n"
        )
        env = {"PATH": f"{bindir}:/usr/bin:/bin", "ROOT": tmp, "HOME": tmp, "TMPDIR": tmp}
        r = subprocess.run(  # noqa: S603  # fixed bash path, temp root
            [_BASH, "-c", drv], env=env, capture_output=True, text=True, check=False
        )
        log = root / "systemctl.log"
        at_jq = root / "backups_at_jq.txt"
        backups = sorted((root / "backups").glob("*")) if (root / "backups").is_dir() else []
        return {
            "rc": r.returncode,
            "out": r.stdout + r.stderr,
            "text": cfg.read_text(),
            "mode": stat.S_IMODE(cfg.stat().st_mode),
            "systemctl": log.read_text() if log.exists() else "",
            "backups": [b.read_text() for b in backups],
            "backups_at_jq": at_jq.read_text().split() if at_jq.exists() else [],
            "stray": sorted(p.name for p in confdir.iterdir() if p.name != "config.json"),
        }


def _check(ok: bool, label: str, detail: object = "") -> bool:
    if not ok:
        print(f"FAIL: {label} {detail}")
    return ok


def _case_update() -> bool:
    o = _run_case("update_mcapp_config", jq_fails=False)
    if o is None:
        print("FAIL: update_mcapp_config has no shared rewrite helper")
        return False
    return all(
        (
            _check(o["rc"] == 0 and "x.example.org" in str(o["text"]), "update writes", o),
            _check(o["mode"] == 0o640, "update keeps mode", oct(int(str(o["mode"])))),
            _check("try-restart mcapp" in str(o["systemctl"]), "update restarts mcapp", o),
            _check(o["backups"] == [_ORIGINAL], "update backs up the original", o["backups"]),
            _check(len(list(o["backups_at_jq"])) == 1, "backup exists before jq runs", o),  # type: ignore[arg-type]
            _check(o["stray"] == [], "update leaves no temp file", o["stray"]),
        )
    )


def _case_remove() -> bool:
    o = _run_case("remove_tls", jq_fails=False)
    if o is None:
        print("FAIL: remove_tls has no shared rewrite helper")
        return False
    return all(
        (
            _check(o["rc"] == 0, "remove_tls succeeds", o),
            _check("TLS_ENABLED" not in str(o["text"]) and '"a"' in str(o["text"]), "removed", o),
            _check(o["mode"] == 0o640, "remove_tls keeps mode", oct(int(str(o["mode"])))),
            _check(o["backups"] == [_ORIGINAL], "remove_tls backs up the original", o["backups"]),
            _check(o["stray"] == [], "remove_tls leaves no temp file", o["stray"]),
        )
    )


def _case_jq_failure(entry: str) -> bool:
    o = _run_case(entry, jq_fails=True)
    if o is None:
        return False
    return all(
        (
            _check(o["text"] == _ORIGINAL, f"{entry}: jq failure keeps config byte-identical", o),
            _check(o["mode"] == 0o640, f"{entry}: jq failure keeps mode", o),
            _check(o["stray"] == [], f"{entry}: jq failure leaves no temp file", o["stray"]),
            _check(
                "try-restart mcapp" not in str(o["systemctl"]),
                f"{entry}: no restart after a failed write",
                o,
            ),
        )
    )


def _case_static() -> bool:
    """The backup call sits inside the shared writer, before its first write."""
    text = _SCRIPT.read_text()
    fn = _extract(text, "rewrite_mcapp_config")
    if fn is None:
        return _check(False, "rewrite_mcapp_config present")
    lines = fn.splitlines()
    b = next((i for i, ln in enumerate(lines) if 'backup_config_file "$MCAPP_CONFIG"' in ln), -1)
    w = next((i for i, ln in enumerate(lines) if 'mv "$tmp" "$MCAPP_CONFIG"' in ln), -1)
    return all(
        (
            _check(0 <= b < w, "backup_config_file precedes the rename", (b, w)),
            _check(
                'cat "$tmp" > "$MCAPP_CONFIG"' not in text,
                "no truncating in-place write of the config",
            ),
        )
    )


def run_ssl_tunnel_restart_tests() -> bool:
    if _JQ is None or _BASH is None:
        print("ssl_tunnel_restart_tests: SKIP (jq or bash missing)")
        return True
    results = [
        _case_update(),
        _case_remove(),
        _case_jq_failure("update_mcapp_config"),
        _case_jq_failure("remove_tls"),
        _case_static(),
    ]
    ok = all(results)
    print("ssl_tunnel_restart_tests:", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    raise SystemExit(0 if run_ssl_tunnel_restart_tests() else 1)
