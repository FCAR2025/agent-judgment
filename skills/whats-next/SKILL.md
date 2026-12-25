---
name: whats-next
description: Use when the user asks "what's next", "whats next", "what next", "what should we do next", "how do we close this out", "genius next steps", "genius moves", "next best steps", or "best next move" at a milestone, pause, or end of a session, chat, terminal, codebase task, pipeline run, email thread, deal, dispute, counsel thread, collection, or negotiation
---

# What's Next & Genius Next Steps

Give one clear recommendation first—in **plain, everyday English**—then show both a **Fast Option** (quickest practical finish) and a **Deep Option** (full clean closeout and hardening). Put paths, scripts, counts, radar telemetry, empty checks, and IDs only at the bottom under **Receipts**. Never invent counts, costs, file contents, or statuses.

Read [references/wave-contract.md](references/wave-contract.md) for `Standard` audits, `Execute` runs, thinking lenses, and `score_moves.py` rules.
Read [references/matter-mode.md](references/matter-mode.md) for an email thread, live deal, dispute, counsel thread, collection, or negotiation.

**Not for:** a single task already named word-for-word (just do it).

## Modes

| Trigger / context | Mode | Discovery | Output |
| :--- | :--- | :--- | :--- |
| `"what's next"`, `"close this out"`, `"quick"` (DEFAULT) | **Closeout** | Active session/chat/terminal state; `--fast` radar only if helpful | Recommendation-First contract below |
| `"propose genius moves"` codebase audit | **Standard** | Full radar (`--save-baseline`) + open every cited file | Plain-English choices first; scores & radar in **Receipts** |
| `"execute"`, `"build it"`, `"fast"`, `"deep"` | **Execute** | Run approved scope; `--diff` if baseline exists | Run tests/checks and prove deltas |
| Email, deal, dispute, counsel, collection, negotiation | **Matter** | Read live records first (verbatim quotes; no radar) | [references/matter-mode.md](references/matter-mode.md) rules; plain-English reply |

## Scope Gate (Chat-First)

- **Stay in this session:** Focus on what we set out to finish here; skip unrelated queues unless they block this work.
- **Live queues count:** Open work in a database, CRM, portal, or running job still counts even when a file scan is empty.
- **Open before citing:** Read every file, queue, or log before quoting numbers; mark anything unopened unchecked. Pass `--focus <relpath>` to bound scans.
- **Split free vs. paid/live:** Separate `$0.00` reversible work from paid steps (`unit count + cost`, or `NOT STATED`), unverified duration (`time: NOT STATED`), and live external actions (sends, filings, prod writes).
- **Check if done:** If the goal is already met, recommend **Stop**—do not invent chores.

```bash
python3 "<skill-dir>/scripts/genius_radar.py" --workspace <ws> --focus <relpath> --fast
python3 "<skill-dir>/scripts/genius_radar.py" --workspace <ws> --focus <relpath> --save-baseline "/tmp/genius_baseline.$(basename <ws>).json"
python3 "<skill-dir>/scripts/genius_radar.py" --workspace <ws> --focus <relpath> --diff "/tmp/genius_baseline.$(basename <ws>).json"
python3 "<skill-dir>/scripts/score_moves.py" rank moves.json --json
python3 "<skill-dir>/scripts/score_moves.py" voi decision.json --json
```

Use `score_moves.py rank` to compare moves, blockers, or deadlines, and `voi` before buying more research.

## Output Contract (Plain English First)

Write everything above **Receipts** in short, active sentences—no jargon, `snake_case`, or tool acronyms.

- **My Recommendation:** Pick **Fast**, **Deep**, **Stop**, or **Do Nothing** first, with one sentence on why and whether approval is needed.
- **Fast Option:** Quickest practical win, time (`time: NOT STATED` if unverified) and cost (`$0.00` or exact gate), and **what stays skipped**. *(If only one sensible move exists, say honestly why a second gear adds nothing.)*
- **Deep Option:** Full finish plus checks and hardening (`time: NOT STATED` if unverified). Split `$0.00` work from paid/live add-ons (with rollback and blast radius). For irreversible, option-closing, high-stakes, or high-uncertainty moves (`suggest_what_if: true`), offer an optional `what-if` stress test first.
- **Overlooked Adjacent Win** *(optional, max 1)*: Include only a directly related win verified in an opened local file, queue, or record. Omit if none exists.
- **Not Now / Keep Separate** *(optional)*: Name out-of-scope or deferred large proposals that are neither Fast, Deep, nor an adjacent win so they stay out of this run.
- **Your Call:** Reply handles (`fast`, `deep`, or `deep + approve <gate>`).
- **Receipts** *(bottom only)*: File links, counts, `score_moves.py` / `genius_radar.py` summaries, `NONE_FOUND` coverage, ask-vs-answer grid, and deadline table.

## Guardrails

| Do not | Instead |
| :--- | :--- |
| Open with `Mode + scope:`, `files_seen=`, `NONE_FOUND`, or field names | Open with **My Recommendation**; put telemetry in **Receipts**. |
| Give one list with no Fast vs. Deep choice | Always show **Fast Option** and **Deep Option** (or explain why one fits). |
| Hide cost, live sends, or irreversible risk | Split `$0.00` from gated steps; suggest `what-if` before risky Deep moves. |
| Pad with generic tips or unrelated queues | Omit **Overlooked Adjacent Win** unless locally verified. |

## Example

> **My Recommendation:** Pick **Deep** (`$0.00` free local run). Retrying 7 timed-out reports and filling 2 missing timezones completes all 36 weekly reports. Approval applies only if you ask for the paid API backfill.
>
> **Fast Option (`time: NOT STATED`, `$0.00`):** Fill 2 missing timezones and stage the 29 built reports. *Skips:* 7 timed-out reports, total check, and optional API backfill.
>
> **Deep Option (`time: NOT STATED`, `$0.00` free + gated backfill):** Retry 7 timed-out reports, fill 2 missing timezones, stage all 36 reports, and verify totals. *Optional add-on:* paid API backfill for sparse histories (cost: `NOT STATED`; time: `NOT STATED`).
>
> **Not Now / Keep Separate:** Rebuilding the scheduler from scratch—separate project, not needed for this week's publish.
>
> **Your Call:** Reply `fast`, `deep` (`$0.00` all 36), or `deep + quote backfill`.
>
> **Receipts:** `--fast`: `files_seen=184, data_files_seen=42, depth<=6`; `NONE_FOUND: Vectors 1–3`; `report_runs.jsonl` (36 total: 29 built, 7 `timeout`); `timezone` missing (2 of 29); `score_moves.py rank`: `recommendation=deep`, `fragile=false`, `suggest_what_if=false`.
