#!/usr/bin/env python3
"""Advanced tests for `score_moves.py`: deadlines, options, fragility, minimax, VoI, CLI."""
from __future__ import annotations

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


def test_deadline_physics_past_due_infeasible_imminent_and_soft() -> None:
    """Hard past-due and infeasible deadlines do not receive urgency boost; feasible imminent does."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "moves": [
                {
                    "id": "past_due",
                    "title": "Missed hard deadline",
                    "value_tier": 5,
                    "prob_tier": 5,
                    "cost_tier": 1,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "days_to_deadline": -2,
                    "hard_deadline": True,
                    "loss_if_missed": 1.0,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "infeasible",
                    "title": "Cannot finish in time",
                    "value_tier": 4,
                    "prob_tier": 5,
                    "cost_tier": 1,
                    "effort_hours": 1,
                    "days_to_complete": 10,
                    "days_to_cash": 10,
                    "days_to_deadline": 5,
                    "hard_deadline": True,
                    "loss_if_missed": 0.8,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "imminent",
                    "title": "Urgent feasible move",
                    "value_tier": 3,
                    "prob_tier": 4,
                    "cost_tier": 1,
                    "effort_hours": 1,
                    "days_to_complete": 2,
                    "days_to_cash": 2,
                    "days_to_deadline": 4,
                    "hard_deadline": True,
                    "loss_if_missed": 1.0,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "tracked",
                    "title": "Far deadline move",
                    "value_tier": 3,
                    "prob_tier": 4,
                    "cost_tier": 1,
                    "effort_hours": 1,
                    "days_to_complete": 2,
                    "days_to_cash": 2,
                    "days_to_deadline": 60,
                    "hard_deadline": True,
                    "loss_if_missed": 1.0,
                    "gated": False,
                    "reversible": True,
                },
            ]
        }
    )
    by_id = {m["id"]: m for m in res["executable_moves"]}
    assert by_id["past_due"]["deadline_risk"] == "PAST_DUE"
    assert by_id["past_due"]["urgency_boost"] == 1.0
    assert by_id["past_due"]["recoverable_fraction"] == 0.0
    assert by_id["past_due"]["score"] == 0.0

    assert by_id["infeasible"]["deadline_risk"] == "INFEASIBLE"
    assert by_id["infeasible"]["urgency_boost"] == 1.0
    assert math.isclose(by_id["infeasible"]["recoverable_fraction"], 0.2, rel_tol=1e-9)

    assert by_id["imminent"]["deadline_risk"] == "IMMINENT"
    assert by_id["tracked"]["deadline_risk"] == "TRACKED"
    assert by_id["imminent"]["score"] > by_id["tracked"]["score"]
    assert by_id["imminent"]["score"] > by_id["infeasible"]["score"]
    assert res["executable_moves"][0]["id"] == "imminent"


def test_deadline_soft_overdue_preserves_recoverable_value() -> None:
    """Soft overdue deadlines warn without wiping out recoverable value."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "moves": [
                {
                    "id": "soft_late",
                    "title": "Soft overdue reminder",
                    "value_tier": 2,
                    "prob_tier": 4,
                    "cost_tier": 1,
                    "effort_hours": 1,
                    "days_to_complete": 5,
                    "days_to_cash": 5,
                    "days_to_deadline": 2,
                    "hard_deadline": False,
                    "loss_if_missed": 0.5,
                    "gated": False,
                    "reversible": True,
                }
            ]
        }
    )
    by_id = {m["id"]: m for m in res["executable_moves"]}
    assert by_id["soft_late"]["deadline_risk"] == "SOFT_OVERDUE"
    assert by_id["soft_late"]["recoverable_fraction"] == 1.0


