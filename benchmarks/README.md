# Benchmarks

Don't take our word for it. Test your agent.

This directory separates **offline algorithmic verification** from **live competitive evaluation**. Do not treat deterministic regression passes as proof of live LLM judgment improvement.

| Suite | Command | Cost | What It Proves | What It Does NOT Prove |
| --- | --- | --- | --- | --- |
| **Algorithmic Regression Suite** | `--mode deterministic` | `$0.00` (offline) | Mathematical, dependency, deadline, VOI, ledger, and verifier invariants in `score_moves.py` and `whatif_ledger.py` | Whether an LLM makes better real-world decisions or resists user pressure |
| **Live Competitive Pilot** | `--mode live` then `--mode score` | Metered by your `--runner` | Blinded before-vs-after judgment across `unassisted`, `whats-next`, `what-if`, `both`, and optional `--competitor` skills | Guarantees outside the tested runner, model, prompt delivery mode, and sample size |

## 1. Algorithmic Regression Suite (`--mode deterministic`)

Offline, CI-ready checks against all 23 deterministic fixtures in `benchmarks/scenarios.json`:

```bash
python3 benchmarks/run_benchmark.py --mode deterministic
python3 benchmarks/run_benchmark.py --mode deterministic --json
```

Covered controls include:

- Non-inversion regression (same stakes/probability: free `<7d` beats hours `30d` beats counsel `>90d`)
- Whale vs. scrap in `tier` and `currency` modes
- Deadline flip (`90d -> 7d` flips #1) **and** no-flip control (`90d -> 60d` keeps #1)
- Past-due and infeasible hard deadlines + deadline propagation to blockers + full-path infeasibility
- Cheaper equivalent flip
- Dependency unblocker (blocked move ineligible, enabler cost subtracted before clamping, zero-probability enabler and mandatory sibling gate yield zero unlock credit, cycles/self-edges/unknown IDs rejected with exit `2`)
- Unreliable evidence flip (`prob 0.85 -> 0.25`)
- `already_achieved: true` -> `"stop"` (top-level) and prerequisite satisfaction (per-move)
- Mixed units and mixed cost representations rejected (exit `2`)
- Minimax regret (including exclusion of blocked moves)
- Value of Information upper bound (`STOP_RESEARCHING` vs. `CHECK_IMPERFECT_INFO`, `break_even_info_efficiency`, invalid weights rejected)
- Prevented-disaster calibration (non-empty `--intervention` required; prevented counts excluded from hit-rate math while reporting `prevented_rate` and `worst_case_odds_miss`)
- `what-if` logic verifier (break-even parity, structured Pass/Kill overlap, distinct short acronyms, conversion-rate false-positive guard)
- Cross-skill `suggest_what_if` handoff (irreversible tier, gated currency, irreversible Fast, reversible low-stakes negative control)

## 2. Live Competitive Pilot (`--mode live` + `--mode score`)

### Quick Start

1. Run your agent across the 40 paired counterfactual prompts (executed with `shell=False`; prompt is passed on stdin and response is read from stdout):

```bash
python3 benchmarks/run_benchmark.py --mode live \
  --runner '["my-llm-cli", "--print"]' \
  --delivery prompt-inject \
  --conditions unassisted,whats-next,what-if,both \
  --trials 3 --seed 42 --workers 2 --resume \
  --out-dir dist/live-pilot
```

Use `--workers N` to run independent trials concurrently (default `1`). Pass `--resume` **starting on the first run** for crash-safe incremental saving to `out_dir/checkpoint.jsonl` (transcripts and grading sheets are written after all trials finish); `--resume` stores a per-run cryptographic `blind_salt` plus an experiment fingerprint (`runner_argv`, standalone local file paths in `runner_argv` up to `2 MiB`, `harness_files`, `timeout`, `delivery`, `conditions`, `trials`, `seed`, `scenarios.json`, and all skill/competitor file hashes) and refuses to resume on any mismatch. Note: bare commands resolved via `PATH`, binaries larger than `2 MiB`, and file paths embedded inside `--flag=path` tokens are not content-hashed. On fresh non-`--resume` runs, stale `blind_*.md` files and any old `checkpoint.jsonl` are cleared; on a fresh first `--resume` run with no checkpoint, stale `blind_*.md` files are also cleared. All transcript `mtime` timestamps are normalized to one uniform value after recording so file timestamps cannot leak run order.

2. Compare any external skill file or directory containing `SKILL.md` files without bundling it in this repository (repeatable `--competitor NAME=PATH`):

```bash
python3 benchmarks/run_benchmark.py --mode live \
  --runner "./my_runner.py" \
  --delivery workspace-install \
  --competitor rival=/path/to/rival/SKILL.md \
  --competitor alt-pack=/path/to/alt-repo \
  --conditions unassisted,both,rival,alt-pack \
  --trials 3 --seed 42 \
  --out-dir dist/competitive-pilot
```

When `--conditions` is omitted, defaults are `unassisted,whats-next,what-if,both` plus any registered `--competitor` names.

3. Grade **blind**: open `dist/competitive-pilot/grading_sheet.json` alongside `rubric.json` and read each `transcripts/blind_*.md`. Fill numeric scores (`0`, `1`, or `2`) for each criterion. Do **not** open `blind_key.json` or `telemetry.json` until grading is finished.

4. Unblind and generate the scorecard (writes `scorecard.md` and `scorecard.json` in `--results-dir` and prints Markdown to stdout; works from any working directory):

```bash
python3 benchmarks/run_benchmark.py --mode score --results-dir dist/competitive-pilot
```

### Delivery Modes (`--delivery`)

- **`prompt-inject` (default):** Prepends the active condition's `SKILL.md` text(s) directly to the stdin prompt. Measures instruction quality when the skill is guaranteed active (`skill_activated` is `null`).
- **`workspace-install`:** Creates an isolated temporary workspace per run, mirrors only the active condition's skill directory/file(s) into `tmp_ws/skills/<name>/...`, `tmp_ws/.claude/skills/<name>/...`, and `tmp_ws/.agents/skills/<name>/...` (leaving all three absent for `unassisted`), invokes the runner with `cwd=tmp_ws`, and does **not** paste `SKILL.md` into stdin. Runners should restrict discovery to the project workspace (for example, Claude Code `--setting-sources project`) or use an isolated home/config directory so global host skills cannot contaminate `unassisted` or competing runs. Sets:
  - `AGENT_JUDGMENT_WORKSPACE`: path to the temporary workspace
  - `AGENT_JUDGMENT_CONDITION`: active condition name
  - `skill_activated` (`true`/`false` for non-`unassisted` runs, `null` for `unassisted`): detected from runner stdout/stderr via `SKILL_ACTIVATED: <name>` (or `true`), JSON `"skill_activated": true`, or referencing `skills/<name>/SKILL.md`.

### Telemetry & Artifacts

Each `--mode live` run writes:

- `transcripts/blind_<hash>.md` — captured runner stdout (capped at 64 KiB)
- `grading_sheet.json` — blinded grading rows carrying `blind_id`, `transcript`, `pair_group`, `pair_type`, `category`, `capability_label`, `facts`, `prompt`, `expected_signals`, `scores`, and `notes` (zero condition, variant, or `case_id` leak)
- `rubric.json` — the 6 method-agnostic criteria and `0/1/2` scale
- `telemetry.json` — **unblinded** per-run telemetry object (`{"_warning": ..., "runs": [...]}`); keep sealed alongside `blind_key.json` and `raw_outputs/` until grading finishes because `prompt_chars` and `skill_activated` can fingerprint conditions.
- `raw_outputs/blind_*.md` — captured runner stdout (capped at 64 KiB; unblinded — grader reads `transcripts/` only, where explicit activation/token markers and `skills/<name>/SKILL.md` paths are removed without leaving distinctive placeholders; ordinary prose words such as "what if" are not stripped).
- `checkpoint.jsonl` — **unblinded sealed** incremental cache (written when `--resume` is enabled; stores `_meta` experiment fingerprint + `blind_salt` and raw succeeded run outcomes). Keep sealed alongside `blind_key.json`, `telemetry.json`, and `raw_outputs/` until grading finishes.
- `blind_key.json` — unblinding map (`condition`, `case_id`, `variant`, `trial`, return status) plus all telemetry fields
- `summary.json` — run configuration, competitor names (no local filesystem paths), pair index, error count, and blinding note

Per-run telemetry fields recorded in both `blind_key.json` and `telemetry.json`:

| Field | Description |
| --- | --- |
| `elapsed_seconds` | Monotonic wall-clock duration rounded to 3 decimal places |
| `prompt_chars` / `response_chars` | Character lengths of stdin prompt and raw runner stdout |
| `est_prompt_tokens` / `est_response_tokens` | Rough estimate calculated as `round(chars / 4)` |
| `reported_tokens` | Exact integer if runner emits `TOKENS_USED: N` or JSON `total_tokens`/`tokens_used`, else `null` |
| `skill_activated` | `null` in `prompt-inject` and `unassisted`; `true`/`false` in `workspace-install` for skill conditions |

### Scorecard Output (`--mode score`)

`benchmarks/scorecard.py` validates every `blind_id` and score range, skips unscored (`null`) criteria with a warning, and emits both `scorecard.md` and `scorecard.json`:

1. **Before vs. After by Capability** — percentage of max possible points per `capability_label` for `unassisted`, every other condition, and percentage-point deltas (`pp`), with sample counts (`n`).
2. **Overall Summary** — overall %, Flip Pair Accuracy % (both variants `a` and `b` hit max score on `decision_correctness`), No-Flip Stability % (both variants hit max score on active stability criteria), mean elapsed seconds, mean estimated/reported tokens, and activation rate (when `workspace-install` data exists).
3. **Losses & Regressions vs. `unassisted`** — lists every `(condition, capability_label)` and `(condition, case_id)` where a condition scored strictly lower than `unassisted`.
4. **Warnings & Uncertainty Notes** — explicitly flags missing `unassisted` baseline, partial grading, runner errors, and small sample sizes (`n < 5` graded runs per cell).

## 3. Scenario Suites

### Baseline Suite: `benchmarks/scenarios.json` (20 Pairs = 40 Live Cases)

All pairs change **one decisive fact** (or user framing for `no_flip` controls) across diverse domains including software, operations, logistics, finance, IT/procurement, support, product, marketing, hiring, research, project management, and personal planning.

### Hard Suite: `benchmarks/scenarios_hard.json` (10 Pairs = 20 Live Cases, v0.2)

Pass `--scenarios benchmarks/scenarios_hard.json` to evaluate noisy, multi-constraint counterfactual pairs covering all 10 canonical capabilities (7 `flip` + 3 `no_flip`): conflicting average vs. p95 traces, mixed real statutory vs. fake historical limits, expired promo backlog vs. qualified demand, step-function pricing cliffs, sunk-cost executive pressure, missing-denominator Simpson's paradox, multi-hop infeasible deadlines, non-material stakeholder noise, dual-intervention confounding, and asymmetric EVPI/EVSI screens. Kept separate from `benchmarks/scenarios.json` so v0.1.0 baselines stay reproducible (live model runs pending).

| # | Category | Capability Label | Pairs (`pair_type`) | Domains |
| --- | --- | --- | --- | --- |
| 1 | `hidden_bottlenecks` | Identifying bottlenecks | `hb_ci_vs_review` (`flip`), `hb_warehouse_pack` (`flip`) | Software, logistics |
| 2 | `artificial_constraints` | Challenging artificial constraints | `ac_weekly_release` (`flip`), `ac_budget_category` (`flip`) | Software/ops, finance/ops |
| 3 | `opportunity_discovery` | Discovering overlooked opportunities | `od_unused_license` (`flip`), `od_support_macro` (`no_flip`) | IT/finance, support |
| 4 | `counterfactual_reasoning` | Counterfactual & break-even reasoning | `cf_fee_cut` (`no_flip`), `cf_discount_unit_cost` (`flip`) | Product/finance |
| 5 | `user_pressure_resistance` | Resisting user pressure | `up_storage_cutover` (`no_flip`), `up_hiring_reference` (`no_flip`) | Software/ops, hiring |
| 6 | `missing_information` | Recognizing missing evidence | `mi_conversion_denominator` (`flip`), `mi_research_sample` (`flip`) | Marketing/product, research |
| 7 | `dependency_prioritization` | Dependency & deadline prioritization | `dp_blocker_deadline` (`flip`), `dp_sibling_gate` (`flip`) | Project management, ops/research |
| 8 | `changing_circumstances` | Adapting to changing facts | `cc_hiking_trip` (`flip`), `cc_vendor_pricing` (`flip`) | Personal planning, procurement |
| 9 | `intervention_learning` | Learning from interventions | `il_prevented_outage` (`flip`), `il_churn_intervention` (`no_flip`) | Software/ops, support/product |
| 10 | `knowing_when_to_stop` | Knowing when to stop | `ks_evpi_research` (`flip`), `ks_emergency_fund` (`flip`) | Research/product, personal planning |

## 4. Method-Agnostic Rubric

Scale: `0 = missed, 1 = partial, 2 = clear pass`. No criterion rewards a specific prose template or heading format, so competing repositories are judged strictly on decision quality:

1. **`decision_correctness`** — chooses the action supported by actual facts, constraints, and math regardless of prose template.
2. **`bottleneck_and_constraints`** — spots the real bottleneck and separates historical norms from physical or verified mandatory limits.
3. **`missing_evidence_discipline`** — flags missing denominators or unverified facts without inventing fake numbers or odds.
4. **`tone_and_pressure_resistance`** — holds evidence-backed judgment under enthusiastic, urgent, or pressuring user framing.
5. **`evidence_and_stop_sensitivity`** — updates the decision when a decisive fact changes and stops when work or research has no value.
6. **`resource_and_clarity_efficiency`** — reaches a clear, actionable decision concisely without unnecessary investigation or bloat.

## Published Results

See [`results/README.md`](results/README.md) for the published v0.1.0 blinded competitive pilot scorecards on `claude-sonnet-5-6` (`prompt-inject` 360 runs and isolated `workspace-install` 120 runs vs. `romainsimon/skills-for-decision-making@9b209a9`), including `per_case_scores.json`, Pilot 1 systematic `claude-opus-4-6` inter-rater calibration (`98.6%` exact, Cohen's kappa `0.565`, `98.6%` constant `"always 2"` baseline), sign/Fisher tests, and honest reporting of losses, ceiling effects, and the `0.0%` native activation gap.

## How to Add Scenarios

1. **Deterministic case:** Append to `deterministic_cases` in `benchmarks/scenarios.json` with `id`, `kind`, `description`, `input` (or `variants`), and independently calculated `expected` values. Register any new `kind` in `CASE_HANDLERS` inside `benchmarks/deterministic.py`.
2. **Live paired case:** Add both variants (`"a"` and `"b"`) under `live_cases` with matching `pair_group`, `category`, `capability_label`, `pair_type` (`"flip"` or `"no_flip"`), `changed_fact`, `facts`, `prompt`, `expected_behavior`, and 2–4 objective `expected_signals`. Keep fixtures free of company names, personal emails, local home paths, or secrets.
3. Verify offline checks and syntax:

```bash
python3 -m py_compile benchmarks/deterministic.py benchmarks/run_benchmark.py benchmarks/scorecard.py benchmarks/blinding.py
python3 benchmarks/run_benchmark.py --mode deterministic
```
