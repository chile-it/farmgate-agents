---
name: release
description: Use when you would run the release command — Cut a FarmGate release from main by pushing a `farmgate/vX.Y.Z` tag; the release-farmgate.yml workflow builds, publishes the GitHub Release, and deploys. Defaults to a patch bump.
---

Create today's FarmGate release. Bump requested: **$ARGUMENTS** (empty → `patch`).

FarmGate ships from the **`Techcoop-vn/tc-api`** monorepo (the old standalone
`Techcoop-vn/sale_farmgate` repo is archived). A release is cut by pushing a
**`farmgate/vX.Y.Z`** tag on `main` — that is a different tag series from the
whole-repo `release/v*` tags (tc-services / cerify / farmhub). Do NOT touch
`release/v*`. The `release-farmgate.yml` workflow does the rest: waits for the
Jenkins image build, **auto-creates the GitHub Release** (via
`scripts/ci/odoo-release-notes.py`), then deploys preprod → production behind an
approval gate.

Follow these steps exactly; stop and report if any check fails.

When assessing financial changes, apply `references/farmgate.md` → Money/compute axioms;
carry unresolved verification evidence forward rather than inferring correctness from CI.

## 1. Sync and find the current FarmGate release

```bash
git fetch origin main --tags -q
LATEST=$(git tag --list 'farmgate/v*' --sort=-v:refname | head -1)   # e.g. farmgate/v2.34.8
echo "latest farmgate release: $LATEST"
# FarmGate-scoped commits to be released (monorepo → scope to farmgate paths)
git log --oneline "$LATEST"..origin/main -- services/farmgate
```

- If `LATEST` is empty, ask the user for the starting version instead of guessing.
- **If there are no FarmGate commits** between `$LATEST` and `origin/main`, STOP —
  nothing to release for FarmGate. Report it. (Commits touching only other
  services do not warrant a `farmgate/*` tag.)

## 2. Compute the next version

Parse `X.Y.Z` from `$LATEST` (strip `farmgate/v`). Apply the bump from `$ARGUMENTS`:

- `patch` (default) → `X.Y.(Z+1)`
- `minor` → `X.(Y+1).0`
- `major` → `(X+1).0.0`
- an explicit `vX.Y.Z` → use it verbatim (validate it's greater than `$LATEST`)

Convention in this repo: fix/feature batches ship as **patch** bumps; reserve
`minor` for a larger coordinated feature set. Set `NEXT=vX.Y.Z` → the tag is
`farmgate/$NEXT`.

## 3. Preconditions before tagging

- **The tag must sit on `main`.** Cut it from `origin/main` (step 4), never a side
  branch — the deploy build keys its status check on the tag's commit and the
  commit must be a released-to-main state.
- **`vars.FARMGATE_RELEASE_ENABLE` must be `true`** or `release-farmgate.yml`
  skips the build + release + deploy (it logs a notice and the tag does nothing).
  If you cannot read the repo variable, note this to the user and proceed — the
  tag is harmless when the flag is off, just inert.

## 4. Confirm before publishing

Show the user: `NEXT` version, the target (`origin/main` tip SHA), and the
FarmGate commit list from step 1. A release is public and triggers a production
deploy — get a quick confirmation unless the user already said to just cut it.

## 5. Cut the tag (this IS the release)

```bash
git tag "farmgate/$NEXT" origin/main
git push origin "farmgate/$NEXT"
```

- The tag push triggers `release-farmgate.yml`, which **auto-creates the GitHub
  Release** with generated notes. **Do NOT run `gh release create` yourself** — a
  manual release collides with the workflow's own "Create the FarmGate GitHub
  Release" step.
- If you need to deploy an existing tag without re-tagging, use the workflow's
  manual entry instead:
  `gh workflow run release-farmgate.yml -f version_tag="farmgate/$NEXT"`.

## 6. Verify

```bash
# Watch the release workflow drive build → GitHub Release → preprod → production
gh run list --workflow=release-farmgate.yml --limit 3
gh run watch "$(gh run list --workflow=release-farmgate.yml --limit 1 --json databaseId -q '.[0].databaseId')"

# Once the publish-github-release job is done, confirm the Release exists
gh release view "farmgate/$NEXT" --json name,tagName,isDraft,body \
  -q '.name + " (draft=" + (.isDraft|tostring) + ")\n---\n" + .body'
```

Report the release URL, the version, and the FarmGate PRs/commits it contains.
Production deploy sits behind an approval gate (Slack link published by the
`publish-run-url` job) — tell the user if their approval is still pending.

## 7. Excluding a specific PR from this release (e.g. "ship everything except #NNN")

`main` is protected (PR + 1 approval, squash-only, required status checks), so you
cannot rewrite main. Two clean options, in order of preference:

- **Tag an earlier commit.** If #NNN is the most recent FarmGate change and
  everything you want is below it on main, cut the tag at the last good commit
  instead of `origin/main`:
  ```bash
  git tag "farmgate/$NEXT" <last-good-sha>   # a commit on main, before #NNN
  git push origin "farmgate/$NEXT"
  ```
  This only works when the excluded PR is strictly newer than everything you want
  to ship — a tag captures a contiguous history, not a cherry-picked subset.

- **Revert #NNN on main, then tag.** When the excluded PR is interleaved with
  wanted commits, open a one-commit `Revert "<#NNN subject>"` PR, get its 1
  approval + green checks, squash-merge to main, then tag `origin/main` as in
  step 5. Bring #NNN back in a later release with a `Revert "Revert …"` PR. Revert
  the paired manifest/migration bump together with the code — folder and version
  are one unit.

Confirm with the user which option before touching main or cutting the tag.
