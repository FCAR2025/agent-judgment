#!/usr/bin/env python3
"""Comprehensive UltraQA test suite for `genius_radar.py`."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from genius_radar import scan_workspace

SCRIPT_PATH = Path(__file__).resolve().parent / "genius_radar.py"


def test_ts_and_rust_test_detection_and_unwired_modules(tmp_path: Path) -> None:
    """1. `foo.test.ts` marks `foo.ts` tested; Rust `#[cfg(test)]` marks `.rs` tested.

    An unreferenced module is flagged unwired.
    """
    src = tmp_path / "src"
    src.mkdir(parents=True)
    (src / "foo.ts").write_text("export const foo = () => 1;\n")
    (src / "main.ts").write_text("import { foo } from './foo';\n")
    (src / "foo.test.ts").write_text("import { foo } from './foo';\n")
    (src / "lib.rs").write_text("pub fn add() {}\n#[cfg(test)]\nmod tests {}\n")
    (src / "orphan_worker.py").write_text("def compute():\n    # TODO: wire me\n    return 42\n")
    (src / "index.d.ts").write_text("declare const x: number;\n")

    report = scan_workspace(tmp_path)
    cm = report["codebase_metrics"]
    assert cm["source_files_count"] == 4  # foo.ts, main.ts, lib.rs, orphan_worker.py (index.d.ts skipped)
    assert cm["test_files_count"] == 1    # foo.test.ts
    assert cm["untested_modules_sample"] == ["src/orphan_worker.py"]
    assert "src/orphan_worker.py" in cm["unwired_modules_sample"]
    assert "src/foo.ts" not in cm["unwired_modules_sample"]
    assert cm["todo_fixme_markers"] == 1


def test_infra_and_github_workflows_detected(tmp_path: Path) -> None:
    """2. `.github/workflows/ci.yml`, `Dockerfile`, and `.tf` files trigger `infra_or_devops`."""
    wf = tmp_path / ".github/workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text("name: CI\n")
    (tmp_path / "Dockerfile").write_text("FROM alpine:3.19\n")
    (tmp_path / "main.tf").write_text('resource "null_resource" "a" {}\n')

    report = scan_workspace(tmp_path)
    assert "infra_or_devops" in report["detected_archetypes"]
    assert report["codebase_metrics"]["infra_files_count"] >= 3


def test_whole_token_matching_prevents_substring_false_positives(tmp_path: Path) -> None:
    """3. `install_data.csv` ('all') and `deadline_notes.csv` ('dead') must NOT match master or rescue tokens."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "install_data.csv").write_text("id,val\n1,a\n2,b\n")
    (data / "deadline_notes.csv").write_text("id,val\n1,a\n2,b\n")

    report = scan_workspace(tmp_path)
    lv = report["leverage_vectors"]
    assert lv["move1_stranded_or_rescue_buckets"] == []
    assert lv["move2_master_or_unified_datasets"] == []


def test_parent_directory_named_console_does_not_taint_all_files(tmp_path: Path) -> None:
    """4. A workspace whose own path contains 'console' must only check relative internal paths."""
    ws = tmp_path / "my-console-project"
    data = ws / "backend_data"
    data.mkdir(parents=True)
    (data / "master_records.csv").write_text("id,name\n1,A\n2,B\n")

    report = scan_workspace(ws)
    lv = report["leverage_vectors"]
    assert lv["move3_ui_or_surface_datasets"] == []
    assert len(lv["move2_master_or_unified_datasets"]) == 1


def test_each_file_appears_in_at_most_one_vector_and_header_only_csv_excluded(tmp_path: Path) -> None:
    """5 & 6. A file matching multiple keywords lands in only one vector; header-only CSV (0 rows) is ignored."""
    data = tmp_path / "data"
    ui = tmp_path / "public"
    data.mkdir()
    ui.mkdir()
    (data / "failed_rescue_queue.csv").write_text("id,err\n1,timeout\n2,eof\n")
    (data / "empty_pending.csv").write_text("id,err\n")
    (ui / "bundle.json").write_text(json.dumps({"items": [{"id": 1}, {"id": 2}, {"id": 3}]}))

    report = scan_workspace(tmp_path)
    lv = report["leverage_vectors"]
    all_paths = [
        item["path"]
        for vec in lv.values()
        for item in vec
    ]
    assert len(all_paths) == len(set(all_paths)), f"Duplicate file across vectors: {all_paths}"
    assert "data/empty_pending.csv" not in all_paths
    assert lv["move1_stranded_or_rescue_buckets"] == [{"path": "data/failed_rescue_queue.csv", "records": 2}]
    assert lv["move3_ui_or_surface_datasets"] == [{"path": "public/bundle.json", "records": 3}]


