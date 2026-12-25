#!/usr/bin/env python3
"""Regression tests for scorer invariants (deadlines, prereqs, minimax, gating, what-if, cash_cost)."""
from __future__ import annotations

import math
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parent / "score_moves.py"
sys.path.insert(0, str(Path(__file__).resolve().parent))


def _import_scorer():
    import score_moves

    return score_moves


def _run_cli(*args: str, stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args],
        input=stdin_text,
        capture_output=True,
        text=True,
        check=False,
    )


def test_defect1_infeasible_path_prereq_gets_no_full_downstream_ev() -> None:
    """A 4-day prereq unlocking a 3-day task due in 5 days misses the hard deadline and cannot win."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "prereq_4d",
                    "title": "4-day prerequisite",
                    "direct_value": 0,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 4,
                    "days_to_cash": 4,
                    "unlocks": ["task_3d"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "task_3d",
                    "title": "3-day task due in 5 days",
                    "direct_value": 50000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 3,
                    "days_to_cash": 5,
                    "days_to_deadline": 5,
                    "hard_deadline": True,
                    "loss_if_missed": 1.0,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "feasible_alt",
                    "title": "Small feasible alternative",
                    "direct_value": 500,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": True,
                },
            ],
        }
    )
    by_id = {m["id"]: m for m in res["executable_moves"]}
    assert res["executable_moves"][0]["id"] == "feasible_alt"
    assert by_id["prereq_4d"]["unlocked_downstream_ev"] == 0.0
    assert by_id["prereq_4d"]["total_ev"] == 0.0
    assert by_id["prereq_4d"]["score"] == 0.0
    assert by_id["prereq_4d"]["deadline_risk"] == "INFEASIBLE"
    assert by_id["prereq_4d"]["recoverable_fraction"] == 0.0
    assert by_id["prereq_4d"]["propagated_deadline_from"] == "task_3d"
    assert math.isclose(by_id["prereq_4d"]["effective_deadline"], 2.0, rel_tol=1e-9)


def test_defect1_partial_loss_and_multihop_deadline_path() -> None:
    """Partial loss_if_missed applies once (not squared); intermediate hard deadline applies to descendants."""
    sm = _import_scorer()
    partial = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "p",
                    "title": "4-day prereq",
                    "direct_value": 0,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 0,
                    "days_to_complete": 4,
                    "days_to_cash": 0,
                    "unlocks": ["t"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "t",
                    "title": "3-day task with 80% loss if late",
                    "direct_value": 1000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 3,
                    "days_to_cash": 5,
                    "days_to_deadline": 5,
                    "hard_deadline": True,
                    "loss_if_missed": 0.8,
                    "gated": False,
                    "reversible": True,
                },
            ],
        }
    )
    p_move = partial["executable_moves"][0]
    assert math.isclose(p_move["unlocked_downstream_ev"], 200.0, rel_tol=1e-9)
    assert math.isclose(p_move["total_ev"], 200.0, rel_tol=1e-9)
    assert math.isclose(p_move["recoverable_fraction"], 0.2, rel_tol=1e-9)
    # Effort=0, days_to_cash=0, urgency=1.0 -> score must equal 200.0 (not 200*0.2=40.0).
    assert math.isclose(p_move["score"], 200.0, rel_tol=1e-9)

    # Multi-hop: prereq (4d) -> gate (3d, hard deadline 5d, loss=1.0) -> reward (1d, no own deadline)
    chain = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "start",
                    "title": "Start step",
                    "direct_value": 0,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "days_to_complete": 4,
                    "days_to_cash": 4,
                    "unlocks": ["gate"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "gate",
                    "title": "Mid gate due day 5",
                    "direct_value": 0,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "days_to_complete": 3,
                    "days_to_cash": 3,
                    "days_to_deadline": 5,
                    "hard_deadline": True,
                    "loss_if_missed": 1.0,
                    "unlocks": ["reward"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "reward",
                    "title": "Downstream payout",
                    "direct_value": 10000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": True,
                },
            ],
        }
    )
    start = chain["executable_moves"][0]
    assert start["unlocked_downstream_ev"] == 0.0
    assert start["score"] == 0.0


def test_defect1_infeasible_child_does_not_wipe_own_direct_ev() -> None:
    """An infeasible downstream task drops its unlock credit without zeroing the prereq's own direct EV."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "self_valuable",
                    "title": "Has own value plus tight child",
                    "direct_value": 5000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 4,
                    "days_to_cash": 4,
                    "unlocks": ["too_tight"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "too_tight",
                    "title": "3-day child due in 5 days",
                    "direct_value": 20000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "days_to_complete": 3,
                    "days_to_cash": 5,
                    "days_to_deadline": 5,
                    "hard_deadline": True,
                    "loss_if_missed": 1.0,
                    "gated": False,
                    "reversible": True,
                },
            ],
        }
    )
    mv = res["executable_moves"][0]
    assert math.isclose(mv["direct_ev"], 5000.0, rel_tol=1e-9)
    assert mv["unlocked_downstream_ev"] == 0.0
    assert math.isclose(mv["total_ev"], 5000.0, rel_tol=1e-9)
    assert mv["recoverable_fraction"] == 1.0
    assert mv["deadline_risk"] == "NONE"
    assert mv["score"] > 0.0


