---
name: ship
description: Use when taking a FarmGate (Odoo 16) change from code to a merged PR — the full ship loop. Triggers on "ship this", "open a PR for this", "take this to a PR", or any request to land FarmGate work end-to-end: worktree, agent code-review, migration upgrade-proof, local gate, split commits, PR with an English Why>What body, mandatory Plane ticket, CI-to-green, review replies, a human merge gate, and teardown.
---

# Ship a FarmGate change end-to-end

Take the current FarmGate work from code to a merged PR. If the user gave a task description when
invoking this skill, start the loop from it; otherwise ship what is already in the worktree.

This skill is **self-contained** — it does not delegate to project-local slash commands
(`/commit`, `/create-pr`, `/fix-ci`, …) that a plugin user may not have. Instead it inlines the
workflow and hands the **deep domain checks to this plugin's own agents**:

- **FarmGate Code Reviewer** — review every non-trivial diff before commit (migration/flush/ORM/manifest/ACL invariants).
- **FarmGate Migration Engineer** — scaffold/verify any migration or `__manifest__.py` bump.
- **FarmGate Test Engineer** — write/fix hermetic tests (self-seeded data, OA freeze patch, flush ordering).
- **FarmGate Feature Lead** — decompose a change that spans several FarmGate areas into thin slices before you code.

Shared project rules live in `${CLAUDE_PLUGIN_ROOT}/references/{farmgate,odoo,glossary}.md` — read them
instead of re-deriving dev commands, invariants, or VN↔EN terms.

## Loop shape

```
task → preflight → worktree → implement + agent review + local gate → commit
     → open PR → Plane ticket → CI watcher (bg job) → CI 100% green
     → triage EVERY comment → reply-scan X/X ──┐
     ↑                   new comment or CI fail │
     └───────────────────────────────────────── ┘
     → reply-scan clean → HUMAN MERGE GATE → squash-diff verify → teardown
```

## Conventions that hold for every step

**Status line — first line of every reply in the loop.** The user cannot hold the loop position
between turns; this line is the source of truth:
`Ship: step <X>/7 — <step name> · PR #<N> · <branch>`. Omit `PR #<N>` before step 4.

**Background-job discipline.** Anything expected to run >10s (tests, `gh pr checks --watch`,
`make farmgate-check`, builds) runs as a background job with an explicit `timeout ≤ 30s` per wait.
Short commands (≤10s) run foreground.
- A job killed by the 30s timeout is **not** a code failure — report it, offer to rerun longer.
- **Two timed-out waits on the same job = stop.** Do not issue a third. Read its output, check the
  system directly (`gh run view`, `docker ps`, `gh pr checks`), and report: how long it ran, what the
  logs say, what the direct check says, 2–3 options. Never loop on `wait`.

**Decision gates are questions, never silent defaults.** At every gate below — and any time a check is
neither a clean pass nor a clean fail — **stop and ask** one short question with 2–3 concrete options
(recommendation first). Mark the step blocked in the status line until answered.

## Step 0 — Preflight

- `docker info --format '{{.ServerVersion}}'` — dead → start the runtime (OrbStack: `orb start`), re-check.
- `gh auth status`.
- Current branch must NOT be `main` (repo rule). On `main` → go to Step 1 to branch first.

## Step 1 — Worktree

Only if not already on a feature worktree. **Never `git worktree add` directly** (repo rule):
```bash
make add-worktree BRANCH=<type>/<kebab-case-description>
```
This creates the worktree under `.worktrees/`, runs `make setup`, and wires env symlinks + hooks.
Continue the loop inside the new worktree.

> **UI/UX PRs capture a Before | After pair** (Step 2.6): **Before** from the live **preprod**
> deployment, **After** from the local stack on this branch. A diff is **UI/UX** if it touches Odoo
> `views/*.xml` or `static/src/**`, or `bizapp_next/**/*.{tsx,jsx,css,scss}`. A pure
> logic / migration / CI / docs PR has **no** screenshot step — skip 2.6.

## Step 2 — Implement, agent review, visual capture, local gate, commit

1. **Spans several FarmGate areas?** (e.g. a new OA criterion touching scoring + panel + migration +
   Slack card + tests) → first run the **FarmGate Feature Lead** agent to decompose it into thin,
   independently-shippable slices and ship the most-valuable + least-dependent slice first. One PR per slice.
