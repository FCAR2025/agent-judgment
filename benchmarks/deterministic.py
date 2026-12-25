#!/usr/bin/env python3
"""Deterministic algorithmic regression handlers for agent-judgment benchmarks."""

from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable


def _run_cmd(
    argv: list[str],
    *,
    stdin_text: str | None = None,
    timeout: int = 30,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=str(cwd) if cwd else None,
        env=env,
        shell=False,
    )


def _score_script(repo_root: Path) -> Path:
    return repo_root / "skills" / "whats-next" / "scripts" / "score_moves.py"


def _ledger_script(repo_root: Path) -> Path:
    return repo_root / "skills" / "what-if" / "scripts" / "whatif_ledger.py"


def _index_moves(payload: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], list[str], list[str], list[str]]:
    exec_list = list(payload.get("executable_moves") or [])
    blocked_list = list(payload.get("blocked_moves") or [])
    completed_list = list(payload.get("completed_moves") or [])
    by_id: dict[str, dict[str, Any]] = {}
    for bucket in (exec_list, blocked_list, completed_list):
        for item in bucket:
            if isinstance(item, dict) and "id" in item:
                by_id[item["id"]] = item
    for item in payload.get("moves") or []:
        if isinstance(item, dict) and "id" in item and item["id"] not in by_id:
            by_id[item["id"]] = item
    exec_ids = [m["id"] for m in exec_list if isinstance(m, dict) and "id" in m]
    blocked_ids = [m["id"] for m in blocked_list if isinstance(m, dict) and "id" in m]
    completed_ids = [m["id"] for m in completed_list if isinstance(m, dict) and "id" in m]
    return by_id, exec_ids, blocked_ids, completed_ids


def _check_close(label: str, actual: Any, target: float, tol: float, errors: list[str]) -> None:
    if not isinstance(actual, (int, float)) or isinstance(actual, bool) or not math.isfinite(actual):
        errors.append(f"{label}: expected number ~{target}, got {actual!r}")
        return
    if abs(float(actual) - float(target)) > tol:
        errors.append(f"{label}: expected {target} +/- {tol}, got {actual}")


def _assert_rank_fields(payload: dict[str, Any], expected: dict[str, Any], errors: list[str]) -> None:
    tol = float(expected.get("tolerance", 0.01))
    by_id, exec_ids, blocked_ids, completed_ids = _index_moves(payload)

    if "executable_order" in expected and exec_ids != expected["executable_order"]:
        errors.append(f"executable_order: expected {expected['executable_order']}, got {exec_ids}")
    if "winner" in expected:
        actual_winner = exec_ids[0] if exec_ids else None
        if actual_winner != expected["winner"]:
            errors.append(f"winner: expected {expected['winner']!r}, got {actual_winner!r}")
    if "blocked_ids" in expected and sorted(blocked_ids) != sorted(expected["blocked_ids"]):
        errors.append(f"blocked_ids: expected {expected['blocked_ids']}, got {blocked_ids}")
    if "completed_ids" in expected and sorted(completed_ids) != sorted(expected["completed_ids"]):
        errors.append(f"completed_ids: expected {expected['completed_ids']}, got {completed_ids}")
    if "recommendation" in expected and payload.get("recommendation") != expected["recommendation"]:
        errors.append(f"recommendation: expected {expected['recommendation']!r}, got {payload.get('recommendation')!r}")
    if "suggest_what_if" in expected and bool(payload.get("suggest_what_if")) != bool(expected["suggest_what_if"]):
        errors.append(f"suggest_what_if: expected {expected['suggest_what_if']!r}, got {payload.get('suggest_what_if')!r}")

    _assert_per_move_fields(by_id, expected, tol, errors)


