---
name: what-if
description: Use when the user asks "what if...", "run what-if on this", "what would have to be true to...", "what am I assuming", "spark what-if", "arena what-if", "what if we stopped/inverted/removed/10x'd...", "what if we had done...", or wants to test an alternate reality, reverse-engineer a 10x goal, stress-test a rival's counter-move, or simulate a shock on a business, deal, workflow, negotiation, or codebase
---

# What If v2.3 — Counterfactual, Backsolve & Blind Arena Engine

## Overview

**What If** breaks you out of your current frame—**forward** (flip one truth vs. doing nothing), **backward** (backsolve what must be true for a 10× goal), or **adversarially** (pit two blind lanes on identical pinned facts). It hunts natural experiments, runs safe shadow checks, tests Turn-2 counter-moves, and arms a self-scoring alarm ledger.

**Core principle:** Pin checked facts first, never invent baseline P&Ls or fake odds, test whether reality or a rival defeats the move, open with the plain answer, one number, and one move, and log date-settleable calls as bets.

**Not for:** failure-finding on a fixed plan (`premortem-pack`), scoping an idea (`brainstorming`, `ce-brainstorm`) *(optional external skills)*, or closing the active track (`whats-next`).

Read [references/lenses-and-modes.md](references/lenses-and-modes.md) for Flip Lenses, Constraint Classifier, Backsolve, VoI/Minimax Regret, Turn-2 Counter-Move, Blind Arena, anti-gaming, scheduling, and security notes.
Read [references/worked-examples.md](references/worked-examples.md) for Spark, Backsolve, and Software Shadow-Run examples.

---

## Choose a Gear & Direction

| User says / stakes | Gear | Output |
| :--- | :--- | :--- |
| `"quick"` / `"spark what-if"` | **Spark** | Top 3, Fork, Counter-move, Flip point, Play next |
| Standard `"what if..."` / `"what would have to be true..."` | **Full Fork** | Top 3 + full working under Receipts |
| `"arena"` / `"deep what-if"`, irreversible bet | **Arena** | Blind Bull vs. Counter-Player → Collision + Test |

- **Forward Fork:** Flip 1 broken pillar (max 3 in Pillar Sweep) and diff vs. doing nothing.
- **Reverse Backsolve:** Extract the 2–3 necessary conditions for a goal and expose the killing constraint.
- **Modifiers:** **Past Fork** (date in past → contemporary facts only; end with `"Next time we see sign S, do move M."`) and **Double Shock** (2 pillars → emergent interactions only).

---

## Mandatory Pipeline (Full Fork & Arena)

1. **Check the alarm ledger (when tools + ledger exist):** run `python3 "<skill-dir>/scripts/whatif_ledger.py" due --probe`. Treat relevant alarms as facts; otherwise note `Ledger: Not checked (no tools)` (or `Not logged` if unarmed).
2. **Pin the Base World (Hard Gate):** Gather up to **5 checked facts** from files, logs, git history, or user inputs.
   - **No facts, no fake P&L.** Put missing figures under `Unknowns`; name **what is held fixed**.
   - **Survivorship / Missing-Denominator check:** Ask what is absent from the sample (failures, drop-offs, unlogged runs, canceled batches) before trusting cited rates or past windows.
3. **Natural Experiments & Shadow-Run First:** Check history for accidental prior runs (add one comparability caveat). Execute safe read-only checks (`[ran]`); never edit live files or DBs during a what-if.
4. **Fork / Backsolve + Turn-2 Counter-Move:**
   - Classify blocking limits with the **5-tier Constraint Classifier** (Physical law, Statutory/legal, Contract/policy, Resource/capacity, **Historical norm**). Remember **`Normal ≠ Minimum`**: never declare a Historical norm impossible without checking expedited lanes and outliers.
   - In **Reverse Backsolve**, include the **4th reverse-reasoning question**: *"Could we eliminate this requirement entirely?"*
   - Rank pillars by `load × untestedness` (max 3) using `Negate/Remove`, `0x/10x`, `Actor Swap`, `Time Warp`, `Flip the Objective`.
   - Tag every chain link: `[ran]` > `[counted]` > `[read]` > `[user-stated]` > `[reasoned]` > `[guess]`. Stop at cash, a deadline, an irreversible door, a hard bottleneck, OR **2 `[guess]` links in a row**.
   - **Turn-2 Counter-Move:** State how the smartest rival/counterparty/system reacts—and whether your gain survives Turn 2.
