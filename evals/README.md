# Evals

Two harnesses, two different regressions:

- **Routing** (`run_routing.py`) — is the *right agent picked*? Tests the `description`s.
- **Correctness** (`run_correctness.py`) — does the picked agent *do the right thing*? Tests
  the agent body + the references it cites, by planting a known footgun and checking the answer.

Both pick a backend in the same order: the `claude` CLI (your Claude Code auth, zero config),
else the `anthropic` SDK via `ANTHROPIC_API_KEY` (CI). Both gate CI at 85%.

---

## Routing evals

Agents are selected by their `description`. This measures how reliably a task auto-picks the
right agent — so a description edit that quietly breaks routing shows up as a dropped score.

## Run

```bash
python run_routing.py                      # 3× majority vote, pinned model, threshold 85%
python run_routing.py --repeat 1           # faster, noisier (single call per case)
python run_routing.py --threshold 0.9      # stricter gate
python run_routing.py --model <id>         # pin a different model
```

Backend, first available: the `claude` CLI (uses your Claude Code auth, zero config), else
the `anthropic` SDK via `ANTHROPIC_API_KEY` (used in CI).

## How it works

1. `routing_cases.jsonl` — labelled ground truth: `{task, expected}`. `expected` is the agent
   slug (filename stem), or `none` when no FarmGate agent should fire.
2. The harness feeds **only the agent names + descriptions** (exactly what Claude sees when it
   auto-selects a subagent) plus the task to the model, and asks for the single best slug.
3. Prediction ≠ label = a misroute. Read the misroute list and classify:
   - **gap** — task clearly belongs to X but X wasn't picked → X's description lacks a keyword.
   - **overlap** — two agents share a concept → sharpen the distinguishing one.
   - **ambiguous label** — the label itself is debatable (leave it; don't overfit).

## Reliability

Three things make the number trustworthy (learned the hard way — an early run swung 86%→79%
on near-identical input):

- **Robust parsing** — accepts the model dropping the `farmgate-` prefix.
- **Majority vote** (`--repeat 3`) — LLM routing is non-deterministic; one call is noise.
- **Pinned model** — runs stay comparable.

## Current state

**~93%** at threshold 85%. The misses are inherent cross-domain overlaps (a payment field shown
on another panel; an allocation field touched by two areas; a *permission* question about a
partner field). Chasing them to 100% would overfit the test rather than improve real routing —
so we stop here and keep the cases as a watch list.

---

## Correctness evals

Routing proves the right agent is *picked*; this proves the picked agent *catches what it
promises to*. Each case in `correctness_cases.jsonl` plants a known FarmGate footgun and checks
the agent's answer:

```json
{"name": "...", "agent": "<slug>", "input": "<planted change/question>",
 "must_flag": ["regex", ...], "must_not": ["regex", ...]}
```

- `must_flag` — ALL must appear in the answer (case-insensitive). The signal it *caught* the bug.
- `must_not` — NONE may appear. Catches an agent that *endorses* the anti-pattern (e.g. an OA
  analyst agreeing to read the panel live instead of defending the frozen snapshot).

The harness reconstructs each agent from its real prompt body + the `references/` it cites — the
same context it runs with in production — so a prompt edit that weakens an invariant drops the
score. Because the backend is a live model, keep `must_flag` lenient (alternations on concepts,
not exact wording) so the gate tracks *meaning*, not phrasing.

```bash
python run_correctness.py                  # pinned model, threshold 85%
python run_correctness.py --threshold 1.0  # stricter
python run_correctness.py --model <id>     # pin a different model
```
