#!/usr/bin/env python3
"""Deterministic move scorer and Value-of-Information helper for genius-next-steps.

Stdlib-only Python 3.10+ CLI and importable API (`rank` and `voi`).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
from pathlib import Path
from typing import Any


def _load_dag_module() -> Any:
    try:
        import score_moves_dag as dag_mod

        return dag_mod
    except ImportError:
        dag_path = Path(__file__).resolve().parent / "score_moves_dag.py"
        spec = importlib.util.spec_from_file_location("score_moves_dag", dag_path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load helper module: {dag_path}")
        dag_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(dag_mod)
        return dag_mod


_DAG = _load_dag_module()

VALUE_TIER_MAP: dict[int, float] = {1: 1.0, 2: 4.0, 3: 15.0, 4: 60.0, 5: 250.0}
PROB_TIER_MAP: dict[int, float] = {1: 0.15, 2: 0.35, 3: 0.55, 4: 0.75, 5: 0.92}
EFFORT_TIER_MAP: dict[int, float] = {1: 0.5, 2: 4.0, 3: 16.0, 4: 40.0, 5: 120.0}
DAYS_TIER_MAP: dict[int, float] = {1: 3.0, 2: 14.0, 3: 30.0, 4: 60.0, 5: 120.0}

VALID_MODES = ("auto", "currency", "tier")
VALID_GEARS = ("fast", "deep")
UNIFORM_WEIGHT_WARNING = "uniform_weights_assumed_sensitive_to_scenario_splitting"
MINIMAX_IIA_NOTE = "minimax regret is sensitive to irrelevant alternatives"
VOI_NOTE = (
    "EVPI is an upper bound; research pays off only if imperfect information "
    "captures more than break_even_info_efficiency of perfect information."
)


def cost_factor(cost_tier: int) -> float:
    """Strictly increasing cost penalty (1.00 .. 2.40) for tier mode."""
    return 1.0 + 0.35 * (cost_tier - 1)


def _reject_nonfinite(token: str) -> Any:
    raise ValueError(f"non-finite JSON constant not allowed: {token}")


def _as_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be a boolean")
    return value


def _as_nonempty_str(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()


def _as_finite_float(
    value: Any,
    field: str,
    *,
    min_val: float | None = None,
    max_val: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite number")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"{field} must be finite")
    if min_val is not None and num < min_val:
        raise ValueError(f"{field} must be >= {min_val}")
    if max_val is not None and num > max_val:
        raise ValueError(f"{field} must be <= {max_val}")
    return num


def _as_tier(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value not in (1, 2, 3, 4, 5):
        raise ValueError(f"{field} must be an integer in 1..5")
    return value


def _parse_scenarios(raw: Any, label: str) -> dict[str, float]:
    if not isinstance(raw, dict) or not raw:
        raise ValueError(f"{label} must be a non-empty object mapping scenario names to numbers")
    parsed: dict[str, float] = {}
    for key, val in raw.items():
        name = _as_nonempty_str(key, f"{label} key")
        parsed[name] = _as_finite_float(val, f"{label}.{name}")
    return parsed


def _parse_unlocks(raw: Any, move_id: str) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(f"move '{move_id}': unlocks must be a list of move IDs")
    seen: set[str] = set()
    ordered: list[str] = []
    for item in raw:
        target = _as_nonempty_str(item, f"move '{move_id}': unlocks item")
        if target not in seen:
            seen.add(target)
            ordered.append(target)
    return ordered


def _unpack_rank_payload(payload: Any) -> tuple[list[Any], bool, str, float | None]:
    if isinstance(payload, list):
        return payload, False, "auto", None
    if not isinstance(payload, dict):
        raise ValueError("rank payload must be an object or a list of moves")
    already_achieved = _as_bool(payload.get("already_achieved", False), "already_achieved")
    mode = payload.get("mode", "auto")
    if mode not in VALID_MODES:
        raise ValueError(f"mode must be one of {VALID_MODES}")
    raw_threshold = payload.get("what_if_value_threshold")
    threshold = (
        None
        if raw_threshold is None
        else _as_finite_float(raw_threshold, "what_if_value_threshold", min_val=0.0)
    )
    if already_achieved and "moves" not in payload:
        return [], True, mode, threshold
    moves = payload.get("moves")
    if not isinstance(moves, list):
        raise ValueError("moves must be a list")
    return moves, already_achieved, mode, threshold


def _resolve_mode(raw_moves: list[Any], requested_mode: str) -> str:
    saw_currency = False
    saw_tier = False
    for idx, item in enumerate(raw_moves):
        if not isinstance(item, dict):
            raise ValueError(f"moves[{idx}] must be an object")
        has_dv = item.get("direct_value") is not None
        has_vt = item.get("value_tier") is not None
        if has_dv and has_vt:
            raise ValueError(f"moves[{idx}] cannot mix direct_value and value_tier")
        saw_currency = saw_currency or has_dv
        saw_tier = saw_tier or has_vt
    if saw_currency and saw_tier:
        raise ValueError("cannot mix currency (direct_value) and tier (value_tier) moves in one call")
    if requested_mode == "currency":
        if saw_tier:
            raise ValueError("mode 'currency' cannot contain value_tier moves")
        return "currency"
    if requested_mode == "tier":
        if saw_currency:
            raise ValueError("mode 'tier' cannot contain direct_value moves")
        return "tier"
    if saw_currency:
        return "currency"
    if saw_tier:
        return "tier"
    if raw_moves:
        raise ValueError("each move must specify either direct_value (currency) or value_tier (tier)")
    return "tier"


def _parse_timing(raw: dict[str, Any], move_id: str, defaults: list[str]) -> tuple[float, float, float]:
    if raw.get("effort_hours") is not None and raw.get("effort_tier") is not None:
        raise ValueError(f"move '{move_id}': cannot specify both effort_hours and effort_tier")
    if raw.get("effort_hours") is not None:
        effort_hours = _as_finite_float(raw["effort_hours"], f"move '{move_id}': effort_hours", min_val=0.0)
    elif raw.get("effort_tier") is not None:
        effort_hours = EFFORT_TIER_MAP[_as_tier(raw["effort_tier"], f"move '{move_id}': effort_tier")]
    else:
        effort_hours = 1.0
        defaults.append("effort_hours")

    has_dtc = raw.get("days_to_complete") is not None
    has_dto = raw.get("days_to_outcome") is not None
    has_dtier = raw.get("days_tier") is not None
    if (has_dtc or has_dto) and has_dtier:
        raise ValueError(f"move '{move_id}': cannot combine days_to_complete/days_to_outcome with days_tier")
    if has_dtc and has_dto:
        dtc = _as_finite_float(raw["days_to_complete"], f"move '{move_id}': days_to_complete", min_val=0.0)
        dto = _as_finite_float(raw["days_to_outcome"], f"move '{move_id}': days_to_outcome", min_val=0.0)
        if not math.isclose(dtc, dto, rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError(f"move '{move_id}': conflicting days_to_complete and days_to_outcome")
        days_to_complete = dtc
    elif has_dtc:
        days_to_complete = _as_finite_float(raw["days_to_complete"], f"move '{move_id}': days_to_complete", min_val=0.0)
    elif has_dto:
        days_to_complete = _as_finite_float(raw["days_to_outcome"], f"move '{move_id}': days_to_outcome", min_val=0.0)
    elif has_dtier:
        days_to_complete = DAYS_TIER_MAP[_as_tier(raw["days_tier"], f"move '{move_id}': days_tier")]
    else:
        days_to_complete = 0.0
        defaults.append("days_to_complete")

    if raw.get("days_to_cash") is not None:
        days_to_cash = _as_finite_float(raw["days_to_cash"], f"move '{move_id}': days_to_cash", min_val=0.0)
    else:
        days_to_cash = days_to_complete
        defaults.append("days_to_cash")

    return effort_hours, days_to_complete, days_to_cash


def _parse_unit_fields(
    raw: dict[str, Any],
    move_id: str,
    mode: str,
    defaults: list[str],
) -> tuple[float | None, int | None, float, int, float, int | None]:
    if raw.get("prob") is not None and raw.get("prob_tier") is not None:
        raise ValueError(f"move '{move_id}': cannot specify both prob and prob_tier")
    prob_tier: int | None = None
    if raw.get("prob") is not None:
        prob = _as_finite_float(raw["prob"], f"move '{move_id}': prob", min_val=0.0, max_val=1.0)
    elif raw.get("prob_tier") is not None:
        prob_tier = _as_tier(raw["prob_tier"], f"move '{move_id}': prob_tier")
        prob = PROB_TIER_MAP[prob_tier]
    else:
        prob_tier = 3
        prob = PROB_TIER_MAP[prob_tier]
        defaults.append("prob")

    if mode == "currency":
        if raw.get("direct_value") is None:
            raise ValueError(f"move '{move_id}': direct_value is required in currency mode")
        direct_value = _as_finite_float(raw["direct_value"], f"move '{move_id}': direct_value", min_val=0.0)
        if raw.get("cost_tier") is not None:
            ct = _as_tier(raw["cost_tier"], f"move '{move_id}': cost_tier")
            if ct != 1:
                raise ValueError(f"move '{move_id}': cannot mix non-default cost_tier with currency mode")
        if raw.get("cash_cost") is None:
            raise ValueError(f"move '{move_id}': cash_cost is required in currency mode (use 0 for free moves)")
        cash_cost = _as_finite_float(raw["cash_cost"], f"move '{move_id}': cash_cost", min_val=0.0)
        return direct_value, None, cash_cost, 1, prob, prob_tier

    if raw.get("value_tier") is None:
        raise ValueError(f"move '{move_id}': value_tier is required in tier mode")
    if raw.get("cash_cost") is not None:
        raise ValueError(f"move '{move_id}': cash_cost is not allowed in tier mode")
    value_tier = _as_tier(raw["value_tier"], f"move '{move_id}': value_tier")
    if raw.get("cost_tier") is not None:
        cost_tier = _as_tier(raw["cost_tier"], f"move '{move_id}': cost_tier")
    else:
        cost_tier = 1
        defaults.append("cost_tier")
    return None, value_tier, 0.0, cost_tier, prob, prob_tier


def _normalize_move(raw: dict[str, Any], idx: int, mode: str) -> dict[str, Any]:
    move_id = _as_nonempty_str(raw.get("id"), f"moves[{idx}].id")
    title = _as_nonempty_str(raw.get("title"), f"move '{move_id}': title")
    defaults: list[str] = []
    direct_value, value_tier, cash_cost, cost_tier, prob, prob_tier = _parse_unit_fields(
        raw, move_id, mode, defaults
    )
    effort_hours, days_to_complete, days_to_cash = _parse_timing(raw, move_id, defaults)

    if "gated" in raw and raw["gated"] is not None:
        gated = _as_bool(raw["gated"], f"move '{move_id}': gated")
    else:
        gated = False
        defaults.append("gated")
    if "reversible" in raw and raw["reversible"] is not None:
        reversible = _as_bool(raw["reversible"], f"move '{move_id}': reversible")
    else:
        reversible = True
        defaults.append("reversible")

    closes_future_options = _as_bool(
        raw.get("closes_future_options", False), f"move '{move_id}': closes_future_options"
    )
    high_uncertainty = _as_bool(raw.get("high_uncertainty", False), f"move '{move_id}': high_uncertainty")
    already_achieved = _as_bool(raw.get("already_achieved", False), f"move '{move_id}': already_achieved")

    if raw.get("gear") is not None:
        gear = raw["gear"]
        if gear not in VALID_GEARS:
            raise ValueError(f"move '{move_id}': gear must be 'fast' or 'deep'")
    else:
        is_fast = (
            effort_hours <= 4.0
            and days_to_complete <= 7.0
            and not gated
            and (mode == "currency" or cost_tier <= 2)
        )
        gear = "fast" if is_fast else "deep"
        defaults.append("gear")

    raw_ddl = raw.get("days_to_deadline")
    days_to_deadline = None if raw_ddl is None else _as_finite_float(raw_ddl, f"move '{move_id}': days_to_deadline")
    hard_deadline = _as_bool(raw.get("hard_deadline", True), f"move '{move_id}': hard_deadline")
    raw_loss = raw.get("loss_if_missed")
    loss_if_missed = (
        1.0
        if raw_loss is None
        else _as_finite_float(raw_loss, f"move '{move_id}': loss_if_missed", min_val=0.0, max_val=1.0)
    )
    scenarios = None if raw.get("scenarios") is None else _parse_scenarios(raw["scenarios"], f"move '{move_id}': scenarios")
    unlocks = _parse_unlocks(raw.get("unlocks"), move_id)

    return {
        "id": move_id,
        "title": title,
        "direct_value": direct_value,
        "value_tier": value_tier,
        "cash_cost": cash_cost,
        "cost_tier": cost_tier,
        "prob": prob,
        "prob_tier": prob_tier,
        "effort_hours": effort_hours,
        "days_to_complete": days_to_complete,
        "days_to_cash": days_to_cash,
        "gated": gated,
        "reversible": reversible,
        "closes_future_options": closes_future_options,
        "high_uncertainty": high_uncertainty,
        "already_achieved": already_achieved,
        "gear": gear,
        "days_to_deadline": days_to_deadline,
        "hard_deadline": hard_deadline,
        "loss_if_missed": loss_if_missed,
        "scenarios": scenarios,
        "unlocks": unlocks,
        "defaults_applied": defaults,
    }


def _evaluate_deadline(
    days_to_deadline: float | None,
    days_to_complete: float,
    hard_deadline: bool,
    loss_if_missed: float,
) -> tuple[str, float, float]:
    if days_to_deadline is None:
        return "NONE", 1.0, 1.0
    if hard_deadline:
        if days_to_deadline < 0.0:
            return "PAST_DUE", 1.0 - loss_if_missed, 1.0
        if days_to_deadline < days_to_complete:
            return "INFEASIBLE", 1.0 - loss_if_missed, 1.0
        slack = days_to_deadline - days_to_complete
        risk = "IMMINENT" if (days_to_deadline <= 7.0 or slack <= 3.0) else "TRACKED"
        boost = 1.0 + loss_if_missed * (2.5 / (1.0 + max(0.0, days_to_deadline) / 7.0))
        return risk, 1.0, boost
    if days_to_deadline < days_to_complete:
        risk = "SOFT_OVERDUE"
    else:
        slack = days_to_deadline - days_to_complete
        risk = "IMMINENT" if (days_to_deadline <= 7.0 or slack <= 3.0) else "TRACKED"
    boost = 1.0 + loss_if_missed * (2.5 / (1.0 + max(0.0, days_to_deadline) / 7.0))
    return risk, 1.0, boost


def _direct_ev(move: dict[str, Any], mode: str) -> float:
    if mode == "currency":
        return float(move["direct_value"]) * move["prob"] - move["cash_cost"]
    return VALUE_TIER_MAP[int(move["value_tier"])] * move["prob"]


def _compute_score(
    net_positive_ev: float,
    recoverable_fraction: float,
    days_to_cash: float,
    urgency_boost: float,
    effort_hours: float,
    denom_cost: float,
) -> float:
    time_factor = 1.0 / (1.0 + days_to_cash / 45.0)
    effort_denom = 1.0 + math.log1p(effort_hours)
    return (net_positive_ev * recoverable_fraction * time_factor * urgency_boost) / (effort_denom * denom_cost)


def _score_move(
    move: dict[str, Any],
    mode: str,
    by_id: dict[str, dict[str, Any]],
    topo: list[str],
    completed: set[str],
    prereqs: dict[str, list[str]],
    ancestors: dict[str, set[str]],
    open_prereqs: list[str],
    own_meta: dict[str, tuple[float, str, float]],
) -> dict[str, Any]:
    mid = move["id"]
    direct_ev, _own_risk, own_rec = own_meta[mid]
    eff_cond, max_days, path_rec = _DAG.reachability_for_root(
        mid, by_id, topo, completed, prereqs, ancestors
    )
    unlocked_ev = move["prob"] * sum(
        eff_cond[d_id] * max(0.0, own_meta[d_id][0]) * path_rec[d_id] for d_id in max_days
    )
    blocked = bool(open_prereqs)
    is_completed = mid in completed
    eff_deadline, eff_hard, eff_loss, propagated_from = _DAG.propagate_deadline(
        move, max_days, eff_cond, path_rec, by_id, own_meta, blocked, is_completed, direct_ev
    )
    deadline_risk, recoverable, urgency_boost = _evaluate_deadline(
        eff_deadline, move["days_to_complete"], eff_hard, eff_loss
    )
    # Path recovery is already applied per descendant inside unlocked_ev; avoid squaring partial losses.
    score_rec = (
        own_rec
        if (propagated_from is not None and deadline_risk in ("PAST_DUE", "INFEASIBLE"))
        else recoverable
    )
    total_ev = direct_ev + unlocked_ev
    net_positive_ev = max(0.0, total_ev)
    denom_cost = 1.0 if mode == "currency" else cost_factor(move["cost_tier"])
    score = _compute_score(
        net_positive_ev, score_rec, move["days_to_cash"], urgency_boost, move["effort_hours"], denom_cost
    )
    flags: list[str] = []
    if is_completed:
        flags.append("COMPLETED")
    elif blocked:
        flags.append("BLOCKED")
    if move["gated"]:
        flags.append("GATED")
    if total_ev < 0.0:
        flags.append("NEGATIVE_EV")
    elif mode == "currency" and move["direct_value"] == 0.0 and move["cash_cost"] == 0.0 and move["unlocks"]:
        flags.append("ENABLER")

    return {
        "id": mid, "title": move["title"], "gear": move["gear"],
        "executable": (not is_completed) and (not blocked),
        "blocked": blocked, "blocked_by": open_prereqs, "already_achieved": is_completed,
        "unlocks": move["unlocks"], "direct_value": move["direct_value"], "value_tier": move["value_tier"],
        "prob": move["prob"], "prob_tier": move["prob_tier"],
        "cash_cost": move["cash_cost"], "cost_tier": move["cost_tier"], "denom_cost": denom_cost,
        "effort_hours": move["effort_hours"], "days_to_complete": move["days_to_complete"],
        "days_to_cash": move["days_to_cash"], "days_to_deadline": move["days_to_deadline"],
        "effective_deadline": eff_deadline, "propagated_deadline_from": propagated_from,
        "hard_deadline": eff_hard, "loss_if_missed": eff_loss,
        "deadline_risk": deadline_risk, "recoverable_fraction": recoverable, "urgency_boost": urgency_boost,
        "direct_ev": direct_ev, "unlocked_downstream_ev": unlocked_ev, "total_ev": total_ev,
        "net_positive_ev": net_positive_ev, "score": score,
        "gated": move["gated"], "reversible": move["reversible"],
        "closes_future_options": move["closes_future_options"], "high_uncertainty": move["high_uncertainty"],
        "flags": flags, "defaults_applied": move["defaults_applied"],
    }


def _sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
    return (
        -round(item["score"], 6),
        item["gated"],
        not item["reversible"],
        item["closes_future_options"],
        item["days_to_cash"],
        item["effort_hours"],
        item["id"],
    )


def _rescore_ev(top: dict[str, Any], total_ev: float, score_rec: float) -> float:
    return _compute_score(
        max(0.0, total_ev),
        score_rec,
        top["days_to_cash"],
        top["urgency_boost"],
        top["effort_hours"],
        top["denom_cost"],
    )


def _check_fragility(
    exec_ranked: list[dict[str, Any]],
    mode: str,
    own_meta: dict[str, tuple[float, str, float]],
) -> dict[str, Any]:
    if len(exec_ranked) < 2 or exec_ranked[0]["score"] <= 0.0:
        return {"checked": False, "fragile": False, "margin_ratio": None, "overtaken": False, "label": "not applicable"}
    top, runner = exec_ranked[0], exec_ranked[1]
    margin_ratio = top["score"] / max(runner["score"], 1e-9)
    if mode == "tier":
        vt = int(top["value_tier"])
        dev_v = VALUE_TIER_MAP[max(1, vt - 1)] * top["prob"]
        prob_p = (
            PROB_TIER_MAP[max(1, int(top["prob_tier"]) - 1)]
            if top["prob_tier"] is not None
            else max(0.0, top["prob"] * 0.85)
        )
        scale = (prob_p / top["prob"]) if top["prob"] > 0.0 else 0.0
        dev_p = VALUE_TIER_MAP[vt] * prob_p
        totals = [dev_v + top["unlocked_downstream_ev"], dev_p + top["unlocked_downstream_ev"] * scale]
    else:
        dev_v = float(top["direct_value"]) * 0.85 * top["prob"] - top["cash_cost"]
        dev_p = float(top["direct_value"]) * (top["prob"] * 0.85) - top["cash_cost"]
        totals = [dev_v + top["unlocked_downstream_ev"], dev_p + top["unlocked_downstream_ev"] * 0.85]

    score_rec = (
        own_meta[top["id"]][2]
        if (top["propagated_deadline_from"] is not None and top["deadline_risk"] in ("PAST_DUE", "INFEASIBLE"))
        else top["recoverable_fraction"]
    )
    worst_perturbed = min(_rescore_ev(top, tot, score_rec) for tot in totals)
    overtaken = worst_perturbed < runner["score"]
    fragile = bool(overtaken or margin_ratio < 1.15)
    return {
        "checked": True,
        "top_id": top["id"],
        "runner_up_id": runner["id"],
        "margin_ratio": round(margin_ratio, 4),
        "perturbed_score": round(worst_perturbed, 6),
        "overtaken": overtaken,
        "fragile": fragile,
        "label": "too close to call" if fragile else "clear lead",
    }


def _compute_minimax_regret(moves: list[dict[str, Any]], executable_ids: set[str]) -> dict[str, Any] | None:
    participants = [m for m in moves if m["id"] in executable_ids and m["scenarios"] is not None]
    if len(participants) < 2:
        return None
    key_sets = [set(m["scenarios"].keys()) for m in participants]
    common = sorted(set.intersection(*key_sets))
    union = set.union(*key_sets)
    if not common:
        raise ValueError("scenarios have no common keys across participating moves")

    warnings: list[str] = []
    if set(common) != union:
        warnings.append(f"partial scenario overlap; evaluated on {len(common)} common scenario(s)")

    best_by_scenario = {s: max(m["scenarios"][s] for m in participants) for s in common}
    table: dict[str, dict[str, Any]] = {}
    ranking_rows: list[tuple[float, float, str]] = []
    for move in participants:
        regrets = {s: best_by_scenario[s] - move["scenarios"][s] for s in common}
        max_regret = max(regrets.values())
        mean_payoff = sum(move["scenarios"][s] for s in common) / len(common)
        table[move["id"]] = {
            "max_regret": max_regret,
            "mean_payoff": mean_payoff,
            "regrets": regrets,
        }
        ranking_rows.append((max_regret, -mean_payoff, move["id"]))
    ranking_rows.sort()
    return {
        "common_scenarios": common,
        "winner_id": ranking_rows[0][2],
        "table": table,
        "warnings": warnings,
        "note": MINIMAX_IIA_NOTE,
    }


def _choose_recommendation(
    exec_ranked: list[dict[str, Any]],
) -> tuple[str, str, dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    positive = [m for m in exec_ranked if m["score"] > 0.0]
    if not positive:
        return "do_nothing", "no executable move has positive score", None, None, None

    best_fast = next((m for m in positive if m["gear"] == "fast" and not m["gated"]), None)
    best_deep = next((m for m in positive if m["gear"] == "deep"), None)
    best_ungated_deep = next((m for m in positive if m["gear"] == "deep" and not m["gated"]), None)

    if best_fast is None:
        if best_deep is not None:
            gate_note = " (gated: requires approval)" if best_deep["gated"] else ""
            return (
                "deep",
                f"no ungated fast option; top deep move is '{best_deep['id']}'{gate_note}",
                None,
                best_deep,
                best_deep,
            )
        gated_fast = next((m for m in positive if m["gear"] == "fast"), None)
        return (
            "deep",
            f"no ungated fast option; only gated fast move '{gated_fast['id']}' is executable (gated: requires approval)",
            None,
            None,
            gated_fast,
        )

    if best_ungated_deep is not None:
        has_margin = best_ungated_deep["score"] >= 1.25 * best_fast["score"]
        deep_imminent = (
            best_ungated_deep["deadline_risk"] == "IMMINENT" and best_fast["deadline_risk"] != "IMMINENT"
        )
        if has_margin:
            return (
                "deep",
                f"ungated deep move '{best_ungated_deep['id']}' beats fast by >= 1.25x",
                best_fast,
                best_deep,
                best_ungated_deep,
            )
        if deep_imminent:
            return (
                "deep",
                f"ungated deep move '{best_ungated_deep['id']}' faces an imminent deadline",
                best_fast,
                best_deep,
                best_ungated_deep,
            )
    return "fast", f"fast move '{best_fast['id']}' leads or stays within 1.25x of ungated deep", best_fast, best_deep, best_fast


def _evaluate_what_if(
    recommendation: str,
    exec_ranked: list[dict[str, Any]],
    recommended_move: dict[str, Any] | None,
    best_deep: dict[str, Any] | None,
    mode: str,
    threshold: float | None,
) -> tuple[bool, list[str]]:
    if recommendation in ("stop", "do_nothing") or not exec_ranked:
        return False, []
    candidates: list[dict[str, Any]] = []
    for cand in (recommended_move, best_deep, exec_ranked[0]):
        if cand is not None and cand not in candidates:
            candidates.append(cand)

    reasons: list[str] = []
    for move in candidates:
        mid = move["id"]
        if not move["reversible"]:
            reasons.append(f"{mid}: irreversible")
        if move["closes_future_options"]:
            reasons.append(f"{mid}: closes future options")
        if move["high_uncertainty"]:
            reasons.append(f"{mid}: high uncertainty")
        if mode == "tier" and int(move["value_tier"]) >= 4 and (move["gated"] or move["cost_tier"] >= 4):
            reasons.append(f"{mid}: high-stakes tier >= 4 with gate or high cost")
        if mode == "currency" and move["gated"]:
            dv = float(move["direct_value"])
            if (threshold is None and dv > 0.0) or (threshold is not None and dv >= threshold):
                reasons.append(f"{mid}: gated currency move above value threshold")
    return bool(reasons), reasons


def rank(payload: Any) -> dict[str, Any]:
    """Rank moves deterministically under single-unit, DAG, and deadline invariants."""
    raw_moves, top_achieved, requested_mode, threshold = _unpack_rank_payload(payload)
    if top_achieved:
        return {
            "mode": requested_mode if requested_mode != "auto" else "tier",
            "already_achieved": True,
            "recommendation": "stop",
            "recommendation_reason": "goal is already achieved",
            "recommended_move_id": None,
            "recommendation_gated": False,
            "executable_moves": [],
            "blocked_moves": [],
            "completed_moves": [],
            "gated_moves": [],
            "fragility": {"checked": False, "fragile": False, "margin_ratio": None, "overtaken": False, "label": "not applicable"},
            "minimax_regret": None,
            "suggest_what_if": False,
            "what_if_reasons": [],
            "assumptions_used": [],
        }

    mode = _resolve_mode(raw_moves, requested_mode)
    moves = [_normalize_move(item, idx, mode) for idx, item in enumerate(raw_moves)]
    topo = _DAG.validate_dag_and_toposort(moves)
    by_id = {m["id"]: m for m in moves}
    completed = {m["id"] for m in moves if m["already_achieved"]}

    prereqs: dict[str, list[str]] = {mid: [] for mid in by_id}
    for move in moves:
        for target in move["unlocks"]:
            prereqs[target].append(move["id"])
    ancestors = _DAG.build_uncompleted_ancestors(prereqs, topo, completed)

    own_meta: dict[str, tuple[float, str, float]] = {}
    for move in moves:
        d_ev = _direct_ev(move, mode)
        d_risk, d_rec, _d_boost = _evaluate_deadline(
            move["days_to_deadline"], move["days_to_complete"], move["hard_deadline"], move["loss_if_missed"]
        )
        own_meta[move["id"]] = (d_ev, d_risk, d_rec)

    scored = [
        _score_move(
            move,
            mode,
            by_id,
            topo,
            completed,
            prereqs,
            ancestors,
            [p for p in prereqs[move["id"]] if p not in completed],
            own_meta,
        )
        for move in moves
    ]
    exec_ranked = sorted([m for m in scored if m["executable"]], key=_sort_key)
    blocked_moves = sorted([m for m in scored if m["blocked"] and not m["already_achieved"]], key=_sort_key)
    completed_moves = [m for m in scored if m["already_achieved"]]
    gated_moves = sorted([m for m in scored if m["gated"] and not m["already_achieved"]], key=_sort_key)

    recommendation, reason, _best_fast, best_deep, rec_move = _choose_recommendation(exec_ranked)
    fragility = _check_fragility(exec_ranked, mode, own_meta)
    minimax_regret = _compute_minimax_regret(moves, {m["id"] for m in exec_ranked})
    suggest_what_if, what_if_reasons = _evaluate_what_if(
        recommendation, exec_ranked, rec_move, best_deep, mode, threshold
    )
    assumptions_used = sorted({f for m in moves for f in m["defaults_applied"]})

    return {
        "mode": mode,
        "already_achieved": False,
        "recommendation": recommendation,
        "recommendation_reason": reason,
        "recommended_move_id": rec_move["id"] if rec_move is not None else None,
        "recommendation_gated": bool(rec_move is not None and rec_move["gated"]),
        "executable_moves": exec_ranked,
        "blocked_moves": blocked_moves,
        "completed_moves": completed_moves,
        "gated_moves": gated_moves,
        "fragility": fragility,
        "minimax_regret": minimax_regret,
        "suggest_what_if": suggest_what_if,
        "what_if_reasons": what_if_reasons,
        "assumptions_used": assumptions_used,
    }


def _parse_voi_options(raw_options: Any) -> dict[str, dict[str, float]]:
    if isinstance(raw_options, dict):
        items = list(raw_options.items())
    elif isinstance(raw_options, list):
        items = []
        for idx, entry in enumerate(raw_options):
            if not isinstance(entry, dict):
                raise ValueError(f"options[{idx}] must be an object")
            items.append((entry.get("id"), entry.get("scenarios")))
    else:
        raise ValueError("options must be an object or list of {id, scenarios}")

    if len(items) < 2:
        raise ValueError("voi requires at least 2 options")
    parsed: dict[str, dict[str, float]] = {}
    for raw_name, raw_scen in items:
        name = _as_nonempty_str(raw_name, "option name")
        if name in parsed:
            raise ValueError(f"duplicate option name: '{name}'")
        parsed[name] = _parse_scenarios(raw_scen, f"options.{name}")

    expected_keys = set(next(iter(parsed.values())).keys())
    for name, scen_map in parsed.items():
        if set(scen_map.keys()) != expected_keys:
            raise ValueError(f"options.{name} must have identical scenario keys across all options")
    return parsed


def voi(payload: Any) -> dict[str, Any]:
    """Compute EVPI upper bound and break-even imperfect-information efficiency."""
    if not isinstance(payload, dict):
        raise ValueError("voi payload must be a JSON object")
    options = _parse_voi_options(payload.get("options"))
    info_cost = _as_finite_float(payload.get("info_cost", 0.0), "info_cost", min_val=0.0)
    delay_cost = _as_finite_float(payload.get("delay_cost", 0.0), "delay_cost", min_val=0.0)

    scenarios = sorted(next(iter(options.values())).keys())
    warnings: list[str] = []
    raw_weights = payload.get("scenario_weights")
    if raw_weights is None:
        uniform = 1.0 / len(scenarios)
        weights = {s: uniform for s in scenarios}
        warnings.append(UNIFORM_WEIGHT_WARNING)
    else:
        if not isinstance(raw_weights, dict):
            raise ValueError("scenario_weights must be an object")
        if set(raw_weights.keys()) != set(scenarios):
            raise ValueError("scenario_weights keys must match option scenario keys")
        weights = {
            s: _as_finite_float(raw_weights[s], f"scenario_weights.{s}", min_val=0.0) for s in scenarios
        }
        weight_sum = sum(weights.values())
        if abs(weight_sum - 1.0) > 1e-6:
            raise ValueError(f"scenario_weights must sum to 1.0 (got {weight_sum})")

    option_evs = {
        opt: sum(weights[s] * scen_map[s] for s in scenarios) for opt, scen_map in options.items()
    }
    best_opt = min(options.keys(), key=lambda opt: (-option_evs[opt], opt))
    ev_without_info = option_evs[best_opt]
    ev_with_perfect_info = sum(
        weights[s] * max(options[opt][s] for opt in options) for s in scenarios
    )
    raw_evpi = ev_with_perfect_info - ev_without_info
    evpi = 0.0 if abs(raw_evpi) < 1e-12 else max(0.0, raw_evpi)
    total_cost = info_cost + delay_cost
    net_upper = evpi - total_cost
    break_even = (total_cost / evpi) if evpi > 1e-9 else None
    decisive = [
        s
        for s in scenarios
        if weights[s] > 0.0
        and max(options[opt][s] for opt in options) > options[best_opt][s] + 1e-12
    ]
    verdict = "STOP_RESEARCHING" if (evpi <= 1e-9 or net_upper <= 0.0) else "CHECK_IMPERFECT_INFO"

    return {
        "verdict": verdict,
        "best_option_without_info": best_opt,
        "option_evs": option_evs,
        "ev_without_info": ev_without_info,
        "ev_with_perfect_info": ev_with_perfect_info,
        "evpi": evpi,
        "info_cost": info_cost,
        "delay_cost": delay_cost,
        "total_cost": total_cost,
        "net_evpi_upper_bound": net_upper,
        "break_even_info_efficiency": break_even,
        "decisive_scenarios": decisive,
        "warnings": warnings,
        "note": VOI_NOTE,
    }


def _format_rank_text(result: dict[str, Any]) -> str:
    lines = [f"Recommendation: {result['recommendation']} — {result['recommendation_reason']}"]
    frag = result["fragility"]
    if frag["checked"]:
        lines.append(
            f"Lead check: {frag['label']} (margin_ratio={frag['margin_ratio']}, overtaken={frag['overtaken']})"
        )
    if result["suggest_what_if"]:
        lines.append("Suggest what-if: yes (" + "; ".join(result["what_if_reasons"]) + ")")
    for idx, move in enumerate(result["executable_moves"][:5], start=1):
        prop = f" deadline_from={move['propagated_deadline_from']}" if move["propagated_deadline_from"] else ""
        flags = f" [{','.join(move['flags'])}]" if move["flags"] else ""
        lines.append(
            f"{idx}. {move['id']} ({move['gear']}) score={move['score']:.3f} "
            f"total_ev={move['total_ev']:.2f} risk={move['deadline_risk']}{prop}{flags}"
        )
    if result["blocked_moves"]:
        lines.append("Blocked: " + ", ".join(m["id"] for m in result["blocked_moves"]))
    if result["minimax_regret"]:
        mr = result["minimax_regret"]
        lines.append(f"Minimax regret winner: {mr['winner_id']} ({mr['note']})")
    if result["assumptions_used"]:
        lines.append("Defaults applied: " + ", ".join(result["assumptions_used"]))
    return "\n".join(lines)


def _format_voi_text(result: dict[str, Any]) -> str:
    eff = "n/a" if result["break_even_info_efficiency"] is None else f"{result['break_even_info_efficiency']:.3f}"
    lines = [
        f"Verdict: {result['verdict']}",
        f"Best without info: {result['best_option_without_info']} (EV={result['ev_without_info']:.2f})",
        f"EVPI upper bound: {result['evpi']:.2f} | total_cost={result['total_cost']:.2f} | net={result['net_evpi_upper_bound']:.2f}",
        f"Break-even info efficiency: {eff}",
    ]
    if result["decisive_scenarios"]:
        lines.append("Decisive scenarios: " + ", ".join(result["decisive_scenarios"]))
    for warning in result["warnings"]:
        lines.append(f"Warning: {warning}")
    return "\n".join(lines)


def _load_json_input(path_arg: str | None) -> Any:
    if path_arg is None or path_arg == "-":
        raw_text = sys.stdin.read()
    else:
        with open(path_arg, encoding="utf-8") as fh:
            raw_text = fh.read()
    return json.loads(raw_text, parse_constant=_reject_nonfinite)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Deterministic move scorer and VoI helper.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("rank", "Rank candidate moves and recommend fast, deep, stop, or do_nothing."),
        ("voi", "Compute EVPI upper bound and break-even imperfect-information efficiency."),
    ):
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("file", nargs="?", default=None, help="JSON input file path (default: stdin).")
        cmd.add_argument("--input", dest="input_opt", default=None, help="Optional JSON input file path.")
        cmd.add_argument("--json", action="store_true", help="Emit JSON output.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.file is not None and args.input_opt is not None:
        print("error: specify either positional file or --input, not both", file=sys.stderr)
        return 2
    path_arg = args.input_opt if args.input_opt is not None else args.file
    try:
        payload = _load_json_input(path_arg)
        if args.command == "rank":
            result = rank(payload)
            output = json.dumps(result, indent=2) if args.json else _format_rank_text(result)
        else:
            result = voi(payload)
            output = json.dumps(result, indent=2) if args.json else _format_voi_text(result)
    except (ValueError, json.JSONDecodeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
