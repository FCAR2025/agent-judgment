# Wave Contract — whats-next reference

Read for `Standard` audits and `Execute` runs. Stable names stay intact: the 4
archetypes, `Leverage Score`, `Optional Gated Add-On`, and all
`genius_radar.py` JSON keys and CLI flags remain backward-compatible; new fields
are additive (`schema_version: 2`). Lead user-facing replies with the
Recommendation-First + Fast/Deep contract from `../SKILL.md` and place ranked
scores, `NONE_FOUND`, and radar metrics under **Receipts**.

## The 4 Archetypes (lenses, never quotas)

| Archetype | Focus | Software/UI/infra example | Data/AI/ops example |
| :--- | :--- | :--- | :--- |
| **1. Stranded Value & Recovery** | Unlock work dropped by earlier passes | Wire an unreferenced module; replay a dead-letter queue; merge stranded branch work | Rescue false-negative exclusions; harvest landed async returns |
| **2. Core Intelligence & Precision** | Replace placeholders with exact logic | Priority scheduling; state-machine checks; tests for high-churn untested files | Exact deadline countdowns; calibrated scoring and tie-breakers |
| **3. Last-Mile Surface & Velocity** | Connect backend capability to the live surface | Expose a feature in UI/CLI; add filters; wire CI | Populate the dashboard with net-new records and priority views |
| **4. Staged Automation & Pre-Flight** | Prepare the next rollout in `DRY_RUN`/`STAGE_ONLY` | Dry-run migrations; `terraform plan`; smoke gates | Stage deduplicated queues; readiness scorecards, 0 live sends |

Radar mapping: `move1_stranded_or_rescue_buckets`→1,
`codebase_metrics` (untested/unwired/large/TODOs)→2,
`move3_ui_or_surface_datasets` + `move2_master_or_unified_datasets`→3,
`move4_staged_or_gated_queues`→4.

## Internal Thinking Lenses (situational — not forced checklists)

Use these silently while comparing candidate moves; surface only the finding
that actually changes the recommendation:

- **Seven move lenses:** **Improve** what works, **Eliminate** unnecessary steps,
  **Reuse** existing tools/code, **Automate** repeated manual work, **Reverse**
  order or assumptions, **Change approach**, or **Do nothing** (stop when the
  goal is already met).
- **Survivorship / missing denominator:** Ask what is absent from the sample
  (failed runs, drop-offs, uncollected records, silent skips) before ranking
  rates or wins.
- **Hidden third option:** On an A-vs-B deadlock, test whether eliminating,
  automating, restructuring, or repurposing removes the tradeoff entirely.
- **Zero-base check:** On repeated stalls, ask *"If we started today knowing
  what we know now, would we still pursue this?"*
- **Transferable solution (local workspace only, opt-in):** At most 1 concrete
  named sibling file or pipeline you actually opened; never abstract
  cross-industry advice.

## Canonical Deterministic Scorer (`scripts/score_moves.py`)

Use `scripts/score_moves.py` (stdlib-only Python 3.10+) for rigorous ranking
and research gating instead of mental arithmetic. Exit code `2` signals invalid
input.

```bash
python3 "<skill-dir>/scripts/score_moves.py" rank moves.json --json
python3 "<skill-dir>/scripts/score_moves.py" voi decision.json --json
```

### `rank` rules (single-unit, DAG-safe, deadline-aware)

- **Single unit per call:** Either `"currency"` (`direct_value`, explicit
  nonnegative `cash_cost` — use `0` for free moves, omitting exits `2`;
  rejects non-default `cost_tier`) or `"tier"` (`value_tier`, `cost_tier`;
  rejects `cash_cost`). Never mix units in one call.
- **Tier maps (convex value, strictly increasing cost):**
  - `VALUE_TIER_MAP`: `{1: 1.0, 2: 4.0, 3: 15.0, 4: 60.0, 5: 250.0}`
  - `PROB_TIER_MAP`: `{1: 0.15, 2: 0.35, 3: 0.55, 4: 0.75, 5: 0.92}`
  - `EFFORT_TIER_MAP` (hours): `{1: 0.5, 2: 4.0, 3: 16.0, 4: 40.0, 5: 120.0}`
  - `DAYS_TIER_MAP`: `{1: 3.0, 2: 14.0, 3: 30.0, 4: 60.0, 5: 120.0}`
  - `COST_FACTOR(t) = 1.0 + 0.35 * (t - 1)` → `1.00, 1.35, 1.70, 2.05, 2.40`
