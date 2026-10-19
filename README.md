# 🌾 FarmGate Agents

> Specialized Claude Code subagents for the **FarmGate** (Odoo 16) service in `tc-api`.
> Each agent is an expert in one slice of the codebase and shares a single `references/`
> context, so project invariants are written once and never drift.

Inspired by [agency-agents](https://github.com/msitarzewski/agency-agents) and structured
after the Techcoop `ship-loop` skill: shared references, explicit ask-gates, and strict
output contracts — not free-form prompt dumps.

---

## The roster

| Agent | Use it for |
|---|---|
| 👁️ **FarmGate Code Reviewer** | Review any PR/diff under `services/farmgate/` — catches the bugs CI can't (prod-upgrade aborts, ORM-in-migration, flush scope, non-hermetic tests) |
| 🗃️ **FarmGate Migration Engineer** | Scaffold/review Odoo 16 migrations — version collisions, manifest pairing, raw-SQL-only, park migrations, upgrade-safety proof |
| 🧪 **FarmGate Test Engineer** | Write/fix hermetic tests — self-seeded data, the OA freeze patch, stored-compute flush order, the no-`@skip` rule |
| ⚖️ **FarmGate OA Analyst** | Reason about the Order-Approval flow — lane routing, seat fan-out, scoring/freeze, veto/refuse/return semantics |
| 📊 **FarmGate CRM Analyst** | Navigate the `crm.lead` monolith + financial panels — GP credit, AR/AP aging, cashflow, allocations |
| 💬 **FarmGate Slack Card Engineer** | Build/debug Slack approval cards + outbox — channel-id passthrough, seat fan-out, silent-failure modes |

All six read `references/farmgate.md` (project context) and the relevant parts of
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
│   ├── farmgate-oa-analyst.md
│   ├── farmgate-crm-analyst.md
│   └── farmgate-slack-card-engineer.md
├── references/
│   ├── farmgate.md                # project context, ask-gates, hard rules
│   └── odoo.md                    # generic Odoo 16 migration/flush/test patterns
├── scripts/install.sh
└── .claude-plugin/                # installable as a Claude Code plugin
```

---

## Install

### As a Claude Code plugin (recommended)

```bash
claude plugin marketplace add chile-it/farmgate-agents
claude plugin install farmgate-agents
```

The six agents become available as subagent types in any session.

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

## Scope note

These agents encode FarmGate business-domain knowledge (approval flow, credit scoring,
financial formulas). Keep the repo private unless the domain specifics are abstracted out.
The generic Odoo engineering rules in `references/odoo.md` are safe to share.

## License

MIT