2. Implement the change.
   - Stored-field / view-field / schema change → use the **FarmGate Migration Engineer** agent for the
     migration scaffold + manifest bump; do not hand-roll one. (Version rules: `${CLAUDE_PLUGIN_ROOT}/references/odoo.md`.)
   - New code → add tests via the **FarmGate Test Engineer** agent (hermetic, self-seeded).
3. **Review GATE — before any commit.** Run the **FarmGate Code Reviewer** agent on the diff
   (`git diff origin/main...HEAD`) and fix everything it flags as blocking. That agent + `references/`
   own the full break-main checklist (migration raw-SQL/version pairing, upgrade-path safety, shared-
   contract fan-out, flush scope, ACL + `with_user` tests, float compares) — this command does not
   restate it, so there is one source of truth. A plain-logic one-liner may skip the agent; anything
   touching migrations, approval/payment writes, shared contracts, or stored computes MUST go through it.
4. Pre-commit gate: `make fmt TARGET=farmgate` → `make lint TARGET=farmgate` (ruff, not golangci-lint).
5. **Tests — GATE (ask once per PR):** "Run unit tests now (`make test TARGET=farmgate`, background job,
   ~N min), or ship fast and let CI run them?" Reuse the answer for later fix commits. On "ship fast",
   note "tests skipped by user" for the PR body + merge gate.
