#!/usr/bin/env python3
"""PostToolUse hook — catch the FarmGate upgrade-breakers CI can't see.

The FarmGate code-reviewer agent carries a "Hard rules" checklist (see
`references/farmgate.md`). Most of those rules are *deterministic* — they can be grepped,
not reasoned about — yet today they only fire when someone remembers to invoke the
reviewer. This hook enforces the mechanical subset on every edit, so a rule can't be
skipped by forgetting to ask for a review.

CI runs against a dump or a fresh install; prod runs an *upgrade from live state*. These
are exactly the changes that pass CI and still abort the prod deploy. Each finding names
*when* it bites.

Checks (only on files under `services/farmgate/`):
  🔴 ORM call in a migration file (`env[`, `browse(`, `search(`, `create(`, `write(`, …)
  🔴 Migration folder version ≤ origin/main manifest version (Odoo skips equal versions)
  🔴 `__manifest__.py` version bumped with no paired `migrations/<new-version>/` folder
  🔴 test module not imported in `tests/__init__.py` (Odoo never loads it, the tests never run)
  🟡 `flush_all()` (drains ALL envs on the cursor — scoped flush was almost always meant)
  🟡 `@skip` / `skipUnless` / `pytest.mark.skip` in a test file (hides authz regressions)
  🟡 Vietnamese text in a `.py` comment/string (repo rule: all comments in English)

Modes:
  (stdin)                 Claude Code PostToolUse hook — reads the payload from stdin.
  --check <service-root>  Manual/CI — scan a FarmGate service dir; exit 1 on any 🔴.

A hook bug must never block editing: in stdin mode any unexpected error exits 0.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

# --- patterns -------------------------------------------------------------------------

# ORM entry points that throw during a migration (registry not reliably loaded on prod).
# cr.execute() raw SQL is the sanctioned path and is deliberately absent here.
ORM_PATTERNS = [
    (r"\benv\[", "env[model]"),
    (r"\.browse\(", ".browse()"),
    (r"\.search\(", ".search()"),
    (r"\.search_read\(", ".search_read()"),
    (r"\.search_count\(", ".search_count()"),
    (r"(?<!cr)\.create\(", ".create()"),
    (r"(?<!cr)\.write\(", ".write()"),
    (r"\.unlink\(", ".unlink()"),
    (r"\.sudo\(", ".sudo()"),
]
SKIP_PATTERNS = [r"@skip\b", r"@unittest\.skip", r"skipUnless", r"pytest\.mark\.skip"]
# Vietnamese-specific letters — the Latin-with-diacritics that English never uses.
VN_CHARS = re.compile(
    r"[ăâđêôơưĂÂĐÊÔƠƯàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]"
)
VERSION_RE = re.compile(r"""["']version["']\s*:\s*["']([\d.]+)["']""")
MANIFEST = "__manifest__.py"


def version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split(".") if x.isdigit())


# --- git helpers ----------------------------------------------------------------------


def repo_root(start: Path) -> Path | None:
    for d in [start, *start.parents]:
        if (d / ".git").exists():
            return d
    return None


