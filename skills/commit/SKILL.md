---
name: commit
description: Use when you would run the commit command — Commit per repo convention — conventional, one logical layer at a time, no co-author/emoji, stage specific files
---

Commit the current changes per repo convention. Extra context: $ARGUMENTS

When assessing financial changes, apply `references/farmgate.md` → Money/compute axioms;
carry unresolved verification evidence forward rather than inferring correctness from CI.

## Step 0 — Survey
- `git status` + `git diff` (and `git diff --staged`) to understand the full set of changes.
- DO NOT `git add -A` / `git add .` — untracked artifacts (xlsx, local analysis scripts) get pulled in easily. Always `git add <specific file>`.

## Step 1 — Split by logical layer
- **One commit = one self-contained logical change** (CLAUDE.md). Do NOT batch unrelated work into a single commit.
- If the working tree mixes several concerns → propose splitting into N commits, stating which file belongs to which commit.
- **During a PR review cycle**: do NOT commit per individual comment — batch the fixes and wait until the user says "review done" before committing.

## Step 2 — Message
Conventional commit: `type(scope): short description` (imperative). Types used in this repo: `feat` `fix` `chore` `style` `test` `docs` `refactor` `ci` `perf`. Scope = domain/module name (e.g. `outstanding`, `stock`, `buy`, `sales`).
- Body (if needed) explains the **why**, does not restate the diff.
- **ABSOLUTELY NOT**: `Co-Authored-By: Claude`, `🤖 Generated with Claude Code`, or emoji prefixes (✨/🔧/🐛). These are hard repo rules.

## Step 3 — Confirm, then commit
- The current branch must NOT be `main` (CLAUDE.md: never develop directly on main). If on main → stop and propose creating a branch.
- Print each planned commit (staged files + message) for the user to see, and ASK FOR CONFIRMATION before running `git commit`.
- Do NOT `git push` on your own — only push when the user explicitly asks.
