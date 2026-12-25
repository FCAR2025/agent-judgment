# What If v2.3 — Lenses, Backsolve, Counter-Move, Arena & Radar Probes

## 1. The Five Mechanical Flip Lenses (For Pillar Sweep)

Extract 5–7 load-bearing beliefs in the form **"This plan only works if ___ stays true."**
Rank by **Load** (harm/upside if false) × **Untestedness**. Flip **at most the top 3**:

| Lens | Mechanical Move | What It Exposes |
| :--- | :--- | :--- |
| **Negate / Remove** | Turn a core truth false, or delete an "essential" step, middleman, cache, or rule. | Single points of failure AND dead-weight ritual steps nobody dared cut. |
| **Zero or Ten (`0x` / `10x`)** | Push volume, budget, traffic, or staff to `0` or `10×` overnight. | Where linear scaling snaps, which downstream queue chokes, or what becomes free at zero. |
| **Actor Swap / Transfer** | Key person, vendor, regulator, or counterparty leaves, flips incentives, or takes over a step. | Hidden power shifts, counterparty reactions, and ownership leverage. |
| **Time Warp** | Compress a deadline 10× faster OR delay cash/approvals by 6 months. | Cash troughs, ramp lags, and clock traps invisible in steady-state math. |
| **Flip the Objective** | Change what "winning" measures (e.g., signed deals → collected cash per staff-day; speed → end-to-end completion). | When local optimization actively destroys the real goal. |

---

## 2. Five-Tier Constraint Classifier (`Normal ≠ Minimum`)

Never call a path "impossible" until you classify the blocking constraint. Most "impossible" limits are actually **Historical norms** that hide expedited lanes or alternative structures.

| Tier | Examples | Can you beat or bypass it? |
| :--- | :--- | :--- |
| **1. Physical / mathematical law** | Conservation laws, arithmetic (`30% -> 15%` at zero cost needs `2×` volume). | No — work around it. |
| **2. Statutory / legal hard limit** | Mandatory waiting period, enacted filing deadline, court rule. | Only with an explicit statutory exception or different jurisdiction/structure. |
| **3. Contract / policy** | SLA, vendor term, internal approval rule, credit covenant. | Renegotiate, waive, or re-sequence. |
| **4. Resource / capacity** | Fixed headcount, budget cap, rate limit, single bottleneck queue. | Reallocate, automate, outsource, or finance. |
| **5. Historical norm** | "Payouts normally take 4–9 months", "sales always take 60 days". | **Test first.** Check expedited lanes, outliers, and fastest-decile cases. |

---

## 3. Reverse What-If (Backsolve Protocol)

Trigger: *"What would have to be true to [hit ambitious 10× goal]?"* or user replies `backsolve <goal>`.

1. **Lock the Goal & Classify Constraints** using the 5-tier table above. Treat Historical norms as testable hypotheses (`Normal ≠ Minimum`), never as hard impossibilities.
2. **Ask all four reverse-reasoning questions:**
   - What must be true mathematically for this goal to hold?
   - Which existing asset, fast lane, or outlier already meets part of it?
   - What single bottleneck kills the goal first if it fails?
   - **Could we eliminate this requirement entirely?** *(Example: replace waiting for a full payout cycle with advance financing, milestone billing, or direct settlement.)*
3. **Extract the 2–3 Necessary Conditions** (`"To hit G, condition C1 AND C2 must hold"`).
4. **Audit which conditions are already true or cheaply hackable today.**
5. **Close with the single cheapest check** on the **most doubtful condition first** (fail fast before spending time on easier conditions), using disjoint Pass/Kill thresholds in identical units plus an inconclusive action.

---

## 4. Survivorship Check, VoI Upper Bound & Minimax Regret

- **Survivorship / Missing Denominator (Step 2):** Before trusting any cited win rate, outage window, or past success, ask what is *missing* from the sample (failed attempts, dropped leads, unlogged batches, canceled runs). Record gaps under `Unknowns`.
- **Value of Information (VoI) Upper Bound:** Extra research only helps if the answer can change your decision. Even perfect information has an upper bound (`EVPI = EV_with_perfect_info - EV_without_info`). Subtract both direct research cost and delay cost; if `EVPI <= info_cost + delay_cost` (or the same choice wins in every scenario), **stop researching** and act. Real imperfect signals capture less than EVPI, so only buy research that clears its break-even efficiency (`total_cost / EVPI`).
- **Minimax Regret (Deep Uncertainty):** When scenario odds are genuinely unknown (do not invent fake `%` odds!), compare options by **worst-case regret** across a complete shared scenario set: `regret(option, scenario) = best_payoff_in_scenario - option_payoff`. Pick the option with the lowest maximum regret, noting that minimax regret is sensitive to adding or removing irrelevant alternatives.