def _assert_per_move_fields(
    by_id: dict[str, dict[str, Any]],
    expected: dict[str, Any],
    tol: float,
    errors: list[str],
) -> None:
    field_map = (
        ("scores", "score"),
        ("direct_evs", "direct_ev"),
        ("unlocked_evs", "unlocked_downstream_ev"),
        ("total_evs", "total_ev"),
        ("effective_deadlines", "effective_deadline"),
    )
    for exp_key, move_key in field_map:
        for mid, target in expected.get(exp_key, {}).items():
            if mid not in by_id:
                errors.append(f"{exp_key}[{mid}]: move missing from output")
                continue
            _check_close(f"{mid}.{move_key}", by_id[mid].get(move_key), target, tol, errors)

    for mid, risk in expected.get("deadline_risks", {}).items():
        actual = by_id.get(mid, {}).get("deadline_risk")
        if actual != risk:
            errors.append(f"{mid}.deadline_risk: expected {risk!r}, got {actual!r}")

    for mid, src_id in expected.get("propagated_from", {}).items():
        actual = by_id.get(mid, {}).get("propagated_deadline_from")
        if actual != src_id and (not isinstance(actual, list) or src_id not in actual):
            errors.append(f"{mid}.propagated_deadline_from: expected {src_id!r}, got {actual!r}")

    for mid, required_flags in expected.get("flags_include", {}).items():
        flags = set(by_id.get(mid, {}).get("flags") or [])
        for flag in required_flags:
            if flag not in flags:
                errors.append(f"{mid}.flags: missing {flag!r} (got {sorted(flags)})")

    for mid, forbidden_flags in expected.get("flags_exclude", {}).items():
        flags = set(by_id.get(mid, {}).get("flags") or [])
        for flag in forbidden_flags:
            if flag in flags:
                errors.append(f"{mid}.flags: unexpected {flag!r} (got {sorted(flags)})")


def _invoke_score(repo_root: Path, subcmd: str, payload: dict[str, Any]) -> subprocess.CompletedProcess[str]:
    script = _score_script(repo_root)
    if not script.is_file():
        raise FileNotFoundError(f"Missing scorer script: {script}")
    return _run_cmd([sys.executable, str(script), subcmd, "--json"], stdin_text=json.dumps(payload))


def _handle_score_rank(case: dict[str, Any], repo_root: Path) -> list[str]:
    proc = _invoke_score(repo_root, "rank", case["input"])
    expected_rc = int(case["expected"].get("exit_code", 0))
    if proc.returncode != expected_rc:
        return [f"exit_code: expected {expected_rc}, got {proc.returncode} (stderr={proc.stderr.strip()})"]
    if expected_rc != 0:
        return []
    errors: list[str] = []
    payload = json.loads(proc.stdout)
    _assert_rank_fields(payload, case["expected"], errors)
    return errors


def _handle_score_pair(case: dict[str, Any], repo_root: Path) -> list[str]:
    errors: list[str] = []
    for variant in case["variants"]:
        label = variant["label"]
        proc = _invoke_score(repo_root, "rank", variant["input"])
        expected_rc = int(variant["expected"].get("exit_code", 0))
        if proc.returncode != expected_rc:
            errors.append(f"{label}: expected exit {expected_rc}, got {proc.returncode} (stderr={proc.stderr.strip()})")
            continue
        if expected_rc != 0:
            continue
        sub_errors: list[str] = []
        _assert_rank_fields(json.loads(proc.stdout), variant["expected"], sub_errors)
        errors.extend(f"{label}: {err}" for err in sub_errors)
    return errors


def _handle_score_invalid(case: dict[str, Any], repo_root: Path) -> list[str]:
    return _handle_score_pair(case, repo_root)


def _handle_score_minimax(case: dict[str, Any], repo_root: Path) -> list[str]:
    proc = _invoke_score(repo_root, "rank", case["input"])
    if proc.returncode != 0:
        return [f"exit_code: expected 0, got {proc.returncode} (stderr={proc.stderr.strip()})"]
    payload = json.loads(proc.stdout)
    mm = payload.get("minimax_regret")
    if not isinstance(mm, dict):
        return [f"minimax_regret missing from rank output: keys={sorted(payload.keys())}"]
    errors: list[str] = []
    expected = case["expected"]
    tol = float(expected.get("tolerance", 0.001))
    if mm.get("winner_id") != expected["minimax_winner"]:
        errors.append(f"minimax_regret.winner_id: expected {expected['minimax_winner']!r}, got {mm.get('winner_id')!r}")
    table = mm.get("table") or {}
    for mid in expected.get("excluded_ids", []):
        if mid in table:
            errors.append(f"minimax_regret.table unexpectedly includes excluded move {mid!r}")
    for mid, target in expected["max_regrets"].items():
        if mid not in table or "max_regret" not in table[mid]:
            errors.append(f"max_regret missing for {mid!r} (got keys {sorted(table.keys())})")
        else:
            _check_close(f"max_regret[{mid}]", table[mid]["max_regret"], target, tol, errors)
    return errors


