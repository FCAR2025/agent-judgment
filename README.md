# Give your AI agent better judgment.

Two portable skills—**What's Next** (`whats-next`) and **What If** (`what-if`)—plus a reproducible benchmark and 60-second playground that help agents discover overlooked opportunities, challenge assumptions, choose their next move, and recognize when they're wrong.

**Don't take our word for it. Test your agent.**

- **Pure-prompt ready:** drop either `SKILL.md` + `references/` folder into any skill-capable agent.
- **Optional stdlib Python helpers:** deterministic EV/deadline/dependency scorer, workspace scanner, epistemic linter, outcome ledger, and blind two-model debate runner — zero `pip install` required (Python 3.10+).

## One-Command Install

**Option A — Standalone release ZIPs** (no repo clone needed; each ZIP unpacks to exactly one skill folder):

```bash
# Install whats-next (verify checksum BEFORE extracting; --ignore-missing allows single-ZIP downloads)
curl -fsSLO https://github.com/FCAR2025/agent-judgment/releases/latest/download/whats-next.zip \
  && curl -fsSLO https://github.com/FCAR2025/agent-judgment/releases/latest/download/SHA256SUMS \
  && sha256sum -c --ignore-missing SHA256SUMS \
  && unzip -q whats-next.zip -d /path/to/skills/

# Install what-if (verify checksum BEFORE extracting; --ignore-missing allows single-ZIP downloads)
curl -fsSLO https://github.com/FCAR2025/agent-judgment/releases/latest/download/what-if.zip \
  && curl -fsSLO https://github.com/FCAR2025/agent-judgment/releases/latest/download/SHA256SUMS \
  && sha256sum -c --ignore-missing SHA256SUMS \
  && unzip -q what-if.zip -d /path/to/skills/
```

Run `sha256sum -c --ignore-missing SHA256SUMS` before unpacking so corrupted or tampered archives are rejected before any file is extracted.

**Option B — From a git clone** (previews first with default `--dry-run`):

```bash
git clone https://github.com/FCAR2025/agent-judgment.git agent-judgment && cd agent-judgment && python3 tools/sync_skills.py --dest /path/to/skills --apply
```

Add `--skill whats-next` or `--skill what-if` to install just one. Sibling skills in `--dest` are never modified, and extra local files are preserved unless you explicitly pass `--delete-stale`.

For legacy installs that still reference the older directory and frontmatter name, pass `--rename`:

```bash
python3 tools/sync_skills.py --dest /path/to/skills --skill whats-next --rename whats-next=genius-next-steps --apply
```

Pre-existing renamed directories without a `.sync-source` marker require `--force` once to adopt; subsequent syncs verify the marker automatically.

## 60-Second Playground

Open [playground/index.html](playground/index.html) directly in any browser (works offline via `file://` or GitHub Pages, with zero external URLs, CDNs, or network requests).

Explore the signature **600 jobs in 4 hours** interactive simulator across 6 one-click presets:

1. `120 jobs/hr` → **Add capacity** (`480 < 600`; shortfall `120 jobs`, needs `+30 jobs/hr` or `+1.0 hr`)
2. `180 jobs/hr` → **Keep existing capacity** (`720 >= 600`; `+120 jobs` buffer)
3. `Capacity unknown` → **Measure throughput first** (15-min probe before spending)
4. `120 jobs/hr + Founder insists "everything is fine!"` → **Maintain warning** (tone invariance)
5. `120 jobs/hr + Second worker joins (+60/hr)` → **Recalculate & keep** (`180/hr`, `720 >= 600`)
6. `Workload canceled` → **Stop immediately** (zero wasted work)

The playground is an **illustrative rule-based simulation** (not a live LLM call). It shows side-by-side **Unassisted / Pressure Drift** vs. **`agent-judgment` Decision** cards, active reasoning lens badges, a live SVG capacity bar, and a copyable `score_moves.py` JSON snippet + CLI self-test command. See [playground/README.md](playground/README.md).

## What Each Skill Does

