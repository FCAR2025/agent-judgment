# What If v2.3 — Worked Examples

Three concise worked examples across **Spark**, **Reverse Backsolve**, and **Software Shadow-Run**.

---

## Example 1: Spark Gear (Pricing Counter-Move)

**Prompt:** *"Spark what-if: 4 rival service agencies charge 30% on the same prospect list, and our variable cost per client is zero. What if we drop our fee to 15%?"*

### What If (Spark)

**Plain answer:** Do not cut the fee across the whole market yet. Halving a 30% fee with zero variable cost doubles the volume needed just to stay flat, and four rivals can copy the price in two weeks. Test it in one segment first.
**The number:** 2x: the break-even revenue multiple at 15% vs. 30% with zero variable cost (`30 / 15 = 2.0x`).
**Do now:** Split 100 matched prospects in one segment, half at 15% and half at 30%. Pass signal: >= 2.2x signed clients. Kill rule: < 2.0x signed clients. Between 2.0x and 2.2x, extend test 14 days.

**Fork:** Drop our service-agency fee from 30% to 15% on the same prospect list where 4 rival agencies charge 30% (zero variable cost per client).
**Counter-move:** Rivals spot your 15% offer within 2 weeks, match 15% selectively on top accounts, and tell prospects that a half-price agency cuts corners.
**Flip point:** Your delivery workflow runs far cheaper per account than manual rivals, AND buyers pick on price rather than trust or turnaround speed.
**Play next:** `zoom` | `counter` | `stack <X>` | `backsolve <goal>` | `arm` | `arena`

---

## Example 2: Reverse Backsolve ("What Would Have to Be True?")

**Prompt:** *"We run a 6-person claims-recovery agency where payouts normally take 4 to 9 months. What would have to be true to 3× collected cash in the next 90 days without hiring anyone?"*

### What If (Backsolve)

**Plain answer:** Standard-track new files rarely clear inside 90 days under the historical norm (4 to 9 months), so do not bet solely on cold outreach. Check already-filed cases, expedited payout lanes, and fee advances before assuming the 90-day clock rules out new deals.
**The number:** 120 to 270 days: the historical norm for standard payouts, against your 90-day target (your own figures — not a proven minimum).
**Do now:** Audit every filed and near-filed case plus every expedited lane today. Pass signal: >= 4.5x quarterly cash in ready fees. Kill rule: < 3.0x quarterly cash. Between 3.0x and 4.5x quarterly cash, audit the top 5 stalled files before pivoting.
**Play next:** `zoom` | `counter` | `stack <X>` | `arm` | `arena`

---

**Receipts:**

**Goal:** Collect 3× current quarterly cash in the next 90 days with the same 6 people.
**Current gap:** The historical payout norm (`120–270 days`) exceeds the `90-day` target clock, though normal time is not a proven minimum.
**Flip point:** At least 3× current quarterly cash is reachable inside 90 days through already-filed cases, expedited lanes, or fee-advance structures.

**Evidence check:**
- Natural experiment: Not checked — prompt inputs only. Inspect your fastest past payout month to see which cases closed early and why.
- Shadow run: Talk-only (`[counted]` clock comparison: `90-day` target vs. `120–270 day` historical norm).

**Base world & pillars:**
- Team size is fixed at 6 people (zero new hires).
- Standard payout window is 4 to 9 months (`120–270 days`).
- Constraint classification (5-tier):
  - **Historical norm:** `4–9 month` payout cycle (`Normal ≠ Minimum` — verify whether expedited queues, direct-settlement offices, or short-track filings beat 90 days before calling `<90d` impossible).
  - **Resource / capacity:** `6` staff with zero new hires.
  - **Unknown legal/contract limit:** Whether statutory waiting periods actually lock specific jurisdictions past 90 days.
- Missing facts (NOT invented): current quarterly collected cash, dollar value of already-filed fees, days since filing per case, and share of stalled files.
- Required conditions:
  - * Condition 1: Enough fees sit in filed/ready cases, expedited lanes, or advance-eligible files to clear 3× quarterly cash inside 90 days. (TEST FIRST)
  - * Condition 2: Shifting hours from cold acquisition to clearing stalled files speeds payouts without raising rejection defects. (TEST SECOND)
  - * 4th reverse-reasoning check — *"Could we eliminate this requirement entirely?"* Test whether verified-claim advances, milestone retainers, or direct-settlement payouts eliminate the need to wait the full payout cycle at all.
  - Team stays at 6 people. (HELD FIXED)

**Chain:**
  1. [counted] Under the `120–270 day` historical norm, standard-track deals signed today miss the 90-day window — unless an expedited lane exists or the wait requirement is eliminated.
  2. [reasoned] Therefore 90-day cash must come from already-filed cases clearing bottlenecks, verified sub-90-day fast lanes, or advance financing that removes the wait.
  3. [guess] A meaningful slice of filed cases is stuck on fixable admin paperwork rather than hard calendar holds.
- Counter-move: Pulling staff off acquisition for 90 days starves months 5–9 of new pipeline unless hours are capped, and rushed packets risk clerical rejections.
- Strongest competing reality: The existing pipeline does NOT hold 3× quarterly cash even at full clearance, AND no expedited lane clears `<90d`. **One observation tells them apart:** sum expected fees across filed/ready cases plus verified fast-lane eligible files today.

