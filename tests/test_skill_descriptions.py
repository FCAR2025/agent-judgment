"""Checks for v0.2 intent-based skill descriptions, plain-English wording, and what-if linter compatibility."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
WHATS_NEXT_MD = REPO_ROOT / "skills" / "whats-next" / "SKILL.md"
WHAT_IF_MD = REPO_ROOT / "skills" / "what-if" / "SKILL.md"
LEDGER_SCRIPT = REPO_ROOT / "skills" / "what-if" / "scripts" / "whatif_ledger.py"


def _frontmatter_desc(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    parts = text.split("---", 2)
    assert len(parts) == 3, f"Missing YAML frontmatter in {path}"
    match = re.search(r"^description:\s*(.+)$", parts[1], re.MULTILINE)
    assert match, f"Missing description in {path}"
    return match.group(1).strip()


def test_intent_based_descriptions_within_spec_limit() -> None:
    wn_desc = _frontmatter_desc(WHATS_NEXT_MD).lower()
    wi_desc = _frontmatter_desc(WHAT_IF_MD).lower()
    assert len(wn_desc) <= 1024
    assert len(wi_desc) <= 1024
    for kw in ("prioritize", "bottleneck", "allocate", "what's next"):
        assert kw in wn_desc, f"Missing intent keyword {kw!r} in whats-next description"
    for kw in ("stress-testing", "assumption", "break-even", "missing evidence", "intervention", "what if"):
        assert kw in wi_desc, f"Missing intent keyword {kw!r} in what-if description"


def test_whats_next_plain_english_and_size_contract() -> None:
    raw = WHATS_NEXT_MD.read_text(encoding="utf-8")
    assert len(raw.encode("utf-8")) <= 7168
    for marker in (
        "**Direct",
        "**Where we stand:**",
        "**My recommendation:**",
        "**Quick win (Fast):**",
        "**Full fix (Deep):**",
        "**What I need from you:**",
        "**Receipts**",
    ):
        assert marker in raw, f"Missing marker {marker!r} in whats-next/SKILL.md"

    example = raw.split("## Example (Closeout)", 1)[1]
    above_receipts = example.split("**Receipts:**", 1)[0]
    assert "time: NOT STATED" not in above_receipts
    assert "free local run" not in above_receipts


def test_what_if_plain_english_direct_mode_and_linter_compatibility(tmp_path: Path) -> None:
    raw = WHAT_IF_MD.read_text(encoding="utf-8")
    assert "| **Direct** |" in raw
    assert "`zoom` (dig deeper)" in raw
    assert "`backsolve <goal>` (work backwards)" in raw
    assert "`arena` (two-AI debate)" in raw

    spark = tmp_path / "spark.md"
    spark.write_text(
        """### What If (Spark)

**Plain answer:** Hold off on cutting prices across the board until you test new quotes only. Cutting everyone cuts margin in half.
**The number:** 2.0x break-even volume (example fee cut from 30% to 15% with zero variable cost).
**Do now:** Test 10 new quotes at 15% vs. 10 at 30%; owner: sales lead; pass at 2.2x, stop under 2.0x, extend 14 days in between.

**Fork:** Cut fee from 30% to 15% on new quotes only.
**Counter-move:** Rivals can match the lower fee inside a week.
**Flip point:** Lower delivery cost lets you profit at 15% while rivals lose money.
**Play next:** `zoom` (dig deeper) | `counter` (how rivals react) | `stack <X>` (test a second change) | `backsolve <goal>` (work backwards from a goal) | `arm` (set a reminder bet) | `arena` (two-AI debate)
""",
        encoding="utf-8",
    )
    full = tmp_path / "full.md"
    full.write_text(
        """### What If

**Plain answer:** Do not replace the cache yet. It saves little time and risks a stale balance check.
**The number:** 9 seconds saved per run (checked log sample).
**Do now:** Keep the cache off on night batches for 7 days; owner: ops lead; roll back if runtime passes 200 seconds.
**Play next:** `zoom` (dig deeper) | `counter` (how rivals react) | `stack <X>` (test a second change) | `backsolve <goal>` (work backwards from a goal) | `arm` (set a reminder bet) | `arena` (two-AI debate)

---

**Receipts:**

**Fork:** Turn off cache for night batches.
**Versus doing nothing:** Removes stale reads at a 9-second cost.
**Flip point:** Upstream calls hit rate limits past 200 seconds.

**Evidence check:**
- Natural experiment: Nov 10 ran without cache cleanly; smaller batch size caveat.
- Shadow run: Read-only replay matched expected totals.

**Base world & pillars:**
- 1 stale read per night batch (`logs/batch.log`).
- * Cache freshness assumption. (TEST FIRST)
- Night batch schedule. (HELD FIXED)

**Chain:**
  1. [counted] Cache skip adds 9 seconds per run.
  2. [read] Upstream limit is 100 req/min.
- Counter-move: Upstream throttles at peak volume.
- Strongest competing reality: Nov 10 was small; compare batch counts first.

**Next (Our Move):**
- Disable cache on night batches for 7 days. Cost: $0. Time: 10 minutes. Pass signal: 0 stale reads and runtime <= 150s. Kill rule: runtime > 200s. Inconclusive: 151–200s extends 7 days. Decision changed: keep cache off permanently.

**Strength:** weakest read | Impact: real | Undo: a day | Must go right: 2 | Ledger: Not logged
""",
        encoding="utf-8",
    )
    arena = tmp_path / "arena.md"
    arena.write_text(
        """### What If (Arena)

**Plain answer:** Hold the current fee and run a small test before changing list prices.
**The number:** 2.0x closed volume needed to break even.
**Do now:** Run 10 new quotes at 15%; owner: sales lead; stop below 2.0x.
**Play next:** `zoom` (dig deeper) | `stack <X>` (test a second change) | `backsolve <goal>` (work backwards from a goal) | `arm` (set a reminder bet)

---

**Receipts:**

**Fork:** Permanent cut from 30% to 15%.
**Pinned Base World:** 100 annual quotes, 30% fee, zero variable cost.
**Lane A (Breakthrough Bull):** Lower fee doubles inbound volume.
**Lane B (Ruthless Counter-Player):** Rivals match inside 7 days and erode margin.
**Collision Point:** Whether volume stays >= 2.2x after rival response.
**Distinguishing Test:** 14-day test on 10 new quotes; Cost: $0; Pass: >= 2.2x; Kill: < 2.0x.
**Lanes:** Mock lane A and lane B; Ledger: Not logged.
""",
        encoding="utf-8",
    )
    for draft in (spark, full, arena):
        proc = subprocess.run(
            [sys.executable, str(LEDGER_SCRIPT), "check", "--gear", "auto", "--file", str(draft)],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, f"{draft.name}: {proc.stdout}\n{proc.stderr}"
