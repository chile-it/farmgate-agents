# Odoo 16 Engineering Reference

Generic Odoo 16 patterns the FarmGate agents rely on. Not FarmGate-specific —
good practice for any Odoo 16 addon. Pairs with `farmgate.md` for project specifics.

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

A field still referenced by a view arch will abort the next upgrade. Park the arch
BEFORE removing the field from source:

```python
def migrate(cr, version):
    if not version:
        return
    cr.execute("""
        UPDATE ir_ui_view
        SET arch_db = regexp_replace(arch_db::text,
            '<field name="my_field"[^>]*/?>', '', 'g')::xml
        WHERE arch_db::text LIKE '%my_field%'
    """)
```

## Flush scope

```python
env.flush_all()               # drains ALL envs on the cursor — rarely what you want
env.flush_model('sale.order') # flush one model
env.flush_recordset(records)  # flush specific records
env.flush_recordset(records, ['field_a'])  # flush specific fields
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

- Seed all RBAC groups, ladder seats, and operational rows in `setUp`.
- Never rely on rows that happen to exist in the CI dump — dump rebuilds drop them.
- A helper like `seed_approval_ladder()` + a `_grant(user, group)` / `_seat(role)`
  pattern keeps each test self-contained.
- A test that only passes against the dump is not a test; it is a landmine.

## Running a single module test against a dump

When CI is flaky and you need a fast local check, a one-off `docker run` that bypasses
the entrypoint with a manual `odoo.conf` (addons_path listing the addon SUBDIRS) against
a restored pg dump isolates the module. "Pass" = no `N failures of N tests` line.