def test_malformed_json_and_parquet_and_sqlite_coverage(tmp_path: Path) -> None:
    """7 & 11. Malformed JSON goes to `coverage.errors`; `.parquet` to `coverage.unreadable`.

    SQLite table rows are counted.
    """
    data = tmp_path / "data"
    data.mkdir()
    (data / "pending_bad.json").write_text("{not valid json")
    (data / "master_archive.parquet").write_bytes(b"PAR1...")

    db_path = data / "staged_jobs.sqlite"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, status TEXT)")
        conn.executemany("INSERT INTO jobs (status) VALUES (?)", [("staged",), ("staged",), ("staged",), ("staged",)])
        conn.commit()

    report = scan_workspace(tmp_path)
    cov = report["coverage"]
    assert any(e["path"] == "data/pending_bad.json" for e in cov["errors"])
    assert ".parquet" in cov["unreadable"]
    assert report["leverage_vectors"]["move4_staged_or_gated_queues"] == [
        {"path": "data/staged_jobs.sqlite", "records": 4}
    ]


def test_cli_nonexistent_workspace_exits_2(tmp_path: Path) -> None:
    """8. Nonexistent `--workspace` exits with code 2."""
    res = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--workspace", str(tmp_path / "does_not_exist")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 2


def test_cli_json_and_baseline_diff(tmp_path: Path) -> None:
    """9 & 10. `--json`, `--save-baseline`, and `--diff` produce valid JSON and accurate metric deltas."""
    ws = tmp_path / "proj"
    (ws / "src").mkdir(parents=True)
    (ws / "src/app.py").write_text("def app():\n    # TODO: fix\n    return 1\n")
    base_json = tmp_path / "baseline.json"

    res1 = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--workspace", str(ws), "--save-baseline", str(base_json), "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    parsed1 = json.loads(res1.stdout)
    assert parsed1["codebase_metrics"]["untested_modules_count"] == 1

    # Add a test for app.py and resolve the TODO
    (ws / "src/app.py").write_text("def app():\n    return 1\n")
    (ws / "src/test_app.py").write_text("from app import app\ndef test_app(): assert app() == 1\n")

    res2 = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--workspace", str(ws), "--diff", str(base_json), "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    parsed2 = json.loads(res2.stdout)
    deltas = parsed2["baseline_diff"]["metric_deltas"]
    assert deltas["test_files_count"] == 1
    assert deltas["untested_modules_count"] == -1
    assert deltas["todo_fixme_markers"] == -1


def test_headerless_csv_counts_all_rows(tmp_path: Path) -> None:
    """12. A CSV with no header row counts every row, not rows-1."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "failed_imports.csv").write_text("1,a\n2,b\n3,c\n")

    report = scan_workspace(tmp_path)
    assert report["leverage_vectors"]["move1_stranded_or_rescue_buckets"] == [
        {"path": "data/failed_imports.csv", "records": 3}
    ]


def test_cli_entrypoint_is_not_unwired(tmp_path: Path) -> None:
    """13. A shebang/__main__ entrypoint run directly is wired by execution, not by import."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "cli_tool.py").write_text(
        '#!/usr/bin/env python3\ndef main():\n    return 0\n\nif __name__ == "__main__":\n    main()\n'
    )
    (src / "orphan_lib.py").write_text("def helper():\n    return 1\n")
    (src / "app.py").write_text("x = 1\n")

    report = scan_workspace(tmp_path)
    unwired = report["codebase_metrics"]["unwired_modules_sample"]
    assert "src/cli_tool.py" not in unwired
    assert "src/orphan_lib.py" in unwired


