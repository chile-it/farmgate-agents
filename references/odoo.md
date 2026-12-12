# Odoo 16 Engineering Reference

Generic Odoo 16 patterns the FarmGate agents rely on. Not FarmGate-specific —
good practice for any Odoo 16 addon. Pairs with `farmgate.md` for project specifics.

## Before building a fix

Check whether `origin/main` already changed the file you are about to touch:

```bash
git fetch -q origin main && git log -1 origin/main -- <path/to/file.py>
```

A worktree or feature-branch base can lag `origin/main` by hours; a recently merged PR —
sometimes QA fixing their own reported ticket — may already resolve it. Scan recent subjects for
the ticket's keywords before investing in analysis or code. Rebuilding an already-merged fix is
the most expensive way to find this out.

## Migrations

### Version discipline

```bash
# Always check origin/main's current version BEFORE creating a migration:
git show origin/main:<addon>/__manifest__.py | grep '"version"'
```

- New `migrations/<version>/` folder name = current + `0.0.1`, strictly greater.
- Bump `__manifest__.py` to the same new version in the **same** PR.
- Folder version == DB version → Odoo skips the upgrade with no error.
- Remove a migration → revert its manifest bump too. They are a paired unit.

### Raw SQL only — never ORM

```python
# CORRECT — survives a prod upgrade
cr.execute("UPDATE sale_order SET state = 'cancel' WHERE id = ANY(%s)", (ids,))

# FORBIDDEN — KeyError when the registry isn't fully loaded during upgrade
env['sale.order'].browse(ids).write({'state': 'cancel'})
```

The model registry is not guaranteed loaded during a migration. ORM calls that pass
in CI (dump already migrated) throw `KeyError` on a real prod upgrade.

### Standard scaffold

```
migrations/
  16.0.1.N/
    __init__.py       # empty
    post_migrate.py   # def migrate(cr, version): ...
```

```python
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:          # None on a fresh -i install; skip
        return
    cr.execute("...")        # raw SQL only
    _logger.info("Migration 16.0.1.N: <what changed>")
```

### Park migration (removing a view-referenced field)

A field still referenced by active child views can abort parent-view validation during
upgrade. Use a targeted pre/data/post sequence with the Migration Engineer:

1. Resolve the affected child views by exact xmlid and record which are currently active.
2. In the pre-migration, park only those active views using raw SQL; retain their IDs for
   the post-migration in the upgrade transaction.
3. Load the corrected view definitions without the removed field.
4. In the post-migration, reactivate only the recorded views. Preserve views an administrator
   had already disabled. Log counts and verify against the pre-change version on a dump.

Do not replace XML by casting `arch_db::text` back to `xml`: translated view architecture
must preserve its storage type and language mappings. Inspect the schema before any SQL edit.

### Backfilling a stored compute after a logic change

Changing the *body* of a stored computed field — or a constant/helper it reads — does NOT
recompute existing rows. Odoo recomputes a stored column only when a tracked `@api.depends`
leg changes, never when the compute logic changes. So after the code lands, every row written
under the old rule keeps its old value until something unrelated happens to touch it. CI hides
this (its dump is re-migrated from scratch); prod keeps showing the stale number.

**A stored-field fix is not done until existing rows are refreshed** — ship a backfill migration
in the SAME PR:

- Scope it precisely: only the rows where the old and new rule disagree (e.g. rows linked to a
  record in the now-excluded state), found by a raw-SQL `SELECT` of their ids. Leave every other
  row untouched.
- Prefer raw SQL. When the value genuinely cannot be rebuilt in SQL (multi-currency / cross-model
  formulas that would diverge from the ORM), the Migration Engineer may take a **scoped ORM
  exception**: queue a recompute + flush on the scoped recordset via `_write` (never a business
  `write()`), as an **end-migration** so every module's overrides are loaded. This is the one
  sanctioned break of the no-ORM rule; it must cite precedent, stay scoped, and never be a
  full-table recompute.
- Write the pre-change values to a backup table first and document the exact rollback SQL.
- Make it re-run safe: scope and values recomputed from current data, the backup kept from the
  first run.

A ticket that says "no backfill" is describing intent, not licensing a half-fix: if the screen
reads a stored column, the backfill IS the fix for existing data — raise it rather than shipping
code that leaves the reported record wrong.

### Verifying a stored-compute change: the oracle must be independent

Two traps when proving a stored-compute change on real data — both produce a confident "pass" on
broken logic:

