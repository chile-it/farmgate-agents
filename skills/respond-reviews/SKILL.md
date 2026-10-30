---
name: respond-reviews
description: Use when you would run the respond-reviews command — Check all review comments on a PR (bots + humans), fix real issues, ignore noise, reply each in English
---

Check and respond to ALL review comments (bot + human) on PR $ARGUMENTS.

When assessing financial changes, apply `references/farmgate.md` → Money/compute axioms;
carry unresolved verification evidence forward rather than inferring correctness from CI.

## Step 0 — Fetch all review comments

Parse repo from the PR argument (URL or bare number — bare number uses current repo):
```bash
PR=$ARGUMENTS
# If full URL e.g. https://github.com/Techcoop-vn/tc-api/pull/2898
# extract owner/repo and number; otherwise use current repo
if echo "$PR" | grep -q 'github.com'; then
  REPO=$(echo "$PR" | sed 's|https://github.com/||' | cut -d'/' -f1-2)
  PRNUM=$(echo "$PR" | grep -oE '[0-9]+$')
else
  REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)
  PRNUM=$PR
fi
BOT_FILTER='copilot|codex|claude|github-advanced-security'
```

```bash
# Bot inline comments
echo "=== BOT COMMENTS ==="
gh api repos/$REPO/pulls/$PRNUM/comments \
  --jq --arg f "$BOT_FILTER" '.[] | select(.user.login | test($f; "i")) | {id, user: .user.login, path, line, body}'

# Human inline comments (non-bot)
echo "=== HUMAN COMMENTS ==="
gh api repos/$REPO/pulls/$PRNUM/comments \
  --jq --arg f "$BOT_FILTER" '.[] | select(.user.login | test($f; "i") | not) | {id, user: .user.login, path, line, body}'

# All top-level reviews (state: APPROVED / CHANGES_REQUESTED / COMMENTED)
echo "=== REVIEWS ==="
gh api repos/$REPO/pulls/$PRNUM/reviews \
  --jq '.[] | select(.body != "") | {id, user: .user.login, state, body}'
```

Confirm we're on the PR's branch before making any changes:
```bash
gh pr view $PRNUM --json headRefName -q .headRefName
git checkout <headRefName>
```

## Step 1 — Assess each comment

For **every** bot comment, read the actual code at `path:line` before deciding. Do NOT trust the bot blindly.

| Verdict | Criteria | Action |
|---|---|---|
| **FIX** | Real bug, missing guard, incorrect behavior, misleading comment | Fix code, stage |
| **IGNORE** | Style preference, YAGNI, not applicable to this codebase pattern, already handled elsewhere | No code change |

## Step 2 — Apply fixes

- Fix only what's needed — no extra cleanup, no refactor beyond the comment's scope.
- Stage specific files: `git add <file>` (never `git add -A`).
- **One batch commit** for all fixes:
  ```bash
  git commit -m "fix(<scope>): address <BotName> review — <brief summary>"
  ```
  No Co-Authored-By, no emoji prefix.
- Push **before** replying (reply must reference a real commit SHA):
  ```bash
  git push
  ```

## Step 3 — Reply to every comment in English

Reply to EVERY bot comment — fixed or ignored. Use the replies endpoint:

```bash
# For a FIX:
gh api repos/$REPO/pulls/$PRNUM/comments/<comment_id>/replies \
  -X POST -f body="Fixed — <one sentence what changed>. Commit <sha>."

# For an IGNORE:
gh api repos/$REPO/pulls/$PRNUM/comments/<comment_id>/replies \
  -X POST -f body="No change — <one sentence why not applicable>."
```

Rules:
- English only, one sentence per reply.
- If fixed: always include the commit SHA.
- If ignored: explain concisely (e.g. "N+1 is acceptable here — called once per confirm, <5 lines per bill").
- Never leave a bot comment unanswered.

## Step 4 — Resolve conversations

After replying, resolve threads. Bot threads → auto-resolve. Human threads → only resolve if the concern is clearly addressed in code.

```bash
OWNER=$(echo $REPO | cut -d'/' -f1)
REPONAME=$(echo $REPO | cut -d'/' -f2)

# Fetch ALL unresolved thread IDs + first commenter (to distinguish bot vs human)
gh api graphql -f query='
  query($owner:String!, $repo:String!, $pr:Int!) {
    repository(owner:$owner, name:$repo) {
      pullRequest(number:$pr) {
        reviewThreads(first:50) {
          nodes { id isResolved comments(first:1) { nodes { author { login } body } } }
        }
      }
    }
  }
' -f owner=$OWNER -f repo=$REPONAME -F pr=$PRNUM \
  --jq '.data.repository.pullRequest.reviewThreads.nodes[] | select(.isResolved == false) | {id, author: .comments.nodes[0].author.login, snippet: .comments.nodes[0].body[:80]}'
```

Resolve a thread (bot or human-confirmed-addressed):
```bash
gh api graphql -f query='mutation($id:ID!){resolveReviewThread(input:{threadId:$id}){thread{isResolved}}}' -f id="$thread_id"
```