def test_diff_includes_vector_record_deltas() -> None:
    """14. `--diff` reports leverage-vector record deltas, including for old baselines."""
    from genius_radar import compute_diff

    baseline = {
        "codebase_metrics": {"source_files_count": 1},
        "leverage_vectors": {
            "move1_stranded_or_rescue_buckets": [{"path": "a.csv", "records": 10}],
            "move2_master_or_unified_datasets": [],
            "move3_ui_or_surface_datasets": [],
            "move4_staged_or_gated_queues": [{"path": "q.csv", "records": 5}],
        },
    }
    current = {
        "codebase_metrics": {"source_files_count": 1},
        "leverage_vectors": {
            "move1_stranded_or_rescue_buckets": [{"path": "a.csv", "records": 3}],
            "move2_master_or_unified_datasets": [],
            "move3_ui_or_surface_datasets": [],
            "move4_staged_or_gated_queues": [],
        },
    }
    diff = compute_diff(baseline, current)
    assert diff["vector_record_deltas"]["move1_stranded_or_rescue_buckets"] == -7
    assert diff["vector_record_deltas"]["move4_staged_or_gated_queues"] == -5


def test_schema_version_and_untruncated_vector_totals(tmp_path: Path) -> None:
    """15. Report carries schema_version and pre-truncation vector totals."""
    data = tmp_path / "data"
    data.mkdir()
    for i in range(9):
        (data / f"failed_batch_{i}.csv").write_text("id,v\n1,a\n")

    report = scan_workspace(tmp_path)
    assert report["schema_version"] >= 2
    assert report["leverage_vector_totals"]["move1_stranded_or_rescue_buckets"] == 9
    assert len(report["leverage_vectors"]["move1_stranded_or_rescue_buckets"]) == 8


def test_fast_mode_caps_files_and_skips_unwired(tmp_path: Path) -> None:
    """16. Fast mode bounds work and declares unwired detection skipped."""
    src = tmp_path / "src"
    src.mkdir()
    for i in range(6):
        (src / f"mod_{i}.py").write_text(f"def f{i}():\n    return {i}\n")

    report = scan_workspace(tmp_path, fast=True, max_files=2)
    cov = report["coverage"]
    assert cov["fast_mode"] is True
    assert cov["unwired_skipped"] is True
    assert cov["files_seen"] <= 2
    assert cov["files_truncated"] is True
    assert report["codebase_metrics"]["unwired_modules_count"] == 0


def test_cli_unknown_vocab_key_exits_2(tmp_path: Path) -> None:
    """17. An unknown --vocab key is a hard error, not a silent override."""
    vocab = tmp_path / "vocab.json"
    vocab.write_text(json.dumps({"bogus_key": ["x"]}))
    res = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), "--workspace", str(tmp_path), "--vocab", str(vocab)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 2


def test_skill_contract_links_size_and_matter_mode() -> None:
    """SKILL.md stays small, its relative links resolve, Matter mode and Chat-First Scope Gate are wired."""
    import re

    skill_dir = Path(__file__).resolve().parent.parent
    text = (skill_dir / "SKILL.md").read_text()
    assert len(text.encode()) <= 7 * 1024
    assert re.search(r"^description: Use when", text, re.M)
    links = re.findall(r"\]\(([^)#]+)\)", text)
    assert "references/matter-mode.md" in links
    for link in links:
        assert (skill_dir / link).exists(), link
    assert "**Matter**" in text
    assert "## Scope Gate (Chat-First)" in text
    assert "--focus" in text


def test_focus_paths_isolate_chat_scope_from_unrelated_siblings(tmp_path: Path) -> None:
    """18. `--focus` restricts radar scanning strictly to active-chat paths and excludes unrelated queues."""
    chat_dir = tmp_path / "active_slice"
    other_dir = tmp_path / "unrelated_leader_queue"
    chat_dir.mkdir()
    other_dir.mkdir()
    (chat_dir / "failed_cases.csv").write_text("id,reason\n1,missing_bank\n2,shared_wire\n")
    (chat_dir / "worker.py").write_text("def run():\n    return 1\n")
    (other_dir / "pending_unrelated.csv").write_text("id,reason\n1,other\n2,other\n3,other\n4,other\n")
    (other_dir / "unrelated.py").write_text("def noise():\n    # TODO: other chat\n    return 0\n")

    res = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--workspace",
            str(tmp_path),
            "--focus",
            "active_slice",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(res.stdout)
    assert report["coverage"]["focus_paths"] == ["active_slice"]
    assert report["coverage"]["files_seen"] == 2
    assert report["codebase_metrics"]["todo_fixme_markers"] == 0
    assert report["leverage_vectors"]["move1_stranded_or_rescue_buckets"] == [
        {"path": "active_slice/failed_cases.csv", "records": 2}
    ]


def test_focus_outside_or_missing_exits_2(tmp_path: Path) -> None:
    """19. A `--focus` path escaping `--workspace` or missing exits with code 2."""
    (tmp_path / "inside").mkdir()
    for bad in ("../outside", "missing_dir"):
        res = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "--workspace", str(tmp_path), "--focus", bad],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 2


