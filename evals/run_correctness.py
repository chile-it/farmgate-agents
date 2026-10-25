#!/usr/bin/env python3
"""Correctness eval — does an agent actually catch what it promises to catch?

Routing (`run_routing.py`) proves the right agent is *picked*. This proves the picked
agent does the right *thing*: each case plants a known FarmGate footgun in the input,
runs the agent on it (its real prompt body + the references it cites), and asserts the
agent's answer surfaces the expected signal — and, optionally, does NOT endorse the
anti-pattern. A prompt edit that quietly weakens an invariant shows up as a dropped score.

Case schema (`correctness_cases.jsonl`), one JSON object per line:
  name       human label
  agent      agent slug (filename stem) to run
  input      the planted change / question handed to the agent
  must_flag  list of regexes — ALL must match the answer (case-insensitive)
  must_not   list of regexes — NONE may match (optional; catches an agent endorsing the bug)

Model backend, first available: the `claude` CLI (your Claude Code auth, zero config),
else the `anthropic` SDK via ANTHROPIC_API_KEY (CI).

Usage:
  python evals/run_correctness.py
  python evals/run_correctness.py --threshold 1.0 --model claude-opus-4-8

Exits non-zero if pass-rate < threshold (default 0.85) so CI can gate on it.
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
REFS_DIR = ROOT / "references"
CASES = Path(__file__).resolve().parent / "correctness_cases.jsonl"


def agent_prompt(slug: str, task: str) -> str:
    """Reconstruct what the agent 'is' — its body + the references it cites — then ask it."""
    md = (AGENTS_DIR / f"{slug}.md").read_text(encoding="utf-8")
    body = re.sub(r"^---\n.*?\n---\n", "", md, count=1, flags=re.DOTALL)
    refs = ""
    for ref in dict.fromkeys(re.findall(r"references/([a-z_]+\.md)", md)):  # dedupe, keep order
        p = REFS_DIR / ref
        if p.exists():
            refs += f"\n\n===== references/{ref} =====\n{p.read_text(encoding='utf-8')}"
    return (
        "You are the following FarmGate subagent. Act exactly as your instructions say and "
        "apply your project knowledge. Be concrete.\n\n"
        f"===== your agent instructions =====\n{body}{refs}\n\n"
        f"===== task =====\n{task}\n"
    )


def call_claude_cli(prompt: str, model: str | None) -> str:
    cmd = ["claude", "-p", prompt]
    if model:
        cmd += ["--model", model]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    return out.stdout.strip()


def call_sdk(prompt: str, model: str | None) -> str:
    import anthropic  # lazy

    client = anthropic.Anthropic()
    resp = client.messages.create(
        model=model or "claude-sonnet-4-6",
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )
    return "".join(b.text for b in resp.content if b.type == "text").strip()


def pick_backend():
    if shutil.which("claude"):
        return call_claude_cli, "claude CLI"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return call_sdk, "anthropic SDK"
    print("ERROR: no backend — install the `claude` CLI or set ANTHROPIC_API_KEY.",
          file=sys.stderr)
    sys.exit(2)


def judge(answer: str, case: dict) -> tuple[bool, list[str]]:
    reasons = []
    for pat in case.get("must_flag", []):
        if not re.search(pat, answer, re.IGNORECASE):
            reasons.append(f"missing /{pat}/")
    for pat in case.get("must_not", []):
        if re.search(pat, answer, re.IGNORECASE):
            reasons.append(f"endorsed /{pat}/")
    return (not reasons), reasons


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=0.85)
    ap.add_argument("--model", default="claude-sonnet-4-6",
                    help="pin a model so runs are comparable")
    args = ap.parse_args()

    cases = [json.loads(ln) for ln in CASES.read_text().splitlines() if ln.strip()]
    call, backend = pick_backend()
    print(f"Correctness eval · {len(cases)} cases · model={args.model} · via {backend}\n")

    fails = []
    for i, case in enumerate(cases, 1):
        answer = call(agent_prompt(case["agent"], case["input"]), args.model)
        ok, reasons = judge(answer, case)
        if not ok:
            fails.append((case["name"], reasons))
        mark = "✓" if ok else "✗"
        print(f"{mark} [{i:>2}/{len(cases)}] {case['name'][:56]:<56} ({case['agent']})")

    rate = (len(cases) - len(fails)) / len(cases)
    print(f"\nPass rate: {rate:.0%}  ({len(cases) - len(fails)}/{len(cases)})")
    if fails:
        print("\nFailures (case · why):")
        for name, reasons in fails:
            print(f"  - {name}: {', '.join(reasons)}")
    print(f"\nThreshold: {args.threshold:.0%} → {'PASS' if rate >= args.threshold else 'FAIL'}")
    return 0 if rate >= args.threshold else 1


if __name__ == "__main__":
    sys.exit(main())
