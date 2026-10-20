#!/usr/bin/env python3
"""Routing eval — measure how accurately the agent descriptions route tasks.

Agents are prompts, and prompts silently regress. This treats routing as a
testable property: for each task in routing_cases.jsonl, a model picks the single
best agent from the roster (by name + description only, exactly what Claude sees
when it auto-selects a subagent) and we compare to the expected slug.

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
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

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


def build_prompt(agents: dict[str, str], task: str) -> str:
    roster = "\n".join(f"- {slug}: {desc}" for slug, desc in agents.items())
    return (
        "You are the subagent router. Given the available agents and their "
        "descriptions, pick the SINGLE best agent for the task. Always prefer the "
        "closest agent. Answer exactly `none` ONLY when the task is clearly NOT about "
        "FarmGate or Odoo (e.g. a Go service, deployment, an unrelated product).\n\n"
        f"Agents:\n{roster}\n\n"
        f"Task: {task}\n\n"
        "Output ONLY the agent slug exactly as written above (or `none`). No explanation."
    )


def call_claude_cli(prompt: str, model: str | None) -> str:
    cmd = ["claude", "-p", prompt]
    if model:
        cmd += ["--model", model]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    return out.stdout.strip()


def call_sdk(prompt: str, model: str | None) -> str:
    import anthropic  # lazy

    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=model or "claude-sonnet-4-6",
        max_tokens=32,
        messages=[{"role": "user", "content": prompt}],
    )
    return "".join(b.text for b in resp.content if b.type == "text").strip()


def pick_backend():
    if shutil.which("claude"):
        return call_claude_cli, "claude CLI"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return call_sdk, "anthropic SDK"
    print(
        "ERROR: no backend — install the `claude` CLI or set ANTHROPIC_API_KEY.",
        file=sys.stderr,
    )
    sys.exit(2)


def normalize(raw: str, slugs: list[str]) -> str:
    low = raw.lower()
    # Match the full slug or its `farmgate-`-stripped short form (the model often
    # drops the common prefix). Longest-first so a specific slug wins over a short one.
    for slug in sorted(slugs, key=len, reverse=True):
        if slug in low or slug.replace("farmgate-", "") in low:
            return slug
    if "none" in low:
        return "none"
    return raw.strip() or "(empty)"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=0.85)
    ap.add_argument("--model", default="claude-sonnet-4-6",
                    help="pin a model so runs are comparable")
    ap.add_argument("--repeat", type=int, default=3,
                    help="calls per case; majority vote reduces LLM nondeterminism")
    args = ap.parse_args()

    agents = load_agents()
    slugs = list(agents)
    cases = [json.loads(line) for line in CASES.read_text().splitlines() if line.strip()]
    call, backend = pick_backend()
    print(
        f"Routing eval · {len(cases)} cases · {len(agents)} agents · "
        f"{args.repeat}x majority · model={args.model} · via {backend}\n"
    )

    from collections import Counter

    misses = []
    for i, case in enumerate(cases, 1):
        votes = [
            normalize(call(build_prompt(agents, case["task"]), args.model), slugs)
            for _ in range(args.repeat)
        ]
        got = Counter(votes).most_common(1)[0][0]
        ok = got == case["expected"]
        if not ok:
            misses.append((case["task"], case["expected"], got))
        mark = "✓" if ok else "✗"
        print(f"{mark} [{i:>2}/{len(cases)}] {case['task'][:58]:<58} → {got}")

    acc = (len(cases) - len(misses)) / len(cases)
    print(f"\nAccuracy: {acc:.0%}  ({len(cases) - len(misses)}/{len(cases)})")
    if misses:
        print("\nMisroutes (task · expected · got):")
        for task, exp, got in misses:
            print(f"  - {task}\n      expected {exp}, got {got}")
    print(f"\nThreshold: {args.threshold:.0%} → {'PASS' if acc >= args.threshold else 'FAIL'}")
    return 0 if acc >= args.threshold else 1


if __name__ == "__main__":
    sys.exit(main())
