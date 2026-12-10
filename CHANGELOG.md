# Changelog

All notable changes to `farmgate-agents`. Versions track the plugin, not the
FarmGate app — each entry notes roughly which FarmGate knowledge snapshot it reflects.

## [0.34.0]

- **Money-move matrix** (`references/farmgate.md`): when cash changes GD, SO or PO (offset release or
  credit-in, GD/SO re-attribution, deallocation, refund, cancel/reopen), the PR lists every value derived
  from where the cash sits — cash/principal, LNCS, the VPM bank fee in the cost rows AND in the Financial
  SQL, fee VAT, SO outstanding, vendor exposure, commission, edges — as moves / unaffected / gap. The
  bank fee is computed in two places; a fix to one only is a reviewer blocker. From FARMGATE-812, where a
  PO-PO offset moved cash and LNCS but left the fee on the original GD.
- **PO-PO offset lifecycle** reference: release / credit-in / bill-split rows and their GD, done-only
  counting, the cumulative release cap, the three refresh hooks a derived value must join, and the
  Closed-GD behaviour. Stock analyst model map gains the three offset rows; buy and sales analysts,
  Test Engineer (money-move legs + fixtures), Code Reviewer (blocker) and `ship-gates` Gate 3 (matrix
  row) point at it.

## [0.33.1]

- **Condition coverage is risk-based, not a checklist** (replaces 0.33.0's exhaustive matrix): start
  from the branches the change adds or alters, group same-shaped guards into one class, and rank by
  consequence × reachability with the domain analyst (what matters) and the Data Verifier (what exists
  in prod). A reachable branch that moves money, rewrites data or opens access gets a test; the rest
  gets a one-line note. The Code Reviewer judges untested branches instead of counting them (should-fix
  only when one matters); the evidence table's column is "Condition / class it covers".

## [0.33.0]

- **Condition matrix** (Test Engineer, `ship-gates` Gate 1.3, Code Reviewer): before writing tests, list
  every branch of the changed code — `if`/guard/early return, `except` path, filter branch
  (`active`, state, `company_export`, currency), context flag, value shape (`None`/0/absent, empty,
  batch), and for a migration each skip reason, a second run and the rows it must leave untouched —
  and give each a test or a concrete "not tested because". The evidence table gains a Branch column;
  the Code Reviewer flags a branch absent from the matrix (blocker for untested skip guards in a
  money/data migration). From a real data-fix migration whose tests covered 3 of its 7 skip reasons.

## [0.32.0]

- **New `FarmGate Data Verifier`** (role agent, read-only, opus): measures a change or claim on a
  prod-shaped dump before anyone states its impact — lightest setup first (partial table restore,
  then the worktree stack), BEFORE/AFTER snapshots per record, stored vs ORM recompute, with/without
  in one rolled-back transaction, `rollback.sql` dry run. Encodes the traps from a real case: a
  "wrong GD" release changed no LNCS (GD already paid) while the SO outstanding was the real error,
  and the accrual date is the summary row's economic date. Three routing cases added.

## [0.31.3]

- **Migration Engineer / migration checklist**: a data-changing migration ships `rollback.sql` in its
  version folder, restoring from a snapshot table, with statements that match only the migrated state;
  dry-run it on the dump in `BEGIN … ROLLBACK`. A guard that skips logs at `warning`, and the PR names
  who runs the upgrade, checks the log and tells finance. From Thai's review of tc-api #5795
  (FARMGATE-423).

## [0.31.2]

- **`replay_lead_catch.py`**: `--tag` for repeat runs, a `compare` command, and a ref per fetched
  commit (an unreferenced fetched commit is pruned by `git gc`, which broke a repeat run).
- **Replay repeated 4 times** (12 PRs, 42 findings): gates recall 64% on average vs 56% plain, ahead
  in every run; the gain is in test and code-rule findings, not sibling, upgrade or money ones.

## [0.31.1]

- **New `evals/replay_lead_catch.py`**: replays merged PRs at the commit of the first human review
  and compares a plain reviewer with a gated one. First run (12 PRs): recall 61% vs 65%, within
  noise; only test findings clearly improved (50% vs 94%, n=8). No agent or skill changed.

## [0.31.0]

Two reviewer-catch gaps move from advice to deterministic checks.

- **Hook: unregistered test module (🔴).** `check_migration_safety.py` flags a `tests/test_*.py` that
  `tests/__init__.py` never imports, and re-checks the siblings when `__init__.py` is edited.
  Run against tc-api `main`, it found 8 test files that never run.
- **New `scripts/stored_field_audit.py`.** Lists the stored computed fields a diff touches that have
  no `@api.depends`, inputs missing from it, a search-based compute, or a depends on a non-stored
  computed field. Advisory; `--strict` fails on a missing `@api.depends`. `ship-gates` Gate 3 asks
  for its table.

## [0.30.0]

Evidence from 74 merged PRs (314 reviewer findings, `evals/lead_catch_findings.jsonl`).

- **New `evals/collect_lead_catch.py` and `classify_lead_catch.py`** to repeat the analysis.
- **Gate 1.3**: prove each new test actually ran (imported, `Starting <Class>.<test>` in the log,
  counted in the summary). Reviewers found never-run tests or invalid fixtures in 8 PRs.
- **Gate 1.7**: stacked PRs must work on their own base, not only at the top head (7 PRs).

## [0.29.0]

The plugin plugs into the Techcoop `ship-loop` and `design-loop` instead of sitting beside them.

- **`ship-gates` is now a step map.** It names the loop step each FarmGate gate fires at, and why:
  `ship-loop` does not call it, and forbids subagents inside its steps. Read-only analysts run
  before the loop (scope for `design-loop`); the Test Engineer, Migration Engineer and Code
  Reviewer rules run inline inside it.
- **Test evidence gate (Gate 1.3).** Every test that guards a claim gets a row: invariant,
  independent expected value, the wrong implementation it rejects, and whether it was seen red.
  Unchecked tests are labelled "not mutation-checked". The table feeds `ship-ready`'s Claims.
- **Consumers gate (Gate 1.5)** and a scope-map Gate 0 before the design.
- **Fix:** the Test Engineer ran `make test MODULE=`; the module runner is `make test-module MOD=`.

## [0.28.0]

One standard set: the plugin is the single home for FarmGate workflow knowledge, and it no
longer carries a second ship loop beside the Techcoop `ship-loop`.

- **`ship` → `ship-gates`**: the loop steps (worktree, commit, PR, CI watch, review rounds,
  merge gate, teardown) are removed — the Techcoop `ship-loop` / `ship-ready` / `done` skills
  own them. What remains is the FarmGate layer that loop calls before a PR opens: agent
  dispatch, the upgrade-path proof on a prod-shaped dump, the scope map, the correctness
  oracle, blast radius + rollback class, and the evidence handed back for the PR body.
- **New skill `review-pr`**: the PR-review process (merge-base diff for stacked PRs, Code
  Reviewer + author re-verification, migration reproduced on a dump, severity/`file:line`/fix
  format, senior body, single `COMMENT` review after confirmation).
- **New `references/migration-checklist.md`**: ORM side-effect audit, SQL grain/cardinality
  proof, compute-fidelity mirror, migration-chain composition, operator visibility
  (count/impact/rollback), dry-run script, faithful full-upgrade verification. The Migration
  Engineer applies it; the Code Reviewer blocks a data migration without its artefacts.
- **New `references/arch.md`**: the DO/DON'T architecture catalogue (ungated `write()`
  side-effects, side-effects in computes, float `==`, N+1, `ensure_one()`, Selection key and
  `@api.depends` changes without a migration) cited by the Code Reviewer.