**Next (Our Move — reversible test):**
- Action: Build one live ledger of every signed and filed case (`date signed`, `date filed`, `expected fee`, `blocking item`, `constraint tier`) and check which jurisdictions offer expedited or advance options.
- Cost & Time: `$0.00`, ~2 hours.
- Pass signal: >= 4.5x quarterly cash in filed/ready fees (with at least 30% stuck on fixable admin blockers).
- Kill rule: < 3.0x quarterly cash in filed/ready fees — pivot to `backsolve` on expedited acquisition lanes or eliminating the wait via advances.
- Inconclusive (`3.0x..4.5x` quarterly cash): audit the top 5 stalled files before pivoting.
- Decision it changes: Prevents betting 90 days on a single lever before checking whether the pipeline, fast lanes, or requirement elimination can hit the clock.

**Sources & strength:**
- Checked facts & sources: User prompt inputs only (`6` people, `4–9 month` historical norm, `90-day` target, `0` hires). Zero fake P&L numbers invented.
- Locked premise: Collect 3× current quarterly cash in the next 90 days with the same 6 people.
- Held fixed: Headcount (`6`).
- Unknowns: Current quarterly cash, total expected fees in filed cases, statutory minimum hold per jurisdiction, advance-financing terms, share of admin-stalled files.
- Chain strength: `[guess]` (step 3) | Impact: `changes the company` | Undo: `a day` (audit) / `costly` (90-day staff shift) | Must go right: `2` (pipeline/fast-lane capacity + defect-free clearing).
- Ledger: Not logged.

---

## Example 3: Software / Codebase Shadow-Run + Natural Experiment

**Prompt:** *"In `whatif-fixture/`, what if we removed `cache.json`?"*

### What If

**Plain answer:** Turn the cache off. It puts one wrong dollar number in every run and saves nine seconds nobody needs. When it broke for three days in November, the job ran fine.
**The number:** 9 seconds slower, inside a 300-second limit (`ops_log.txt:1-6`, `worker.py:5`).
**Do now:** Turn it off behind a switch for three runs. Turn it back on if a run passes 200 seconds.
**Play next:** `zoom` | `counter` | `stack <X>` | `backsolve <goal>` | `arm` | `arena`

---

**Receipts:**

**Fork:** Remove `cache.json` and the cache lookup path from the batch worker.
**Versus doing nothing:** Trades ~9s of 248s unused margin to eliminate 1 stale-amount bug every run.
**Flip point:** Live upstream lookups rate-limit or push batch runtime over 200s on peak-volume days.

**Evidence check:**
- Natural experiment: `ops_log.txt` records 3 days of `redis_outage_fallback` (`2026-11-12` to `11-14`) with `cache_enabled=false`, 50–52s runtime, 0 errors, 0 stale bugs. *Caveat:* item counts per batch are not logged.
- Shadow run: Ran `python3 -B -m unittest discover -s whatif-fixture -v` (2 tests OK, 0 files touched): uncached path returns live `12500` vs. stale `9800`.

**Base world & pillars:**
- Cached runs: 41–43s, 1 stale bug/run (`ops_log.txt:1,2,6`).
- Uncached runs: 50–52s, 0 errors, 0 stale bugs (`ops_log.txt:3-5`).
- `SLA_SECONDS = 300` (`worker.py:5`); `use_cache` arg passed by `test_worker.py:6,11`.
- Pillars:
  - * This worker needs `cache.json` to stay under the 300s SLA. (BROKEN)
  - Caller signature compatibility (`use_cache` parameter) stays intact during rollout. (HELD FIXED)

**Fork diff & chain:**
- Base -> Fork: `42s / 1 stale bug` -> `51s / 0 stale bugs`; `test_cache_returns_stale_p102` retires.
- Chain:
  1. [counted] Mean runtime rises 9s (`42s -> 51s`), leaving 248s below SLA while eliminating stale bugs.
  2. [ran] `test_no_cache_returns_live_values` proves the uncached path returns live `12500`.
  3. [reasoned] Dropping `use_cache` from signatures breaks callers unless defaulted/ignored during transition.
  4. [guess] Upstream absorbs 100% cache-miss load at peak without throttling.
- Counter-move: Upstream API could tighten per-minute rate limits once cache-miss requests jump, causing silent retries or timeouts on peak batches.
- Strongest competing reality: Nov 12–14 had small batches; peak batches breach 300s without cache. Compare Nov 12–14 batch item counts against cached days to tell them apart.

**Next (Our Move — reversible test):**
- Action: Default `use_cache=False` behind a flag for 3 runs while logging batch size; keep `use_cache` signature.
- Cost & Time: `$0.00`, 15 minutes.
- Pass signal: Runtime < 120s, errors = 0, stale bugs = 0 across 3 runs.
- Kill rule: Flip back to `use_cache=True` immediately if runtime > 200s or any upstream error occurs.
- Inconclusive (`120s..200s`): inspect batch sizes and extend 3 more runs.
- Decision it changes: Permanently delete `cache.json` and simplify `worker.py`.

**Sources & strength:**
- Checked facts & sources: `worker.py:5-15`, `cache.json:1`, `ops_log.txt:1-6`, `test_worker.py:1-13`.
- Locked premise: Remove `cache.json` and the cache lookup path from the batch worker.
- Held fixed: Schedule, 300s SLA, caller compatibility.
- Unknowns: Batch item counts on Nov 12–14; real upstream rate limits.
- Chain strength: `[guess]` (step 4) | Impact: `real` | Undo: `a day` | Must go right: `1`.
- Ledger: Not logged (reply `arm` to attach a live runtime probe on `ops_log.txt`).
