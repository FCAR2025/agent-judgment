# Joint Design Specification (v2) — `agent-judgment`

## 1. Repository Layout & Packaging

One public repository containing two independently installable Agent Skills that follow the [Agent Skills specification](https://agentskills.io/specification) (root `SKILL.md`, valid YAML frontmatter with `name` matching directory name and `description`, relative links only):

```text
agent-judgment/
├── AGENTS.md
├── CHANGELOG.md
├── CONTRIBUTING.md
├── LICENSE                  # MIT
├── README.md                # One-command install + playground + live test instructions
├── .github/
│   └── ISSUE_TEMPLATE/
│       └── judgment-failure.yml
├── docs/
│   ├── DESIGN-SPEC.md
│   └── INTEGRATION.md       # Situational activation + optional cross-skill wiring
├── playground/
│   ├── index.html           # Self-contained 60-second offline simulator
│   └── README.md
├── skills/
│   ├── whats-next/          # Converge: prioritize, recommend, close out
│   │   ├── SKILL.md         # <= 7,168 bytes (target 5.4–6.3 KB)
│   │   ├── references/
│   │   │   ├── matter-mode.md
│   │   │   └── wave-contract.md
│   │   └── scripts/
│   │       ├── genius_radar.py
│   │       ├── score_moves.py
│   │       ├── score_moves_dag.py
│   │       ├── test_genius_radar.py
│   │       ├── test_score_moves.py
│   │       ├── test_score_moves_advanced.py
│   │       └── test_score_moves_regressions.py
│   └── what-if/             # Diverge: counterfactuals, backsolve, blind arena
│       ├── SKILL.md         # Trim verbose sections into references/ (<= 11 KB)
│       ├── references/
│       │   ├── lenses-and-modes.md
│       │   └── worked-examples.md
│       └── scripts/
│           ├── whatif_arena.py
│           ├── whatif_checks.py
│           ├── whatif_ledger.py
│           ├── test_whatif_arena.py
│           ├── test_whatif_ledger.py
│           └── test_whatif_regressions.py
├── benchmarks/
│   ├── README.md            # Separates regression invariants vs. live LLM ablation
│   ├── scenarios.json       # Paired flip + no-flip controls + invalid-input cases
│   └── run_benchmark.py
├── tools/
│   ├── build_release.py     # Builds standalone ZIPs + SHA256SUMS
│   └── sync_skills.py       # Optional generic mirror tool (--rename, --delete-stale opt-in)
└── tests/
    └── test_release_packaging.py
```

**Design goals:**
- **Standalone + Optional Handoff:** Either skill installs and runs cleanly alone. Optional handoffs link them (`whats-next` flags `suggest_what_if` before irreversible or high-uncertainty moves; `what-if` hands a winning plan to `whats-next` for execution and closeout).
- **Zero Private/Host Leakage:** Public files contain no company names, internal status footers, custom CRM field names, personal emails, local absolute home paths, or private model identifiers. Public leak tests scan only generic patterns (home paths, email literals, token patterns); any private blocklist stays **outside** the repository.
- **Orphan cleanup:** One unlinked legacy reference file was excluded from baseline import.
- **Clear terms (no undefined jargon):** `matter-mode.md` = live deal, dispute, or negotiation review; `Clock Map` = sourced deadline list; `Flip Point` = single observation that reverses a verdict; `Arena` = blind two-model debate on identical pinned facts.

---

## 2. `whats-next` Contract & Recommendation-First UX

1. **Preserved Hard Contract Assertions:**
   - `skills/whats-next/SKILL.md` UTF-8 bytes `<= 7,168` (`7 * 1024`), targeting `5,400–6,300`.
   - Parsed YAML frontmatter has `name: whats-next` and `description` starting with `Use when`.
   - Relative links (`references/wave-contract.md`, `references/matter-mode.md`) resolve inside the skill folder.
   - Retains `**Matter**`, `## Scope Gate (Chat-First)`, and `--focus`.
2. **Output Structure (Plain English first, Recommendation + Fast AND Deep preserved):**
   - **My Recommendation:** Lead immediately with one clear pick (`Fast`, `Deep`, `Stop`, or `Do Nothing`) plus one sentence explaining why and whether approval is needed.
   - **Fast Option:** Quickest practical win/finish, time & cost (`$0.00` or exact gate), and what stays skipped. *(If only one sensible move exists, say honestly why the second gear adds nothing rather than inventing filler.)*
   - **Deep Option:** Complete end-to-end finish + hardening, separating free work from paid/external steps (and suggesting `what-if` when high-stakes, irreversible, or high-uncertainty).
   - **Overlooked Adjacent Win (optional, max 1):** Strictly a directly related win verified by opening a real file/queue/record in the local workspace. Omit completely when none exists.
   - **Your Call:** Crisp reply handles (`fast`, `deep`, or `deep + approve <gate>`).
   - **Receipts (bottom only):** File links, counts, `score_moves.py` / `genius_radar.py` summaries, `NONE_FOUND` coverage, ask-vs-answer grid, and deadline table.
3. **Internal Thinking Lenses (situational — not forced output checklists):**
   - Improve / Eliminate / Reuse / Automate / Reverse / Change approach / Do nothing.
   - **Survivorship / Missing Denominator:** Check what is absent from the sample (failures, drop-offs, uncollected records).
   - **Hidden Third Option:** On A-vs-B deadlocks, test eliminate/automate/restructure/repurpose.
   - **Zero-Base Check:** On repeated stalls, ask *"If we started today knowing what we know now, would we still pursue this?"*
   - **Transferable Solution (local workspace only, opt-in):** At most 1 concrete named sibling file/pipeline; never abstract cross-industry lectures.
4. **Worked-Example Alignment:**
   - `references/wave-contract.md` example leads with Recommendation-First + Fast/Deep (no `Mode + scope:` opener).
   - `references/matter-mode.md` uses `score_moves.py` as canonical scorer with corrected quick-reference rubric (`1 = under 7 days / free`, `5 = over 90 days / outside counsel`).

---

## 3. Deterministic Scorer (`skills/whats-next/scripts/score_moves.py`)

Stdlib-only Python CLI + importable API (`rank` and `voi`). Every function `< 100` lines. Fails fast (`ValueError` / exit code `2`) on invalid inputs rather than silently guessing or dropping errors.

### 3.1 Input Validation & Mutual Exclusion (`rank`)
Top-level JSON object `{"moves": [...], "already_achieved": false, "mode": "auto"}` (or bare list of moves).
- **Mode / Single Unit Enforcement:**
  - `mode` is `"currency"` (if moves supply `direct_value`) or `"tier"` (if moves supply `value_tier`), never mixed in one ranking call. Mixing `direct_value` and `value_tier` across moves raises a validation error.
  - In `"currency"` mode: `direct_value` (finite `>= 0`) and `cash_cost` (finite `>= 0`, required or explicit `0.0`) are used; `cost_tier` is rejected/ignored error if mixed without explicit separation (reject supplying both `cash_cost` and non-default `cost_tier` in currency mode, and reject `cash_cost` in tier mode!).
  - In `"tier"` mode: `value_tier` (`1..5`), `prob_tier` (`1..5`) or `prob` (`[0, 1]`), and `cost_tier` (`1..5`) are used.
- **No Silent Safe-Skipping of Unsafe Defaults:**
  - `gated` must be explicit bool when validating strict payloads (CLI default `False` allowed only for backwards simple calls, clearly reported in `assumptions_used` list so omitted fields never hide!). Specifically, record any defaulted field (`effort_hours`, `days_to_outcome`, `days_to_cash`, `cost_tier`, `gated`, `reversible`) in `defaults_applied` per move in JSON output.
- **Time Split:**
  - `days_to_complete` (alias `days_to_outcome` if `days_to_cash` omitted, finite `>= 0`): time until the action itself finishes (used to test deadline feasibility).
  - `days_to_cash` (optional, defaults to `days_to_complete`, finite `>= 0`): time until benefit is realized (used in `time_factor`).
- **Completed & Dependency Graph Validation:**
  - `id` must be non-empty unique str; `title` non-empty str.
  - `unlocks` list is deduplicated while preserving order. Reject **self-edges**, **unknown IDs**, and **cycles** (via 3-color DFS) with clear error message.
  - Per-move `already_achieved: true` marks the move **completed**: it is excluded from executable ranking and automatically satisfies prerequisite edges pointing from it to downstream moves.
  - A move `v` is **blocked** if it has at least one non-completed prerequisite `u` where `v in u.unlocks`. Only **executable** (unblocked, not completed) moves can be recommended as the immediate next move!
  - Top-level `already_achieved: true` returns recommendation `"stop"` immediately (zero work).

### 3.2 Exact Scoring Formulas
1. **Maps (tier mode):**
   - `VALUE_TIER_MAP = {1: 1.0, 2: 4.0, 3: 15.0, 4: 60.0, 5: 250.0}` (convex so a Tier 5 whole-claim prize outweighs a Tier 1 scrap even with counsel and 60–90 days).
   - `PROB_TIER_MAP = {1: 0.15, 2: 0.35, 3: 0.55, 4: 0.75, 5: 0.92}` (reject finite values outside `[0, 1]`).
   - `COST_FACTOR(cost_tier) = 1.0 + 0.35 * (cost_tier - 1)` -> `1.00, 1.35, 1.70, 2.05, 2.40` (strictly increasing with cost; fixes the 25× inversion).
   - `EFFORT_TIER_MAP = {1: 0.5, 2: 4.0, 3: 16.0, 4: 40.0, 5: 120.0}`.
2. **Signed Direct Net EV (`direct_ev`, NOT clamped yet!):**
   - Currency mode: `direct_ev = direct_value * prob - cash_cost` (may be negative or zero!).
   - Tier mode: `direct_ev = VALUE_TIER_MAP[value_tier] * prob`.
   - Note: `direct_value == 0` with `cash_cost == 0` is a **free enabler** (`direct_ev == 0.0`, flag `"ENABLER"` if it unlocks downstream nodes, **NOT** `"NEGATIVE_EV"`). Flag `"NEGATIVE_EV"` only when **total combined EV** `< 0.0` (or standalone `direct_ev < 0.0` with no positive unlocks).
3. **Transitive Reachability EV (cycle-free DAG, exact deduplication, probability-weighted):**
   - Prerequisite semantics: `u.unlocks` means `u` is a prerequisite of `v`. Compute `prereqs[v]`.
   - For each node `u`, traverse all reachable non-completed descendants `R(u)` once (each descendant counted **at most once** — NO dividing by `in_degree`!).
   - Compute conditional reachability probability `reach_prob(u -> v)` along DAG paths (product of intermediate move probabilities; if multiple paths exist, use max-path probability as a conservative, cycle-free bound without double-counting), **multiplied by `u`'s own `prob`** (so a 0%-odds prerequisite gets 0 unlock credit!).
   - Only credit downstream nodes with positive `direct_ev` (`max(0.0, direct_ev(v))`), scaled by `0.5` only as documented conservatism? Better: weight `unlocked_downstream_ev = sum(reach_prob(u -> v) * max(0.0, direct_ev(v)) for v in R(u))`, clearly reported alongside `direct_ev` and `total_ev`!
   - Wait: **subtract enabler's own signed `direct_ev` BEFORE clamping!**
     `total_ev = direct_ev(u) + unlocked_downstream_ev(u)`
     `net_positive_ev = max(0.0, total_ev)`
     (So a `$1,000` enabler with `$0` direct value unlocking `$100` downstream has `total_ev = -900`, flagged `"NEGATIVE_EV"`, score `0.0`!)
   - Check standalone vs. unblocker comparison cleanly: in currency mode, a `$1M` enabler unlocking `$1.5M` gets `total_ev = +$500k`; a `$1` enabler unlocking `$1.5M` gets `+$1.499999M`. Both beat blocked downstream move `B` as immediate next action because `B` is **blocked** (`executable: false`)!
4. **Deadline Physics & Propagation:**
   - `hard_deadline` (bool, default `True` when `days_to_deadline` is set):
     - If `days_to_deadline < 0` and `hard_deadline`: mark `deadline_risk: "PAST_DUE"`, `deadline_multiplier = 0.0` (value lost if missed — `recoverable_fraction = 1.0 - loss_if_missed`), NEVER apply the max urgency boost to a lost cause!
     - If `days_to_deadline < days_to_complete` and `hard_deadline`: mark `deadline_risk: "INFEASIBLE"`, apply `recoverable_fraction = 1.0 - loss_if_missed` so infeasible work cannot hijack the queue above feasible work.
     - Else if `days_to_deadline is not None`:
       `deadline_risk = "IMMINENT"` if `days_to_deadline <= 7` or `(days_to_deadline - days_to_complete) <= 3` else `"TRACKED"`.
       `urgency_boost = 1.0 + loss_if_missed * (2.5 / (1.0 + max(0.0, days_to_deadline) / 7.0))`.
   - **Deadline propagation to executable blockers:** For any executable unblocker `u`, compute `effective_deadline = min` of its own deadline and any descendant's `days_to_deadline - remaining_path_completion_days` (if descendants have deadlines), and expose `propagated_deadline_from`!
5. **Time Factor, Effort Denominator & Composite Score:**
   - `time_factor = 1.0 / (1.0 + days_to_cash / 45.0)`
   - `effort_denom = 1.0 + math.log1p(effort_hours)`
   - `denom_cost = 1.0` in currency mode (cost already subtracted from `direct_ev`!) else `COST_FACTOR(cost_tier)`.
   - `score = (net_positive_ev * recoverable_fraction * time_factor * urgency_boost) / (effort_denom * denom_cost)`
   - Tie-break (on executable moves): `(round(score, 6), not gated, reversible, not closes_future_options, -days_to_cash, -effort_hours, id)` descending (last tie-break `id` asc for determinism!).
6. **Fragility / One-Tier Sensitivity Check:**
   - When `>= 2` executable moves exist and top move has `score > 0`, perturb the top move by one step worse (tier mode: `value_tier - 1` or `prob_tier - 1`; currency mode: `prob * 0.85` or `direct_value * 0.85`) and check if #2 overtakes #1. Report `margin_ratio = score_1 / max(score_2, 1e-9)` and `fragile: bool` (`true` if overtaken or `margin_ratio < 1.15` — label `"too close to call"` in text output).
7. **Minimax Regret (complete shared matrix only):**
   - If `>= 2` moves carry `scenarios`, require the **exact intersection of all scenario keys across ALL participating moves to be non-empty** and all values finite in the same unit (warn/error if partial overlap leaves 0 common scenarios!).
   - Compute `regret(m, s) = max_m'(u(m', s)) - u(m, s)`, `max_regret(m) = max_s regret(m, s)`, winner = lowest `max_regret` (tie-broken by highest mean payoff, then `id` asc). Note in output: minimax regret is sensitive to irrelevant alternatives.
8. **Deterministic Fast/Deep Recommendation & `what-if` Handoff:**
   - Separate `executable_moves`, `blocked_moves`, `completed_moves`, and `gated_moves`.
   - Recommendation precedence (strictly deterministic):
     1. If top-level `already_achieved` -> `"stop"`.
     2. If no executable positive-score moves exist -> `"do_nothing"`.
     3. Let `best_fast` = top ungated executable `"fast"` move (`score > 0`, else `None`), `best_deep` = top executable `"deep"` move (`score > 0`, else `None`), `best_ungated_deep` = top ungated executable `"deep"` move.
     4. If `best_fast` is `None` -> `"deep"` (note if gated).
     5. Else if `best_ungated_deep` exists and (`best_ungated_deep.score >= 1.25 * best_fast.score` OR `best_ungated_deep.deadline_risk == "IMMINENT"` and `best_fast.deadline_risk != "IMMINENT"`) -> `"deep"`.
     6. Else -> `"fast"`.
   - `suggest_what_if: true` when top Deep move (or top executable move) has:
     `(not reversible) or closes_future_options or high_uncertainty or (mode == "tier" and value_tier >= 4 and (gated or cost_tier >= 4)) or (mode == "currency" and gated and direct_value > 0)` (note: optional `what_if_value_threshold` lets users set a dollar floor).

### 3.3 Value of Information Upper Bound (`voi` subcommand)
- Validate: `>= 2` options, identical complete finite scenario keys across all options, `info_cost >= 0`, `delay_cost >= 0`, optional `scenario_weights` all `>= 0` summing to `1.0` (tolerance `1e-6`, else error!). If weights omitted, default uniform AND emit warning `"uniform_weights_assumed_sensitive_to_scenario_splitting"`.
- Compute `ev_without_info`, `ev_with_perfect_info`, `evpi = ev_with_perfect_info - ev_without_info`, `total_cost = info_cost + delay_cost`, `net_evpi_upper_bound = evpi - total_cost`.
- Compute `break_even_info_efficiency = (total_cost / evpi)` when `evpi > 0` else `None`.
- Decision:
  - If `evpi <= 1e-9` (same option wins every scenario) or `net_evpi_upper_bound <= 0`: return `"STOP_RESEARCHING"`.
  - Else: return `"CHECK_IMPERFECT_INFO"` (NOT blind `"INVESTIGATE_FIRST"`! State explicitly: EVPI is an upper bound; research pays off only if real imperfect signal captures more than `break_even_info_efficiency` of perfect information) plus `decisive_scenarios`.

---

## 4. `what-if` Upgrades (Anti-Gaming Ledger, Structured Checks & Portability)

1. **Worked Examples (`references/worked-examples.md`):**
   - Example 1 (Agency Fee Cut): generalized service-agency fee cut (`30% -> 15%`, zero variable cost explicitly stated), exact `2x` revenue break-even, disjoint Pass/Kill (`Pass >= 2.2x`, `Kill < 2.0x`, inconclusive `2.0x..2.2x` -> extend test 14 days).
   - Example 2 (3x Cash Reverse Backsolve): classifies normal `4–9 month` cycle as **Historical norm** (`Normal ≠ Minimum` — check expedited/fast-lane options first!), disjoint Pass/Kill in identical units (`Pass >= 4.5x` quarterly cash, `Kill < 3.0x` quarterly cash, inconclusive `3.0x..4.5x` -> audit top 5 stalled files before pivoting), and includes 4th reverse-reasoning question (*"Could we eliminate this requirement entirely?"*).
   - Every example passes `whatif_ledger.py check --gear auto`.
2. **Intervention-Based Censoring in `whatif_ledger.py` (Anti-Gaming Fix):**
   - Add `intervene` subcommand (preferred: logs timestamped intervention **before** outcome is known: `id`, `intervention`, `at`).
   - Add `"prevented"` to `score --outcome choices=("right", "wrong", "too-early", "prevented")` requiring **non-empty `--intervention "<what materially changed>"`** (reject empty `--intervention` with exit `2`!). Record `intervened_before_outcome: bool` and `testable: false` on the score row.
   - Calibration rule in `cmd_due`:
     - Exclude `"prevented"` (and any row logged via `intervene`) from **ALL** scored counts (`right`, `wrong`, `resolved`, `hit_rate`, `odds_miss`, `downgrade_confidence`).
     - Handle `resolved == 0` explicitly (`hit_rate: null`, `odds_miss: null`, `downgrade_confidence: false`).
     - Also report `prevented_count`, `prevented_rate` (`prevented / (resolved + prevented)`), and `worst_case_odds_miss` (what `odds_miss` *would* be if every prevented warning had been scored `wrong`!) so crying wolf is never hidden.
     - Only print `, N prevented` / `worst-case` in text output when `prevented_count > 0` so all 27 legacy tests stay backward-compatible.
3. **Structured Logic Consistency Checks in `whatif_ledger.py check`:**
   - **Declared threshold blocks (hard ERROR on contradiction):** Support optional JSON/key-value threshold lines or structured fields (`metric=..., op=..., value=..., unit=..., checkpoint=..., unit_cost_old=..., unit_cost_new=...`). Compare Pass vs. Kill ONLY when `metric`, `unit`, and `checkpoint` match; check closed/open interval intersection (inclusive boundaries like `>= 3` and `<= 3` intersect!). Warn when there is an unhandled gap between Pass and Kill with no inconclusive action.
   - **Prose fallback (conservative WARNING, zero false-positive errors on unrelated metrics!):**
     - Only compare prose `Pass signal` vs. `Kill rule` clauses when they share BOTH the same normalized unit AND overlapping metric stem keywords (so `conversion >= 3%` vs. `churn > 5%` does NOT collide, and parenthetical annotations like `[= 1.5x target]` are ignored via primary-clause extraction). Emit a **WARNING** when overlapping, plus **ERROR** only on unambiguous identical-clause contradiction (`Pass >= X` and `Kill <= Y` with `X <= Y` on matching leading metric phrase).
   - **Break-even check:** Distinguish revenue parity (`A / B`, valid only with zero variable cost and unchanged base) vs. profit parity (`(A - cost_old) / (B - cost_new)` when unit costs are supplied). Tight rounding tolerance `<= 0.05` relative (NOT `0.15`!) so `1.7x` is caught against `2.0x`! Only trigger on explicit pricing/fee-cut statements (`fee|price|rate` + `cut|drop|from A% to B%`) paired with explicit `break-even` / `breakeven` wording. Warn (not hard error) if a Kill multiple sits below break-even when an explicit ramp checkpoint or cost offset is stated; error otherwise when unambiguous.
4. **Hardened Portability in `whatif_ledger.py`:**
   - Default heartbeat refusal (`_checker_is_live`) stays unchanged.
   - Add opt-in `--allow-manual-settle` on `log` for users running `settle`/`due` manually without cron/systemd/launchd.
   - Probe execution defaults to `--probe-mode sandbox` (checks actual sandbox capability: `bwrap`, `prlimit`, `sh`, and minimal namespace test — returns `SANDBOX_UNAVAILABLE` distinct from `PROBE_ERROR`).
   - **DO NOT** print `--probe-mode unsandboxed` inside missing-`bwrap` error messages (prevents agents from auto-bypassing the sandbox!).
   - Unsandboxed execution requires **BOTH** human-controlled env var `WHATIF_ALLOW_UNSANDBOXED_PROBES=1` **AND** explicit runtime flag `--probe-mode unsandboxed` at execution time (`log`, `due --probe`, `settle`), warns loudly on stderr before every run, and never falls back automatically.
5. **Hardened Portability in `whatif_arena.py`:**
   - Remove all hardcoded private model identifiers and host workspace path; default `--workspace` to `None` -> `str(Path.cwd())`.
   - Lanes: `("codex", "claude", "claude-sonnet", "gemini", "muse", "custom")`.
   - Model selection via `--bull-model`/`--adversary-model` or env (`WHATIF_CODEX_MODEL`, `WHATIF_CLAUDE_MODEL`, `WHATIF_GEMINI_MODEL`, `WHATIF_MUSE_MODEL`); otherwise omit model flag so each CLI uses its own configured default.
   - Custom adapters: accept JSON argument array (`--bull-argv '["my-cli", "--arg"]'` / `--adversary-argv`) executed with `shell=False` and explicit warning in docs that custom commands run with caller privileges. Pass prompts via stdin, enforce `--timeout` and max stdout/stderr capture (`64 KiB`).
   - Print explicit stderr privacy notice before dispatching facts to external CLI vendors (skipped on `--dry-run`/`--mock-json`).
   - Bump prompt label to `v2.3` and update `test_whatif_arena.py`.
6. **Reasoning Additions in `SKILL.md` & `references/lenses-and-modes.md`:**
   - 5-Tier Constraint Classifier (`Normal ≠ Minimum`), Survivorship/Missing-Denominator check, 4th backsolve elimination question, VoI upper-bound rule, Minimax Regret note, `intervene` / `prevented` outcome scoring, optional handoff to `whats-next`, and portable scheduling docs. Move verbose detail into `references/` so `what-if/SKILL.md` stays crisp (`<= 11 KB`).

---

## 5. Benchmarks: Algorithmic Regression Suite + Live 4-Condition Ablation (`benchmarks/`)

- **`--mode deterministic` (renamed clearly as Algorithmic Regression Suite — `$0`, CI-ready):**
  - Verifies **independently calculated expected scores** (exact tolerances, NOT hand-waving) across **flip AND no-flip controls** plus invalid-input rejection:
    - Non-inversion regression (same stakes/prob: free `<7d` >> hours `30d` >> counsel `>90d`)
    - Whale vs. 1% scrap (tier + currency modes)
    - Deadline flip (`90d -> 7d` changes winner) AND no-flip control (`90d -> 60d` keeps winner)
    - Past-due hard deadline (does NOT boost lost cause) + deadline propagation to blocker
    - Cheaper equivalent flip
    - Dependency unblocker (blocked move ineligible; enabler cost subtracted; cycle rejected)
    - Unreliable evidence flip (`prob 0.85 -> 0.25`)
    - `already_achieved: true` -> `"stop"` (top-level and per-move dependency satisfaction)
    - Minimax regret (`Controlled expansion` regret `20` vs `65`/`60`)
    - VoI upper bound (`STOP_RESEARCHING` vs `CHECK_IMPERFECT_INFO` + break-even efficiency)
    - Prevented-disaster calibration (3 prevented warnings keep `downgrade_confidence=False`, report `prevented_rate` & `worst_case_odds_miss`)
    - `what-if` logic verifier (rejects `1.7x` vs `2.0x`, accepts `2.5x` profit parity with unit cost, rejects overlapping Pass/Kill on matching metric, ignores unrelated `%` metrics)
    - Cross-skill `suggest_what_if` handoff (both currency gated & irreversible tier cases)
  - Explicitly documented: proves algorithmic & verifier correctness, **NOT** end-to-end LLM judgment lift.
- **`--mode live --runner <cmd>` (4-condition ablation harness):**
  - Conditions: `unassisted`, `whats-next`, `what-if`, `both`.
  - Supports `--delivery workspace-install` and optional `--competitor`, paired tone-invariance (skeptical vs. hyped user wording) and evidence-sensitivity cases, randomized condition order, repeat count (`--trials`), predefined scoring rubric JSON, and raw transcript capture so blinded grading and `--mode score` (`scorecard.md` + `scorecard.json`, including `Losses`) work cleanly.

---

## 6. Release Packaging, Optional Sync & Standalone Tests (`tools/`, `tests/`)

- `tools/build_release.py --out-dir dist`: builds standalone `whats-next.zip` and `what-if.zip` (exactly ONE top-level skill dir per ZIP; excludes `__pycache__`, `*.pyc`, `.pytest_cache`, `.omx`, `.omc`, `.git`) plus `SHA256SUMS`.
- `tools/sync_skills.py --dest <dir>` (generic, optional, `SKILL_DEST_DIR` env var — zero hardcoded host paths): `--dry-run` default, `--apply` to mirror specified `--skill` folders, repeatable `--rename SRC=DST` (rewriting only frontmatter `name:` in destination `SKILL.md`, preserving line endings, and comparing SHA-256 against rendered bytes for idempotency), `--delete-stale` strictly opt-in (never deletes local edits unless explicitly requested!).
- `tests/test_release_packaging.py`:
  - Parses YAML frontmatter (`name` == dir name, non-empty `description`, Agent Skills spec compliance).
  - Enforces `whats-next/SKILL.md <= 7,168` bytes and checks all relative markdown links.
  - Generic leak scan across repo surfaces including `playground/`, `CONTRIBUTING.md`, `CHANGELOG.md`, and `.github/` (no `/home/<user>/`, `/Users/<user>/`, secret tokens, private emails).
  - Verifies `playground/index.html` is zero-external-URL self-contained and exposes all 6 scenario presets.
  - Extracts each ZIP into an isolated empty temp dir with clean env and NO sibling skill installed, verifies single top-level dir, runs that skill's pytest suite AND smoke-tests CLI commands from an unrelated cwd (`--help`, `rank`, `voi`, `check`, `--dry-run`).
  - Tests `sync_skills.py` idempotency, `--rename` frontmatter rewriting & idempotency, opt-in `--delete-stale`, and untouched sibling folders.
  - Tests live ablation blinding (`unassisted`, `whats-next`, `what-if`, `both`), `--delivery workspace-install`, `--competitor`, and `--mode score` scorecard output including `Losses`.

---

## Review Adjustments Applied
- Incorporated all high-severity findings from technical spec review and cold-read open-source developer simulation:
  - Fixed blocked-move recommendation bug, signed EV aggregation before clamping, strict DAG cycle/unknown-ID validation, conditional reachability probability, unit/cost mutual exclusion, hard-deadline physics, deadline propagation, sensitivity fragility margin, and EVPI upper-bound wording.
  - Hardened `prevented` outcome calibration against crying-wolf gaming (mandatory intervention, `intervene` subcommand, `prevented_rate`, `worst_case_odds_miss`).
  - Fixed break-even formula to support unit costs `(A - c_old) / (B - c_new)` with tight `0.05` tolerance and structured/metric-scoped Pass/Kill checks to eliminate false positives.
  - Removed sandbox-bypass hint from missing-`bwrap` errors, gated unsandboxed execution behind human env var + explicit runtime flag, switched custom Arena adapters to JSON arg arrays + timeout/output caps + privacy notice.
  - Removed private blocklist strings from public leak tests; renamed sync helper to generic `tools/sync_skills.py` with opt-in `--delete-stale`; separated Algorithmic Regression Suite from live 4-condition ablation evidence.
