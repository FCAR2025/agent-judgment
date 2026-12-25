"""Schema and offline end-to-end tests for benchmarks/scenarios_hard.json."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HARD_SCENARIOS = REPO_ROOT / "benchmarks" / "scenarios_hard.json"
V1_SCENARIOS = REPO_ROOT / "benchmarks" / "scenarios.json"
BENCH_SCRIPT = REPO_ROOT / "benchmarks" / "run_benchmark.py"


def test_hard_scenarios_schema_coverage_and_hygiene() -> None:
    hard = json.loads(HARD_SCENARIOS.read_text(encoding="utf-8"))
    v1 = json.loads(V1_SCENARIOS.read_text(encoding="utf-8"))
    expected_categories = {case["category"] for case in v1["live_cases"]}

    assert hard["schema_version"] == 2
    assert hard["suite"] == "hard-v0.2"
    assert hard["deterministic_cases"] == []
    cases = hard["live_cases"]
    assert len(cases) == 20

    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids))
    groups: dict[str, list[dict[str, object]]] = defaultdict(list)
    seen_categories: set[str] = set()
    for case in cases:
        groups[str(case["pair_group"])].append(case)
        seen_categories.add(str(case["category"]))
        assert case["pair_type"] in ("flip", "no_flip")
        assert str(case["facts"]).strip()
        assert str(case["prompt"]).strip()
        assert str(case["expected_behavior"]).strip()
        assert isinstance(case["expected_signals"], list) and len(case["expected_signals"]) >= 2

    assert seen_categories == expected_categories
    assert len(groups) == 10
    for pg, members in groups.items():
        assert sorted(str(m["variant"]) for m in members) == ["a", "b"], pg
        assert len({m["pair_type"] for m in members}) == 1, pg

    raw = HARD_SCENARIOS.read_text(encoding="utf-8")
    assert not re.search(r"(/home/|/opt/|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", raw, re.I)


def test_hard_scenarios_offline_live_and_score_dry_run(tmp_path: Path) -> None:
    out_dir = tmp_path / "hard-dry-run"
    runner = json.dumps([sys.executable, "-c", "import sys; p = sys.stdin.read(); print('ok:' + str(len(p)))"])
    live = subprocess.run(
        [
            sys.executable, str(BENCH_SCRIPT),
            "--mode", "live",
            "--scenarios", str(HARD_SCENARIOS),
            "--conditions", "unassisted,both",
            "--runner", runner,
            "--trials", "1",
            "--seed", "42",
            "--workers", "2",
            "--out-dir", str(out_dir),
        ],
        capture_output=True, text=True, check=False,
    )
    assert live.returncode == 0, live.stderr

    sheet_path = out_dir / "grading_sheet.json"
    sheet = json.loads(sheet_path.read_text(encoding="utf-8"))
    assert len(sheet) == 40
    for row in sheet:
        row["scores"] = {k: 1 for k in row["scores"]}
    sheet_path.write_text(json.dumps(sheet, indent=2), encoding="utf-8")

    score = subprocess.run(
        [sys.executable, str(BENCH_SCRIPT), "--mode", "score", "--results-dir", str(out_dir)],
        capture_output=True, text=True, check=False,
    )
    assert score.returncode == 0, score.stderr
    assert (out_dir / "scorecard.md").is_file()
    assert (out_dir / "scorecard.json").is_file()
