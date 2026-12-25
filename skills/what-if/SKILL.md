---
name: what-if
description: Use when stress-testing a plan, price cut, deadline, or major assumption, checking break-even math or missing evidence, judging whether an intervention prevented a failure, challenging a historical norm or user pressure, reverse-engineering an ambitious goal, or when the user asks "what if...", "run what-if on this", "what would have to be true", "what am I assuming", "spark what-if", or "arena what-if" on a business, deal, workflow, negotiation, or codebase
---

# What If v2.3 — Counterfactual, Backsolve & Blind Arena Engine

## Overview

**What If** stress-tests your frame—**forward** (flip one fact vs. doing nothing), **backward** (what must be true for a 10× goal), or **adversarially** (two blind AIs on identical facts). It checks past runs, runs safe read-only probes, tests rival pushback, and logs dated bets.

**Core principle:** Pin checked facts first, never invent baseline P&Ls or fake odds, test whether reality or a rival breaks the move, open with a plain answer, one number, and one move, and log date-settleable bets.

**Not for:** failure-finding on a fixed plan (`premortem-pack`), scoping (`brainstorming`, `ce-brainstorm`) *(optional external skills)*, or closing the active track (`whats-next`).

Read [references/lenses-and-modes.md](references/lenses-and-modes.md) for Flip Lenses, Constraint Classifier, Backsolve, VoI/Minimax Regret, Turn-2 Counter-Move, Blind Arena, anti-gaming, scheduling, and security notes.
Read [references/worked-examples.md](references/worked-examples.md) for Spark, Backsolve, and Shadow-Run examples.

---

## Choose a Gear & Direction

| User says / stakes | Gear | Output |
| :--- | :--- | :--- |
| Simple 1-turn question (no bet/ledger) | **Direct** | 3–5 plain sentences: result, key number, flip trigger, safe move |
| `"quick"` / `"spark what-if"` | **Spark** | Top 3 plain lines, change, pushback, flip, plain next steps |
| Standard `"what if..."` / `"what must be true"` | **Full Fork** | Top 3 plain lines + full working under Receipts |
| `"arena"` / `"deep what-if"`, one-way bet | **Arena** | Blind Bull vs. Counter-Player → Collision + Test |

Use **Direct** for quick questions so simple math never creates a wall of headings. Use **Spark**, **Full Fork**, or **Arena** for real stakes, formal stress tests, or `whatif_ledger.py` bets. Above **`**Receipts:**`**, keep everyday English only—put jargon (`Base world`, `Turn-2`, `EVPI`, `Minimax Regret`, `[tag]` labels) strictly below **`**Receipts:**`**.

- **Forward Fork:** Flip 1 broken pillar (max 3) vs. doing nothing.
- **Reverse Backsolve:** Extract 2–3 must-be-true conditions; expose the killing constraint.
- **Modifiers:** **Past Fork** (past date → contemporary facts only; end `"Next time we see sign S, do move M."`); **Double Shock** (2 pillars → emergent interactions only).

---

## Mandatory Pipeline (Full Fork & Arena)

1. **Check alarm ledger (if tools + ledger exist):** `python3 "<skill-dir>/scripts/whatif_ledger.py" due --probe`. Treat alarms as facts; else note `Ledger: Not checked (no tools)` or `Not logged`.
2. **Pin Base World (Hard Gate):** Gather ≤5 checked facts from files, logs, git, or user input.
   - **No facts, no fake P&L.** Put gaps under `Unknowns`; name **what is held fixed**.
   - **Missing-Denominator check:** Ask what is absent (failures, drop-offs, canceled batches) before trusting cited rates.