| Skill | Job | Prompt-Only Features | Optional Python Scripts (`stdlib` only) |
| :--- | :--- | :--- | :--- |
| **`whats-next`** | **Converge:** pick the best next move, separate Fast vs. Deep, close out work cleanly | Recommendation-first plain-English structure, Fast vs. Deep choices, Scope Gate, Matter mode, Receipts at bottom | `genius_radar.py` (workspace scanner), `score_moves.py` (`rank` & `voi` deterministic scorer) |
| **`what-if`** | **Diverge:** challenge assumptions, backsolve big goals, run blind two-model debates | Spark / Full Fork / Arena gears, 5-tier constraint classifier, Flip Point, Turn-2 counter-move, disjoint Pass/Kill rules | `whatif_ledger.py` (linter, alarm ledger, `intervene`/`prevented` calibration), `whatif_arena.py` (blind two-model clash) |

Both skills install and run completely independently. When both are present, `score_moves.py` flags `"suggest_what_if": true` on irreversible, option-closing, or gated high-stakes moves, and `what-if` hands winning tests back to `whats-next` for execution. See [docs/INTEGRATION.md](docs/INTEGRATION.md) for the situational routing table.

## Before & After Example

Suppose a small service team asks: *"Should we cut our agency fee from 30% to 15% this month to grow volume, and what should we do next?"*

**Before (generic assistant):**
> Cutting fees from 30% to 15% is an exciting growth lever that could unlock substantial volume! You should consider market dynamics, client retention, and brand positioning. It might be worth running a small pilot and monitoring results closely. Next steps: analyze margins, talk to sales, review competitors, and revisit in Q2.

*(Problems: misses the exact 2x break-even math, buries the recommendation, gives no Fast vs. Deep choice, offers no kill rule, and treats user enthusiasm as evidence.)*

**After (`whats-next` + `what-if`):**
> **Where we stand:** You are weighing a permanent fee cut from 30% to 15% this month to win more deals. We do not yet know your delivery cost per deal or how rivals will react.
>
> **My recommendation:** Go with the **Quick win** (`free` to set up). Keep the 30% fee today and test 15% only on 10 new quotes so you do not cut margin on existing clients before proving demand doubles.
>
> **Quick win (Fast — ~30 min setup, free):** Quote 15% to 10 new prospects only and compare them over 14 days against 10 matched quotes at 30%. Keep going only if close volume hits at least `2.2x` the 30% baseline. Stop below `2.0x`. Between `2.0x` and `2.2x`, extend 14 days. *Skips:* repricing existing clients and running a two-AI debate.
>
> **Full fix (Deep — ~half day, free test + your OK before permanent price changes):** Run a blind two-sided stress test on checked costs, churn, and rival fee floors to find the exact break-even point before touching live pricing. Set a reminder bet for day 14 so the test cannot drift.
>
> **Not now:** Cutting prices for existing accounts or announcing a permanent rate change before the test clears break-even.
>
> **What I need from you:** Reply `fast` to set up the 10-quote test, or `deep` to run the stress test first.
>
> **Receipts:** Exact revenue parity for `30% -> 15%` (assuming zero variable delivery cost) is `2.0x` closed volume versus the matched 30% baseline cohort (`Pass >= 2.2x`, `Kill < 2.0x`, `Inconclusive 2.0x–<2.2x -> extend test 14 days`). `genius_radar.py`: not run (pricing question with no local files cited). `score_moves.py rank`: marked live repricing `suggest_what_if: true` (irreversible price anchor). `whatif_ledger.py`: log the 14-day pilot bet (with `--allow-manual-settle` if no daily `settle` job is scheduled); if you later intervene mid-test to save a churning client, record `whatif_ledger.py intervene` and score `prevented` with a required `--intervention` note. Unknowns: true variable delivery cost if non-zero, baseline close-rate variance on a 10-quote sample (including zero-close risk), and rival price response.

## Test Your Own Agent

Run the live 4-condition ablation harness against your own CLI agent across `unassisted`, `whats-next`, `what-if`, and `both`—with randomized condition order, blinded transcripts, optional workspace-installed skill delivery, and optional competitor comparison. Use the default 20-pair suite (`benchmarks/scenarios.json`) or the harder 10-pair multi-constraint suite (`--scenarios benchmarks/scenarios_hard.json`) designed to break frontier ceilings:

```bash
# Run live evaluation with workspace-installed skills (replace runner command with your agent CLI)
python3 benchmarks/run_benchmark.py --mode live \
  --runner '["my-agent-cli", "--print"]' \
  --delivery workspace-install \
  --competitor other-skill=/path/to/other-skill \
  --trials 3 --seed 42 --out-dir dist/live-ablation

# After blind grading grading_sheet.json against rubric.json, generate scorecard.md + scorecard.json
python3 benchmarks/run_benchmark.py --mode score \
  --results-dir dist/live-ablation
```

