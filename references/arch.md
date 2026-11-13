# Odoo architecture patterns — DO / DON'T

Reviewer and planner reference. Each pattern has reached prod in FarmGate at least once.


### write() / create() / unlink()

**DO:**
```python
def write(self, vals):
    res = super().write(vals)
    if "specific_field" in vals:          # gate on the field set
        self._do_side_effect()
    return res
```

**DON'T:**
```python
def write(self, vals):
    res = super().write(vals)
    self._do_side_effect()                # ungated → fires on EVERY write
    return res
```

---

### _compute_* stored fields

**DO:** pure compute, no side-effects
```python
@api.depends("purchase_line.tax", "bill_id")
def _compute_tax(self):
    for rec in self:
        rec.tax = rec.bill_id.tax or rec.purchase_line.tax or "0"
```

**DON'T:** side-effect inside compute
```python
@api.depends("payment_summary_ids.remaining_amount")
def _compute_has_unallocated(self):
    for rec in self:
        rec.has_unallocated = ...
        rec.message_post(...)             # side-effect → fires on flush/migration
```

---

### Migration

**DO:** raw SQL for every SET operation
```python
execute_values(cr,
    'UPDATE "table" AS t SET col = v.val FROM (VALUES %s) AS v(id, val) WHERE t.id = v.id',
    list(updates.items()))
rec.invalidate_recordset(["col"])
```

**DON'T:** ORM write/flush in a migration
```python
affected._compute_tax()
affected.flush_recordset(["tax"])         # calls write() → triggers guards
```

---

### Message / Notification

**DO:** gate on a context flag + try/except
```python
if not self.env.context.get("skip_notify"):
    try:
        self.message_post(...)
    except Exception:
        _logger.warning(...)
```

**DON'T:** ungated inside write/compute
```python
def write(self, vals):
    ...
    self.message_post(...)                # spams on every write
```

---

### Float comparison (money / quantity)

**DO:**
```python
from odoo.tools import float_compare, float_is_zero
if float_is_zero(amount, precision_digits=2): ...
if float_compare(a, b, precision_digits=2) == 0: ...
```

**DON'T:**
```python
if amount == 0: ...
if a == b: ...                            # precision bug with floats
```

---

### N+1 queries inside compute

**DO:** use mapped/filtered (1 query)
```python
totals = {
    rec.id: sum(line.amount for line in rec.line_ids)
    for rec in self
}
```

**DON'T:** ORM call inside the loop (N queries)
```python
for rec in self:
    rec.total = rec.line_ids.search([("id", "in", rec.line_ids.ids)]).mapped("amount")
```

---

### ensure_one() usage

**DO:** only call from a method known to run in a single-record context
```python
# caller is clearly a single record
so.action_confirm()   # action button → ensure_one() is safe
```

**DON'T:** call a method with ensure_one() from a batch context
```python
for rec in self:
    rec.some_method()     # OK
self.some_method()        # CRASH if some_method() has ensure_one() and self is multi-record
```

---

### Selection field

**DO:** when changing a key → migration in the same PR
```python
# migration: UPDATE table SET status = 'confirmed' WHERE status = 'done'
```

**DON'T:** change the key value without a migration
```python
# before: ("done", "Done")  →  after: ("confirmed", "Done")
# → old records with status="done" → display False
```

---

### @api.depends — when adding a new dependency

**DO:** include a migration to recompute stale records
```python
@api.depends("receipt_ids.amount", "receipt_ids.active")  # added .active
def _compute_receipt_deposit(self): ...
# → migration recomputes records with archived receipt_ids
```

**DON'T:** add a dependency without a migration
```python
# → existing records stay stale, wrong until they are written again
```

---

## Architecture review checklist

When reviewing a diff, check each pattern above for violations:

| Check | Signal in the code |
|---|---|
| Ungated write() side-effect | `def write` with a call that doesn't check `in vals` |
| Side-effect in compute | `message_post`/`write`/`notify` inside an `@api.depends` method |
| ORM in migration | `flush_recordset`, `.write(`, `.create(` inside a migration file |
| Float == comparison | `== 0`, `!= 0`, `== other_float` on a money/qty field |
| N+1 | ORM `.search`/`.browse`/`.mapped` inside a `for rec in self` loop |
| ensure_one() caller risk | a method with `ensure_one()` called from a recordset (not a single rec) |
| Selection key change | selection value string changed without a migration |
| New @api.depends without migration | PR adds a new dependency to a stored field |
| New model without ACL | new model has no `ir.model.access.csv` entry |
