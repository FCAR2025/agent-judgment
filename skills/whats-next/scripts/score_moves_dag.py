#!/usr/bin/env python3
"""DAG validation, reachability, mandatory-prereq probability, and deadline propagation helpers."""
from __future__ import annotations

from typing import Any


def validate_dag_and_toposort(moves: list[dict[str, Any]]) -> list[str]:
    """Validate unique IDs, edges, and acyclicity; return topological ordering."""
    by_id: dict[str, dict[str, Any]] = {}
    for move in moves:
        mid = move["id"]
        if mid in by_id:
            raise ValueError(f"duplicate move id: '{mid}'")
        by_id[mid] = move

    for move in moves:
        mid = move["id"]
        for target in move["unlocks"]:
            if target == mid:
                raise ValueError(f"self-edge detected on move '{mid}'")
            if target not in by_id:
                raise ValueError(f"move '{mid}' unlocks unknown id '{target}'")

    color: dict[str, int] = {mid: 0 for mid in by_id}
    post_order: list[str] = []

    def dfs(node: str) -> None:
        color[node] = 1
        for nxt in by_id[node]["unlocks"]:
            if color[nxt] == 1:
                raise ValueError(f"dependency cycle detected involving '{node}' -> '{nxt}'")
            if color[nxt] == 0:
                dfs(nxt)
        color[node] = 2
        post_order.append(node)

    for mid in by_id:
        if color[mid] == 0:
            dfs(mid)
    post_order.reverse()
    return post_order


def build_uncompleted_ancestors(
    prereqs: dict[str, list[str]],
    topo: list[str],
    completed: set[str],
) -> dict[str, set[str]]:
    """Return uncompleted mandatory ancestor sets for each node in topological order."""
    ancestors: dict[str, set[str]] = {}
    for node_id in topo:
        anc: set[str] = set()
        for p_id in prereqs[node_id]:
            if p_id in completed:
                continue
            anc.add(p_id)
            anc.update(ancestors.get(p_id, ()))
        ancestors[node_id] = anc
    return ancestors


def compute_earliest_finish_days(
    by_id: dict[str, dict[str, Any]],
    topo: list[str],
    completed: set[str],
    prereqs: dict[str, list[str]],
) -> dict[str, float]:
    """Return earliest completion day for each uncompleted move across all mandatory prereqs."""
    min_finish: dict[str, float] = {}
    for node_id in topo:
        if node_id in completed:
            continue
        prereq_finish = max(
            (min_finish[p_id] for p_id in prereqs[node_id] if p_id not in completed),
            default=0.0,
        )
        min_finish[node_id] = prereq_finish + by_id[node_id]["days_to_complete"]
    return min_finish


def _min_finish_from_by_id(by_id: dict[str, dict[str, Any]]) -> dict[str, float]:
    topo = validate_dag_and_toposort(list(by_id.values()))
    completed = {mid for mid, item in by_id.items() if item.get("already_achieved", False)}
    prereqs: dict[str, list[str]] = {mid: [] for mid in by_id}
    for item in by_id.values():
        for target in item["unlocks"]:
            prereqs[target].append(item["id"])
    return compute_earliest_finish_days(by_id, topo, completed, prereqs)


def _compute_raw_paths(
    root_id: str,
    by_id: dict[str, dict[str, Any]],
    topo: list[str],
    completed: set[str],
) -> tuple[dict[str, float], dict[str, float]]:
    max_cond: dict[str, float] = {}
    max_days: dict[str, float] = {}
    for target in by_id[root_id]["unlocks"]:
        if target in completed:
            continue
        max_cond[target] = 1.0
        max_days[target] = by_id[target]["days_to_complete"]

    for node_id in topo:
        if node_id not in max_cond:
            continue
        node = by_id[node_id]
        base_cond = max_cond[node_id] * node["prob"]
        base_days = max_days[node_id]
        for child_id in node["unlocks"]:
            if child_id in completed:
                continue
            cand_days = base_days + by_id[child_id]["days_to_complete"]
            if base_cond > max_cond.get(child_id, -1.0):
                max_cond[child_id] = base_cond
            if cand_days > max_days.get(child_id, -1.0):
                max_days[child_id] = cand_days
    return max_cond, max_days


def reachability_for_root(
    root_id: str,
    by_id: dict[str, dict[str, Any]],
    topo: list[str],
    completed: set[str],
    prereqs: dict[str, list[str]],
    ancestors: dict[str, set[str]],
) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
    """Compute effective conditional prob, max remaining path days, and path deadline recovery."""
    max_cond, max_days = _compute_raw_paths(root_id, by_id, topo, completed)
    min_finish = compute_earliest_finish_days(by_id, topo, completed, prereqs)
    reachable = set(max_cond.keys())
    root_days = by_id[root_id]["days_to_complete"]

    eff_cond: dict[str, float] = {}
    path_rec: dict[str, float] = {}
    for node_id in topo:
        if node_id not in reachable:
            continue
        node_ancs = ancestors[node_id]
        if any(by_id[a_id]["prob"] == 0.0 for a_id in node_ancs):
            eff_cond[node_id] = 0.0
        else:
            ext_factor = 1.0
            for a_id in node_ancs:
                if a_id == root_id or a_id in reachable:
                    continue
                ext_factor *= by_id[a_id]["prob"]
            eff_cond[node_id] = max_cond[node_id] * ext_factor

        node = by_id[node_id]
        node_rec = 1.0
        ddl = node["days_to_deadline"]
        if ddl is not None and node["hard_deadline"]:
            path_finish = max(root_days + max_days[node_id], min_finish[node_id])
            if ddl < 0.0 or path_finish > ddl:
                node_rec = 1.0 - node["loss_if_missed"]
        anc_rec = 1.0
        for p_id in prereqs[node_id]:
            if p_id in path_rec and path_rec[p_id] < anc_rec:
                anc_rec = path_rec[p_id]
        path_rec[node_id] = min(node_rec, anc_rec)

    return eff_cond, max_days, path_rec