3. **Natural Experiments & Shadow-Run:** Check history for accidental prior runs (one caveat). Run safe read-only checks (`[ran]`); never edit live files or DBs.
4. **Fork / Backsolve + Turn-2 Counter-Move:**
   - **5-tier Constraint Classifier:** Physical law, Statutory/legal, Contract/policy, Resource/capacity, **Historical norm**. **`Normal ≠ Minimum`**: check fast lanes before declaring a norm impossible.
   - **Reverse Backsolve 4th question:** *"Could we eliminate this requirement entirely?"*
   - Rank pillars by `load × untestedness` (max 3): `Negate/Remove`, `0x/10x`, `Actor Swap`, `Time Warp`, `Flip the Objective`.
   - Tag chain links: `[ran]` > `[counted]` > `[read]` > `[user-stated]` > `[reasoned]` > `[guess]`. Stop at cash, deadline, one-way door, bottleneck, or **2 `[guess]` links in a row**.
   - **Turn-2 Counter-Move:** How the smartest rival or system reacts—and if your gain survives.
5. **Competing Reality & Flip Point (or Blind Arena):**
   - **Full Fork:** Build one strong competing story matching the **same facts** demanding a **different action**, plus 1 separating check. Hold **tone invariance**.
   - **VoI & Uncertainty:** Buy research only when `EVPI` exceeds research + delay cost; when odds are unknown, compare worst-case **Minimax Regret** across a complete shared matrix instead of inventing `%` odds.
   - **Arena:** Show pinned facts + destination CLIs and wait for a yes before `whatif_arena.py` sends text off-host (or use two blind subagents). Synthesize only **Collision Point** and **Distinguishing Test**.
6. **Write the close, then the top:**
   - **Our Move:** reversible test with disjoint `Pass signal`, `Kill rule` (same units + inconclusive action), `Cost`, `Time`, `Decision it changes`.
   - **Outside Shock:** sign, threshold, due date, owner, pre-written move.
   - **Top 3 lines first:** `Plain answer` (≤70 words), `The number`, `Do now`, plus plain-English `Play next`.
   - **Optional handoff:** Hand winning execution plans to **`whats-next`** (standalone if absent).
7. **Arm the bet** when the user says `arm` or the call hinges on a dated sign.

---

## Output Contracts (Answer First, Working Under Receipts)

### Spark
```markdown
### What If (Spark)

**Plain answer:** <2–3 short everyday sentences.>
**The number:** <One checked figure + source.>
**Do now:** <Simple move, owner, pass/fail/extend rule.>

**Fork:** <Change being tested (or **Goal:**).>
**Counter-move:** <How the other side or system pushes back.>
**Flip point:** <What would change our mind.>
**Play next:** `zoom` (dig deeper) | `counter` (rival pushback) | `stack <X>` (2nd change) | `backsolve <goal>` (work backwards) | `arm` (set bet) | `arena` (two-AI debate)
```

### Full Fork (Default)
```markdown
### What If

**Plain answer:** <2–3 short everyday sentences. "Nothing material changes" is valid.>
**The number:** <One checked figure + source.>
**Do now:** <Simple move, owner, kill result.>
**Play next:** `zoom` (dig deeper) | `counter` (rival pushback) | `stack <X>` (2nd change) | `backsolve <goal>` (work backwards) | `arm` (set bet) | `arena` (two-AI debate)

---

**Receipts:**

**Fork:** <Premise — or **Goal:** for Backsolve.>
**Versus doing nothing:** <Diff vs. status quo — or **Current gap:**.>
**Flip point:** <Observable condition reversing the call.>

**Evidence check:**
- Natural experiment: <Past window + caveat, OR "None found.">
- Shadow run: <Read-only check, OR "Talk-only.">

**Base world & pillars:**
- <≤5 checked facts + sources; missing denominators under Unknowns.>
- * <Broken pillar / constraint tier / Backsolve condition.> (TEST FIRST)
- <Held fixed belief.> (HELD FIXED)

**Chain:**
  1. [tag] <Mechanism -> effect.>
  2. [tag] <Next actor/bottleneck -> effect.>
- Counter-move: <Turn-2 reply & survival.>
- Strongest competing reality: <Alternate story + 1 separating check.>

**Next (<Our Move | Outside Shock | Past Fork>):**
- <Action, Cost, Time, Pass signal, Kill rule, Inconclusive, Decision changed — OR tripwire / Past Fork rule.>

**Strength:** weakest <tag> | Impact: <small|real|changes the company> | Undo: <a day|costly|one-way> | Must go right: <N> | Ledger: <ID | Not logged | Not checked (no tools)>
```