def test_deadline_propagation_to_executable_blocker() -> None:
    """Feasible downstream deadline propagates to its executable prerequisite with source ID."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "moves": [
                {
                    "id": "blocker",
                    "title": "File notice first",
                    "direct_value": 0,
                    "prob": 0.9,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 2,
                    "unlocks": ["claim"],
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "claim",
                    "title": "Submit final claim",
                    "direct_value": 10000,
                    "prob": 0.9,
                    "cash_cost": 0,
                    "effort_hours": 2,
                    "days_to_complete": 3,
                    "days_to_deadline": 8,
                    "hard_deadline": True,
                    "loss_if_missed": 1.0,
                    "gated": False,
                    "reversible": True,
                },
            ]
        }
    )
    blocker = res["executable_moves"][0]
    assert blocker["id"] == "blocker"
    assert blocker["propagated_deadline_from"] == "claim"
    assert math.isclose(blocker["effective_deadline"], 5.0, rel_tol=1e-9)
    assert blocker["deadline_risk"] == "IMMINENT"
    assert blocker["urgency_boost"] > 1.0


def test_tie_break_prefers_not_closes_future_options_and_flags_what_if() -> None:
    """Tie-break favors preserving future options; closes_future_options triggers suggest_what_if."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "moves": [
                {
                    "id": "lock_in",
                    "title": "Locks us in",
                    "value_tier": 3,
                    "prob_tier": 3,
                    "cost_tier": 1,
                    "effort_hours": 2,
                    "days_to_complete": 2,
                    "days_to_cash": 10,
                    "gated": False,
                    "reversible": True,
                    "closes_future_options": True,
                },
                {
                    "id": "flexible",
                    "title": "Keeps doors open",
                    "value_tier": 3,
                    "prob_tier": 3,
                    "cost_tier": 1,
                    "effort_hours": 2,
                    "days_to_complete": 2,
                    "days_to_cash": 10,
                    "gated": False,
                    "reversible": True,
                    "closes_future_options": False,
                },
            ]
        }
    )
    assert [m["id"] for m in res["executable_moves"]] == ["flexible", "lock_in"]

    wi = sm.rank(
        {
            "moves": [
                {
                    "id": "irreversible_bet",
                    "title": "Big commitment",
                    "value_tier": 4,
                    "prob_tier": 4,
                    "cost_tier": 2,
                    "effort_hours": 8,
                    "days_to_complete": 10,
                    "days_to_cash": 20,
                    "gated": False,
                    "reversible": True,
                    "closes_future_options": True,
                    "gear": "deep",
                }
            ]
        }
    )
    assert wi["suggest_what_if"] is True
    assert wi["what_if_reasons"]

    curr_wi = sm.rank(
        {
            "what_if_value_threshold": 50000,
            "moves": [
                {
                    "id": "small_gated",
                    "title": "Small spend",
                    "direct_value": 10000,
                    "prob": 0.9,
                    "cash_cost": 500,
                    "gated": True,
                    "reversible": True,
                    "gear": "deep",
                }
            ],
        }
    )
    assert curr_wi["suggest_what_if"] is False

    curr_wi_big = sm.rank(
        {
            "what_if_value_threshold": 5000,
            "moves": [
                {
                    "id": "big_gated",
                    "title": "Big spend",
                    "direct_value": 10000,
                    "prob": 0.9,
                    "cash_cost": 500,
                    "gated": True,
                    "reversible": True,
                    "gear": "deep",
                }
            ],
        }
    )
    assert curr_wi_big["suggest_what_if"] is True