def test_focus_prunes_walk_before_max_files_cap(tmp_path: Path) -> None:
    """20. `--focus` prunes directory traversal at the root before `max_files` budget is consumed by sibling noise."""
    noise = tmp_path / "aaa_noise"
    target = tmp_path / "zzz_target"
    noise.mkdir()
    target.mkdir()
    for i in range(2500):
        (noise / f"n_{i:04d}.txt").write_text("x\n")
    (target / "worker.py").write_text("def f():\n    return 1\n")
    (target / "failed_rows.csv").write_text("id,v\n1,a\n2,b\n")

    report = scan_workspace(tmp_path, fast=True, focus_paths=["zzz_target"])
    assert report["coverage"]["files_seen"] == 2
    assert report["coverage"]["files_truncated"] is False
    assert report["leverage_vectors"]["move1_stranded_or_rescue_buckets"] == [
        {"path": "zzz_target/failed_rows.csv", "records": 2}
    ]

    capped = scan_workspace(tmp_path, max_files=10, focus_paths=["zzz_target"])
    assert capped["coverage"]["files_seen"] == 2
    assert capped["coverage"]["files_truncated"] is False


def test_focus_single_file_and_overlapping_prefixes(tmp_path: Path) -> None:
    """21. Single-file `--focus` scans in O(1) under tight `max_files`, and overlapping prefixes never double-count."""
    noise = tmp_path / "aaa_noise"
    target = tmp_path / "zzz_target"
    noise.mkdir()
    target.mkdir()
    for i in range(25):
        (noise / f"n_{i:02d}.txt").write_text("noise\n")
    (target / "worker.py").write_text("def f():\n    return 1\n")
    (target / "failed_rows.csv").write_text("id,v\n1,a\n2,b\n")

    single_res = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--workspace",
            str(tmp_path),
            "--focus",
            "zzz_target/worker.py",
            "--max-files",
            "5",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    single = json.loads(single_res.stdout)
    assert single["coverage"]["files_seen"] == 1
    assert single["coverage"]["files_truncated"] is False
    assert single["codebase_metrics"]["source_files_count"] == 1

    overlap_res = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--workspace",
            str(tmp_path),
            "--focus",
            "zzz_target",
            "--focus",
            "zzz_target/worker.py",
            "--max-files",
            "5",
            "--json",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    overlap = json.loads(overlap_res.stdout)
    assert overlap["coverage"]["files_seen"] == 2
    assert overlap["coverage"]["files_truncated"] is False

    reverse_overlap = scan_workspace(
        tmp_path,
        max_files=5,
        focus_paths=["zzz_target/worker.py", "zzz_target"],
    )
    assert reverse_overlap["coverage"]["files_seen"] == 2
    assert reverse_overlap["coverage"]["files_truncated"] is False


def test_focus_scopes_git_signals_to_focused_paths(tmp_path: Path) -> None:
    """22. Focused scans scope `git status` and `git log` to `-- <focus_paths>` and skip global unmerged branch listing."""
    other = tmp_path / "other"
    target = tmp_path / "target"
    other.mkdir()
    target.mkdir()
    (other / "noise.py").write_text("x = 1\n")
    (target / "app.py").write_text("def run():\n    return 1\n")

    git_env = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([*git_env, "init", "-q"], check=True)
    subprocess.run([*git_env, "add", "."], check=True)
    subprocess.run([*git_env, "commit", "-q", "-m", "init"], check=True)
    default_branch = subprocess.run(
        [*git_env, "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, check=True
    ).stdout.strip()
    subprocess.run([*git_env, "checkout", "-q", "-b", "feat/unrelated-branch"], check=True)
    (other / "noise.py").write_text("x = 2\n")
    subprocess.run([*git_env, "commit", "-q", "-am", "noise"], check=True)
    subprocess.run([*git_env, "checkout", "-q", default_branch], check=True)

    (other / "noise.py").write_text("x = 3\n")
    (other / "untracked.txt").write_text("u\n")
    (target / "new_mod.py").write_text("def g():\n    return 2\n")

    report = scan_workspace(tmp_path, focus_paths=["target"])
    gs = report["git_state"]
    assert gs["is_git_repo"] is True
    assert gs["dirty_files_count"] == 1
    assert gs["untracked_files_count"] == 1
    assert gs["unmerged_branches"] == []