6. **UI/UX PR → capture a Before | After pair, auto-annotated.** **Before = preprod** (already the
   current deployed state, so capture it any time — no local main boot needed). **After = the local
   stack on this branch.** Pick the changed screens + ≤3 elements per screen from the diff (the changed
   `views/*.xml` / `static/src/**` / `*.tsx` tell you which form/list/route changed).

   **Capture recipe:**
   - Prereq (once): `playwright install chromium`.
   - **Before — point Playwright at preprod, no local boot.** Base `https://farmgate-preprod.techcoop.vn`
     (`/web/login`). Preprod is refreshed weekly from the newest prod dump, so it carries real prod-like
     data and reflects current `main` — the true "before" for an unmerged branch. Login with the
     **preprod screenshot account** (keep it in `~/.config/tc-api`; never type the user's own password).
     Behind SSO, or a brand-new screen that does not exist on preprod yet → **ask the user** (for a
     brand-new screen the "before" is the pre-change location, or note "new — no before").
   - **After — boot the local branch stack** as a background job (cap each `wait` at 30s):
     `make -C services/farmgate run`; read `make -C services/farmgate ls` for `ODOO_PORT`; poll
     `http://localhost:<port>/web/login` to HTTP 200; login `admin/admin` on the auto-loaded dump. A
     fresh worktree with no image needs a one-time `make -C services/farmgate setup` (download + build —
     heavy, network) → **ask the user first**.
   - **Same screen on both; annotate identically.** Data differs between preprod and the local dump — go
     to an equivalent stable record or the same menu/action on each. Inject a `position:fixed` red-box
     overlay + ①②③ label over each changed element's `getBoundingClientRect()` (do NOT edit the PNG);
     remove overlays after; capture desktop then mobile. Reuse the same ①②③ numbers on before and after
     so the reviewer compares like-for-like.
   - **Save outside the repo**: `${TMPDIR:-/tmp}/pr-shots/<branch-slug>/{before,after}/<NN>-<state>[-mobile].png`.
   - Keep a `file → one-line caption` list (with the ①②③ meaning) for the Step 4 PR body.
   - Preprod unreachable / login wall / local port not 200 → **stop and ask**; never fake a screenshot.
7. **Commit** — split by logical layer (migration, model, view, test separately), conventional message,
   **no `Co-Authored-By`, no `🤖 Generated`, no emoji**. Never `git add -A` — stage explicitly. Do not
   batch unrelated concerns into one commit.

## Step 3 — Final gate (before opening the PR)

The break-main invariants are **not restated here** — the FarmGate Code Reviewer agent (Step 2.3) and
`${CLAUDE_PLUGIN_ROOT}/references/{farmgate,odoo}.md` are the single source of truth for them. This step is
just the go/no-go:

- The Step 2.3 agent review is clean (no unresolved blocking finding).
- `fmt` + `lint` pass; tests pass (or the user chose "ship fast" in 2.5).
- **Migration version re-check** right before pushing: if `origin/main` advanced while you worked and its
  manifest version is now `>=` yours, renumber the folder + manifest (else deploy silently skips it).

Any of these red or unresolved → do not open the PR.

## Step 3b — Upgrade-path proof (migration / schema-affecting PRs ONLY)

**Skip entirely for pure logic / UI / docs PRs.** Run this when — and only when — the diff:

- adds/edits a file under `*/migrations/` or bumps a `__manifest__.py` version, OR
- removes/renames a field, view, model, or a `<field name="X">` a view references, OR
- adds a required / NOT-NULL / stored-compute column, OR
- changes a Selection option / xmlid / `noupdate` data record.

Why this step exists: CI runs on an OLD dump / fresh install, but **prod deploys an UPGRADE from live
state CI never has** — green CI ≠ upgrade-safe, the #1 "my PR broke main" source. Every other step in
this loop knows the invariants; this is the only one that actually **executes the upgrade** and proves it.

1. Get a **prod-like dump** — the latest preprod/prod dump (preprod is refreshed weekly from prod), NOT
   the small CI dump that `make run` auto-loads (that dump is what CI already passed on, so it proves nothing).
2. Restore it locally and run the upgrade on the changed module(s): `-u <module>` against the restored
   DB. For the exact one-off `docker run` + `odoo.conf` (addons_path subdirs) + pg restore recipe, defer
   to the **FarmGate Migration Engineer** agent — it owns the restore + `-u` procedure; do not re-derive it.
3. **PASS** = the upgrade completes with no `Field "X" does not exist` / NOT-NULL / constraint abort and
   no "N failures of N tests" line. A failure here is a real prod-break caught before merge — fix it
   (park migration for a referenced-field removal, raw-SQL backfill for a new column, renumber for a
   version collision) and re-run. **Do not open the PR until this upgrade is green.**
4. **Backfill correctness — a clean upgrade is NOT correct data.** If the migration backfills or
   transforms rows, assert the result with raw SQL on the restored dump (no ORM) and report concrete
   numbers, not "looks fine":
   - **No row left behind:** `SELECT count(*) FROM <table> WHERE <new_col> IS NULL` → must be 0 (or the
     documented sentinel). Any NULL in a new NOT-NULL/stored column after `-u` = the backfill missed rows.
   - **Count sanity:** rows changed == rows expected (matches the source query the backfill derives from).
   - **Spot-check:** read 2–3 known records, confirm the new value equals the hand-computed expected.
   Put the numbers in the PR (`N rows backfilled, 0 null, spot-check OK`). A mismatch here is silent data
   corruption CI never sees — fix the migration and re-run.
5. **Rollback class — declare it; no migration PR merges without one.** Odoo migrations are
   **forward-only**: `git revert` does NOT undo a schema/data change already applied to prod. Classify the
   migration and state the revert path in the PR Risk line:
   - **Additive & reversible** (new nullable column / new table / new xmlid) → reverting the code is safe,
     the orphan column is harmless. Risk: "Additive — revert code, drop `<col>` if desired."
   - **Expand/contract (preferred over a one-shot rename/drop)** → ship the additive half first so the
     *previous* code still runs against the new schema; the destructive half is a later PR. Keeps every
     deploy revertible.
   - **Irreversible** (drop/rename column, NOT-NULL, lossy data transform) → there is NO code-only
     rollback; the only undo is restore-from-snapshot. Say so explicitly ("Irreversible — rollback =
     restore pre-deploy prod snapshot") so the merge gate is an informed decision, not a surprise. Never
     hide an irreversible change behind a vague "Low".

## Step 3c — Correctness oracle (financial / compute PRs)

Run this when the diff changes a **money/compute** — anything touching vendor/partner
**outstanding**, **allocated**, paid, **credit** availability, **commission**, **offset**,
settlement, FX conversion, or a `@api.depends`/stored financial field. It catches the class
Step 3b skips: a *formula* bug in a compute, which can be green on CI, green on a plain `-u`,
and still produce the **wrong number**. This is the PR #4488 lesson (a commission-share sizing
bug that a 0-mismatch dump audit missed).

**Posture: review to FALSIFY, not to confirm.** "Run the dump, see 0 mismatch" is a confirmation
stance — it finds reasons the code is fine. Instead pick the input combination most likely to expose
a sizing/attribution error and try to break it. Same dump, opposite stance, opposite result.

Why a dump audit alone is blind — and the three things that actually catch it:

1. **Oracle, never a self-recompute.** "Stored == recompute" always passes when both run the
   *same changed formula* — a formula bug agrees with itself. You MUST compare the code's output
   to an **independent expected value**: hand-derived from the business rule, not produced by the
   code under test.
   - **If you cannot confidently derive the expected number, ASK THE USER.** Use `AskUserQuestion`
     with the concrete scenario filled in — e.g. *"PO 100 nhận offset, 20 là commission đã settle,
     split trọn sang 1 SO sống. Vendor exposure đúng phải là bao nhiêu?"* — and take the number the
     user types as the oracle. Do not invent one, and do not fall back to recomputing with the code.
   - **Only if the user is unavailable** may you brainstorm the oracle yourself: state the business
     rule explicitly, derive the number step by step, and label it an *assumed* oracle the user must
     confirm before the PR is called verified.
2. **Manufacture the failing shape — do not trust the dump to contain it.** Bugs live in rare
   intersections (offset-only-funded + full/partial split + mixed settled commission + foreign
   currency). Prod's existing rows are mostly the common shape, so "0 mismatch over N real rows" is
   *vacuously* true for a shape that has 0 rows. Seed a hermetic fixture for each edge combination the
   compute must handle, then check it against the oracle from step 1.
3. **Upgrade the REAL version boundary, then read cold.** Restore a prod-like dump at the **pre-change
   version (.N)** and upgrade to the **PR version (.N+1)** — that is the only run that executes the
   migration against rows carrying the *old* stored value. A fresh `-i`/`-u` on an empty DB never runs
   the migration and never has a stale pre-upgrade row, so it proves nothing about the backfill. After
   the upgrade, read the persisted value with **no business write in between** — a stored field with no
   `@api.depends` keeps its column until something writes the row, so any write *heals* a stale value
   and hides a missing/wrong backfill. Then exercise the state transitions the hooks must cover —
   **cancel / reopen / re-allocate** — asserting the persisted balance each time without a manual
   recompute.

Report each oracle check in the PR as `scenario → expected X (oracle: user / rule), got X`. A number
that only ever agreed with itself is not verified.

## Step 3d — Scope map (before judging correctness)

Step 3c checks a number is right **in depth** (one scenario). This checks you looked **in breadth** —
every place the change ripples. A diff touches more than its lines: PR #4488's commission bug lived in
*three* methods, broke *four* reports, missed a *cancel/reopen* hook, and shipped with *no migration* —
none of which is visible by reading only the changed function. Map the surface first, then review all
of it, not just the diff.

Four sweeps — do them explicitly and list what each turns up:

1. **Sibling paths (symmetry).** One business rule often lives in several methods. Grep for every place
   that implements the same rule and confirm they move together — a rule changed in one and not its
   siblings silently diverges. (#4488: commission sized in the cash path `_commission_share_vnd`, the
   offset→SO path, AND the bill-split path — fixing one left two inconsistent.) If you change a
   `_commission_*`/`_paid_*`/`_allocated_*`/attribution helper, grep the siblings before you stop.
2. **Consumers (blast radius).** A changed field value ripples to everything that reads it. Trace every
   stored aggregate that sums it, every gate/threshold that compares it, and every report/view that
   displays it — grep the whole service, not the diff's files. (#4488: `vendor_outstanding` feeds
   supplier totals, available-credit, the AR/AP checklist report, and the realtime report.) A value
   fixed in one place and stale in a report is still a bug.