def test_fragility_check_flags_close_call_and_clear_lead() -> None:
    """Fragility marks near-ties as 'too close to call' and large leads as clear."""
    sm = _import_scorer()
    close = sm.rank(
        {
            "moves": [
                {
                    "id": "a",
                    "title": "Option A",
                    "value_tier": 4,
                    "prob_tier": 4,
                    "cost_tier": 1,
                    "effort_hours": 4,
                    "days_to_complete": 5,
                    "days_to_cash": 10,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "b",
                    "title": "Option B",
                    "value_tier": 4,
                    "prob_tier": 4,
                    "cost_tier": 1,
                    "effort_hours": 4.5,
                    "days_to_complete": 5,
                    "days_to_cash": 10,
                    "gated": False,
                    "reversible": True,
                },
            ]
        }
    )
    assert close["fragility"]["checked"] is True
    assert close["fragility"]["fragile"] is True
    assert close["fragility"]["margin_ratio"] < 1.15
    assert close["fragility"]["label"] == "too close to call"

    clear = sm.rank(
        {
            "moves": [
                {
                    "id": "big",
                    "title": "Clear winner",
                    "value_tier": 5,
                    "prob_tier": 5,
                    "cost_tier": 1,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": True,
                },
                {
                    "id": "tiny",
                    "title": "Small runner-up",
                    "value_tier": 1,
                    "prob_tier": 2,
                    "cost_tier": 3,
                    "effort_hours": 10,
                    "days_to_complete": 10,
                    "days_to_cash": 45,
                    "gated": False,
                    "reversible": True,
                },
            ]
        }
    )
    assert clear["fragility"]["checked"] is True
    assert clear["fragility"]["fragile"] is False
    assert clear["fragility"]["overtaken"] is False


def test_minimax_regret_table_and_disjoint_scenario_error() -> None:
    """Minimax regret picks lowest worst-case regret and errors on zero shared scenarios."""
    sm = _import_scorer()
    res = sm.rank(
        {
            "moves": [
                {
                    "id": "bold",
                    "title": "All-in expansion",
                    "direct_value": 100,
                    "prob": 0.5,
                    "cash_cost": 0,
                    "scenarios": {"boom": 120, "flat": 40, "bust": -30},
                },
                {
                    "id": "controlled",
                    "title": "Controlled expansion",
                    "direct_value": 80,
                    "prob": 0.6,
                    "cash_cost": 0,
                    "scenarios": {"boom": 100, "flat": 50, "bust": 10},
                },
                {
                    "id": "retreat",
                    "title": "Status quo",
                    "direct_value": 40,
                    "prob": 0.9,
                    "cash_cost": 0,
                    "scenarios": {"boom": 60, "flat": 45, "bust": 30},
                },
            ]
        }
    )
    mr = res["minimax_regret"]
    assert mr["winner_id"] == "controlled"
    assert math.isclose(mr["table"]["controlled"]["max_regret"], 20.0, rel_tol=1e-9)
    assert math.isclose(mr["table"]["bold"]["max_regret"], 60.0, rel_tol=1e-9)
    assert math.isclose(mr["table"]["retreat"]["max_regret"], 60.0, rel_tol=1e-9)
    assert "irrelevant alternatives" in mr["note"].lower()

    with pytest.raises(ValueError, match="common"):
        sm.rank(
            {
                "moves": [
                    {"id": "a", "title": "A", "value_tier": 3, "scenarios": {"s1": 10}},
                    {"id": "b", "title": "B", "value_tier": 3, "scenarios": {"s2": 20}},
                ]
            }
        )


