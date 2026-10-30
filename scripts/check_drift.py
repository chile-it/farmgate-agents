#!/usr/bin/env python3
"""Drift check — agents encode a snapshot of a moving codebase.

Each agent names the addons it owns (farmdigital_*). When an addon is renamed or
removed in tc-api, the agent that cites it goes stale silently. This verifies every
addon an agent references still exists in a given FarmGate checkout.

Usage:
  python scripts/check_drift.py --farmgate /path/to/tc-api
  python scripts/check_drift.py            # cwd, sibling checkout, then common locations
  FARMGATE_TC_API=/path/to/tc-api python scripts/check_drift.py

This is a structural guard, not a semantic one. It confirms three things against a real
checkout: (1) every addon a shared reference, skill or agent cites still exists, (2) every explicit source path it
cites (e.g. `models/crm.py`) still resolves, and (3) line-count claims (`~8k lines`) are
still roughly true. It does NOT verify every field/line claim. For a deep refresh, re-run
the module explorers and diff. Exits non-zero on a missing addon or a dangling source path;
stale line-counts are a warning.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / "agents"
DEFAULT_TC = [
    Path.home() / "Documents/Techcoop/tc-api",
    Path.home() / "orca/workspaces/tc-api/cetus",
]
# Addon tokens that are not literal directory names under salefarmgate/.
NON_ADDON = {"farmdigital_farming_group", "farmdigital_partner_coop_partner_credit"}
# Filenames that are templates/scaffolds in agent docs, not a specific real file to resolve.
TEMPLATE_FILES = {"__init__.py", "__manifest__.py", "post_migrate.py", "pre_migrate.py"}
LINE_TOLERANCE = 0.40  # a ~8k claim is fine anywhere in 4.8k–11.2k; flag beyond that.

CITED_PATH = re.compile(r"\b([a-z_][a-z_0-9]*(?:/[a-z_0-9.]+)+\.py)\b")
LINE_CLAIM = re.compile(r"~\s*([\d,]+)\s*(k?)\b[^\n]*?line", re.IGNORECASE)
PY_ON_LINE = re.compile(r"\b([a-z_][a-z_0-9]*\.py)\b")


def resolve_source(path: str, addons_dir: Path) -> list[Path]:
    parts = Path(path).parts
    if parts[0] == "services":
        candidates = [addons_dir.parents[2] / path]
    elif parts[0] == "salefarmgate":
        candidates = [addons_dir.parent / path]
    elif parts[0].startswith("farmdigital_"):
        candidates = [addons_dir / path]
    else:
        candidates = list(addons_dir.glob(f"*/{path}"))
    return [p for p in candidates if p.is_file()]


def check_cited_paths(text: str, md_name: str, addons_dir: Path) -> bool:
    ok = True
    for path in sorted(set(CITED_PATH.findall(text))):
        name = path.rsplit("/", 1)[-1]
        if name in TEMPLATE_FILES or "migrations/" in path or ".N" in path:
            continue
        matches = resolve_source(path, addons_dir)
        if len(matches) != 1:
            print(f"✗ {md_name}: source path `{path}` has {len(matches)} matches; "
                  "cite an existing, addon-qualified path")
            ok = False
    return ok


def check_line_claims(text: str, md_name: str, addons_dir: Path) -> None:
    """Warn when a `~Nk lines` claim near a .py name drifts beyond tolerance."""
    for line in text.splitlines():
        cm, fm = LINE_CLAIM.search(line), PY_ON_LINE.search(line)
        if not cm or not fm:
            continue
        name = fm.group(1)
        if name in TEMPLATE_FILES:
            continue
        files = list(addons_dir.rglob(name))
        if not files:
            continue
        claimed = int(cm.group(1).replace(",", "")) * (1000 if cm.group(2).lower() == "k" else 1)
        actual = max(len(f.read_text(encoding="utf-8", errors="replace").splitlines())
                     for f in files)
        if claimed and abs(actual - claimed) / claimed > LINE_TOLERANCE:
            print(f"⚠ {md_name}: claims `{name}` ≈ {claimed:,} lines; actual is "
                  f"{actual:,} (off by {abs(actual - claimed) / claimed:.0%}) — refresh the number")


def find_farmgate(explicit: str | None) -> Path | None:
    configured = explicit or os.environ.get("FARMGATE_TC_API")
    if configured:
        addons = Path(configured).expanduser() / "services/farmgate/salefarmgate"
        if not addons.is_dir():
            raise ValueError(f"No FarmGate addon directory under {configured}")
        return addons
    candidates = [Path.cwd(), *Path.cwd().parents, ROOT.parent / "tc-api", *DEFAULT_TC]
    seen = set()
    for base in candidates:
        addons = base / "services/farmgate/salefarmgate"
        if addons in seen:
            continue
        seen.add(addons)
        if addons.is_dir():
            if (addons / "farmdigital_crm/__manifest__.py").is_file():
                return addons
            print(f"SKIP candidate: incomplete FarmGate checkout at {base}")
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--farmgate", default=None, help="path to a tc-api checkout")
    args = ap.parse_args()

    try:
        addons_dir = find_farmgate(args.farmgate)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if not addons_dir:
        print("SKIP: no tc-api checkout found (pass --farmgate <path>). Not a failure.")
        return 0

    present = {p.name for p in addons_dir.iterdir() if p.is_dir()}
    ok = True
    documents = sorted([*AGENTS.glob("*.md"), *(ROOT / "references").glob("*.md"),
                        *(ROOT / "skills").glob("*/SKILL.md")])
    for md in documents:
        text = md.read_text(encoding="utf-8")
        tokens = set(re.findall(r"\bfarmdigital_[a-z_]+\b", text)) - NON_ADDON
        tokens |= set(re.findall(r"\bextension_stock_sales\b", text))
        missing = sorted(t for t in tokens if t not in present)
        if missing:
            ok = False
            print(f"✗ {str(md.relative_to(ROOT))}: references missing addon(s): {', '.join(missing)}")
        if not check_cited_paths(text, str(md.relative_to(ROOT)), addons_dir):
            ok = False
        check_line_claims(text, str(md.relative_to(ROOT)), addons_dir)  # warning only
    if not ok:
        print("\nFAIL: some agents reference addons/paths not in the checkout — refresh them.")
        return 1
    print(f"OK: every referenced addon and source path exists in {addons_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