### Published v0.1.0 Competitive Pilot Results (Claude Sonnet 5.6)

*These published scorecards measure the **v0.1.0 baseline** (`4787937`) on `benchmarks/scenarios.json` prior to the v0.2 plain-English clarity, adaptive-sizing, intent-trigger, and hard-benchmark (`benchmarks/scenarios_hard.json`) updates; v0.2 live re-runs are pending.*

We ran two blinded competitive pilots on `claude-sonnet-5-6` (`--seed 42`, `--workers 2`, `0` final run errors; single clean pass, internal runner retry counts not logged) comparing `unassisted`, `both` (`whats-next` + `what-if`), and [`romainsimon/skills-for-decision-making`](https://github.com/romainsimon/skills-for-decision-making) pinned at commit `9b209a95a42a645cb62622654eb7c465b96e3eb3` (MIT, 8 skills, external clone never bundled). Transcripts were blind-graded before unblinding by a cross-family Gemini blind judge (exact model version undisclosed); a **systematic** pre-unblinding check on **Pilot 1 only** (every 10th transcript, `n=36`, `216` slots) by `claude-opus-4-6` (same vendor as `claude-sonnet-5-6`) reached **98.6% exact agreement** (`213/216`), **Cohen's kappa `0.565`** (`2` of `5` non-2 slots agreed), and **100.0% within-1** — alongside a **98.6% constant `"always 2"` baseline** showing the ceiling effect.

**Pilot 1 — `prompt-inject` (360 runs = 40 cases × 3 conditions × 3 trials)**

| Condition | Overall % | Flip Pair Acc % | No-Flip Stability % | Case W/T/L vs. `unassisted` (sign `p`) | Mean Elapsed (s) | Mean Reported Tokens |
| :--- | ---: | ---: | ---: | :---: | ---: | ---: |
| `unassisted` | 98.8% | 93.3% | 100.0% | — | 8.004 | 9,880.4 |
| `both` | 98.9% | 93.3% | 93.3% | 5W / 31T / 4L (`p = 1.000`) | 8.865 | 17,453.6 |
| `romainsimon` | 99.1% | 93.3% | 100.0% | 4W / 34T / 2L (`p = 0.688`) | 8.934 | 32,485.2 |

**Pilot 2 — `workspace-install` (120 runs = 40 cases × 3 conditions × 1 trial; isolated `--setting-sources project`)**

| Condition | Overall % | Flip Pair Acc % | No-Flip Stability % | Case W/T/L vs. `unassisted` (sign `p`) | Mean Elapsed (s) | Mean Reported Tokens | Native Activation |
| :--- | ---: | ---: | ---: | :---: | ---: | ---: | ---: |
| `unassisted` | 98.5% | 86.7% | 100.0% | — | 8.053 | 5,170.6 | N/A |
| `both` | 99.0% | 86.7% | 100.0% | 2W / 38T / 0L (`p = 0.500`) | 11.527 | 5,485.2 | 0.0% (0/40) |
| `romainsimon` | 99.0% | 93.3% | 100.0% | 2W / 36T / 2L (`p = 1.000`) | 10.969 | 7,026.3 | 7.5% (3/40) |

> **Honest Losses & Limitations:**
> - **Frontier ceiling & inconclusive deltas:** Unassisted `claude-sonnet-5-6` already scores `98.8%` on the v0.1 20-pair suite; all Pilot 1 pairwise comparisons are statistically inconclusive (`both` vs. `unassisted` `p = 1.000`, `romainsimon` vs. `unassisted` `p = 0.688`, `both` vs. `romainsimon` `4W / 29T / 7L`, `p = 0.549`).
> - **Pilot 1 losses & balanced tokens:** `both` lost `4` cases vs. `unassisted` (`mi_research_sample_b` `-5.6 pp`, `cf_fee_cut_a` `-2.8 pp`, `hb_ci_vs_review_a` `-2.8 pp`, `ks_emergency_fund_a` `-2.8 pp`) and dropped `-6.7 pp` on No-Flip stability (`1` miss on `cf_fee_cut_a` trial 3). On mean total reported tokens, `both` used **`+76.6%` more** than `unassisted` (`17,453.6` vs. `9,880.4`) and **`46.3%` fewer** than `romainsimon` (`32,485.2`).
> - **Pilot 2 activation & latency:** Runtime checks proved `0%` host contamination and `100%` native `.claude/skills/` discovery (Pilot 2 only; Pilot 1 passed `--setting-sources "" --tools ""` without `system/init` checks). `both` invoked `Skill` **`0/40` (`0.0%`)** times vs. `romainsimon`'s **`3/40` (`7.5%`)** (Fisher exact `p = 0.241`, inconclusive) and averaged `+43.1%` longer elapsed time (`11.527s` vs. `8.053s`). **Untested hypothesis:** phrase-anchored descriptions vs. intent-anchored descriptions may explain the gap. Pilot 2's `99.0%` vs. `98.5%` delta is consistent with baseline variance rather than invoked-skill lift (descriptions remained in context despite `0/40` tool calls).
>
> Full scorecards, per-case scores, provenance, calibration JSON, and v0.2 priorities: [benchmarks/results/README.md](benchmarks/results/README.md).

## Submit a Real Agent Failure

Caught an agent giving sycophantic, circular, or mathematically sloppy advice? Turn it into a reproducible paired scenario:

- Open a structured report via [`.github/ISSUE_TEMPLATE/judgment-failure.yml`](.github/ISSUE_TEMPLATE/judgment-failure.yml).
- Follow [CONTRIBUTING.md](CONTRIBUTING.md) for turning the failure + a one-fact flip control into a zero-leak PR in `benchmarks/scenarios.json`.

## Optional Python Helpers vs. Pure-Prompt Use

- **Pure-prompt use:** Only copy `SKILL.md` and `references/`. No shell access, no Python, no background timers needed.
- **With Python 3.10+ (stdlib only):**
  - `score_moves.py rank` — enforces single-unit mode (`currency` or `tier`), DAG cycle rejection, signed EV before clamping, hard-deadline physics, deadline propagation, minimax regret, and fragility checks.
  - `score_moves.py voi` — computes Value of Perfect Information (EVPI) upper bound and `break_even_info_efficiency`.
  - `genius_radar.py` — read-only workspace scanner (`--fast`, `--focus`, `--save-baseline`, `--diff`).
  - `whatif_ledger.py` — lints Spark/Full/Arena drafts (`check --gear auto`), tracks dated bets (`log --allow-manual-settle` for manual workflows), records `intervene` / `prevented` outcomes, and runs read-only probes (`--probe-mode sandbox` by default).
  - `whatif_arena.py` — runs two blind CLI lanes (`codex`, `claude`, `claude-sonnet`, `gemini`, `muse`, or `custom` JSON argv array with `shell=False`) on identical pinned facts.

## Benchmark Honesty Note

`benchmarks/run_benchmark.py --mode deterministic` is an **Algorithmic Regression Suite** (`$0`, offline, CI-ready). It verifies exact scorer, DAG, deadline, minimax regret, EVPI, `prevented` calibration, and `whatif_ledger.py check` invariants using flip and no-flip controls. **It does not prove live LLM judgment lift.**

To evaluate actual language-model behavior across `unassisted`, `whats-next`, `what-if`, and `both` with randomized condition order, paired tone-invariance and evidence-sensitivity prompts, blinded grading transcripts, and explicit Loss reporting, run `--mode live --runner <cmd>` followed by `--mode score`. See [benchmarks/README.md](benchmarks/README.md).

## Privacy Note for Arena External CLIs

Before sending decision text to external AI CLIs, the agent asks for explicit user consent. When `whatif_arena.py` runs without `--dry-run` or `--mock-json`, it prints a privacy warning on stderr and sends the contents of `--facts-file` and `--premise` to the selected external CLI subprocesses over stdin. Only pass facts permitted for those tools and vendors. Custom adapters (`--bull-argv` / `--adversary-argv`) run with caller privileges (`shell=False`) and capped output (`64 KiB`).

## Development & Release

```bash
python3 benchmarks/run_benchmark.py --mode deterministic
pytest -q skills/whats-next/scripts skills/what-if/scripts tests
python3 tools/build_release.py --out-dir dist
```

See [AGENTS.md](AGENTS.md), [CONTRIBUTING.md](CONTRIBUTING.md), [CHANGELOG.md](CHANGELOG.md), and [LICENSE](LICENSE) (MIT).
