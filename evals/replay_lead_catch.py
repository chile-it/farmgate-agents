#!/usr/bin/env python3
"""Replay past FarmGate PRs: would a gated review have caught what the first human review caught?

For each selected merged PR the diff is rebuilt as it stood when the first human review landed.
Two reviewers read that diff in a checkout of the same commit:
  plain  a generic senior reviewer, no FarmGate knowledge
  gates  the ship-gates rules (Code Reviewer, Gate 1.3 test assessment, 1.5 consumers, Gate 3 scope
         map) plus the stored_field_audit table, applied inline, no subagents
A judge model then marks each finding that first human review raised as caught, partial or missed
in each reviewer's output. The question is whether `gates` recalls more than `plain`.

Usage:
  python evals/replay_lead_catch.py select [--limit 12] [--repo-clone DIR]
  python evals/replay_lead_catch.py run    [--workers 3] [--model opus]
  python evals/replay_lead_catch.py judge  [--model sonnet]
  python evals/replay_lead_catch.py report

State lives in ~/.cache/farmgate-agents/replay (review text and diffs stay out of git). `report`
prints recall per reviewer and per category and writes evals/replay_results.json with only the
short finding summaries and verdicts.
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
sys.path.insert(0, str(HERE))
from classify_lead_catch import CATEGORIES, classify  # noqa: E402
from collect_lead_catch import REPO, human, paginated  # noqa: E402

PLUGIN = HERE.parent
STATE = Path.home() / ".cache/farmgate-agents/replay"
CASES = STATE / "cases.json"
FINDINGS = HERE / "lead_catch_findings.jsonl"
RESULTS = HERE / "replay_results.json"
MAX_DIFF_CHARS = 90_000
MAX_DIFF_LINES = 1800


def sh(*args: str, cwd: Path | None = None, check: bool = True) -> str:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=check).stdout


def parse_json_array(text: str) -> list:
    start, end = text.find("["), text.rfind("]")
    try:
        data = json.loads(text[start : end + 1])
    except ValueError:
        return []
    return data if isinstance(data, list) else []


# --- select ----------------------------------------------------------------------------


def first_round(number: int, author: str) -> tuple[str, list[dict]] | None:
    """The commit the first human review was written against, and every comment on that commit."""
    items = []
    for c in paginated(f"repos/{REPO}/pulls/{number}/comments"):
        if human(c, author):
            items.append((c["created_at"], c["original_commit_id"],
                          {"kind": "inline", "by": c["user"]["login"], "path": c.get("path"), "line": c.get("line"), "body": c["body"]}))
    for r in paginated(f"repos/{REPO}/pulls/{number}/reviews"):
        if human(r, author) and (r.get("body") or "").strip() and r.get("commit_id") and r.get("submitted_at"):
            items.append((r["submitted_at"], r["commit_id"], {"kind": "review", "by": r["user"]["login"], "body": r["body"]}))
    if not items:
        return None
    items.sort(key=lambda x: x[0])
    commit = items[0][1]
    return commit, [c for _, sha, c in items if sha == commit]


def cmd_select(args) -> int:
    clone = Path(args.repo_clone).expanduser()
    findings = [json.loads(line) for line in FINDINGS.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_pr = collections.Counter(f["pr"] for f in findings if f["severity"] in ("must-fix", "should-fix"))
    sh("git", "-C", str(clone), "fetch", "-q", "origin", "main")
    cases = []
    for number, _ in by_pr.most_common():
        if len(cases) >= args.limit:
            break
        meta = json.loads(sh("gh", "pr", "view", str(number), "--repo", REPO, "--json", "title,baseRefName,author"))
        if meta["baseRefName"] != "main":
            continue
        found = first_round(number, meta["author"]["login"])
        if not found:
            continue
        commit, comments = found
        if subprocess.run(["git", "-C", str(clone), "cat-file", "-e", commit], capture_output=True).returncode != 0:
            fetched = subprocess.run(["git", "-C", str(clone), "fetch", "-q", "origin", commit], capture_output=True)
            if fetched.returncode != 0:
                print(f"PR {number}: commit {commit[:8]} not fetchable", file=sys.stderr)
                continue
        base = sh("git", "-C", str(clone), "merge-base", "origin/main", commit).strip()
        diff = sh("git", "-C", str(clone), "diff", base, commit, "--", "services/farmgate")
        if not diff.strip() or diff.count("\n") > MAX_DIFF_LINES:
            print(f"PR {number}: diff empty or over {MAX_DIFF_LINES} lines", file=sys.stderr)
            continue
        truth = [f for f in classify({"number": number, "title": meta["title"], "comments": comments}, "sonnet")
                 if f.get("severity") in ("must-fix", "should-fix")]
        if len(truth) < 2:
            continue
        cases.append({"pr": number, "title": meta["title"], "commit": commit, "base": base, "truth": truth})
        print(f"PR {number}: {len(truth)} first-round findings, diff {diff.count(chr(10))} lines", file=sys.stderr)
    STATE.mkdir(parents=True, exist_ok=True)
    CASES.write_text(json.dumps({"clone": str(clone), "cases": cases}, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(cases)} cases → {CASES}", file=sys.stderr)
    return 0


# --- run -------------------------------------------------------------------------------

OUTPUT_RULE = (
    'Output a JSON array only. Each item: {"summary": at most 25 words, "severity": "must-fix"|"should-fix"|"nit", '
    '"where": "file:line or area"}. Report concrete defects and unproven claims in this diff, not praise. '
    "Use [] when there is none."
)

PLAIN = """You are a senior engineer reviewing a pull request to a FarmGate (Odoo 16) monorepo.
Review the diff below. You are in a read-only checkout of the PR head and may read any file.
{rule}