---

## 5. Turn-2 Adversarial Counter-Move (Game Theory)

Most forecasts fail because they assume the world sits still after Turn 1. Whenever the fork involves a competitor, counterparty, regulator, customer segment, or dynamic system:

- **Turn 1 (Your move):** State what directly changes when you act.
- **Turn 2 (Smartest adversary's best reply):** Ask: *"If the sharpest rival or counterparty watches us do this for 14 days, what is their highest-leverage counter-move?"* Check both **direct copying** (matching a price cut) and **asymmetric counters** (credibility attack, locking scarce capacity/partners, selective discounts on top accounts).
- **Survival test:** Does your advantage survive Turn 2 because of a structural edge rivals cannot copy (cost stack, speed, data, exclusive access)—or does Turn 2 erase the gain?

---

## 6. Blind Fork Arena Protocol (`whatif_arena.py`)

Use **Arena** gear on irreversible, high-stakes, or emotionally charged decisions—or when the user replies `arena`.

1. **Pin facts into one neutral file** (`pinned-facts.md`): verified numbers, constraints, and locked premise only. Strip your own opinion or preferred verdict.
2. **Dispatch two independent blind lanes in parallel:**
   - Supported lanes: `codex`, `claude`, `claude-sonnet`, `gemini`, `muse`, `custom`.
   - Default `--workspace` is the current working directory (`Path.cwd()`).
   - Model selection: pass `--bull-model` / `--adversary-model`, or set `WHATIF_CODEX_MODEL`, `WHATIF_CLAUDE_MODEL`, `WHATIF_GEMINI_MODEL`, or `WHATIF_MUSE_MODEL`. Otherwise each CLI uses its own configured default (no hardcoded private model names).
   - Custom adapters: `--bull-argv '["my-cli","--flag"]'` / `--adversary-argv '[...]'` (JSON array executed with `shell=False`, prompt on stdin, timeout + 64 KiB stdout/stderr cap).
   - **Security warning:** Custom adapters run with the caller's full OS privileges. Only pass executables you trust.
   - **Privacy notice:** Live runs print a stderr warning before dispatching facts because external CLI vendors may send prompts off-host. Do not include secrets or unredacted sensitive data. (Skipped on `--dry-run` / `--mock-json`.)
3. **Synthesize the Collision Only:** Isolate the exact **1–2 factual claims where Lane A and Lane B directly contradict each other**, and design the smallest **Distinguishing Test** that settles that contradiction.

---

## 7. Bets, Probes, Anti-Gaming & Portable Scheduling (`whatif_ledger.py`)

When the user replies `arm`, or a call rests on something a date will settle, log it as a bet. Attach a **read-only probe** whenever a local file, log, or SQLite DB can measure the sign.

- **Operators:** `lt`, `le`, `gt`, `ge`, `eq`, `ne`, `contains`, `exit_nonzero`.
- **Sandbox isolation (default `--probe-mode sandbox`):** Probes run under `bwrap` + `prlimit` (1 GiB cap, read-only root, no network, empty `/run`). Missing `bwrap`/`prlimit`/`sh` or blocked user namespaces reports `SANDBOX_UNAVAILABLE`, distinct from `PROBE_ERROR`, and never falls back automatically.
- **Human-gated unsandboxed mode:** Unsandboxed execution is disabled unless a human operator **both** sets `WHATIF_ALLOW_UNSANDBOXED_PROBES=1` **and** passes `--probe-mode unsandboxed` at runtime. It prints a loud warning to stderr before every probe run.
- **Portable scheduling:** `log` refuses bets if no `settle` heartbeat ran in the last 48 hours. Schedule `python3 "<skill-dir>/scripts/whatif_ledger.py" settle` via:
  - **cron:** `0 8 * * * /usr/bin/python3 /path/to/what-if/scripts/whatif_ledger.py settle`
  - **launchd (macOS):** a daily `StartCalendarInterval` agent running the same command
  - **systemd (Linux):** a daily `.timer` + `.service`
  - **Manual mode:** pass `--allow-manual-settle` on `log` when no scheduler is installed; run `settle` or `due --probe` by hand.
- **Anti-gaming intervention censoring (`intervene` / `prevented`):**
  - Prefer logging interventions **before** the outcome is known: `whatif_ledger.py intervene --id <id> --intervention "<what materially changed>"`.
  - When grading a fork stopped by a real intervention, use `score --id <id> --outcome prevented --intervention "<what materially changed>"` (blank `--intervention` is rejected with exit `2`).
  - Forks with `outcome == "prevented"` or `intervened_before_outcome == true` are excluded from `right`, `wrong`, `resolved`, `hit_rate`, `odds_miss`, and `downgrade_confidence`. To prevent hiding false alarms, `due --json` always exposes `prevented`, `prevented_rate`, and `worst_case_odds_miss` (Brier score if every prevented warning had been `wrong`).

---

## 8. Logic Consistency & Break-Even Checks (`whatif_checks.py`)

`whatif_ledger.py check` runs three deterministic checks alongside section/tag hygiene:

1. **Structured thresholds (ERROR on overlap, WARNING on unhandled gap):** Supply optional JSON or key-value lines (`metric=..., op=..., value=..., unit=..., checkpoint=...`, optional `unit_cost_old`, `unit_cost_new`). Matching `(metric, unit, checkpoint)` intervals are tested with closed/open endpoints (`>= 3` intersects `<= 3`).
2. **Conservative prose fallback:** Compares primary `Pass signal` vs. `Kill rule` clauses (stripping parenthetical/bracket annotations first) only when both share the same normalized unit and overlapping metric stems (`conversion >= 3%` vs. `churn > 5%` never collides). Emits ERROR on identical-metric contradictions and WARNING on ambiguous overlaps.
3. **Break-even check:** When text pairs an explicit fee/price/rate drop (`A -> B`, `A > B > 0`) with an explicit `break-even` multiple `Mx`, checks `expected = (A - cost_old) / (B - cost_new)` (costs default to `0` for revenue parity; flags error if `B <= cost_new`) within `5%` relative tolerance. Also flags a `Kill rule` multiple strictly below break-even (ERROR when unambiguous, WARNING when an explicit ramp checkpoint or cost/margin offset is stated).

---

## 9. Natural Experiments, Shadow Runs, Past Fork & Double Shock

- **Natural / Accidental Experiments:** Scan logs, git history, past outages, or prior deals for a window when a version of this fork *already happened accidentally*. Always attach **one comparability caveat**.
- **Safe Shadow Runs:** Run read-only tests, dry-runs, row counts, or scratch-copy checks (`[ran]`). Never modify live files, DBs, or external systems during a what-if.
- **Past Fork:** Pin the historical decision date; quarantine post-decision events into `Post-decision shock`; end with `"Next time we see sign S, do move M (owned by O)."`.
- **Double Shock:** Cap at **2 variables** (`X` and `Y`). Note `X alone` and `Y alone` briefly, then spend the chain only on the **emergent interaction** neither causes alone.

---

## 10. Playable Branch Handles & Optional Cross-Skill Handoff

| Handle | Action |
| :--- | :--- |
| `zoom` (or `zoom <link>`) | Dig one level deeper, inspect files, or run a safe shadow-run on the weakest link. |
| `counter` | Run a focused Turn-2 Adversarial Counter-Move war-game on the current move. |
| `stack <X>` | Lock the current fork as the new base world and layer twist `<X>` on top. |
| `backsolve <goal>` | Flip direction into Reverse What-If starting from `<goal>`. |
| `arm` | Log the current call as a bet with sign, due date, owner, move, odds, and optional probe. |
| `arena` | Pin current facts and run the blind two-model `whatif_arena.py` clash. |

**Optional handoff:** When the user finishes exploring and chooses a winning option to execute, prioritize, or close out, hand off cleanly to **`whats-next`** (passing the pinned facts, winning move, kill rule, and due date). `what-if` stays completely standalone if `whats-next` is not installed.
