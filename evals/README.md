# Evals

Two harnesses, two different regressions:

- **Routing** (`run_routing.py`) — is the *right agent picked*? Tests the `description`s.
- **Correctness** (`run_correctness.py`) — does the picked agent *do the right thing*? Tests
  the agent body + the references it cites, by planting a known footgun and checking the answer.

Both pick a backend in the same order: the `claude` CLI (your Claude Code auth, zero config),
else the `anthropic` SDK via `ANTHROPIC_API_KEY` (CI). Both gate CI at 85%, and every `critical: true` case must pass independently.
CI runs on PRs and pushes to main; without a model key, offline tests still run on Linux and macOS.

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
   slug (filename stem), or `none` when no FarmGate agent should fire. A list of slugs
   requests an exact, unordered minimal team; financial-change cases require the domain analyst
   and code reviewer. The expected list is never included in the model prompt.
2. The harness feeds **only the agent names + descriptions** (exactly what Claude sees when it
   auto-selects a subagent) plus the task to the model. It asks for one slug for single-agent cases or a JSON
   list for team cases. Unknown agents, duplicates and ambiguous prose are rejected.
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

## Interpreting results

Historical accuracy is not evidence for a changed roster or harness. Record the model, repeat
count and current JSONL answers for each run. A three-way tie fails rather than selecting the
first vote. Use `--case <substring>` for focused diagnosis and `--output <path.jsonl>` to retain
raw answers and verdicts. A focused pass is not a full-suite pass.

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
shared prompt sources. This is a prompt-level eval, not a native Claude Code dispatch or
a proof of tool permissions, database behaviour or production correctness. A weakened invariant
can reduce the score. Because the backend is a live model, keep `must_flag` lenient (alternations on concepts,
not exact wording) so the gate tracks *meaning*, not phrasing.

```bash
python run_correctness.py                  # pinned model, threshold 85%
python run_correctness.py --threshold 1.0  # stricter
python run_correctness.py --model <id>     # pin a different model
```

## Financial oracle cases

An optional `oracle` object specifies `status` and `expected_value`. The harness asks for a
structured response without revealing the expected answer. A non-derivable scenario must return
`needs_user_oracle`, a null expected value, and a question requesting the user's expected amount.
A control case supplies a complete business rule and expects its derived negative balance; this
catches both clamping and a model that refuses every question indiscriminately.

These checks cover missing commission attribution, partial split, FX, offset-only funding,
self-recompute, plan-time escalation, and the unavailable-user fallback. They are all critical:
a high aggregate score cannot hide an oracle failure. Structure plus question checks still do
not prove every sentence semantically correct; inspect retained answers for unsupported claims.

```bash
python evals/run_correctness.py --case 'money oracle' --output correctness-results.jsonl
python evals/run_routing.py --case 'money formula' --output routing-results.jsonl
python -m unittest discover -s tests -v
```

CLI evals run without tools, local settings, MCP servers or persisted sessions in a temporary
directory. Transport errors, empty answers and SDK truncation fail the run; they are not scored
as agent reasoning failures. No eval executes its planted migration or touches a database.

## Lead-catch analysis

What reviewers caught on real merged PRs, mapped to the gate that should have caught it. It is
analysis of history, not a pass/fail gate.

```bash
python evals/collect_lead_catch.py                 # gh: review text of merged FarmGate PRs → ~/.cache (not in git)
python evals/classify_lead_catch.py                # model tags each finding → evals/lead_catch_findings.jsonl
python evals/classify_lead_catch.py --report       # distribution by category and reviewer
```

Categories follow `skills/ship-gates`: `test-weak` (Gate 1.3), `code-rule` (1.4), `sibling-consumer`
(1.5 and 3), `upgrade-data` (2), `money-oracle` (4), `blast-rollback` (5), `alignment`
(design-loop), `evidence-process`, `nit`, `other`. Categories are assigned by a model from the
review text and were only spot-checked by reading samples; treat shares as approximate. The raw
review text stays out of git; the committed findings file holds one short summary per finding.

## Lead-catch replay

Does a gated review recall more of what the first human review caught than a generic one? For 12
merged PRs the diff is rebuilt as it stood when the first human review landed. A `plain` reviewer
and a `gates` reviewer (the ship-gates rules plus the stored-field audit, applied inline) read it in
a checkout of that commit; a judge marks each human finding caught, partial or missed.

```bash
python evals/replay_lead_catch.py select    # pick PRs, rebuild first-round diff and findings
python evals/replay_lead_catch.py run       # both reviewers, 3 PRs at a time (~12 min)
python evals/replay_lead_catch.py judge     # verdicts → evals/replay_results.json, prints the report
```

Four independent reviewer runs on the same 12 PRs and 42 first-round findings (opus medium), plus two
extra judge passes over the first run (`python evals/replay_lead_catch.py compare` prints this):

| | plain | gates |
|---|---|---|
| recall per run | 61%, 57%, 54%, 52% | 65%, 64%, 64%, 61% |
| mean (range) | 56% (52 to 61) | 64% (61 to 65) |
| judge re-pass on run 1 | 58%, 57% | 68%, 65% |

Gates were ahead in all four runs (+5, +7, +11, +8 points). Judge noise is about 3 points, smaller
than the spread between reviewer runs (9 points for plain). By category: `test-weak` is clearly
better with gates (81 to 94% vs 50 to 75%) and `code-rule` is equal or better (29 to 50% vs 21 to
29%); `sibling-consumer`, `upgrade-data` and `money-oracle` overlap, so no uplift there. The first
run's apparent drop in those categories was noise. Gates raise findings per PR from about 9.5 to
14; whether the extra findings are correct is not measured. The judge is a model and was not
checked by hand, the plain reviewer is a strong baseline (same model, can read the repo), and 42
findings from 12 PRs is a small sample.
