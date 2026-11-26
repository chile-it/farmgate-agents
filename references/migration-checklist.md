# Migration checklist (FarmGate data migrations)

Companion to `references/odoo.md` → Migrations. The Migration Engineer applies this file
to every data-changing migration; the Code Reviewer blocks a migration PR that cannot show
the artefacts it asks for (grain map, cardinality proof, before/after totals, rollback SQL,
idempotency proof, dry-run output).

## Determine the version

**ALWAYS read `origin/main` — not the working tree — to get the current version:**
```bash
git show origin/main:salefarmgate/<module>/__manifest__.py | grep '"version"'
```
Why: another PR may have bumped the manifest on main since you branched. If you read from your working tree, you may use a stale version and create a folder at a version the DB is already past → migration silently skipped on deploy.

- Bump the last segment of the `origin/main` version (e.g. `16.0.1.9.96` → `16.0.1.9.97`).
- **Migration folder name MUST equal the new (bumped) version.** Both the folder `migrations/<new_version>/` and `__manifest__.py` `"version"` must be updated to the same value. Never name the folder after the current (pre-bump) version.
- **Removing a migration? Revert the manifest bump too.** If you drop or revert a migration file, revert the corresponding `__manifest__.py` version bump — never leave manifest bumped with no migration to match.
- The Odoo framework runs the script when DB version < code version during `-u <module>`.
- Create the directory `salefarmgate/<module>/migrations/<new_version>/`. Choose `post-migration.py` (after the schema is updated — the default for backfill/recompute) or `pre-migration.py` (change columns before the model loads).

## Check side-effects BEFORE writing code (MANDATORY)

Before choosing ORM or raw SQL, read the `write()` of every model you'll touch:

```
ORM write/create/unlink can always trigger:
  ├─ tracking=True fields        → auto chatter log per record (Odoo core, cannot skip)
  ├─ @api.constrains             → 134 instances in the project, fire when writing that field
  ├─ @api.depends cascade        → stored field recompute chain → write() one layer down → more guards
  ├─ packing-list / merge check  → UserError / ValidationError
  ├─ message_post ungated        → chatter spam (purchase_line, sales_line, etc.)
  ├─ _notify_slack               → Slack spam (payment status transitions)
  ├─ cascade write to model      → sales, receipt, invoice all have ungated cascades
  └─ _sync_* chain               → unnecessary heavy recompute
```

**Migrations ALWAYS use raw SQL. No exceptions.**
ORM write/create/unlink is forbidden in a migration — even when a model looks "clean" today, another PR can add a guard to its write() at any time.

**Models known to have dangerous guards**. Highlights:

| Model | Method | Hazard type | Gate flag |
|---|---|---|---|
| `allocated_planning` | `write/create/unlink()` | UserError (packing/merge/qty), `_sync_cost_lines`, goods-edge | `skip_merge`, `skip_constraint`, `skip_sync_cost`, `skip_allocation_sync` |
| `farmdigital_buy.purchase_line` | `create/write/unlink()` | `message_post()` ungated | **NONE** → raw SQL required |
| `farmdigital_sales.sales_line` | `create/write/unlink()` | `message_post()` ungated + UserError on unlink | **NONE** → raw SQL required |
| `farmdigital_sales.receipt` | `write()` | 4-way cascade (sync_children, sync_invoices, make_confirm, PaymentSummarySO) + ValidationError | **NONE** → raw SQL required |
| `farmdigital_sales.invoice` | `write()` | cascade receipt.write() when payment_id changes | **NONE** |
| `farmdigital_sales.sales` | `create/write()` | cascade `_update_partner_status_and_sales_count()` | **NONE** |
| `farmdigital_buy.purchase` | `_compute_has_unallocated_payment()` | `message_post()` OdooBot note | `skip_unallocated_notify` |
| `farmdigital_buy.payment` | `write()` | sync child + `_notify_slack()` Slack + direct SQL DML | `skip_sync_from_deposit` (partial) |

**Lesson (duplicate allocations)**: a migration used `_compute_tax()` + `flush_recordset(["tax"])` on `AllocatedPlanning` — ORM called `write({"tax": ...})` — the ungated merge block ran — Tapioca starch had duplicate allocs → ValidationError → crashed on dev, but tests passed because the fixture was clean.

**Lesson (guarantor rollup fan-out)**: a migration recomputed SO-level values correctly, but the guarantor rollup used a row-per-SO snapshot as the driver:
`snapshot b JOIN all_sales ss ON ss.partner_credit = b.partner_credit GROUP BY b.partner_credit`.
If the same guarantor appears in N snapshot rows, the guarantor total is multiplied by N. Before writing any aggregate/rollup SQL, state the grain of every temp/snapshot table and de-duplicate or pre-aggregate parent keys (`SELECT DISTINCT partner_credit ...`) before joining to all historical child rows.