def test_defect2_mandatory_sibling_prereq_probability_and_zero_prob() -> None:
    """Uncompleted mandatory sibling prereqs scale unlock EV; a 0%-prob sibling zeros it."""
    sm = _import_scorer()
    zero_sib = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "a",
                    "title": "Sure prerequisite",
                    "direct_value": 0,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "unlocks": ["shared"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "b",
                    "title": "Impossible mandatory sibling",
                    "direct_value": 0,
                    "prob": 0.0,
                    "cash_cost": 0,
                    "unlocks": ["shared"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "shared",
                    "title": "Needs both A and B",
                    "direct_value": 10000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "gated": False,
                    "reversible": True,
                },
            ],
        }
    )
    by_id = {m["id"]: m for m in zero_sib["executable_moves"]}
    assert by_id["a"]["unlocked_downstream_ev"] == 0.0
    assert by_id["a"]["score"] == 0.0
    assert by_id["b"]["unlocked_downstream_ev"] == 0.0
    assert zero_sib["recommendation"] == "do_nothing"

    partial_sib = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "a",
                    "title": "First mandatory prereq",
                    "direct_value": 0,
                    "prob": 0.8,
                    "cash_cost": 0,
                    "unlocks": ["shared"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "b",
                    "title": "Second mandatory prereq",
                    "direct_value": 0,
                    "prob": 0.5,
                    "cash_cost": 0,
                    "unlocks": ["shared"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "shared",
                    "title": "Needs both A and B",
                    "direct_value": 1000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "gated": False,
                    "reversible": True,
                },
            ],
        }
    )
    by_id_p = {m["id"]: m for m in partial_sib["executable_moves"]}
    assert math.isclose(by_id_p["a"]["unlocked_downstream_ev"], 400.0, rel_tol=1e-9)
    assert math.isclose(by_id_p["b"]["unlocked_downstream_ev"], 400.0, rel_tol=1e-9)


def test_defect2_internal_zero_prob_branch_zeros_shared_sink() -> None:
    """An internal mandatory zero-prob branch blocks a shared sink even if a sibling branch is likely."""
    sm = _import_scorer()
    internal_zero = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "root",
                    "title": "Root",
                    "direct_value": 0,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "unlocks": ["dead_branch", "live_branch"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "dead_branch",
                    "title": "Dead branch",
                    "direct_value": 0,
                    "prob": 0.0,
                    "cash_cost": 0,
                    "unlocks": ["sink"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "live_branch",
                    "title": "Live branch",
                    "direct_value": 0,
                    "prob": 0.9,
                    "cash_cost": 0,
                    "unlocks": ["sink"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "sink",
                    "title": "Sink requiring both branches",
                    "direct_value": 5000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "gated": False,
                    "reversible": True,
                },
            ],
        }
    )
    assert internal_zero["executable_moves"][0]["unlocked_downstream_ev"] == 0.0


def test_defect3_minimax_regret_excludes_blocked_moves() -> None:
    """Blocked moves cannot participate in or win immediate-action minimax regret."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "exec_a",
                    "title": "Executable A",
                    "direct_value": 100,
                    "prob": 0.5,
                    "cash_cost": 0,
                    "unlocks": ["blocked_winner"],
                    "scenarios": {"s1": 100, "s2": 10},
                },
                {
                    "id": "exec_b",
                    "title": "Executable B",
                    "direct_value": 60,
                    "prob": 0.8,
                    "cash_cost": 0,
                    "scenarios": {"s1": 70, "s2": 50},
                },
                {
                    "id": "blocked_winner",
                    "title": "Blocked move with best matrix",
                    "direct_value": 200,
                    "prob": 0.9,
                    "cash_cost": 0,
                    "scenarios": {"s1": 200, "s2": 200},
                },
            ],
        }
    )
    mr = res["minimax_regret"]
    assert mr is not None
    assert "blocked_winner" not in mr["table"]
    assert mr["winner_id"] == "exec_b"
    assert math.isclose(mr["table"]["exec_b"]["max_regret"], 30.0, rel_tol=1e-9)
    assert math.isclose(mr["table"]["exec_a"]["max_regret"], 40.0, rel_tol=1e-9)


def test_defect4_sole_gated_fast_move_follows_deep_precedence_and_notes_gated() -> None:
    """When best_fast (ungated) is None and only a gated fast move exists, follow spec rule 4."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "gated_fast_only",
                    "title": "Gated quick send",
                    "direct_value": 5000,
                    "prob": 0.9,
                    "cash_cost": 100,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": True,
                    "reversible": True,
                    "gear": "fast",
                }
            ],
        }
    )
    assert res["recommendation"] == "deep"
    assert "gated" in res["recommendation_reason"].lower()
    assert res["recommendation_gated"] is True
    assert res["recommended_move_id"] == "gated_fast_only"
    assert res["suggest_what_if"] is True


