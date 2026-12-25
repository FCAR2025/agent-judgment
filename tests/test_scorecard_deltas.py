"""Regression tests for unrounded percentage-point deltas in benchmarks/scorecard.py."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCORECARD_PATH = REPO_ROOT / "benchmarks" / "scorecard.py"


def _load_scorecard() -> Any:
    spec = importlib.util.spec_from_file_location("agent_judgment_scorecard_deltas", SCORECARD_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_deltas_computed_from_exact_fractions_not_rounded_pcts(tmp_path: Path) -> None:
    """Reproduces Pilot 2 rounding: 44/48->46/48 is +4.2 pp (not +4.1) and 11/12->10/12 is -8.3 pp (not -8.4)."""
    criteria = [{"id": f"c{i}", "description": f"c{i}"} for i in range(6)]
    (tmp_path / "rubric.json").write_text(json.dumps({"max_score": 2, "criteria": criteria}), encoding="utf-8")
    (tmp_path / "summary.json").write_text(json.dumps({"delivery": "prompt-inject", "conditions": ["unassisted", "romainsimon"]}), encoding="utf-8")

    # Four cases per condition (48 points max per capability cell).
    # unassisted total = 11+11+11+11 = 44/48 (91.6667% -> 91.7%)
    # romainsimon total = 10+12+12+12 = 46/48 (95.8333% -> 95.8%)
    # Exact delta = +2/48 = +4.1667 pp -> +4.2 pp (NOT 95.8 - 91.7 = +4.1).
    # Case dp_sibling_gate_a: 11/12 -> 10/12 = -1/12 = -8.3333 pp -> -8.3 pp (NOT 83.3 - 91.7 = -8.4).
    specs = [
        ("dp_sibling_gate_a", "unassisted", [2, 2, 2, 2, 2, 1]),
        ("dp_sibling_gate_b", "unassisted", [2, 2, 2, 2, 2, 1]),
        ("dp_other_a", "unassisted", [2, 2, 2, 2, 2, 1]),
        ("dp_other_b", "unassisted", [2, 2, 2, 2, 2, 1]),
        ("dp_sibling_gate_a", "romainsimon", [2, 2, 2, 2, 1, 1]),
        ("dp_sibling_gate_b", "romainsimon", [2, 2, 2, 2, 2, 2]),
        ("dp_other_a", "romainsimon", [2, 2, 2, 2, 2, 2]),
        ("dp_other_b", "romainsimon", [2, 2, 2, 2, 2, 2]),
    ]
    sheet = []
    key = []
    for idx, (cid, cond, vals) in enumerate(specs):
        bid = f"blind_{idx:012d}"
        sheet.append({
            "blind_id": bid,
            "pair_group": cid.rsplit("_", 1)[0],
            "pair_type": "flip",
            "capability_label": "Dependency & deadline prioritization",
            "scores": {f"c{i}": v for i, v in enumerate(vals)},
        })
        key.append({
            "blind_id": bid,
            "condition": cond,
            "case_id": cid,
            "pair_group": cid.rsplit("_", 1)[0],
            "pair_type": "flip",
            "variant": cid.rsplit("_", 1)[1],
            "trial": 1,
            "capability_label": "Dependency & deadline prioritization",
        })
    (tmp_path / "grading_sheet.json").write_text(json.dumps(sheet), encoding="utf-8")
    (tmp_path / "blind_key.json").write_text(json.dumps(key), encoding="utf-8")

    mod = _load_scorecard()
    report, _md = mod.generate_scorecard(tmp_path)
    cap = report["by_capability"][0]
    assert cap["conditions"]["romainsimon"]["delta_pp"] == 4.2
    case_losses = {row["case_id"]: row["delta_pp"] for row in report["losses_and_regressions"]["by_case"]}
    assert case_losses["dp_sibling_gate_a"] == -8.3