5. **Competing Reality & Flip Point (or Blind Arena Clash):**
   - **Full Fork:** Build one strong competing reality matching the **same facts** that demands a **different action**, plus the 1 observation separating them. Hold strict **tone invariance**.
   - **VoI & Deep Uncertainty:** Buy extra research only when its upper bound (`EVPI`) exceeds research + delay cost; when odds are unknown, compare options by worst-case **Minimax Regret** across a complete shared scenario matrix instead of inventing `%` odds.
   - **Arena:** Show pinned facts + destination CLIs and wait for a yes before `whatif_arena.py` sends text to external AI CLIs (or use two blind subagents). Synthesize only the **Collision Point** and smallest **Distinguishing Test**.
6. **Write the close, then the top:**
   - **Our Move:** reversible test with disjoint `Pass signal`, `Kill rule` (identical units, plus inconclusive action), `Cost`, `Time`, `Decision it changes`.
   - **Outside Shock:** sign, threshold, due date, owner, and pre-written move.
   - **Top 3 lines first on the page:** `Plain answer` (≤70 words), `The number`, `Do now`. Add `Play next:` handles (`zoom`, `counter`, `stack <X>`, `backsolve <goal>`, `arm`, `arena`).
   - **Optional handoff:** When the user picks a winning plan to execute or close out, hand off cleanly to **`whats-next`** (stays standalone if absent).
7. **Arm the bet** when the user says `arm` or the call hinges on a dated sign.

---

## Output Contracts (Answer First, Working Under Receipts)

Every gear opens with **Plain answer** (2–3 short sentences, ≤70 words), **The number** (one checked figure + source, or `None checked yet: we need <number> from <place>.`), and **Do now** (one move, owner, kill result).

### Spark
```markdown
### What If (Spark)

**Plain answer:** <2–3 short sentences.>
**The number:** <One checked figure + source.>
**Do now:** <Move, owner, Pass, Kill, inconclusive.>

**Fork:** <Locked premise (or **Goal:**).>
**Counter-move:** <Turn-2 reaction.>
**Flip point:** <Reversing condition.>
**Play next:** `zoom` | `counter` | `stack <X>` | `backsolve <goal>` | `arm` | `arena`
```

### Full Fork (Default)
```markdown
### What If

**Plain answer:** <2–3 short sentences. "Nothing material changes" is valid.>
**The number:** <One checked figure + source.>
**Do now:** <Move, owner, kill result.>
**Play next:** `zoom` | `counter` | `stack <X>` | `backsolve <goal>` | `arm` | `arena`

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
**Play next:** `zoom` | `stack <X>` | `backsolve <goal>` | `arm`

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

*No fake `%` odds or `X/10` scores in answers.* Private bet odds (`1–99`, not `50`) live only in the ledger.

---

## Bets, Anti-Gaming & Portability

- **Bet:** Dated sign (`YYYY-MM-DD`) + odds (`1–99`, not `50`) + optional probe. `log` refuses already-showing signs, broken probes, or no 48h `settle` heartbeat.
- **Scheduling:** Run `settle` daily via `cron`, `launchd`, or `systemd`; otherwise pass `--allow-manual-settle` on `log`.
- **Probes:** Default `--probe-mode sandbox` needs `bwrap`, `prlimit`, and `sh` (`SANDBOX_UNAVAILABLE` ≠ `PROBE_ERROR`; no auto-fallback). Unsandboxed runs need **both** `WHATIF_ALLOW_UNSANDBOXED_PROBES=1` and `--probe-mode unsandboxed` (loud stderr warning).
- **Anti-gaming:** Log prior changes via `intervene --id ID --intervention "<change>"`, or score with `--outcome prevented --intervention "<change>"` (blank rejected). Prevented/intervened forks leave hit rate & Brier; `due --json` exposes `prevented_rate` and `worst_case_odds_miss`.
- **Arena:** Get explicit user consent (show pinned facts and destination CLIs, wait for a yes) before live runs send decision text off-host; stderr also warns. Custom `--bull-argv`/`--adversary-argv` JSON arrays run with `shell=False` and **full caller privileges**.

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