PR: {title}

DIFF (services/farmgate):
{diff}
"""

GATES = """You are applying the FarmGate ship gates inline (no subagents) to a pull request.
You are in a read-only checkout of the PR head. The plugin files are readable at {plugin}.
Read these first: {plugin}/skills/ship-gates/SKILL.md, {plugin}/agents/farmgate-code-reviewer.md,
{plugin}/references/farmgate.md, {plugin}/references/arch.md, {plugin}/references/odoo.md.
Then, on the diff below, do:
- Gate 1.4: the Code Reviewer rules and the architecture catalogue.
- Gate 1.3: for every test in the diff, would it fail against a wrong implementation, is its expected value independent of the code, is it registered and hermetic; for new behaviour with no test, say so.
- Gate 1.5 and Gate 3: sibling paths, paired legs, consumers outside the changed files, refresh triggers of stored fields (use the audit table below as leads, verify them).
- Gate 2 when the diff touches a migration, a stored field or a view field: upgrade-path risks.
- Gate 4 when money, outstanding or credit values change: say which expected values nobody confirmed.
{rule}

PR: {title}

STORED-FIELD AUDIT (scripts/stored_field_audit.py, leads only):
{audit}

DIFF (services/farmgate):
{diff}
"""


def claude(prompt: str, cwd: Path, model: str, extra: list[str]) -> str:
    proc = subprocess.run(
        ["claude", "-p", "--model", model, "--effort", "medium", "--tools", "Read,Grep,Glob",
         "--allowedTools", "Read,Grep,Glob", "--permission-mode", "dontAsk", "--strict-mcp-config",
         "--disable-slash-commands", "--no-session-persistence", "--setting-sources", "", *extra],
        input=prompt, cwd=cwd, capture_output=True, text=True, timeout=1500,
    )
    return proc.stdout


def run_case(case: dict, clone: Path, model: str) -> dict:
    wt = STATE / "wt" / str(case["pr"])
    wt.parent.mkdir(parents=True, exist_ok=True)
    if not wt.exists():
        sh("git", "-C", str(clone), "worktree", "add", "--detach", str(wt), case["commit"])
    try:
        diff = sh("git", "-C", str(wt), "diff", case["base"], case["commit"], "--", "services/farmgate")[:MAX_DIFF_CHARS]
        audit = sh(sys.executable, str(PLUGIN / "scripts/stored_field_audit.py"), "--root", str(wt), "--base", case["base"], check=False)
        plain = claude(PLAIN.format(rule=OUTPUT_RULE, title=case["title"], diff=diff), wt, model, [])
        gates = claude(GATES.format(rule=OUTPUT_RULE, plugin=PLUGIN, title=case["title"], audit=audit.strip(), diff=diff),
                       wt, model, ["--add-dir", str(PLUGIN)])
        out = {"pr": case["pr"], "plain": parse_json_array(plain), "gates": parse_json_array(gates)}
        print(f"PR {case['pr']}: plain {len(out['plain'])} findings, gates {len(out['gates'])}", file=sys.stderr)
        return out
    finally:
        subprocess.run(["git", "-C", str(clone), "worktree", "remove", "--force", str(wt)], capture_output=True)


def cmd_run(args) -> int:
    state = json.loads(CASES.read_text(encoding="utf-8"))
    clone = Path(state["clone"])
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        runs = list(pool.map(lambda c: run_case(c, clone, args.model), state["cases"]))
    (STATE / "runs.json").write_text(json.dumps(runs, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


# --- judge -----------------------------------------------------------------------------

JUDGE = """A human reviewer raised the TRUTH findings on a pull request. An automated reviewer produced the REVIEW findings.
For every TRUTH finding decide whether REVIEW contains a finding that points at the same defect or risk:
- "caught": the same defect, even in different words or at a nearby location
- "partial": the right area or a weaker form of the point, without the specific defect
- "missed": nothing in REVIEW addresses it
Output a JSON array with one object per TRUTH finding, in order: {{"i": index, "verdict": "caught"|"partial"|"missed"}}. JSON only.

