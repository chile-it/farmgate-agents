---
name: fix-ci
description: Use when you would run the fix-ci command — Diagnose and fix failing CI on a farmgate PR
---

Fix CI on PR $ARGUMENTS.

When assessing financial changes, apply `references/farmgate.md` → Money/compute axioms;
carry unresolved verification evidence forward rather than inferring correctness from CI.

## Golden rule — one amend, not a new commit

**Never add a new commit for a CI fix.** Always amend the last commit (or the
relevant commit via interactive rebase). Every extra "fix ci" commit is noise that
must be squashed before merge. The only exception is if the CI failure is in a
separate logical commit that you intentionally keep separate.

## Step 0 — Get branch + worktree + log

```bash
REPO="Techcoop-vn/tc-api"
PRNUM=$(echo "$ARGUMENTS" | grep -oE '[0-9]+$')
BRANCH=$(gh pr view $PRNUM --repo $REPO --json headRefName -q .headRefName)
BASE=$(gh pr view $PRNUM --repo $REPO --json baseRefName -q .baseRefName)
gh pr checks $PRNUM --repo $REPO
git worktree list | grep "$BRANCH"
```

If no worktree exists for the branch, create one:

```bash
# Use the standard make target (sets up env symlinks etc.)
make add-worktree BRANCH=$BRANCH
# OR a fast temp worktree (read+push only, no make setup) — derive the repo root,
# never hardcode a home path. Run this from any existing tc-api checkout:
ROOT=$(git rev-parse --show-toplevel)
git -C "$ROOT" worktree add \
  "$ROOT/.worktrees/$(echo $BRANCH | tr '/' '-')" \
  origin/$BRANCH
```

If `ci/farmgate-odoo` is failing, fetch the log immediately — don't guess:

```bash
RUN_URL=$(gh pr checks $PRNUM --repo $REPO | grep "farmgate-odoo" | grep -oE 'https://[^ ]+')
curl -s --netrc "$RUN_URL/consoleText" | grep -E "FAIL|ERROR|Traceback|AssertionError|KeyError" | head -40
```

cd into the worktree. All commands below run from there.

## Step 1 — Triage

| Symptom | Cause | Go to |
|---|---|---|
| `ci/farmgate` + `ci/farmgate-odoo` fail, static passes | Contamination / stale base | §A |
| `git rebase` → CONFLICT on tc-services/cerify files | Bad squash from old base | §B |
| `ci/farmgate-static` fails | Syntax / ruff error | §C |
| `ci/farmgate-odoo` FAIL: expected numeric, got `0` or `"—"` | Odoo cross-module field guard | §D1 |
| `ci/farmgate-odoo` ERROR: `KeyError: 'field_name'` anywhere | Same root cause — bare `_fields` access | §D1 |
| `ci/farmgate-odoo` fails with other assertion/logic error | Test logic failure | §D2 |
| `ci/tc-services` build fail `not enough arguments` / test `N != M` count, in a file NOT in your diff | Contract change rippled to an unlisted caller / fixture / hardcoded count | §E |
| Odoo upgrade or `ci/tc-services` migrate fails only AFTER main merged something | Migration version collision (folder/number/HEAD no longer `>` main) | §F |
| Preprod/prod upgrade aborts `Field "X" does not exist in model` — but CI + fresh install are GREEN | Removed a view-referenced field without a park migration (stale child-view arch in the DB) | §G |

## §A — Contamination (stale base)

Stacked PRs always show non-farmgate files in `diff --name-only origin/main HEAD` —
compare vs the **base branch**, not main:

```bash
git fetch origin main $BASE
git diff --name-only origin/$BASE HEAD | grep -v "farmgate\|salefarmgate\|farmdigital\|scripts/ci"
# Any output = contaminated. Fix:
git rebase origin/$BASE
git push --force-with-lease
```

## §B — Bad squash (rebase hits modify/delete conflict)

```bash
git rebase --abort
git reflog | grep "commit\|cherry-pick" | head -15
git show <sha> --stat | grep -v farmgate  # should be empty
git reset --hard origin/$BASE
git cherry-pick <clean-sha>
git push --force-with-lease
```

## §C — Static failure

```bash
cd services/farmgate
ruff format --check salefarmgate/ 2>&1   # formatting violations
ruff check salefarmgate/ 2>&1            # lint errors
python3 -c "import ast; ast.parse(open('<file>').read()); print('ok')"
```

Common: nested f-string with `\"` → invalid Python 3.10. Extract to a variable:
```python
val = x if cond != "y" else z
f"{foo(val)}"
```

Fix → amend → push.