- **Time split:** `days_to_complete` (alias `days_to_outcome`) tests deadline
  feasibility; `days_to_cash` (defaults to `days_to_complete`) drives time
  discounting (`1 / (1 + days_to_cash / 45)`).
- **No silent defaults:** Any omitted field (`effort_hours`, `days_to_complete`,
  `days_to_cash`, `cost_tier`, `gated`, `reversible`, `prob`, `gear`) is listed
  in `defaults_applied` per move and `assumptions_used`. In `"currency"` mode,
  `cash_cost` is required explicitly and never defaulted.
- **DAG blocking & signed EV:** Unique IDs; `unlocks` deduplicated; self-edges,
  unknown IDs, and cycles rejected. Per-move `already_achieved: true` moves to
  `completed_moves` and satisfies prerequisite edges. Blocked moves stay in
  `blocked_moves` (`executable: false`) and cannot win. Signed
  `direct_ev` (`direct_value * prob - cash_cost` or `VALUE_TIER * prob`) is
  added to probability-weighted transitive descendant EV (each descendant
  counted **once** via max-path probability across non-completed nodes,
  multiplied by uncompleted mandatory sibling/ancestor prerequisites, zeroed
  when any mandatory ancestor has `prob == 0`, times root `prob`) **before**
  clamping `net_positive_ev = max(0, total_ev)`. Free zero-value prerequisites
  get flag `ENABLER`, not `NEGATIVE_EV`.
- **Deadline physics & propagation:** Hard `days_to_deadline < 0` → `PAST_DUE`;
  `< days_to_complete` → `INFEASIBLE` (both keep `urgency_boost = 1.0` and apply
  `recoverable_fraction = 1 - loss_if_missed`). Downstream credit applies
  dependency-path deadline recovery across the full path from the prerequisite
  (so a prerequisite whose path misses a hard deadline drops or reduces
  descendant credit without double-penalizing partial losses or zeroing its own
  `direct_ev`). Feasible deadlines boost urgency and propagate the earliest
  feasible `d_v - remaining_path_completion_days` onto executable blockers
  (`propagated_deadline_from`).
- **Composite score & tie-break:**
  `score = (net_positive_ev * recoverable_fraction * time_factor * urgency_boost) / ((1 + log1p(effort_hours)) * denom_cost)`,
  where `denom_cost = 1.0` in currency mode else `COST_FACTOR(cost_tier)`.
  Ties break by `not gated`, `reversible`, `not closes_future_options`, lower
  `days_to_cash`, lower `effort_hours`, then `id`.
- **Fragility, minimax regret & recommendation:** Perturbs the top move one
  step worse (`value_tier-1`/`prob_tier-1` or `0.85×` in currency mode) and flags
  `"too close to call"` when overtaken or `margin_ratio < 1.15`. Computes
  minimax regret when `>= 2` **executable** (unblocked, non-completed) moves
  share at least one common scenario key (noting sensitivity to irrelevant
  alternatives). Picks `stop` if top-level `already_achieved`, `do_nothing` if
  no positive executable score, `deep` if no ungated fast exists (noting when
  the sole deep or fast fallback is gated) or ungated deep beats fast by
  `>= 1.25×` (or faces an imminent deadline while fast does not), else `fast`.
  Emits `recommended_move_id` and `recommendation_gated`. Sets
  `suggest_what_if: true` when the **actual recommended move**, top Deep move,
  or top executable move is irreversible, `closes_future_options`,
  `high_uncertainty`, tier `>= 4` with gate/cost `>= 4`, or gated currency above
  `what_if_value_threshold` (default `> 0`).

### `voi` rules (EVPI upper bound)

- Requires `>= 2` options with identical complete finite scenario keys,
  nonnegative `info_cost` and `delay_cost`, and optional `scenario_weights`
  summing to `1.0` (omitting weights defaults uniform and emits
  `uniform_weights_assumed_sensitive_to_scenario_splitting`).
- Returns `STOP_RESEARCHING` when `evpi <= 1e-9` or `evpi <= total_cost`.
  Otherwise returns `CHECK_IMPERFECT_INFO` with `evpi`,
  `net_evpi_upper_bound`, `break_even_info_efficiency`, and
  `decisive_scenarios`. EVPI is an upper bound: real research pays off only if
  it captures more than `break_even_info_efficiency` of perfect information.