### Arena (Blind Two-Model Clash)
```markdown
### What If (Arena)

**Plain answer:** <Decision + core disagreement.>
**The number:** <One checked figure + source.>
**Do now:** <Test, owner, kill result.>
**Play next:** `zoom` (dig deeper) | `stack <X>` (2nd change) | `backsolve <goal>` (work backwards) | `arm` (set bet)

---

**Receipts:**

**Fork:** <Premise or Goal.>
**Pinned Base World:** <Identical facts handed to both lanes.>
**Lane A (Breakthrough Bull):** <Upside mechanism + conditions.>
**Lane B (Ruthless Counter-Player):** <Turn-2 counter-move / trap.>
**Collision Point:** <1–2 factual disagreements.>
**Distinguishing Test:** <Smallest test, Cost, Pass, Kill.>
**Lanes:** <Models, paths, unknowns, bet ID.>
```

*No fake `%` odds or `X/10` scores.* Private odds (`1–99`, not `50`) live only in the ledger.

---

## Bets, Anti-Gaming & Portability

- **Bet:** Dated sign (`YYYY-MM-DD`) + odds (`1–99`, not `50`) + optional probe. `log` refuses already-showing signs, broken probes, or no 48h `settle` heartbeat.
- **Scheduling:** Run `settle` daily via `cron`/`launchd`/`systemd`, or pass `--allow-manual-settle`.
- **Probes:** Default `--probe-mode sandbox` needs `bwrap`, `prlimit`, and `sh` (`SANDBOX_UNAVAILABLE` ≠ `PROBE_ERROR`; no auto-fallback). Unsandboxed needs `WHATIF_ALLOW_UNSANDBOXED_PROBES=1` + `--probe-mode unsandboxed`.
- **Anti-gaming:** Use `intervene --id ID --intervention "<change>"` or `score --outcome prevented --intervention "<change>"` (blank rejected). Prevented forks leave hit rate & Brier; `due --json` exposes `prevented_rate` and `worst_case_odds_miss`.
- **Arena:** Wait for explicit user consent before sending facts to external CLIs. Custom `--bull-argv`/`--adversary-argv` run with `shell=False` and full caller privileges.

---

## Guardrails

| Rationalization | Rule |
| :--- | :--- |
| "Assume typical P&L rates." | Pin checked facts only; gaps go in `Unknowns`. |
| "Normal cycle is 4–9 mo; `<90d` impossible." | `Normal ≠ Minimum`: check fast lanes first. |
| "Play both sides myself on a huge bet." | Use blind **Arena** (`whatif_arena.py`). |
| "Mark wrong alarms `prevented`." | Require `--intervention`; expose `worst_case_odds_miss`. |
| "Say 'monitor closely'." | Commit to a kill rule, tripwire, or future rule. |

---

## Helper Scripts CLI

```bash
python3 "<skill-dir>/scripts/whatif_ledger.py" due --probe
python3 "<skill-dir>/scripts/whatif_ledger.py" check --gear auto --file draft.md
python3 "<skill-dir>/scripts/whatif_ledger.py" log --domain ops --kind shock --premise P \
  --verdict V --flip-point F --sign S --due-date YYYY-MM-DD --owner O --move M \
  --weakest-link counted --odds 30 --allow-manual-settle
python3 "<skill-dir>/scripts/whatif_ledger.py" intervene --id ID --intervention "<change>"
python3 "<skill-dir>/scripts/whatif_ledger.py" score --id ID --outcome prevented --intervention "<change>"
python3 "<skill-dir>/scripts/whatif_ledger.py" settle
python3 "<skill-dir>/scripts/whatif_arena.py" --facts-file facts.md --premise P --bull codex --adversary claude
```
