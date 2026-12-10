---
name: ship-gates
description: The FarmGate adapter for the Techcoop `ship-loop` and `design-loop` — says which FarmGate gate fires at which loop step (scope, tests with a mutation-checked evidence block, self-review, upgrade-path proof on a prod-shaped dump, scope map, correctness oracle, blast radius / rollback) and how to run the Test Engineer, Migration Engineer and Code Reviewer inline, because ship-loop forbids subagents inside its steps. Use whenever a change under services/farmgate is designed, implemented or shipped, including when you run ship-loop on a FARMGATE ticket; ship-loop owns the worktree, PR, CI, review rounds, merge gate and teardown — this skill does not.
---

# FarmGate ship gates

The outer loop is the Techcoop `ship-loop` skill (worktree → implement → tests → draft PR → CI →
review rounds → human merge gate → teardown), preceded by `design-loop` for non-trivial work. This
skill is the FarmGate layer. `ship-loop` does not call it by name, so invoke it yourself at the
steps below. Nothing here opens, pushes, merges or tears down.

Shared rules live in `references/{farmgate,odoo,glossary}.md` — read them instead of
re-deriving dev commands, invariants or VN↔EN terms. The break-main invariants are owned by
the **FarmGate Code Reviewer** agent and those references; this skill decides which proof each PR
owes and records the evidence for the PR body.

Every gate below that is neither a clean pass nor a clean fail is a question to the user
with 2–3 concrete options, recommendation first — never a silent default.

## Where each gate fires

| When | Techcoop step | FarmGate gate |
|---|---|---|
| Before the loop | `design-loop` / `ship-ready` §0 | Gate 0 — scope map from read-only analysts |
| Worktree | `ship-loop` 1 | `references/farmgate.md` commands; branch from `origin/main` |
| Implement | `ship-loop` 2 | Gate 1.1 slicing, 1.2 migration |
| Tests | `ship-loop` 2.1 | Gate 1.3 — tests with a mutation-checked evidence block |
| Self-review | `ship-loop` 2.2 | Gate 1.4 — Code Reviewer rules, inline |
| Before push | `ship-loop` 3 (`ship-ready`) | Gate 1.5 consumers, 1.6 version re-check; Gates 2–5 when the diff owes them |
| PR body | `ship-loop` 5 | Hand back: Risk line, Claims, oracle table, scope map |

## Agents before the loop, inline inside it

`ship-loop` forbids subagents in its steps: they start blind to the answers given at its gates and
blur the loop position. So:

- **Before the loop** (design, scoping), read-only agents are fine: the domain analysts, the Feature
  Lead and the Seam Analyst return scope for `design-loop`.
- **Inside the loop** (steps 1–7), do the Test Engineer, Migration Engineer and Code Reviewer work
  yourself. Read the agent file (`agents/farmgate-<role>.md`) and apply its rules in this session.
  Do not spawn it. The rules keep one home, in the agent file; this skill only says when to apply them.

## Gate 0 — Scope map before the design (read-only)

Read the ticket and its comments in full; settle the job with `design-loop` (the ticket's own words
beat a summary). Route the question to the matching domain analyst(s) in parallel, read-only: which
models, fields, views, menus and wizards are involved (`file:line`), what depends on them, which
tests cover them. Use the Feature Lead only when 3 or more domains are touched. Read the code on
`origin/main`, not a dirty checkout. The result is a "Scope (verified)" block for the design and
later the PR body; whatever stays unverified goes in as an open question.

## Gate 1 — Implement, test, self-review

1. **Spans several FarmGate areas?** (a new OA criterion touching scoring + panel + migration +
   Slack card + tests) → slice it with the Feature Lead's rules first (Gate 0); ship the most
   valuable, least dependent slice first. One PR per slice.
2. Stored-field / view-field / schema change → apply the **Migration Engineer** rules inline:
   scaffold the migration + manifest bump; never hand-roll one. Checklists:
   `references/migration-checklist.md`.
