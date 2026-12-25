# Integration & Situational Activation Guide

Both skills work cleanly on their own with zero runtime dependency on each other. Use this table to decide which skill (or lens) fits the moment, and how to wire optional handoffs safely.

## Situational Activation Table

| Situation | Primary Skill | Move / Lens to Trigger |
| :--- | :--- | :--- |
| Routine decision, wrap-up, or backlog triage | `whats-next` | Simple prioritization: lead with `My Recommendation`, give `Fast` vs. `Deep`, put evidence under `Receipts`. |
| Unexpected obstacle blocks progress | `what-if` (or `whats-next` check) | **5-tier constraint classifier** (`Normal != Minimum`): verify whether the blocker is law, hard technical limit, policy, historical norm, or habit before halting. |
| Major investment, pricing cut, or high-cost commitment | `what-if` | Scenarios, break-even parity (including unit costs), and **minimax regret** across complete shared outcomes. |
| Conflicting evidence or disputed assumption | `what-if` | **Assumption test**: pin checked facts, build the strongest competing reality on the exact same facts, and name one observation (`Flip Point`) that separates them. |
| Repeated failure or A-vs-B deadlock | `whats-next` / `what-if` | **Hidden third option** and **zero-base check**: ask *"If we started today knowing what we know now, would we still pursue this?"* and test eliminate/automate/restructure. |
| Strategic move with future lock-in | `whats-next` -> `what-if` | **Option preservation**: flag `closes_future_options` / `reversible: false` before committing so cheap reversible checks run first. |
| Completed objective with repeatable pattern | `whats-next` | **Local-only reuse**: record at most one verified sibling file or script in the same workspace for reuse; skip abstract cross-industry lectures. |
| Consequential, irreversible, or high-uncertainty call | `what-if` (`Arena` gear) | **Blind Arena & Flip Point**: run two independent blind lanes on identical pinned facts (`whatif_arena.py`) and settle only the collision point with the smallest reversible test. |

## Optional Cross-Skill Wiring

No imports or shared paths are required between the two skills. Handoffs happen explicitly at the prompt or JSON-output level:

1. **`whats-next` -> `what-if`:**
   - Run `score_moves.py rank --json`.
   - When the JSON reports `"suggest_what_if": true` (irreversible move, option lock-in, high uncertainty, or gated high-stakes move), pause before executing the `Deep` move and invoke `what-if` (Full Fork or Arena) with the exact pinned facts.
2. **`what-if` -> `whats-next`:**
   - Once a `what-if` fork, backsolve, or Arena finishes with a concrete distinguishing test or winning move, pass that scoped action into `whats-next` to rank execution order, track deadlines, and close out.
3. **Standalone use:**
   - If only `whats-next` is installed, treat `"suggest_what_if": true` as a plain reminder to run a quick manual assumption/downside check before committing.
   - If only `what-if` is installed, write the winning test directly into `Do now` with owner, cost, pass signal, and kill rule.

## Optional Mirroring (`tools/sync_skills.py`)

To mirror one or both skills into your local agent skills directory without touching sibling skills:

```bash
# Preview changes only (default --dry-run, zero writes)
python3 tools/sync_skills.py --dest /path/to/skills

# Apply updates while keeping any extra local files inside managed folders
python3 tools/sync_skills.py --dest /path/to/skills --apply

# Mirror a single skill using SKILL_DEST_DIR env var
SKILL_DEST_DIR=/path/to/skills python3 tools/sync_skills.py --skill what-if --apply

# Legacy rename: install whats-next under an older directory & frontmatter name (idempotent)
python3 tools/sync_skills.py --dest /path/to/skills --skill whats-next --rename whats-next=genius-next-steps --apply

# Remove stale files inside managed skill folders (strictly opt-in)
python3 tools/sync_skills.py --dest /path/to/skills --apply --delete-stale
```

## Host Permission & Approval Safety

- **Keep human approvals intact:** Neither skill grants permission to spend money, send external messages, deploy to production, delete data, or bypass host approval prompts.
- **Sandboxed probes by default:** `whatif_ledger.py` runs probe commands under `--probe-mode sandbox` (`bwrap` + `prlimit`). Unsandboxed probes require both an explicit human-controlled environment variable (`WHATIF_ALLOW_UNSANDBOXED_PROBES=1`) and `--probe-mode unsandboxed` at runtime; never auto-enable unsandboxed execution.
- **External CLI privacy:** `whatif_arena.py` pipes the facts file and premise to the selected CLI subprocesses (`codex`, `claude`, `claude-sonnet`, `gemini`, `muse`, or `custom`). Custom `--bull-argv` / `--adversary-argv` commands run with the caller's privileges via `shell=False`; only pass facts you are allowed to share with those tools.
- **Read-only checks first:** During a `what-if` shadow run or `whats-next` scan, run read-only commands and dry-runs only. Never mutate live databases or production files while exploring options.