def test_defect5_irreversible_fast_recommendation_triggers_what_if() -> None:
    """An irreversible Fast recommendation sets suggest_what_if=True even if Deep scores slightly higher."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "fast_irrev",
                    "title": "Irreversible fast action",
                    "direct_value": 100,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": False,
                    "gear": "fast",
                },
                {
                    "id": "deep_rev",
                    "title": "Reversible deep slightly higher",
                    "direct_value": 115,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": True,
                    "gear": "deep",
                },
            ],
        }
    )
    assert res["recommendation"] == "fast"
    assert res["recommended_move_id"] == "fast_irrev"
    assert res["suggest_what_if"] is True
    assert any("fast_irrev" in r and "irreversible" in r for r in res["what_if_reasons"])


def test_defect6_currency_mode_requires_explicit_cash_cost() -> None:
    """Currency mode rejects omitted or null cash_cost (exit 2) while accepting explicit 0."""
    sm = _import_scorer()
    with pytest.raises(ValueError, match="cash_cost"):
        sm.rank(
            {
                "mode": "currency",
                "moves": [{"id": "m1", "title": "Missing cash cost", "direct_value": 1000}],
            }
        )
    with pytest.raises(ValueError, match="cash_cost"):
        sm.rank(
            {
                "mode": "currency",
                "moves": [{"id": "m1", "title": "Null cash cost", "direct_value": 1000, "cash_cost": None}],
            }
        )
    # Auto-inferred currency mode via direct_value must also reject missing cash_cost.
    with pytest.raises(ValueError, match="cash_cost"):
        sm.rank({"moves": [{"id": "m1", "title": "Auto currency missing cost", "direct_value": 500}]})

    ok = sm.rank({"mode": "currency", "moves": [{"id": "m1", "title": "Free move", "direct_value": 1000, "cash_cost": 0}]})
    assert ok["executable_moves"][0]["cash_cost"] == 0.0

    cli = _run_cli(
        "rank",
        "--json",
        stdin_text='{"mode":"currency","moves":[{"id":"m1","title":"No cost","direct_value":500}]}',
    )
    assert cli.returncode == 2
    assert "cash_cost" in cli.stderr


def test_shared_prereq_deadline_uses_earliest_finish_of_all_prereqs() -> None:
    """A 1-day prereq cannot earn credit for a 3-day task due day 5 when sibling prereq takes 4 days."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "A",
                    "title": "1-day prereq",
                    "direct_value": 0,
                    "cash_cost": 0,
                    "prob": 1.0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "unlocks": ["C"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "B",
                    "title": "4-day prereq",
                    "direct_value": 0,
                    "cash_cost": 0,
                    "prob": 1.0,
                    "effort_hours": 1,
                    "days_to_complete": 4,
                    "days_to_cash": 4,
                    "unlocks": ["C"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "C",
                    "title": "3-day shared task due day 5",
                    "direct_value": 50000,
                    "cash_cost": 0,
                    "prob": 1.0,
                    "effort_hours": 1,
                    "days_to_complete": 3,
                    "days_to_cash": 5,
                    "days_to_deadline": 5,
                    "hard_deadline": True,
                    "loss_if_missed": 1.0,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "live_option",
                    "title": "Feasible $500 alternative",
                    "direct_value": 500,
                    "cash_cost": 0,
                    "prob": 1.0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": True,
                },
            ],
        }
    )
    by_id = {m["id"]: m for m in res["executable_moves"]}
    assert res["executable_moves"][0]["id"] == "live_option"
    assert by_id["A"]["unlocked_downstream_ev"] == 0.0
    assert by_id["A"]["score"] == 0.0


