# 🌾 FarmGate Agents

> Specialized Claude Code subagents for the **FarmGate** (Odoo 16) service in `tc-api`.
> Each agent is an expert in one slice of the codebase and shares a single `references/`
> context, so project invariants are written once and never drift.

Inspired by [agency-agents](https://github.com/msitarzewski/agency-agents) and structured
after the Techcoop `ship-loop` skill: shared references, explicit ask-gates, and strict
output contracts — not free-form prompt dumps.

📄 **Overview** (outcomes, no code) — [FarmGate Agents v0.5.0: from a prompt pack to a verified guardrail system](https://claude.ai/artifact/2VpUf27CADQLmYgFDfEg7t)

---

## The roster

Two layers: **role agents** are cross-module (they apply to all 30 FarmGate addons);
**domain agents** are experts in one business area.

### Role agents (cross-module)

| Agent | Use it for |
|---|---|
| 👁️ **FarmGate Code Reviewer** | Review any PR/diff under `services/farmgate/` — catches the bugs CI can't (prod-upgrade aborts, ORM-in-migration, flush scope, non-hermetic tests) |
| 🗃️ **FarmGate Migration Engineer** | Scaffold/review Odoo 16 migrations — version collisions, manifest pairing, raw-SQL-only, park migrations, upgrade-safety proof |
| 🧪 **FarmGate Test Engineer** | Write/fix hermetic tests — self-seeded data, the OA freeze patch, stored-compute flush order, the no-`@skip` rule |
| 🧭 **FarmGate Feature Lead** | Decompose a cross-module change into thin, independently-shippable vertical slices and route each slice to the right specialist |
| 🔌 **FarmGate Seam Analyst** | Guard the boundaries — the tc-services order-risk pull/freeze seam (Go↔Python), the `farmdigital_farmgate_api` contract, and the `farmdigital_mcp` tool surface |
| 🔗 **FarmGate Approval Engine Analyst** | Review a cross-system "shared approval engine" plan (tc-services `internal/approval`, FarmNet, FarmHub credit-limit) from the FarmGate owner's side — what generalizes vs order-specific (freeze, seat/incumbent, checker SLA forfeit), and ownership of seats/delegations |
| 🔬 **FarmGate Data Verifier** | Measure a change or claim on a prod-shaped dump before anyone states its impact — before/after per record (GD LNCS/settlement, SO paid/outstanding, partner credit), stored vs recomputed, migration and `rollback.sql` dry runs; read-only on prod |

### Domain agents (one business area each)

| Agent | Addon(s) | Use it for |
|---|---|---|
| ⚖️ **FarmGate OA Analyst** | `farmdigital_crm` | Order-Approval flow — lane routing, seat fan-out, scoring/freeze, veto/refuse/return |
| 📊 **FarmGate CRM Analyst** | `farmdigital_crm` | `crm.lead` monolith + financial panels — GP credit, AR/AP aging, cashflow, allocations |
| 🧾 **FarmGate Sales Analyst** | `farmdigital_sales` | Sale orders, allocation planning, offset/LNCS accrual, cash VPM, GP credit (SO side) |
| 🧮 **FarmGate Buy Analyst** | `farmdigital_buy` | Purchase orders, vendor bills, payables, AP aging, vendor refunds, bank-fee accounting |
| 📦 **FarmGate Stock Analyst** | `extension_stock_sales`, `stock`, `_reports` | Stock×sales: allocation edges (cash+goods), PO→SO planning, delivery settlement, bill FIFO matching, report views |
| 🏷️ **FarmGate Product Analyst** | `farmdigital_product` | Catalog, lots, HS codes + immutable history, categories, COGS tc-services sync, goods_type OA gate |
| 🌱 **FarmGate Farming Analyst** | `farmdigital_farming` | Crop seasons, field activities, harvests, lot traceability, farming→inventory stock sync |
| 🤝 **FarmGate Partner Analyst** | `partner`, `partner_coop` | Partner master data, customer/supplier/credit roles, KYP, tc_tier, credit limit, LNCS fee terms |
| 🔐 **FarmGate RBAC Analyst** | `farmdigital_rbac`, `_access` | Security groups, role keys, seat/role assignment, AM/approval permission model |
| 💬 **FarmGate Slack Card Engineer** | `farmdigital_chat`, `_notify` | Slack approval cards + outbox — channel-id passthrough, seat fan-out, silent-failure modes |

Every agent reads `references/farmgate.md` (project context) and the relevant parts of
`references/odoo.md` (generic Odoo 16 patterns) before acting.

---

## Why shared references

A bare agent file re-embeds its context, so six agents drift into six slightly-different
versions of "the migration rule". Here the rules live once in `references/` and every agent
cites them. Update the rule in one place; every agent follows.

```
farmgate-agents/
├── agents/                        # one file per specialist
│   ├── farmgate-code-reviewer.md
│   ├── farmgate-migration-engineer.md
│   ├── farmgate-test-engineer.md
│   ├── farmgate-feature-lead.md
│   ├── farmgate-seam-analyst.md
│   ├── farmgate-oa-analyst.md
│   ├── farmgate-crm-analyst.md
│   ├── farmgate-sales-analyst.md
│   ├── farmgate-buy-analyst.md
│   ├── farmgate-stock-analyst.md
│   ├── farmgate-product-analyst.md
│   ├── farmgate-farming-analyst.md
│   ├── farmgate-partner-analyst.md
│   ├── farmgate-rbac-analyst.md
│   ├── farmgate-slack-card-engineer.md
│   └── farmgate-data-verifier.md
├── skills/                        # 7 workflow skills (process glue), auto-activating
│   ├── ship-gates/SKILL.md        # FarmGate gates called from the Techcoop ship-loop
│   └── …                          # review-pr, create-pr, commit, respond-reviews, fix-ci, release
├── references/
│   ├── farmgate.md                # project context, ask-gates, hard rules
│   ├── odoo.md                    # generic Odoo 16 migration/flush/test patterns + test runbook
│   ├── migration-checklist.md     # data-migration artefacts: grain, cardinality, fidelity, dry-run
│   ├── arch.md                    # architecture DO/DON'T catalogue for reviewers
│   └── glossary.md                # VN↔EN domain terms + model map
├── hooks/                         # deterministic enforcement (PostToolUse)
│   ├── hooks.json
│   ├── check_slack_channel_passthrough.py
│   └── check_migration_safety.py  # ORM-in-migration, version/manifest pairing, flush, @skip, VN, unregistered test module
├── evals/                         # routing + correctness harnesses + cases
├── scripts/                       # install.sh, validate.py, check_drift.py, stored_field_audit.py, test_plan.py
├── CONTRIBUTING.md                # how to add an agent (keeps the pattern consistent)
└── .claude-plugin/                # installable as a Claude Code plugin
```

---

## Workflow skills

Beyond the agents, the plugin ships a lean set of **workflow skills** that **auto-activate** on the
matching task (no slash command to remember). They are deliberately scoped to the **process glue** the
agents don't do — git, PR, CI, release, orchestration. Domain depth (review, migrations, tests,
decomposition) stays in the **agents**, so nothing is duplicated.

| Skill | What it does |
|---|---|
| 🚦 **`ship-gates`** | The FarmGate adapter for the Techcoop `ship-loop` / `design-loop`: which gate fires at which loop step (scope map, tests with a mutation-checked evidence table, self-review, consumers, upgrade-path proof, oracle, blast radius + rollback class). Inside the loop the Test Engineer, Migration Engineer and Code Reviewer rules run inline, because `ship-loop` forbids subagents in its steps |
| **`review-pr`** | Review a PR and post it: merge-base diff for stacked PRs, Code Reviewer + your own re-verification, migration reproduced on a dump, severity + `file:line` + fix, senior body, one `COMMENT` review after confirmation |
| **`create-pr`** | Open a PR per repo convention (English Why>What body) + the matching Plane ticket |
| **`commit`** | Conventional commits, one logical layer at a time, no co-author/emoji |
| **`respond-reviews`** | Triage every bot + human PR comment, fix real issues, reply to all |
| **`fix-ci`** | Diagnose + fix a red FarmGate CI run |
| **`release`** | Cut a release (version bump + notes) |

The **loop itself is not here.** Worktree, draft PR, CI watch, review rounds, the human merge gate
and teardown belong to the Techcoop `ship-loop` / `ship-ready` / `done` skills (the team standard,
`techcoop-claude-plugins`). `ship-gates` is what that loop calls for a FarmGate change — it delegates the
deep checks to the agent roster (the **Code Reviewer** gates every diff, the **Migration Engineer** owns
migrations + the `-u` upgrade proof, the **Test Engineer** writes hermetic tests, the **Feature Lead**
slices cross-module work) and never merges.

> **Why only seven?** Skills that merely duplicated an agent (migration scaffolding, writing tests) or
> the team loop (a second ship loop) or were generic/personal (planning, translate, local-stack doctor,
> reporting commands) were dropped — one capability, one home. Their durable knowledge moved into
> `references/` (`migration-checklist.md`, `arch.md`, the test runbook in `odoo.md`). Reach for the **agent** when you need domain judgement; the skills
> are just the workflow around it.

```
Ship this.            # ship-loop runs; ship-gates fires before the PR opens
Review PR #1234.      # review-pr
```

---

## Install

### As a Claude Code plugin (recommended)

```bash
claude plugin marketplace add chile-it/farmgate-agents
claude plugin install farmgate-agents
```

The seventeen agents become available as subagent types in any session.

### Manual

```bash
./scripts/install.sh            # copies agents/ into ~/.claude/agents/
# or target a project:
./scripts/install.sh --project /path/to/tc-api
```

---

## Use

In a Claude Code session working on FarmGate:

```
Review this migration PR with the FarmGate Code Reviewer.
Scaffold a migration to backfill allocation sales_id — use the FarmGate Migration Engineer.
Why is this cancelled-SO allocation missing from the panel? Ask the CRM Analyst.
```

Claude picks the right agent from each `description`, or you name one explicitly.

---

## Quality & CI

Agents are prompts, and prompts silently regress — so this repo treats them like code.

```bash
python scripts/validate.py       # structure: frontmatter, unique names, JSON, references links
python evals/run_routing.py      # routing accuracy — does each task auto-pick the right agent?
python evals/run_correctness.py  # correctness — does the picked agent catch the planted footgun?
python scripts/check_drift.py --farmgate <tc-api>   # every cited addon + source path still exists
```

- **`evals/routing_cases.jsonl`** holds task→agent cases; `run_routing.py` replays what Claude
  does when it auto-selects (feeds the descriptions + task to a model) and scores accuracy.
  A description edit that breaks routing shows up as a dropped score.
- **`evals/correctness_cases.jsonl`** plants a known footgun (ORM in a migration, a live-vs-frozen
  panel "fix", a `100 − pct` inversion…) and asserts the agent's answer flags it — and doesn't
  endorse it. Catches a prompt edit that quietly weakens an invariant, which routing can't see.
- **`scripts/check_drift.py`** also resolves every cited source path and warns when a `~Nk lines`
  claim drifts beyond tolerance — so the numbers in the prompts can't silently rot.
- **CI** (`.github/workflows/ci.yml`) runs validation on every PR, and the routing + correctness
  evals when `ANTHROPIC_API_KEY` is configured as a repo secret.
- See `CONTRIBUTING.md` for the model strategy and how to add an agent without padding.

### Deterministic enforcement (hooks)

Agents advise; a hook enforces. Both fire as PostToolUse on every `Edit`/`Write`, regardless of
whether anyone remembered to invoke an agent:

- **`check_migration_safety.py`** — the deterministic subset of the code-reviewer's blocker
  checklist. Edit a file under `services/farmgate/` and it flags ORM in a migration (🔴 KeyError
  on the prod upgrade), a migration folder ≤ origin/main's version (🔴 Odoo skips it silently), a
  manifest bump with no paired `migrations/<version>/` folder (🔴), a test module that its
  `tests/__init__.py` never imports (🔴: Odoo never runs it), plus `flush_all()`, a test
  `@skip`, and Vietnamese in a `.py` (🟡). These pass CI (dump/fresh-install) and still break the
  prod upgrade — so they can't be left to an opt-in review.
- **`check_slack_channel_passthrough.py`** — backs the Slack-card engineer: edit a
  `notify_channels.xml` or the prod compose and it warns if a Slack channel's
  `FARMGATE_SLACK_CHANNEL_ID_<CODE>` / `FARMGATE_SLACK_WEBHOOK_URL_<CODE>` passthrough is missing
  from the `x-odoo-env` anchor — the silent-failure that drops a card with no error.
- **`log_agent_usage.py`** (PreToolUse on `Task`) — records which FarmGate agent each session
  dispatches, to `~/.claude/farmgate-agents-usage.log`. A roster is only worth its upkeep if it
  is used; this makes adoption measurable instead of assumed.

These run on install via the plugin, or standalone for CI/manual use:

```bash
python hooks/check_migration_safety.py --check <farmgate-service-root>
python hooks/check_slack_channel_passthrough.py --check <farmgate-service-root>
python hooks/log_agent_usage.py --report      # usage per agent; 0-dispatch agents = debt to cut
```

## Scope note

These agents encode FarmGate business-domain knowledge (approval flow, credit scoring,
financial formulas). Keep the repo private unless the domain specifics are abstracted out.
The generic Odoo engineering rules in `references/odoo.md` are safe to share.

## License

MIT
