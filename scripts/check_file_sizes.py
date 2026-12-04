#!/usr/bin/env python3
"""File-length ratchet: warn at 400 lines, fail at 600 (tests: 600 / 1000).

    uv run python scripts/check_file_sizes.py            # check (gate step)
    uv run python scripts/check_file_sizes.py --update   # lower the baseline after a shrink

Files that were already over their limit when the rule came in are listed in
scripts/file_size_baseline.json with the line count they had. Such a file fails
only if it grows past its entry. When one shrinks, the check fails until the
entry is lowered with --update, so the freed lines cannot be refilled silently.
--update only ever LOWERS entries and drops files that are back under the limit
or gone; it never adds a file. A new file over the limit has to be split.

Scope: tracked and untracked-but-not-ignored *.py, *.sh and *.mjs. Excluded are
the vendored mc-chat subtrees (edits belong upstream) and migrations.py, which
is append-only by design.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BASELINE = REPO / "scripts" / "file_size_baseline.json"

SUFFIXES = (".py", ".sh", ".mjs")
EXCLUDED_PREFIXES = ("src/mcapp/classifier/", "src/mcapp/contract/")
EXCLUDED_FILES = frozenset({"src/mcapp/storage/migrations.py"})

# (warn above, fail above)
SOURCE_LIMITS = (400, 600)
TEST_LIMITS = (600, 1000)

_TEST_NAME = re.compile(r"(^|_)tests?\.py$")


def is_test(path: str) -> bool:
    return bool(_TEST_NAME.search(path.rsplit("/", 1)[-1])) or path.startswith(
        "scripts/container-tests/"
    )


def limits_for(path: str) -> tuple[int, int]:
    return TEST_LIMITS if is_test(path) else SOURCE_LIMITS


def in_scope(path: str) -> bool:
    return (
        path.endswith(SUFFIXES)
        and not path.startswith(EXCLUDED_PREFIXES)
        and path not in EXCLUDED_FILES
    )


def list_files() -> list[str]:
    git = shutil.which("git")
    if git is None:
        raise SystemExit("check_file_sizes: git not found")
    out = subprocess.run(  # noqa: S603 - fixed argv, git is a resolved absolute path
        [git, "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=REPO,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return sorted(p for p in out.splitlines() if in_scope(p) and (REPO / p).is_file())


def count_lines(path: str) -> int:
    return len((REPO / path).read_bytes().splitlines())


def load_baseline() -> dict[str, int]:
    if not BASELINE.exists():
        return {}
    data: dict[str, int] = json.loads(BASELINE.read_text(encoding="utf-8"))
    return data


def write_baseline(data: dict[str, int]) -> None:
    BASELINE.write_text(json.dumps(dict(sorted(data.items())), indent=2) + "\n", encoding="utf-8")


def update(sizes: dict[str, int], baseline: dict[str, int], *, init: bool) -> int:
    if init:
        new = {p: n for p, n in sizes.items() if n > limits_for(p)[1]}
    else:
        new = {}
        for path, pinned in baseline.items():
            n = sizes.get(path)
            if n is not None and n > limits_for(path)[1]:
                new[path] = min(pinned, n)
    write_baseline(new)
    print(f"baseline: {len(baseline)} -> {len(new)} files")
    return 0


def check(sizes: dict[str, int], baseline: dict[str, int]) -> int:
    errors: list[str] = []
    warnings: list[str] = []
    for path, pinned in baseline.items():
        n = sizes.get(path)
        if n is None:
            errors.append(f"{path}: in baseline but gone; run --update")
        elif n > pinned:
            errors.append(f"{path}: {n} lines, baseline {pinned} (+{n - pinned}); split it")
        elif n <= limits_for(path)[1]:
            errors.append(f"{path}: {n} lines, now under the limit; run --update")
        elif n < pinned:
            errors.append(f"{path}: shrank {pinned} -> {n}; run --update to lock it in")
    for path, n in sizes.items():
        if path in baseline:
            continue
        warn, fail = limits_for(path)
        if n > fail:
            errors.append(f"{path}: {n} lines, limit {fail}; split it")
        elif n > warn:
            warnings.append(f"{path}: {n} lines (warn above {warn}, fail above {fail})")

    for line in warnings:
        print(f"WARN  {line}")
    for line in errors:
        print(f"FAIL  {line}")
    over = sum(max(0, n - limits_for(p)[1]) for p, n in sizes.items())
    print(
        f"file sizes: {len(sizes)} files, {len(baseline)} baselined "
        f"({over} lines above limit), {len(warnings)} warnings, {len(errors)} errors"
    )
    return 1 if errors else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--update", action="store_true", help="lower baseline entries")
    parser.add_argument("--init", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    sizes = {p: count_lines(p) for p in list_files()}
    baseline = load_baseline()
    if args.update or args.init:
        return update(sizes, baseline, init=args.init)
    return check(sizes, baseline)


if __name__ == "__main__":
    sys.exit(main())