1. **Consistency ≠ correctness.** `recomputed_column == my_SQL` proves nothing when that SQL
   re-implements the compute's own JOINs/filters — a wrong formula matches a wrong re-statement of
   itself, so a 0-mismatch sweep across thousands of rows can still be entirely wrong. The oracle
   must be DERIVED INDEPENDENTLY of the formula: hand-trace a handful of real records from their
   source relations (a GD → that GD's own `sales_id`, a bill → the invoice it's mapped to), or use
   the exact values the ticket/BA states as expected, then compare the CODE's output to THAT. A
   full-table self-consistency check is a sanity bound, not the proof; always back it with a few
   rows checked against a source of truth the compute did not produce — ideally the exact record
   named in the ticket.

2. **Reading a stored field does NOT recompute it.** After the new code lands,
   `recs.invalidate_recordset(['f']); recs.f` returns the STORED (old) value — invalidation only
   drops the cache and Odoo re-reads the column. To see the NEW output on existing rows you must
   call the method directly (`recs._compute_f()`) or run the `-u` that drops + recomputes the
   column (the migration path). An `odoo shell` "check" that invalidates and reads will happily
   print the stale value and look like a pass. (In a TransactionCase this trap is hidden: creating
   fixtures mutates a tracked `@api.depends` leg, which marks the field to-compute, so the read
   there DOES recompute — which is exactly why a green unit test still needs the real-record oracle
   above.)

3. **A branched compute needs an oracle that EXERCISES the branch — and prefer a union over
   either/or.** When the compute picks source A vs B by a condition or an assumed invariant
   (`lines = own if cond else children`), an oracle that re-states the same branch agrees with buggy
   code on the shape the data happens to exercise, so it "confirms" the bug. The oracle must be
   derived from the raw source rows AND must cover the branch the data does not obviously show.
   Worse, the invariant the branch trusts may simply be false in prod: in FARMGATE-619 the compute
   assumed "a master bill never holds its own mapping rows, only its children do" (an analyst's
   invariant) and used `child_ids` only — but **35 of 43 real masters carried their own rows and
   silently showed a BLANK column**, and a children-only SQL oracle reported 0 mismatch because it
   mirrored the same wrong branch. **Treat a domain-analyst invariant as a hypothesis to test on
   real data, not a correctness guarantee; when a union/superset is correct and cheap
   (`own | children`), prefer it over `if/else` so a false invariant cannot drop data.**

## Flush scope

```python
env.flush_all()               # drains ALL envs on the cursor — rarely what you want
env['sale.order'].flush_model(['field_a'])  # flush fields on one model
records.flush_recordset(['field_a'])        # flush fields on specific records
```

Validating one side-effect? Use the scoped variants. `flush_all()` has transaction-wide
reach and can trigger unrelated recomputes / constraint checks.

## Stored computed fields in tests

Seeding a stored computed field via raw SQL in a test? Flush the field FIRST, or the
deferred recompute overwrites your seed:

```python
record.flush_recordset(['is_master'])          # drain the pending recompute
self.env.cr.execute("UPDATE ... SET is_master = true WHERE id = %s", (record.id,))
record.invalidate_recordset(['is_master'])     # re-read from DB
```

## Hermetic tests

A test seeds every precondition it asserts on and never reads the CI dump's *operational*
rows (seat holders, tiers, org tree, outstanding). CI restores a prod-like dump and stubs
tc-services (`TC_SERVICES_HOST=stub:0`), so leaning on dump rows is tempting and
deterministic-fragile: a dump rebuild reds the suite with no code change.

| Layer | Data source | Purpose |
|---|---|---|
| Unit / integration (most tests) | Seed in `setUp` | Business logic. Deterministic, dump-proof. |
| Migration / upgrade | Prod dump + `-u <module>` | Old-shape data transforms (cannot be seeded). |
| Smoke | Prod-like dump | Boots / installs / upgrades without crashing. |

- Structure (ladder levels, roles, capabilities) ships in module XML; seed only WHO holds each
  seat: `seed_approval_ladder(self.env)` in `setUp` (creates role assignments + level holders).
- Submitting an order needs the external-risk pull neutralised: patch
  `order_risk_client.freeze_order_classifications` / `_fetch_order_lane` in-test.
- Tests asserting EMPTY resolution (fail-closed authz) need a clean baseline: clear stray dump
  holders via `sudo()` or assert only on levels the test created.
- External services (tc-services, Slack): always mock, never call.
- `assertRaisesRegex(..., "msg")`, not bare `assertRaises` — pin the message so the test cannot
  pass for the wrong reason. Each raising case needs a parallel "does NOT raise" case.