## Content principles
- **Every SET field**: raw SQL `UPDATE ... SET col = val WHERE ...`.
- **Recompute a stored computed field**: call `_compute_*()` to get the value, but flush via raw SQL `UPDATE`, NOT `flush_recordset()` (it calls ORM write).
- **Don't reimplement business logic in SQL** (SQL-drift bug) — use the compute method to calculate, SQL to write.
- **No fan-out rollups**: for every `UPDATE ... FROM`, `JOIN`, and `GROUP BY`, document the driver grain and assert it cannot multiply totals. A row-level snapshot may update those rows, but a parent rollup must be driven by distinct parent keys or an already grouped subquery.
- **Idempotent**: re-running is harmless; keep the original snapshot as a baseline (skip if the backup table already exists).
- **Batched** (e.g. 200/batch) + commit per batch → limit transaction size / lock-hold on prod.

## SQL grain/cardinality checklist (MANDATORY)
Before writing or approving migration SQL, fill this out in your notes and PR body:

1. **Table grain map**: for every source/temp/snapshot table, state one row per what:
   - examples: one row per SO, per PO/SO pair, per delivery, per payment allocation, per guarantor.
   - If a table has duplicates by the join key, write the duplicate count query before using it in a join:
     ```sql
     SELECT key, COUNT(*)
     FROM table_or_temp
     GROUP BY key
     HAVING COUNT(*) > 1
     LIMIT 20;
     ```
2. **Join cardinality proof**: for every `JOIN`, identify expected cardinality:
   - 1:1, many:1, 1:many, or many:many.
   - Any many:many join in a migration is BLOCKING unless one side is de-duplicated/pre-aggregated first.
3. **Rollup driver rule**:
   - Updating child rows can be driven by child snapshots.
   - Updating parent rollups must be driven by `SELECT DISTINCT parent_key` or a subquery grouped to exactly one row per parent.
   - Never drive a parent rollup directly from a row-per-child snapshot.
4. **Expected-vs-actual aggregate proof**:
   - For every rollup field, run a dry-run query comparing stored value to independently recomputed expected value at the same grain.
   - Example:
     ```sql
     WITH touched AS (... DISTINCT parent_key ...),
     expected AS (... GROUP BY parent_key ...)
     SELECT COUNT(*) AS mismatches
     FROM parent p
     JOIN expected e ON ...
     WHERE COALESCE(p.rollup, 0) IS DISTINCT FROM COALESCE(e.expected_rollup, 0);
     ```
   - `mismatches` must be `0` for touched parents after the migration dry-run.
5. **Blast-radius totals**:
   - Record before/after/delta for each overwritten numeric field.
   - Use both global totals and touched-record totals. If global totals move wildly while touched totals are small, STOP and investigate.
   - Row counts alone are never sufficient proof.
6. **Anomaly gate**:
   - Add a dry-run assertion or manual gate for impossible deltas, e.g. totals multiplying by 2x+, negative where impossible, changed parent count > distinct touched parent count.
   - If the gate fails, rollback immediately and do not deploy.
7. **Rollback scope**:
   - Snapshot every row/column being overwritten before the first update.
   - For parent rollups, snapshot parent rows too if the migration overwrites them, not just child rows.
   - Ship a **`rollback.sql` in the same version folder** (precedent: 16.0.1.10.94, 11.02, 11.04, 11.07). Inside
     `BEGIN … COMMIT`, it undoes every write: deletes the rows the migration inserted, puts back constants it
     changed, and restores overwritten stored values from the snapshot table. Each statement matches only the
     migrated state (`WHERE amount = <migrated value>`), so a row edited since stays as it is and is listed by a
     `SELECT`. Leave the snapshot `DROP TABLE` commented out until the rollback is confirmed.
   - Dry-run `rollback.sql` on the upgraded dump inside `BEGIN … ROLLBACK` and compare with the
     pre-migration values before pushing.
8. **Idempotency proof**:
   - Run the migration twice on a throwaway clone or simulate second run.
   - Second run should either no-op or keep the same result without widening scope.

## Compute-fidelity checklist (MANDATORY — mirror the ORM EXACTLY)
ORM is forbidden in migrations, so the SQL **re-implements** the stored-field compute. That re-implementation is the #1 source of bugs in this repo: every recomputed field is a chance to drift from the `@api.depends` method that is the source of truth. For **each** stored field the migration writes, open its compute method and diff line-by-line:

1. **Same arithmetic** — operands, order, constants, sign. No "display-rounded" intermediate values.
2. **Every `company_export` branch replicated** — `farmgatesg` vs `farmgatevn` vs others often differ. Replicate each branch; do not assume one formula. (Bug: `total_used` farmgatesg backfill copied the *cost* formula.)
3. **Same source-of-truth and fallback chain per field** — these differ BETWEEN fields. e.g. `_compute_sum_total_cost`/cost falls back `purchase_line.price → unit_price`, but `_compute_total_used` uses `purchase_line.price` with **NO** `unit_price` fallback. Verify the fallback for *this* field, not "the usual one".
4. **Same rounding boundary** — per-line `_vnd`/`round(...,0)` before summing vs round-after-sum changes the result. Match where the snap happens.
5. **Same rate source** — default `buy_rate_to_vnd` vs `_po_actual_vnd_rate(...to_currency_vnd)`. If a *later* migration re-rates (see Step 1e), the earlier one must stay on the default rate.
6. **ORM implicit-filter replication** — when the compute reads a `.search()`, recordset traversal, or `.filtered(...)`:
   - `self.search([...])` applies the default `active=True` (plus `company_id` and record rules). Replicate with `AND t.active` etc. (Bug: guarantor rollup summed archived SOs that `self.search()` excludes.)
   - one2many/many2many traversal (`rec.delivery_ids`) excludes archived rows by default — replicate the active filter on the relation.
   - `.filtered(lambda r: ...)` → replicate the exact predicate in the `WHERE`.
7. **Cascade completeness** — if the migration changes a stored field `F`, list EVERY stored field that aggregates/derives from `F` and backfill them in the SAME migration, or document why not:
   - parent rollups (`partner_credit.cost`/`outstanding_sales` = Σ child) — a changed `sales.cost` leaves `partner_credit.cost` stale. (Bug.)
   - sibling rollup fields written together by the same compute (if you re-sum one of N fields a method writes atomically, re-sum the affected ones too).

Write the field→formula→ORM-method mapping into the PR body so the reviewer can diff it.

## Migration-chain interaction (MANDATORY — additive deltas double-count)
A deploy runs EVERY migration version between prod's current version and the release, in order, in one upgrade. Before adding OR editing a migration:

1. `grep -rl "<table>\|<column>" salefarmgate/<module>/migrations/*/` — find every migration version that writes the SAME field, including ones from OTHER PRs already merged to main.
2. Classify each as **ABSOLUTE** (recompute from scratch) or **ADDITIVE/DELTA** (`SET x = x + delta`). A delta migration assumes a specific **baseline** produced by the earlier migration.
3. **Verify the chain composes**: an earlier ABSOLUTE migration must leave exactly the baseline the later DELTA expects. e.g. `16.0.1.8.1` leaves cost at the **default** buy rate on purpose so `16.0.1.9.0` can add the FX `(actual − default)` delta exactly once. "Fixing" `16.0.1.8.1` to use the PO-actual rate would make `16.0.1.9.0` double-count → corruption.
4. **Never "improve" an earlier migration's formula in isolation.** Re-evaluate it together with every later migration that deltas the same field. If unsure whether a value looks wrong, check the FULL chain output, not the intermediate.

## Operator visibility (MANDATORY)
The operator must be able to read four things from the log before approving deploy:
1. **Count**: how many records changed (per layer) — `_logger.info`.
2. **Impact**: before → after + delta + number of rows that changed value (e.g. `SUM(outstanding_so)` before/after).
   - For rollups/aggregates, log and/or dry-run expected vs actual totals at the parent grain (e.g. touched guarantors only). Do not approve based on child row counts alone.
   - **before and after MUST be the same row scope** — both whole-table OR both touched-subset. A subset `before` vs whole-table `after` prints a meaningless delta that reads as catastrophic corruption and triggers false rollbacks (a real log once showed a huge positive delta when the true whole-table change was small and negative).
3. **Rollback**: snapshot every overwritten column to a backup table BEFORE recomputing:
   ```python
   cr.execute("CREATE TABLE IF NOT EXISTS _backfill_<ver>_<table> AS SELECT id, <cols> FROM <table>")
   ```
   Print the rollback SQL (`UPDATE <table> t SET col=b.col FROM _backfill_... b WHERE t.id=b.id`) + the `DROP TABLE` command to clean up the backup after verifying.
4. **Skips are warnings**: a guard that leaves the data unfixed (unexpected state, nothing to split, missing
   table) logs at `_logger.warning`, never `info`, so a changed prod state shows in the deploy log instead of
   passing silently. The PR names who runs the upgrade, who checks the log line, and who tells finance.
