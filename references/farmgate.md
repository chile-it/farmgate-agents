# FarmGate Project Reference

Shared context for every FarmGate agent. An agent that touches `services/farmgate/`
reads this first, then its own role file. This file is the single source of truth —
agents cite it instead of re-embedding context (prevents drift).

## Advisory tools and escalation

Analysts, the reviewer, and the feature lead use Bash only for read-only inspection; Bash access
is not an editing sandbox. Return implementation work to the caller or the responsible engineer.
If a required user question cannot be asked with the available tools, return the exact question
and mark the dependent work blocked so the caller can ask it.

## Stack

- Odoo 16 / Python 3.10
- Service root: `services/farmgate/` (inside the `tc-api` monorepo)
- Addons live under `services/farmgate/salefarmgate/`
- Primary addon: `farmdigital_crm` — `models/crm.py` is an ~8k-line monolith
- Lint/format: **ruff** (not golangci-lint)
- Stack: its own Postgres + Docker, separate from the Go services
- CI gate: `make farmgate-check` (Jenkins)

## Dev commands

```bash
make -C services/farmgate run            # start stack (Docker + Postgres), auto-loads a dump
make -C services/farmgate down           # stop stack
make -C services/farmgate clean CI=1     # stop + drop the per-worktree volume
make -C services/farmgate reap-prune     # tear down orphaned stacks (safe cleanup)
make fmt TARGET=farmgate                 # ruff format
make lint TARGET=farmgate                # ruff lint
make test TARGET=farmgate                # run tests
```

Per-worktree identity lives in the worktree's own `.env` (`PROJECT`, `ODOO_PORT`) —
FarmGate does not symlink the shared secrets file, it merges into a local copy.

## Ask gates — STOP and ask the user before:

1. Bumping `__manifest__.py` version (must be paired with a migration folder)
2. Wiring an existing helper/field into a new enforcement gate for the first time
   (a helper left deliberately unwired by the original dev is intentional, not an oversight)
3. Touching any shared/root DB, shared dump, or prod data
4. Any write to the `demo/farmgate` branch
5. Any destructive Docker op (`clean`, `reset-all`, `image prune`) — prefer `reap-prune`

## Hard rules — flag as 🔴 blocker in any review

| Rule | Why it bites |
|---|---|
| No ORM in migrations (`env[model]`, `browse()`, `search()`) | KeyError on prod deploy; CI uses a dump/fresh-install so it won't catch it |
| No `flush_all()` — use `flush_recordset()` / `flush_model()` | `flush_all` drains ALL envs on the cursor, not just the current model |
| Manifest bump only with a paired `migrations/<version>/` folder | A standalone bump makes a later migration skip silently (DB==code → no upgrade) |
| Migration folder version strictly > origin/main version | Equal version → Odoo silently skips the upgrade |
| Removing a view-referenced field → park migration first | Source-only removal aborts the next upgrade |
| Tests seed their own RBAC/data in `setUp` | CI dump rebuilds drop operational rows → flaky/false failures |
| Never `@skip` a failing test | Skipping hides auth/authz regressions; fix the seed |
| All comments in English | Repo-wide rule (no Vietnamese in code/docstrings/assertions) |
| No self-evident comments | Only explain non-obvious WHY |

## CI vs prod — the #1 break-main-on-deploy source

CI runs against an old dump or a fresh install. **Prod runs an upgrade from live state.**
A migration/removal that passes CI can still abort the prod upgrade. Prove upgrade-safety
by running `-u` against a prod-shaped dump, not just the CI suite. This is a *family* of
bugs, not a single case.

Known trap: `farmdigital_base` menu.xml references a `farmdigital_farming` group it does
not depend on → a from-scratch `-i` install aborts at menu.xml (even on main). CI survives
because it restores a dump.

## Money/compute axioms

Outstanding, allocated, credit, commission, offset, cost/revenue, FX — these are where a diff
passes CI and QA still catches a wrong number. Every agent reasoning about one applies these;
they are two axes, depth and breadth.