def test_impossible_unlock_does_not_propagate_deadline_urgency() -> None:
    """A 0%-prob mandatory sibling prevents a blocked downstream deadline from boosting prereq urgency."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "A",
                    "title": "Executable prereq with $250 direct value",
                    "direct_value": 250,
                    "cash_cost": 0,
                    "prob": 1.0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "unlocks": ["C"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "B",
                    "title": "Impossible 0%-prob mandatory sibling",
                    "direct_value": 0,
                    "cash_cost": 0,
                    "prob": 0.0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "unlocks": ["C"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "C",
                    "title": "Task due day 2 needing A and B",
                    "direct_value": 50000,
                    "cash_cost": 0,
                    "prob": 1.0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 2,
                    "days_to_deadline": 2,
                    "hard_deadline": True,
                    "loss_if_missed": 1.0,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "live_option",
                    "title": "Feasible $500 alternative",
                    "direct_value": 500,
                    "cash_cost": 0,
                    "prob": 1.0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": True,
                },
            ],
        }
    )
    by_id = {m["id"]: m for m in res["executable_moves"]}
    assert res["executable_moves"][0]["id"] == "live_option"
    assert by_id["A"]["propagated_deadline_from"] is None
    assert by_id["A"]["urgency_boost"] == 1.0
    assert by_id["A"]["unlocked_downstream_ev"] == 0.0


def test_zero_value_deadline_gate_propagates_urgency_for_downstream_value() -> None:
    """Zero-value gate with hard deadline still propagates urgency when downstream EV is attainable."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "prep",
                    "title": "Prepare packet",
                    "direct_value": 0,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "unlocks": ["gate"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "gate",
                    "title": "File appeal gate",
                    "direct_value": 0,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "days_to_deadline": 2,
                    "hard_deadline": True,
                    "loss_if_missed": 1.0,
                    "unlocks": ["prize"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "prize",
                    "title": "Collect award",
                    "direct_value": 50000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 10,
                    "gated": False,
                    "reversible": True,
                },
            ],
        }
    )
    prep = res["executable_moves"][0]
    assert prep["id"] == "prep"
    assert prep["propagated_deadline_from"] == "gate"
    assert prep["deadline_risk"] == "IMMINENT"
    assert prep["urgency_boost"] > 1.0


def test_shared_prereq_partial_loss_infeasible_no_urgency_boost() -> None:
    """Short prereq sharing infeasible task (loss_if_missed=0.5) must not get fake urgency boost."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "prereq_1d",
                    "title": "Short prerequisite",
                    "direct_value": 0,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "unlocks": ["task_3d"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "prereq_4d",
                    "title": "Slow sibling prerequisite",
                    "direct_value": 0,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 4,
                    "days_to_cash": 1,
                    "unlocks": ["task_3d"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "task_3d",
                    "title": "Late partial-loss task",
                    "direct_value": 50000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 3,
                    "days_to_cash": 10,
                    "days_to_deadline": 5,
                    "hard_deadline": True,
                    "loss_if_missed": 0.5,
                    "gated": False,
                    "reversible": True,
                },
            ],
        }
    )
    by_id = {m["id"]: m for m in res["executable_moves"]}
    assert by_id["prereq_1d"]["propagated_deadline_from"] is None
    assert by_id["prereq_1d"]["urgency_boost"] == 1.0
    assert math.isclose(by_id["prereq_1d"]["unlocked_downstream_ev"], 25000.0, rel_tol=1e-9)


def test_zero_value_gate_with_late_unreachable_prize_no_urgency_boost() -> None:
    """Feasible zero-value gate leading only to a late unreachable prize must not boost urgency."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "mode": "currency",
            "moves": [
                {
                    "id": "A",
                    "title": "Start step",
                    "direct_value": 250,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "unlocks": ["G"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "G",
                    "title": "Zero-value gate",
                    "direct_value": 0,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "days_to_deadline": 2,
                    "hard_deadline": True,
                    "loss_if_missed": 1.0,
                    "unlocks": ["D"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "D",
                    "title": "Late unreachable prize",
                    "direct_value": 50000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 3,
                    "days_to_cash": 1,
                    "days_to_deadline": 4,
                    "hard_deadline": True,
                    "loss_if_missed": 1.0,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "live_option",
                    "title": "Feasible $500 option",
                    "direct_value": 500,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": True,
                },
            ],
        }
    )
    by_id = {m["id"]: m for m in res["executable_moves"]}
    assert res["executable_moves"][0]["id"] == "live_option"
    assert by_id["A"]["unlocked_downstream_ev"] == 0.0
    assert by_id["A"]["propagated_deadline_from"] is None
    assert by_id["A"]["urgency_boost"] == 1.0