- Keep docstrings minimal — logged numbers are more useful than a long docstring.

## Dry-run script required for data-changing migrations
For any migration that updates existing rows, create and run a one-off dry-run shell script on a throwaway/prod-like DB before PR approval:

```python
module.migrate(cr, "<version>")
# Query changed rows, totals, touched parent mismatches, anomaly gates.
cr.rollback()
```

The dry-run report must include:
- snapshot row count and distinct parent count for every parent rollup.
- changed row count by table/field.
- before/after/delta totals for affected money/qty fields.
- touched parent `mismatch_count` after recompute.
- explicit `rolled back` confirmation.

If the migration touches financial totals, also include one hand-checked sample record proving the formula uses the intended source of truth.

## Faithful full-upgrade verification on a restored prod dump (REQUIRED for cashflow/outstanding fields)
A SQL-only dry-run (Step 2b) does not catch chain-interaction (Step 1e) or missing dependency columns. For migrations touching money/outstanding, run the **real ORM upgrade** on a restored prod dump:

1. Restore the latest prod dump into an **isolated, disposable DB** inside the worktree's DB container — never the dev/prod DB. Short form:
   ```bash
   # dump already at /tmp/p.dump (download via scripts/object-store.sh or aws s3 cp)
   WTDB=$(docker ps --format '{{.Names}}' | grep "$(basename $(git rev-parse --show-toplevel) | tr _ -)-db" | head -1)
   docker exec $WTDB psql -U odoo16 -d postgres -c "DROP DATABASE IF EXISTS salefarmgate_verify;"
   docker exec $WTDB createdb -U odoo16 -O odoo16 salefarmgate_verify
   cat /tmp/p.dump | docker exec -i $WTDB pg_restore -U odoo16 -d salefarmgate_verify --no-owner --no-privileges
   ```
2. Upgrade the **exact module drift set a real deploy touches**, NOT a single `-u <module>`: for each `farmdigital_*` module compare code manifest version vs the dump's `ir_module_module.latest_version`; `-u` every module where they differ. A single-module `-u` misses columns other modules add and is NOT faithful. Never `-u all`.
   ```bash
   # Find drifted modules:
   docker exec $WTDB psql -U odoo16 -d salefarmgate_verify -t -c \
     "SELECT name || '=' || latest_version FROM ir_module_module WHERE name LIKE 'farmdigital%';"
   # Compare against grep '"version"' salefarmgate/<mod>/__manifest__.py for each
   ```
3. Run the upgrade using the **worktree's existing Odoo container** (has the branch code already) — do NOT use `docker run` with a separate image. The `docker run` pattern loads the IMAGE's baked-in code, not the worktree's code, and will fail with stale field references.
   ```bash
   WT_ODOO=$(docker ps --format '{{.Names}}' | grep "$(basename $(git rev-parse --show-toplevel) | tr _ -)-odoo" | head -1)
   # Build the -u list from the drifted modules found above (comma-separated):
   docker exec $WT_ODOO odoo -d salefarmgate_verify \
     -u farmdigital_buy,farmdigital_extension_stock_sales \
     --stop-after-init --no-http
   ```
   If you must use `docker run` (worktree stack not running), mount code at `/odoo/local-src` — NOT `/mnt/extra-addons`:
   ```bash
   # Correct mount (replaces image's baked-in code):
   docker run --rm --network "<wtproject>_net-internal" \
     -v "$(git rev-parse --show-toplevel)/salefarmgate:/odoo/local-src" \
     salefarmgate:latest \
     odoo -d salefarmgate_verify --db_host db --db_user odoo16 --db_password odoo16 \
       -u <drifted_modules> --stop-after-init --no-http
   ```
4. Accept only if: `Modules loaded` with **0 ERROR / 0 CRITICAL / 0 Traceback**, AND per-parent reconciliation (`stored rollup` vs `Σ active children`) shows **0 mismatches**, AND whole-table before/after deltas are sane (no inflation, no impossible signs), AND row counts unchanged.
5. This runs the full chain (`x.y.z → … → release`), so it is the only check that proves Step 1e composition is correct on real data.

## Finish
- Bump `version` in `__manifest__.py`.
- Update the **Database Migration** section of the PR description (data migration needed + script path + runs automatically on deploy `odoo -u <module>`).
- Remind: the migration block runs under `--stop-after-init` → it is downtime, deploy during low-traffic hours.
- Print the plan (version, file path, snapshot columns, recompute layers) for the user to review before writing the file.
