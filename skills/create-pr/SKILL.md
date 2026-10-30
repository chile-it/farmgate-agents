---
name: create-pr
description: Use when you would run the create-pr command — Create a PR per the repo's standard convention (English, concise lead-reviewable body)
---

Create a Pull Request for the current branch. Extra context: $ARGUMENTS

## Step 0 — Preconditions

- Not on `main` → stop.
- Check the base. `git merge-base origin/main HEAD` == `git rev-parse origin/main`
  means the branch sits directly on main (the common case). If they differ the
  branch is **stacked** on another unmerged branch — that is legitimate when
  intentional, so do NOT auto-reject it. Instead confirm it is clean:
  ```bash
  # Does the branch carry files it shouldn't? (the real failure — PR #493 pulled
  # in cashflow pages from a wrong base). Compare vs the INTENDED parent branch.
  PARENT=<the stacked-on branch, or origin/main if direct>
  git diff --name-only "$PARENT"...HEAD | grep -v 'farmgate\|salefarmgate\|farmdigital\|scripts/ci'
  ```
  Empty output = clean (only this PR's farmgate files). Any output = contaminated
  base → stop and flag. If stacked, note the parent PR in the body so the reviewer
  knows the merge order.
- Collect scope: `git log <merge-base>..HEAD --oneline` + `git diff <merge-base>..HEAD --stat`.
- Branch not pushed or open PR already exists (`gh pr list --head <branch>`) → handle accordingly (push only after user agrees; edit existing PR instead of creating a new one).

## Step 1 — Pre-PR checks (per CLAUDE.md)

Run/remind: `/simplify` → `make fmt` → `make lint` → unit tests pass.

Self-check before writing the body — mark N/A where not applicable:

- [ ] New `write()` gate uses `if "field" in vals`?
- [ ] Every `self.<method>()` resolves on THIS model? (wrong model = AttributeError — PR #515)
- [ ] `@api.onchange` / write-guard correct on second fire, not just first? (PR #525)
- [ ] Guard using a data value as intent proxy → replace with an explicit flag + transition test?
- [ ] Stored field / new `@api.depends` → migration to recompute stale records?
- [ ] Migration: raw SQL only, no ORM write/flush, `invalidate_recordset()` after UPDATE?
- [ ] Migration version: folder name == new manifest version AND > `origin/main` version (`git show origin/main:<module>/__manifest__.py | grep version`)? Re-check vs CURRENT `origin/main` right before pushing — if main advanced while the PR was open and its version now `>=` yours, **renumber the folder + manifest** or deploy silently skips your migration (breaks main). tc-services: same rule on `migrations/HEAD` + the numeric folder. (§break-main-classes below)
- [ ] **UPGRADE-PATH SAFETY (the #1 "my PR broke main" source).** CI runs on an OLD dump / fresh install; **prod deploy runs an UPGRADE from live state CI never has**, so a PR can be green and still abort the prod upgrade. Green CI ≠ upgrade-safe. If the diff does ANY of the following (non-exhaustive — the trigger is "behaves differently on upgrade-from-prod than on fresh/CI"), you MUST prove it by `-u <module>` on a RESTORED prod-like dump after recreating the pre-change state — not `make test` on an empty clone:
  - **Removes/renames a field, view, model, or a `<field name="X">` a view references** → stale child-view arch in the prod DB aborts the upgrade (`Field "X" does not exist`); needs a **park migration** (pre: deactivate stale child view by xmlid; data: rewrite arch; post: reactivate only the parked view). This was #3100. See [[odoo-remove-view-field-needs-park-migration]].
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

## Step 4 — Create the matching Plane ticket (MANDATORY, right after the PR)

**A PR without a Plane ticket is incomplete work.** Every `gh pr create` MUST be
followed, in the same flow, by a tracking ticket in the FarmGate Plane project so
the board never drifts from the open/merged PRs. Do NOT ask — PR creation implies
the ticket. This holds **even when the PR was opened outside this command** (a raw
`gh pr create`, a `/ship` run, a scripted push): if you see a PR with no matching
ticket, you still owe it — create it now. Never end a turn having opened a PR but
no ticket.

Use [FARMGATE-26](https://projects.techcoop.dev/techcoop/browse/FARMGATE-26/) as
the format exemplar — a Context paragraph (why it matters / what triggered it),
bold section headers, bullet lists, and concrete numbers.

Fixed IDs (FarmGate project — verify with `list_states`/`list_labels` only if a
create fails):

- `project_id`: `4a9965ce-44dd-4b29-8978-35fb19ae48dc`
- `assignees`: `["6bcfe932-c1a9-4bbe-b4cb-9588a6b1f0b2"]` (chi.le — the PR author)
- `state`: **In Progress** `f72ffe4f-c430-4bcb-b47a-17e1e6c33c55` (open PR).
  Use **Done** `c0d5a642-8c01-4a16-8941-b47fc4f90522` only when ticketing an
  already-merged PR (per the /ship rule: Done only after a released tag).
- `labels`: add order-approval `0779529c-d8b1-4445-a2af-79c1a93f257c` when the PR
  touches the order-approval / order-risk flow; omit otherwise.

Call `mcp__plane__create_work_item` with the **FULL** field set — a bare name +
PR link is NOT enough ("đủ thông tin"):

- `name`: short human title matching the PR scope. For OA work prefix `OA-v2 · `
  (e.g. `OA-v2 · Criterion 3.4 supplier deposit % scoring`).
- `assignees`, `state`, `labels`, `project_id`: the fixed IDs above.
- `priority`: map from the PR's impact — `high` for behaviour/flow changes and
  data migrations, `medium` for feature/test work, `low` for pure UI/style. Never
  leave it `none`.
- `start_date`: today, ISO `YYYY-MM-DD`.
- `description_html`: structured like FARMGATE-26, derived from the PR body —
  `<p><strong>Context</strong> — …</p>` (why / what triggered it; a root-cause
  line for a fix), then `<p><strong>What</strong></p><ul><li>…</li></ul>` (the
  concrete changes), then `<p><strong>Verification</strong></p><p>…</p>` (tests /
  CI status / local proof), and a final `<p>PR: <full PR URL></p>`. Name real
  identifiers — field/method names, config keys, migration version — and real
  numbers, not a vague summary. Do not paste the raw diff.

Then attach the PR as a proper **work-item link** (the Links panel, not just the
description text) so it is clickable from the board:

```
mcp__plane__create_work_item_link(project_id, work_item_id,
    url="<full PR URL>", title="PR #<N> — <short scope>")
```

Print the created ticket's `sequence_id` + URL next to the PR URL. If the create
fails (e.g. a stale state/label id), re-fetch via `list_states`/`list_labels`
and retry once; never block the PR on the ticket. If a ticket already exists but
is thin (name + link only), enrich it in place with `update_work_item` to the
full field set above rather than creating a duplicate.

## Step 4b — Explain to the reporting BA on the ticket (ASK first, only for BA bugs)

When the PR fixes a bug a BA reported (not an internal/refactor PR), the BA
usually wants to know the cause in plain terms. After the ticket exists, **ask
the user once** whether to post a short Vietnamese explanation comment that
@-mentions the BA:

```
AskUserQuestion("Comment giải thích ngắn (tiếng Việt) tag BA trên ticket?",
  options: ["Có — tag BA + giải thích", "Không — chỉ ticket"])
```

Skip the question (no comment) for PRs with no BA reporter. If yes, resolve the
BA's Plane member id and post the comment. Default BA is **phuong.tran** =
`ba41bf9d-e922-46b3-826a-a069f2fbcba9`; for anyone else call
`get_project_members(project_id, display_name="<name>")` and read `.id`.

The @-mention MUST use Plane's mention component (a plain `@name` does not
notify):

```
mcp__plane__create_work_item_comment(project_id, work_item_id,
  comment_html="<p><mention-component entity_identifier=\"<BA member id>\" \
entity_name=\"user_mention\"></mention-component> <1–2 câu tiếng Việt: \
nguyên nhân + đã xử lý thế nào, ngắn gọn, giọng trao đổi với BA>. \
Em đã mở PR, cập nhật khi merge.</p>")
```

Keep it short and in plain business Vietnamese — the *cause* and the *fix*, not
code internals. This mirrors `/capture` Step 1b.