3. **Lifecycle triggers.** A stored field is only as correct as the set of events that refresh it.
   Enumerate every path that changes the underlying data — create / write / **cancel** / **reopen** /
   unlink / re-allocate — and confirm each refreshes the field, **plus a migration to backfill existing
   rows** (a dependency-less stored field never self-refreshes). (#4488: the cancel/reopen hook found
   vendors only through cash rows, missing offset-reached ones; and no migration → stale existing POs.)
4. **Reachability (severity).** Of the paths above, which carry real prod data decides what actually
   bites vs what's latent. This cannot be read off the code — a path can look dead by grep yet be live
   in prod (a One2many edited through the UI shows no `.create()`). Query the dump to count real rows
   per path and label each finding **live** or **latent** accordingly.

Record the map in the PR: `siblings: [...], consumers: [...], triggers: [...], reachability: live/latent`.
A fix that patched one site of a four-site rule is not done.

## Step 4 — Open the PR

**Base `main`. English body. Optimize for the reviewer — Why > What. Never restate the diff.**

```
## What
<1 sentence: the scope of this change>

## Why
<1 sentence: the problem / motivation — what breaks or was missing>

## Risk
<1 sentence: blast radius + rollback. Migration → the Step 3b rollback class (additive / expand-contract / irreversible) + its undo path + backfill numbers + the folder & `make update-module`. Else "Low.">

## Test
- <1 concrete command or observable step that proves it works>
```

