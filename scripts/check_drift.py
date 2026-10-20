#!/usr/bin/env python3
"""Drift check — agents encode a snapshot of a moving codebase.

Each agent names the addons it owns (farmdigital_*). When an addon is renamed or
removed in tc-api, the agent that cites it goes stale silently. This verifies every
addon an agent references still exists in a given FarmGate checkout.

Usage:
  python scripts/check_drift.py --farmgate /path/to/tc-api
  python scripts/check_drift.py            # tries common tc-api locations

This is a structural guard, not a semantic one: it confirms the addon still exists,
not that every field/line-number claim is current. For deep refresh, re-run the
module explorers and diff. Exits non-zero if any referenced addon is missing.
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
    missing_any = False
    for md in sorted(AGENTS.glob("*.md")):
        text = md.read_text(encoding="utf-8")
        tokens = set(re.findall(r"\bfarmdigital_[a-z_]+\b", text)) - NON_ADDON
        tokens |= set(re.findall(r"\bextension_stock_sales\b", text))
        missing = sorted(t for t in tokens if t not in present)
        if missing:
            missing_any = True
            print(f"✗ {md.name}: references missing addon(s): {', '.join(missing)}")
    if missing_any:
        print("\nFAIL: some agents reference addons not in the checkout — refresh them.")
        return 1
    print(f"OK: every referenced addon exists in {addons_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