def _handle_voi_cases(case: dict[str, Any], repo_root: Path) -> list[str]:
    errors: list[str] = []
    for variant in case["variants"]:
        label = variant["label"]
        expected = variant["expected"]
        proc = _invoke_score(repo_root, "voi", variant["input"])
        expected_rc = int(expected.get("exit_code", 0))
        if proc.returncode != expected_rc:
            errors.append(f"{label}: expected exit {expected_rc}, got {proc.returncode} (stderr={proc.stderr.strip()})")
            continue
        if expected_rc != 0:
            continue
        data = json.loads(proc.stdout)
        tol = float(expected.get("tolerance", 0.001))
        if data.get("verdict") != expected["decision"]:
            errors.append(f"{label}: verdict expected {expected['decision']!r}, got {data.get('verdict')!r}")
        for key in ("evpi", "net_evpi_upper_bound"):
            if key in expected:
                _check_close(f"{label}.{key}", data.get(key), expected[key], tol, errors)
        if "break_even_info_efficiency" in expected:
            target = expected["break_even_info_efficiency"]
            actual = data.get("break_even_info_efficiency")
            if target is None:
                if actual is not None:
                    errors.append(f"{label}.break_even_info_efficiency: expected None, got {actual!r}")
            else:
                _check_close(f"{label}.break_even_info_efficiency", actual, target, tol, errors)
    return errors


def _log_manual_bet(script: Path, ledger: Path, idx: int) -> tuple[str | None, str | None]:
    proc = _run_cmd([
        sys.executable, str(script), "log",
        "--ledger", str(ledger),
        "--allow-manual-settle",
        "--domain", "ops",
        "--kind", "shock",
        "--premise", f"Premise {idx}",
        "--verdict", "Watch threshold",
        "--flip-point", "Threshold breached",
        "--sign", f"Metric {idx} crosses limit",
        "--due-date", "2026-12-31",
        "--owner", "ops-owner",
        "--move", "Mitigate immediately",
        "--weakest-link", "counted",
        "--odds", "80",
        "--json",
    ])
    if proc.returncode != 0:
        return None, f"log bet {idx} failed (rc={proc.returncode}): {proc.stderr.strip()}"
    return json.loads(proc.stdout)["id"], None


def _handle_ledger_prevented(case: dict[str, Any], repo_root: Path) -> list[str]:
    script = _ledger_script(repo_root)
    if not script.is_file():
        return [f"Missing ledger script: {script}"]
    exp = case["expected"]
    tol = float(exp.get("tolerance", 0.001))
    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="bench-ledger-") as tmp:
        ledger = Path(tmp) / "ledger.jsonl"
        ids: list[str] = []
        for idx in range(1, 4):
            fid, err = _log_manual_bet(script, ledger, idx)
            if err or fid is None:
                return [err or f"missing id for bet {idx}"]
            ids.append(fid)

        empty_proc = _run_cmd([
            sys.executable, str(script), "score", "--ledger", str(ledger),
            "--id", ids[0], "--outcome", "prevented", "--intervention", "   ",
        ])
        if empty_proc.returncode != 2:
            errors.append(f"empty --intervention: expected exit 2, got {empty_proc.returncode}")

        iv_proc = _run_cmd([
            sys.executable, str(script), "intervene", "--ledger", str(ledger),
            "--id", ids[0], "--intervention", "Patched retry guard before deadline",
        ])
        if iv_proc.returncode != 0:
            errors.append(f"intervene subcommand failed (rc={iv_proc.returncode}): {iv_proc.stderr.strip()}")

        for idx, fid in enumerate(ids):
            sc_proc = _run_cmd([
                sys.executable, str(script), "score", "--ledger", str(ledger),
                "--id", fid, "--outcome", "prevented",
                "--intervention", f"Mitigation {idx + 1} applied before outcome",
            ])
            if sc_proc.returncode != 0:
                errors.append(f"score prevented {fid} failed (rc={sc_proc.returncode}): {sc_proc.stderr.strip()}")

        _check_prevented_due(script, ledger, exp, tol, errors, mixed=False)
        fid4, err = _log_manual_bet(script, ledger, 4)
        if err or fid4 is None:
            errors.append(err or "missing id for bet 4")
        else:
            sc4 = _run_cmd([
                sys.executable, str(script), "score", "--ledger", str(ledger),
                "--id", fid4, "--outcome", "right", "--lesson", "Unmitigated sign fired",
            ])
            if sc4.returncode != 0:
                errors.append(f"score right {fid4} failed: {sc4.stderr.strip()}")
            _check_prevented_due(script, ledger, exp, tol, errors, mixed=True)
    return errors


