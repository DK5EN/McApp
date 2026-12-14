"""Pins for check_suite_registration.py (E-18): aliased imports are traced to their module."""

import tempfile
from pathlib import Path

from check_suite_registration import find_problems

_SUITE = "async def run_all_tests() -> bool:\n    return True\n"

_RUNNER_DROPPED = """\
from mcapp.a.tests import run_all_tests as run_a_tests
from mcapp.b_tests import run_all_tests

async def main() -> int:
    a_ok = await run_a_tests()
    b_ok = await run_all_tests()
    all_ok = b_ok
    return 0 if all_ok else 1
"""
_RUNNER_GATED = _RUNNER_DROPPED.replace("all_ok = b_ok", "all_ok = a_ok and b_ok")
_RUNNER_ALIAS_ONLY = """\
from mcapp.a.tests import run_all_tests as run_a_tests

async def main() -> int:
    a_ok = await run_a_tests()
    all_ok = a_ok
    return 0 if all_ok else 1
"""


def _problems(runner_text: str, suites: tuple[str, ...]) -> list[str]:
    with tempfile.TemporaryDirectory() as raw:
        repo = Path(raw)
        (repo / "scripts").mkdir()
        (repo / "scripts" / "run_startup_tests.py").write_text(runner_text, encoding="utf-8")
        for rel in suites:
            path = repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_SUITE, encoding="utf-8")
        return find_problems(repo)


def run_check_suite_registration_tests() -> bool:
    both = ("src/mcapp/a/tests.py", "src/mcapp/b_tests.py")
    dropped = _problems(_RUNNER_DROPPED, both)
    gated = _problems(_RUNNER_GATED, both)
    alias_only = _problems(_RUNNER_ALIAS_ONLY, both)
    results = [
        (
            "aliased suite dropped from all_ok is flagged",
            len(dropped) == 1 and dropped[0].startswith("src/mcapp/a/tests.py"),
        ),
        ("both gated -> clean", gated == []),
        (
            "an aliased import does not gate the other suite of the same name",
            len(alias_only) == 1 and alias_only[0].startswith("src/mcapp/b_tests.py"),
        ),
        ("the real tree is clean", _real_tree_ok()),
    ]
    failed = [name for name, ok in results if not ok]
    for name in failed:
        print("FAIL: " + name)
    print(f"check_suite_registration: {len(results) - len(failed)}/{len(results)} passed")
    return not failed


def _real_tree_ok() -> bool:
    """Every suite the runner names is gated; only not-yet-imported suites may be flagged."""
    runner = Path(__file__).resolve().parent / "run_startup_tests.py"
    text = runner.read_text(encoding="utf-8")
    return not [p for p in find_problems() if Path(p.split(":")[0]).stem in text]


if __name__ == "__main__":
    raise SystemExit(0 if run_check_suite_registration_tests() else 1)