## §D1 — Odoo cross-module field guard (most common farmgate-odoo failure)

**Root cause:** `farmdigital_crm` tests run in a subprocess that does NOT load
`farmdigital_sales` (intentional — avoids dep-depth conflicts with `farmdigital_buy`).
Fields added by `farmdigital_sales` (e.g. `total_outstanding` on `partner_credit`) are
absent from `Model._fields` in that subprocess, even though the DB column exists.

**Before touching any code, grep ALL affected locations — both test files and production:**

```bash
grep -rn '"total_outstanding" in.*_fields\|_fields.*total_outstanding\|invalidate_recordset.*total' \
  services/farmgate/salefarmgate/
# Also check for bare _fields access that would KeyError:
grep -rn 'pc\._fields\["total_outstanding"\]\|pc\._fields\[.total_outstanding.\]' \
  services/farmgate/salefarmgate/
```

Fix ALL occurrences in one pass — missing one means another CI run fails.

**Three rules:**

1. **Outer guard — DB check, not Python registry:**
   Replace `if "field" in model._fields:` with `if column_exists(cr, table, col):`.
   `column_exists` checks the actual schema; `_fields` only knows about fields whose
   module is loaded in the current subprocess.

2. **Invalidate — no field names:**
   Replace `model.invalidate_recordset(["field"])` with `self.env.invalidate_all()`.
   `invalidate_recordset(fnames)` looks up each name in `_fields` → `KeyError` when
   the field descriptor is absent.

3. **Cache seeding — still needs `_fields` guard:**
   `env.cache.set` / `env.remove_to_compute` require the field *descriptor object*
   (not a string), so they must be inside `if "field" in model._fields:`. Use the
   outer `column_exists` to gate SQL, and an inner `_fields` check to gate ORM ops.

```python
# BAD
if "total_outstanding" in pc._fields:          # always False in farmdigital_crm tests
    self.env.flush_all()
    self.env.cr.execute("UPDATE tbl SET total_outstanding = %s WHERE id = %s", (v, id))
    pc.invalidate_recordset(["total_outstanding"])  # KeyError!
    field = pc._fields["total_outstanding"]         # KeyError!
    self.env.cache.set(pc, field, v)
    self.env.remove_to_compute(field, pc)

# GOOD
from odoo.tools.sql import column_exists  # add import to test files; already in crm.py

if column_exists(self.env.cr, "farmdigital_partner_coop_partner_credit", "total_outstanding"):
    self.env.flush_all()
    self.env.cr.execute("UPDATE tbl SET total_outstanding = %s WHERE id = %s", (v, id))
    self.env.invalidate_all()
    # Cache seeding: only when farmdigital_sales is loaded (dev/prod).
    # In CI subprocess, production code reads via SQL so no cache seeding needed.
    if "total_outstanding" in pc._fields:
        field = pc._fields["total_outstanding"]
        self.env.cache.set(pc, field, v)
        self.env.remove_to_compute(field, pc)
```

Apply to ALL of: test helper `_set_gp()` (or equivalent) **and** production methods
that read the field. Then amend → push.

## §D2 — General test logic failure

Read the failing test and the log output, then check:
1. Does the method/field the test asserts exist and emit the expected output?
2. Is the test file registered in `tests/__init__.py`?
3. Is the assertion value correct given the test setup?

Fix, amend, push.

## §E — Contract change rippled to an unlisted file (build fail / count mismatch)

**Root cause:** the PR changed a *shared contract* — a function signature, an
exported constant/list (e.g. `CriteriaOrder`), a shared test fixture/helper, or a
stored row count — and broke callers/asserters that live in files the PR does NOT
touch. CI compiles/tests the WHOLE service, so it fails on files your diff never
showed. This bit `farmgateInputFrom` (7 test calls missing the new arg → build
fail) and the criterion-count snapshot test (`4 != 3`).

**The failing file is the symptom; the changed contract is the cause.** Grep the
whole service for every consumer of what you changed, not just the PR's files:

```bash
SVC=services/tc-services   # or services/farmgate/salefarmgate
# a signature change → every caller (incl. _test.go the PR didn't list)
grep -rn "farmgateInputFrom(" "$SVC"
# a new entry in an ordered list/const → fixtures + len()/count assertions
grep -rn "CriteriaOrder\|len(.*criteria\|line_ids), *[0-9]\|!= *[0-9].*crit\|expected_lines" "$SVC"
# a new criterion/field → every policy JSON fixture that must now carry its bands
grep -rn "\"order_value\"\|farmgatePolicyDefinition\|seedPolicyJSON" "$SVC"
```