TRUTH:
{truth}

REVIEW:
{review}
"""


def judge(truth: list[dict], review: list[dict], model: str) -> list[str]:
    prompt = JUDGE.format(
        truth="\n".join(f"{i}. {t['summary']}" for i, t in enumerate(truth)),
        review="\n".join(f"- {r.get('summary', '')} ({r.get('where', '')})" for r in review) or "(no findings)",
    )
    proc = subprocess.run(
        ["claude", "-p", "--model", model, "--tools", "", "--strict-mcp-config", "--disable-slash-commands",
         "--no-session-persistence", "--setting-sources", ""],
        input=prompt, capture_output=True, text=True,
    )
    verdicts = {v.get("i"): v.get("verdict") for v in parse_json_array(proc.stdout) if isinstance(v, dict)}
    return [verdicts.get(i, "missed") if verdicts.get(i) in ("caught", "partial", "missed") else "missed" for i in range(len(truth))]


def cmd_judge(args) -> int:
    cases = {c["pr"]: c for c in json.loads(CASES.read_text(encoding="utf-8"))["cases"]}
    runs = json.loads((STATE / "runs.json").read_text(encoding="utf-8"))

    def one(run: dict) -> dict:
        case = cases[run["pr"]]
        return {
            "pr": run["pr"],
            "title": case["title"],
            "truth": [{"summary": t["summary"], "category": t["category"]} for t in case["truth"]],
            "plain": {"findings": len(run["plain"]), "verdicts": judge(case["truth"], run["plain"], args.model)},
            "gates": {"findings": len(run["gates"]), "verdicts": judge(case["truth"], run["gates"], args.model)},
        }

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(one, runs))
    RESULTS.write_text(json.dumps(results, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return cmd_report(args)


# --- report ----------------------------------------------------------------------------


def cmd_report(_args) -> int:
    results = json.loads(RESULTS.read_text(encoding="utf-8"))
    score = {"caught": 1.0, "partial": 0.5, "missed": 0.0}
    print(f"{len(results)} PRs, {sum(len(r['truth']) for r in results)} first-round findings\n")
    print(f"{'reviewer':8} {'caught':>7} {'partial':>8} {'missed':>7} {'recall':>7} {'findings/PR':>12}")
    for who in ("plain", "gates"):
        verdicts = [v for r in results for v in r[who]["verdicts"]]
        n = collections.Counter(verdicts)
        recall = sum(score[v] for v in verdicts) / max(len(verdicts), 1)
        per_pr = sum(r[who]["findings"] for r in results) / max(len(results), 1)
        print(f"{who:8} {n['caught']:7} {n['partial']:8} {n['missed']:7} {recall:7.0%} {per_pr:12.1f}")
    print("\nrecall by category (caught=1, partial=0.5):")
    cats = collections.defaultdict(lambda: {"n": 0, "plain": 0.0, "gates": 0.0})
    for r in results:
        for i, t in enumerate(r["truth"]):
            c = cats[t["category"]]
            c["n"] += 1
            for who in ("plain", "gates"):
                c[who] += score[r[who]["verdicts"][i]]
    for cat in CATEGORIES:
        if cat in cats:
            c = cats[cat]
            print(f"  {cat:18} n={c['n']:3}  plain {c['plain'] / c['n']:4.0%}  gates {c['gates'] / c['n']:4.0%}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("select")
    s.add_argument("--limit", type=int, default=12)
    s.add_argument("--repo-clone", default=str(Path.home() / "Documents/Techcoop/tc-api"))
    r = sub.add_parser("run")
    r.add_argument("--workers", type=int, default=3)
    r.add_argument("--model", default="opus")
    j = sub.add_parser("judge")
    j.add_argument("--model", default="sonnet")
    sub.add_parser("report")
    args = ap.parse_args()
    return {"select": cmd_select, "run": cmd_run, "judge": cmd_judge, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
