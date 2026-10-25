#!/usr/bin/env python3
"""Drift check — agents encode a snapshot of a moving codebase.

Each agent names the addons it owns (farmdigital_*). When an addon is renamed or
removed in tc-api, the agent that cites it goes stale silently. This verifies every
addon an agent references still exists in a given FarmGate checkout.

Usage:
  python scripts/check_drift.py --farmgate /path/to/tc-api
  python scripts/check_drift.py            # tries common tc-api locations

This is a structural guard, not a semantic one. It confirms three things against a real
checkout: (1) every addon an agent cites still exists, (2) every explicit source path it
cites (e.g. `models/crm.py`) still resolves, and (3) line-count claims (`~8k lines`) are
still roughly true. It does NOT verify every field/line claim. For a deep refresh, re-run
the module explorers and diff. Exits non-zero on a missing addon or a dangling source path;
stale line-counts are a warning.
"""
from __future__ import annotations

import argparse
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
NON_ADDON = {"farmdigital_farming_group"}
# Filenames that are templates/scaffolds in agent docs, not a specific real file to resolve.
TEMPLATE_FILES = {"__init__.py", "__manifest__.py", "post_migrate.py", "pre_migrate.py"}
LINE_TOLERANCE = 0.40  # a ~8k claim is fine anywhere in 4.8k–11.2k; flag beyond that.

CITED_PATH = re.compile(r"\b([a-z_][a-z_0-9]*(?:/[a-z_0-9.]+)+\.py)\b")
LINE_CLAIM = re.compile(r"~\s*([\d,]+)\s*(k?)\b[^\n]*?line", re.IGNORECASE)
PY_ON_LINE = re.compile(r"\b([a-z_][a-z_0-9]*\.py)\b")


def check_cited_paths(text: str, md_name: str, addons_dir: Path) -> bool:
    """Every explicit a/b/c.py path an agent cites must resolve by basename. Returns ok."""
    ok = True
    for path in sorted(set(CITED_PATH.findall(text))):
        name = path.rsplit("/", 1)[-1]
        if name in TEMPLATE_FILES or "migrations/" in path or ".N" in path:
            continue
        if not any(addons_dir.rglob(name)):
            print(f"✗ {md_name}: cites source path `{path}` — no file named `{name}` exists")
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
    cands = [Path(explicit)] if explicit else DEFAULT_TC
    for base in cands:
        addons = base / "services/farmgate/salefarmgate"
        if addons.is_dir():
            return addons
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--farmgate", default=None, help="path to a tc-api checkout")
    args = ap.parse_args()

    addons_dir = find_farmgate(args.farmgate)
    if not addons_dir:
        print("SKIP: no tc-api checkout found (pass --farmgate <path>). Not a failure.")
        return 0

    present = {p.name for p in addons_dir.iterdir() if p.is_dir()}
    ok = True
    for md in sorted(AGENTS.glob("*.md")):
        text = md.read_text(encoding="utf-8")
        tokens = set(re.findall(r"\bfarmdigital_[a-z_]+\b", text)) - NON_ADDON
        tokens |= set(re.findall(r"\bextension_stock_sales\b", text))
        missing = sorted(t for t in tokens if t not in present)
        if missing:
            ok = False
            print(f"✗ {md.name}: references missing addon(s): {', '.join(missing)}")
        if not check_cited_paths(text, md.name, addons_dir):
            ok = False
        check_line_claims(text, md.name, addons_dir)  # warning only
    if not ok:
        print("\nFAIL: some agents reference addons/paths not in the checkout — refresh them.")
        return 1
    print(f"OK: every referenced addon and source path exists in {addons_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
