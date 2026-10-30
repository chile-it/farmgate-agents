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
import shlex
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
        (".claude-plugin/plugin.json", ["name", "version", "description"]),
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
                tokens = shlex.split(cmd)
                m = next((re.fullmatch(r"\$\{CLAUDE_PLUGIN_ROOT\}/(.+)", token)
                          for token in tokens if token.startswith("${CLAUDE_PLUGIN_ROOT}/")), None)
                if m and not (ROOT / m.group(1)).exists():
                    err(f"hooks.json references missing script: {m.group(1)}")


def check_documents() -> None:
    documents = [*AGENTS.glob("*.md"), *(ROOT / "skills").glob("*/SKILL.md"), *REFS.glob("*.md")]
    for md in documents:
        text = md.read_text(encoding="utf-8")
        for ref in re.findall(r"references/([a-z_-]+\.md)", text):
            if not (REFS / ref).is_file():
                err(f"{md.relative_to(ROOT)}: missing references/{ref}")
        if md.is_relative_to(AGENTS) or md.is_relative_to(ROOT / "skills"):
            if re.search(r"\bPR #\d+|\bFARMGATE-\d+|\[\[|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", text):
                err(f"{md.relative_to(ROOT)}: personal/case-specific identifier or unresolved wiki link")
            if re.search(r"money|compute|credit|commission|outstanding|settlement|\bFX\b", text, re.I):
                if "references/farmgate.md` → Money/compute axioms" not in text:
                    err(f"{md.relative_to(ROOT)}: missing shared Money/compute axioms citation")
    try:
        manifest = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
        version = manifest.get("version") if isinstance(manifest, dict) else None
    except (OSError, ValueError):
        return  # check_json reports the manifest error.
    latest = re.search(r"^## \[([^]]+)\]", (ROOT / "CHANGELOG.md").read_text(), re.M)
    if not latest or latest.group(1) != version:
        err("plugin version must match the newest CHANGELOG entry")


def check_evals() -> None:
    slugs = {p.stem for p in AGENTS.glob("*.md")}
    for kind in ("routing", "correctness"):
        path = ROOT / "evals" / f"{kind}_cases.jsonl"
        seen = set()
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if not line.strip():
                continue
            try:
                case = json.loads(line)
                if not isinstance(case, dict):
                    raise ValueError("case must be an object")
                label = case["task" if kind == "routing" else "name"]
                if not isinstance(label, str) or not label or label in seen:
                    raise ValueError("empty or duplicate label")
                seen.add(label)
                if "critical" in case and not isinstance(case["critical"], bool):
                    raise ValueError("critical must be boolean")
                if kind == "routing":
                    expected = case["expected"]
                    expected = expected if isinstance(expected, list) else [expected]
                    if len(expected) != len(set(expected)) or any(x not in slugs | {"none"} for x in expected):
                        raise ValueError("unknown or duplicate expected agent")
                else:
                    if case["agent"] not in slugs or not isinstance(case["input"], str):
                        raise ValueError("unknown agent or invalid input")
                    for pattern in case.get("must_flag", []) + case.get("must_not", []):
                        re.compile(pattern)
                    if "oracle" in case:
                        oracle = case["oracle"]
                        if oracle["status"] not in {"derived", "needs_user_oracle"}:
                            raise ValueError("unknown oracle status")
                        value = oracle["expected_value"]
                        if oracle["status"] == "needs_user_oracle" and value is not None:
                            raise ValueError("missing oracle must have null expected value")
                        if oracle["status"] == "derived" and (type(value) not in (int, float)):
                            raise ValueError("derived oracle must have numeric expected value")
                    elif not case.get("must_flag"):
                        raise ValueError("case has no positive assertion")
            except (ValueError, TypeError, KeyError, re.error) as exc:
                err(f"{path.name}:{number}: {exc}")


def main() -> int:
    check_agents()
    check_json()
    check_refs()
    check_hooks()
    check_documents()
    check_evals()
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
