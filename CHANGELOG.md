# Changelog

All notable changes to `farmgate-agents`. Versions track the plugin, not the
FarmGate app — each entry notes roughly which FarmGate knowledge snapshot it reflects.

## [0.4.0]

Deterministic enforcement — the first hook, backing the Slack-card engineer agent.

- **`hooks/check_slack_channel_passthrough.py`** + `hooks/hooks.json`: a PostToolUse hook
  that fires when you edit a `notify_channels.xml` or `docker-compose.prod.yml` and warns
  when a `notify.channel` (`slack_bot` → `FARMGATE_SLACK_CHANNEL_ID_<CODE>`, `slack` →
  `FARMGATE_SLACK_WEBHOOK_URL_<CODE>`) has no matching passthrough env in the compose
  `x-odoo-env` anchor — the silent-failure that produces no card and no error. Also runs
  standalone: `--check <farmgate-service-root>` (exit 1 on gaps) for manual/CI use.
- `plugin.json`: registers the hook; validation covers hooks.json + the script.

## [0.3.0]

Quality & tooling — turn the roster from a prompt collection into a tested system.

- **Routing eval** (`evals/`): `routing_cases.jsonl` (~42 task→agent cases) +
  `run_routing.py` — measures auto-pick accuracy via `claude -p` or the anthropic SDK.
- **Structural validation** (`scripts/validate.py`): frontmatter (name/description,
  uniqueness, routing trigger), JSON manifests, dangling `references/` links,
  cite-don't-embed drift guard.
- **Drift check** (`scripts/check_drift.py`): verifies every addon an agent cites still
  exists in a tc-api checkout.
- **CI** (`.github/workflows/ci.yml`): runs validation on every PR; routing eval when
  `ANTHROPIC_API_KEY` is configured.
- `CONTRIBUTING.md`: added the model/effort strategy.
- **`install.sh` now stamps absolute `references/` paths** into the copied agents so
  clone + install resolves the shared context regardless of the session's working
  directory (source files stay relative, so install is repeatable).
- Routing eval hardened: robust slug parsing (handles the dropped `farmgate-` prefix),
  3× majority vote, and a pinned model so runs are comparable.

## [0.2.0]

Full domain coverage (6 → 13 agents).

- Added domain agents: sales, buy, stock, product, farming, partner, RBAC.
- Stock, partner, product, farming knowledge extracted directly from module source.
- Added `references/glossary.md` (VN↔EN terms + model map), cited by all agents.
- Added `CONTRIBUTING.md`.

## [0.1.0]

Initial roster (6 agents).

- Role agents: code-reviewer, migration-engineer, test-engineer.
- Domain agents: OA analyst, CRM analyst, Slack card engineer.
- Shared `references/farmgate.md` + `references/odoo.md`.
- Installable as a Claude Code plugin or via `scripts/install.sh`.
