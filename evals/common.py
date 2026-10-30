"""Shared model transport and result handling for prompt-only evals."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def call_claude_cli(prompt: str, model: str | None) -> str:
    # A planted task must never execute tools or inherit local project instructions.
    cmd = ["claude", "-p", "--tools", "", "--disable-slash-commands",
           "--setting-sources", "", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
           "--no-session-persistence", "--system-prompt", "Answer the supplied evaluation prompt only."]
    if model:
        cmd += ["--model", model]
    with tempfile.TemporaryDirectory(prefix="farmgate-eval-") as cwd:
        out = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                             timeout=240, cwd=cwd, check=True)
    if not out.stdout.strip():
        raise RuntimeError("Model backend returned an empty answer")
    return out.stdout.strip()


def call_sdk(prompt: str, model: str | None) -> str:
    import anthropic

    resp = anthropic.Anthropic().messages.create(
        model=model or "claude-sonnet-4-6", max_tokens=2048,
        messages=[{"role": "user", "content": prompt}],
    )
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("Model answer was truncated")
    answer = "".join(b.text for b in resp.content if b.type == "text").strip()
    if not answer:
        raise RuntimeError("Model backend returned an empty answer")
    return answer


def pick_backend():
    if shutil.which("claude"):
        return call_claude_cli, "claude CLI"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return call_sdk, "anthropic SDK"
    raise RuntimeError("No backend: install claude or set ANTHROPIC_API_KEY")


def parse_json(answer: str):
    text = answer.strip()
    if text.startswith("```json\n") and text.endswith("```"):
        text = text[len("```json\n"):-3].strip()
    return json.loads(text)


def passed_gate(results: list[dict], threshold: float) -> bool:
    return bool(results) and all(r["ok"] for r in results if r.get("critical")) and (
        sum(r["ok"] for r in results) / len(results) >= threshold
    )


def write_results(path: str | None, results: list[dict]) -> None:
    if path:
        Path(path).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results))