def git_show_main(root: Path, relpath: str) -> str | None:
    """Content of <relpath> at origin/main, or None if unavailable."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "show", f"origin/main:{relpath}"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        return out.stdout if out.returncode == 0 else None
    except Exception:
        return None


def manifest_version(text: str) -> str | None:
    m = VERSION_RE.search(text or "")
    return m.group(1) if m else None


# --- addon / migration geometry -------------------------------------------------------


def addon_root_of(path: Path) -> Path | None:
    """The addon dir (the one holding __manifest__.py) that contains `path`."""
    for d in [path, *path.parents]:
        if (d / MANIFEST).is_file():
            return d
    return None


def migration_folder_version(path: Path) -> str | None:
    """If `path` is inside migrations/<version>/, return <version>."""
    parts = path.parts
    if "migrations" in parts:
        i = parts.index("migrations")
        if i + 1 < len(parts):
            return parts[i + 1]
    return None


# --- individual checks (return list of (severity, message)) ---------------------------


def check_orm_in_migration(path: Path, text: str):
    if "migrations" not in path.parts or path.suffix != ".py" or path.name == "__init__.py":
        return []
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        for pat, label in ORM_PATTERNS:
            if re.search(pat, line):
                hits.append((lineno, label, line.strip()))
                break
    if not hits:
        return []
    lines = [
        "🔴 ORM in a migration — this raises KeyError on the PROD upgrade (the registry "
        "isn't reliably loaded during migration). CI uses a dump/fresh-install so it won't "
        "catch it. Use raw `cr.execute(...)` SQL instead.",
    ]
    for lineno, label, src in hits[:6]:
        lines.append(f"  - {path.name}:{lineno}  {label}  ›  {src[:90]}")
    return [("blocker", "\n".join(lines))]


def check_migration_version(path: Path):
    folder_ver = migration_folder_version(path)
    if not folder_ver:
        return []
    addon = addon_root_of(path)
    root = repo_root(path)
    if not addon or not root:
        return []
    rel = (addon / MANIFEST).resolve().relative_to(root.resolve()).as_posix()
    main_text = git_show_main(root, rel)
    if main_text is None:
        return []
    main_ver = manifest_version(main_text)
    if not main_ver:
        return []
    if version_tuple(folder_ver) <= version_tuple(main_ver):
        return [(
            "blocker",
            f"🔴 Migration folder `{folder_ver}` is ≤ origin/main manifest version "
            f"`{main_ver}` for `{addon.name}`. Odoo compares DB vs code version: equal or "
            f"lower → the upgrade is SILENTLY SKIPPED and your migration never runs. Rename "
            f"the folder (and bump the manifest) strictly above `{main_ver}`.",
        )]
    return []


def check_manifest_pairing(path: Path, text: str):
    if path.name != MANIFEST or "farmgate" not in path.as_posix():
        return []
    addon = path.parent
    root = repo_root(path)
    new_ver = manifest_version(text)
    if not new_ver or not root:
        return []
    rel = path.resolve().relative_to(root.resolve()).as_posix()
    main_text = git_show_main(root, rel)
    old_ver = manifest_version(main_text) if main_text is not None else None
    if old_ver is None or old_ver == new_ver:
        return []  # not a bump (or no baseline to compare)
    out = []
    if version_tuple(new_ver) <= version_tuple(old_ver):
        out.append((
            "blocker",
            f"🔴 `{addon.name}` manifest `{old_ver}` → `{new_ver}` is not a strict bump. "
            f"Odoo skips an equal/lower version silently.",
        ))
    folder = addon / "migrations" / new_ver
    if not folder.is_dir():
        out.append((
            "blocker",
            f"🔴 `{addon.name}` manifest bumped `{old_ver}` → `{new_ver}` with no paired "
            f"`migrations/{new_ver}/` folder. A standalone bump makes a LATER migration skip "
            f"(DB==code → no upgrade runs). Pair every bump with its migration folder, or "
            f"revert the bump.",
        ))
    return out


def check_flush_all(path: Path, text: str):
    if path.suffix != ".py":
        return []
    hits = [i for i, ln in enumerate(text.splitlines(), 1) if "flush_all(" in ln]
    if not hits:
        return []
    return [(
        "warning",
        f"🟡 `flush_all()` at {path.name}:{hits[0]} drains ALL envs on the cursor, not just "
        f"this model. If you meant to flush before a side-effect, use scoped "
        f"`flush_recordset([...])` / `flush_model()`. Confirm the wide scope is intended.",
    )]


def check_test_skip(path: Path, text: str):
    if not (path.name.startswith("test_") or "tests" in path.parts):
        return []
    for lineno, line in enumerate(text.splitlines(), 1):
        for pat in SKIP_PATTERNS:
            if re.search(pat, line):
                return [(
                    "warning",
                    f"🟡 Test skip at {path.name}:{lineno} — `{line.strip()[:70]}`. Skipping a "
                    f"FarmGate test hides authz/regression failures; the usual root cause is a "
                    f"test depending on CI-dump rows instead of seeding its own data in setUp. "
                    f"Fix the seed, don't skip.",
                )]
    return []


def check_vietnamese(path: Path, text: str):
    if path.suffix != ".py":
        return []
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if VN_CHARS.search(line):
            hits.append((lineno, line.strip()))
    if not hits:
        return []
    lines = ["🟡 Vietnamese text in a .py file (repo rule: all comments/docstrings/strings "
             "in English):"]
    for lineno, src in hits[:5]:
        lines.append(f"  - {path.name}:{lineno}  ›  {src[:80]}")
    return [("warning", "\n".join(lines))]


IMPORT_FROM_DOT = re.compile(r"^\s*from\s+\.\s+import\s+(\([^)]*\)|[^\n]+)", re.M)
IMPORT_FROM_MODULE = re.compile(r"^\s*from\s+\.(\w+)\s+import\b", re.M)


def imported_siblings(init_text: str) -> set[str]:
    """Module names a package `__init__.py` imports with relative imports."""
    code = "\n".join(line.split("#", 1)[0] for line in init_text.splitlines())
    names = {m.group(1) for m in IMPORT_FROM_MODULE.finditer(code)}
    for m in IMPORT_FROM_DOT.finditer(code):
        for part in m.group(1).strip("()").replace("\n", " ").split(","):
            token = part.strip().split(" as ")[0].strip()
            if token:
                names.add(token)
    return names


def check_test_registered(path: Path, text: str):
    if path.suffix != ".py" or not path.name.startswith("test_") or path.parent.name != "tests":
        return []
    init = path.parent / "__init__.py"
    if init.is_file() and path.stem in imported_siblings(init.read_text(encoding="utf-8", errors="replace")):
        return []
    return [(
        "blocker",
        f"🔴 `{path.name}` is not imported in `tests/__init__.py`. Odoo only loads test modules "
        f"that package imports, so these tests never run and CI stays green. Add "
        f"`from . import {path.stem}`.",
    )]


def run_all_checks(path: Path, text: str):
    findings = []
    findings += check_orm_in_migration(path, text)
    findings += check_migration_version(path)
    findings += check_manifest_pairing(path, text)
    findings += check_flush_all(path, text)
    findings += check_test_skip(path, text)
    findings += check_vietnamese(path, text)
    findings += check_test_registered(path, text)
    return findings


# --- entry points ---------------------------------------------------------------------


def is_farmgate_source(path: Path) -> bool:
    parts = path.parts
    return path.suffix == ".py" and any(
        parts[i:i + 3] == ("services", "farmgate", "salefarmgate")
        for i in range(len(parts) - 2)
    )


def run_stdin() -> int:
    try:
        payload = json.load(sys.stdin)
        fp = payload.get("tool_input", {}).get("file_path", "")
        if not fp:
            return 0
        path = Path(fp).resolve()
        if not is_farmgate_source(path) or not path.is_file():
            return 0
        text = path.read_text(encoding="utf-8", errors="replace")
        findings = run_all_checks(path, text)
        if path.name == "__init__.py" and path.parent.name == "tests":
            for sibling in sorted(path.parent.glob("test_*.py")):
                findings += check_test_registered(sibling, "")
        if findings:
            print("\n\n".join(msg for _, msg in findings), file=sys.stderr)
            return 2  # surface to Claude; the edit already applied (PostToolUse)
        return 0
    except Exception:
        return 0  # never block editing on a hook bug


def run_check(root_arg: str) -> int:
    root = Path(root_arg).resolve()
    addons = root / "salefarmgate"
    if not addons.is_dir():
        print(f"no salefarmgate/ under {root}", file=sys.stderr)
        return 2
    blockers = warnings = 0
    for py in addons.rglob("*.py"):
        try:
            text = py.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for sev, msg in run_all_checks(py, text):
            print(msg)
            print()
            if sev == "blocker":
                blockers += 1
            else:
                warnings += 1
    print(f"check_migration_safety: {blockers} blocker(s), {warnings} warning(s)")
    return 1 if blockers else 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--check":
        sys.exit(run_check(sys.argv[2]))
    sys.exit(run_stdin())
