---
name: release
description: Use when you would run the release command — Cut a GitHub release from main following the repo convention (tag release/vX.Y.Z, auto-generated notes). Defaults to a patch bump.
---

Create today's release. Bump requested: **$ARGUMENTS** (empty → `patch`).

Follow these steps exactly; stop and report if any check fails.

## 1. Sync and find the current release

```bash
git fetch origin main --tags -q
LATEST=$(git tag --list 'release/v*' --sort=-v:refname | head -1)   # e.g. release/v2.16.5
echo "latest release: $LATEST"
git log --oneline "$LATEST"..origin/main                             # commits to be released
```

- If `LATEST` is empty, ask the user for the starting version instead of guessing.
- **If there are no commits** between `$LATEST` and `origin/main`, STOP — nothing to release. Report it.

## 2. Compute the next version

Parse `X.Y.Z` from `$LATEST` (strip `release/v`). Apply the bump from `$ARGUMENTS`:

- `patch` (default) → `X.Y.(Z+1)`
- `minor` → `X.(Y+1).0`
- `major` → `(X+1).0.0`
- an explicit `vX.Y.Z` → use it verbatim (validate it's greater than `$LATEST`)

Convention in this repo: recent fix/feature batches ship as **patch** bumps (v2.16.1–v2.16.5); reserve `minor` for a larger coordinated feature set. Set `NEXT=vX.Y.Z`.

## 3. Confirm before publishing

Show the user: `NEXT` version, the target (`origin/main` tip SHA), and the commit list from step 1. A release is public and hard to undo — get a quick confirmation unless the user already said to just cut it.

## 4. Create the release

```bash
gh release create "release/$NEXT" \
  --target main \
  --title "Release $NEXT" \
  --generate-notes \
  --notes-start-tag "$LATEST"
```

Notes:
- `--target main` (a branch name — an abbreviated SHA is rejected with `target_commitish is invalid`).
- `--generate-notes` reproduces the repo's existing "## What's Changed" + Full Changelog format.
- `--notes-start-tag "$LATEST"` scopes the changelog to commits since the last release.

## 5. Verify

```bash
gh release view "release/$NEXT" --json name,tagName,isDraft,isPrerelease,body \
  -q '.name + " (draft=" + (.isDraft|tostring) + ")\n---\n" + .body'
gh release list --limit 3   # confirm it shows as Latest
```

Report the release URL, the version, and the PRs it contains.

## 6. Excluding a specific PR from this release/deploy (e.g. "ship everything except #NNN")

The deploy image is built by `.github/workflows/build-release.yml` on a `release/*` **tag push**: it builds `:<short-sha>`, promotes it to **`:latest`** + `:vX.Y.Z`, and cuts the GitHub Release. Prod pulls **`:latest`** (`ODOO_IMAGE=…/farmgate:latest`).

**Hard constraint:** that workflow has a "Check tag is on main" step — `git merge-base --is-ancestor <tag-sha> origin/main`, else **"Cancel if not on main" → exit 1**. So a `release/*` tag on a side branch is **refused** and never promotes `:latest`. **A release that reverts a PR must have the revert commit ON main.**

To exclude PR #NNN from the deploy (its feature ships in a *later* release):

**`main` IS protected — by a RULESET, not classic protection.** `gh api …/branches/main/protection` returns **404 (misleading — DON'T conclude it's open)**; the real rules are at `gh api repos/Techcoop-vn/sale_farmgate/rules/branches/main`: a **`pull_request` rule (required_approving_review_count: 1, squash-only)** + **`required_status_checks` (Lint & Format, Lint Dockerfile, Test)** + `non_fast_forward`/`deletion` blocks. So a **direct push to main is rejected** ("push declined due to repository rule violations") and a revert on main needs a **PR + 1 approval**.

**Option B — keep main untouched, no PR/approval (the path when there's no approver).** Build the revert branch via `workflow_dispatch`; it publishes only the immutable `:<short-sha>` (no `:latest`, no GitHub Release — those steps are `if is_release`, i.e. tag-triggered only):
```bash
git checkout -b release/$NEXT main && git revert --no-edit <sha-of-#NNN>   # da5e5165 was #509; reverts its code + manifest version bump (paired, fine)
# verify the revert is clean + touches only #NNN's files, then:
git push -u origin release/$NEXT
gh workflow run "Build Release" --ref release/$NEXT      # builds + pushes farmgate:<short-sha> (Odoo) + farmgate:frontend-<short-sha>
```
Deploy by setting `ODOO_IMAGE=…/farmgate:<short-sha>` (edit the deploy env). Next release: point back to `:latest` — main still has #NNN, so it ships automatically, **no un-revert needed**. This is the no-approval route and keeps main pristine. (Worked example 2026-08-28: excluded #509 → image `farmgate:f8e7916`.)

**Option A — revert on main (gives `:latest` + auto GitHub Release), ONLY if you can land the revert on main** (i.e. someone will approve a one-commit revert PR, since direct push is blocked):
```bash
# open a revert PR, get its 1 approval + green checks, squash-merge to main, then:
git tag "release/$NEXT" origin/main && git push origin "release/$NEXT"   # tag on main → build-release promotes :latest + cuts the Release
```
The tag push triggers build-release which auto-cuts the GitHub Release (its own "Create GitHub Release" step, `generate_release_notes`) — do NOT also run `gh release create`. Bring #NNN back next release with a `Revert "Revert …"` commit (still needs a PR). Prefer B unless `:latest` automation is required and an approver is available.

Confirm with the user which option before touching main or triggering a build.
