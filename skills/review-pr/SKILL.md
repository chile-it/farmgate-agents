---
name: review-pr
description: Use when asked to review a FarmGate PR and post the review — "review PR #N", "review this PR for me", "look at this PR before merge". Scopes the diff correctly for stacked PRs, runs the FarmGate Code Reviewer and re-verifies its findings yourself, reproduces any migration on a prod-shaped dump, formats findings with severity + file:line + a pasteable fix, writes a senior-grade body (verdict, Blocking, Non-blocking, Verified, Before merge) and posts it once as a COMMENT review after the user confirms.
---

# Review a FarmGate PR and post it

Review PR: $ARGUMENTS. The **FarmGate Code Reviewer** agent and `references/{farmgate,odoo,arch,migration-checklist}.md`
own the invariant catalogue; this skill is the process around them — scoping, verifying, formatting, posting.

When assessing financial changes, apply `references/farmgate.md` → Money/compute axioms;
carry unresolved verification evidence forward rather than inferring correctness from CI.

## Step 0 — Context and the right diff

- `gh pr view <n> --json title,author,body,headRefName,baseRefName,url` and `gh pr diff <n> --name-only`.
- `git fetch`, then diff from the **merge base**: `git diff $(git merge-base origin/<base> <head>)..<head>`.
  A stacked PR diffed against `main` reviews the parent's work too — wrong scope.

## Step 1 — Review process

- **Trace back into production code to verify every claim in the PR body.** "Tests pass", "pure
  swap", "verified" are claims; check constraints, defaults, mappings and the real entry point.
  Separate "what the diff/test covers" from "the code path that actually runs".
- **Run the Code Reviewer agent, then re-verify its findings yourself.** An agent's "verified: X" has
  been wrong; its output is a lead, not a verdict. Subagents are for lookups whose raw output you
  re-check, never for findings or "verified" conclusions.
- **Read narrowly, not by delegating.** Diff by hunk, then open only the touched methods/classes with
  `grep -n`; a second pass reads the surrounding production file to catch bugs outside the diff.
- **Never write "verified" for something you did not prove with a command you ran.**
- **Sibling-symmetry grep.** A new guard or cap that reads sibling totals must follow the discipline
  the sibling models already use: lock (`FOR UPDATE`) in both create and write; live one2many vs
  `read_group` on inline-editable trees; self-exclusion that handles empty-origin new rows.
- **Call-site completeness grep.** When the PR fixes some call sites of a function, count
  `grep -n "<function>"` matches against diff hunks; a higher count means a site was missed.
- **Migration gates.** Version consistency (`migrations/<N>/` == new manifest version, strictly greater
  than `origin/main`'s), the data-migration artefacts in `references/migration-checklist.md` (grain map,
  cardinality proof, before/after totals, rollback SQL, idempotency, dry-run mismatches = 0), and the
  **upgrade-path gate**: CI runs on a fresh install or old dump, prod runs an upgrade from live state.
  Removed/renamed view-referenced fields, new required/stored columns, removed Selection options,
  changed xmlids, and migrations that only ran on CI's dump all need a `-u <module>` run on a restored
  prod-shaped dump before approval. Treat the list as non-exhaustive.
- **Blast-radius gate.** A changed shared contract (signature, exported ordered list, shared fixture,
  stored row count) ripples to files not in the diff; grep the whole service for consumers and
  hard-coded count asserts.
- **Cross-dev wiring check.** A helper that existed but was deliberately left unwired by its author,
  now wired into an enforcement gate for the first time → MEDIUM: confirm with the original author.
- **Runtime-resolution check.** For every `self.<method>()` / `Model._method()` in the diff, confirm
  the method is defined on *that* class; a method living on a sibling model is an `AttributeError`
  that logic review, compile and never-run tests all miss (stacked PRs hide the definition in the
  parent diff; a `@staticmethod` accessed via a recordset re-binds `self`).
- **Onchange / write-guard replay check.** A new `@api.onchange` or guard must still be correct when it
  fires a second time with a changed input. Smells: a data value used as a proxy for intent; a guard on
  a user-editable field. Require a transition test (fire → change input → fire again).
- **Repo rules always run**: co-author trailers / emoji in commits (LOW); bare `assertRaises` →
  `assertRaisesRegex`; comments that restate the code.

## Step 1b — Reproduce any migration yourself

Static SQL reading misses churn. If the PR touches `migrations/*` or a stored compute with a backfill:

1. Restore a prod-shaped dump into an isolated DB and `-u <module>` there (`references/odoo.md` →
   Running module tests, faithful throwaway). Redirect the log to a file; grep only the summary.
2. **Runtime-vs-migration domain diff.** For every field the migration writes, find the runtime path
   that writes the same field and prove the `WHERE`/`JOIN` match its search domain and its source
   (a runtime `("bill_id", "=", False)` means the migration carries `bill_id IS NULL`). Broader than
   runtime moves rows into states live code never reproduces; narrower under-corrects.
3. Produce the blast-radius table independently:

   | Table | Rows changed | Net delta | Reconciled to |
   |---|---|---|---|
   | … | N | ±X | real correction / pure churn / stored-compute refresh |

4. Sanity asserts: nothing flipped negative; every non-trivial delta reconciles to a named cause;
   churn on a sensitive field with zero financial effect is still a finding.

## Step 2 — Severity and inline format

`CRITICAL` (breaks or is wrong on prod) > `HIGH` (serious gap) > `MEDIUM` (fragile) > `LOW` (style/rule).

Each inline comment: `**[SEVERITY]**` first, the exact `path/file.py:line` of the violated rule, why it
fails and the prod consequence, a copy-pasteable fix, related violations grouped 1/2/3. English.

## Step 3 — Body (senior-grade)

`## Review — PR #<n>: <summary>` then `**Verdict**:` + 🔴 block (unresolved CRITICAL) / 🟡 approve with
changes (HIGH/MEDIUM) / 🟢 LGTM, with a one-line rationale. If you fixed a blocker on-branch, say so
(`resolved on-branch (<sha>)`) — never pose as a pure reviewer after editing.

- **Blocking** — `**[SEVERITY]** path:line` → prod consequence → fix.
- **Non-blocking** — `**FYI —**` (dismissed, with why), `**Nit —**` (optional), `**Open question (BA/author) —**`.
- **Verified (production-traced)** — what you checked and how: traced methods with `file:line`, the
  `-u` run with its numbers. State what you did *not* verify.
- **Before merge (Top 3)**.

Optimize for the reader's time: Why > What, evidence over adjectives, must-fix vs optional explicit.

## Step 4 — Confirm, then post once

Print the full body and every inline comment and **ask for confirmation**. Then post one review:

```bash
gh api repos/<owner>/<repo>/pulls/<n>/reviews --input review.json
```

`event` is always `COMMENT` (the verdict lives in the body; never `REQUEST_CHANGES`); `comments[]`
carry `path`, `line` (RIGHT side; `side: LEFT` for a deleted line), `body`. Print the PR URL. To tighten
an already-posted body: `gh api --method PUT repos/<owner>/<repo>/pulls/<n>/reviews/<review_id> -f body=…`
(drive it from a short Python `subprocess` call when the body has markdown/emoji).
