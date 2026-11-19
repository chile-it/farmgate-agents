#!/usr/bin/env python3
"""Classify what reviewers caught on past FarmGate PRs against the gates that should have caught it.

Usage:  python evals/classify_lead_catch.py [--raw FILE] [--out FILE] [--model sonnet] [--workers 6]

Input is raw.jsonl from collect_lead_catch.py. For every PR a model extracts the distinct review
findings and tags each with one category from CATEGORIES. Output is one JSON line per finding in
evals/lead_catch_findings.jsonl (short summaries only, never raw review text). Then run
`python evals/classify_lead_catch.py --report` to print the distribution.
"""
from __future__ import annotations

import argparse
import collections
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_RAW = Path.home() / ".cache/farmgate-agents/lead-catch/raw.jsonl"
DEFAULT_OUT = HERE / "lead_catch_findings.jsonl"

CATEGORIES = {
    "test-weak": "test missing, weak, self-recomputed oracle, not hermetic, no mutation/journey/ACL actor, @skip (ship-gates Gate 1.3)",
    "code-rule": "breaks a code-review or architecture rule: ORM in migration, flush scope, sudo/ACL, float ==, ungated write side effect, N+1 (Gate 1.4)",
    "sibling-consumer": "sibling path, paired leg, other caller/consumer, API/MCP/doc/README left stale (Gates 1.5 and 3)",
    "upgrade-data": "migration, backfill, upgrade path, stored field refresh trigger, prod-dump behaviour (Gate 2)",
    "money-oracle": "a number, formula, rounding or FX rule that is wrong or whose expected value was never confirmed (Gate 4)",
    "blast-rollback": "no rollback class, flag, observability or post-deploy check (Gate 5)",
    "alignment": "wrong approach, scope, job or ownership; decision not agreed (design-loop, ship-ready step 0)",
    "evidence-process": "missing proof, E2E, CI state, PR body claim not backed by a run (ship-ready, pr-readiness)",
    "nit": "naming, comment, style, wording",
    "other": "anything else",
}

PROMPT = """You analyse code-review comments left on one merged pull request in a FarmGate (Odoo 16) monorepo.
Extract the DISTINCT review findings (a point the reviewer wanted changed, flagged as a risk, or asked to be proven). Ignore plain approvals, merge-order notes, CI status chatter and replies by the author.
Merge duplicates (the same point raised in several comments or rounds is one finding).

For each finding output one JSON object with keys:
- summary: at most 25 words, plain English, no PR-internal jargon you cannot explain
- severity: "must-fix" | "should-fix" | "nit" | "question"
- category: exactly one of: {categories}
- reviewer: the login that raised it first
- fixed: true if a later comment or the thread shows the author changed code or the PR body for it, else false, or null if unclear

Categories:
{category_help}

Output a JSON array only, no prose. Use [] when there is no finding.

PR #{number}: {title}

COMMENTS (oldest first):
{comments}
"""


def render(row: dict, limit: int = 14000) -> str:
    parts = []
    for c in row["comments"]:
        where = f" {c['path']}:{c.get('line')}" if c.get("path") else ""
        parts.append(f"[{c['by']} {c['kind']}{where}] {c['body'].strip()}")
    text = "\n\n".join(parts)
    return text[:limit] + ("\n[…truncated]" if len(text) > limit else "")


def classify(row: dict, model: str) -> list[dict]:
    prompt = PROMPT.format(
        categories=" | ".join(CATEGORIES),
        category_help="\n".join(f"- {k}: {v}" for k, v in CATEGORIES.items()),
        number=row["number"],
        title=row["title"],
        comments=render(row),
    )
    proc = subprocess.run(
        ["claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
         "--no-session-persistence", "--setting-sources", ""],
        input=prompt, capture_output=True, text=True,
    )
    text = proc.stdout.strip()
    start, end = text.find("["), text.rfind("]")
    try:
        items = json.loads(text[start : end + 1])
    except ValueError:
        print(f"PR {row['number']}: unparseable model output", file=sys.stderr)
        return []
    for item in items:
        item["pr"] = row["number"]
        item["title"] = row["title"]
        if item.get("category") not in CATEGORIES:
            item["category"] = "other"
    return items


def report(path: Path) -> None:
    findings = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    substantive = [f for f in findings if f["severity"] in ("must-fix", "should-fix")]
    print(f"{len(findings)} findings, {len(substantive)} must/should-fix, {len({f['pr'] for f in findings})} PRs")
    for label, rows in (("all", findings), ("must/should-fix", substantive)):
        print(f"\n{label}:")
        for cat, n in collections.Counter(f["category"] for f in rows).most_common():
            print(f"  {cat:18} {n:4}  {100 * n // max(len(rows), 1):3}%")
    print("\nby reviewer (must/should-fix):")
    by = collections.defaultdict(collections.Counter)
    for f in substantive:
        by[f.get("reviewer", "?")][f["category"]] += 1
    for who, cnt in by.items():
        print(f"  {who}: {dict(cnt.most_common())}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=str(DEFAULT_RAW))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--model", default="sonnet")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--report", action="store_true", help="only print the distribution of --out")
    args = ap.parse_args()
    out = Path(args.out)
    if args.report:
        report(out)
        return 0
    rows = [json.loads(line) for line in Path(args.raw).read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = [r for r in rows if r["comments"]]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda r: classify(r, args.model), rows))
    with out.open("w", encoding="utf-8") as fh:
        for items in results:
            for item in items:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
    report(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
