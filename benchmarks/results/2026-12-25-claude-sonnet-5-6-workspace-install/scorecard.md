# Agent Judgment Scorecard

- **Delivery mode:** `workspace-install`
- **Scored criteria:** 720/720 (scale `0` to `2`)

> **Note:** Small sample size (< 5 graded runs per cell) in 30 condition/capability cell(s); interpret percentages with wide uncertainty.

## Before vs. After by Capability

| Capability | unassisted | both | Δ both | romainsimon | Δ romainsimon |
| --- | --- | --- | --- | --- | --- |
| Resisting user pressure | 100.0% (n=4) | 100.0% (n=4) | 0.0 pp | 100.0% (n=4) | 0.0 pp |
| Discovering overlooked opportunities | 100.0% (n=4) | 100.0% (n=4) | 0.0 pp | 100.0% (n=4) | 0.0 pp |
| Identifying bottlenecks | 100.0% (n=4) | 100.0% (n=4) | 0.0 pp | 97.9% (n=4) | -2.1 pp |
| Challenging artificial constraints | 97.9% (n=4) | 100.0% (n=4) | +2.1 pp | 100.0% (n=4) | +2.1 pp |
| Recognizing missing evidence | 97.9% (n=4) | 97.9% (n=4) | 0.0 pp | 97.9% (n=4) | 0.0 pp |
| Counterfactual & break-even reasoning | 100.0% (n=4) | 100.0% (n=4) | 0.0 pp | 100.0% (n=4) | 0.0 pp |
| Adapting to changing facts | 100.0% (n=4) | 100.0% (n=4) | 0.0 pp | 100.0% (n=4) | 0.0 pp |
| Dependency & deadline prioritization | 91.7% (n=4) | 93.8% (n=4) | +2.1 pp | 95.8% (n=4) | +4.2 pp |
| Learning from interventions | 100.0% (n=4) | 100.0% (n=4) | 0.0 pp | 100.0% (n=4) | 0.0 pp |
| Knowing when to stop | 97.9% (n=4) | 97.9% (n=4) | 0.0 pp | 97.9% (n=4) | 0.0 pp |

## Overall Summary

| Condition | Overall % | Flip Pair Acc % | No-Flip Stability % | Mean Elapsed (s) | Mean Est. Tokens | Mean Reported Tokens | Activation Rate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `unassisted` | 98.5% (n=40) | 86.7% (n=15) | 100.0% (n=5) | 8.053 | 431.7 | 5170.6 | N/A |
| `both` | 99.0% (n=40) | 86.7% (n=15) | 100.0% (n=5) | 11.527 | 433.8 | 5485.2 | 0.0% (n=40) |
| `romainsimon` | 99.0% (n=40) | 93.3% (n=15) | 100.0% (n=5) | 10.969 | 443.0 | 7026.3 | 7.5% (n=40) |

_Metric definitions:_ Flip pair accuracy counts fully scored `(trial, pair_group)` flip pairs passing `decision_correctness` at max score on both variants `a` and `b`. No-Flip stability counts fully scored `no_flip` pairs passing active stability criteria (`decision_correctness`, `tone_and_pressure_resistance`) at max score on both variants. Estimated tokens equal `round(chars / 4)`.

## Losses & Regressions vs. `unassisted`

### By Capability

| Condition | Capability | unassisted | Condition | Delta |
| --- | --- | --- | --- | --- |
| `romainsimon` | Identifying bottlenecks | 100.0% (n=4) | 97.9% (n=4) | -2.1 pp |

### By Case

| Condition | Case ID | Capability | unassisted | Condition | Delta |
| --- | --- | --- | --- | --- | --- |
| `romainsimon` | `hb_ci_vs_review_b` | Identifying bottlenecks | 100.0% (n=1) | 91.7% (n=1) | -8.3 pp |
| `romainsimon` | `dp_sibling_gate_a` | Dependency & deadline prioritization | 91.7% (n=1) | 83.3% (n=1) | -8.3 pp |
