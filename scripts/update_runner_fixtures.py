"""Slot-directory fixture shared by the update-runner suites.

Split out of update_runner_tests.py (size pin) when activation started to
require `.venv/bin/mcapp` (D-08).
"""

from pathlib import Path


def write_slot(  # noqa: PLR0913 - keyword-only fixture knobs
    slots_dir: Path,
    slot_id: int,
    version: str,
    *,
    webapp: bool = True,
    pyproject: bool = True,
    schema: int | None = 38,
) -> None:
    """Lay down a slot directory shaped well enough to pass activation
    validation (and, if `webapp` is set, to prove which slot's bundle got
    installed via a distinct version.html).
    """
    slot_dir = slots_dir / f"slot-{slot_id}"
    slot_dir.mkdir(parents=True, exist_ok=True)
    if schema is not None:
        consts = slot_dir / "src" / "mcapp" / "storage" / "constants.py"
        consts.parent.mkdir(parents=True, exist_ok=True)
        consts.write_text(f"LATEST_SCHEMA_VERSION: int = {schema}\n", encoding="utf-8")
    if pyproject:
        (slot_dir / "pyproject.toml").write_text('[project]\nname = "mcapp"\n', encoding="utf-8")
        # The venv entry point activation requires since D-08 (deploy incomplete otherwise).
        venv_bin = slot_dir / ".venv" / "bin"
        venv_bin.mkdir(parents=True, exist_ok=True)
        (venv_bin / "mcapp").write_text("#!/bin/sh\n", encoding="utf-8")
        (venv_bin / "mcapp").chmod(0o755)
    if webapp:
        webapp_dir = slot_dir / "webapp"
        webapp_dir.mkdir(parents=True, exist_ok=True)
        (webapp_dir / "version.html").write_text(version, encoding="utf-8")