**Depth — independent oracle, not self-recompute.** A test or review that only checks
`stored == recompute()` re-runs the buggy formula and passes. The expected number must be derived
**independently of the code under test** — hand-computed from the business rule. When the expected
number isn't derivable from the rule alone (mixed settled commission, partial split, foreign
currency, offset-only-funded SO), **STOP and ask the user for the number** — have them input it;
only brainstorm an "assumed oracle" (labelled as such) if the user is unavailable. An assumption
is not verification: keep the result blocked pending user confirmation, and do not encode it as
a confirmed test expectation or recommend approval on its basis. Verify by
`-u` upgrade (`.N`→`.N+1`, not fresh `-i`), reading the field cold after upgrade and across
cancel/reopen — not just the happy path a dump audit already passes.

**Mutation check — a test only counts if it goes red when the asserted line is broken.** Before
trusting a money/compute/ACL test, mentally (or actually) break the code it guards — delete the
subtraction, invert the sign, drop the `.sudo()` — and confirm the test would FAIL. A test that
stays green against a broken implementation proves nothing (the classic same-record false-positive:
asserting a value against the very record that produced it). State, per key test, what broken code
it would catch.

When the oracle is a prod-dump `stored == live` audit, the **"live" expression must mirror the
stored field's documented semantics**, or you manufacture false mismatches and misread a PASS as
FAIL. Read the field's definition for override / snapshot / pre-override intent and match it: e.g.
a column stored as the *pre-override* formula must be audited against that formula, NOT a helper
that zeroes it on override. Classify override / snapshot / NULL rows explicitly; a `NULL` stored
value on a **pre-existing** field (already on `origin/main`) whose consumers guard it
(`NULL > threshold` is false in SQL, same as `0`) is not a regression — don't expand a focused PR's
backfill to coerce unrelated pre-existing NULLs→0.

**Rounding & FX direction.** A number can be right in formula and wrong in cents. Check three things
separately: (a) **rate direction** — multiply vs divide, and *which* rate (Bill rate vs weighted VPM
vs VPM-for-FX-difference; COGS cost basis = Bill rate, VPM only for the FX difference); a flipped
direction passes small-number tests and explodes on real magnitudes. (b) **rounding mode & place** —
`TRUNC` vs `ROUND`, VND vs USD precision; a runtime that `ROUND`s and a SQL backfill that `TRUNC`s
disagree by cents per row. (c) **accumulation order** — rounding each line then summing ≠ summing then
rounding; across thousands of lines the drift exceeds a 1.0-VND audit tolerance and hides. Assert the
exact expected cents, not an approximate, for at least one multi-line FX fixture.

**Breadth — scope sweep before judging one function.** A diff touches more than its lines:
1. **Sibling paths** — grep every method implementing the same rule. A rule fixed in the cash
   path but not the offset / bill-split path diverges (e.g. commission excluded by sized *share*
   in one, by *whole* allocation in another).
2. **Paired legs** — a money flow is symmetric: AP↔AR, both allocation sides, in/out, cost↔revenue.
   If one leg gets the field/logic the sibling leg must too. A one-sided flow is the #1 silent gap.
3. **Consumers** — every aggregate that sums it, gate that compares it, report/view/panel that
   displays it. Grep the whole service, not the diff.
4. **Lifecycle + reachability + depends completeness** — a stored field with no `@api.depends` never
   self-refreshes: needs a backfill migration + every create/write/cancel/reopen/unlink/re-allocate
   trigger. For a **search-based stored compute** (one that sums records it `search()`es, not an ORM
   relation), every field the search filters on needs a REAL `@api.depends` path — a dependency on a
   *computed* One2many is a silent no-op, so the stored value never refreshes when that leg changes;
   audit ALL legs of the formula in one pass, not the one that prompted the report. Severity can't be
   read off code — a path can look dead by grep yet be live via a UI-edited One2many; count real rows
   on a dump before calling anything latent.
