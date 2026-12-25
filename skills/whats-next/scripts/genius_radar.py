#!/usr/bin/env python3
"""
genius_radar.py — Universal Workspace Opportunity Scanner for the `genius-next-steps` Skill.

Works across any software codebase, web/UI app, DevOps/infra repo, data pipeline,
AI agent system, or operational workspace. Quantifies leverage vectors, git churn,
unwired modules, test coverage gaps, and baseline diffs without domain hardcoding.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

SKIP_DIRS: Set[str] = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    ".next",
    "target",
    "vendor",
    ".terraform",
    "coverage",
    "out",
    "site-packages",
    ".tox",
    ".omc",
    ".omx",
}

KEEP_DOT: Set[str] = {".github", ".gitlab", ".circleci", ".buildkite"}

SOURCE_EXTS: Set[str] = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".rs",
    ".go",
    ".java",
    ".kt",
    ".rb",
    ".cs",
    ".php",
    ".swift",
    ".c",
    ".cc",
    ".cpp",
    ".h",
    ".sh",
    ".tf",
    ".sql",
}

GENERIC_STEMS: Set[str] = {"index", "main", "mod", "utils", "types", "__init__", "lib", "config", "setup"}

DEFAULT_VOCAB: Dict[str, Set[str]] = {
    "rescue_tokens": {
        "excluded", "blocked", "failed", "zero", "rescue", "pending",
        "unmatched", "dead", "dlq", "retry", "error", "quarantine",
    },
    "staged_tokens": {"staged", "queue", "outbox", "canary", "migration", "batch", "draft"},
    "master_tokens": {"unified", "master", "combined", "all", "canonical", "complete"},
    "ui_dir_tokens": {"console", "public", "site", "web", "frontend", "ui", "client", "app"},
    "json_collection_keys": {"rows", "items", "records", "data", "results", "entries"},
}

MAX_BYTES_DEFAULT = 5_000_000
LINE_THRESHOLD = 600
SCHEMA_VERSION = 2
FAST_MAX_FILES_DEFAULT = 2000


def _tokens(text: str) -> Set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", text.lower()) if t}


def _test_target(filename: str) -> str:
    lowered = re.sub(r"\.(test|spec)(?=\.)", "", filename.lower())
    stem = Path(lowered).stem
    return re.sub(r"^(test_|spec_)|(_test|_spec)$", "", stem)


def _is_test_file(rel_path: Path) -> bool:
    name_l = rel_path.name.lower()
    rel_parts = {pt.lower() for pt in rel_path.parts[:-1]}
    return bool(
        re.search(r"(^test_|_test\.|\.test\.|\.spec\.|^spec_)", name_l)
        or "tests" in rel_parts
        or "test" in rel_parts
        or "__tests__" in rel_parts
    )


def _is_entrypoint(text: str) -> bool:
    """A file run directly (shebang / __main__ guard) is wired by execution."""
    first_line = text.splitlines()[0] if text else ""
    return first_line.startswith("#!") or "__main__" in text


def _csv_has_header(sample: str, first_row: List[str], second_row: Optional[List[str]]) -> bool:
    try:
        if sample and csv.Sniffer().has_header(sample):
            return True
    except csv.Error:
        pass
    if not first_row or not all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_ ]*", c.strip()) for c in first_row):
        return False
    if second_row is None:
        return True
    return any(re.fullmatch(r"-?\d+(\.\d+)?", c.strip()) for c in second_row)


def _is_generated_or_migration(rel_path: Path) -> bool:
    name_l = rel_path.name.lower()
    rel_parts = {pt.lower() for pt in rel_path.parts[:-1]}
    if name_l.endswith(".d.ts") or name_l.endswith("_pb2.py") or ".generated." in name_l or ".min." in name_l:
        return True
    return bool({"migrations", "migration", "generated", "proto"} & rel_parts)


def _is_infra_file(rel_path: Path) -> bool:
    name_l = rel_path.name.lower()
    rel_parts = {pt.lower() for pt in rel_path.parts}
    if rel_path.suffix.lower() in {".tf", ".tfvars", ".hcl"}:
        return True
    if name_l in {"dockerfile", "makefile", "vagrantfile", "jenkinsfile"} or name_l.startswith("docker-compose"):
        return True
    if name_l.endswith((".service", ".timer")):
        return True
    infra_dirs = {
        ".github", ".gitlab", ".circleci", "helm", "charts", "k8s",
        "kubernetes", "ansible", "terraform", "infra",
    }
    return bool(infra_dirs & rel_parts)


def _count_sqlite_rows(path: Path, errors: List[Dict[str, str]], rel: str) -> int:
    try:
        uri = f"file:{path.resolve()}?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=2.0) as conn:
            cur = conn.cursor()
            tables = [
                r[0]
                for r in cur.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            ]
            total = 0
            for tbl in tables:
                safe_tbl = tbl.replace('"', '""')
                row = cur.execute(f'SELECT COUNT(*) FROM "{safe_tbl}"').fetchone()
                total += int(row[0]) if row else 0
            return total
    except Exception as exc:
        errors.append({"path": rel, "error": f"SQLiteError:{type(exc).__name__}"})
        return 0


def _count_records(
    path: Path,
    rel: str,
    collection_keys: Set[str],
    errors: List[Dict[str, str]],
    unreadable: Set[str],
) -> Optional[int]:
    ext = path.suffix.lower()
    if ext == ".parquet":
        unreadable.add(".parquet")
        return None
    if ext in {".sqlite", ".db", ".sqlite3"}:
        return _count_sqlite_rows(path, errors, rel)
    try:
        if ext == ".csv":
            with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
                sample = f.read(8192)
                f.seek(0)
                rows = list(csv.reader(f))
                if not rows:
                    return 0
                has_header = _csv_has_header(sample, rows[0], rows[1] if len(rows) > 1 else None)
                return max(0, len(rows) - 1) if has_header else len(rows)
        if ext == ".jsonl":
            with path.open("r", encoding="utf-8", errors="replace") as f:
                return sum(1 for line in f if line.strip())
        if ext == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return len(data)
            if isinstance(data, dict):
                for k in collection_keys:
                    if k in data and isinstance(data[k], (list, dict)):
                        return len(data[k])
                return None
    except Exception as exc:
        errors.append({"path": rel, "error": type(exc).__name__})
        return None
    return None


def _is_allowed_dir(name: str) -> bool:
    return name not in SKIP_DIRS and (not name.startswith(".") or name in KEEP_DOT)


def _collapse_focus_prefixes(focus_paths: List[str]) -> List[str]:
    unique = list(dict.fromkeys(p for p in focus_paths if p))
    if not unique or "." in unique:
        return ["."] if "." in unique else []
    return [
        p
        for p in unique
        if not any(p != other and p.startswith(other + "/") for other in unique)
    ]


def _git_signals(
    workspace: Path, focus_paths: Optional[List[str]] = None
) -> Tuple[Dict[str, Any], Dict[str, int]]:
    git_info: Dict[str, Any] = {
        "is_git_repo": False,
        "dirty_files_count": 0,
        "untracked_files_count": 0,
        "unmerged_branches": [],
    }
    churn_30d: Dict[str, int] = {}
    if not (workspace / ".git").exists():
        return git_info, churn_30d
    collapsed_focus = _collapse_focus_prefixes(focus_paths or [])
    scoped = bool(collapsed_focus) and "." not in collapsed_focus
    pathspec = ["--", *collapsed_focus] if scoped else []
    try:
        st = subprocess.run(
            ["git", "-C", str(workspace), "status", "--porcelain", *pathspec],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if st.returncode == 0:
            git_info["is_git_repo"] = True
            lines = [ln for ln in st.stdout.splitlines() if ln.strip()]
            git_info["dirty_files_count"] = len(lines)
            git_info["untracked_files_count"] = sum(1 for ln in lines if ln.startswith("??"))

        if not scoped:
            br = subprocess.run(
                ["git", "-C", str(workspace), "branch", "--no-merged"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if br.returncode == 0:
                git_info["unmerged_branches"] = [
                    b.strip("* ") for b in br.stdout.splitlines() if b.strip()
                ]

        lg = subprocess.run(
            [
                "git",
                "-C",
                str(workspace),
                "log",
                "--since=30.days",
                "--name-only",
                "--pretty=format:",
                *pathspec,
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if lg.returncode == 0:
            for ln in lg.stdout.splitlines():
                rel = ln.strip()
                if rel:
                    churn_30d[rel] = churn_30d.get(rel, 0) + 1
    except Exception:
        pass
    return git_info, churn_30d


def _walk_bounded(
    root: Path,
    max_depth: int,
    max_bytes: int,
    max_files: Optional[int] = None,
    focus_paths: Optional[List[str]] = None,
) -> Tuple[List[Path], List[str], bool, bool]:
    results: List[Path] = []
    skipped_big: List[str] = []
    depth_truncated = False
    files_truncated = False
    root_parts = len(root.parts)

    def _visit_file(full: Path, current: Path) -> None:
        nonlocal files_truncated
        if full.name.startswith(".") and current == root:
            return
        if full.is_symlink() and not full.exists():
            return
        try:
            sz = full.stat().st_size
        except OSError:
            return
        rel = str(full.relative_to(root))
        if sz > max_bytes:
            skipped_big.append(rel)
            return
        if max_files is not None and len(results) >= max_files:
            files_truncated = True
            return
        results.append(full)

    def _walk_tree(start_dir: Path) -> None:
        nonlocal depth_truncated
        for dirpath, dirnames, filenames in os.walk(start_dir):
            current = Path(dirpath)
            depth = len(current.parts) - root_parts
            dirnames[:] = [d for d in dirnames if _is_allowed_dir(d)]
            if depth >= max_depth:
                if dirnames:
                    depth_truncated = True
                dirnames[:] = []
            for fn in filenames:
                _visit_file(current / fn, current)
                if files_truncated:
                    dirnames[:] = []
                    return

    collapsed_focus = _collapse_focus_prefixes(focus_paths or [])
    if not collapsed_focus or "." in collapsed_focus:
        _walk_tree(root)
        return results, skipped_big, depth_truncated, files_truncated

    for rel_focus in collapsed_focus:
        if files_truncated:
            break
        rel_parts = Path(rel_focus).parts
        target = root / rel_focus
        if target.is_symlink() and not target.exists():
            continue
        if target.is_dir():
            if not all(_is_allowed_dir(d) for d in rel_parts):
                continue
            target_depth = len(target.parts) - root_parts
            if target_depth > max_depth:
                depth_truncated = True
                continue
            _walk_tree(target)
        elif target.is_file():
            if not all(_is_allowed_dir(d) for d in rel_parts[:-1]):
                continue
            parent = target.parent
            parent_depth = len(parent.parts) - root_parts
            if parent_depth > max_depth:
                depth_truncated = True
                continue
            _visit_file(target, parent)

    return results, skipped_big, depth_truncated, files_truncated


def _normalize_focus_paths(workspace: Path, focus_paths: Optional[List[str]]) -> List[str]:
    if not focus_paths:
        return []
    ws_real = workspace.resolve()
    normalized: List[str] = []
    seen: Set[str] = set()
    for raw in focus_paths:
        candidate = (ws_real / raw).resolve() if not os.path.isabs(raw) else Path(raw).resolve()
        try:
            rel = str(candidate.relative_to(ws_real))
        except ValueError as exc:
            raise ValueError(f"Focus path escapes workspace: {raw}") from exc
        if not candidate.exists():
            raise ValueError(f"Focus path not found in workspace: {raw}")
        norm = "." if rel == "." else rel.strip("/")
        if norm not in seen:
            seen.add(norm)
            normalized.append(norm)
    return normalized


def _matches_focus(rel: str, focus_prefixes: List[str]) -> bool:
    if not focus_prefixes or "." in focus_prefixes:
        return True
    return any(rel == fp or rel.startswith(fp + "/") for fp in focus_prefixes)


def scan_workspace(
    workspace: Path,
    max_depth: int = 8,
    max_bytes: int = MAX_BYTES_DEFAULT,
    vocab: Optional[Dict[str, Set[str]]] = None,
    fast: bool = False,
    max_files: Optional[int] = None,
    focus_paths: Optional[List[str]] = None,
) -> Dict[str, Any]:
    if not workspace.exists() or not workspace.is_dir():
        raise FileNotFoundError(f"Workspace directory not found: {workspace}")

    normalized_focus = _normalize_focus_paths(workspace, focus_paths)

    active_vocab = {k: set(v) for k, v in DEFAULT_VOCAB.items()}
    if vocab:
        unknown = sorted(set(vocab) - set(DEFAULT_VOCAB))
        if unknown:
            raise ValueError(f"Unknown vocab keys: {', '.join(unknown)}")
        for k, v in vocab.items():
            active_vocab[k] = set(v)

    effective_max_files = max_files if max_files is not None else (FAST_MAX_FILES_DEFAULT if fast else None)
    files, skipped_big, depth_truncated, files_truncated = _walk_bounded(
        workspace,
        max_depth=max_depth,
        max_bytes=max_bytes,
        max_files=effective_max_files,
        focus_paths=normalized_focus,
    )
    git_info, churn_30d = _git_signals(workspace, focus_paths=normalized_focus)

    archetypes: List[str] = []
    source_files: List[Path] = []
    test_files: List[Path] = []
    ui_files: List[Path] = []
    data_files: List[Path] = []
    infra_files: List[Path] = []
    skill_files: List[Path] = []

    for p in files:
        rel_path = p.relative_to(workspace)
        ext = p.suffix.lower()
        name_l = p.name.lower()
        rel_dir_tokens = _tokens("/".join(rel_path.parts[:-1]))

        if name_l in {"skill.md", "agents.md", "claude.md", "gemini.md"}:
            skill_files.append(p)
        if _is_infra_file(rel_path):
            infra_files.append(p)
        if ext in SOURCE_EXTS:
            if _is_test_file(rel_path):
                test_files.append(p)
            elif not _is_generated_or_migration(rel_path):
                source_files.append(p)
        if ext in {".html", ".tsx", ".jsx", ".vue", ".svelte"} or bool(rel_dir_tokens & active_vocab["ui_dir_tokens"]):
            if ext in {".html", ".tsx", ".jsx", ".vue", ".svelte", ".css"}:
                ui_files.append(p)
        if ext in {".csv", ".json", ".jsonl", ".parquet", ".sqlite", ".db", ".sqlite3"}:
            data_files.append(p)

    if source_files:
        archetypes.append("software_codebase")
    if ui_files:
        archetypes.append("web_or_ui_app")
    if infra_files:
        archetypes.append("infra_or_devops")
    if data_files:
        archetypes.append("data_or_pipeline_workspace")
    if skill_files:
        archetypes.append("agent_or_skill_system")
    if not archetypes:
        archetypes.append("general_workspace")

    # Test coverage, inline Rust #[cfg(test)], TODO/FIXMEs, and unwired module detection
    tested_stems: Set[str] = {_test_target(p.name) for p in test_files}
    untested_candidates: List[Dict[str, Any]] = []
    large_files: List[Dict[str, Any]] = []
    todo_count = 0
    source_contents: Dict[str, str] = {}

    for src in source_files:
        rel = str(src.relative_to(workspace))
        stem_l = src.stem.lower()
        try:
            text = src.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        source_contents[rel] = text
        lines = text.splitlines()
        line_cnt = len(lines)
        churn = churn_30d.get(rel, 0)

        if line_cnt >= LINE_THRESHOLD:
            large_files.append({"file": rel, "lines": line_cnt, "churn_30d": churn})
        todo_count += sum(1 for ln in lines if re.search(r"\b(TODO|FIXME)\b", ln))

        has_inline_rust_test = src.suffix.lower() == ".rs" and "#[cfg(test)]" in text
        if has_inline_rust_test:
            tested_stems.add(stem_l)
        elif stem_l not in tested_stems and stem_l not in GENERIC_STEMS:
            untested_candidates.append({"file": rel, "lines": line_cnt, "churn_30d": churn})

    untested_candidates.sort(key=lambda x: (x["churn_30d"], x["lines"]), reverse=True)
    large_files.sort(key=lambda x: (x["churn_30d"], x["lines"]), reverse=True)

    # Unwired module detection in O(N) via per-file identifier token frequency
    unwired_modules: List[str] = []
    if not fast and len(source_files) > 1:
        token_doc_freq: Dict[str, int] = {}
        file_tokens: Dict[str, Set[str]] = {}
        for rel, txt in source_contents.items():
            toks = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", txt))
            file_tokens[rel] = toks
            for t in toks:
                token_doc_freq[t] = token_doc_freq.get(t, 0) + 1

        for src in source_files:
            rel = str(src.relative_to(workspace))
            stem = src.stem
            if stem.lower() in GENERIC_STEMS or len(stem) < 3 or rel not in file_tokens:
                continue
            if _is_entrypoint(source_contents.get(rel, "")):
                continue
            self_count = 1 if stem in file_tokens[rel] else 0
            if token_doc_freq.get(stem, 0) <= self_count:
                unwired_modules.append(rel)

    # Disjoint data vector classification using whole-token matching on relative paths only
    errors: List[Dict[str, str]] = []
    unreadable: Set[str] = set()
    rescue_buckets: List[Dict[str, Any]] = []
    staged_queues: List[Dict[str, Any]] = []
    master_datasets: List[Dict[str, Any]] = []
    ui_datasets: List[Dict[str, Any]] = []

    for df in data_files:
        rel_path = df.relative_to(workspace)
        rel = str(rel_path)
        stem_tokens = _tokens(df.stem)
        dir_tokens = _tokens("/".join(rel_path.parts[:-1]))

        is_staged = bool(stem_tokens & active_vocab["staged_tokens"])
        is_rescue = bool(stem_tokens & active_vocab["rescue_tokens"])
        is_ui = bool(dir_tokens & active_vocab["ui_dir_tokens"])
        is_master = bool(stem_tokens & active_vocab["master_tokens"])

        if not (is_staged or is_rescue or is_ui or is_master):
            continue

        cnt = _count_records(df, rel, active_vocab["json_collection_keys"], errors, unreadable)
        if cnt is None or cnt <= 0:
            continue

        entry = {"path": rel, "records": cnt}
        # Disjoint priority order: rescue -> staged -> ui -> master
        if is_rescue:
            rescue_buckets.append(entry)
        elif is_staged:
            staged_queues.append(entry)
        elif is_ui:
            ui_datasets.append(entry)
        elif is_master:
            master_datasets.append(entry)

    rescue_buckets.sort(key=lambda x: x["records"], reverse=True)
    staged_queues.sort(key=lambda x: x["records"], reverse=True)
    master_datasets.sort(key=lambda x: x["records"], reverse=True)
    ui_datasets.sort(key=lambda x: x["records"], reverse=True)

    return {
        "schema_version": SCHEMA_VERSION,
        "workspace": str(workspace),
        "detected_archetypes": archetypes,
        "git_state": git_info,
        "coverage": {
            "files_seen": len(files),
            "data_files_seen": len(data_files),
            "max_depth": max_depth,
            "depth_truncated": depth_truncated,
            "files_truncated": files_truncated,
            "fast_mode": fast,
            "unwired_skipped": fast,
            "focus_paths": normalized_focus,
            "skipped_big": skipped_big,
            "errors": errors,
            "unreadable": sorted(unreadable),
        },
        "codebase_metrics": {
            "source_files_count": len(source_files),
            "test_files_count": len(test_files),
            "infra_files_count": len(infra_files),
            "untested_modules_count": len(untested_candidates),
            "untested_modules_sample": [x["file"] for x in untested_candidates[:10]],
            "untested_modules_ranked": untested_candidates[:10],
            "unwired_modules_count": len(unwired_modules),
            "unwired_modules_sample": unwired_modules[:10],
            "large_files_over_600_lines": large_files[:10],
            "todo_fixme_markers": todo_count,
        },
        "leverage_vectors": {
            "move1_stranded_or_rescue_buckets": rescue_buckets[:8],
            "move2_master_or_unified_datasets": master_datasets[:5],
            "move3_ui_or_surface_datasets": ui_datasets[:5],
            "move4_staged_or_gated_queues": staged_queues[:8],
        },
        "leverage_vector_totals": {
            "move1_stranded_or_rescue_buckets": len(rescue_buckets),
            "move2_master_or_unified_datasets": len(master_datasets),
            "move3_ui_or_surface_datasets": len(ui_datasets),
            "move4_staged_or_gated_queues": len(staged_queues),
        },
        "leverage_vector_record_totals": {
            "move1_stranded_or_rescue_buckets": sum(x["records"] for x in rescue_buckets),
            "move2_master_or_unified_datasets": sum(x["records"] for x in master_datasets),
            "move3_ui_or_surface_datasets": sum(x["records"] for x in ui_datasets),
            "move4_staged_or_gated_queues": sum(x["records"] for x in staged_queues),
        },
    }


def scan_repository(repo_root: Path) -> Dict[str, Any]:
    """Backward-compatible alias for scan_workspace."""
    return scan_workspace(repo_root)


def compute_diff(baseline: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Any]:
    b_cm = baseline.get("codebase_metrics", {})
    c_cm = current.get("codebase_metrics", {})
    keys = (
        "source_files_count",
        "test_files_count",
        "untested_modules_count",
        "unwired_modules_count",
        "todo_fixme_markers",
    )
    deltas = {k: c_cm.get(k, 0) - b_cm.get(k, 0) for k in keys}

    def _record_total(report: Dict[str, Any], vector: str) -> int:
        totals = report.get("leverage_vector_record_totals", {})
        if vector in totals:
            return int(totals[vector])
        return sum(int(x.get("records", 0)) for x in report.get("leverage_vectors", {}).get(vector, []))

    vectors = (
        "move1_stranded_or_rescue_buckets",
        "move2_master_or_unified_datasets",
        "move3_ui_or_surface_datasets",
        "move4_staged_or_gated_queues",
    )
    vector_deltas = {v: _record_total(current, v) - _record_total(baseline, v) for v in vectors}
    return {"metric_deltas": deltas, "vector_record_deltas": vector_deltas}


def _fmt_vector(items: List[Dict[str, Any]], cov: Dict[str, Any]) -> List[str]:
    if not items:
        return [
            f"  - NONE_FOUND (searched {cov['data_files_seen']} data files, "
            f"{cov['files_seen']} total files, depth<={cov['max_depth']})"
        ]
    return [f"  - {item['path']} ({item['records']} records)" for item in items[:4]]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Universal workspace scanner for quantifiable Genius Next Steps."
    )
    parser.add_argument(
        "--workspace",
        "--repo",
        dest="workspace",
        type=Path,
        default=Path.cwd(),
        help="Path to the target workspace or repository (defaults to current working directory)",
    )
    parser.add_argument("--max-depth", type=int, default=8, help="Max directory walk depth (default: 8)")
    parser.add_argument("--fast", action="store_true", help="Bounded Quick scan: caps files, skips unwired detection")
    parser.add_argument("--max-files", type=int, default=None, help="Cap on files scanned (default: 2000 with --fast)")
    parser.add_argument(
        "--focus",
        action="append",
        default=None,
        help="Restrict scan to a relative path/subtree active in the current chat (repeatable)",
    )
    parser.add_argument("--vocab", type=Path, default=None, help="Optional JSON file overriding token vocabulary")
    parser.add_argument("--save-baseline", type=Path, default=None, help="Save scan report JSON to file for later diff")
    parser.add_argument(
        "--diff", "--verify-against", dest="diff", type=Path, default=None,
        help="Compare current scan against a saved baseline JSON",
    )
    parser.add_argument("--json", action="store_true", help="Emit raw JSON only")
    args = parser.parse_args()

    ws = args.workspace.resolve()
    if not ws.exists() or not ws.is_dir():
        sys.stderr.write(f"error: workspace not found: {ws}\n")
        sys.exit(2)

    custom_vocab: Optional[Dict[str, Set[str]]] = None
    if args.vocab:
        raw_v = json.loads(args.vocab.read_text(encoding="utf-8"))
        custom_vocab = {k: set(v) for k, v in raw_v.items()}

    try:
        report = scan_workspace(
            ws,
            max_depth=args.max_depth,
            vocab=custom_vocab,
            fast=args.fast,
            max_files=args.max_files,
            focus_paths=args.focus,
        )
    except ValueError as exc:
        sys.stderr.write(f"error: {exc}\n")
        sys.exit(2)

    if args.save_baseline:
        args.save_baseline.parent.mkdir(parents=True, exist_ok=True)
        args.save_baseline.write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.diff:
        base_data = json.loads(args.diff.read_text(encoding="utf-8"))
        report["baseline_diff"] = compute_diff(base_data, report)

    if args.json:
        print(json.dumps(report, indent=2))
        return

    cm = report["codebase_metrics"]
    lv = report["leverage_vectors"]
    cov = report["coverage"]
    gs = report["git_state"]
    print("================================================================================")
    print("GENIUS NEXT STEPS RADAR — UNIVERSAL WORKSPACE OPPORTUNITY SCAN")
    print("================================================================================")
    print(f"Workspace  : {report['workspace']}")
    print(f"Archetypes : {', '.join(report['detected_archetypes'])}")
    print(
        f"Codebase   : {cm['source_files_count']} source | {cm['test_files_count']} test | "
        f"{cm['infra_files_count']} infra | {cm['untested_modules_count']} untested | "
        f"{cm['unwired_modules_count']} unwired | {cm['todo_fixme_markers']} TODOs"
    )
    if gs["is_git_repo"]:
        print(
            f"Git State  : {gs['dirty_files_count']} dirty ({gs['untracked_files_count']} untracked) | "
            f"{len(gs['unmerged_branches'])} unmerged branches"
        )
    print(
        f"Coverage   : {cov['files_seen']} files ({cov['data_files_seen']} data), depth<={cov['max_depth']}, "
        f"errors={len(cov['errors'])}, skipped_big={len(cov['skipped_big'])}"
    )
    print("--------------------------------------------------------------------------------")
    print("[Vector 1 — Stranded Value / Rescue Buckets]")
    for ln in _fmt_vector(lv["move1_stranded_or_rescue_buckets"], cov):
        print(ln)
    print("[Vector 2 — Core Intelligence / Master Datasets]")
    for ln in _fmt_vector(lv["move2_master_or_unified_datasets"], cov):
        print(ln)
    print("[Vector 3 — Last-Mile UI / Surface Datasets]")
    for ln in _fmt_vector(lv["move3_ui_or_surface_datasets"], cov):
        print(ln)
    print("[Vector 4 — Staged Automation & Gated Queues]")
    for ln in _fmt_vector(lv["move4_staged_or_gated_queues"], cov):
        print(ln)
    if "baseline_diff" in report:
        print("--------------------------------------------------------------------------------")
        print(f"[Baseline Delta] {report['baseline_diff']['metric_deltas']}")
        print(f"[Vector Record Delta] {report['baseline_diff'].get('vector_record_deltas', {})}")
    print("================================================================================")


if __name__ == "__main__":
    main()
