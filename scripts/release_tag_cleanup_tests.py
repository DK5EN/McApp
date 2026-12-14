"""Startup regression suite for ``release.sh`` tag cleanup (review finding D-01).

A failed release used to delete the REMOTE tag even when this run never created
it: the next dev tag was computed from local tags only, so a clone that had not
fetched the daily ``dev-release.yml`` cut picked a tag that already existed on
origin, the push was rejected, and ``on_failure`` then deleted the other
release's tag. Pinned here:

1. ``get_next_dev_tag`` sees tags that exist only on origin.
2. A rejected push (foreign tag) leaves the foreign remote tag in place.
3. A tag this run pushed is still deleted on failure.
4. With the push succeeding in one repo and rejected in the other, only the
   repo that received our push is cleaned.

The real functions are driven via bash against a bare origin per repo and
clones in a temp dir. ``RELEASE_SH_UNDER_TEST`` points the suite at another
copy of ``release.sh`` (used to run it red against the pre-fix script); a
sibling ``release_tags.sh`` is sourced when present, otherwise the tag
functions are extracted from ``release.sh`` by name.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from release_prep_tests import _extract_function

_BASH = shutil.which("bash")
_GIT = shutil.which("git")

_SCRIPTS = Path(__file__).resolve().parent
_RELEASE_SH = Path(os.environ.get("RELEASE_SH_UNDER_TEST", _SCRIPTS / "release.sh"))
_TAGS_SH = _RELEASE_SH.parent / "release_tags.sh"

_OLD_FUNCTIONS = ("get_next_dev_tag", "tag_both_repos", "push_tags_both_repos")
_TAG = "v1.0.0-dev.1"

_DRIVER = """set -uo pipefail
PROJECT_DIR="$1/MCProxy"; WEBAPP_DIR="$1/webapp"; GITHUB_REPO="x/y"
log_info() {{ :; }}; log_warn() {{ :; }}; log_error() {{ :; }}
read_pyproject_version() {{ echo 1.0.0; }}
_CLEANUP_TAG=""; _CLEANUP_RELEASE=""; _CLEANUP_TARBALL=""; _CLEANUP_CHECKSUM=""
_CLEANUP_TMPDIR=""; _CLEANUP_NOTES_FILE=""; _CLEANUP_SWITCHED_MAIN=false
_RELEASE_SUCCESS=false
{functions}
{scenario}
"""


def _functions() -> str:
    source = _RELEASE_SH.read_text(encoding="utf-8")
    names = ["on_failure"]
    parts = []
    if _TAGS_SH.exists():
        parts.append(f'source "{_TAGS_SH}"')
    else:
        names += list(_OLD_FUNCTIONS)
    parts += [_extract_function(source, n) for n in names]
    return "\n".join(parts)


# A fixed identity and no global config: CI runners have no git user, so a
# fixture `git commit` must never depend on the host's ~/.gitconfig.
_GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull,
}


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(  # noqa: S603 - fixed argv, absolute binaries
        [_GIT or "git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, **_GIT_IDENTITY},
    ).stdout.strip()


def _fixture(root: Path, foreign: tuple[str, ...]) -> None:
    """Origins plus clones taken BEFORE `foreign` repos get the tag (unfetched)."""
    for name in ("MCProxy", "webapp"):
        origin = root / f"{name}.git"
        _git(root, "init", "-q", "--bare", "-b", "development", str(origin))
        seed = root / f"seed-{name}"
        _git(root, "clone", "-q", str(origin), str(seed))
        _git(seed, "commit", "-q", "--allow-empty", "-m", "seed")
        _git(seed, "push", "-q", "origin", "HEAD:development")
        _git(root, "clone", "-q", "-b", "development", str(origin), str(root / name))
        if name in foreign:
            _git(seed, "tag", _TAG)
            _git(seed, "push", "-q", "origin", _TAG)


def _remote_has(root: Path, name: str) -> bool:
    return _TAG in _git(root, "ls-remote", "--tags", str(root / f"{name}.git"))


def _run(root: Path, scenario: str) -> subprocess.CompletedProcess[str]:
    assert _BASH is not None
    driver = root / "driver.sh"
    driver.write_text(_DRIVER.format(functions=_functions(), scenario=scenario), encoding="utf-8")
    env = {**os.environ, "HOME": str(root), **_GIT_IDENTITY}
    return subprocess.run(  # noqa: S603 - fixed argv, absolute binaries
        [_BASH, str(driver), str(root)], capture_output=True, text=True, check=False, env=env
    )


_FAILED_RELEASE = f"""tag_both_repos {_TAG}
push_tags_both_repos {_TAG} >/dev/null 2>&1
on_failure >/dev/null 2>&1
"""


def _case_compute_sees_remote(record: Callable[[str, bool, str], None]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _fixture(root, ("MCProxy", "webapp"))
        res = _run(root, "get_next_dev_tag")
        record(
            "next dev tag accounts for a tag only on origin",
            res.stdout.strip() == "v1.0.0-dev.2",
            f"got {res.stdout.strip()!r} {res.stderr.strip()[-200:]}",
        )


def _case_foreign_tag_kept(record: Callable[[str, bool, str], None]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _fixture(root, ("MCProxy", "webapp"))
        _run(root, _FAILED_RELEASE)
        record(
            "foreign remote tag survives a failed release (both repos)",
            _remote_has(root, "MCProxy") and _remote_has(root, "webapp"),
            f"MCProxy={_remote_has(root, 'MCProxy')} webapp={_remote_has(root, 'webapp')}",
        )


def _case_own_tag_deleted(record: Callable[[str, bool, str], None]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _fixture(root, ())
        res = _run(root, _FAILED_RELEASE.replace("on_failure", "on_failure"))
        gone = not _remote_has(root, "MCProxy") and not _remote_has(root, "webapp")
        record("a tag this run pushed is deleted on failure", gone, res.stderr.strip()[-200:])


def _case_mixed(record: Callable[[str, bool, str], None]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _fixture(root, ("webapp",))
        _run(root, _FAILED_RELEASE)
        record(
            "only the repo this run pushed to is cleaned",
            not _remote_has(root, "MCProxy") and _remote_has(root, "webapp"),
            f"MCProxy={_remote_has(root, 'MCProxy')} webapp={_remote_has(root, 'webapp')}",
        )


def run_release_tag_cleanup_tests() -> bool:
    """Return True if every invariant holds."""
    if _BASH is None or _GIT is None:
        print("release_tag_cleanup: SKIPPED - bash or git not on PATH")
        return True
    if not _RELEASE_SH.exists():
        print("release_tag_cleanup: SKIPPED - no scripts/release.sh in this tree")
        return True

    passed = failed = 0

    def record(label: str, ok: bool, detail: str = "") -> None:
        nonlocal passed, failed
        if ok:
            passed += 1
            print(f"PASS | {label}")
        else:
            failed += 1
            print(f"FAIL | {label} {detail}")

    try:
        _case_compute_sees_remote(record)
        _case_foreign_tag_kept(record)
        _case_own_tag_deleted(record)
        _case_mixed(record)
    except AssertionError as exc:
        record("release.sh function extraction", False, str(exc))

    print(f"release_tag_cleanup: {passed} passed, {failed} failed")
    return failed == 0


if __name__ == "__main__":
    import sys

    sys.exit(0 if run_release_tag_cleanup_tests() else 1)