def test_recommendation_precedence_fast_vs_deep_margin_and_imminent() -> None:
    """Deep beats Fast only with >= 1.25x score margin or imminent deadline (when ungated)."""
    sm = _import_scorer()
    # Margin < 1.25x -> fast wins
    prefer_fast = sm.rank(
        {
            "moves": [
                {
                    "id": "fast_op",
                    "title": "Fast",
                    "direct_value": 100,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": True,
                    "gear": "fast",
                },
                {
                    "id": "deep_op",
                    "title": "Deep slightly higher",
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
            ]
        }
    )
    assert prefer_fast["recommendation"] == "fast"

    # Margin >= 1.25x -> deep wins
    prefer_deep = sm.rank(
        {
            "moves": [
                {
                    "id": "fast_op",
                    "title": "Fast",
                    "direct_value": 100,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": True,
                    "gear": "fast",
                },
                {
                    "id": "deep_op",
                    "title": "Deep much higher",
                    "direct_value": 130,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "gated": False,
                    "reversible": True,
                    "gear": "deep",
                },
            ]
        }
    )
    assert prefer_deep["recommendation"] == "deep"



def test_recommendation_precedence_imminent_and_gated() -> None:
    """Imminent ungated deep beats non-imminent fast; gated moves stay separated."""
    sm = _import_scorer()
    # Imminent ungated deep beats non-imminent fast even below 1.25x raw
    imminent_deep = sm.rank(
        {
            "moves": [
                {
                    "id": "fast_op",
                    "title": "Fast",
                    "direct_value": 100,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "days_to_deadline": 40,
                    "gated": False,
                    "reversible": True,
                    "gear": "fast",
                },
                {
                    "id": "deep_op",
                    "title": "Deep urgent",
                    "direct_value": 60,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "effort_hours": 1,
                    "days_to_complete": 1,
                    "days_to_cash": 1,
                    "days_to_deadline": 4,
                    "gated": False,
                    "reversible": True,
                    "gear": "deep",
                },
            ]
        }
    )
    assert imminent_deep["recommendation"] == "deep"

    # Separate gated_moves list
    gated_res = sm.rank(
        {
            "moves": [
                {
                    "id": "free_fast",
                    "title": "Free fast",
                    "direct_value": 50,
                    "prob": 1.0,
                    "cash_cost": 0,
                    "gated": False,
                    "reversible": True,
                    "gear": "fast",
                },
                {
                    "id": "paid_deep",
                    "title": "Paid deep",
                    "direct_value": 5000,
                    "prob": 1.0,
                    "cash_cost": 500,
                    "gated": True,
                    "reversible": False,
                    "gear": "deep",
                },
            ]
        }
    )
    assert gated_res["recommendation"] == "fast"
    assert [m["id"] for m in gated_res["gated_moves"]] == ["paid_deep"]


def test_voi_both_verdicts_uniform_warning_and_validation() -> None:
    """VoI computes EVPI upper bound, break-even efficiency, decisive scenarios, and rejects bad inputs."""
    sm = _import_scorer()

    # CHECK_IMPERFECT_INFO verdict
    check = sm.voi(
        {
            "options": {
                "a": {"good": 100, "bad": 0},
                "b": {"good": 20, "bad": 80},
            },
            "scenario_weights": {"good": 0.6, "bad": 0.4},
            "info_cost": 5,
            "delay_cost": 5,
        }
    )
    # ev_a = 60, ev_b = 44 -> ev_without = 60
    # ev_with_perfect = 0.6*100 + 0.4*80 = 92 -> evpi = 32
    assert check["verdict"] == "CHECK_IMPERFECT_INFO"
    assert math.isclose(check["ev_without_info"], 60.0, rel_tol=1e-9)
    assert math.isclose(check["ev_with_perfect_info"], 92.0, rel_tol=1e-9)
    assert math.isclose(check["evpi"], 32.0, rel_tol=1e-9)
    assert math.isclose(check["net_evpi_upper_bound"], 22.0, rel_tol=1e-9)
    assert math.isclose(check["break_even_info_efficiency"], 10.0 / 32.0, rel_tol=1e-9)
    assert check["decisive_scenarios"] == ["bad"]
    assert check["warnings"] == []

    # STOP_RESEARCHING when cost >= evpi
    stop_cost = sm.voi(
        {
            "options": {"a": {"good": 100, "bad": 0}, "b": {"good": 20, "bad": 80}},
            "info_cost": 35,
            "delay_cost": 0,
        }
    )
    # Uniform weights: ev_a=50, ev_b=50, ev_perfect=90, evpi=40, cost=35 -> CHECK
    assert stop_cost["verdict"] == "CHECK_IMPERFECT_INFO"
    assert "uniform_weights_assumed_sensitive_to_scenario_splitting" in stop_cost["warnings"]

    stop_high = sm.voi(
        {
            "options": {"a": {"good": 100, "bad": 0}, "b": {"good": 20, "bad": 80}},
            "info_cost": 40,
            "delay_cost": 0,
        }
    )
    assert stop_high["verdict"] == "STOP_RESEARCHING"

    # STOP_RESEARCHING when same option dominates every scenario (EVPI = 0)
    dom = sm.voi(
        {
            "options": {"a": {"s1": 100, "s2": 50}, "b": {"s1": 10, "s2": 20}},
            "info_cost": 0,
            "delay_cost": 0,
        }
    )
    assert dom["evpi"] == 0.0
    assert dom["break_even_info_efficiency"] is None
    assert dom["verdict"] == "STOP_RESEARCHING"

    # Invalid VoI payloads
    bad_voi = [
        {"options": {"only_one": {"s1": 10}}},
        {"options": {"a": {"s1": 10}, "b": {"s2": 20}}},
        {"options": {"a": {"s1": 10}, "b": {"s1": 20}}, "info_cost": -1},
        {"options": {"a": {"s1": 10}, "b": {"s1": 20}}, "delay_cost": -1},
        {"options": {"a": {"s1": 10, "s2": 0}, "b": {"s1": 0, "s2": 10}}, "scenario_weights": {"s1": 0.7, "s2": 0.7}},
        {"options": {"a": {"s1": 10, "s2": 0}, "b": {"s1": 0, "s2": 10}}, "scenario_weights": {"s1": -0.2, "s2": 1.2}},
        {"options": {"a": {"s1": 10}, "b": {"s1": float("inf")}}},
    ]
    for payload in bad_voi:
        with pytest.raises(ValueError):
            sm.voi(payload)


def test_cli_rank_and_voi_file_stdin_text_json_and_errors(tmp_path: Path) -> None:
    """CLI supports rank/voi from file or stdin, --json or concise text, and exits 2 on bad inputs."""
    moves_file = tmp_path / "moves.json"
    moves_payload = {
        "moves": [
            {
                "id": "quick",
                "title": "Quick win",
                "value_tier": 3,
                "prob_tier": 4,
                "cost_tier": 1,
                "effort_hours": 1,
                "days_to_complete": 1,
                "days_to_cash": 2,
                "gated": False,
                "reversible": True,
                "gear": "fast",
            }
        ]
    }
    moves_file.write_text(json.dumps(moves_payload), encoding="utf-8")

    r_json = _run_cli("rank", str(moves_file), "--json")
    assert r_json.returncode == 0, r_json.stderr
    parsed = json.loads(r_json.stdout)
    assert parsed["recommendation"] == "fast"

    r_text = _run_cli("rank", stdin_text=json.dumps(moves_payload))
    assert r_text.returncode == 0, r_text.stderr
    assert "fast" in r_text.stdout.lower()

    voi_payload = {
        "options": {"a": {"s1": 100, "s2": 0}, "b": {"s1": 20, "s2": 80}},
        "info_cost": 5,
    }
    v_json = _run_cli("voi", "--json", stdin_text=json.dumps(voi_payload))
    assert v_json.returncode == 0, v_json.stderr
    assert json.loads(v_json.stdout)["verdict"] == "CHECK_IMPERFECT_INFO"

    v_text = _run_cli("voi", stdin_text=json.dumps(voi_payload))
    assert v_text.returncode == 0, v_text.stderr
    assert "CHECK_IMPERFECT_INFO" in v_text.stdout

    bad_json = _run_cli("rank", stdin_text='{"moves": [{"id": "a", "title": "A", "direct_value": NaN}]}')
    assert bad_json.returncode == 2

    cycle_json = _run_cli(
        "rank",
        stdin_text=json.dumps(
            {
                "moves": [
                    {"id": "a", "title": "A", "value_tier": 2, "unlocks": ["b"]},
                    {"id": "b", "title": "B", "value_tier": 2, "unlocks": ["a"]},
                ]
            }
        ),
    )
    assert cycle_json.returncode == 2