- A `context.get("skip_xxx")` gate needs both branches tested.
- **Never blanket-`@skip` failing tests to get CI green.** It silences fail-closed authz checks
  and owners reject it. Skip only an irreducible test, with the real failure, a tracking issue
  and an owner.

Fixture gotchas (models tightened constraints over time):

- `partner` needs `organize_type="hokinhdoanh"` to bypass the VN `check_country_state`.
- cogs product needs `code` (`[A-Z0-9]+`, no `-`) + `uom` + `hscode` + `crop_variety_id`; prefer
  searching an existing one. Service/discount → `category_type="sanphamdichvu"`,
  `product_type="dichvu"`, `cost_group="other"`.
- `farmdigital_stock.move` needs `partner_id` + `move_type="xuat"`.
- `farmdigital_sales.sales` needs `shipment_type`; a bill needs `currency` + `to_currency_vnd`.
- allocation needs `qty_received` on the purchase_line (force via SQL + `cache.set` +
  `remove_to_compute`); `tax` is a Selection **string** (`"10"`, not `10`).
- Mocking a `_check_*` constraint cannot bypass it → force the field via SQL.

Green is not enough. Before calling a test done: does the fixture cover production shape
(duplicates, partial state — e.g. duplicate allocations sharing `(delivery_id, purchase_line)`)?
Does the code path go through ORM `write()` side-effects the fixture never triggers? Is there an
idempotent "already migrated" case for a migration?

## Running module tests

Token discipline: never let the full Odoo test log into context. Redirect to a worktree-local
file (`<wt>/.cache/test-<module>.log`, not `/tmp`) and grep
`FAIL|ERROR|Traceback|Ran [0-9]+ tests?|failed`. Open only the failing context with `grep -A20`.

1. **Quick** — `make -C services/farmgate test-module MOD=<module>`: clones the worktree DB into
   `salefarmgate_test` and runs `-u <module> --test-enable`. First run creates the clone;
   `make -C services/farmgate test-init` rebuilds a stale one.
2. **Faithful throwaway** (migrations, code touching accumulated data) — clone a fresh DB from the
   running local DB (which carries prod-shaped data), then `-u <module> --test-enable
   --stop-after-init` on the clone. Never `-u` directly on the working DB: the upgrade and
   post-migration COMMIT there and make the migration test one-shot.
3. **Fallback** when the Makefile cannot find the stack — `docker exec` into the worktree's odoo
   container and run `odoo -c /odoo/odoo.conf -d <db> -u <module> --test-enable
   --stop-after-init --log-level=test`, bypassing the entrypoint's auto-update.
4. **Never `-u all`.**
5. **Where to run** — start with `fg-test-plan` (`scripts/test_plan.py`; symlink it into
   `~/.local/bin`) in the PR's worktree. It reads the diff against `origin/main` and prints the exact
   commands: the TDD `TAGS` (test classes changed, or mapped from the changed file/model), the module
   gate, whether the VM is needed, and what Jenkins covers. Run what it prints; paste its risk lines
   and the results into the PR's Tests section. Machines (Chi's laptop OrbStack stack, Chi's Azure VM
   dev-personal-02 with 2 vCPU, 7 GB and the prod dump, Jenkins):
   - **Laptop:** the TDD loop with `TAGS=/<module>:<TestClass>`, the module's own suite
     (`TAGS=/<module>`) when it has ≤ 800 tests, uncommitted code, UI smoke tests and screenshots.
   - **VM** (`~/.config/herdr/tools/vm-test.sh <PR|branch> <MOD> <TAGS> --wait`; code pushed, VPN on)
     only when the plan reports prod-data risk: migration, manifest, ACL, stored field, a changed
     stored-compute body, `@api.depends`, SQL view or constraint, `noupdate` data. Then the
     upgrade-path proof, migration + `rollback.sql` rehearsal and data-impact snapshot on the same
     dump; compare timings only between runs on the VM.
   - **Jenkins:** the full suite and every dependent module on each push. Don't repeat it locally or
     on the VM; rerun only the classes it reports red.
   - Never run a module without `TAGS`: `-u <module>` alone also runs every dependent module's tests
     (`farmdigital_partner` on the VM: 9,961 tests, 6 h 21 min, 11/12/2026). `vm-test.sh` refuses
     without `TAGS` unless `--all`. One VM run at a time; the runner rebuilds the test DB per run and
     stops the stack afterwards (status `~/vm-tests/latest.json`, log `~/vm-tests/<id>.log`).