Fix EVERY hit in one pass — a count assertion should derive from the source of
truth (`len(CriteriaOrder)`, or `3 + gates`), never a hardcoded literal that
re-breaks on the next criterion. Then amend → push. A review that declared the PR
clean without this grep missed the same class of bug CI just caught.

## §F — Migration version collision (breaks main on deploy/upgrade)

**Root cause:** a migration's version was `> main` when the branch was cut, but
main advanced (another migration merged) while the PR was open, so it is no longer
strictly greater. On merge+deploy the upgrade runs against a DB already at that
version and **silently skips** (Odoo: DB == code) or the numbered-migration `HEAD`
conflicts (tc-services). This is the recurring "PR breaks main at the migration
file" failure — it is a **freshness** bug, re-checked against CURRENT `origin/main`,
not the branch base.

```bash
git fetch origin main
# tc-services (golang-migrate): folder number + HEAD must both exceed main's HEAD
git show origin/main:services/tc-services/migrations/HEAD
ls services/tc-services/migrations/ | grep -oE '^[0-9]{6}' | sort -u | tail -1
# farmgate (Odoo): folder name AND manifest version must both exceed main's
git show origin/main:<module>/__manifest__.py | grep '"version"'
```

If main is at/above your version: **renumber both the folder and the manifest/HEAD
to the next free slot above main**, then `make migrate-check` (tc-services) or
re-verify the Odoo pair. Removing a migration? Revert its manifest/HEAD bump too —
folder and version are one unit. Amend → push.

## §G — Upgrade-only break: green CI, red prod deploy (a FAMILY, not one bug)

**This whole family shares one root cause: CI runs on an old dump / fresh install,
prod deploy runs an UPGRADE from live state CI never has.** So the failure appears
only on preprod/prod, never in `ci/farmgate-odoo`. Members include: a required /
NOT-NULL / stored column with no backfill (existing rows have no value); a removed
Selection option / changed xmlid / `noupdate` record other rows still reference; a
migration that only ran clean on CI's empty dump; a version no longer `>` main
(§F). **Reproduce every one the same way: restore CI's/a prod-like dump, recreate
the pre-change state, `-u <module>` — green `make test` on an empty clone proves
nothing.** The most common member below.

**Removed a view-referenced field.** The PR deleted a field (or its
`<field name="X">` from a view, or a whole view) in source only. On a real upgrade
Odoo reloads the PARENT view first
and validates it together with its **active child views, whose OLD arch is still in
the DB** and still names the removed field — so the upgrade aborts
(`Field "X" does not exist in model "Y"`) before the child gets its new arch.
**This never shows in CI or fresh install:** CI's dump predates the field and a
fresh install has no stale child. Only an upgrade from a DB that HAD the field
(preprod/prod) breaks. See `references/odoo.md` → Park migration.

**Fix = a park migration** (raw SQL, keyed on the child view's xmlid), bumping the
module version to a fresh slot above main (§F):
- **pre-migration:** deactivate the stale child view (record its id in a temp table)
  so the parent validates without it.
- the **data file** rewrites the child's arch without the field.
- **post-migration:** reactivate ONLY the view that was parked (never one an admin
  disabled).

Reproduce locally on a restored dump: set the child view's arch to
include the field and the manifest to the pre-removal version, then
`-u <module>` — `origin/main` exits 255 with the field error, the fixed branch
exits 0. Amend/add the migration → push.

## Step 2 — Push + cascade stacked PRs + post comment

### Push

Worktrees created with `git worktree add ... origin/branch` don't have a tracking
upstream, so `--force-with-lease` silently says "up-to-date" and doesn't push. Use:

```bash
# Safe push — fails if remote has moved since you fetched
EXPECTED=$(git rev-parse origin/$BRANCH 2>/dev/null || git rev-parse FETCH_HEAD)
git push origin HEAD:$BRANCH --force-with-lease=$BRANCH:$EXPECTED
```

Or simply if you're confident nothing else pushed:

```bash
git push --force-with-lease origin HEAD:$BRANCH
```

### Cascade stacked PRs

If this PR is a **base** for other stacked PRs, those must be rebased to pick up the fix:

```bash
# For each stacked PR on top of this one:
CHILD_BRANCH=<child-branch>
git fetch origin $CHILD_BRANCH
git -C <child-worktree> rebase origin/$BRANCH
git -C <child-worktree> push --force-with-lease origin HEAD:$CHILD_BRANCH
```

### Post comment

```bash
SHA=$(git rev-parse HEAD)
gh api repos/Techcoop-vn/tc-api/issues/$PRNUM/comments -X POST \
  -f body="CI fix: <what was wrong and what changed>. Commit $SHA."
```