- **`references/odoo.md`**: Hermetic tests expanded (test pyramid, seat seeding, freeze patch,
  fixture gotchas, no blanket `@skip`); new "Running module tests" runbook (quick clone,
  faithful throwaway, container fallback, never `-u all`, log discipline).

These absorb the former worktree-local `/migration`, `/arch`, `/test`, `/write-test` and
`/review-pr` commands, which are retired.

## [0.27.0]

Add a sixteenth subagent, the **Approval Engine Analyst** — a FarmGate-owner-side
reviewer for the cross-system "shared approval engine" effort (tc-services
`internal/approval`, FarmNet, FarmHub credit-limit). It guards the order-specific OA
invariants a generic engine tends to flatten and defends against relocating
appointments/delegations out of the caller.

- **New domain agent `farmgate-approval-engine-analyst`**: compares a shared/generalized
  approval-engine proposal against the OA engine actually on `main`, flags what is
  order-specific and must not be shared (freeze/scoring-pull seam, seat/incumbent
  routing, checker SLA forfeit), and recommends proving a new engine on a lower-risk
  flow before rewiring live order approval.
- **New `references/approval-engine.md`**: the FarmGate baseline (OA engine + RBAC
  seat/delegation models + the tc-services orderrisk core), the order-specific
  invariants from the full-swap spike, and the shape of the shared-engine proposal.
- **Evals**: routing + correctness coverage for the new agent.

Reflects the FarmGate approval snapshot at the shared-engine review (late 2026).

## [0.26.0]

Teach the Code Reviewer the **adversarial-edge classes a green prod-dump replay stays blind to** —
distilled from the OA "Delegation of Authority" stack review, where human QA kept catching real bugs that
two rounds of codex review + a dump `-u` replay missed. Root cause was a category gap, not a quantity one:
a dump replay only proves the shapes present in that dump via the upgrade path; it can't see the fresh-
install path, concurrency, absent/corrupt data shapes, or runtime/config mutators outside the diff.

- **Failure-path & adversarial pass → new dump-replay blind-spot note**: for any new DB constraint,
  guarded branch, or synced relation, reason explicitly about four axes — install-vs-upgrade, concurrency,
  absent/corrupt data, out-of-diff mutators — because that's where bugs that pass a green replay live.
- **Blocker checklist → seven new 🔴 heuristics** (each a real QA catch on the OA stack):
  1. DB constraint/index/trigger created only in a `migrations/` script, not also via the model's
     `init()`/`_auto_init` — a fresh `-i` install never receives it.
  2. An "at most one live X" invariant guarded only by an ORM `@api.constrains` — REPEATABLE READ lets two
     concurrent writers both commit; needs a deferred DB exclusion/unique constraint.
  3. A table-wide DB constraint (`WHERE active`) enforcing a rule meant for only one capability/subtype —
     a valid sibling row aborts the upgrade; scope it or enforce a staffing-kind invariant.
  4. A data-integrity validation placed only in the happy branch while a vacant/early-return branch still
     deletes/archives rows — bad data silently destroyed; validate all rows before any destructive branch.
  5. A "corrupt date-window" check that `COALESCE`s a NULL bound to today/infinity — flags legitimate
     open-start/expired rows as invalid; only both-bounds-present `from > to` is corrupt.
  6. A relation an org/background sync rewrites via blanket intersect with no ownership marker — silently
     wipes admin-added rows; prune only sync-owned rows and flag the branch asymmetry.
  7. Authority/grant keyed on user identity rather than the appointment that issued it — re-appointing the
     same user revives stale authority; bind to the appointment and revoke at its boundary, fail-closed.

