#!/usr/bin/env python3
"""Comprehensive tests for `score_moves.py` (rank and voi)."""
from __future__ import annotations

import ast
import json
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


def test_score_moves_modularity_and_file_size() -> None:
    """Every function in score_moves.py stays under 100 lines and file under 1,000 lines."""
    src = SCRIPT_PATH.read_text(encoding="utf-8")
    lines = src.splitlines()
    assert len(lines) < 1000, f"score_moves.py has {len(lines)} lines"
    tree = ast.parse(src, filename=str(SCRIPT_PATH))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            span = (node.end_lineno or node.lineno) - node.lineno + 1
            assert span < 100, f"{node.name} has {span} lines (limit < 100)"


def test_non_inversion_across_cost_and_time_bands() -> None:
    """Same stakes and probability: free fast << hours 30d << counsel 90d+ (fixes 25x inversion)."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "moves": [
                {
                    "id": "free_fast",
                    "title": "Free quick fix",
                    "value_tier": 4,
                    "prob_tier": 4,
                    "cost_tier": 1,
                    "effort_hours": 0.5,
                    "days_to_complete": 2,
                    "days_to_cash": 2,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "hours_30d",
                    "title": "Internal 30-day work",
                    "value_tier": 4,
                    "prob_tier": 4,
                    "cost_tier": 3,
                    "effort_hours": 16,
                    "days_to_complete": 10,
                    "days_to_cash": 30,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "counsel_90d",
                    "title": "Outside counsel 90-day track",
                    "value_tier": 4,
                    "prob_tier": 4,
                    "cost_tier": 5,
                    "effort_hours": 40,
                    "days_to_complete": 30,
                    "days_to_cash": 90,
                    "gated": True,
                    "reversible": False,
                },
            ]
        }
    )
    scores = {m["id"]: m["score"] for m in res["executable_moves"]}
    assert scores["free_fast"] > scores["hours_30d"] > scores["counsel_90d"]
    assert res["executable_moves"][0]["id"] == "free_fast"
    # Exact check on free_fast: EV = 60 * 0.75 = 45; time = 1/(1+2/45); effort = 1+log1p(0.5); cost = 1.0
    expected = (45.0 * (1.0 / (1.0 + 2.0 / 45.0))) / ((1.0 + math.log1p(0.5)) * 1.0)
    assert math.isclose(scores["free_fast"], expected, rel_tol=1e-6)
    # Exact check on counsel_90d cost factor = 1 + 0.35*4 = 2.40
    expected_c = (45.0 * (1.0 / (1.0 + 90.0 / 45.0))) / ((1.0 + math.log1p(40.0)) * 2.40)
    assert math.isclose(scores["counsel_90d"], expected_c, rel_tol=1e-6)


def test_whale_beats_scrap_in_tier_and_currency_modes() -> None:
    """Convex tier stakes and currency EV keep a major claim ahead of a tiny scrap."""
    sm = _import_scorer()
    tier_res = sm.rank(
        {
            "moves": [
                {
                    "id": "scrap",
                    "title": "Tiny quick recovery",
                    "value_tier": 1,
                    "prob_tier": 5,
                    "cost_tier": 1,
                    "effort_hours": 0.5,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "whale",
                    "title": "Major claim via counsel",
                    "value_tier": 5,
                    "prob_tier": 4,
                    "cost_tier": 5,
                    "effort_hours": 20,
                    "days_to_complete": 15,
                    "days_to_cash": 75,
                    "gated": True,
                    "reversible": False,
                },
            ]
        }
    )
    assert tier_res["executable_moves"][0]["id"] == "whale"

    curr_res = sm.rank(
        {
            "moves": [
                {
                    "id": "scrap",
                    "title": "Tiny payout",
                    "direct_value": 500,
                    "prob": 0.95,
                    "cash_cost": 0,
                    "effort_hours": 0.5,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "whale",
                    "title": "Whole claim",
                    "direct_value": 250000,
                    "prob": 0.70,
                    "cash_cost": 5000,
                    "effort_hours": 20,
                    "days_to_complete": 15,
                    "days_to_cash": 75,
                    "gated": True,
                    "reversible": False,
                },
            ]
        }
    )
    assert curr_res["mode"] == "currency"
    assert curr_res["executable_moves"][0]["id"] == "whale"
    whale = curr_res["executable_moves"][0]
    assert math.isclose(whale["direct_ev"], 250000 * 0.70 - 5000, rel_tol=1e-9)
    assert whale["denom_cost"] == 1.0


def test_unit_mutual_exclusion_and_invalid_inputs_rejected() -> None:
    """Mixing units, cash_cost in tier mode, non-default cost_tier in currency mode, and bad numbers fail."""
    sm = _import_scorer()
    bad_payloads = [
        # Mixed direct_value and value_tier across moves
        {
            "moves": [
                {"id": "a", "title": "A", "direct_value": 100, "cash_cost": 0},
                {"id": "b", "title": "B", "value_tier": 3},
            ]
        },
        # Both direct_value and value_tier on one move
        {"moves": [{"id": "a", "title": "A", "direct_value": 100, "value_tier": 3}]},
        # cash_cost in tier mode
        {"moves": [{"id": "a", "title": "A", "value_tier": 3, "cash_cost": 50}]},
        # Non-default cost_tier with cash_cost in currency mode
        {"moves": [{"id": "a", "title": "A", "direct_value": 100, "cash_cost": 10, "cost_tier": 3}]},
        # Non-default cost_tier without cash_cost in currency mode
        {"moves": [{"id": "a", "title": "A", "direct_value": 100, "cost_tier": 2}]},
        # Prob out of range
        {"moves": [{"id": "a", "title": "A", "value_tier": 3, "prob": 1.2}]},
        {"moves": [{"id": "a", "title": "A", "value_tier": 3, "prob": -0.1}]},
        # Non-finite values
        {"moves": [{"id": "a", "title": "A", "direct_value": float("nan"), "cash_cost": 0}]},
        {"moves": [{"id": "a", "title": "A", "direct_value": float("inf"), "cash_cost": 0}]},
        # Negative direct_value or cash_cost
        {"moves": [{"id": "a", "title": "A", "direct_value": -10, "cash_cost": 0}]},
        {"moves": [{"id": "a", "title": "A", "direct_value": 10, "cash_cost": -1}]},
        # Boolean disguised as number
        {"moves": [{"id": "a", "title": "A", "value_tier": True}]},
        # Empty id / duplicate id / empty title
        {"moves": [{"id": "", "title": "A", "value_tier": 2}]},
        {"moves": [{"id": "a", "title": "", "value_tier": 2}]},
        {
            "moves": [
                {"id": "dup", "title": "A", "value_tier": 2},
                {"id": "dup", "title": "B", "value_tier": 2},
            ]
        },
        # Invalid mode
        {"mode": "points", "moves": [{"id": "a", "title": "A", "value_tier": 2}]},
        # Explicit tier mode receiving currency move
        {"mode": "tier", "moves": [{"id": "a", "title": "A", "direct_value": 100, "cash_cost": 0}]},
        # Explicit currency mode receiving tier move
        {"mode": "currency", "moves": [{"id": "a", "title": "A", "value_tier": 3}]},
        # Both prob and prob_tier
        {"moves": [{"id": "a", "title": "A", "value_tier": 3, "prob": 0.5, "prob_tier": 3}]},
        # Missing unit field
        {"moves": [{"id": "a", "title": "A"}]},
    ]
    for payload in bad_payloads:
        with pytest.raises(ValueError):
            sm.rank(payload)

    # cost_tier=1 (default) with cash_cost in currency mode is allowed
    ok = sm.rank({"moves": [{"id": "a", "title": "A", "direct_value": 100, "cash_cost": 10, "cost_tier": 1}]})
    assert ok["mode"] == "currency"


def test_defaults_applied_are_reported_per_move() -> None:
    """Omitted fields appear in defaults_applied instead of hiding silently."""
    sm = _import_scorer()
    res = sm.rank({"moves": [{"id": "m1", "title": "Minimal move", "value_tier": 3}]})
    move = res["executable_moves"][0]
    for key in ("effort_hours", "days_to_complete", "days_to_cash", "cost_tier", "gated", "reversible"):
        assert key in move["defaults_applied"]
    assert res["assumptions_used"]


def test_dag_validation_rejects_self_edges_unknown_ids_and_cycles() -> None:
    """Self-edges, unknown unlock targets, and multi-node cycles raise ValueError."""
    sm = _import_scorer()
    with pytest.raises(ValueError, match="self"):
        sm.rank({"moves": [{"id": "a", "title": "A", "value_tier": 2, "unlocks": ["a"]}]})
    with pytest.raises(ValueError, match="unknown"):
        sm.rank({"moves": [{"id": "a", "title": "A", "value_tier": 2, "unlocks": ["missing"]}]})
    with pytest.raises(ValueError, match="cycle"):
        sm.rank(
            {
                "moves": [
                    {"id": "a", "title": "A", "value_tier": 2, "unlocks": ["b"]},
                    {"id": "b", "title": "B", "value_tier": 2, "unlocks": ["c"]},
                    {"id": "c", "title": "C", "value_tier": 2, "unlocks": ["a"]},
                ]
            }
        )


def test_blocked_move_ineligible_and_enabler_cost_subtracted() -> None:
    """Blocked downstream moves cannot win; free enabler is ENABLER; costly losing enabler is NEGATIVE_EV."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "moves": [
                {
                    "id": "free_unlock",
                    "title": "Free prerequisite",
                    "direct_value": 0,
                    "prob": 0.9,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "unlocks": ["prize", "prize"],  # duplicates deduplicated
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "prize",
                    "title": "Blocked big prize",
                    "direct_value": 10000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "bad_enabler",
                    "title": "Overpriced enabler",
                    "direct_value": 0,
                    "prob": 1.0,
                    "cash_cost": 1000,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "unlocks": ["small_downstream"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "small_downstream",
                    "title": "Small downstream prize",
                    "direct_value": 100,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "gated": False,
                    "reversible": True,
                },
            ]
        }
    )
    exec_ids = [m["id"] for m in res["executable_moves"]]
    blocked_ids = [m["id"] for m in res["blocked_moves"]]
    assert "free_unlock" in exec_ids
    assert "bad_enabler" in exec_ids
    assert "prize" in blocked_ids
    assert "small_downstream" in blocked_ids
    assert res["executable_moves"][0]["id"] == "free_unlock"

    free_u = next(m for m in res["executable_moves"] if m["id"] == "free_unlock")
    assert free_u["unlocks"] == ["prize"]
    assert "ENABLER" in free_u["flags"]
    assert "NEGATIVE_EV" not in free_u["flags"]
    assert math.isclose(free_u["unlocked_downstream_ev"], 0.9 * 10000, rel_tol=1e-9)
    assert math.isclose(free_u["total_ev"], 9000.0, rel_tol=1e-9)

    bad_e = next(m for m in res["executable_moves"] if m["id"] == "bad_enabler")
    assert math.isclose(bad_e["direct_ev"], -1000.0, rel_tol=1e-9)
    assert math.isclose(bad_e["unlocked_downstream_ev"], 100.0, rel_tol=1e-9)
    assert math.isclose(bad_e["total_ev"], -900.0, rel_tol=1e-9)
    assert math.isclose(bad_e["net_positive_ev"], 0.0, rel_tol=1e-9)
    assert bad_e["score"] == 0.0
    assert "NEGATIVE_EV" in bad_e["flags"]


