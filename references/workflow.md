# PR tracking workflow

Used by `ship` and `create-pr` after opening or updating a FarmGate PR.

## Matching ticket

Create or enrich the matching tracking ticket; a PR link alone is insufficient. Search for
an existing ticket by PR URL before creating one. Resolve the FarmGate project, PR author's
membership, state and applicable labels through the connected tracker or supplied project
configuration. Do not guess IDs or assign a different person when the author is unresolved;
report the missing mapping. If the tracker is unavailable, report the outstanding ticket work.

Use these fields:

- Short title matching the PR scope.
- Project, resolved author/assignee, applicable area labels and current state.
- Priority: high for behaviour changes or migrations, medium for feature/test work, low for
  pure UI/style; record the reason when context calls for a different priority.
- Start date in ISO format.
- Description: Context (why/root cause), What (concrete scope), Verification (commands and
  results), and the full PR URL. Use real evidence, not invented numbers or copied diffs.
- A proper work-item link to the PR, in addition to the description URL.

An open or merged-but-unreleased PR remains in the project's active tracking state. Mark
Done only after confirming inclusion in a released tag. A failed create may be retried once
with refreshed state/label data; report unresolved failures without duplicating tickets.
Return the ticket identifier and URL alongside the PR URL.

## BA explanation

For a BA-reported bug, ask once before posting a short explanation that mentions the reporter,
unless the user already authorized it. Resolve the actual reporter's membership; do not default
to a named person. Skip this step for internal/refactor work. Use the requested language
(Vietnamese when appropriate) and plain business terms: cause, fix and current delivery status.
Use the tracker's supported mention format and report if the recipient cannot be resolved.