def _check_prevented_due(
    script: Path,
    ledger: Path,
    exp: dict[str, Any],
    tol: float,
    errors: list[str],
    *,
    mixed: bool,
) -> None:
    label = "mixed" if mixed else "prevented_only"
    proc = _run_cmd([sys.executable, str(script), "due", "--ledger", str(ledger), "--json"])
    if proc.returncode != 0:
        errors.append(f"{label} due failed (rc={proc.returncode}): {proc.stderr.strip()}")
        return
    cal = json.loads(proc.stdout).get("calibration", {}).get("ops", {})
    if not cal:
        errors.append(f"{label}: calibration['ops'] missing from due --json output")
        return
    expected_right = 1 if mixed else 0
    if cal.get("right") != expected_right or cal.get("wrong") != 0:
        errors.append(f"{label}: expected right={expected_right}, wrong=0, got {cal.get('right')}/{cal.get('wrong')}")
    if cal.get("prevented") != exp["prevented_count"]:
        errors.append(f"{label}: prevented expected {exp['prevented_count']}, got {cal.get('prevented')}")
    if cal.get("downgrade_confidence") is not False:
        errors.append(f"{label}: downgrade_confidence expected False, got {cal.get('downgrade_confidence')!r}")
    if not mixed:
        if cal.get("hit_rate") is not None or cal.get("odds_miss") is not None:
            errors.append(f"{label}: expected null hit_rate/odds_miss, got {cal.get('hit_rate')}/{cal.get('odds_miss')}")
        _check_close(f"{label}.prevented_rate", cal.get("prevented_rate"), exp["prevented_rate"], tol, errors)
        _check_close(f"{label}.worst_case_odds_miss", cal.get("worst_case_odds_miss"), exp["worst_case_odds_miss"], tol, errors)
    else:
        _check_close(f"{label}.prevented_rate", cal.get("prevented_rate"), exp["mixed_prevented_rate"], tol, errors)
        _check_close(f"{label}.odds_miss", cal.get("odds_miss"), exp["mixed_odds_miss"], tol, errors)
        _check_close(
            f"{label}.worst_case_odds_miss",
            cal.get("worst_case_odds_miss"),
            exp["mixed_worst_case_odds_miss"],
            tol,
            errors,
        )


def _handle_ledger_check(case: dict[str, Any], repo_root: Path) -> list[str]:
    script = _ledger_script(repo_root)
    if not script.is_file():
        return [f"Missing ledger script: {script}"]
    errors: list[str] = []
    for variant in case["variants"]:
        label = variant["label"]
        exp = variant["expected"]
        proc = _run_cmd(
            [sys.executable, str(script), "check", "--gear", "auto", "--json"],
            stdin_text=variant["markdown"],
        )
        if proc.returncode != exp["exit_code"]:
            errors.append(f"{label}: exit expected {exp['exit_code']}, got {proc.returncode} (stdout={proc.stdout.strip()})")
            continue
        report = json.loads(proc.stdout)
        if bool(report.get("ok")) != bool(exp["ok"]):
            errors.append(f"{label}: ok expected {exp['ok']}, got {report.get('ok')} (errors={report.get('errors')})")
    return errors


CASE_HANDLERS: dict[str, Callable[[dict[str, Any], Path], list[str]]] = {
    "score_rank": _handle_score_rank,
    "score_pair": _handle_score_pair,
    "score_invalid": _handle_score_invalid,
    "score_minimax": _handle_score_minimax,
    "voi_cases": _handle_voi_cases,
    "ledger_prevented": _handle_ledger_prevented,
    "ledger_check": _handle_ledger_check,
}


def run_deterministic(scenarios_path: Path, repo_root: Path, as_json: bool) -> int:
    data = json.loads(scenarios_path.read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []
    for case in data["deterministic_cases"]:
        handler = CASE_HANDLERS.get(case["kind"])
        if handler is None:
            errs = [f"Unknown case kind: {case['kind']!r}"]
        else:
            try:
                errs = handler(case, repo_root)
            except (FileNotFoundError, json.JSONDecodeError, KeyError, ValueError, subprocess.TimeoutExpired) as exc:
                errs = [f"{type(exc).__name__}: {exc}"]
        results.append({
            "id": case["id"],
            "kind": case["kind"],
            "passed": len(errs) == 0,
            "errors": errs,
        })

    passed = sum(1 for r in results if r["passed"])
    total = len(results)
    summary = {
        "suite": "Algorithmic Regression Suite",
        "scope_note": "Verifies scorer, ledger, and verifier invariants only; NOT live LLM reasoning lift.",
        "passed": passed,
        "failed": total - passed,
        "total": total,
        "results": results,
    }
    if as_json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"Algorithmic Regression Suite: {passed}/{total} passed (invariants only; NOT live LLM lift)")
        for row in results:
            tag = "PASS" if row["passed"] else "FAIL"
            print(f"  [{tag}] {row['id']} ({row['kind']})")
            for err in row["errors"]:
                print(f"    - {err}")
    return 0 if passed == total else 1
