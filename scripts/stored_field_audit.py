#!/usr/bin/env python3
"""List the stored computed fields a diff touches and which of their inputs have no refresh trigger.

A stored computed field only refreshes through `@api.depends`. Reviewers found stale stored values
(missing depends, depends on a computed relation, search-based computes) in 22 of 74 merged FarmGate
PRs, so ship-gates Gate 3 asks for this table. It is a lead for review, not a verdict: it reads one
class at a time and cannot see inputs defined in other models or in a parent class.

Usage:
  python scripts/stored_field_audit.py --root <tc-api checkout> [--base origin/main] [--all] [--strict]

  --root    a tc-api checkout (or its services/farmgate dir)
  --base    git base to diff against (default origin/main); committed and working-tree changes count
  --all     audit every stored computed field under salefarmgate/, not only the touched ones
  --strict  exit 1 when any 🔴 finding is printed (default exit 0: advisory)

Findings:
  🔴 no-depends     stored compute with no @api.depends: every refresh path is hand-written
  🟡 legs           compute reads same-class fields that @api.depends does not list
  🟡 search-based   compute calls search()/env[...]: depends cannot cover the search domain
  🟡 chained        depends starts at a non-stored computed field of the same class
"""
from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from typing import NamedTuple
from pathlib import Path

SEARCH_CALLS = {"search", "search_count", "search_read", "read_group", "_read_group"}


class Finding(NamedTuple):
    kind: str
    path: str
    line: int
    field: str
    compute: str
    depends: list[str]
    note: str

    @property
    def severity(self) -> str:
        return "🔴" if self.kind == "no-depends" else "🟡"


def _kwarg(call: ast.Call, name: str):
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return None


def _is_field_call(node: ast.AST) -> ast.Call | None:
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        base = node.func.value
        if isinstance(base, ast.Name) and base.id == "fields":
            return node
    return None


def _const_str(node: ast.AST | None) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _depends(func: ast.FunctionDef) -> list[str] | None:
    """The names given to @api.depends, or None when the method has no such decorator."""
    found: list[str] | None = None
    for dec in func.decorator_list:
        if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute) and dec.func.attr == "depends":
            found = (found or []) + [a.value for a in dec.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
    return found


def _loop_vars(func: ast.FunctionDef) -> set[str]:
    names = {"self"}
    for node in ast.walk(func):
        if isinstance(node, (ast.For, ast.comprehension)) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def _reads(func: ast.FunctionDef) -> set[str]:
    """Same-object attributes the method reads and does not assign (assigned ones are its outputs)."""
    loops = _loop_vars(func)
    read: set[str] = set()
    assigned: set[str] = set()
    for node in ast.walk(func):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in loops:
            (assigned if isinstance(node.ctx, ast.Store) else read).add(node.attr)
    return read - assigned


def _searches(func: ast.FunctionDef) -> bool:
    for node in ast.walk(func):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in SEARCH_CALLS:
            return True
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and node.value.attr == "env":
            return True
    return False


def audit_source(text: str, path: str = "<source>", touched: set[int] | None = None) -> list[Finding]:
    """Findings for the stored computed fields in `text`; `touched` limits them to changed line numbers."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    findings: list[Finding] = []
    for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
        methods = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}
        defined: dict[str, ast.Call] = {}
        for node in cls.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                call = _is_field_call(node.value)
                if call is not None:
                    defined[node.targets[0].id] = call
        unstored = {
            name for name, call in defined.items()
            if _const_str(_kwarg(call, "compute")) and not _is_true(_kwarg(call, "store"))
        }
        for name, call in defined.items():
            compute = _const_str(_kwarg(call, "compute"))
            if not compute or not _is_true(_kwarg(call, "store")):
                continue
            func = methods.get(compute)
            span = set(range(call.lineno, (call.end_lineno or call.lineno) + 1))
            if func is not None:
                span |= set(range(func.lineno, (func.end_lineno or func.lineno) + 1))
            if touched is not None and not (span & touched):
                continue
            if func is None:
                continue
            deps = _depends(func)
            if deps is None:
                findings.append(Finding("no-depends", path, call.lineno, name, compute, [],
                                        "no @api.depends: list every input leg and add one mutation-journey test per leg"))
                continue
            heads = {d.split(".")[0] for d in deps}
            legs = sorted((_reads(func) & set(defined)) - heads - {name})
            if legs:
                findings.append(Finding("legs", path, call.lineno, name, compute, deps,
                                        "reads same-class fields not in @api.depends: " + ", ".join(legs)))
            if _searches(func):
                findings.append(Finding("search-based", path, call.lineno, name, compute, deps,
                                        "compute searches records: depends cannot cover the search domain; "
                                        "check every field the search filters on"))
            chained = sorted(heads & unstored)
            if chained:
                findings.append(Finding("chained", path, call.lineno, name, compute, deps,
                                        "depends starts at non-stored computed field(s) " + ", ".join(chained)
                                        + ": a change below them may never invalidate this field"))
    return findings


def _is_true(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and node.value is True


# --- git -------------------------------------------------------------------------------


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout


def changed_lines(root: Path, base: str, rel: str) -> set[int]:
    lines: set[int] = set()
    for hunk in re.finditer(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", _git(root, "diff", "-U0", base, "--", rel), re.M):
        start, count = int(hunk.group(1)), int(hunk.group(2) or 1)
        lines.update(range(start, start + max(count, 1)))
    return lines


def is_model_file(rel: str) -> bool:
    parts = Path(rel).parts
    return rel.endswith(".py") and "salefarmgate" in parts and not {"tests", "migrations"} & set(parts)


def run(root: Path, base: str, every: bool) -> list[Finding]:
    top = Path(_git(root, "rev-parse", "--show-toplevel").strip())
    if every:
        files = [p.relative_to(top).as_posix() for p in top.rglob("*.py") if is_model_file(p.relative_to(top).as_posix())]
    else:
        files = [f for f in _git(top, "diff", "--name-only", base).splitlines() if is_model_file(f)]
    findings: list[Finding] = []
    for rel in sorted(files):
        path = top / rel
        if not path.is_file():
            continue
        touched = None if every else changed_lines(top, base, rel)
        findings += audit_source(path.read_text(encoding="utf-8", errors="replace"), rel, touched)
    return findings


def render(findings: list[Finding]) -> str:
    if not findings:
        return "No stored computed field with a refresh gap in the touched code."
    rows = ["| | Field | Where | Kind | Note |", "|---|---|---|---|---|"]
    for f in findings:
        rows.append(f"| {f.severity} | `{f.field}` | `{f.path}:{f.line}` | {f.kind} | {f.note} |")
    return "\n".join(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True)
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    findings = run(Path(args.root).expanduser(), args.base, args.all)
    print(render(findings))
    return 1 if args.strict and any(f.severity == "🔴" for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
