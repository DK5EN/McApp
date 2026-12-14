"""Fail when a test suite exists that the gated runner never calls (T-06).

`scripts/run_startup_tests.py` is the only runner, and a suite not wired into
it is gated by nothing: it can rot, or never have run at all, while the gate
stays green. This check scans every `*tests*.py` under the source roots for a
top-level `run_*_tests` / `run_*_tests_async` function and requires the runner
to call one of them AND to feed the call's result into `all_ok`, the conjunction
that decides the exit code (an import alone, or a result that is only printed,
gates nothing).

A suite reached through a production delegate instead of a direct import is
listed in INDIRECT with the name the runner must contain.

Usage: uv run python scripts/check_suite_registration.py   (exit 0 = clean)
"""

import ast
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RUNNER = REPO / "scripts" / "run_startup_tests.py"
ROOTS = ("src/mcapp", "ble_service/src", "scripts")

# suite file -> name the runner must reference instead of the run_* function
INDIRECT: dict[str, str] = {
    # MessageRouter.test_suppression_logic() delegates to router_tests.run_suppression_tests
    "src/mcapp/router_tests.py": "test_suppression_logic",
}


def _names(node: ast.AST) -> set[str]:
    out: set[str] = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name):
            out.add(sub.id)
        elif isinstance(sub, ast.Attribute):
            out.add(sub.attr)
    return out


def _root(target: ast.expr) -> str | None:
    """`x`, `x, status`, `x[k]` -> "x" (the variable the result lands in)."""
    if isinstance(target, ast.Tuple) and target.elts:
        target = target.elts[0]
    if isinstance(target, ast.Subscript):
        target = target.value
    return target.id if isinstance(target, ast.Name) else None


def _gated_calls(tree: ast.Module) -> set[str]:
    """Names referenced in any statement whose result reaches `all_ok`.

    Covers `x_ok = run_x()`, `ok, status = run_x()`, a dict of results
    (`w5 = {"x": run_x()}` gated by `all(w5.values())`) and a table loop
    (`for name, fn in ((..., run_x),): w4[name] = await fn()`).
    """
    feeds: dict[str, set[str]] = {}  # result variable -> names its value references
    gate_vars: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if node.value is None or len(targets) != 1:
                continue
            root = _root(targets[0])
            if root == "all_ok":
                gate_vars = _names(node.value)
            elif root:
                feeds.setdefault(root, set()).update(_names(node.value))
        elif isinstance(node, ast.For):
            table = _names(node.iter)
            for stmt in node.body:
                if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                    root = _root(stmt.targets[0])
                    if root:
                        feeds.setdefault(root, set()).update(table)
    return set().union(*(feeds.get(var, set()) for var in gate_vars))


def _import_aliases(tree: ast.Module) -> dict[str, tuple[str, str]]:
    """Local name -> (module, original name) for every `from m import n [as a]` (E-18)."""
    out: dict[str, tuple[str, str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                out[alias.asname or alias.name] = (node.module, alias.name)
    return out


def _module_matches(rel: str, module: str) -> bool:
    """True when the dotted `module` names the file `rel` (any trailing run of its path)."""
    parts = rel.removesuffix(".py").split("/")
    wanted = module.split(".")
    return parts[-len(wanted) :] == wanted


def _file_gated(
    rel: str, funcs: list[str], gated: set[str], aliases: dict[str, tuple[str, str]]
) -> bool:
    """A suite counts as gated only when a gated name resolves to one of ITS functions.

    An imported name is traced back to its module, so `run_tests as run_classifier_tests`
    is not satisfied by another suite that happens to define `run_tests`.
    """
    for name in gated:
        if name in aliases:
            module, original = aliases[name]
            if original in funcs and _module_matches(rel, module):
                return True
        elif name in funcs:
            return True
    return False


def _suite_functions(tree: ast.Module) -> list[str]:
    return [
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("run_")
        and node.name.endswith(("_tests", "_tests_async"))
    ]


def find_problems(repo: Path = REPO) -> list[str]:
    runner = repo / "scripts" / "run_startup_tests.py"
    runner_tree = ast.parse(runner.read_text(encoding="utf-8"))
    gated = _gated_calls(runner_tree)
    aliases = _import_aliases(runner_tree)
    problems: list[str] = []
    for root in ROOTS:
        for path in sorted((repo / root).rglob("*tests*.py")):
            if "__pycache__" in path.parts or path == runner:
                continue
            rel = path.relative_to(repo).as_posix()
            if rel in INDIRECT:
                if INDIRECT[rel] not in gated:
                    problems.append(f"{rel}: {INDIRECT[rel]} result never reaches all_ok")
                continue
            funcs = _suite_functions(ast.parse(path.read_text(encoding="utf-8")))
            if not funcs:
                problems.append(f"{rel}: no run_*_tests function (suite cannot be gated)")
            elif not _file_gated(rel, funcs, gated, aliases):
                problems.append(f"{rel}: {', '.join(funcs)} not called with its result in all_ok")
    return problems


def main() -> int:
    problems = find_problems()
    for line in problems:
        print(f"UNREGISTERED  {line}")
    if problems:
        print(f"suite registration: FAIL ({len(problems)} suite(s) gated by nothing)")
        return 1
    print("suite registration: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
