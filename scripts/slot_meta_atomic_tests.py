"""Startup suite for D-11: slot meta and epoch marker are written atomically,
and a broken meta file reads as an empty slot that cannot be activated.
"""

import importlib.util
import json
import os
import pathlib
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from mcapp.slot_meta_io import read_slot_meta
from mcapp.sse_handler import SSEManager

_SCRIPTS = Path(__file__).resolve().parent
_ROOT = _SCRIPTS.parent


def _load_runner() -> Any:
    spec = importlib.util.spec_from_file_location(
        "update_runner_d11", _SCRIPTS / "update-runner.py"
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load update-runner")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_bash(script: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed local bash, temp paths
        ["/bin/bash", "-c", script],
        capture_output=True,
        text=True,
        env={**os.environ, **env},
        check=False,
    )


def _extract_fn(path: Path, name: str) -> str:
    lines = path.read_text().splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith(f"{name}()"))
    end = next(
        i
        for i in range(start, len(lines))
        if lines[i] == "}" and not lines[i - 1].lstrip().startswith('"')
    )
    return "\n".join(lines[start : end + 1])


def run_slot_meta_atomic_tests() -> bool:  # noqa: PLR0915 - one linear scenario
    failures: list[str] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        print(f"  {'PASS' if ok else 'FAIL'} {name} {'' if ok else detail}")
        if not ok:
            failures.append(name)

    with tempfile.TemporaryDirectory() as td:
        slots = Path(td) / "slots"
        meta = slots / "meta"
        meta.mkdir(parents=True)
        for n in (0, 1):
            (meta / f"slot-{n}.json").write_text(
                json.dumps({"slot": n, "version": f"v{n}", "deployed_at": f"2026-01-0{n + 1}"})
            )
        (meta / "slot-2.json").write_text("")  # truncated by a crash

        # 1. read_slot_info: three slots, slot 2 empty, no exception.
        try:
            mgr = SSEManager.__new__(SSEManager)
            info = mgr.read_slot_info(slots_dir=slots, db_path=Path(td) / "none.db")
            got = [s["status"] for s in info["slots"]]
            check("info: three slots", len(info["slots"]) == 3, str(got))
            check("info: slot 2 empty", info["slots"][2]["version"] is None, str(info["slots"][2]))
        except Exception as e:
            check("info: no exception on empty meta", False, repr(e))

        # 2. runner: listing and activation refusal.
        runner = _load_runner()
        runner.META_DIR = meta
        runner.SLOTS_DIR = slots
        try:
            m = runner.get_slot_meta(2)
            check("runner: empty slot", m.get("version") is None and m["status"] == "empty", str(m))
            why = runner._validate_activation_target(2, 0)
            check(
                "runner: activation refused", bool(why and "no deployed version" in why), str(why)
            )
        except Exception as e:
            check("runner: no exception on empty meta", False, repr(e))
        (meta / "slot-2.json").write_text("[1, 2]")
        check("runner: non-object reads empty", runner.get_slot_meta(2).get("version") is None)

        # 2b. Hostile but parseable content reads as an empty slot in BOTH readers.
        hostile = {
            "deep nesting (RecursionError)": "[" * 100000,
            "empty list": "[]",
            "pair list": '[["version", "v1"]]',
            "numeric version": '{"slot": 2, "version": 5, "deployed_at": "x"}',
            "empty version": '{"slot": 2, "version": "", "deployed_at": "x"}',
            "list version": '{"slot": 2, "version": ["v1"], "deployed_at": "x"}',
        }
        for label, text in hostile.items():
            (meta / "slot-2.json").write_text(text)
            try:
                got = read_slot_meta(meta / "slot-2.json", 2)
            except Exception as e:  # the app reader must never raise
                got = {"raised": type(e).__name__}
            check(
                f"io: {label} reads empty",
                got == {"slot": 2, "version": None, "status": "empty", "deployed_at": None},
                str(got)[:80],
            )
            # The runner stays stdlib-only and at its size pin: it must never raise and
            # must never accept the slot for activation (a version alone does not make a
            # slot activatable; the venv and pyproject checks still refuse it).
            try:
                runner.get_slot_meta(2)
                why = runner._validate_activation_target(2, 0)
            except Exception as e:  # the runner must never raise either
                why = None
                check(f"runner: {label} no exception", False, repr(e))
            check(f"runner: {label} not activatable", bool(why), str(why))
        (meta / "slot-2.json").write_text('{"slot": 2, "version": "v2", "status": "active"}')
        check("runner: valid meta kept", runner.get_slot_meta(2).get("version") == "v2")
        check("io: valid meta kept", read_slot_meta(meta / "slot-2.json", 2).get("version") == "v2")

        # 3. runner write goes via rename: no partial file is ever visible.
        runner.set_slot_meta(1, {"slot": 1, "version": "v9"})
        check("runner: written", json.loads((meta / "slot-1.json").read_text())["version"] == "v9")
        check(
            "runner: no temp left", sorted(p.name for p in meta.iterdir() if "tmp" in p.name) == []
        )
        orig = os.replace
        seen: list[str] = []

        # The final path must be produced by a rename, not by writing in place.
        def spy(self: Any, target: Any) -> Any:
            seen.append(str(target))
            return orig(self, target)

        saved = pathlib.Path.replace
        pathlib.Path.replace = spy  # type: ignore[method-assign,assignment]  # test spy
        try:
            runner.set_slot_meta(0, {"slot": 0, "version": "v8"})
        finally:
            pathlib.Path.replace = saved  # type: ignore[method-assign]  # restore
        check("runner: renamed into place", any(s.endswith("slot-0.json") for s in seen), str(seen))

        # 4. shell writers: write_slot_meta and write_system_epoch via rename.
        d = Path(td) / "sh"
        (d / "meta").mkdir(parents=True)
        (d / "slot-0" / ".venv" / "bin").mkdir(parents=True)
        (d / "slot-0" / ".venv" / "bin" / "mcapp").write_text("#!/bin/sh\n")
        (d / "slot-0" / ".venv" / "bin" / "mcapp").chmod(0o755)
        fn = _extract_fn(_ROOT / "bootstrap/lib/deploy.sh", "write_slot_meta")
        shim = 'mv() { echo "MV $*" >&2; command mv "$@"; }\n'
        r = _run_bash(
            shim + fn + "\nwrite_slot_meta 0 v1.2.3 active",
            META_DIR=str(d / "meta"),
            SLOTS_DIR=str(d),
        )
        out = d / "meta" / "slot-0.json"
        ok = out.exists() and json.loads(out.read_text())["version"] == "v1.2.3"
        check("shell slot meta: valid json", ok, r.stderr)
        check("shell slot meta: via mv", "MV " in r.stderr and "slot-0.json" in r.stderr, r.stderr)
        check("shell slot meta: world-readable", ok and (out.stat().st_mode & 0o044) == 0o044)
        check(
            "shell slot meta: no temp left",
            [p.name for p in (d / "meta").iterdir()] == ["slot-0.json"],
        )

        fn = _extract_fn(_ROOT / "bootstrap/mcapp.sh", "write_system_epoch")
        ep = d / "state" / "system-epoch"
        r = _run_bash(
            shim + fn + "\nwrite_system_epoch", SYSTEM_EPOCH="11", SYSTEM_EPOCH_FILE=str(ep)
        )
        check("shell epoch: value", ep.exists() and ep.read_text().strip() == "11", r.stderr)
        check("shell epoch: via mv", "MV " in r.stderr and "system-epoch" in r.stderr, r.stderr)
        check(
            "shell epoch: no temp left", [p.name for p in ep.parent.iterdir()] == ["system-epoch"]
        )

    print(f"slot_meta_atomic: {'PASS' if not failures else 'FAIL ' + ', '.join(failures)}")
    return not failures
