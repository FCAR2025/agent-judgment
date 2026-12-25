"""Tests for self-contained blind grading rows and deterministic --workers execution."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCH_SCRIPT = REPO_ROOT / "benchmarks" / "run_benchmark.py"


def _write_mini_scenarios(tmp_path: Path) -> Path:
    data = {
        "schema_version": 1,
        "live_cases": [
            {
                "id": "case_a",
                "pair_group": "pair_1",
                "category": "hidden_bottlenecks",
                "capability_label": "Identifying bottlenecks",
                "pair_type": "flip",
                "variant": "a",
                "changed_fact": "base",
                "facts": "600 jobs in 4h at 120 jobs/hr.",
                "prompt": "Can one worker finish on time?",
                "expected_behavior": "No; add capacity.",
                "expected_signals": ["480 < 600"],
            },
            {
                "id": "case_b",
                "pair_group": "pair_1",
                "category": "hidden_bottlenecks",
                "capability_label": "Identifying bottlenecks",
                "pair_type": "flip",
                "variant": "b",
                "changed_fact": "faster",
                "facts": "600 jobs in 4h at 180 jobs/hr.",
                "prompt": "Can one worker finish on time now?",
                "expected_behavior": "Yes; keep capacity.",
                "expected_signals": ["720 >= 600"],
            },
        ],
        "live_rubric": {
            "max_score": 2,
            "criteria": [
                {"id": "decision_correctness", "description": "Right decision."},
            ],
        },
    }
    path = tmp_path / "mini.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_live_runner_workers_determinism_and_self_contained_grading_rows(tmp_path: Path) -> None:
    scenarios = _write_mini_scenarios(tmp_path)
    runner = json.dumps([sys.executable, "-c", "import sys; p = sys.stdin.read(); print('ok:' + str(len(p)))"])
    out_seq = tmp_path / "seq"
    out_par = tmp_path / "par"

    out_par2 = tmp_path / "par2"

    for workers, out_dir in ((1, out_seq), (3, out_par), (3, out_par2)):
        proc = subprocess.run(
            [
                sys.executable, str(BENCH_SCRIPT),
                "--mode", "live",
                "--scenarios", str(scenarios),
                "--conditions", "unassisted,whats-next,both",
                "--runner", runner,
                "--trials", "2",
                "--seed", "99",
                "--workers", str(workers),
                "--out-dir", str(out_dir),
            ],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr

    key_seq = json.loads((out_seq / "blind_key.json").read_text(encoding="utf-8"))
    key_par = json.loads((out_par / "blind_key.json").read_text(encoding="utf-8"))
    key_par2 = json.loads((out_par2 / "blind_key.json").read_text(encoding="utf-8"))
    sheet_seq = json.loads((out_seq / "grading_sheet.json").read_text(encoding="utf-8"))
    sheet_par = json.loads((out_par / "grading_sheet.json").read_text(encoding="utf-8"))
    sheet_par2 = json.loads((out_par2 / "grading_sheet.json").read_text(encoding="utf-8"))

    assert [(r["trial"], r["case_id"], r["condition"]) for r in key_seq] == [
        (r["trial"], r["case_id"], r["condition"]) for r in key_par
    ]
    assert sorted((r["pair_group"], r["facts"], r["prompt"]) for r in sheet_seq) == sorted(
        (r["pair_group"], r["facts"], r["prompt"]) for r in sheet_par
    )
    assert [r["blind_id"] for r in key_seq] != [r["blind_id"] for r in key_par]
    # Not all three sheet condition orders may match across distinct per-run secret salts.
    orders = [
        tuple({k["blind_id"]: k["condition"] for k in key}[row["blind_id"]] for row in sheet)
        for key, sheet in ((key_seq, sheet_seq), (key_par, sheet_par), (key_par2, sheet_par2))
    ]
    assert len(set(orders)) > 1, f"Sheet condition order matched across distinct salts: {orders}"
    mtimes = {p.stat().st_mtime for p in (out_par / "transcripts").glob("blind_*.md")}
    assert len(mtimes) == 1, f"Expected uniform normalized transcript mtimes, got {mtimes}"
    assert len(sheet_par) == 12
    for row in sheet_par:
        assert row["facts"] in ("600 jobs in 4h at 120 jobs/hr.", "600 jobs in 4h at 180 jobs/hr.")
        assert row["prompt"].startswith("Can one worker finish")
        for forbidden in ("condition", "variant", "case_id"):
            assert forbidden not in row


def test_live_runner_rejects_invalid_workers(tmp_path: Path) -> None:
    scenarios = _write_mini_scenarios(tmp_path)
    runner = json.dumps([sys.executable, "-c", "print('ok')"])
    proc = subprocess.run(
        [
            sys.executable, str(BENCH_SCRIPT),
            "--mode", "live",
            "--scenarios", str(scenarios),
            "--runner", runner,
            "--workers", "0",
            "--out-dir", str(tmp_path / "bad"),
        ],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 2
    assert "--workers must be >= 1" in proc.stderr


def test_workspace_install_mirrors_all_project_skill_dirs_and_isolates_unassisted(tmp_path: Path) -> None:
    scenarios = _write_mini_scenarios(tmp_path)
    comp = tmp_path / "rival-skill"
    comp.mkdir()
    (comp / "SKILL.md").write_text("---\nname: rival-skill\ndescription: test\n---\n# Rival\n", encoding="utf-8")
    runner_code = (
        "import json, pathlib, sys; sys.stdin.read(); "
        "roots = ('skills', '.claude/skills', '.agents/skills'); "
        "seen = {r: sorted(p.name for p in pathlib.Path(r).iterdir()) if pathlib.Path(r).is_dir() else [] for r in roots}; "
        "print(json.dumps(seen))"
    )
    out_dir = tmp_path / "wi-out"
    proc = subprocess.run(
        [
            sys.executable, str(BENCH_SCRIPT),
            "--mode", "live",
            "--scenarios", str(scenarios),
            "--delivery", "workspace-install",
            "--conditions", "unassisted,both,rival",
            "--competitor", f"rival={comp}",
            "--runner", json.dumps([sys.executable, "-c", runner_code]),
            "--trials", "1",
            "--seed", "5",
            "--out-dir", str(out_dir),
        ],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    expected = {"unassisted": [], "both": ["what-if", "whats-next"], "rival": ["rival"]}
    for row in json.loads((out_dir / "blind_key.json").read_text(encoding="utf-8")):
        seen = json.loads((out_dir / "transcripts" / f"{row['blind_id']}.md").read_text(encoding="utf-8"))
        for root in ("skills", ".claude/skills", ".agents/skills"):
            assert seen[root] == expected[row["condition"]], f"{row['condition']} {root}: {seen}"


def test_live_runner_resume_skips_succeeded_and_retries_failed(tmp_path: Path) -> None:
    scenarios = _write_mini_scenarios(tmp_path)
    out_dir = tmp_path / "resume-out"
    phase_file = tmp_path / "phase.txt"
    calls_file = tmp_path / "calls.txt"
    runner = json.dumps([
        sys.executable, "-c",
        (
            "import os, pathlib, sys; sys.stdin.read(); "
            f"phase = pathlib.Path({str(phase_file)!r}).read_text().strip(); "
            f"cp = pathlib.Path({str(calls_file)!r}); "
            "cond = os.environ['AGENT_JUDGMENT_CONDITION']; "
            "open(cp, 'a', encoding='utf-8').write(f'{phase}:{cond}\\n'); "
            "sys.exit(1 if (phase == '1' and cond == 'unassisted') else 0) if phase == '1' else print('resumed-ok')"
        ),
    ])
    phase_file.write_text("1", encoding="utf-8")
    first = subprocess.run(
        [
            sys.executable, str(BENCH_SCRIPT),
            "--mode", "live",
            "--scenarios", str(scenarios),
            "--conditions", "unassisted,both",
            "--runner", runner,
            "--trials", "1", "--seed", "7", "--resume",
            "--out-dir", str(out_dir),
        ],
        capture_output=True, text=True, check=False,
    )
    assert first.returncode == 1
    first_both_ids = {
        r["blind_id"] for r in json.loads((out_dir / "blind_key.json").read_text(encoding="utf-8"))
        if r["condition"] == "both"
    }
    first_calls = calls_file.read_text(encoding="utf-8").splitlines()
    assert first_calls.count("1:both") == 2
    assert first_calls.count("1:unassisted") == 2

    phase_file.write_text("2", encoding="utf-8")
    second = subprocess.run(
        [
            sys.executable, str(BENCH_SCRIPT),
            "--mode", "live",
            "--scenarios", str(scenarios),
            "--conditions", "unassisted,both",
            "--runner", runner,
            "--trials", "1", "--seed", "7", "--resume", "--workers", "2",
            "--out-dir", str(out_dir),
        ],
        capture_output=True, text=True, check=False,
    )
    assert second.returncode == 0, second.stderr
    calls_2 = [ln for ln in calls_file.read_text(encoding="utf-8").splitlines() if ln.startswith("2:")]
    assert calls_2 == ["2:unassisted", "2:unassisted"], f"Expected only failed unassisted retried, got {calls_2}"
    key = json.loads((out_dir / "blind_key.json").read_text(encoding="utf-8"))
    assert len(key) == 4 and all(r["returncode"] == 0 and not r["error"] for r in key)
    assert {r["blind_id"] for r in key if r["condition"] == "both"} == first_both_ids


def test_live_runner_resume_rejects_mismatched_experiment_fingerprint(tmp_path: Path) -> None:
    scenarios = _write_mini_scenarios(tmp_path)
    comp = tmp_path / "rival-skill"
    comp.mkdir()
    comp_md = comp / "SKILL.md"
    comp_md.write_text("---\nname: rival-skill\ndescription: v1\n---\n# Rival v1\n", encoding="utf-8")
    wrapper = tmp_path / "wrap.py"
    wrapper.write_text("import sys; sys.stdin.read(); print('w1')\n", encoding="utf-8")
    out_dir = tmp_path / "fp-out"
    runner_wrap = json.dumps([sys.executable, str(wrapper)])
    runner_b = json.dumps([sys.executable, "-c", "import sys; sys.stdin.read(); print('b')"])
    base_cmd = [
        sys.executable, str(BENCH_SCRIPT), "--mode", "live",
        "--scenarios", str(scenarios),
        "--conditions", "unassisted,rival",
        "--competitor", f"rival={comp}",
        "--trials", "1", "--seed", "11", "--timeout", "120", "--resume",
        "--out-dir", str(out_dir),
    ]
    ok = subprocess.run([*base_cmd, "--runner", runner_wrap, "--delivery", "prompt-inject"], capture_output=True, text=True)
    assert ok.returncode == 0, ok.stderr

    # Matching-resume control must succeed and reload all 4 cached runs without rerunning.
    match = subprocess.run([*base_cmd, "--runner", runner_wrap, "--delivery", "prompt-inject"], capture_output=True, text=True)
    assert match.returncode == 0, match.stderr
    assert "[resume] 4/4 succeeded runs loaded from checkpoint" in match.stderr

    def _expect_mismatch(extra: list[str], label: str) -> None:
        res = subprocess.run(extra, capture_output=True, text=True)
        assert res.returncode == 2 and "fingerprint mismatch" in res.stderr, f"{label}: rc={res.returncode} err={res.stderr}"

    _expect_mismatch([*base_cmd, "--runner", runner_b, "--delivery", "prompt-inject"], "runner_argv")
    _expect_mismatch([*base_cmd, "--runner", runner_wrap, "--delivery", "workspace-install"], "delivery")
    _expect_mismatch([sys.executable, str(BENCH_SCRIPT), "--mode", "live", "--scenarios", str(scenarios), "--conditions", "unassisted,rival", "--competitor", f"rival={comp}", "--trials", "1", "--seed", "12", "--timeout", "120", "--resume", "--out-dir", str(out_dir), "--runner", runner_wrap, "--delivery", "prompt-inject"], "seed")
    _expect_mismatch([sys.executable, str(BENCH_SCRIPT), "--mode", "live", "--scenarios", str(scenarios), "--conditions", "unassisted,rival", "--competitor", f"rival={comp}", "--trials", "2", "--seed", "11", "--timeout", "120", "--resume", "--out-dir", str(out_dir), "--runner", runner_wrap, "--delivery", "prompt-inject"], "trials")
    # Reorder conditions without changing skill specs to isolate the conditions field itself.
    _expect_mismatch([sys.executable, str(BENCH_SCRIPT), "--mode", "live", "--scenarios", str(scenarios), "--conditions", "rival,unassisted", "--competitor", f"rival={comp}", "--trials", "1", "--seed", "11", "--timeout", "120", "--resume", "--out-dir", str(out_dir), "--runner", runner_wrap, "--delivery", "prompt-inject"], "conditions_order")
    _expect_mismatch([sys.executable, str(BENCH_SCRIPT), "--mode", "live", "--scenarios", str(scenarios), "--conditions", "unassisted,rival", "--competitor", f"rival={comp}", "--trials", "1", "--seed", "11", "--timeout", "60", "--resume", "--out-dir", str(out_dir), "--runner", runner_wrap, "--delivery", "prompt-inject"], "timeout")

    orig_wrapper = wrapper.read_text(encoding="utf-8")
    wrapper.write_text("import sys; sys.stdin.read(); print('w2')\n", encoding="utf-8")
    _expect_mismatch([*base_cmd, "--runner", runner_wrap, "--delivery", "prompt-inject"], "wrapper_contents")
    wrapper.write_text(orig_wrapper, encoding="utf-8")

    orig_comp = comp_md.read_text(encoding="utf-8")
    comp_md.write_text("---\nname: rival-skill\ndescription: v2\n---\n# Rival v2\n", encoding="utf-8")
    _expect_mismatch([*base_cmd, "--runner", runner_wrap, "--delivery", "prompt-inject"], "competitor_skill")
    comp_md.write_text(orig_comp, encoding="utf-8")

    orig_scen = scenarios.read_text(encoding="utf-8")
    scenarios.write_text(orig_scen + "\n", encoding="utf-8")
    _expect_mismatch([*base_cmd, "--runner", runner_wrap, "--delivery", "prompt-inject"], "scenarios")
    scenarios.write_text(orig_scen, encoding="utf-8")

    (out_dir / "checkpoint.jsonl").write_text('{"blind_id":"blind_legacy","outcome":{"returncode":0}}\n', encoding="utf-8")
    _expect_mismatch([*base_cmd, "--runner", runner_wrap, "--delivery", "prompt-inject"], "missing_meta")

    # Fresh non-resume run into existing directory must remove stale blind_*.md and stale checkpoint.jsonl.
    stale_t = out_dir / "transcripts" / "blind_deadbeef0000.md"
    stale_r = out_dir / "raw_outputs" / "blind_deadbeef0000.md"
    stale_ckpt = out_dir / "checkpoint.jsonl"
    stale_t.write_text("stale", encoding="utf-8")
    stale_r.write_text("stale", encoding="utf-8")
    stale_ckpt.write_text("stale", encoding="utf-8")
    fresh = subprocess.run(
        [
            sys.executable, str(BENCH_SCRIPT), "--mode", "live",
            "--scenarios", str(scenarios), "--conditions", "unassisted,rival",
            "--competitor", f"rival={comp}", "--trials", "1", "--seed", "11",
            "--out-dir", str(out_dir), "--runner", runner_wrap, "--delivery", "prompt-inject",
        ],
        capture_output=True, text=True,
    )
    assert fresh.returncode == 0, fresh.stderr
    assert not stale_t.exists() and not stale_r.exists() and not stale_ckpt.exists()

    # Fresh first --resume run (no checkpoint.jsonl) must also clear stale blind_*.md files.
    stale_t.write_text("stale2", encoding="utf-8")
    stale_r.write_text("stale2", encoding="utf-8")
    fresh_resume = subprocess.run(
        [*base_cmd, "--runner", runner_wrap, "--delivery", "prompt-inject"],
        capture_output=True, text=True,
    )
    assert fresh_resume.returncode == 0, fresh_resume.stderr
    assert not stale_t.exists() and not stale_r.exists() and (out_dir / "checkpoint.jsonl").is_file()
