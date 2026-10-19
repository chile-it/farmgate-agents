# FarmGate Project Reference

Shared context for every FarmGate agent. An agent that touches `services/farmgate/`
reads this first, then its own role file. This file is the single source of truth —
agents cite it instead of re-embedding context (prevents drift).

## Stack

- Odoo 16 / Python 3.10
- Service root: `services/farmgate/` (inside the `tc-api` monorepo)
- Addons live under `services/farmgate/salefarmgate/`
- Primary addon: `farmdigital_crm` — `models/crm.py` is an ~8k-line monolith
- Lint/format: **ruff** (not golangci-lint)
- Stack: its own Postgres + Docker, separate from the Go services
- CI gate: `make farmgate-check` (Jenkins)

## Dev commands

```bash
make -C services/farmgate run            # start stack (Docker + Postgres), auto-loads a dump
make -C services/farmgate down           # stop stack
make -C services/farmgate clean CI=1     # stop + drop the per-worktree volume
make -C services/farmgate reap-prune     # tear down orphaned stacks (safe cleanup)
make fmt TARGET=farmgate                 # ruff format
make lint TARGET=farmgate                # ruff lint
make test TARGET=farmgate                # run tests
```

Per-worktree identity lives in the worktree's own `.env` (`PROJECT`, `ODOO_PORT`) —
FarmGate does not symlink the shared secrets file, it merges into a local copy.

## Ask gates — STOP and ask the user before:

1. Bumping `__manifest__.py` version (must be paired with a migration folder)
2. Wiring an existing helper/field into a new enforcement gate for the first time
   (a helper left deliberately unwired by the original dev is intentional, not an oversight)
3. Touching any shared/root DB, shared dump, or prod data
4. Any write to the `demo/farmgate` branch
5. Any destructive Docker op (`clean`, `reset-all`, `image prune`) — prefer `reap-prune`

## Hard rules — flag as 🔴 blocker in any review

| Rule | Why it bites |
|---|---|
| No ORM in migrations (`env[model]`, `browse()`, `search()`) | KeyError on prod deploy; CI uses a dump/fresh-install so it won't catch it |
| No `flush_all()` — use `flush_recordset()` / `flush_model()` | `flush_all` drains ALL envs on the cursor, not just the current model |
| Manifest bump only with a paired `migrations/<version>/` folder | A standalone bump makes a later migration skip silently (DB==code → no upgrade) |
| Migration folder version strictly > origin/main version | Equal version → Odoo silently skips the upgrade |
| Removing a view-referenced field → park migration first | Source-only removal aborts the next upgrade |
| Tests seed their own RBAC/data in `setUp` | CI dump rebuilds drop operational rows → flaky/false failures |
| Never `@skip` a failing test | Skipping hides auth/authz regressions; fix the seed |
| All comments in English | Repo-wide rule (no Vietnamese in code/docstrings/assertions) |
| No self-evident comments | Only explain non-obvious WHY |

## CI vs prod — the #1 break-main-on-deploy source

CI runs against an old dump or a fresh install. **Prod runs an upgrade from live state.**
A migration/removal that passes CI can still abort the prod upgrade. Prove upgrade-safety
by running `-u` against a prod-shaped dump, not just the CI suite. This is a *family* of
bugs, not a single case.

Known trap: `farmdigital_base` menu.xml references a `farmdigital_farming` group it does
not depend on → a from-scratch `-i` install aborts at menu.xml (even on main). CI survives
because it restores a dump.

## Key models

| Model | File | Notes |
|---|---|---|
| `crm.lead` | `farmdigital_crm/models/crm.py` | ~8k lines; OA flow, scoring, Slack cards |
| `sale.order` | core + farmdigital overrides | linked to lead via `opportunity_id` |
| `farmgate.approval.seat` | `farmdigital_crm/models/` | OA seat routing, role assignment |
| `farmgate.approval.ladder` | `farmdigital_crm/models/` | approval ladder config (noupdate seed) |
| `allocated.planning` | `farmdigital_crm/models/` | `sales_id` is a create-time snapshot, never re-synced |

## Structured logging

Use the structured logger, never `log.Printf` / bare `print`. Logs are ingested by
SigNoz via OpenTelemetry; unstructured output is collected nowhere.