def test_zero_prob_enabler_gets_zero_unlock_credit() -> None:
    """A 0%-probability prerequisite gets zero downstream unlock EV."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "moves": [
                {
                    "id": "hopeless",
                    "title": "Zero-odds prerequisite",
                    "direct_value": 0,
                    "prob": 0.0,
                    "cash_cost": 0,
                    "unlocks": ["jackpot"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "jackpot",
                    "title": "Blocked jackpot",
                    "direct_value": 1000000,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "gated": False,
                    "reversible": True,
                },
            ]
        }
    )
    hopeless = res["executable_moves"][0]
    assert hopeless["id"] == "hopeless"
    assert hopeless["unlocked_downstream_ev"] == 0.0
    assert hopeless["total_ev"] == 0.0
    assert hopeless["score"] == 0.0
    assert res["recommendation"] == "do_nothing"


def test_diamond_dag_counts_descendant_once_without_in_degree_division() -> None:
    """Sole root gets full max-path probability credit for diamond sink counted exactly once."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "moves": [
                {
                    "id": "root",
                    "title": "Root enabler",
                    "direct_value": 0,
                    "prob": 0.8,
                    "cash_cost": 0,
                    "unlocks": ["left", "right"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "left",
                    "title": "Left branch",
                    "direct_value": 100,
                    "prob": 0.5,
                    "cash_cost": 0,
                    "unlocks": ["sink"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "right",
                    "title": "Right branch",
                    "direct_value": 200,
                    "prob": 0.9,
                    "cash_cost": 0,
                    "unlocks": ["sink"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "sink",
                    "title": "Shared sink",
                    "direct_value": 1000,
                    "prob": 0.5,
                    "cash_cost": 0,
                    "gated": False,
                    "reversible": True,
                },
            ]
        }
    )
    root = res["executable_moves"][0]
    assert root["id"] == "root"
    # direct_ev(left)=50, direct_ev(right)=180, direct_ev(sink)=500
    # max cond path to sink from root is max(0.5, 0.9) = 0.9 (NOT divided by in_degree=2, NOT summed to 1.4)
    # unlocked_downstream_ev = 0.8 * (1.0*50 + 1.0*180 + 0.9*500) = 0.8 * 680 = 544.0
    assert math.isclose(root["unlocked_downstream_ev"], 544.0, rel_tol=1e-9)
    assert math.isclose(root["total_ev"], 544.0, rel_tol=1e-9)


def test_already_achieved_top_level_and_per_move() -> None:
    """Top-level already_achieved returns stop; per-move already_achieved unlocks downstream."""
    sm = _import_scorer()
    stop_res = sm.rank({"already_achieved": True, "moves": []})
    assert stop_res["recommendation"] == "stop"

    res = sm.rank(
        {
            "moves": [
                {
                    "id": "prep",
                    "title": "Already done prep",
                    "value_tier": 2,
                    "unlocks": ["launch"],
                    "gated": False,
                    "reversible": True,
                    "already_achieved": True,
                },
                {
                    "id": "launch",
                    "title": "Now unblocked launch",
                    "value_tier": 4,
                    "prob_tier": 4,
                    "cost_tier": 1,
                    "gated": False,
                    "reversible": True,
                },
            ]
        }
    )
    assert [m["id"] for m in res["completed_moves"]] == ["prep"]
    assert [m["id"] for m in res["executable_moves"]] == ["launch"]
    assert res["blocked_moves"] == []
    assert res["recommendation"] in ("fast", "deep")