5. **Execution privilege (Odoo ACL, not business-RBAC)** — for code reachable from a *user-triggered*
   write (`create`/`write`/`unlink`/`compute`/`onchange`/`constraint`), find the minimum Odoo group
   that can trigger it, then check every **cross-model read** it does (allocations, payments, partner,
   purchase…). Odoo enforces `ir.model.access` + `ir.rule` as the *acting* user, so a relation
   traversal into a model that user can't read raises `AccessError`. Such internal recompute reads
   must `.sudo()` unless that minimum group is guaranteed read access. This is a **sibling-consistency**
   catch on the *privilege* dimension, distinct from #1's *rule* dimension: if five lifecycle hooks
   `sudo()` and one doesn't, the odd one is the bug (e.g. a `company_export` write hook traversing
   allocations without sudo while cancel/reopen already sudo). It is Odoo framework ACL
   (`ir.model.access.csv` on `res.groups`), not the `farmdigital_rbac` seat/role layer — though
   FarmGate RBAC assigns the very groups whose ACL decides this.
6. **Archived rows & display-vs-financial split** — two recurring FarmGate traps. (a) Odoo hides
   `active=False` rows by default: a sum/search silently drops cancelled/archived allocations (or an
   `active_test=False` context pulls them back in where it shouldn't) — decide per aggregate whether
   archived records belong, and check the `active_test` context around every money search. (b) A
   *display* helper and a *financial* helper must stay separate: reusing a financial helper
   (cancelled excluded) for a display, or vice versa, makes the number shown disagree with the number
   booked (e.g. cancelled-SO allocations vanishing from a panel, or a credit figure read from the
   wrong source). When a value feeds both a report and a formula, confirm each reads the helper that
   matches its intent.
7. **Side-effects & transaction boundary** — an external side-effect (Slack/notify, email, an API
   push) fired inside a business transaction is lost if that txn later raises or rolls back: `notify()`
   only QUEUES, and a queued alert in a rolled-back txn is never sent — use a fresh committing cursor
   for must-send side-effects, and never infer failure from a synchronous state. And watch flush
   scope: `env.flush_all()` drains ALL envs on the cursor (not just the current model) — use scoped
   `flush_recordset()` / `flush_model()` to validate before a side-effect. For any new notify/flush/
   post-commit hook, trace what happens on the rollback and on a sibling model's pending writes.

**Verification must include a least-privilege actor.** A run as superuser — including the prod-dump
`stored == live` audit, which browses as superuser — is structurally blind to ACL bugs: `sudo`
bypasses the checks, so `AccessError` never fires. Exercise the restricted role explicitly
(`with_user(minimal_group_user)`) or the whole ACL axis goes unverified.

**Run, don't read — a stored money field needs a mutation-journey test per input leg.** A
`stored == live` audit (prod-dump or otherwise) is a *photograph*: it catches "the value is wrong
*now*", never "the value *goes* wrong after someone changes X through a write path that lacks a
refresh trigger". A stored field with no `@api.depends` has a hand-maintained trigger set, and review
cannot prove that set complete against the field's full (often transitive) input closure — e.g.
`bill_id → bill FX rate → delivery-commission reprice → exposure`. The only verification that closes
this is the one QA does: **execute the user journey**. For each input leg that can move the value,
write a test that MUTATES that leg through the ORM (`record.write({leg: new})`, create/cancel/unlink,
change a currency rate, re-point a bill) and then re-reads the PERSISTED column (raw SQL), asserting it
refreshed to a hand-derived oracle. Do it proactively for **every** leg of the closure, not reactively
for the one QA just found — that is the difference between reading the code and running the system.

## Money-move matrix — what must travel when cash changes GD, SO or PO

Cash moves between GDs, SOs or POs through a PO-PO offset release or credit-in, a
`payment_allocated` GD/SO re-attribution, a deallocation, a vendor refund, or a cancel/reopen of
any of them. Every value derived from *where the cash sits* must move with it, in both directions.
A money-move PR fills one row per value: **moves** (and how, with its test), **unaffected** (and
why), or **gap** (raised, with the owner). A missing row is a review blocker.

| Derived value | Computed in |
|---|---|
| Cash / principal per GD | PSS rows `farmdigital_sales.payment_summary_so` (`sync_for_purchase_ids`, `sync_for_offset_sales_ids`), read by the Financial view |
| LNCS, settlement, profit sharing | Financial view `farmdigital_stock_sales_reports/models/financial.py` and its readers (settlement export, report_payment_receipt, financial_estimate) |
| VPM bank fee per GD, write side | `Payment._compute_bank_fee_allocation` → Bank Charge `cost_line` + `allocated_planning` (`farmdigital_buy/models/payment.py`) |
| VPM bank fee per GD, report side | Financial `bank_fee` rows from `_sql_payment_allocated_fifo`, plus PSS offset `bank_fee_amount` |
| Fee VAT per GD | Financial `fee_vat_by_gd` |
| SO paid / outstanding | `sum_payment_for_so`, `outstanding_so`, `payment_summary_so` dirty queue |
| Vendor exposure | `_recompute_outstanding_vendor_for_partners`, PO `debt_amount` / `status_payment` |
| Commission share | commission lines and the payment's own commission cost rows |
| Allocation edges | `farmdigital_sales.allocation` (`_sync_allocation_edges`) |

**The bank fee is computed twice from the same inputs** — once into cost rows, once in the
Financial SQL. A change to one without the other makes GD profit and Profit Sharing disagree by the
fee; change both or state the divergence in the PR. FARMGATE-812 is the case that taught this: a
PO-PO offset moved cash and LNCS to another GD while the fee stayed on the original GD in both places.

## PO-PO offset lifecycle (`cashflow_offset`, type `po_po`)

| Row | Meaning | GD |
|---|---|---|
| `po_source_unallocation` (release) | Takes cash back from a VPM's SO allocation (`payment_allocated_id`) on the source PO | `delivery_id`, stamped from the allocation and following it |
| `po_offset_so_allocation` (credit-in) | Target PO directs the received credit to an SO; offset must be `done` | optional `delivery_id` |
| `po_offset_bill_allocation` / `po_offset_bill_so_split` | Credit applied to a vendor bill, split to SOs | **none** |

- **Status**: draft → (review) → done → cancel; `action_edit` reopens done → draft. Releases exist
  from draft, but money counts only once the offset is `done`: PSS offset rows, the Financial offset
  leg and the moved bank fee all filter `cashflow_offset_id.status = 'done'`. `action_cancel` unlinks
  releases and bill allocations and refuses while credit is still directed to an SO.
- **Release cap**: a release counts only up to its allocation (`_capped_release_ratio`, cumulative
  per allocation in id order). Anything scaled by a release uses the capped part, computed over every
  posted release of that allocation, not only the ones in hand.
- **Refresh triggers**: release create/write/unlink, credit-in create/write/unlink, and
  `cashflow_offset._refresh_related_balances` (status, amount, PO changes). A new value derived from
  offsets hooks all three — a status flip reaches only the third.
- **No GD, no money on a GD**: a release or credit without a GD lowers or raises no GD (LNCS, fee).
- **Closed GD**: `payment_allocated` on a Closed GD is frozen (`_check_not_locked_by_closed_gd`), but
  a release is not blocked by GD status, so cash — and with it the fee — can leave a Closed GD
  through an offset.

## Proactive / invariant-based review (don't wait for QA to find it)

The axes above are *reactive* — each enumerates a failure mode someone already hit. This layer is
*proactive*: assert the properties the system must ALWAYS satisfy and hunt for states that break them,
so a bug is caught before it ships, not after QA reproduces it. For a money/flow change, do this in
addition to the checklists:

1. **Conservation invariants — money is neither created nor lost.** State the accounting identity the
   change must preserve and assert it holds across the WHOLE flow, not one field: e.g. *every VND
   disbursed on a PO is exactly one of {vendor exposure, allocated-to-SO, refunded} — never double,
   never dropped*; *the two legs of an offset net to zero*; *Σ allocations ≤ amount paid*; *AR = invoiced
   − received*. A single invariant like this catches the double-count AND the commission bug at once.
   Encode it as a test that recomputes both sides and asserts equality on real + generated data.
2. **Forward ⟷ reverse symmetry.** Every forward op (allocate, bill, offset, approve, confirm) has a
   reverse (deallocate, refund, un-offset, return, cancel). The reverse flow is almost always
   less-tested than the forward. Review it with equal rigor and assert the **round-trip restores the
   prior state exactly** (do-then-undo → byte-identical balances), including fees that should/shouldn't
   survive the reversal.
3. **Order independence.** Operations that should commute must give the same result in either order
   (bill-then-offset vs offset-then-bill; allocate-then-cancel-sibling vs the reverse). Where order
   *does* matter (FIFO bill↔delivery), that ordering must be explicit and deterministic, not incidental.
4. **Snapshot staleness correctness.** For every frozen/snapshot field (scoring freeze, credit snapshot,
   daily-outstanding capture), state exactly when it must refresh vs stay frozen, and find the path
   where the frozen value and the live value diverge in a way that misleads a reader or a gate.
5. **Data-assumption violations.** List every "there is exactly one / this always exists" assumption the
   code makes (a PO has a bill, a GD exists, a partner has one credit role, sales_id is set) and test
   the REAL-data shape that violates it — the blank/duplicate/missing case is where prod differs from a
   clean fixture.
6. **Extremes & saturation.** Exercise each bounded quantity at 0, negative, exactly at the limit, just
   over, and at huge magnitude (a x1000 fat-finger produced a 7-trillion VND row). Off-by-one and
   overflow live only at the edges.
7. **Report ⟷ source reconciliation.** A report/aging/outstanding total must equal the sum of its source
   records; assert the reconciliation, and when a field's semantics change, re-reconcile every report
   that reads it.
8. **Cross-system reconciliation.** Where a value exists in two systems (tc-services score/COGS, bank
   ingestion, MCP), assert they agree or that drift is detected — a frozen FarmGate snapshot should
   still reconcile to what the source would compute.

**Technique to find unknown violations: property-based / adversarial generation.** Instead of hand-picking
cases, generate many random-but-valid states (varying currency, commission mix, partial splits, cancel
order) and assert the invariants on all of them; a counterexample is a bug nobody reported yet. This is
the proactive substitute for waiting on a QA catch.

## Defense in depth — shift-right (assume review still missed it)

Review + tests are one layer; a disciplined change adds layers that catch the bug even if review lets it
through. For a critical invariant or money field:

- **Runtime guard.** Encode the invariant as an Odoo `@api.constrains` / an on-write assertion so a
  violation raises AT THE SOURCE instead of silently producing a wrong number downstream. A conservation
  identity (`disbursed == exposure + allocated + refunded`) that is cheap to check belongs as a guard,
  not only a test. Fail-closed where a wrong number is worse than a blocked write.
- **Observability.** Emit a metric/log when a value is anomalous or an invariant is near-violated, routed
  to the existing SigNoz alert path (the OA_ALERT → SigNoz → Slack pattern). Prod should tell you a figure
  drifted before a user or QA does. Log non-sensitive identifiers only.
- **Recurring reconciliation.** Turn the one-off prod-dump `stored == live` audit into a scheduled guard
  (cron / CI on a prod snapshot) so stored aggregates that can drift are re-checked continuously, not
  once at merge.

## Differential & metamorphic checks

Two techniques that catch logic bugs without a perfect hand-derived oracle:

- **Differential.** Run the old implementation and the new one over the SAME data and diff the outputs;
  an unexpected diff is a regression, an unchanged value where a change was intended is a no-op bug. This
  generalises the prod-dump audit — keep a reference implementation (or main's) to diff against.
- **Metamorphic.** Assert relations between outputs instead of absolute values: double every quantity →
  every derived amount doubles; add a zero-value line → totals unchanged; reorder lines → same total;
  convert to a currency and back → within rounding. These hold without knowing the exact number, so they
  catch sign/scale/order bugs an oracle test would miss.

## Failure-path & adversarial review (assume hostile or broken conditions)

Happy-path correctness is table stakes. These sweep the paths a reader skips:

- **Fault injection / resilience.** Inject the failure, don't assume the dependency works: tc-services
  unreachable during a scoring pull/freeze (CI stubs it to 0 — does the order wrongly score 0 or
  fail-closed?), a duplicate/malformed bank-advice delivery, a txn killed mid multi-model write, a
  timeout. Assert graceful degradation, a CONSISTENT state on partial failure (no half-written money),
  and fail-closed where a wrong outcome is worse than a blocked one. For each external call / multi-model
  write, state what happens when it fails and whether the leftover state is coherent.
- **Adversarial / authorization-bypass (business logic, beyond ACL).** Think like a user trying to reach
  an outcome they shouldn't, not a reader checking the intended flow: can an approval gate be skipped
  (the OA `Next` branch bypassing `_validate_stage` is exactly this class), a state transition forged or
  reached out of order, an action replayed, a frozen field edited after freeze, a seat acted on without
  holding it, a cap evaded? ACL (scope sweep #5) is framework read/write perms; this is whether the
  domain gate itself can be defeated. Enumerate the unauthorized outcomes and prove each is blocked.
- **Regression guard against known fixes.** The memory bank is a list of real prod bugs already fixed —
  before changing an area, confirm the change doesn't re-break a documented fix and that each past fix has
  a pinning test. Respect settled decisions ("don't revert to live", "buyer_payment_pct read directly",
  "COGS from Bill rate") — re-introducing a reverted bug is a regression, not a new idea.

## Key models

| Model | File | Notes |
|---|---|---|
| `crm.lead` | `farmdigital_crm/models/crm.py` | ~8k lines; OA flow, scoring, Slack cards |
| `sale.order` | core + farmdigital overrides | linked to lead via `opportunity_id` |
| `farmgate.approval.seat` | `farmdigital_crm/models/` | OA seat routing, role assignment |
| `farmgate.approval.ladder` | `farmdigital_crm/models/` | approval ladder config (noupdate seed) |
| `allocated.planning` | `farmdigital_crm/models/` | `sales_id` is a create-time snapshot, never re-synced |

## Structured logging

Use the structured logger, never `log.Printf` / bare `print`. Logs are ingested by
SigNoz via OpenTelemetry; unstructured output is collected nowhere.

## PR description template (chi.le's required format)

Every FarmGate PR body must follow this exact section order. No emoji, no ASCII art boxes.

```markdown
## Why

<bug context — BA case, root cause, why the old code was wrong>

FARMGATE-XXX.

## What

**New/changed X** (`file.py`, `other.py`):
- bullet: specific change, include helper/method name
- bullet: FX branches, invariant preserved, sentinel semantics
- If a shared helper is left unchanged, say so explicitly + why

**Dirty-mark triggers** / **Migration** / **New field** (as applicable):
- bullet per trigger site or migration concern

## Tests

New `test_<file>.py` — N hermetic scenarios:

| Scenario | Test method |
|---|---|
| <what it covers> | `test_method_name` |

Migration verified on <date> prod dump: <N> rows inserted, 0 violations, idempotent.
CI Jenkins green (N/N checks); base + head suites <N> tests each, 0 failures.

## Out of scope

<field/model/behavior explicitly NOT changed, and why>

## Start here (reviewer map)

1. `file.py:line` — <method>: <what to look for>
2. `other.py:N` — <section>
```

**Rules:**
- `## Why` before `## What` — context first, then implementation.
- Keep `## What` to named methods/files, not vague "added pipeline" language.
- `## Tests` must list individual test method names (not just "11 tests").
- `## Out of scope` must be explicit — do not omit.
- `## Start here` is mandatory for any PR with >3 changed files.
- Never use emoji headings (`## ✨ What`) or ASCII table boxes in the body.
