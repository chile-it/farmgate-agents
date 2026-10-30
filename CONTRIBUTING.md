# Contributing a FarmGate agent

Keep the roster consistent. An agent earns its place only if it has **real domain depth**
and covers a **distinct area** someone actually asks about. Don't add an agent for a 30-line
glue module — the role agents (reviewer / migration / test) already cover every addon.

## The two layers

- **Role agents** are cross-module (code review, migrations, tests). They apply to all addons.
- **Domain agents** own one business area (one or a few related addons).

Before adding a domain agent, ask: is there a 50-line module and a one-paragraph description,
or is there genuine non-obvious logic (invariants, gotchas, frozen-vs-live, snapshots)? Only
the latter deserves a file. If in doubt, extend `references/` instead.

## File shape

Every agent is one markdown file in `agents/` with this frontmatter:

```markdown
---
name: FarmGate <Area> Analyst
description: One sentence stating the addon(s) and the exact triggers — "Use when a task
  touches <models/concepts>." The router picks the agent from this text, so be specific.
color: <any>
emoji: <one>
tools: Read, Grep, Glob, Bash          # analysts + reviewer: read-only. Engineers add: Write, Edit
model: opus                            # opus for hard reasoning; sonnet for the rest
---
```

Then the body, in this order:

1. **One-line identity** — what you own, which addon(s), the line "Read `references/farmgate.md`
   first."
2. **Model map** — a small table: model → purpose. The 5–8 that matter, not every model.
3. **Invariants that trip people up** — the heart of the file. Each bullet = a non-obvious
   rule + why it bites (frozen-vs-live, create-time snapshot, computed-field trap, cascade,
   known-wrong formula). This is what a generic LLM can't know.
4. **How you answer** — decision heuristics: "symptom → likely cause", when to coordinate
   with another analyst, what never to do.

## Rules

- **Cite `references/`, don't re-embed.** Project-wide rules live in `references/farmgate.md`
  + `references/odoo.md`; terms live in `references/glossary.md`. Repeating them invites drift.
- **English only** (repo-wide rule). Vietnamese terms belong in the glossary, defined once.
- **Extract from source, don't guess.** For an area you don't know deeply, read the module
  first (grep classes / `_inherit` / `@api.depends` / `@api.constrains` / inline comments).
  A guessed agent is a prompt dump — worse than no agent.
- **Name**: `farmgate-<area>-analyst.md` for domain, `farmgate-<role>.md` for role agents.

## Tools & model strategy

Every agent **declares its tool surface and model tier** in frontmatter — scoped, not inherited.

- **`tools:`** — advisory agents (every analyst + the code reviewer) are **read-only**
  (`Read, Grep, Glob, Bash`): their job is to reason and report, so they must not edit files or mutate databases. Bash can write, so this is an explicit
  behavioural restriction, not a tool sandbox; see `references/farmgate.md`. Agents that produce code (migration / test / Slack-card engineers)
  add `Write, Edit`. Grant the minimum that lets the agent do its job.
- **`model:`** — **Opus** for the hard-reasoning agents (code reviewer, migration engineer, OA
  analyst, CRM analyst, seam analyst, feature lead), where a missed invariant is expensive.
  **Sonnet** for the rest — still capable, cheaper, faster. Pin `haiku` only for a genuinely
  mechanical agent, and say why in its file.

`validate.py` warns when an agent omits either, so the scoping stays explicit for new agents.

## Validate & eval before you open a PR

```bash
python scripts/validate.py                 # structure, references, eval data, version pairing
python -m unittest discover -s tests -v    # offline eval/drift/hook regression tests
python evals/run_routing.py                # routing accuracy (needs `claude` CLI or API key)
python evals/run_correctness.py            # does the agent catch its planted footgun?
python scripts/check_drift.py --farmgate <tc-api>   # addons + cited source paths still exist
```

Added or renamed an agent? Add a routing case to `evals/routing_cases.jsonl` so its auto-pick
is covered, and — if the agent guards a non-obvious invariant — a planted-bug case to
`evals/correctness_cases.jsonl`. CI runs `validate.py` and offline regression tests on PRs and main pushes, and both evals when
`ANTHROPIC_API_KEY` is set.

## After adding

1. Add a row to the roster table in `README.md` (right layer) and the tree.
2. Add a routing case for it in `evals/routing_cases.jsonl` (and a correctness case if it guards
   an invariant).
3. Update the count/description in `.claude-plugin/marketplace.json`.
4. Bump `version` in `.claude-plugin/plugin.json` and add a `CHANGELOG.md` entry.
