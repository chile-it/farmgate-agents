#!/usr/bin/env python3
"""Print which FarmGate tests a branch needs and where to run each set.

Run inside a tc-api worktree:  fg-test-plan [--base REF] [--json]
Reads the diff against the merge-base with origin/main (committed, staged,
unstaged and untracked files) and prints:
  1. laptop TDD loop    - the test classes touching the change
  2. laptop module gate - every test of the changed modules
  3. VM (prod dump)     - only when the diff carries prod-data risk
  4. Jenkins            - dependent modules and the full suite
"""
import argparse
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ADDONS = "services/farmgate/salefarmgate"
LAPTOP_GATE_LIMIT = 800  # above this a module's own suite takes long enough that Jenkins should own it
VM_SECONDS_PER_TEST = 2.3  # farmdigital_partner + dependents on dev-personal-02: 9,961 tests in 381 min

RISK_PATTERNS = [
    (re.compile(r"store\s*=\s*True"), "stored field"),
    (re.compile(r"@api\.depends\b"), "compute depends"),
    (re.compile(r"_sql_constraints|_auto\s*=\s*False|CREATE\s+(OR\s+REPLACE\s+)?VIEW", re.I), "SQL constraint/view"),
    (re.compile(r"recursive\s*=\s*True"), "recursive compute"),
    (re.compile(r'noupdate\s*=\s*"1"'), "noupdate data"),
]


def git(*args, check=True):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=check).stdout


def diff_range(base, head):
    return [base, head] if head else [base]


def changed_files(base, head):
    tracked = git("diff", "--name-only", *diff_range(base, head), "--", ADDONS).split()
    untracked = [] if head else git("ls-files", "--others", "--exclude-standard", "--", ADDONS).split()
    return sorted(set(tracked) | set(untracked))


def added_lines(base, head):
    lines = {}
    current = None
    for line in git("diff", "-U0", *diff_range(base, head), "--", ADDONS).splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else None
        elif current and line.startswith("+") and not line.startswith("+++"):
            lines.setdefault(current, []).append(line[1:])
    return lines


HEAD = None


def file_text(path):
    if HEAD:
        return git("show", f"{HEAD}:{path}", check=False)
    try:
        return Path(path).read_text()
    except OSError:
        return ""


def changed_line_numbers(base, head):
    numbers = {}
    current = None
    for line in git("diff", "-U0", *diff_range(base, head), "--", ADDONS).splitlines():
        if line.startswith("+++ "):
            current = line[6:] if line.startswith("+++ b/") else None
        elif current and line.startswith("@@"):
            match = re.search(r"\+(\d+)(?:,(\d+))?", line)
            start, count = int(match.group(1)), int(match.group(2) or 1)
            numbers.setdefault(current, set()).update(range(start, start + max(count, 1)))
    return numbers


def touched_functions(text, lines):
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return set()
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and any(node.lineno <= n <= node.end_lineno for n in lines)
    }


