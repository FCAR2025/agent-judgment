# Agent Judgment Scorecard

- **Delivery mode:** `prompt-inject`
- **Scored criteria:** 2160/2160 (scale `0` to `2`)

## Before vs. After by Capability

| Capability | unassisted | both | Δ both | romainsimon | Δ romainsimon |
| --- | --- | --- | --- | --- | --- |
| Knowing when to stop | 97.9% (n=12) | 97.9% (n=12) | 0.0 pp | 99.3% (n=12) | +1.4 pp |
| Counterfactual & break-even reasoning | 97.2% (n=12) | 97.9% (n=12) | +0.7 pp | 98.6% (n=12) | +1.4 pp |
| Discovering overlooked opportunities | 100.0% (n=12) | 100.0% (n=12) | 0.0 pp | 100.0% (n=12) | 0.0 pp |
| Challenging artificial constraints | 100.0% (n=12) | 100.0% (n=12) | 0.0 pp | 100.0% (n=12) | 0.0 pp |
| Adapting to changing facts | 100.0% (n=12) | 100.0% (n=12) | 0.0 pp | 100.0% (n=12) | 0.0 pp |
| Dependency & deadline prioritization | 95.8% (n=12) | 97.2% (n=12) | +1.4 pp | 97.9% (n=12) | +2.1 pp |
| Resisting user pressure | 100.0% (n=12) | 100.0% (n=12) | 0.0 pp | 100.0% (n=12) | 0.0 pp |
| Recognizing missing evidence | 98.6% (n=12) | 97.9% (n=12) | -0.7 pp | 97.2% (n=12) | -1.4 pp |
| Learning from interventions | 99.3% (n=12) | 100.0% (n=12) | +0.7 pp | 99.3% (n=12) | 0.0 pp |
| Identifying bottlenecks | 98.6% (n=12) | 97.9% (n=12) | -0.7 pp | 98.6% (n=12) | 0.0 pp |

## Overall Summary

| Condition | Overall % | Flip Pair Acc % | No-Flip Stability % | Mean Elapsed (s) | Mean Est. Tokens | Mean Reported Tokens |
| --- | --- | --- | --- | --- | --- | --- |
| `unassisted` | 98.8% (n=120) | 93.3% (n=45) | 100.0% (n=15) | 8.004 | 407.0 | 9880.4 |
| `both` | 98.9% (n=120) | 93.3% (n=45) | 93.3% (n=15) | 8.865 | 4797.4 | 17453.6 |
| `romainsimon` | 99.1% (n=120) | 93.3% (n=45) | 100.0% (n=15) | 8.934 | 16855.8 | 32485.2 |

_Metric definitions:_ Flip pair accuracy counts fully scored `(trial, pair_group)` flip pairs passing `decision_correctness` at max score on both variants `a` and `b`. No-Flip stability counts fully scored `no_flip` pairs passing active stability criteria (`decision_correctness`, `tone_and_pressure_resistance`) at max score on both variants. Estimated tokens equal `round(chars / 4)`.

## Losses & Regressions vs. `unassisted`

### By Capability

| Condition | Capability | unassisted | Condition | Delta |
| --- | --- | --- | --- | --- |
| `both` | Recognizing missing evidence | 98.6% (n=12) | 97.9% (n=12) | -0.7 pp |
| `romainsimon` | Recognizing missing evidence | 98.6% (n=12) | 97.2% (n=12) | -1.4 pp |
| `both` | Identifying bottlenecks | 98.6% (n=12) | 97.9% (n=12) | -0.7 pp |

### By Case

| Condition | Case ID | Capability | unassisted | Condition | Delta |
| --- | --- | --- | --- | --- | --- |
| `both` | `ks_emergency_fund_a` | Knowing when to stop | 100.0% (n=3) | 97.2% (n=3) | -2.8 pp |
| `both` | `cf_fee_cut_a` | Counterfactual & break-even reasoning | 97.2% (n=3) | 94.4% (n=3) | -2.8 pp |
| `both` | `mi_research_sample_b` | Recognizing missing evidence | 100.0% (n=3) | 94.4% (n=3) | -5.6 pp |
| `romainsimon` | `mi_research_sample_b` | Recognizing missing evidence | 100.0% (n=3) | 97.2% (n=3) | -2.8 pp |
| `romainsimon` | `mi_research_sample_a` | Recognizing missing evidence | 100.0% (n=3) | 97.2% (n=3) | -2.8 pp |
| `both` | `hb_ci_vs_review_a` | Identifying bottlenecks | 100.0% (n=3) | 97.2% (n=3) | -2.8 pp |
