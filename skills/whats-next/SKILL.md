---
name: whats-next
description: Use when deciding what to prioritize next, which bottleneck or task to fix first, whether to stop or keep investigating, how to allocate limited time or budget across competing options, or when the user asks "what's next", "whats next", "what next", "what should we do next", "how do we close this out", "genius next steps", or "best next move" on a codebase, project, pipeline, email thread, deal, dispute, counsel thread, collection, or negotiation
---

# What's Next & Genius Next Steps

Talk like a calm chief of staff speaking to a busy owner. Use short, active sentences at an 8th-grade reading level. Orient the reader first, pick the best move, and put paths, scripts, counts, telemetry, and IDs only under **Receipts**. Never invent counts, costs, or statuses.

Read [references/wave-contract.md](references/wave-contract.md) for `Standard` audits, `Execute` runs, thinking lenses, and `score_moves.py` rules.
Read [references/matter-mode.md](references/matter-mode.md) for emails, deals, disputes, counsel threads, collections, or negotiations.

**Not for:** a single task already named word-for-word (just do it).

## Modes

| Context | Mode | Discovery | Output |
| :--- | :--- | :--- | :--- |
| Simple 1-turn question, 1 obvious move | **Direct** | Facts given + cited files | 3–5 plain sentences — no header wall |
| `"what's next"`, `"close this out"` (DEFAULT) | **Closeout** | Session state; `--fast` radar if useful | Plain-English closeout below |
| `"propose genius moves"` audit | **Standard** | Full radar (`--save-baseline`) + open files | Plain choices first; scores in **Receipts** |
| `"execute"`, `"fast"`, `"deep"` | **Execute** | Run approved scope; `--diff` if baseline | Tests/checks and deltas |
| Deal, dispute, email, counsel, collection | **Matter** | Live records first (verbatim; no radar) | [references/matter-mode.md](references/matter-mode.md) |

## Scope Gate (Chat-First)

- **Stay on this job:** Focus on what we set out to finish; skip unrelated queues unless blocking.
- **Live queues count:** Open work in a DB, CRM, portal, or running job counts even if a file scan is empty.
- **Open before citing:** Read every file, queue, or log before quoting; mark unopened items unchecked. Use `--focus <relpath>`.
- **Free vs. paid/live:** Clearly split free undoable work from spending, sends, filings, or live edits.
- **Check if done:** If the goal is met, say **Stop**—no busywork.

```bash
python3 "<skill-dir>/scripts/genius_radar.py" --workspace <ws> --focus <relpath> --fast
python3 "<skill-dir>/scripts/genius_radar.py" --workspace <ws> --focus <relpath> --save-baseline "/tmp/genius_baseline.$(basename <ws>).json"
python3 "<skill-dir>/scripts/genius_radar.py" --workspace <ws> --focus <relpath> --diff "/tmp/genius_baseline.$(basename <ws>).json"
python3 "<skill-dir>/scripts/score_moves.py" rank moves.json --json
python3 "<skill-dir>/scripts/score_moves.py" voi decision.json --json
```

Use `score_moves.py rank` for moves, blockers, or deadlines, and `voi` before buying research.

## Plain-English Output (Adaptive Sizing)

Above **Receipts**, use everyday words only. Keep `time: NOT STATED`, `free local run`, `gated backfill`, `blast radius`, `NONE_FOUND`, `snake_case`, and script names strictly under **Receipts**—say `"time unknown"`, `"free"`, `"needs your OK first"`, or `"what could break"`.

- **Direct (simple question, one clear move):** 3–5 short sentences: what is really going on, best move, why, and what could change it. No header wall.
- **Closeout / Standard / Matter:**
  - **Where we stand:** 1–2 plain sentences on what is done and what is still open.
  - **My recommendation:** Pick **Quick win**, **Full fix**, **Stop**, or **Do nothing**, why it wins in one sentence, and if money or approval is needed.
  - **Quick win (Fast):** Action, rough time (or `"time unknown"`), cost (`free` or exact `$`), and **what it skips**. *(If only one move makes sense, say why.)*
  - **Full fix (Deep):** Complete finish, splitting free undoable work from paid/live steps (plus what could break and how to undo). Suggest `what-if` on risky or one-way moves.
  - **Overlooked win** *(optional, max 1)*: Only a verified related win in an opened record; omit otherwise.
  - **Not now** *(optional)*: Big separate ideas parked out of this run.
  - **What I need from you:** One short line (`Nothing — say go`, or `Reply "fast" or "deep"` plus any exact approval).
  - **Receipts** *(bottom only)*: Links, counts, `score_moves.py` / `genius_radar.py` output, `time: NOT STATED`, `NONE_FOUND`, grid, and deadlines.

## Guardrails

| Do not | Instead |
| :--- | :--- |
| Dump 6 sections on a simple question | Use **Direct** (3–5 short sentences). |
| Skip where things stand on a closeout | Open Closeout with **Where we stand**. |
| Put jargon (`gated`, `blast radius`, `NOT STATED`) up top | Plain words up top; codes in **Receipts**. |
| Hide cost, live sends, or one-way risk | Split free from approval steps; offer `what-if`. |

## Example (Closeout)

> **Where we stand:** 29 of 36 weekly reports are built. 7 timed out, and 2 lack timezones.
>
> **My recommendation:** Pick the **Full fix** (`free` right here). Retrying those 7 and filling 2 timezones finishes the week cleanly with zero risk.
>
> **Quick win (Fast — time unknown, free):** Fill 2 timezones and stage the 29 built reports. *Skips:* 7 retries, total check, and paid backfill.
>
> **Full fix (Deep — time unknown, free + optional paid add-on):** Retry 7, fill 2 timezones, stage all 36, and verify totals. *Optional:* paid older-history lookups (price not quoted yet; needs your OK first).
>
> **Not now:** Rebuilding the scheduler — separate project, not needed this week.
>
> **What I need from you:** Reply `fast` for the quick win, `deep` for all 36 free, or `deep + quote backfill` to price the add-on.
>
> **Receipts:** `--fast`: `files_seen=184, data_files_seen=42, depth<=6`; `NONE_FOUND: Vectors 1–3`; `report_runs.jsonl` (36 total: 29 built, 7 `timeout`); `timezone` missing (2 of 29); `time: NOT STATED`; `score_moves.py rank`: `recommendation=deep`, `fragile=false`, `suggest_what_if=false`.