Drop any N/A section. No empty headers. **UI/UX PR →** add a fifth `## UI/UX` section: a 2-column
Before | After table (rows = the ①②③ states, captions from the 2.6 list) with placeholders — `gh`
cannot upload images, so **tell the user exactly which captured file drag-drops into which cell**.
Never invent or ASCII-fake a screenshot.

- Print the title + full body and **ask for confirmation** before `gh pr create`.
- Title — `type(scope): <imperative, behaviour-focused summary> (FARMGATE-NNN)`. Conventional-commit
  prefix + real scope, imperative mood, describe the OUTCOME not the implementation, no internal symbol
  names, ≤ ~72 chars before the ticket ref, meaningful standalone in `git log` (squash subject).
- `gh pr create --base main --title "<title>" --body-file <tmp>`. No emoji / no co-author trailer.
- The `(FARMGATE-NNN)` suffix is the Step-5 ticket's sequence id — append it with
  `gh pr edit <N> --title "… (FARMGATE-NNN)"` once Step 5 returns it. Every PR title carries its ticket ref.
- Print the PR URL.

## Step 5 — Create the matching Plane ticket (MANDATORY, right after the PR)

**A PR without a Plane ticket is incomplete work.** Do NOT ask — PR creation implies the ticket. This
holds even for PRs opened outside this command: a PR with no matching ticket still owes one.

Fixed IDs (FarmGate Plane project — re-fetch with `list_states`/`list_labels` only if a create fails):

- `project_id`: `4a9965ce-44dd-4b29-8978-35fb19ae48dc`
- `assignees`: `["6bcfe932-c1a9-4bbe-b4cb-9588a6b1f0b2"]` (chi.le — PR author)
- `state`: **In Progress** `f72ffe4f-c430-4bcb-b47a-17e1e6c33c55` (open PR). Use **Done**
  `c0d5a642-8c01-4a16-8941-b47fc4f90522` only when ticketing an already-merged PR (Done only after a released tag).
- `labels`: add order-approval `0779529c-d8b1-4445-a2af-79c1a93f257c` when the PR touches the
  order-approval / order-risk flow; omit otherwise.

Call `mcp__plane__create_work_item` with the **FULL** field set (a bare name + PR link is not enough):
`name` (short human title; OA work prefix `OA-v2 · `), `assignees`, `state`, `labels`, `project_id`,
`priority` (high = behaviour/flow + migrations, medium = feature/test, low = pure UI; never `none`),
`start_date` (today ISO), and `description_html` structured as:
`<p><strong>Context</strong> — …</p>` (why / trigger / root cause for a fix), then
`<p><strong>What</strong></p><ul><li>…</li></ul>` (concrete changes — name real field/method/migration
identifiers + real numbers), then `<p><strong>Verification</strong></p><p>…</p>` (tests / CI / local
proof), then `<p>PR: <full PR URL></p>`. Don't paste the raw diff.

