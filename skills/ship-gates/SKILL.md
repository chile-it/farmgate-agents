---
name: ship-gates
description: FarmGate-specific gates that run inside the Techcoop `ship-loop` before a FarmGate PR opens — agent dispatch (Feature Lead, Migration Engineer, Test Engineer, Code Reviewer), the upgrade-path proof on a prod-shaped dump, the correctness oracle, the scope map, and blast radius / rollback readiness. Use whenever a change under services/farmgate is heading to a PR; ship-loop owns the worktree, PR, CI, review rounds, merge gate and teardown — this skill does not.
---

# FarmGate ship gates

The outer loop is the Techcoop `ship-loop` skill (worktree → implement → draft PR → CI →
review rounds → human merge gate → teardown). This skill is the FarmGate layer it calls
between "implemented" and "open the PR". Nothing here opens, pushes, merges or tears down.

Shared rules live in `references/{farmgate,odoo,glossary}.md` — read them instead of
re-deriving dev commands, invariants or VN↔EN terms. The break-main invariants are owned by
the **FarmGate Code Reviewer** agent and those references; this skill only decides which
proof each PR owes and records the evidence for the PR body.

Every gate below that is neither a clean pass nor a clean fail is a question to the user
with 2–3 concrete options, recommendation first — never a silent default.

## Gate 1 — Agent dispatch (while implementing)

1. **Spans several FarmGate areas?** (a new OA criterion touching scoring + panel + migration +
   Slack card + tests) → run the **FarmGate Feature Lead** first to slice it; ship the most
   valuable, least dependent slice first. One PR per slice.
2. Stored-field / view-field / schema change → the **FarmGate Migration Engineer** scaffolds the
   migration + manifest bump; never hand-roll one. Checklists:
   `references/migration-checklist.md`.
3. New code → tests via the **FarmGate Test Engineer** (hermetic, self-seeded).
4. **Review gate before the PR opens.** Run the **FarmGate Code Reviewer** on
   `git diff origin/main...HEAD` and fix every blocking finding. A plain-logic one-liner may skip
   it; anything touching migrations, approval or payment writes, shared contracts or stored
   computes must go through it. Architecture smells: `references/arch.md`.
5. **Migration version re-check right before pushing**: if `origin/main` advanced and its
   manifest version is now `>=` yours, renumber folder + manifest, else deploy silently skips it.

## Gate 2 — Upgrade-path proof (migration / schema-affecting PRs only)

Skip for pure logic / UI / docs PRs. Run when the diff:

- adds or edits a file under `*/migrations/` or bumps a `__manifest__.py` version, or
- removes or renames a field, view, model, or a `<field name="X">` a view references, or
- adds a required / NOT NULL / stored-compute column, or
- changes a Selection option, an xmlid, or a `noupdate` data record.

CI runs on an old dump or a fresh install; prod runs an **upgrade from live state CI never
has**. Green CI is not upgrade-safe. This is the one gate that executes the upgrade.

1. Use a **prod-shaped dump** (latest preprod/prod), not the small CI dump `make run` loads.
2. Restore it and run `-u <module>` on the drifted module set. The Migration Engineer owns the
   restore + `-u` recipe (`references/migration-checklist.md` → Faithful full-upgrade
   verification); do not re-derive it.
3. **Pass** = upgrade completes with no `Field "X" does not exist` / NOT NULL / constraint abort
   and no `N failures of N tests` line. A failure here is a prod break caught before merge: fix
   (park migration, raw-SQL backfill, renumber) and re-run. No PR until green.
4. **A clean upgrade is not correct data.** If the migration backfills or transforms rows, assert
   with raw SQL on the restored dump and put numbers in the PR: rows left NULL (must be 0 or the
   documented sentinel), rows changed vs expected, 2–3 spot-checked records.
5. **Rollback class — declare it in the PR Risk line.** Odoo migrations are forward-only;
   `git revert` does not undo applied schema or data.
   - *Additive & reversible* (nullable column, new table, new xmlid) → "revert code; drop `<col>` if desired".
   - *Expand/contract* → ship the additive half first so the previous code still runs; the
     destructive half is a later PR.
   - *Irreversible* (drop/rename, NOT NULL, lossy transform) → "rollback = restore pre-deploy
     snapshot". Say so; never hide it behind "Low".

## Gate 3 — Scope map (before judging correctness)

Apply the breadth sweep in `references/farmgate.md` → Money/compute axioms. Record:

| Area | Evidence to attach |
|---|---|
| Sibling paths and paired legs | Methods/flows found, their owners, any missing counterpart |
| Consumers | Aggregates, gates, reports and panels affected |
| Lifecycle | Refresh triggers, storage decision, backfill coverage |
| Reachability | Dump query, row count per edge shape, resulting priority |

Use **unknown** when a dump count is unavailable; never label an unmeasured path latent.
Carry uncovered paths and unanswered oracle questions into the review recommendation.

## Gate 4 — Correctness oracle (financial / compute PRs)

For financial formulas or stored financial fields, apply `references/farmgate.md` →
Money/compute axioms after the scope map. Delegate domain-rule analysis to the relevant
analyst and fixture/assertion work to the Test Engineer; the Code Reviewer evaluates the
evidence.

Record each scenario in the PR:
`inputs → expected value → oracle source (user / business rule) → observed value → status`,
with the fixture, run command, cold-read result across the applicable version boundary, and
lifecycle results the axioms require. A missing oracle is **blocked**, with the exact question
for the user. A brainstormed assumption remains unverified.

## Gate 5 — Blast radius & rollback readiness (money / schema / approval PRs)

Assume it could be wrong in prod and plan for that before merge:

- **Blast radius** — how many records/users/POs are affected if wrong, and how fast would you
  notice? Name the metric or report that would reveal it; if none exists, add the observability
  (OA_ALERT → SigNoz) in this PR.
- **Rollback** — revertible without data loss? A data migration needs a snapshot table and the
  reverse SQL; a stored-field change may need a re-backfill to undo.
- **Gradual rollout** — risky new behaviour ships behind a flag, default off.
- **Post-deploy watch** — "merged" is not "verified in prod"; confirm the invariant on the live
  service with the deploy-watch flow.

## Hand back to ship-loop

Return, for the PR body: the Risk line (rollback class + undo path + backfill numbers), the
oracle scenarios, the scope-map table, and which gates were skipped and why. Then the loop
continues with `create-pr` and the matching ticket (`references/workflow.md`).