def stored_computes(text):
    """{compute method name: field name} for fields declared store=True."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return {}
    result = {}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)):
            continue
        kwargs = {k.arg: k.value for k in node.value.keywords if k.arg}
        compute, store = kwargs.get("compute"), kwargs.get("store")
        if (isinstance(compute, ast.Constant) and isinstance(store, ast.Constant) and store.value is True
                and node.targets and isinstance(node.targets[0], ast.Name)):
            result[compute.value] = node.targets[0].id
    return result


def module_of(path):
    parts = Path(path).relative_to(ADDONS).parts
    return parts[0] if len(parts) > 1 else None


def is_test_file(path):
    p = Path(path)
    return "tests" in p.parts and p.name.startswith("test_") and p.suffix == ".py"


def test_classes(path):
    """Classes in a test file that define at least one test_ method."""
    try:
        tree = ast.parse(file_text(path))
    except SyntaxError:
        return []
    return [
        node.name
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and any(isinstance(b, ast.FunctionDef) and b.name.startswith("test_") for b in node.body)
    ]


def count_tests(paths):
    total = 0
    for path in paths:
        try:
            total += len(re.findall(r"^\s+def test_", Path(path).read_text(), re.M))
        except OSError:
            pass
    return total


def module_test_files(module):
    return sorted(str(p) for p in Path(ADDONS, module, "tests").glob("test_*.py"))


def models_in(path):
    text = file_text(path)
    names = set(re.findall(r"_name\s*=\s*['\"]([\w.]+)['\"]", text))
    for value in re.findall(r"_inherit\s*=\s*(\[[^\]]*\]|['\"][\w.]+['\"])", text):
        names.update(re.findall(r"['\"]([\w.]+)['\"]", value))
    return names


def manifest_depends():
    graph = {}
    for manifest in Path(ADDONS).glob("*/__manifest__.py"):
        try:
            data = ast.literal_eval(manifest.read_text())
        except (SyntaxError, ValueError):
            continue
        graph[manifest.parent.name] = data.get("depends", [])
    return graph


def dependents(modules, graph):
    reverse = {}
    for mod, deps in graph.items():
        for dep in deps:
            reverse.setdefault(dep, set()).add(mod)
    seen, stack = set(), list(modules)
    while stack:
        for child in reverse.get(stack.pop(), ()):
            if child not in seen and child not in modules:
                seen.add(child)
                stack.append(child)
    return sorted(seen)


def plan(base, head=None):
    files = changed_files(base, head)
    added = added_lines(base, head)
    by_module = {}
    for path in files:
        mod = module_of(path)
        if mod and Path(ADDONS, mod, "__manifest__.py").exists():
            by_module.setdefault(mod, []).append(path)

    changed_lines = changed_line_numbers(base, head)
    risks = []
    targeted = {}

    def risk(path, label):
        if (path, label) not in risks:
            risks.append((path, label))

    for mod, paths in sorted(by_module.items()):
        tests = module_test_files(mod)
        changed_tests = [path for path in paths if is_test_file(path)]
        sources = [
            path for path in paths
            if path.endswith(".py") and "tests" not in Path(path).parts and "migrations" not in Path(path).parts
        ]
        for path in paths:
            parts = Path(path).parts
            if "migrations" in parts:
                risk(path, "migration")
            if Path(path).name == "__manifest__.py":
                risk(path, "manifest (version/depends)")
            if "security" in parts:
                risk(path, "ACL / record rule")
            for line in added.get(path, []):
                for pattern, label in RISK_PATTERNS:
                    if pattern.search(line):
                        risk(path, label)
        for path in sources:
            text = file_text(path)
            if re.search(r"_auto\s*=\s*False|CREATE\s+(OR\s+REPLACE\s+)?VIEW", text, re.I):
                risk(path, "SQL view/report query")
            computes = stored_computes(text)
            for name in touched_functions(text, changed_lines.get(path, set())) & computes.keys():
                risk(path, f"stored compute body changed ({computes[name]}): existing rows are not recomputed")

        if changed_tests:
            classes = {c for path in changed_tests for c in test_classes(path)}
        else:
            classes = set()
            for path in sources:
                stem = Path(path).stem
                by_name = [tf for tf in tests if stem in Path(tf).stem]
                models = models_in(path)
                by_model = [tf for tf in tests if models and any(f"'{m}'" in file_text(tf) or f'"{m}"' in file_text(tf) for m in models)]
                picked = by_name or by_model
                found = {c for tf in picked for c in test_classes(tf)}
                if found and len(found) <= 10:
                    classes |= found
        targeted[mod] = {"classes": sorted(classes), "uncovered": not classes}

    graph = manifest_depends()
    modules = sorted(by_module)
    deps = dependents(modules, graph)
    module_tests = {m: count_tests(module_test_files(m)) for m in modules}
    dep_tests = sum(count_tests(module_test_files(m)) for m in deps)
    return {
        "base": git("rev-parse", "--short", base).strip(),
        "branch": git("branch", "--show-current").strip(),
        "files": len(files),
        "modules": modules,
        "targeted": targeted,
        "module_tests": module_tests,
        "risks": risks,
        "dependents": deps,
        "dependent_tests": dep_tests,
    }


def render(p):
    if not p["modules"]:
        return f"No FarmGate addon changes against {p['base']}: no Odoo tests needed."
    mods = ",".join(p["modules"])
    out = [f"FarmGate test plan - branch {p['branch'] or '(detached)'}, base {p['base']}, "
           f"{p['files']} files, modules: {mods}"]
    if p["risks"]:
        out.append("Prod-data risk:")
        for path, label in p["risks"]:
            out.append(f"  - {label}: {path}")

    tdd = [f"/{m}:{c}" for m, t in p["targeted"].items() for c in t["classes"]]
    whole = [m for m, t in p["targeted"].items() if t["uncovered"]]
    tdd += [f"/{m}" for m in whole]
    out += ["", "1. Laptop, TDD loop (after each edit):"]
    out.append(f"   make -C services/farmgate test-module MOD={mods} TAGS={','.join(tdd)}")
    if whole:
        out.append(f"   ({', '.join(whole)}: no test class maps to the change - write the test first, then rerun"
                   " fg-test-plan to narrow TAGS to it)")

    own = ",".join(f"/{m}" for m in p["modules"])
    total = sum(p["module_tests"].values())
    if total <= LAPTOP_GATE_LIMIT:
        out += ["", f"2. Laptop, module gate before push (~{total} tests):"]
        out.append(f"   make -C services/farmgate test-module MOD={mods} TAGS={own}")
    else:
        out += ["", f"2. Module gate: skip locally (~{total} tests) - Jenkins runs it on push; "
                "rerun only the classes Jenkins reports red."]

    out += [""]
    if p["risks"]:
        minutes = round(total * VM_SECONDS_PER_TEST / 60)
        target = p["branch"] or "<PR-number>"
        out.append(f"3. VM on the prod dump (risk above; push first, VPN on; ~{total} tests, ~{minutes} min):")
        out.append(f"   ~/.config/herdr/tools/vm-test.sh {target} {mods} {own} --wait")
        out.append("   Then the upgrade-path proof and data-impact snapshot on the same dump (ship-gates Gate 2).")
    else:
        out.append("3. VM: skip - no migration, manifest, ACL, stored/computed field or SQL change.")

    deps = f", including {len(p['dependents'])} dependent modules (~{p['dependent_tests']} tests)" if p["dependents"] else ""
    out += ["", f"4. Jenkins: full suite on push{deps}. Never run a module without TAGS: `-u` alone also runs"
            " every dependent's tests."]
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", help="base ref (default: merge-base with origin/main)")
    parser.add_argument("--head", help="compare base..head instead of the working tree (file contents still come from the working tree)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    root = git("rev-parse", "--show-toplevel", check=False).strip()
    if not root or not Path(root, ADDONS).is_dir():
        sys.exit("Run inside a tc-api worktree.")
    os.chdir(root)
    global HEAD
    HEAD = args.head
    base = args.base or git("merge-base", "origin/main", "HEAD").strip()
    result = plan(base, args.head)
    print(json.dumps(result, indent=2) if args.json else render(result))


if __name__ == "__main__":
    main()