Then attach the PR as a clickable **work-item link** (Links panel, not just description text):
```
mcp__plane__create_work_item_link(project_id, work_item_id, url="<PR URL>", title="PR #<N> — <short scope>")
```
Print the ticket `sequence_id` + URL next to the PR URL. A thin existing ticket (name + link only) →
enrich it in place with `update_work_item`, never duplicate.

**BA-reported bug?** After the ticket exists, **ask once** whether to post a short Vietnamese
explanation comment that @-mentions the reporting BA (cause + fix in plain business terms, not code
internals). The mention MUST use Plane's mention component (`<mention-component entity_identifier="<id>"
entity_name="user_mention"></mention-component>`) — a plain `@name` does not notify. Default BA
phuong.tran = `ba41bf9d-e922-46b3-826a-a069f2fbcba9`; others → `get_project_members(project_id,
display_name="<name>")`. Skip for internal/refactor PRs.

## Step 6 — CI to green, then review comments

1. **Watch CI** as a **background job** (not a foreground sleep loop):
   `gh pr checks <N> --watch` (`run_in_background: true`, `timeout ≤ 30s` per wait). A check fails →
   diagnose (for migration/upgrade failures invoke the **FarmGate Migration Engineer**; for red tests the
   **FarmGate Test Engineer**), commit the fix as a separate commit, push, loop back. After the second
   still-running wait, stop and read `gh run view <run-id> --log-failed | tail -60` directly, then report.
2. **Triage every comment** — fix real issues, reply to ALL (bot + human), resolve threads. Batch the
   fixes (do NOT commit per comment), commit, push. If the user chose to run tests, rerun before pushing.
3. **Reply-coverage scan** — every top-level review comment needs a reply from us
   (`me=$(gh api user --jq .login)`):
   ```bash
   gh api "repos/{owner}/{repo}/pulls/<N>/comments" --paginate --jq '
     (map(select(.in_reply_to_id != null and .user.login == "<me>") | .in_reply_to_id) | unique) as $done
     | map(select(.in_reply_to_id == null and ((.id) as $i | $done | index($i) | not)))
     | .[] | "\(.id) \(.user.login) \(.path):\(.line)"'
   ```
   Also read review bodies (`gh pr view <N> --json reviews`) and conversation comments
   (`gh api repos/{owner}/{repo}/issues/<N>/comments`). Report `replied X/X`; never move on with an
   unreplied comment. New comment or CI failure → back to the top of Step 6.

## Step 7 — Human merge gate, then teardown

Merging is **strictly the user's decision** — never merge autonomously.

1. Confirm the PR body reflects the **final** diff (all fix commits). Behaviour changed → refresh the body.
2. Final reply-coverage scan (6.3) must be clean.
3. **SHA guard — PR head unchanged since CI went green:**
   ```bash
   CURRENT_SHA=$(gh pr view <N> --json headRefOid --jq .headRefOid)
   CI_SHA=$(gh run list --branch <branch> --limit 1 --json headSha --jq '.[0].headSha')
   [ "$CURRENT_SHA" = "$CI_SHA" ] || echo "⚠ new commits since CI passed — re-check before merging"
   ```
   New commits after CI green → loop back to Step 6 first.
4. Present: PR link, checks summary, `replied X/X`, final body, "ready to merge?" — then **stop and wait**.
   Do not proceed to teardown until the user confirms the PR is merged.
5. **After confirmed merge — verify the squash diff is empty** (nothing dropped):
   ```bash
   git -C <main-repo> fetch origin --prune --quiet
   git -C <main-repo> diff <merge_sha> origin/main   # MUST be empty
   ```
   Non-empty → stop and report; delete nothing.
6. **Tear down the Docker stack FIRST, then the worktree** (order matters — removing the worktree first
   strands the farmgate Postgres + Odoo containers/volume):
   ```bash
   make -C services/farmgate clean CI=1      # from inside the worktree; skip for pure Go-service PRs
   git -C <main-repo> worktree remove <worktree-path>
   git -C <main-repo> branch -D <branch>
   git -C <main-repo> fetch origin --prune
   ```
   Orphaned stack from an earlier mistake → `make -C services/farmgate reap-prune`.
7. Report final state: branch gone, worktree gone, stack gone, PR merged, Plane ticket status. The ticket
   moves to **Done** only after the PR ships in a released tag — otherwise leave it In Progress.