3. **Tests — apply the Test Engineer rules inline, then fill the evidence block.** Hermetic and
   self-seeded (`agents/farmgate-test-engineer.md`). Run
   `make -C services/farmgate test-module MOD=<addon>` and read the summary line
   (`0 failed, 0 error(s)`), not the exit code. First note which **conditions** the change adds or
   alters and which ones you test, group or skip, risk-first and with the domain analyst's and Data
   Verifier's input on what matters and what is reachable (`agents/farmgate-test-engineer.md` → Which
   conditions to test). Then, for **every** test that guards a claim, record:

   | Test | Condition / class it covers | Invariant it guards | Independent expected value | Wrong implementation it rejects | Seen red? |
   |---|---|---|---|---|---|

   "Seen red" means you broke that line (drop the subtraction, invert the sign, drop `.sudo()`),
   ran the test, watched it fail and restored the code. Not done → write "not mutation-checked";
   never write "yes". A stored money field needs one mutation-journey test per input leg. A test
   with no row in this table is not counted as coverage. The same table feeds `ship-ready`'s
   Claims section and the `test-value-audit` routine check.
   **Prove each new test actually ran**: its class is imported in the package's `tests/__init__.py`
   (the plugin's `check_migration_safety.py` hook flags a test module that is not),
   `Starting <Class>.<test>` appears in the log for every test you added, and the summary counts at
   least that many. Reviewers found tests that never ran or used an invalid fixture in 8 PRs.
4. **Self-review before the PR opens.** Apply the **Code Reviewer** rules inline to
   `git diff origin/main...HEAD` (`agents/farmgate-code-reviewer.md`, `references/arch.md`), on top
   of the Odoo hot spots `ship-loop` 2.2 already lists. Fix every blocking finding. A plain-logic
   one-liner may skip it; anything touching migrations, approval or payment writes, shared
   contracts or stored computes must go through it.
5. **Consumers outside the changed addon.** For every changed field, view, endpoint, method or
   report, grep: the other addons, `farmdigital_farmgate_api` controllers, `data_service/` gRPC
   callers, `farmdigital_mcp` tools, and the downstream consumers `ship-ready` Step 4 names
   (datawarehouse models, other service clients). Record the repos searched; "none found" covers
   only those.
6. **Migration version re-check right before pushing**: if `origin/main` advanced and its
   manifest version is now `>=` yours, renumber folder + manifest, else deploy silently skips it.
7. **Stacked PRs: each member works on its own base.** The refresh triggers (`@api.depends`,
   write hooks), backfill and migration a member's formula needs ship in that member, not in a
   later one; check out each head, not only the top. Reviewers flagged stale intermediate heads in
   7 PRs.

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
| Money-move matrix | Cash moving between GD/SO/PO: one row per derived value (`references/farmgate.md`), moves / unaffected / gap |

Use **unknown** when a dump count is unavailable; never label an unmeasured path latent.
Carry uncovered paths and unanswered oracle questions into the review recommendation.

For any diff that touches a stored computed field, run
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/stored_field_audit.py" --root <worktree>` and attach its
table to the Lifecycle row. It lists the stored computes the diff touches with no `@api.depends`,
with inputs missing from it, that search records, or that depend on a non-stored computed field.
It reads one class at a time, so treat each row as a lead to check, not a verdict.

## Gate 4 — Correctness oracle (financial / compute PRs)

For financial formulas or stored financial fields, apply `references/farmgate.md` →
Money/compute axioms after the scope map. Domain-rule analysis comes from the matching analyst
before the loop; the fixtures and assertions are written inline per Gate 1.3; the Code Reviewer
rules evaluate the evidence.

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
  reverse SQL (`rollback.sql`, dry-run on the dump); a stored-field change may need a re-backfill to undo.
- **Measured impact** — every money/data impact in the PR body or a reply comes from a before/after
  table on a prod-shaped dump, done the way `agents/farmgate-data-verifier.md` describes (outside the
  loop, dispatch that agent). Unmeasured → write "not measured", never a plausible guess.
- **Gradual rollout** — risky new behaviour ships behind a flag, default off.
- **Post-deploy watch** — "merged" is not "verified in prod"; confirm the invariant on the live
  service with the deploy-watch flow.

## Hand back to ship-loop

Return, for the PR body: the Risk line (rollback class + undo path + backfill numbers), the Gate 1.3
evidence table (as `ship-ready`'s Claims and How to check), the oracle scenarios, the scope-map
table, the consumers searched, and which gates were skipped and why. Then the loop continues with
`create-pr` and the matching ticket (`references/workflow.md`).
