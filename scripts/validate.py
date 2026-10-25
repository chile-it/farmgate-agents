#!/usr/bin/env python3
"""Structural validation for the FarmGate agent plugin.

Treats the plugin like code: every PR should pass this before merge. Catches the
silent breakers — a missing/duplicate agent name, malformed JSON, a dangling
references/ link, an agent that stopped citing the shared context (drift risk).

Usage:  python scripts/validate.py   (exits non-zero on any error)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / "agents"
REFS = ROOT / "references"

errors: list[str] = []
warnings: list[str] = []


def err(m: str) -> None:
    errors.append(m)


def warn(m: str) -> None:
    warnings.append(m)


def frontmatter(text: str) -> dict[str, str]:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    if not m:
        return {}
    fields = {}
    for line in m.group(1).splitlines():
        km = re.match(r"^([a-zA-Z_]+):\s*(.*)$", line)
        if km:
            fields[km.group(1)] = km.group(2).strip()
    return fields


def check_agents() -> None:
    seen_names: dict[str, str] = {}
    files = sorted(AGENTS.glob("*.md"))
    if not files:
        err("no agent files in agents/")
    for md in files:
        text = md.read_text(encoding="utf-8")
        fm = frontmatter(text)
        if not fm:
            err(f"{md.name}: missing or malformed frontmatter")
            continue
        name = fm.get("name", "")
        desc = fm.get("description", "")
        if not name:
            err(f"{md.name}: frontmatter missing `name`")
        if not desc:
            err(f"{md.name}: frontmatter missing `description`")
        elif len(desc) < 40:
            warn(f"{md.name}: description is very short ({len(desc)} chars) — weak routing")
        elif not re.search(r"use (when|whenever|this|for)\b", desc.lower()):
            warn(f"{md.name}: description has no 'Use when/for…' trigger — weak routing")
        if name in seen_names:
            err(f"{md.name}: duplicate name '{name}' (also in {seen_names[name]})")
        seen_names[name] = md.name
        # scoped prompts: every agent declares its tool surface + model tier
        if "tools" not in fm:
            warn(f"{md.name}: no `tools:` — declare the tool surface (read-only vs Write/Edit)")
        if "model" not in fm:
            warn(f"{md.name}: no `model:` — pin a tier (opus for hard reasoning, else sonnet)")
        # cite-don't-embed: every agent should reference the shared context
        if "references/" not in text:
            warn(f"{md.name}: does not cite references/ — risk of context drift")
        # dangling references/ links
        for ref in re.findall(r"references/([a-z_]+\.md)", text):
            if not (REFS / ref).exists():
                err(f"{md.name}: cites references/{ref} which does not exist")


def check_json() -> None:
    for rel, required in [
        (".claude-plugin/plugin.json", ["name", "version", "description", "agents"]),
        (".claude-plugin/marketplace.json", ["name", "plugins"]),
    ]:
        p = ROOT / rel
        if not p.exists():
            err(f"missing {rel}")
            continue
        try:
            data = json.loads(p.read_text())
        except json.JSONDecodeError as e:
            err(f"{rel}: invalid JSON — {e}")
            continue
        for key in required:
            if key not in data:
                err(f"{rel}: missing key '{key}'")


def check_refs() -> None:
    for ref in ["farmgate.md", "odoo.md", "glossary.md"]:
        if not (REFS / ref).exists():
            err(f"references/{ref} is missing")


def check_hooks() -> None:
    hooks_json = ROOT / "hooks" / "hooks.json"
    if not hooks_json.exists():
        return  # hooks are optional
    try:
        data = json.loads(hooks_json.read_text())
    except json.JSONDecodeError as e:
        err(f"hooks/hooks.json: invalid JSON — {e}")
        return
    for groups in data.get("hooks", {}).values():
        for group in groups:
            for hook in group.get("hooks", []):
                cmd = hook.get("command", "")
                m = re.search(r"\$\{CLAUDE_PLUGIN_ROOT\}/(\S+)", cmd)
                if m and not (ROOT / m.group(1)).exists():
                    err(f"hooks.json references missing script: {m.group(1)}")


def main() -> int:
    check_agents()
    check_json()
    check_refs()
    check_hooks()
    for w in warnings:
        print(f"⚠ {w}")
    for e in errors:
        print(f"✗ {e}")
    n_agents = len(list(AGENTS.glob("*.md")))
    if errors:
        print(f"\nFAIL: {len(errors)} error(s), {len(warnings)} warning(s)")
        return 1
    print(f"\nOK: {n_agents} agents, {len(warnings)} warning(s), 0 errors")
    return 0


if __name__ == "__main__":
    sys.exit(main())