Reflects the OA delegation stack (PRs #4421/#4486/#4720/#4763) knowledge snapshot.

## [0.25.0]

Make the Code Reviewer **call Codex and run a real-dump upgrade proof**, not just read the diff.
Reading plus a static pass still misses the break-main-on-upgrade class (a migration/stored-compute-body
change that CI, run on a re-migrated dump, shows green while prod keeps the stale value or aborts the `-u`).
The only thing that closes it is executing the upgrade on real prod state — and Codex can drive that whole
docker flow, but only when it is taken out of the sandbox.

- **Code Reviewer → new "Call Codex — and run a real-dump proof" step**: (1) the reviewer runs one bare
  `codex review --base main` static pass (gpt-6-astra/high, the config default), triaged like its own
  findings; (2) for any migration / stored-compute / money-or-approval change it requires a real-dump `-u`
  proof but does NOT run it itself (its sandbox denies docker, so a plain `codex review` leaves recompute
  unverified). It hands the proof to a **human-in-the-loop**: marks it **unknown** and surfaces the exact
  `codex exec --dangerously-bypass-approvals-and-sandbox ... < /dev/null` command for a human to review and
  run — kept an explicit human-authorized step, never a standing auto-bypass. A clean upgrade + a 0-mismatch
  recompute spot-check is the acceptance gate; the reviewer consumes that result and does not approve past
  an unknown upgrade proof.

## [0.24.0]

Name the real reason QA keeps finding stored-money-field staleness that review + a prod-dump audit miss:
**reading ≠ running.** A `stored == live` audit is a *photograph* (catches "wrong now"); it cannot catch
"goes wrong after a write path that lacks a refresh trigger" (the `bill_id → bill FX → commission reprice
→ exposure` class). A stored field with no `@api.depends` has a hand-maintained trigger set that review
cannot prove complete against a transitive input closure. The only thing that closes it is executing the
user journey — which is exactly what QA does.

- **references/farmgate.md → "Run, don't read"**: for a stored money field, enumerate every input leg of
  its closure and write a **mutation-journey test per leg** — mutate the leg through the ORM
  (`rec.write({leg: new})`, create/cancel/unlink, re-point `bill_id`, change a rate) then re-read the
  PERSISTED column against a hand-derived oracle. Proactively for every leg, not reactively for the one
  just filed. A SQL-seed + manual-recompute test is NOT a mutation journey (it bypasses the missing trigger).
- **Test Engineer**: the mutation-journey pattern as the first-class test for stored money fields.
- **Code Reviewer**: new suggestion — a stored-money-field input leg with no mutation-journey test (and
  the photograph-vs-stress-test distinction); a SQL-seed+manual-recompute test doesn't count.
- New eval case: a stored-field PR whose only test SQL-seeds + manually recomputes — reviewer must demand
  the ORM mutation-journey.

## [0.23.0]

Definition of done = prod shows the right number, and the fix covers the value's whole flow —
not the one screen the ticket named. Reflects a session where a code-only fix passed CI and a
dump run yet left the reported record wrong, while the complete fix (already merged) also
backfilled the stored rows and swept the SQL report views.

- **`references/odoo.md` → Backfilling a stored compute after a logic change**: Odoo does not
  recompute a stored column when only its compute body (or a constant it reads) changes, so existing
  rows keep the old value — CI (re-migrated dump) stays green, prod stays stale. The fix is incomplete
  without a scoped backfill in the same PR: scope to only the rows the old/new rule disagree on, prefer
  raw SQL, and only when a multi-currency/cross-model value can't be rebuilt in SQL take the sanctioned
  **scoped ORM exception** (queued recompute + flush via `_write`, end-migration, backup + rollback SQL,
  re-run safe). "No backfill" in a ticket is intent, not licence for a half-fix.
- **`references/odoo.md` → Before building a fix**: `git log -1 origin/main -- <file>` first; a lagging
  worktree base means a recently merged PR (sometimes QA fixing their own report) may already resolve it.
- **Code Reviewer**: new blocker for a changed stored-compute body/constant with no backfill; new
  suggestion for a status/enum membership change applied to only some read sites (Python constants +
  hardcoded lists + SQL fragments / `_auto=False` views) — trace the value's whole flow, the named screen
  is where it was noticed, not the fix boundary.
- **Migration Engineer**: a changed stored-compute body/constant is itself a backfill trigger; pairs the
  code change with the scoped backfill + ORM-exception rules.
- New `evals/correctness_cases.jsonl` case: a stored-compute constant change with no backfill migration —
  asserts the agent flags the stale-prod-rows gap, not just the (correct) changed line.

## [0.22.0]

Make the discipline **self-verifying** — the capstone. The new review axes were prose; now the
correctness eval harness plants a footgun for each and checks the agent actually flags it, so a future
edit that weakens an axis shows up as a dropped eval score (not as a prod bug).

- 8 new `evals/correctness_cases.jsonl` cases: ACL sudo-asymmetry, NOT-NULL-over-existing-nulls,
  raw-SQL f-string injection, NewId/onchange compute crash, conservation-invariant demand,
  archived-row drop in a financial sum, self-referential (mutation) test rejection, and approval-gate
  bypass. Each asserts the agent's answer names the fix, not just the symptom.

## [0.21.0]

Ship-time defense — plan for being wrong in prod, not just for being right at merge.

- **ship skill Step 3e — Blast radius & rollback readiness** (money/schema/approval PRs): how many
  records/users are hit and how fast you'd notice (add OA_ALERT→SigNoz observability if nothing would);
  a documented rollback path (data migration needs the `_bfill_*` snapshot + reverse SQL); gradual
  rollout behind a default-off flag for risky behaviour; post-deploy watch that the invariant/metric is
  healthy on the live service ("merged" ≠ "verified in prod").

## [0.20.0]

The paths a reader skips — failure and abuse.

- **Fault injection / resilience** (references + Reviewer): inject the dependency failure (tc-services
  unreachable during freeze, duplicate/malformed bank advice, txn killed mid multi-model write, timeout)
  and assert graceful degradation, a consistent leftover state, and fail-closed where a wrong outcome is
  worse than a blocked one.
- **Adversarial / authorization-bypass** (business logic, beyond ACL): can the domain gate itself be
  defeated — skipped stage (OA `Next` bypassing `_validate_stage`), forged/out-of-order transition,
  replay, editing a frozen field, acting on an unheld seat, cap evasion? Enumerate unauthorized outcomes,
  prove each is blocked.
- **Regression guard against known fixes:** the memory bank is a list of real prod bugs already fixed —
  don't re-break a documented fix or revert a settled decision; each past fix should have a pinning test.

## [0.19.0]

Layers beyond review itself — defense in depth, so a bug is caught even if review and tests let it slip.

- **Shift-right** (references/farmgate.md): encode a critical invariant as a runtime `@api.constrains`
  guard (fail at the source, not silently downstream); emit observability on anomaly via the existing
  OA_ALERT → SigNoz → Slack path; turn the one-off prod-dump `stored == live` audit into a recurring
  reconciliation (cron/CI on a prod snapshot).
- **Differential & metamorphic** (references/farmgate.md + Test Engineer): diff a new impl against a
  reference over the same data; assert output *relations* (double quantities → amounts double, reorder →
  same total, currency round-trip) without needing an absolute oracle.

## [0.18.0]

Add a **proactive, invariant-based review layer** — a qualitatively different tier from the reactive
bug-class checklists (which enumerate failure modes someone already hit). Instead: assert the properties
the system must ALWAYS satisfy and fuzz for states that break them, so a bug is caught before it ships,
not after QA reproduces it.

- **references/farmgate.md** → "Proactive / invariant-based review": conservation invariants (money
  neither created nor lost — `disbursed = exposure + allocated + refunded`; offset legs net to zero), a
  single invariant catching the double-count AND commission bug at once; forward⟷reverse round-trip
  (do-then-undo restores state exactly); order-independence/commutativity; snapshot-staleness
  correctness; data-assumption violations (exactly-one/always-exists tested on the real-data shape);
  extremes & saturation; report⟷source reconciliation; cross-system reconciliation (tc-services/bank).
  Plus the technique to find unknown violations: **property-based / adversarial generation** instead of
  hand-picked cases.
- **Code Reviewer** gains a proactive invariant pass (assert what must always hold; prefer an invariant
  over a pile of per-case checks) ahead of the scope sweep.
- **Test Engineer** gains invariant / round-trip / order-independence / property-based test guidance.

## [0.17.0]

Exhaustive pass — encode every remaining generic-Odoo bug class as a review/test axis so the discipline
is complete, not just the money/scope/ACL families. Bulk lands in `references/odoo.md` → "Correctness &
safety axes" (every agent reads it); high-severity upgrade-aborts promoted to Reviewer blockers.

- **Numeric safety:** float-compare (`float_compare`/`float_is_zero`, never `==`), sign/refund direction,
  division-by-zero / None arithmetic.
- **Time:** timezone & date-boundary (UTC store vs GMT+7 business date; test near 00:00 boundary).
- **UI lifecycle:** onchange/NewId compute guard (`.sorted('id')` crash, `search(self.ids)` empty-drop);
  onchange↔create/write divergence (invariants must live in create/write, not only onchange).
- **Raw-SQL safety:** parameterise values (`%s`), never f-string interpolation (injection).
- **Schema & data evolution:** NOT NULL/UNIQUE added over existing NULL/dupes (upgrade abort →
  backfill/dedupe first), selection/enum removal, field-type/precision change, SQL report-view drift,
  view referencing removed field/undeclared group (load abort) — the first four promoted to blockers.
- **Create-time security:** new-model `ir.model.access` + record rule; no PII/secrets in logs.
- **Idempotency & concurrency:** external-ingestion dedup key, cron/queued-job re-run safety.
- **Behaviour/state:** state-machine reachability, orphaned records on cancel, partial-update (nil≠0).
- **Performance:** no N+1 search/browse in loops; a stored compute must not recompute the whole table.
- **i18n:** `_()` gettext shadowing.
- **Test quality:** deterministic ordering (sort before assert), no broad mock matchers.

## [0.16.0]

Round out the review axes from this codebase's actual bug history — each is a class QA has caught that
the money/scope/ACL discipline didn't yet name. All grounded in `references/farmgate.md` so every agent
inherits them; concrete checklist items added to the Code Reviewer and Test Engineer.

- **Mutation check** (depth + Test Engineer + Reviewer): a test only counts if it goes RED when the
  guarded line is broken — break the subtraction / invert the sign / drop the `.sudo()` and confirm it
  fails. Kills the same-record false-positive class.
- **Rounding & FX direction** (depth + Reviewer): rate direction (× vs ÷, which rate), `TRUNC` vs
  `ROUND` runtime↔backfill mismatch, and round-then-sum vs sum-then-round drift that hides under an
  audit tolerance. Demand an exact-cents multi-line FX fixture.
- **Archived rows & display-vs-financial split** (scope sweep #6): `active=False` rows silently dropped
  (or `active_test` pulling them back wrongly), and reusing a financial helper for display or vice versa
  so the shown number disagrees with the booked one.
- **Side-effects & transaction boundary** (scope sweep #7): a Slack/notify/email/API side-effect lost on
  rollback (`notify()` only queues; use a fresh committing cursor), and `flush_all()` draining all envs
  where a scoped flush was meant.
- **Search-based stored-compute depends completeness** (scope sweep #4): a dependency on a *computed*
  One2many is a silent no-op — require a real `@api.depends` path for every search-filtered leg.
- **Read-then-write money-cap double-spend** (Reviewer): a check-then-allocate/approve with no row lock
  can double-spend under concurrency; fix with a lock or DB constraint, not a recheck.

## [0.15.0]

Add the **execution-privilege (Odoo ACL) axis** — the money/correctness discipline was blind to a
whole bug class: a user-triggered hook reading a cross-model relation without `.sudo()` raises
`AccessError` for a least-privilege role, and every verification gate ran as admin/superuser (incl.
the prod-dump audit, which browses as superuser), so the check never fired. QA caught exactly this.

- **references/farmgate.md** gains scope-sweep dimension #5 (execution privilege): for any
  user-triggered `write`/`create`/`unlink`/`compute`/`onchange`/`constraint`, find the minimum Odoo
  group that triggers it and ensure cross-model reads `.sudo()` unless that group has read ACL — a
  sibling-consistency catch on the *privilege* dimension (N hooks sudo, one doesn't). Clarifies this
  is Odoo framework ACL (`ir.model.access`/`ir.rule` on `res.groups`), not the `farmdigital_rbac`
  seat/role layer. Plus: **verification must run a least-privilege actor** — superuser runs are
  structurally blind to ACL.
- **Code Reviewer** checklist flags the no-sudo cross-model read in a user hook + the sibling
  sudo-asymmetry, and demands a `with_user` test.
- **Test Engineer** gains the least-privilege-actor rule: seed the minimal group, drive the write via
  `with_user`, assert no `AccessError` (must fail without the hook's sudo, pass with it).

## [0.14.0]

Two lessons from a real prod-dump acceptance audit where a literal "FAIL" was actually a pass
(mis-specified oracle) and the scope sweep caught a migration collision static review missed.

- **Audit oracle must mirror the stored field's semantics** (references/farmgate.md → Money/compute
  axioms, depth). A prod-dump `stored == live` audit whose "live" side doesn't match the field's
  documented intent (pre-override / snapshot / override-zeroed) manufactures false mismatches. Also:
  a `NULL` stored value on a *pre-existing* field whose consumers guard it (`NULL > t` is false in
  SQL, same as `0`) is not a regression — don't coerce unrelated pre-existing NULLs→0 in a focused PR.
- **Migration Engineer: re-check the version against CURRENT origin/main after every rebase.** A
  branch cut off a stale base can pick a version main has *already shipped* (an `==` collision, not
  `≤`) → on a prod already at that version Odoo silently skips the folder and the migration never
  runs, though CI runs it once. And the `-u` proof only means something if the dump is below your
  version (else the upgrade no-ops); confirm from the log that your folder actually ran.

## [0.13.0]

Harden the existing oracle/scope discipline and its tooling; retain the 15-agent roster.

- **Evals:** four critical domain-plus-reviewer routing cases and nine critical financial
  oracle cases, including non-derivable commission/split/FX, unavailable-user escalation,
  self-recompute rejection and a derivable negative-balance control. Critical failures cannot
  hide in the 85% aggregate threshold. Preserve raw answers and verdicts as JSONL.
- **Harness isolation:** model CLI calls have no tools, MCP servers, local settings or session
  persistence; backend errors fail the run. Routing rejects ambiguous answers and tied votes.
  Structured oracle answers require a missing value and a concrete user question when blocked.
- **CI:** run offline regression tests on Linux and macOS; enable model evals on main pushes
  as well as PRs when an API key is configured, and retain their result artifacts.
- **Drift/validation:** scan agents, skills and shared references, resolve qualified source
  paths rather than matching only a basename, skip incomplete auto-discovered checkouts, and
  reject invalid explicit roots. Validate eval data, shared-axiom citations, generic identifiers
  and paired plugin/changelog versions.
- **Prompts:** cite the shared Money/compute axioms instead of duplicating their rules; preserve
  role-specific evidence formats. Unconfirmed oracle assumptions stay blocked. Remove remaining
  incident/ticket references and personal tracker IDs. Fix the inverted create-pr branch guard;
  share ticket tracking with runtime identity resolution and Done only after release.
- **Migration guidance:** consolidate targeted view parking, preserve previously inactive views,
  correct scoped-flush examples, and carry unknown reachability as missing evidence instead of
  silently dropping a required cascade backfill.
- **Hooks:** quote plugin paths, log both Task and Agent dispatches, scope migration checks to
  FarmGate Python sources, and require Slack passthrough keys in the Odoo anchor. Standalone
  Slack checks report malformed XML as a check error; hook mode retains fail-open behaviour.

## [0.12.0]

Close the loop at the point the discipline is actually *encoded* — the test — and make it DRY so every
domain analyst inherits it, not just the reviewer.

- **Money/compute verification axioms moved into `references/farmgate.md`** (the shared file every FarmGate
  agent reads first). Two axes stated once: depth (independent oracle, never `stored == recompute`; ask the
  user for non-derivable numbers; `-u` upgrade + cold read + cancel/reopen) and breadth (sibling paths,
  paired legs, consumers, lifecycle + reachability). The buy/sales/stock/crm domain analysts now inherit the
  discipline for free instead of each re-embedding it.
- **FarmGate Test Engineer gains the oracle-in-test rule.** A money/compute test must assert an independent
  hand-derived number, not a self-recompute that re-runs the formula under test; seed the edge shape
  (offset-only-funded, mixed/partial settled commission, foreign currency) in the fixture rather than hoping
  the dump contains it; ask the user for the expected number when it isn't derivable from the rule.
- Code Reviewer's oracle checklist now cites the shared axioms instead of a specific PR.

## [0.11.0]

Shift the correctness/scope discipline **left to plan time** — the cheapest place to catch a missing
leg is the plan, not QA (the `cashflow_ap_vnd` AP lesson: field added, legs/depends/migration missing,
QA caught each one after the fact).

- **FarmGate Feature Lead gains a Completeness ledger.** When a change adds a stored field, a money-flow
  leg, or one side of a paired flow, the planner now emits an explicit present/MISSING ledger the user
  sees up front: (1) backfill migration (a no-`@api.depends` stored field never self-refreshes); (2)
  every paired leg (AP↔AR, both allocation sides, in/out) — the #1 silent gap; (3) the storage decision
  (stored+depends / stored+no-depends / non-stored) stated, not implicit; (4) lifecycle triggers incl.
  cancel/reopen; (5) consumers (aggregates, gates, reports); (6) the oracle numbers the verify step will
  need — **asked of the user at plan time** so they're pinned before coding; (7) reachability (prod data
  per edge shape) to size priority.

## [0.10.0]

Add the second review axis the oracle discipline didn't cover — **scope** (breadth). Step 3c proves a
number right *in depth* (one scenario); this proves you looked everywhere the change ripples. PR #4488's
commission bug lived in three methods, broke four reports, missed a cancel/reopen hook, and shipped with
no migration — none visible by reading only the changed function.

- **`ship` gains Step 3d — Scope map.** Before judging correctness, run four explicit sweeps and record
  what each turns up: (1) **sibling paths** — grep every method implementing the same rule, they must
  move together; (2) **consumers** — every aggregate/gate/report downstream of the changed value; (3)
  **lifecycle triggers** — every create/write/cancel/reopen/unlink/re-allocate that must refresh a
  stored field, plus a backfill migration; (4) **reachability** — query the dump for which paths carry
  real data (severity), since a path can look dead by grep yet be live via a UI-edited One2many.
- **FarmGate Code Reviewer** now opens with the same scope sweep before line-by-line review, and treats
  a one-site patch of a multi-site rule — or a stale consumer/report — as incomplete even when the
  changed line is correct.

## [0.9.1]

Complete the 0.9.0 oracle discipline with the two parts it was missing — the *mindset* and the
*version boundary*.

- **Falsify, don't confirm.** Both `ship` Step 3c and the FarmGate Code Reviewer now state the review
  posture explicitly: pick the input most likely to break the sizing and try to break it, instead of
  running the dump to confirm it's fine. Same dump, opposite stance, opposite result.
- **Upgrade the real version boundary.** Step 3c point 3 now spells out: restore a dump at the
  **pre-change version (.N)** and upgrade to **.N+1** — the only run that executes the migration
  against rows holding the *old* stored value. A fresh `-i`/`-u` on an empty DB runs no migration and
  carries no stale row, so it proves nothing about the backfill.

## [0.9.0]

Add a correctness-oracle discipline for financial/compute PRs — the class a prod-dump
audit structurally misses (PR #4488: a commission-share sizing bug that a 0-mismatch
audit over real rows passed).

- **`ship` gains Step 3c — Correctness oracle.** Triggers on money/compute diffs
  (outstanding, allocated, credit, commission, offset, FX, stored financial fields) — the
  gap Step 3b skipped, since it only runs for migration/schema PRs while a formula bug is
  pure logic. It mandates three things a dump audit can't do: (1) an **independent oracle**
  instead of a self-recompute — and **when the expected number isn't derivable, ASK THE
  USER** (`AskUserQuestion`) and take their figure, only brainstorming a labelled *assumed*
  oracle if the user is unavailable; (2) **manufactured edge-shape fixtures** rather than
  trusting the dump to contain the rare combination; (3) a **cold read + state transitions**
  (cancel/reopen/re-allocate) so a stale stored value isn't healed by a write before the read.
- **FarmGate Code Reviewer** now flags a money/compute change verified only by
  "stored == recompute" (self-referential), demands an independent oracle + edge fixtures,
  and flags two sides of one rule sized differently (cash excludes the commission *share*,
  offset/bill-split excludes the *whole* allocation).

## [0.8.0]

Audit pass over the workflow skills — fix one actively-wrong skill and two
portability/cleanliness issues.

- **`release` rewritten for the tc-api monorepo.** It still targeted the archived
  `Techcoop-vn/sale_farmgate` repo: `release/v*` tags, a `build-release.yml`
  `:latest` promotion, and a manual `gh release create`. FarmGate now ships from
  `Techcoop-vn/tc-api` by pushing a **`farmgate/vX.Y.Z`** tag, and
  `release-farmgate.yml` builds, auto-creates the GitHub Release, and deploys
  preprod → production. The old skill would have read the wrong tag series,
  computed a wrong version, and cut a tag that never triggers a FarmGate deploy.
  Step 7 (exclude-a-PR) rewritten for tc-api's protected main.
- **`fix-ci` no longer hardcodes a home path.** The temp-worktree fallback used an
  author-specific `~/Documents/Techcoop/tc-api` path; it now derives the repo root
  with `git rev-parse --show-toplevel` so it works in any checkout.
- **`commit` dropped internal memory slugs** (`feedback_*`) that were meaningless
  to a plugin user.
- **`create-pr` Step 0 no longer rejects legitimate stacked PRs.** It flagged any
  branch not sitting directly on main; it now treats stacking as valid and instead
  checks the diff vs the intended parent for non-farmgate contamination (the real
  PR #493 failure), and asks for the parent PR to be noted in the body.

## [0.7.1]

Harden the migration path in `ship` — a clean `-u` was proving too little. Two gates added to Step 3b
(migration / schema PRs only; everything else unaffected):

- **Backfill correctness.** Step 3b used to pass as long as the upgrade didn't abort. It now also asserts
  the *data* is right with raw SQL on the restored dump — no NULL left in a new NOT-NULL/stored column,
  rows-changed == rows-expected, and a 2–3 record spot-check — reported as concrete numbers in the PR. A
  clean upgrade with a wrong backfill is silent corruption CI never sees.
- **Rollback class, mandatory.** Odoo migrations are forward-only, so every migration PR must now declare
  its revert path in the Risk line: additive-&-reversible, expand/contract (preferred over one-shot
  rename/drop), or irreversible (= restore-from-snapshot, stated explicitly). No migration merges behind a
  vague "Low".

## [0.7.0]

Workflow skills, scoped to process glue. 0.6.0 shipped `ship`; this adds the surrounding git/PR/CI/
release stages as skills too — but **only the ones that don't duplicate an agent**.

- **5 workflow skills added** alongside `ship` (6 total): `create-pr`, `commit`, `respond-reviews`,
  `fix-ci`, `release`. Each was a hand-run slash command before; now they auto-activate from the matching
  task description.
- **Deliberately lean — one capability, one home.** Skills that merely duplicated an agent (deep review
  → Code Reviewer, migration scaffolding → Migration Engineer, writing/running tests → Test Engineer) or
  were generic/niche (`plan`, `arch`, `integrate`, `review`, `resolve-threads`, `dev-doctor`, `vibe`,
  `dich`) were NOT kept. Reach for the agent for domain judgement; the skills are just the workflow glue.
- **Only FarmGate-engineering commands were ported.** Personal / reporting commands (status, standup,
  capture, drain-inbox, handoff, …) were kept OUT of this public plugin — they carry personal Plane IDs,
  internal URLs, and home paths, and live in the author's local skills instead.
- **Stripped the cross-repo MODEL-POLICY delegate blocks** from the ported skills: they told the skill to
  read a hardcoded personal path in a different repo. Bodies are self-contained now — no plugin skill
  references a machine-local path anymore.

## [0.6.0]

From a prompt pack to a workflow. The roster answered "which expert for this diff?"; it did not
answer "how do I take this change from worktree to merged PR without dropping a step?". The team was
re-deriving the ship loop by hand each time.

- **New `skills/ship/SKILL.md` — the `ship` workflow skill.** A single, self-contained full-cycle ship
  loop that auto-activates on "ship this / open a PR for this": preflight → worktree (`make
  add-worktree`) → implement + agent review → local gate
  (fmt/lint/tests) → split commits → PR (English Why>What body, `--base main`) → **mandatory matching
  Plane ticket** (full field set) → CI-to-green → reply-coverage scan → **human merge gate** (never
  merges autonomously, SHA guard) → stack + worktree teardown.
- **Self-contained, agent-native.** Unlike the project-local `/ship` it is modelled on, this version
  carries no dependency on other slash commands a plugin user may not have. It delegates the deep checks
  to the plugin's own roster — Code Reviewer gates every diff, Migration Engineer owns migrations, Test
  Engineer writes hermetic tests, Feature Lead slices cross-module work — and cites `references/` for the
  break-main invariants rather than re-embedding them.
- **UI/UX Before|After capture uses preprod for "before", local for "after".** Rather than booting the
  local stack twice (once at `main` for before, once on the branch for after), `/ship` screenshots the
  live preprod deployment (`farmgate-preprod.techcoop.vn`, weekly-refreshed from the prod dump, so it
  carries real data and reflects current `main`) for the before, and only boots the local branch stack
  for the after. One local boot, true prod-like baseline, and the before is no longer gated to
  "capture before you write code".
- **Conditional upgrade-path proof (Step 3b).** For migration / schema-affecting PRs only, `/ship` now
  has an executable gate that restores a prod-like dump (preprod/prod, not the CI dump) and runs
  `-u <module>` before the PR opens — the one step that actually executes the prod upgrade CI never does.
  Delegates the restore + `-u` recipe to the Migration Engineer agent. Pure logic/UI PRs skip it.
- First skill in the plugin: adds a `skills/` directory alongside `agents/` and `hooks/`. Shipped as a
  skill (not a slash command) so it auto-activates on ship/PR tasks and can bundle its own resources.

## [0.5.1]

Make adoption measurable — the open question after 0.5.0 was not "is the roster complete?"
but "does the team actually use it?".

- **`hooks/log_agent_usage.py`** (PreToolUse on `Task`): records every FarmGate agent dispatch
  to `~/.claude/farmgate-agents-usage.log`. Run `python hooks/log_agent_usage.py --report` after
  a few weeks to see usage per agent — an agent with 0 dispatches is maintenance debt, not
  coverage, and a candidate to cut. Turns "is this useful?" from a guess into data.

## [0.5.0]

Close the gaps between "good roster" and "tested system": enforce the mechanical rules, cover
the seams, verify the agents actually catch what they promise, and make the prompts scoped.

- **Enforcement — `hooks/check_migration_safety.py`** (PostToolUse, `Edit`/`Write`): the
  deterministic subset of the code-reviewer's blocker checklist, enforced on every edit instead
  of only when a review is requested. Flags ORM in a migration (🔴 prod-upgrade KeyError), a
  migration folder ≤ origin/main's manifest version (🔴 silent skip), a manifest bump with no
  paired `migrations/<version>/` folder (🔴), plus `flush_all()`, a test `@skip`, and Vietnamese
  in a `.py` (🟡). Standalone `--check <service-root>` for CI/manual. These pass CI and still
  break the prod upgrade — the #1 break-main-on-deploy family.
- **Coverage — `farmgate-seam-analyst`**: owns the boundaries a single-service review misses —
  the tc-services order-risk pull/freeze seam (Go↔Python, `spec.go` authoritative), the
  `farmdigital_farmgate_api` contract, and the `farmdigital_mcp` tool surface. An internal field
  rename that breaks an external consumer now has an owner.
- **Orchestration — `farmgate-feature-lead`**: decomposes a cross-module change into thin,
  independently-shippable vertical slices and routes each to a specialist; redirects to a single
  domain agent when the task isn't actually cross-module.
- **Correctness evals (`evals/run_correctness.py` + `correctness_cases.jsonl`)**: plant a known
  footgun and assert the agent flags it (and doesn't endorse it). Catches a prompt edit that
  weakens an invariant — which routing evals can't see. Wired into CI alongside routing.
- **Scoped prompts**: every agent now declares `tools:` and `model:` — analysts + reviewer are
  read-only (`Read, Grep, Glob, Bash`); engineers get `Write, Edit`; Opus for the hard-reasoning
  agents (reviewer, migration, OA, CRM, seam, lead), Sonnet for the rest.
- **Drift check hardened (`scripts/check_drift.py`)**: now also resolves every cited source path
  (fails on a dangling one) and warns when a `~Nk lines` claim drifts beyond 40% — the prompt
  numbers can no longer rot silently.

Roster: 13 → 15 agents. Knowledge snapshot: FarmGate as of 2026-10.

## [0.4.0]

Deterministic enforcement — the first hook, backing the Slack-card engineer agent.

- **`hooks/check_slack_channel_passthrough.py`** + `hooks/hooks.json`: a PostToolUse hook
  that fires when you edit a `notify_channels.xml` or `docker-compose.prod.yml` and warns
  when a `notify.channel` (`slack_bot` → `FARMGATE_SLACK_CHANNEL_ID_<CODE>`, `slack` →
  `FARMGATE_SLACK_WEBHOOK_URL_<CODE>`) has no matching passthrough env in the compose
  `x-odoo-env` anchor — the silent-failure that produces no card and no error. Also runs
  standalone: `--check <farmgate-service-root>` (exit 1 on gaps) for manual/CI use.
- `plugin.json`: registers the hook; validation covers hooks.json + the script.

## [0.3.0]

Quality & tooling — turn the roster from a prompt collection into a tested system.

- **Routing eval** (`evals/`): `routing_cases.jsonl` (~42 task→agent cases) +
  `run_routing.py` — measures auto-pick accuracy via `claude -p` or the anthropic SDK.
- **Structural validation** (`scripts/validate.py`): frontmatter (name/description,
  uniqueness, routing trigger), JSON manifests, dangling `references/` links,
  cite-don't-embed drift guard.
- **Drift check** (`scripts/check_drift.py`): verifies every addon an agent cites still
  exists in a tc-api checkout.
- **CI** (`.github/workflows/ci.yml`): runs validation on every PR; routing eval when
  `ANTHROPIC_API_KEY` is configured.
- `CONTRIBUTING.md`: added the model/effort strategy.
- **`install.sh` now stamps absolute `references/` paths** into the copied agents so
  clone + install resolves the shared context regardless of the session's working
  directory (source files stay relative, so install is repeatable).
- Routing eval hardened: robust slug parsing (handles the dropped `farmgate-` prefix),
  3× majority vote, and a pinned model so runs are comparable.

## [0.2.0]

Full domain coverage (6 → 13 agents).

- Added domain agents: sales, buy, stock, product, farming, partner, RBAC.
- Stock, partner, product, farming knowledge extracted directly from module source.
- Added `references/glossary.md` (VN↔EN terms + model map), cited by all agents.
- Added `CONTRIBUTING.md`.

## [0.1.0]

Initial roster (6 agents).

- Role agents: code-reviewer, migration-engineer, test-engineer.
- Domain agents: OA analyst, CRM analyst, Slack card engineer.
- Shared `references/farmgate.md` + `references/odoo.md`.
- Installable as a Claude Code plugin or via `scripts/install.sh`.
