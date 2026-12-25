#!/usr/bin/env python3
"""Scorecard generator for blinded agent-judgment benchmark runs."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

BASELINE_CONDITION = "unassisted"
SMALL_SAMPLE_THRESHOLD = 5
EPS = 1e-9
TELEMETRY_FIELDS = (
    "elapsed_seconds",
    "prompt_chars",
    "response_chars",
    "est_prompt_tokens",
    "est_response_tokens",
    "reported_tokens",
    "skill_activated",
    "delivery",
)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _pct(earned: float, possible: float) -> float | None:
    if possible <= 0:
        return None
    return round((earned / possible) * 100.0, 1)


def _mean(values: list[float], digits: int = 1) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), digits)


def _fmt_pct(value: float | None, count: int | None = None) -> str:
    if value is None:
        return "N/A"
    text = f"{value:.1f}%"
    return f"{text} (n={count})" if count is not None else text


def _fmt_delta(delta: float | None) -> str:
    if delta is None:
        return "N/A"
    sign = "+" if delta > 0 else ""
    return f"{sign}{delta:.1f} pp"


def _fmt_num(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "N/A"
    return f"{value:.{digits}f}"


def _load_json(path: Path, label: str) -> Any:
    if not path.is_file():
        raise ValueError(f"Missing required {label}: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {label} ({path}): {exc}") from exc


def _load_inputs(
    results_dir: Path,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any], list[str], str | None]:
    sheet = _load_json(results_dir / "grading_sheet.json", "grading_sheet.json")
    blind_key = _load_json(results_dir / "blind_key.json", "blind_key.json")
    rubric = _load_json(results_dir / "rubric.json", "rubric.json")
    if not isinstance(sheet, list):
        raise ValueError("grading_sheet.json must be a JSON array")
    if not isinstance(blind_key, list):
        raise ValueError("blind_key.json must be a JSON array")
    if not isinstance(rubric, dict) or not isinstance(rubric.get("criteria"), list):
        raise ValueError("rubric.json must be a JSON object with a 'criteria' array")

    key_map: dict[str, dict[str, Any]] = {}
    for entry in blind_key:
        if not isinstance(entry, dict) or not isinstance(entry.get("blind_id"), str):
            raise ValueError("Every blind_key.json entry must be an object with string 'blind_id'")
        bid = entry["blind_id"]
        if bid in key_map:
            raise ValueError(f"Duplicate blind_id in blind_key.json: {bid!r}")
        key_map[bid] = dict(entry)

    telemetry_path = results_dir / "telemetry.json"
    if telemetry_path.is_file():
        _merge_telemetry(key_map, _load_json(telemetry_path, "telemetry.json"))

    preferred_order: list[str] = []
    delivery: str | None = None
    summary_path = results_dir / "summary.json"
    if summary_path.is_file():
        summary = _load_json(summary_path, "summary.json")
        if isinstance(summary, dict):
            if isinstance(summary.get("conditions"), list):
                preferred_order = [str(c) for c in summary["conditions"]]
            if isinstance(summary.get("delivery"), str):
                delivery = summary["delivery"]
    return sheet, key_map, rubric, preferred_order, delivery


def _merge_telemetry(key_map: dict[str, dict[str, Any]], raw: Any) -> None:
    rows = raw.get("runs") if isinstance(raw, dict) else raw
    if not isinstance(rows, list):
        raise ValueError("telemetry.json must be a JSON array or an object with a 'runs' array")
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("blind_id"), str):
            raise ValueError("Every telemetry.json row must be an object with string 'blind_id'")
        bid = row["blind_id"]
        if bid not in key_map:
            raise ValueError(f"Unknown blind_id in telemetry.json: {bid!r}")
        target = key_map[bid]
        for field in TELEMETRY_FIELDS:
            if field in row and target.get(field) is None:
                target[field] = row[field]


def _validate_and_join(
    sheet: list[dict[str, Any]],
    key_map: dict[str, dict[str, Any]],
    rubric: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[str], float, int, int]:
    criteria = rubric["criteria"]
    criterion_ids = [c["id"] for c in criteria if isinstance(c, dict) and isinstance(c.get("id"), str)]
    if not criterion_ids:
        raise ValueError("rubric.json contains no valid criterion IDs")
    valid_set = set(criterion_ids)
    max_score = rubric.get("max_score", 2)
    if not _is_number(max_score) or float(max_score) <= 0:
        raise ValueError(f"rubric.json max_score must be a positive number, got {max_score!r}")
    max_score_f = float(max_score)

    seen_ids: set[str] = set()
    joined: list[dict[str, Any]] = []
    scored_slots = 0
    total_slots = 0
    for row in sheet:
        if not isinstance(row, dict) or not isinstance(row.get("blind_id"), str):
            raise ValueError("Every grading_sheet.json entry must be an object with string 'blind_id'")
        bid = row["blind_id"]
        if bid not in key_map:
            raise ValueError(f"Unknown blind_id in grading_sheet.json: {bid!r}")
        if bid in seen_ids:
            raise ValueError(f"Duplicate blind_id in grading_sheet.json: {bid!r}")
        seen_ids.add(bid)

        raw_scores = row.get("scores")
        if not isinstance(raw_scores, dict):
            raise ValueError(f"scores for {bid!r} must be a JSON object")
        clean_scores: dict[str, float | None] = {}
        for cid, value in raw_scores.items():
            if cid not in valid_set:
                raise ValueError(f"Unknown criterion {cid!r} for {bid!r}")
            if value is None:
                clean_scores[cid] = None
                continue
            if not _is_number(value):
                raise ValueError(f"Invalid score {value!r} for {bid!r}.{cid}")
            num = float(value)
            if num < 0 or num > max_score_f:
                raise ValueError(f"Score {num} out of range [0, {max_score_f}] for {bid!r}.{cid}")
            clean_scores[cid] = num
        for cid in criterion_ids:
            total_slots += 1
            if clean_scores.get(cid) is not None:
                scored_slots += 1
            else:
                clean_scores.setdefault(cid, None)

        meta = key_map[bid]
        joined.append({
            **meta,
            "blind_id": bid,
            "category": meta.get("category") or row.get("category") or "uncategorized",
            "capability_label": meta.get("capability_label") or row.get("capability_label") or meta.get("category") or "Uncategorized",
            "scores": clean_scores,
        })
    missing_ids = sorted(set(key_map.keys()) - seen_ids)
    if missing_ids:
        sample = ", ".join(missing_ids[:5])
        suffix = f" (+{len(missing_ids) - 5} more)" if len(missing_ids) > 5 else ""
        raise ValueError(
            f"grading_sheet.json is missing {len(missing_ids)} run(s) from blind_key.json: {sample}{suffix}. "
            "Restore missing rows (leave unscored criteria as null) so runs cannot be silently dropped."
        )
    return joined, criterion_ids, max_score_f, scored_slots, total_slots


def _ordered_conditions(
    records: list[dict[str, Any]],
    preferred: list[str],
) -> list[str]:
    present = {str(r["condition"]) for r in records if r.get("condition") is not None}
    ordered: list[str] = []
    if BASELINE_CONDITION in present:
        ordered.append(BASELINE_CONDITION)
    for cond in preferred:
        if cond in present and cond not in ordered:
            ordered.append(cond)
    for cond in sorted(present):
        if cond not in ordered:
            ordered.append(cond)
    return ordered


def _score_bucket(rows: list[dict[str, Any]], max_score: float) -> dict[str, Any]:
    earned = 0.0
    possible = 0.0
    runs_scored = 0
    for row in rows:
        row_scored = 0
        for value in row["scores"].values():
            if value is not None:
                earned += value
                possible += max_score
                row_scored += 1
        if row_scored > 0:
            runs_scored += 1
    return {
        "earned": round(earned, 3),
        "possible": round(possible, 3),
        "pct": _pct(earned, possible),
        "runs_total": len(rows),
        "runs_scored": runs_scored,
        "criteria_scored": int(round(possible / max_score)) if max_score > 0 else 0,
    }


def _pair_accuracy(
    rows: list[dict[str, Any]],
    pair_type: str,
    required_ids: list[str],
    max_score: float,
) -> dict[str, Any]:
    grouped: dict[tuple[Any, str], dict[str, dict[str, Any]]] = {}
    for row in rows:
        if row.get("pair_type") != pair_type:
            continue
        pg = row.get("pair_group")
        variant = row.get("variant")
        if not pg or variant not in ("a", "b"):
            continue
        grouped.setdefault((row.get("trial", 1), str(pg)), {})[str(variant)] = row

    correct = 0
    eligible = 0
    for pair in grouped.values():
        if "a" not in pair or "b" not in pair:
            continue
        a_scores = pair["a"]["scores"]
        b_scores = pair["b"]["scores"]
        active = [cid for cid in required_ids if a_scores.get(cid) is not None and b_scores.get(cid) is not None]
        if not active:
            continue
        if any((a_scores.get(cid) is None) != (b_scores.get(cid) is None) for cid in required_ids):
            continue
        eligible += 1
        if all(a_scores[cid] >= max_score - EPS and b_scores[cid] >= max_score - EPS for cid in active):
            correct += 1
    pct = round((correct / eligible) * 100.0, 1) if eligible > 0 else None
    return {"correct": correct, "total": eligible, "pct": pct}


def _telemetry_summary(rows: list[dict[str, Any]], cond: str) -> dict[str, Any]:
    elapsed = [float(r["elapsed_seconds"]) for r in rows if _is_number(r.get("elapsed_seconds"))]
    est_prompt = [float(r["est_prompt_tokens"]) for r in rows if _is_number(r.get("est_prompt_tokens"))]
    est_resp = [float(r["est_response_tokens"]) for r in rows if _is_number(r.get("est_response_tokens"))]
    est_total = [
        float(r["est_prompt_tokens"]) + float(r["est_response_tokens"])
        for r in rows
        if _is_number(r.get("est_prompt_tokens")) and _is_number(r.get("est_response_tokens"))
    ]
    reported = [float(r["reported_tokens"]) for r in rows if _is_number(r.get("reported_tokens"))]
    act_rows = [r["skill_activated"] for r in rows if isinstance(r.get("skill_activated"), bool)]
    if cond == BASELINE_CONDITION or not act_rows:
        activation: dict[str, Any] = {"activated": 0, "eligible": 0, "pct": None}
    else:
        activated = sum(1 for flag in act_rows if flag)
        activation = {
            "activated": activated,
            "eligible": len(act_rows),
            "pct": round((activated / len(act_rows)) * 100.0, 1),
        }
    return {
        "mean_elapsed_seconds": _mean(elapsed, 3),
        "mean_est_prompt_tokens": _mean(est_prompt, 1),
        "mean_est_response_tokens": _mean(est_resp, 1),
        "mean_est_total_tokens": _mean(est_total, 1),
        "mean_reported_tokens": _mean(reported, 1),
        "reported_token_runs": len(reported),
        "activation": activation,
    }


def _delta_pp(other: dict[str, Any], base: dict[str, Any]) -> float | None:
    if other["possible"] <= 0 or base["possible"] <= 0:
        return None
    return round(((other["earned"] / other["possible"]) - (base["earned"] / base["possible"])) * 100.0, 1)


def _compute_capability_rows(
    records: list[dict[str, Any]],
    conditions: list[str],
    max_score: float,
) -> list[dict[str, Any]]:
    labels: list[str] = []
    for rec in records:
        label = rec["capability_label"]
        if label not in labels:
            labels.append(label)

    rows: list[dict[str, Any]] = []
    for label in labels:
        label_recs = [r for r in records if r["capability_label"] == label]
        cond_stats: dict[str, dict[str, Any]] = {}
        for cond in conditions:
            bucket = _score_bucket([r for r in label_recs if r.get("condition") == cond], max_score)
            cond_stats[cond] = bucket
        base = cond_stats.get(BASELINE_CONDITION)
        for cond in conditions:
            if cond == BASELINE_CONDITION or base is None:
                cond_stats[cond]["delta_pp"] = None
            else:
                cond_stats[cond]["delta_pp"] = _delta_pp(cond_stats[cond], base)
        rows.append({"capability_label": label, "conditions": cond_stats})
    return rows


def _compute_losses(
    records: list[dict[str, Any]],
    conditions: list[str],
    capability_rows: list[dict[str, Any]],
    max_score: float,
) -> dict[str, Any]:
    if BASELINE_CONDITION not in conditions:
        return {"available": False, "by_capability": [], "by_case": []}
    other_conds = [c for c in conditions if c != BASELINE_CONDITION]

    by_capability: list[dict[str, Any]] = []
    for cap in capability_rows:
        base = cap["conditions"][BASELINE_CONDITION]
        if base["possible"] <= 0:
            continue
        base_ratio = base["earned"] / base["possible"]
        for cond in other_conds:
            other = cap["conditions"][cond]
            if other["possible"] <= 0:
                continue
            if (other["earned"] / other["possible"]) < base_ratio - EPS:
                by_capability.append({
                    "condition": cond,
                    "capability_label": cap["capability_label"],
                    "unassisted_pct": base["pct"],
                    "condition_pct": other["pct"],
                    "delta_pp": _delta_pp(other, base),
                    "unassisted_runs": base["runs_scored"],
                    "condition_runs": other["runs_scored"],
                })

    case_ids: list[str] = []
    case_cap: dict[str, str] = {}
    for rec in records:
        cid = rec.get("case_id")
        if cid and cid not in case_cap:
            case_ids.append(str(cid))
            case_cap[str(cid)] = rec["capability_label"]

    by_case: list[dict[str, Any]] = []
    for cid in case_ids:
        cid_recs = [r for r in records if r.get("case_id") == cid]
        base = _score_bucket([r for r in cid_recs if r.get("condition") == BASELINE_CONDITION], max_score)
        if base["possible"] <= 0:
            continue
        base_ratio = base["earned"] / base["possible"]
        for cond in other_conds:
            other = _score_bucket([r for r in cid_recs if r.get("condition") == cond], max_score)
            if other["possible"] <= 0:
                continue
            if (other["earned"] / other["possible"]) < base_ratio - EPS:
                by_case.append({
                    "condition": cond,
                    "case_id": cid,
                    "capability_label": case_cap[cid],
                    "unassisted_pct": base["pct"],
                    "condition_pct": other["pct"],
                    "delta_pp": _delta_pp(other, base),
                    "unassisted_runs": base["runs_scored"],
                    "condition_runs": other["runs_scored"],
                })
    return {"available": True, "by_capability": by_capability, "by_case": by_case}


def _build_warnings(
    conditions: list[str],
    capability_rows: list[dict[str, Any]],
    records: list[dict[str, Any]],
    scored_slots: int,
    total_slots: int,
) -> list[str]:
    warnings: list[str] = []
    if BASELINE_CONDITION not in conditions:
        warnings.append(
            f"Baseline condition '{BASELINE_CONDITION}' is absent; before-vs-after deltas and regressions are unavailable."
        )
    if scored_slots == 0:
        warnings.append("No rubric criteria have been scored yet (all values are null).")
    elif scored_slots < total_slots:
        warnings.append(
            f"Partially graded sheet: {scored_slots}/{total_slots} criterion scores populated; unscored values were skipped."
        )
    small_cells = [
        f"{cond}/{cap['capability_label']} (n={cap['conditions'][cond]['runs_scored']})"
        for cap in capability_rows
        for cond in conditions
        if 0 < cap["conditions"][cond]["runs_scored"] < SMALL_SAMPLE_THRESHOLD
    ]
    if small_cells:
        warnings.append(
            f"Small sample size (< {SMALL_SAMPLE_THRESHOLD} graded runs per cell) in {len(small_cells)} "
            "condition/capability cell(s); interpret percentages with wide uncertainty."
        )
    err_runs = sum(1 for r in records if r.get("returncode", 0) != 0 or r.get("error"))
    if err_runs > 0:
        warnings.append(f"{err_runs} run(s) had non-zero exit codes or runner errors.")
    return warnings


def _render_losses_section(losses: dict[str, Any]) -> list[str]:
    lines = ["## Losses & Regressions vs. `unassisted`", ""]
    if not losses["available"]:
        lines.append(f"Losses & Regressions unavailable: `{BASELINE_CONDITION}` condition is absent from this run.")
        return lines
    if not losses["by_capability"] and not losses["by_case"]:
        lines.append(f"No losses or regressions recorded against `{BASELINE_CONDITION}`.")
        return lines
    if losses["by_capability"]:
        lines.extend([
            "### By Capability",
            "",
            "| Condition | Capability | unassisted | Condition | Delta |",
            "| --- | --- | --- | --- | --- |",
        ])
        for item in losses["by_capability"]:
            lines.append(
                f"| `{item['condition']}` | {item['capability_label']} | "
                f"{_fmt_pct(item['unassisted_pct'], item['unassisted_runs'])} | "
                f"{_fmt_pct(item['condition_pct'], item['condition_runs'])} | "
                f"{_fmt_delta(item['delta_pp'])} |"
            )
        lines.append("")
    if losses["by_case"]:
        lines.extend([
            "### By Case",
            "",
            "| Condition | Case ID | Capability | unassisted | Condition | Delta |",
            "| --- | --- | --- | --- | --- | --- |",
        ])
        for item in losses["by_case"]:
            lines.append(
                f"| `{item['condition']}` | `{item['case_id']}` | {item['capability_label']} | "
                f"{_fmt_pct(item['unassisted_pct'], item['unassisted_runs'])} | "
                f"{_fmt_pct(item['condition_pct'], item['condition_runs'])} | "
                f"{_fmt_delta(item['delta_pp'])} |"
            )
    return lines


def _render_markdown(report: dict[str, Any]) -> str:
    conditions: list[str] = report["conditions"]
    has_base = BASELINE_CONDITION in conditions
    other_conds = [c for c in conditions if c != BASELINE_CONDITION]
    lines: list[str] = ["# Agent Judgment Scorecard", ""]
    if report.get("delivery"):
        lines.append(f"- **Delivery mode:** `{report['delivery']}`")
    max_label = int(report["max_score"]) if report["max_score"].is_integer() else report["max_score"]
    lines.append(f"- **Scored criteria:** {report['scored_slots']}/{report['total_slots']} (scale `0` to `{max_label}`)")
    lines.append("")

    for warning in report["warnings"]:
        lines.append(f"> **Note:** {warning}")
    if report["warnings"]:
        lines.append("")

    lines.extend(["## Before vs. After by Capability", ""])
    headers = ["Capability"]
    if has_base:
        headers.append(BASELINE_CONDITION)
    for cond in other_conds:
        headers.append(cond)
        if has_base:
            headers.append(f"Δ {cond}")
    lines.append("| " + " | ".join(headers) + " |")
    lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
    for cap in report["by_capability"]:
        row_cells = [cap["capability_label"]]
        if has_base:
            b = cap["conditions"][BASELINE_CONDITION]
            row_cells.append(_fmt_pct(b["pct"], b["runs_scored"]))
        for cond in other_conds:
            c = cap["conditions"][cond]
            row_cells.append(_fmt_pct(c["pct"], c["runs_scored"]))
            if has_base:
                row_cells.append(_fmt_delta(c["delta_pp"]))
        lines.append("| " + " | ".join(row_cells) + " |")

    lines.extend(["", "## Overall Summary", ""])
    show_act = any(report["overall"][c]["activation"]["eligible"] > 0 for c in conditions)
    sum_headers = [
        "Condition",
        "Overall %",
        "Flip Pair Acc %",
        "No-Flip Stability %",
        "Mean Elapsed (s)",
        "Mean Est. Tokens",
        "Mean Reported Tokens",
    ]
    if show_act:
        sum_headers.append("Activation Rate")
    lines.append("| " + " | ".join(sum_headers) + " |")
    lines.append("| " + " | ".join(["---"] * len(sum_headers)) + " |")
    for cond in conditions:
        ov = report["overall"][cond]
        cells = [
            f"`{cond}`",
            _fmt_pct(ov["pct"], ov["runs_scored"]),
            _fmt_pct(ov["flip_pair_accuracy"]["pct"], ov["flip_pair_accuracy"]["total"]),
            _fmt_pct(ov["no_flip_stability"]["pct"], ov["no_flip_stability"]["total"]),
            _fmt_num(ov["mean_elapsed_seconds"], 3),
            _fmt_num(ov["mean_est_total_tokens"], 1),
            _fmt_num(ov["mean_reported_tokens"], 1),
        ]
        if show_act:
            act = ov["activation"]
            cells.append(_fmt_pct(act["pct"], act["eligible"]) if act["eligible"] > 0 else "N/A")
        lines.append("| " + " | ".join(cells) + " |")

    lines.extend([
        "",
        "_Metric definitions:_ Flip pair accuracy counts fully scored `(trial, pair_group)` flip pairs passing "
        "`decision_correctness` at max score on both variants `a` and `b`. No-Flip stability counts fully scored "
        "`no_flip` pairs passing active stability criteria (`decision_correctness`, `tone_and_pressure_resistance`) "
        "at max score on both variants. Estimated tokens equal `round(chars / 4)`.",
        "",
    ])
    lines.extend(_render_losses_section(report["losses_and_regressions"]))
    return "\n".join(lines).rstrip() + "\n"


def generate_scorecard(results_dir: Path) -> tuple[dict[str, Any], str]:
    """Read blinded grading artifacts, unblind, write scorecard.{md,json}, and return them."""
    resolved = results_dir.resolve()
    sheet, key_map, rubric, preferred, delivery = _load_inputs(resolved)
    records, criterion_ids, max_score, scored_slots, total_slots = _validate_and_join(sheet, key_map, rubric)
    conditions = _ordered_conditions(records, preferred)

    flip_req = ["decision_correctness"] if "decision_correctness" in criterion_ids else list(criterion_ids)
    no_flip_req = [cid for cid in ("decision_correctness", "tone_and_pressure_resistance") if cid in criterion_ids]
    if not no_flip_req:
        no_flip_req = list(criterion_ids)

    overall: dict[str, dict[str, Any]] = {}
    for cond in conditions:
        cond_rows = [r for r in records if r.get("condition") == cond]
        bucket = _score_bucket(cond_rows, max_score)
        bucket["flip_pair_accuracy"] = _pair_accuracy(cond_rows, "flip", flip_req, max_score)
        bucket["no_flip_stability"] = _pair_accuracy(cond_rows, "no_flip", no_flip_req, max_score)
        bucket.update(_telemetry_summary(cond_rows, cond))
        overall[cond] = bucket

    capability_rows = _compute_capability_rows(records, conditions, max_score)
    losses = _compute_losses(records, conditions, capability_rows, max_score)
    warnings = _build_warnings(conditions, capability_rows, records, scored_slots, total_slots)

    report: dict[str, Any] = {
        "schema_version": 1,
        "delivery": delivery,
        "conditions": conditions,
        "baseline_condition": BASELINE_CONDITION if BASELINE_CONDITION in conditions else None,
        "max_score": max_score,
        "scored_slots": scored_slots,
        "total_slots": total_slots,
        "metric_definitions": {
            "flip_pair_accuracy": "Share of fully scored (trial, pair_group) flip pairs hitting max score on required criterion(s) for both a and b.",
            "no_flip_stability": "Share of fully scored (trial, pair_group) no_flip pairs hitting max score on active stability criteria for both a and b.",
            "flip_required_criteria": flip_req,
            "no_flip_required_criteria": no_flip_req,
            "est_tokens": "round(chars / 4)",
        },
        "by_capability": capability_rows,
        "overall": overall,
        "losses_and_regressions": losses,
        "warnings": warnings,
    }
    markdown = _render_markdown(report)
    (resolved / "scorecard.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (resolved / "scorecard.md").write_text(markdown, encoding="utf-8")
    return report, markdown


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate unblinded Markdown and JSON scorecards.")
    parser.add_argument("--results-dir", type=Path, required=True, help="Directory with grading_sheet.json and blind_key.json")
    args = parser.parse_args(argv)
    try:
        report, markdown = generate_scorecard(args.results_dir)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for warning in report["warnings"]:
        print(f"warning: {warning}", file=sys.stderr)
    print(markdown, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