def _has_feasible_positive_descendant(
    move: dict[str, Any],
    max_days: dict[str, float],
    eff_cond: dict[str, float],
    path_rec: dict[str, float],
    by_id: dict[str, dict[str, Any]],
    own_meta: dict[str, tuple[float, str, float]],
    min_finish: dict[str, float] | None = None,
) -> bool:
    if min_finish is None:
        min_finish = _min_finish_from_by_id(by_id)
    root_days = move["days_to_complete"]
    for desc_id in max_days:
        if own_meta[desc_id][0] <= 0.0 or eff_cond[desc_id] <= 0.0 or path_rec[desc_id] <= 0.0:
            continue
        desc = by_id[desc_id]
        d_v = desc["days_to_deadline"]
        if d_v is None or not desc["hard_deadline"]:
            return True
        if d_v >= 0.0 and root_days + max_days[desc_id] <= d_v and min_finish[desc_id] <= d_v:
            return True
    return False


def _desc_has_attainable_positive_ev(
    desc_id: str,
    by_id: dict[str, dict[str, Any]],
    completed: set[str],
    eff_cond: dict[str, float],
    own_meta: dict[str, tuple[float, str, float]],
    path_rec: dict[str, float] | None = None,
) -> bool:
    if eff_cond.get(desc_id, 0.0) <= 0.0:
        return False
    stack = [desc_id]
    seen: set[str] = set()
    while stack:
        cur = stack.pop()
        if cur in seen or cur in completed or eff_cond.get(cur, 0.0) <= 0.0:
            continue
        seen.add(cur)
        rec_ok = True if path_rec is None else path_rec.get(cur, 0.0) > 0.0
        if own_meta[cur][0] > 0.0 and rec_ok:
            return True
        for child_id in by_id[cur]["unlocks"]:
            if child_id not in seen and child_id not in completed:
                stack.append(child_id)
    return False


def propagate_deadline(
    move: dict[str, Any],
    max_days: dict[str, float],
    eff_cond: dict[str, float],
    path_rec: dict[str, float],
    by_id: dict[str, dict[str, Any]],
    own_meta: dict[str, tuple[float, str, float]],
    blocked: bool,
    is_completed: bool,
    direct_ev: float,
    min_finish: dict[str, float] | None = None,
) -> tuple[float | None, bool, float, str | None]:
    """Propagate tightest feasible deadline (or infeasible deadline if sole value path)."""
    eff_deadline = move["days_to_deadline"]
    eff_hard = move["hard_deadline"]
    eff_loss = move["loss_if_missed"]
    propagated_from: str | None = None
    if blocked or is_completed:
        return eff_deadline, eff_hard, eff_loss, propagated_from
    if min_finish is None:
        min_finish = _min_finish_from_by_id(by_id)

    completed_ids = {mid for mid, m in by_id.items() if m.get("already_achieved")}
    feasible_best: tuple[float, float, str] | None = None
    infeasible_best: tuple[float, float, str] | None = None
    root_days = move["days_to_complete"]
    for desc_id in sorted(max_days):
        if not _desc_has_attainable_positive_ev(desc_id, by_id, completed_ids, eff_cond, own_meta):
            continue
        desc = by_id[desc_id]
        d_v = desc["days_to_deadline"]
        if d_v is None or not desc["hard_deadline"]:
            continue
        cand_deadline = d_v - max_days[desc_id]
        _d_ev, d_risk, _d_rec = own_meta[desc_id]
        is_feasible = (
            d_v >= 0.0
            and d_risk not in ("PAST_DUE", "INFEASIBLE")
            and cand_deadline >= root_days
            and min_finish[desc_id] <= d_v
        )
        if is_feasible:
            if not _desc_has_attainable_positive_ev(
                desc_id, by_id, completed_ids, eff_cond, own_meta, path_rec=path_rec
            ):
                continue
            if feasible_best is None or cand_deadline < feasible_best[0]:
                feasible_best = (cand_deadline, desc["loss_if_missed"], desc_id)
        elif cand_deadline < root_days:
            if infeasible_best is None or cand_deadline < infeasible_best[0]:
                infeasible_best = (cand_deadline, desc["loss_if_missed"], desc_id)

    if feasible_best is not None:
        cand_deadline, d_loss, desc_id = feasible_best
        if eff_deadline is None or cand_deadline < eff_deadline:
            return cand_deadline, True, d_loss, desc_id
        return eff_deadline, eff_hard, eff_loss, propagated_from

    if (
        infeasible_best is not None
        and direct_ev <= 0.0
        and not _has_feasible_positive_descendant(
            move, max_days, eff_cond, path_rec, by_id, own_meta, min_finish
        )
    ):
        cand_deadline, d_loss, desc_id = infeasible_best
        if eff_deadline is None or cand_deadline < eff_deadline:
            return cand_deadline, True, d_loss, desc_id

    return eff_deadline, eff_hard, eff_loss, propagated_from
