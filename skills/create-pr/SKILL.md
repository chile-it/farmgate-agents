---
name: create-pr
description: Use when you would run the create-pr command — Create a PR per the repo's standard convention (English, concise lead-reviewable body)
---

Create a Pull Request for the current branch. Extra context: $ARGUMENTS

## Step 0 — Preconditions

- On `main` → stop and create a feature branch before proceeding.
- Check the base. `git merge-base origin/main HEAD` == `git rev-parse origin/main`
  means the branch sits directly on main (the common case). If they differ, main may have advanced or the branch may be **stacked** on
  another unmerged branch. Inspect ancestry and confirm the intended base before
  classifying it; intentional stacking is valid. Confirm the scope is clean:
  ```bash
  # Compare against the intended parent to expose unrelated changes.
  PARENT=<the stacked-on branch, or origin/main if direct>
  git diff --name-only "$PARENT"...HEAD | grep -v 'farmgate\|salefarmgate\|farmdigital\|scripts/ci'
  ```
  Empty output = clean (only this PR's farmgate files). Any output = contaminated
  base → stop and flag. If stacked, note the parent PR in the body so the reviewer
  knows the merge order.
- Collect scope: `git log <merge-base>..HEAD --oneline` + `git diff <merge-base>..HEAD --stat`.
- Branch not pushed or open PR already exists (`gh pr list --head <branch>`) → handle accordingly (push only after user agrees; edit existing PR instead of creating a new one).

## Step 1 — Pre-PR checks (per CLAUDE.md)

For financial changes, apply `references/farmgate.md` → Money/compute axioms and include
the oracle and scope evidence in the PR, using the `ship` Steps 3c/3d output format.

Run/remind: `/simplify` → `make fmt` → `make lint` → unit tests pass.

Self-check before writing the body — mark N/A where not applicable:

- [ ] New `write()` gate uses `if "field" in vals`?
- [ ] Every `self.<method>()` resolves on THIS model? (wrong model = AttributeError)
- [ ] `@api.onchange` / write-guard correct on second fire, not just first?
- [ ] Guard using a data value as intent proxy → replace with an explicit flag + transition test?
- [ ] Stored field / new `@api.depends` → migration to recompute stale records?
- [ ] Migration: raw SQL only, with affected-row counts and downstream backfill coverage?
- [ ] Migration version: folder name == new manifest version AND > `origin/main` version (`git show origin/main:<module>/__manifest__.py | grep version`)? Re-check vs CURRENT `origin/main` right before pushing — if main advanced while the PR was open and its version now `>=` yours, **renumber the folder + manifest** or deploy silently skips your migration (breaks main). tc-services: same rule on `migrations/HEAD` + the numeric folder. (§break-main-classes below)
- [ ] **UPGRADE-PATH SAFETY (the #1 "my PR broke main" source).** CI runs on an OLD dump / fresh install; **prod deploy runs an UPGRADE from live state CI never has**, so a PR can be green and still abort the prod upgrade. Green CI ≠ upgrade-safe. If the diff does ANY of the following (non-exhaustive — the trigger is "behaves differently on upgrade-from-prod than on fresh/CI"), you MUST prove it by `-u <module>` on a RESTORED prod-like dump after recreating the pre-change state — not `make test` on an empty clone:
  - **Removes/renames a field, view, model, or a `<field name="X">` a view references** → stale child-view arch in the prod DB aborts the upgrade (`Field "X" does not exist`); needs a **park migration** (pre: deactivate stale child view by xmlid; data: rewrite arch; post: reactivate only the parked view). See `references/odoo.md` → Park migration.
  - **Adds a required / NOT-NULL / stored-compute column** → existing rows have no value; needs a raw-SQL backfill migration.
  - **Removes a Selection option / changes an xmlid / `noupdate` data record** that existing prod rows or other modules still reference.
  - **A migration that only ran clean on CI's empty dump** but touches ORM/computes on a full prod dataset (ripple side effects).
  - **Migration version no longer `>` current `origin/main`** (see the version bullet above) → deploy silently skips it.
- [ ] **Changed a shared contract** (function signature, exported const/ordered list like `CriteriaOrder`, a shared test fixture/policy JSON, or a stored row count)? Grep the WHOLE service for consumers, not just files in your diff — callers, fixtures, and `len()/!= N` count asserts in files the PR never touches will break CI (this session: `farmgateInputFrom` +arg → 7 unlisted test calls; a 4th criterion → snapshot `4 != 3`). Derive counts from the source of truth, never a hardcoded literal.
- [ ] Float money/qty: `float_compare()` / `float_is_zero()`?
- [ ] New write/create/unlink in approval/payment flow: ACL row checked, ≥1 `with_user(plain user)` test?
- [ ] New model/helper answering >1 distinct question → split first, don't ship a temp seam?

Do not create the PR if lint/tests are red or a blocking issue is unresolved.

## Step 2 — Write the body

**Language: English. Optimize for the reviewer's time — Why > What. Never restate the diff.**

```
## What
<1 sentence: the scope of this change>

## Why
<1 sentence: the problem or motivation — what breaks / what was missing>

## Risk
<1 sentence: blast radius + rollback path. If migration: note the folder + `make update-module MOD=___`. If none: "Low.">

## Test
- <1 concrete command or observable step that proves it works>
```

Drop any section that is N/A. No empty headers. No sections beyond these four.

## Step 2.5 — UI/UX PRs: Before / After screenshots

A PR is **UI/UX** if the diff touches presentation files:
- Odoo views/assets: `services/*/salefarmgate/**/views/*.xml`, `.../static/src/**` (`.xml`, `.css`, `.scss`, `.js`)
- Frontend: `services/bizapp_next/**/*.{tsx,jsx,css,scss}`

When it is, add a fifth section to the body:

```
## UI/UX
| Before | After |
|---|---|
| <before img> | <after img> |
```

Capturing the images:

- **Auto-capture Before | After (default for both Odoo farmgate and `bizapp_next`).** Playwright
  + Chromium are installed in this env. Boot the changed app locally, render the changed
  screen/route on `origin/main` (before) and on the branch (after), auto-annotate the changed
  elements ①②③ (inject a red-box overlay on each element's `getBoundingClientRect()` before the
  shot, remove after — never edit the PNG), and capture desktop + mobile. Save **outside the repo**
  (`${TMPDIR:-/tmp}/pr-shots/<branch>/{before,after}/…`) so nothing is committed by accident.
  - Odoo (farmgate): `make -C services/farmgate run`, port from `make ls`, poll
    `http://localhost:<port>/web/login` to HTTP 200, login `admin/admin` on the auto-loaded dump.
    First boot in a fresh worktree may need a one-time `make -C services/farmgate setup` (build image
    — heavy; ask the user first). The full recipe lives in `/ship` Step 2.4 — reuse it.
  - Frontend (`bizapp_next`): render the changed route on a runnable dev server.
- **Upload is manual (GitHub needs the web UI).** Emit the `## UI/UX` **Before | After** table
  (rows = the ①②③ states, captions from the capture list) with placeholders, and tell the user
  exactly which captured file goes in which cell to drag-drop onto the PR. `gh` cannot upload images.
- Boot fails / login wall / port never 200 → **stop and ask**; never invent, mock, or ASCII-fake a
  screenshot, and never fall back to a fabricated image.

State in your confirmation message which path was taken (auto-captured Before|After vs. placeholders
only), so the user knows whether images still need attaching.

## Step 3 — Confirm, then create

- Print the title + full body. **Ask for confirmation.** Do not run `gh pr create` until the user agrees.
- Title — senior / big-tech standard. Format:
  `type(scope): <imperative, behaviour-focused summary> (FARMGATE-NNN)`
  - **Conventional-commit prefix** (`feat`/`fix`/`refactor`/`test`/`chore`) + a real scope.
  - **Imperative mood**, describe the OUTCOME a user/reviewer sees — not the implementation.
    "suppress false 'Unused on SO' warning", not "has_unused_allocation false positive".
  - **No internal code identifiers** (field/method/var names) in the title unless they ARE
    the public contract. A reader scanning `git log` must not need to know a symbol name.
  - **≤ ~72 chars** for the summary part (before the ticket ref). Trim, don't pad.
  - **Ticket ref suffix** `(FARMGATE-NNN)` — the sequence id of the Step-4 Plane ticket.
    Since the ticket is created right after the PR, append it with
    `gh pr edit <N> --title "… (FARMGATE-NNN)"` once Step 4 returns the sequence id.
    Every PR title MUST carry its ticket ref — a title without one is incomplete.
  - Meaningful standalone in the git log (squash-merge uses it as the commit subject).
- `gh pr create --base main --title "<title>" --body-file <tmp>`
- No `🤖 Generated with Claude Code`, no `Co-Authored-By: Claude`, no emoji in title.
- Print the PR URL when done.

## Step 4 — Create or enrich the matching ticket

Apply `references/workflow.md` → Matching ticket. Return both the PR and ticket URLs.

## Step 4b — Explain to the reporting BA

Apply `references/workflow.md` → BA explanation when this fixes a BA-reported bug.