## Legacy Qualitative Rubric (`Leverage Score`, quick audit spot-check)

For fast file-audit triage when you do not build a `score_moves.py` payload:
`Leverage Score = (Value × Confidence) ÷ Effort`, one decimal (Value: 5 = ≥1,000
records / top-3 churn file down to 1 = cosmetic; Confidence: 5 = opened + tested
down to 2 = unopened radar cap, 1 = contradictory; Effort: 1 = <1 hr down to
5 = new infra). State band evidence in one phrase, e.g. `V4 (250 staged rows)`.

## Per-Archetype Invariants (Execute)

Universal: never overwrite canonical IDs with temporary/provider keys; keep
staged work and migrations idempotent (dedupe on `(target, payload)`); follow
the target repo's file-size and test conventions.

- **Code/libraries:** native test runner; cover high-churn untested modules first.
- **Web/UI:** production build, E2E, and accessibility checks pass.
- **DevOps/infra:** `plan`/`--check`/`--dry-run` before apply; state rollback
  and blast radius; never write secrets into state or logs.
- **AI agents/skills:** run regression suites; verify permission boundaries and
  untrusted-input guards.
- **Data/operations:** schema validation; never address a fallback contact as
  the primary subject; skip records already sent/processed in prior logs.

## Radar Limits (know before you quote)

- **Untested** = no test file with a matching stem (plus Rust `#[cfg(test)]`).
  Differently named integration tests look untested — spot-check.
- **Unwired** = stem token seen in no other source file. Entrypoints
  (shebang / `__main__`) are excluded; dynamic, string, config, cron, or
  framework wiring can still look unwired — verify before proposing. `--fast`
  skips this signal (`coverage.unwired_skipped: true`).
- **CSV records** use header sniffing (headerless files count every row);
  all-text CSVs can fool the sniffer — verify counts you quote.
- **Vector lists are truncated** (8/5/5/8). Totals live in
  `leverage_vector_totals` and `leverage_vector_record_totals`. `--diff` reports
  `metric_deltas` and `vector_record_deltas` and accepts v1 baselines.
- **Vocab overrides** (`--vocab`) accept only: `rescue_tokens`,
  `staged_tokens`, `master_tokens`, `ui_dir_tokens`, `json_collection_keys`.
  Unknown keys exit `2`.
- Bounds: `--max-depth 8`, `--max-files`, files >5 MB in `coverage.skipped_big`.
  On huge workspaces, `--fast` caps at 2,000 files.

## Worked Example (Standard, Recommendation-First + one gate)

> **My Recommendation:** Pick **Fast** (`$0.00`, local dry-run). Running the
> staged 250-row migration against a scratch database confirms the 3 blank keys
> immediately with zero production risk; apply to production only after reviewing
> that report.
>
> **Fast Option (~15 min, `$0.00`):** Copy `db/staged_migration_batch.csv` into
> a scratch database, validate all 250 rows against the schema, and emit a
> replay summary (expected: 247 valid, 3 blank keys). *Skips:* production apply
> and automated nightly replay checks.
>
> **Deep Option (~45 min, `$0.00` local + gated production apply):** Run the
> scratch dry-run, add a regression test blocking blank keys, and generate a
> rollback-verified apply script. *Optional Gated Add-On:* apply 247 rows to the
> production `ledger` table (cost: `NOT STATED`; rollback: restore pre-apply
> snapshot, losing intervening writes; blast radius: `ledger` table). Consider
> a `what-if` review before approving the irreversible production write.
>
> **Your Call:** Reply `fast`, `deep` (`$0.00` local hardening), or
> `deep + approve production apply (247 rows)`.
>
> **Receipts:** Standard scan on `billing-svc`: `files_seen=128, data_files_seen=6, depth<=8`;
> `NONE_FOUND: Stranded Value, Last-Mile Surface`;
> **[4. Staged Automation & Pre-Flight]** `db/staged_migration_batch.csv` (250
> rows) + `db/schema.sql`; `Leverage Score: V4 (250 rows) × C4 (opened, untested) ÷ E2 = 8.0`;
> `score_moves.py rank`: `recommendation=fast`, `suggest_what_if=true` (gated
> production apply is irreversible).
