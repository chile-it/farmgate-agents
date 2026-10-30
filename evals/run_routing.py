#!/usr/bin/env python3
"""Routing eval — measure how accurately the agent descriptions route tasks.

Agents are prompts, and prompts silently regress. This treats routing as a
testable property: for each task in routing_cases.jsonl, a model picks the single
best agent or minimal team from the roster (name + description only) and
compares to the expected slug or set. Critical cases must all pass.

Model backend, first available:
  1. `claude -p` CLI   — uses your existing Claude Code auth, zero config (local).
  2. anthropic SDK     — via ANTHROPIC_API_KEY (CI).

Usage:
  python evals/run_routing.py                 # table + accuracy, exits 0/1
  python evals/run_routing.py --threshold 0.9
  python evals/run_routing.py --model claude-sonnet-4-6

Exits non-zero if accuracy < threshold (default 0.85) so CI can gate on it.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from common import parse_json, passed_gate, pick_backend, write_results

ROOT = Path(__file__).resolve().parent.parent
AGENTS_DIR = ROOT / "agents"
CASES = Path(__file__).resolve().parent / "routing_cases.jsonl"


def load_agents() -> dict[str, str]:
    """slug (filename stem) -> description from frontmatter."""
    agents = {}
    for md in sorted(AGENTS_DIR.glob("*.md")):
        text = md.read_text(encoding="utf-8")
        m = re.search(r"^description:\s*(.+?)\s*$", text, re.MULTILINE)
        if not m:
            print(f"WARN: {md.name} has no description", file=sys.stderr)
            continue
        agents[md.stem] = m.group(1)
    return agents


def build_prompt(agents: dict[str, str], task: str, multi: bool = False) -> str:
    roster = "\n".join(f"- {slug}: {desc}" for slug, desc in agents.items())
    if multi:
        return (
            "You are the subagent router. Select the minimal set of agents needed to handle "
            "all parts of the task using their descriptions. Output ONLY a JSON array of "
            "agent slugs, or [] if none apply. No explanation.\n\n"
            f"Agents:\n{roster}\n\nTask: {task}\n"
        )
    return (
        "You are the subagent router. Given the available agents and their "
        "descriptions, pick the SINGLE best agent for the task. Always prefer the "
        "closest agent. Answer exactly `none` ONLY when the task is clearly NOT about "
        "FarmGate or Odoo (e.g. a Go service, deployment, an unrelated product).\n\n"
        f"Agents:\n{roster}\n\n"
        f"Task: {task}\n\n"
        "Output ONLY the agent slug exactly as written above (or `none`). No explanation."
    )


def normalize(raw: str, slugs: list[str]) -> str:
    token = raw.strip().strip("`").lower()
    if token == "none":
        return token
    for slug in slugs:
        if token in (slug, slug.removeprefix("farmgate-")):
            return slug
    return "(invalid)"


def normalize_set(raw: str, slugs: list[str]) -> tuple[str, ...]:
    try:
        values = parse_json(raw)
    except (ValueError, TypeError):
        return ("(invalid)",)
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        return ("(invalid)",)
    normalized = [normalize(v, slugs) for v in values]
    if any(v not in slugs for v in normalized) or len(set(normalized)) != len(normalized):
        return ("(invalid)",)
    return tuple(sorted(normalized))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=0.85)
    ap.add_argument("--model", default="claude-sonnet-4-6",
                    help="pin a model so runs are comparable")
    ap.add_argument("--repeat", type=int, default=3,
                    help="calls per case; majority vote reduces LLM nondeterminism")
    ap.add_argument("--case", default="", help="select tasks containing this text")
    ap.add_argument("--output", help="write answers, votes and verdicts as JSONL")
    args = ap.parse_args()
    if args.repeat < 1 or not 0 <= args.threshold <= 1:
        ap.error("repeat must be positive and threshold must be between 0 and 1")

    agents = load_agents()
    slugs = list(agents)
    cases = [json.loads(line) for line in CASES.read_text().splitlines() if line.strip()]
    cases = [c for c in cases if args.case.lower() in c["task"].lower()]
    if not cases:
        ap.error("no matching cases")
    call, backend = pick_backend()
    print(
        f"Routing eval · {len(cases)} cases · {len(agents)} agents · "
        f"{args.repeat}x majority · model={args.model} · via {backend}\n"
    )

    from collections import Counter

    results = []
    for i, case in enumerate(cases, 1):
        multi = isinstance(case["expected"], list)
        answers = [call(build_prompt(agents, case["task"], multi), args.model)
                   for _ in range(args.repeat)]
        votes = [(normalize_set(a, slugs) if multi else normalize(a, slugs)) for a in answers]
        got, count = Counter(votes).most_common(1)[0]
        expected = tuple(sorted(case["expected"])) if multi else case["expected"]
        ok = got == expected and count > args.repeat / 2
        results.append(dict(case=case["task"], expected=expected, got=got, answers=answers,
                            votes=votes, ok=ok, critical=case.get("critical", False)))
        write_results(args.output, results)
        print(f"{'✓' if ok else '✗'} [{i:>2}/{len(cases)}] {case['task'][:58]} → {got}", flush=True)
    acc = sum(r["ok"] for r in results) / len(results)
    passed = passed_gate(results, args.threshold)
    print(f"\nAccuracy: {acc:.0%}; threshold: {args.threshold:.0%}; all critical cases required → "
          f"{'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
