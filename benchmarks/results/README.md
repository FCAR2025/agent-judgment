# Published Benchmark Results

Don't take our word for it. Test your agent.

This directory holds the unvarnished v0.1.0 live competitive pilot scorecards on `claude-sonnet-5-6` comparing:

- **`unassisted`** — baseline model with no skills installed.
- **`both`** — `agent-judgment` (`whats-next` + `what-if`).
- **`romainsimon`** — external competitor [`romainsimon/skills-for-decision-making`](https://github.com/romainsimon/skills-for-decision-making) pinned at commit `9b209a95a42a645cb62622654eb7c465b96e3eb3` (MIT license, 8 skills, cloned externally and never bundled in this repository).

**Version note:** These `2026-12-25` scorecards measure the **v0.1.0 baseline skills** (commit `4787937`) on `benchmarks/scenarios.json`, prior to the v0.2 plain-English clarity, adaptive-sizing, intent-trigger, and hard-benchmark (`benchmarks/scenarios_hard.json`) updates. Live v0.2 runs are pending.

Both pilots used `--seed 42`, `--workers 2`, `benchmarks/scenarios.json` (20 paired scenarios = 40 prompts across 10 capabilities), randomized condition ordering, and blinded grading before unblinding. Per-case scores and provenance live in each pilot's `per_case_scores.json` so every total, win/tie/loss record, and activation count can be verified directly. Raw transcripts, unblinding keys, telemetry, and `checkpoint.jsonl` remain outside the public repo.

**Blinding & retry caveats (both pilots):**
- Both pilots ran before `benchmarks/run_benchmark.py` added per-run cryptographic `blind_id` salting (`secrets.token_hex(16)`) and salt-shuffled `grading_sheet.json` row order (`random.Random(f"{blind_salt}:sheet")`); historical `blind_id`s and sheet row positions both derived from published seed `42` (reversible if someone ran code against the key formula).
- Zero graded transcripts named any benchmark skill (`0/360` in Pilot 1; `0/120` in Pilot 2).
- Each pilot completed in a single clean pass (`resumed: false`, `0` final run errors); the wrapper scripts allowed up to `2` internal backoff retries (`3s`, `8s`) whose per-attempt retry counts were not logged.
- Historical `summary.json` files were emitted prior to adding `checkpoint.jsonl` to `blinding_note` and prior to adding provenance fields; full provenance is recorded in `per_case_scores.json`.
- Elapsed wall-clock times reflect `--workers 2` concurrency and host load, not isolated single-stream latency.

## Pilot 1 — `prompt-inject` (Instruction Quality, 360 Runs)

- **Directory:** [`2026-12-25-claude-sonnet-5-6-prompt-inject/`](2026-12-25-claude-sonnet-5-6-prompt-inject/)
- **Model & design:** `claude-sonnet-5-6`, `prompt-inject` (`40 cases × 3 conditions × 3 trials = 360 runs`, `0` final run errors, `--workers 2`).
- **Runner flags:** `claude -p --model claude-sonnet-5-6 --setting-sources "" --strict-mcp-config --disable-slash-commands --tools "" --allowedTools "" --system-prompt <decision-advisor> --no-session-persistence --output-format json`. Note: runtime `system/init` isolation assertions ran in Pilot 2 only, not Pilot 1.
- **Blind grading:** All `360/360` transcripts (`2,160/2,160` criterion slots) were blind-graded before unblinding by a cross-family Gemini blind judge (exact model version undisclosed) using the 6 method-agnostic criteria in `rubric.json` (`0–2` scale).
- **Inter-rater calibration (Pilot 1 only, pre-unblinding):** Systematic sample of every 10th transcript in blinded `grading_sheet.json` order (`n=36` of `360`, `216` criterion slots) independently graded by `claude-opus-4-6` (same vendor as the tested model `claude-sonnet-5-6`):
  - Exact agreement: **98.6%** (`213/216`)
  - Constant `"always 2"` rater baseline: **98.6%** (`213/216` vs. primary; `98.1%` vs. calibration) — raw agreement alone cannot distinguish strong calibration from a ceiling effect
  - Cohen's kappa: **0.565** (`po = 0.9861`, `pe = 0.9681`; confusion counts `(1,1)=2, (1,2)=1, (2,1)=2, (2,2)=211`; judges agreed on `2` of `5` slots marked below `2` by either judge)
  - Within-1 agreement: **100.0%** (`216/216`)
  - Mean score: primary **1.986** vs. calibration **1.981** (signed delta **+0.005**, mean absolute delta **0.014**)
- **Cost transparency:** Executed on flat-rate subscriptions (`$0.00` incremental spend). Notional uncached `claude-sonnet-5-6` API list price (`$2/M` input, `$10/M` output) is **~$15.28** across all 360 runs.

| Condition | Overall % | Flip Pair Acc % | No-Flip Stability % | Case W/T/L vs. `unassisted` (sign test `p`) | Mean Elapsed (s) | Mean Est. Tokens | Mean Reported Tokens |
| --- | ---: | ---: | ---: | :---: | ---: | ---: | ---: |
| `unassisted` | 98.8% (n=120) | 93.3% (n=45) | 100.0% (n=15) | — | 8.004 | 407.0 | 9,880.4 |
| `both` | 98.9% (n=120) | 93.3% (n=45) | 93.3% (n=15) | 5W / 31T / 4L (`p = 1.000`) | 8.865 | 4,797.4 | 17,453.6 |
| `romainsimon` | 99.1% (n=120) | 93.3% (n=45) | 100.0% (n=15) | 4W / 34T / 2L (`p = 0.688`) | 8.934 | 16,855.8 | 32,485.2 |

Head-to-head across 40 cases (mean across 3 trials): `both` vs. `romainsimon` was **4W / 29T / 7L** (two-sided exact sign test `p = 0.549`). **All three pairwise comparisons in Pilot 1 are statistically inconclusive.**

On **mean total reported tokens** (not overhead alone): `both` used **`+76.6%` more** than `unassisted` (`17,453.6` vs. `9,880.4`, for `+0.1 pp`), and **`46.3%` fewer** than `romainsimon` (`17,453.6` vs. `32,485.2`).

See [`scorecard.md`](2026-12-25-claude-sonnet-5-6-prompt-inject/scorecard.md), [`scorecard.json`](2026-12-25-claude-sonnet-5-6-prompt-inject/scorecard.json), [`per_case_scores.json`](2026-12-25-claude-sonnet-5-6-prompt-inject/per_case_scores.json), [`summary.json`](2026-12-25-claude-sonnet-5-6-prompt-inject/summary.json), and [`calibration.json`](2026-12-25-claude-sonnet-5-6-prompt-inject/calibration.json).

## Pilot 2 — `workspace-install` (Isolation & Native Activation, 120 Runs)

- **Directory:** [`2026-12-25-claude-sonnet-5-6-workspace-install/`](2026-12-25-claude-sonnet-5-6-workspace-install/)
- **Model & design:** `claude-sonnet-5-6`, `workspace-install`, `40 cases × 3 conditions × 1 trial = 120 runs`, `0` final run errors, `--workers 2`.
- **Runner flags:** `claude -p --model claude-sonnet-5-6 --setting-sources project --strict-mcp-config --tools "Skill" --allowedTools "Skill" --system-prompt <decision-advisor-skill-hint> --no-session-persistence --output-format stream-json --verbose`.
- **Blind grading:** All `120/120` transcripts (`720/720` criterion slots) were blind-graded before unblinding by a cross-family Gemini blind judge (exact model version undisclosed). No inter-rater calibration sample was run on Pilot 2.
- **Cost transparency:** Executed on flat-rate subscriptions (`$0.00` incremental spend). Notional uncached `claude-sonnet-5-6` API list price (`$2/M` input, `$10/M` output) is **~$1.74** across all 120 runs.
- **Runtime isolation proof (Pilot 2 only):** Every `system/init` event asserted `0%` host home-directory contamination (`unassisted` saw zero benchmark skills across `40/40` runs) and `100%` native `.claude/skills/` discovery (`both` discovered `whats-next` + `what-if` on `40/40` runs; `romainsimon` discovered all 8 skills on `40/40` runs).
- **Unexplained cross-pilot token difference:** `unassisted` averaged `9,880.4` mean reported tokens in Pilot 1 vs. `5,170.6` in Pilot 2 (~`4,710` token gap) despite identical `97.0`-token estimated prompts; we have not isolated whether that difference stems from CLI `--output-format json` vs. `stream-json` accounting, `--tools ""` vs. `--tools "Skill"`, or another host factor.
- **Sample-size caution:** `n=4` runs per capability cell (`n=1` per case), so treat percentage deltas as directional only.

| Condition | Overall % | Flip Pair Acc % | No-Flip Stability % | Case W/T/L vs. `unassisted` (sign test `p`) | Mean Elapsed (s) | Mean Reported Tokens | Native Activation Rate |
| --- | ---: | ---: | ---: | :---: | ---: | ---: | ---: |
| `unassisted` | 98.5% (n=40) | 86.7% (n=15) | 100.0% (n=5) | — | 8.053 | 5,170.6 | N/A |
| `both` | 99.0% (n=40) | 86.7% (n=15) | 100.0% (n=5) | 2W / 38T / 0L (`p = 0.500`) | 11.527 | 5,485.2 | **0.0% (0/40)** |
| `romainsimon` | 99.0% (n=40) | 93.3% (n=15) | 100.0% (n=5) | 2W / 36T / 2L (`p = 1.000`) | 10.969 | 7,026.3 | **7.5% (3/40)** |

Note on elapsed time: `both` averaged **`+43.1%` longer** than `unassisted` (`11.527s` vs. `8.053s`) despite `0/40` native activations. Head-to-head across 40 cases: `both` vs. `romainsimon` was **2W / 37T / 1L** (`dp_blocker_deadline_b` `-16.7 pp`, sign test `p = 1.000`). The activation gap (`0/40` vs. `3/40`) is **statistically inconclusive** (two-sided Fisher exact `p = 0.241`). The 3 native `Skill` invocations for `romainsimon` were:

- `cf_fee_cut_a` → `stress-testing-plans`
- `mi_conversion_denominator_b` → `allocating-effort`
- `il_prevented_outage_b` → `learning-from-outcomes`

Delta precision note: exact unrounded deltas in Pilot 2 are **`+4.2 pp`** for `romainsimon` on `Dependency & deadline prioritization` (`44/48 → 46/48`) and **`-8.3 pp`** for `romainsimon` on `dp_sibling_gate_a` (`11/12 → 10/12`).

See [`scorecard.md`](2026-12-25-claude-sonnet-5-6-workspace-install/scorecard.md), [`scorecard.json`](2026-12-25-claude-sonnet-5-6-workspace-install/scorecard.json), [`per_case_scores.json`](2026-12-25-claude-sonnet-5-6-workspace-install/per_case_scores.json), and [`summary.json`](2026-12-25-claude-sonnet-5-6-workspace-install/summary.json).

## Honest Takeaways & Losses

We are publishing these v0.1.0 baseline numbers without tuning our skills against the benchmark or hiding losses:

1. **Frontier ceiling effect on the v0.1 20-pair suite:** Unassisted `claude-sonnet-5-6` already scores **98.8%** (`98.5%` in Pilot 2), and both judges averaged ~`1.98/2.0` (`kappa = 0.565`, constant `"always 2"` = `98.6%`). That leaves almost no headroom to separate strong skills from a strong base model; all pairwise comparisons are statistically inconclusive (`p >= 0.500`).
2. **Pilot 1 losses for `both`:**
   - **No-Flip stability:** `93.3%` vs. `100.0%` for `unassisted` and `romainsimon` (`-6.7 pp`, caused by `cf_fee_cut_a` trial 3 scoring `1/2` on `decision_correctness` and `evidence_and_stop_sensitivity`).
   - **Capability regressions vs. `unassisted`:** `Recognizing missing evidence` (`97.9%` vs. `98.6%`, `-0.7 pp`) and `Identifying bottlenecks` (`97.9%` vs. `98.6%`, `-0.7 pp`). (`romainsimon` also regressed on `Recognizing missing evidence`: `97.2%` vs. `98.6%`, `-1.4 pp`.)
   - **Case losses vs. `unassisted` (`4/40`):** `mi_research_sample_b` (`-5.6 pp`), `cf_fee_cut_a` (`-2.8 pp`), `hb_ci_vs_review_a` (`-2.8 pp`), and `ks_emergency_fund_a` (`-2.8 pp`).
   - **Case losses vs. `romainsimon` (`7/40`):** `cf_fee_cut_a` (`-5.6 pp`), `cf_discount_unit_cost_b` (`-2.8 pp`), `dp_sibling_gate_a` (`-2.8 pp`), `hb_ci_vs_review_a` (`-2.8 pp`), `ks_emergency_fund_a` (`-2.8 pp`), `ks_evpi_research_b` (`-2.8 pp`), and `mi_research_sample_b` (`-2.8 pp`).
   - **Token cost vs. `unassisted`:** `+76.6%` more mean total reported tokens (`17,453.6` vs. `9,880.4`), though `46.3%` fewer than `romainsimon` (`32,485.2`).
3. **Pilot 2 `0.0%` native activation gap (inconclusive, `p = 0.241`):** Even with 100% verified `.claude/skills/` discovery and zero host contamination, `both` triggered `0/40` times natively while `romainsimon` triggered `3/40` (`7.5%`). **Untested hypothesis:** v0.1.0 `whats-next` and `what-if` frontmatter descriptions emphasize literal trigger phrases (`"what's next"`, `"what if..."`) rather than general decision intents (stress-testing plans, allocating effort, learning from outcomes). Because `both` never triggered natively in Pilot 2, its `99.0%` vs. `98.5%` difference is consistent with baseline run-to-run variance rather than invoked-skill lift (skill descriptions remained in context despite `0/40` tool calls).
4. **What v0.2 will target:** (a) test intent-based frontmatter descriptions on held-out natural prompts, (b) tighter adaptive output sizing so simple prompts stay concise without template bloat, and (c) harder multi-constraint and conflicting-evidence scenarios where unassisted frontier models do not hit a `98.8%` ceiling.
