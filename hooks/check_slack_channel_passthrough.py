#!/usr/bin/env python3
"""PostToolUse hook — catch the FarmGate Slack channel silent-failure.

A `notify.channel` with `provider = slack_bot` needs `FARMGATE_SLACK_CHANNEL_ID_<CODE>`
declared in `docker-compose.prod.yml`'s `x-odoo-env` anchor, or the card fails silently in
the outbox (no error, no card). `provider = slack` (webhook) needs
`FARMGATE_SLACK_WEBHOOK_URL_<CODE>`. The env-var suffix is the channel `code`, upper-cased
with every non-`[A-Z0-9]` turned into `_`.

This is the FarmGate Slack-card engineer's #1 gotcha, enforced deterministically: when you
edit a `notify_channels.xml` or the prod compose, it checks every Slack channel's passthrough
env var is declared, and warns about any that isn't.

Modes:
  (stdin)                 Claude Code PostToolUse hook — reads the payload from stdin.
  --check <service-root>  Manual/CI — scan a farmgate service dir; exit 1 if any gap.

A hook bug must never block editing: in stdin mode any unexpected error exits 0.
"""
from __future__ import annotations

import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

# provider -> the env-var prefix that channel's routing must be declared under
PROVIDER_ENV = {
    "slack_bot": "FARMGATE_SLACK_CHANNEL_ID",
    "slack": "FARMGATE_SLACK_WEBHOOK_URL",
}
TRIGGER_FILES = {"notify_channels.xml", "docker-compose.prod.yml"}


def code_suffix(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "_", (code or "").upper())


def find_service_root(start: Path) -> Path | None:
    """Walk up until a directory contains docker-compose.prod.yml."""
    for d in [start, *start.parents]:
        if (d / "docker-compose.prod.yml").is_file():
            return d
    return None


def collect_channels(root: Path):
    """Yield (code, provider, file) for every notify.channel record."""
    for xml in (root / "salefarmgate").glob("*/data/notify_channels.xml"):
        tree = ET.parse(xml)
        for rec in tree.iter("record"):
            if rec.get("model") != "notify.channel":
                continue
            fields = {f.get("name"): (f.text or "").strip() for f in rec.findall("field")}
            code = fields.get("code", "")
            provider = fields.get("provider", "")
            if code:
                yield code, provider, xml


def collect_declared(compose: Path) -> set[str]:
    """Env-var keys declared in the compose file (the x-odoo-env anchor)."""
    declared = set()
    pat = re.compile(r"^\s*(FARMGATE_SLACK_(?:CHANNEL_ID|WEBHOOK_URL)_\w+)\s*:")
    in_anchor = False
    for line in compose.read_text(encoding="utf-8").splitlines():
        if re.match(r"^x-odoo-env\s*:", line):
            in_anchor = True
            continue
        if in_anchor and line.strip() and not line[0].isspace() and not line.startswith("#"):
            break
        if in_anchor:
            m = pat.match(line)
            if m:
                declared.add(m.group(1))
    return declared


def find_gaps(root: Path):
    """Return a list of (code, provider, expected_env) for undeclared Slack channels."""
    compose = root / "docker-compose.prod.yml"
    declared = collect_declared(compose)
    gaps = []
    for code, provider, _ in collect_channels(root):
        prefix = PROVIDER_ENV.get(provider)
        if not prefix:
            continue  # non-Slack channel: no passthrough to check
        expected = f"{prefix}_{code_suffix(code)}"
        if expected not in declared:
            gaps.append((code, provider, expected))
    return gaps


def report(gaps) -> str:
    lines = [
        "⚠ FarmGate Slack channel passthrough — these channels will FAIL SILENTLY "
        "(no card, no error) because their env var is not declared in "
        "docker-compose.prod.yml (x-odoo-env anchor):",
    ]
    for code, provider, env in gaps:
        lines.append(f"  - channel '{code}' ({provider}) → add `{env}: ${{{env}:-}}`")
    return "\n".join(lines)


def run_stdin() -> int:
    try:
        payload = json.load(sys.stdin)
        fp = payload.get("tool_input", {}).get("file_path", "")
        if not fp or Path(fp).name not in TRIGGER_FILES:
            return 0
        root = find_service_root(Path(fp).resolve().parent)
        if not root:
            return 0
        gaps = find_gaps(root)
        if gaps:
            print(report(gaps), file=sys.stderr)
            return 2  # surface the warning to Claude; the edit already applied
        return 0
    except Exception:
        return 0  # never block editing on a hook bug


def run_check(root_arg: str) -> int:
    root = Path(root_arg).resolve()
    if not (root / "docker-compose.prod.yml").is_file():
        print(f"no docker-compose.prod.yml under {root}", file=sys.stderr)
        return 2
    try:
        gaps = find_gaps(root)
    except (OSError, ET.ParseError) as exc:
        print(f"Cannot check Slack passthrough: {exc}", file=sys.stderr)
        return 2
    if gaps:
        print(report(gaps))
        return 1
    n = sum(1 for _ in collect_channels(root))
    print(f"OK: all Slack channels ({n} notify.channel records) are declared in compose")
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--check":
        sys.exit(run_check(sys.argv[2]))
    sys.exit(run_stdin())
