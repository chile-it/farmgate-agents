#!/usr/bin/env python3
"""PreToolUse hook — record which FarmGate agent gets invoked, to measure adoption.

A roster of agents only pays off if it is actually used. "Is it useful?" is not answerable
from the build — only from behaviour. This logs every FarmGate subagent dispatch so that,
after a few weeks, there is real data to decide which agents to keep, refresh, or cut —
instead of guessing. An agent nobody invokes is maintenance debt, not coverage.

It fires on the Task or Agent tool (how a subagent is dispatched) and appends one TSV line per
FarmGate dispatch to the usage log (default `~/.claude/farmgate-agents-usage.log`):

    <iso-timestamp>\t<subagent_type>

Modes:
  (stdin)   PreToolUse hook — logs the dispatch, never blocks the call.
  --report  Print a count per agent, totals, and the date range from the log.

A hook must never block a tool call: any unexpected error exits 0.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path


def log_path() -> Path:
    env = os.environ.get("FARMGATE_AGENTS_USAGE_LOG")
    return Path(env) if env else Path.home() / ".claude" / "farmgate-agents-usage.log"


def run_stdin() -> int:
    try:
        payload = json.load(sys.stdin)
        tool = payload.get("tool_name") or payload.get("tool") or ""
        if tool not in {"Task", "Agent"}:
            return 0
        agent = (payload.get("tool_input", {}) or {}).get("subagent_type", "") or ""
        if "farmgate" not in agent.lower():
            return 0  # only our agents; other subagents are not ours to count
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now().isoformat(timespec='seconds')}\t{agent}\n")
        return 0
    except Exception:
        return 0  # never block a dispatch on a hook bug


def run_report() -> int:
    path = log_path()
    if not path.is_file():
        print(f"No usage log yet at {path} — dispatch history is unavailable.")
        return 0
    rows = [ln.split("\t", 1) for ln in path.read_text(encoding="utf-8").splitlines() if "\t" in ln]
    if not rows:
        print(f"Usage log {path} is empty.")
        return 0
    counts = Counter(agent for _, agent in rows)
    stamps = sorted(ts for ts, _ in rows)
    total = sum(counts.values())
    print(f"FarmGate agent usage · {total} dispatches · {len(counts)} distinct agents")
    print(f"Range: {stamps[0]} → {stamps[-1]}\n")
    width = max(len(a) for a in counts)
    for agent, n in counts.most_common():
        bar = "█" * min(n, 40)
        print(f"  {agent:<{width}}  {n:>4}  {bar}")
    print("\nAgents with 0 dispatches are maintenance debt — consider cutting them.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "--report":
        sys.exit(run_report())
    sys.exit(run_stdin())
