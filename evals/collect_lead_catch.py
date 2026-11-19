#!/usr/bin/env python3
"""Collect what human reviewers caught on merged FarmGate PRs, as raw material for lead-catch cases.

Usage:  python evals/collect_lead_catch.py [--author chile-it] [--limit 60] [--out DIR]

For each merged PR whose title mentions farmgate/oa/crm, fetch review threads, reviews and issue
comments with `gh`, drop the author's own and bot comments, and write one JSON line per PR to
DIR/raw.jsonl (default ~/.cache/farmgate-agents/lead-catch). The raw file holds real review text:
keep it out of git; commit only curated, trimmed cases in lead_catch_cases.jsonl.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = "Techcoop-vn/tc-api"
TITLE_FILTER = ("farmgate", "(oa)", "(crm)", "(sales)", "(buy)", "(stock)")


def gh_json(*args: str):
    out = subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout
    return json.loads(out) if out.strip() else []


def paginated(path: str):
    out = subprocess.run(["gh", "api", path, "--paginate"], capture_output=True, text=True, check=True).stdout
    merged: list = []
    decoder = json.JSONDecoder()
    text, idx = out.strip(), 0
    while idx < len(text):
        chunk, idx = decoder.raw_decode(text, idx)
        merged.extend(chunk)
        while idx < len(text) and text[idx].isspace():
            idx += 1
    return merged


def human(comment: dict, author: str) -> bool:
    user = comment.get("user") or {}
    return user.get("type") == "User" and user.get("login") != author and not user.get("login", "").endswith("[bot]")


def collect(pr: dict, author: str) -> dict:
    n = pr["number"]
    inline = [c for c in paginated(f"repos/{REPO}/pulls/{n}/comments") if human(c, author)]
    reviews = [r for r in paginated(f"repos/{REPO}/pulls/{n}/reviews") if human(r, author) and (r.get("body") or "").strip()]
    issue = [c for c in paginated(f"repos/{REPO}/issues/{n}/comments") if human(c, author)]
    return {
        "number": n,
        "title": pr["title"],
        "mergedAt": pr["mergedAt"],
        "files": pr.get("changedFiles"),
        "comments": [
            {"kind": "inline", "by": c["user"]["login"], "path": c.get("path"), "line": c.get("line"), "body": c["body"]}
            for c in inline
        ]
        + [{"kind": "review", "by": r["user"]["login"], "state": r["state"], "body": r["body"]} for r in reviews]
        + [{"kind": "issue", "by": c["user"]["login"], "body": c["body"]} for c in issue],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--author", default="chile-it")
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--out", default=str(Path.home() / ".cache/farmgate-agents/lead-catch"))
    args = ap.parse_args()

    prs = gh_json(
        "pr", "list", "--repo", REPO, "--author", args.author, "--state", "merged", "--limit", str(args.limit),
        "--json", "number,title,mergedAt,changedFiles",
    )
    prs = [p for p in prs if any(t in p["title"].lower() for t in TITLE_FILTER)]
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=6) as pool:
        rows = list(pool.map(lambda p: collect(p, args.author), prs))
    with (out_dir / "raw.jsonl").open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    with_comments = [r for r in rows if r["comments"]]
    print(f"{len(rows)} PRs, {len(with_comments)} with human comments → {out_dir / 'raw.jsonl'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