6. Pass = no `N failures of N tests` line. Report red as red; separate environmental failures
   (image build, fresh-install `menu.xml` ParseError, missing tc-services) from code bugs by
   reproducing on the untouched base commit.

## Correctness & safety axes (review/test checklist)

Beyond the money axioms in `references/farmgate.md`, sweep these generic Odoo bug classes. Each has
reached prod in a FarmGate ERP; none is caught by a happy-path unit test.

**Numeric safety**
- Float comparison: use `float_compare` / `float_is_zero` (or the currency's rounding), never `==`/`>`
  on raw floats — `0.1 + 0.2 != 0.3` surfaces as a cap check that silently fails.
- Sign / refunds: confirm negative amounts, refunds and reversals carry the right sign through the
  formula; a `max(..., 0)` can mask a wrong-sign bug.
- Division / None: guard `x / qty` when `qty` can be 0, and arithmetic on a field that can be `None`.

**Time**
- Timezone & date-boundary: Odoo stores UTC; business dates are GMT+7. A date derived from a datetime,
  a "today" comparison, or a day-bucketed report can be off by one across midnight. Compute in the
  user/company tz explicitly; never compare a naive datetime to an aware one. Test a value near the
  00:00 GMT+7 boundary.

**UI lifecycle (onchange / NewId)**
- `@api.depends` display computes re-run on a `NewId` during onchange: `.sorted('id')` crashes and
  `search([('id','in', self.ids)])` empty-drops (NewId has no DB row). Guard
  `if isinstance(rec.id, NewId) and rec._origin: delegate to _origin` — patching `.sorted` alone is
  symptom-chasing.
- Onchange ↔ create/write divergence: logic that sets a value only in `@api.onchange` does NOT run for
  API / import / server-action writes. Business invariants must live in create/write/constraint, not
  only onchange, or UI-created and API-created records diverge.

**Raw-SQL safety**
- Parameterise every value: `cr.execute(sql, params)` with `%s`, never an f-string / `%`-format of a
  value into the SQL — injection and quote-breaks, and the migration layer is almost all raw SQL.
  Table/column *identifiers* can't be `%s`-bound; whitelist them, don't interpolate user input.

**Schema & data evolution**
- Adding `NOT NULL` / a required field to a column with existing NULL rows → upgrade aborts: backfill
  in a pre-migration BEFORE the constraint is applied.
- Adding a UNIQUE constraint with existing duplicates → upgrade aborts: dedupe first.
- Removing / renaming a `selection` value that historical rows still hold → those rows break on
  read/write: migrate the old values first.
- Field type / precision change (e.g. int→NUMERIC, digits): confirm existing data converts and no
  stored compute reads the old type.
- SQL report-view drift: a view (`ar_ap_aging`, `revenue_report`, `outstanding_realtime`) that reads a
  field whose semantics the diff changed must be updated too; check JOIN/NULL/GROUP BY.
- A view referencing a field removed from the model, OR a group/xmlid it doesn't depend on, aborts at
  module load (not caught by unit tests) — park the field, declare the dependency.

**Create-time security**
- A NEW model needs an `ir.model.access.csv` row per group (CRUD) and, if row-scoped, an `ir.rule` —
  forgetting it means nobody (or everybody) can access it. Record-rule too permissive/restrictive for
  a role combo leaks or blocks rows.
- Never log PII, secrets, tokens, auth headers or raw request payloads — log non-sensitive identifiers
  only.

**Idempotency & concurrency**
- External ingestion (webhook, bank advice, import) must dedupe on a stable key — a re-delivered
  message must not double-book.
- A cron / queued job must be safe to run twice (overlap, retry) — set/upsert, don't blind-increment.

**Behaviour / state**
- State-machine reachability: can this action run in a state it shouldn't (approve-after-approved,
  cancel→reopen→cancel)? Guard at the mutation, not only at submit.
- Orphaned records after cancel/unlink: child SO/PO/allocation rows left dangling when the parent is
  cancelled.
- Partial-update semantics: `None` / absent ≠ `0`. Don't coerce a not-provided value to a zero that
  overwrites existing data.

**Performance at prod scale**
- No `search()` / `browse()` inside a per-record loop (N+1); batch it. A new stored compute must not
  recompute the whole table on every unrelated write — scope its `@api.depends`.

**i18n**
- Don't shadow the `_()` gettext name (a local var named `_`, or `from x import _` collisions) — it
  silently breaks translation and can raise.
