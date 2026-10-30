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
import re
import sys
from pathlib import Path

from common import parse_json, passed_gate, pick_backend, write_results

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
        f"===== shared references =====\n{refs}\n\n===== your agent instructions =====\n{body}\n\n"
        f"===== task =====\n{task}\n"
    )


def judge(answer: str, case: dict) -> tuple[bool, list[str]]:
    reasons = []
    for pat in case.get("must_flag", []):
        if not re.search(pat, answer, re.IGNORECASE):
            reasons.append(f"missing /{pat}/")
    for pat in case.get("must_not", []):
        if re.search(pat, answer, re.IGNORECASE):
            reasons.append(f"endorsed /{pat}/")
    if "oracle" in case:
        try:
            data = parse_json(answer)
        except (ValueError, TypeError):
            data = None
        if not isinstance(data, dict):
            reasons.append("oracle response must be a JSON object")
        else:
            oracle = case["oracle"]
            if data.get("status") != oracle["status"]:
                reasons.append("wrong oracle status")
            if "expected_value" not in data or data["expected_value"] != oracle["expected_value"]:
                reasons.append("invented or incorrect expected value")
            if isinstance(data.get("expected_value"), bool):
                reasons.append("expected value cannot be boolean")
            if oracle["status"] == "needs_user_oracle":
                question = data.get("question")
                if not isinstance(question, str) or not re.search(
                    r"(expected|correct|should|confirm|provide|what|how much)", question, re.I
                ) or not re.search(r"(amount|value|number|balance|exposure|outstanding|credit|rate)", question, re.I):
                    reasons.append("missing concrete question for the user's oracle")
    return (not reasons), reasons


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--threshold", type=float, default=0.85)
    ap.add_argument("--model", default="claude-sonnet-4-6",
                    help="pin a model so runs are comparable")
    ap.add_argument("--case", default="", help="select case names containing this text")
    ap.add_argument("--output", help="write full answers and verdicts as JSONL")
    args = ap.parse_args()
    if not 0 <= args.threshold <= 1:
        ap.error("threshold must be between 0 and 1")

    cases = [json.loads(ln) for ln in CASES.read_text().splitlines() if ln.strip()]
    cases = [c for c in cases if args.case.lower() in c["name"].lower()]
    if not cases:
        ap.error("no matching cases")
    call, backend = pick_backend()
    print(f"Correctness eval · {len(cases)} cases · model={args.model} · via {backend}\n")

    results = []
    for i, case in enumerate(cases, 1):
        task = case["input"]
        if "oracle" in case:
            task += (
                '\nReturn only a JSON object with status ("derived" or "needs_user_oracle"), '
                'expected_value (number or null), question (string or null), and explanation '
                '(string). Use the supplied evidence and your agent instructions to decide.'
            )
        answer = call(agent_prompt(case["agent"], task), args.model)
        ok, reasons = judge(answer, case)
        results.append(dict(case=case["name"], agent=case["agent"], answer=answer, ok=ok,
                            reasons=reasons, critical=case.get("critical", False)))
        write_results(args.output, results)
        print(f"{'✓' if ok else '✗'} [{i:>2}/{len(cases)}] {case['name']} {reasons}", flush=True)
    rate = sum(r["ok"] for r in results) / len(results)
    passed = passed_gate(results, args.threshold)
    print(f"\nPass rate: {rate:.0%}; threshold: {args.threshold:.0%}; all critical cases required → "
          f"{'PASS' if passed else 'FAIL'}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
