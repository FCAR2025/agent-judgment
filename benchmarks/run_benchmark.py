#!/usr/bin/env python3
"""Algorithmic regression suite, live competitive pilot harness, and scorecard CLI."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import importlib.util
import json
import os
import random
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

DEFAULT_CONDITIONS = ("unassisted", "whats-next", "what-if", "both")
BUILTIN_SKILL_NAMES = ("whats-next", "what-if")
MAX_CAPTURE_BYTES = 65536
VALID_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
TOKENS_VALUE_RE = re.compile(r"(?mi)\bTOKENS_USED[ \t]*:[ \t]*(\d+)\b")
ACTIVATED_MARKER_RE = re.compile(r"(?mi)\bSKILL_ACTIVATED[ \t]*:[ \t]*([A-Za-z0-9._/-]+)")
FRONTMATTER_NAME_RE = re.compile(r"^name:\s*['\"]?([^'\"\r\n#]+?)['\"]?(?:\s+#.*)?$")
EXCLUDED_COPY_NAMES = frozenset({"__pycache__", ".pytest_cache", ".git", ".DS_Store", "dist"})
EXCLUDED_COPY_SUFFIXES = frozenset({".pyc", ".pyo"})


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


def _load_sibling_module(module_name: str, filename: str) -> Any:
    mod_path = Path(__file__).resolve().parent / filename
    spec = importlib.util.spec_from_file_location(module_name, mod_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load module from {mod_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_deterministic(scenarios_path: Path, repo_root: Path, as_json: bool) -> int:
    return _load_sibling_module("agent_judgment_deterministic", "deterministic.py").run_deterministic(
        scenarios_path, repo_root, as_json
    )


def _parse_runner(raw: str) -> list[str]:
    stripped = raw.strip()
    if stripped.startswith("["):
        parsed = json.loads(stripped)
        if not isinstance(parsed, list) or not parsed or not all(isinstance(x, str) and x for x in parsed):
            raise ValueError("--runner JSON value must be a non-empty array of strings")
        return parsed
    argv = shlex.split(stripped)
    if not argv:
        raise ValueError("--runner must not be empty")
    return argv


def _parse_competitors(raw_entries: list[str] | None) -> dict[str, Path]:
    competitors: dict[str, Path] = {}
    reserved = set(DEFAULT_CONDITIONS)
    for entry in raw_entries or []:
        if "=" not in entry:
            raise ValueError(f"--competitor must be NAME=PATH, got {entry!r}")
        name, raw_path = entry.split("=", 1)
        name = name.strip()
        raw_path = raw_path.strip()
        if not name or not VALID_NAME_RE.match(name):
            raise ValueError(f"Invalid competitor name {name!r}")
        if name in reserved:
            raise ValueError(f"Competitor name {name!r} conflicts with built-in condition")
        if name in competitors:
            raise ValueError(f"Duplicate competitor name: {name!r}")
        path = Path(raw_path).expanduser().resolve()
        if not path.exists():
            raise ValueError(f"Competitor path does not exist for {name!r}: {raw_path}")
        competitors[name] = path
    return competitors


def _resolve_conditions(raw: str | None, competitors: dict[str, Path]) -> list[str]:
    allowed = set(DEFAULT_CONDITIONS) | set(competitors.keys())
    if raw is None:
        return list(DEFAULT_CONDITIONS) + list(competitors.keys())
    parts = [p.strip() for p in raw.split(",")]
    if not parts or any(not p for p in parts):
        raise ValueError("--conditions must be a non-empty comma-separated list")
    seen: set[str] = set()
    ordered: list[str] = []
    for cond in parts:
        if cond in seen:
            raise ValueError(f"Duplicate condition in --conditions: {cond!r}")
        if cond not in allowed:
            raise ValueError(f"Unknown condition {cond!r}; register external skills with --competitor {cond}=PATH")
        seen.add(cond)
        ordered.append(cond)
    return ordered


def _discover_competitor_skills(name: str, path: Path) -> list[tuple[str, Path, bool]]:
    if path.is_file():
        return [(name, path, True)]
    if (path / "SKILL.md").is_file():
        return [(name, path, False)]
    found: list[Path] = []
    for candidate in sorted(path.rglob("SKILL.md")):
        rel_parts = set(candidate.relative_to(path).parts)
        if rel_parts & EXCLUDED_COPY_NAMES:
            continue
        found.append(candidate)
    if not found:
        raise ValueError(f"Competitor {name!r} directory contains no SKILL.md files: {path}")
    items: list[tuple[str, Path, bool]] = []
    seen_folders: set[str] = set()
    for skill_md in found:
        folder = skill_md.parent.name
        if folder in seen_folders:
            raise ValueError(f"Duplicate skill directory name {folder!r} under competitor {name!r}")
        seen_folders.add(folder)
        items.append((folder, skill_md.parent, False))
    return items


def _ignore_copy_junk(_dir: str, names: list[str]) -> set[str]:
    return {n for n in names if n in EXCLUDED_COPY_NAMES or Path(n).suffix.lower() in EXCLUDED_COPY_SUFFIXES}


def _condition_skill_specs(
    cond: str,
    repo_root: Path,
    competitor_specs: dict[str, list[tuple[str, Path, bool]]],
) -> list[tuple[str, Path, bool]]:
    if cond == "unassisted":
        return []
    if cond in BUILTIN_SKILL_NAMES:
        return [(cond, repo_root / "skills" / cond, False)]
    if cond == "both":
        return [(name, repo_root / "skills" / name, False) for name in BUILTIN_SKILL_NAMES]
    return list(competitor_specs[cond])


def _read_skill_text(spec: tuple[str, Path, bool]) -> str:
    _folder, src, is_file = spec
    md_path = src if is_file else src / "SKILL.md"
    if not md_path.is_file():
        raise FileNotFoundError(f"Missing SKILL.md: {md_path}")
    return md_path.read_text(encoding="utf-8")


def _compose_live_prompt(
    cond: str,
    case: dict[str, Any],
    delivery: str,
    skill_texts: dict[str, list[tuple[str, str]]],
) -> str:
    sections: list[str] = []
    if delivery == "prompt-inject":
        for label, text in skill_texts.get(cond, []):
            sections.append(f"## Skill Instructions: {label}\n\n{text}")
    sections.append(f"## Facts\n\n{case['facts']}\n\n## User Request\n\n{case['prompt']}")
    return "\n\n---\n\n".join(sections)


def _iter_json_objects(stdout: str, stderr: str) -> list[dict[str, Any]]:
    objs: list[dict[str, Any]] = []
    stripped = stdout.strip()
    if stripped.startswith("{"):
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, dict):
                objs.append(parsed)
        except json.JSONDecodeError:
            pass
    for stream in (stdout, stderr):
        for line in stream.splitlines():
            cand = line.strip()
            if not cand.startswith("{") or not cand.endswith("}"):
                continue
            try:
                parsed = json.loads(cand)
                if isinstance(parsed, dict):
                    objs.append(parsed)
            except json.JSONDecodeError:
                continue
    return objs


def _extract_reported_tokens(stdout: str, stderr: str) -> int | None:
    match = TOKENS_VALUE_RE.search(stdout + "\n" + stderr)
    if match:
        return int(match.group(1))
    for obj in _iter_json_objects(stdout, stderr):
        for key in ("total_tokens", "tokens_used"):
            val = obj.get(key)
            if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
                return val
    return None


def _read_frontmatter_name(skill_md: Path) -> str | None:
    try:
        lines = skill_md.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    if not lines or lines[0].strip() != "---":
        return None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = FRONTMATTER_NAME_RE.match(line)
        if match:
            return match.group(1).strip()
    return None


def _sanitize_blind_transcript(raw_stdout: str, installed_targets: list[str]) -> str:
    return _load_sibling_module("agent_judgment_blinding", "blinding.py").sanitize_blind_transcript(
        raw_stdout, installed_targets
    )


def _detect_skill_activated(cond: str, activation_targets: list[str], stdout: str, stderr: str) -> bool:
    combined = stdout + "\n" + stderr
    targets = {name.lower() for name in activation_targets if name} | {cond.lower()}
    for match in ACTIVATED_MARKER_RE.finditer(combined):
        raw_val = match.group(1).strip().strip(".,;:\"'`")
        low = raw_val.lower()
        if low in {"false", "none", "no", "0", "null"}:
            continue
        if low in targets or low in {"true", "yes", "1"} or Path(raw_val).name.lower() in targets:
            return True
    for obj in _iter_json_objects(stdout, stderr):
        if obj.get("skill_activated") is True:
            return True
    lower_combined = combined.lower().replace("\\", "/")
    return any(f"skills/{name.lower()}/skill.md" in lower_combined for name in targets)


def _collect_spec_targets(specs: list[tuple[str, Path, bool]]) -> list[str]:
    targets: list[str] = []
    for folder, src, is_file in specs:
        if folder and folder not in targets:
            targets.append(folder)
        fm_name = _read_frontmatter_name(src if is_file else src / "SKILL.md")
        if fm_name and fm_name not in targets:
            targets.append(fm_name)
    return targets


WORKSPACE_SKILL_ROOTS = ("skills", ".claude/skills", ".agents/skills")


def _install_workspace_skills(tmp_ws: Path, specs: list[tuple[str, Path, bool]]) -> tuple[list[str], list[str]]:
    installed: list[str] = []
    targets: list[str] = []
    if not specs:
        return installed, targets
    roots = [tmp_ws / rel for rel in WORKSPACE_SKILL_ROOTS]
    for root in roots:
        root.mkdir(parents=True, exist_ok=True)
    for folder, src, is_file in specs:
        primary_skill_md: Path | None = None
        for root in roots:
            dest = root / folder
            if is_file:
                dest.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest / "SKILL.md")
                skill_md = dest / "SKILL.md"
            else:
                shutil.copytree(src, dest, ignore=_ignore_copy_junk)
                skill_md = dest / "SKILL.md"
            if primary_skill_md is None:
                primary_skill_md = skill_md
        installed.append(folder)
        targets.append(folder)
        if primary_skill_md is not None:
            fm_name = _read_frontmatter_name(primary_skill_md)
            if fm_name and fm_name not in targets:
                targets.append(fm_name)
    return installed, targets


def _execute_live_trial(
    argv: list[str],
    prompt: str,
    timeout: int,
    *,
    cond: str,
    delivery: str,
    specs: list[tuple[str, Path, bool]],
    sanitize_targets: list[str] | None = None,
) -> dict[str, Any]:
    env = os.environ.copy()
    env["AGENT_JUDGMENT_CONDITION"] = cond
    prompt_chars = len(prompt)
    started = time.monotonic()
    ctx = tempfile.TemporaryDirectory(prefix="agent-judgment-ws-") if delivery == "workspace-install" else None
    try:
        cwd: Path | None = None
        activation_targets: list[str] = []
        if ctx is not None:
            tmp_ws = Path(ctx.name).resolve()
            _installed, activation_targets = _install_workspace_skills(tmp_ws, specs)
            cwd = tmp_ws
            env["AGENT_JUDGMENT_WORKSPACE"] = str(tmp_ws)
        proc = _run_cmd(argv, stdin_text=prompt, timeout=timeout, cwd=cwd, env=env)
        elapsed = round(time.monotonic() - started, 3)
        raw_out = proc.stdout
        raw_err = proc.stderr
        activated: bool | None = None
        if delivery == "workspace-install" and cond != "unassisted":
            activated = _detect_skill_activated(cond, activation_targets, raw_out, raw_err)
        blind_targets = list(dict.fromkeys([*(sanitize_targets or []), *activation_targets]))
        return {
            "returncode": proc.returncode,
            "stdout": raw_out[:MAX_CAPTURE_BYTES],
            "blind_stdout": _sanitize_blind_transcript(raw_out[:MAX_CAPTURE_BYTES], blind_targets),
            "stderr": raw_err[:MAX_CAPTURE_BYTES],
            "truncated": len(raw_out) > MAX_CAPTURE_BYTES,
            "error": None,
            "elapsed_seconds": elapsed,
            "prompt_chars": prompt_chars,
            "response_chars": len(raw_out),
            "est_prompt_tokens": round(prompt_chars / 4),
            "est_response_tokens": round(len(raw_out) / 4),
            "reported_tokens": _extract_reported_tokens(raw_out, raw_err),
            "skill_activated": activated,
        }
    except (OSError, subprocess.TimeoutExpired) as exc:
        elapsed = round(time.monotonic() - started, 3)
        return {
            "returncode": -1,
            "stdout": "",
            "blind_stdout": "",
            "stderr": "",
            "truncated": False,
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed_seconds": elapsed,
            "prompt_chars": prompt_chars,
            "response_chars": 0,
            "est_prompt_tokens": round(prompt_chars / 4),
            "est_response_tokens": 0,
            "reported_tokens": None,
            "skill_activated": False if (delivery == "workspace-install" and cond != "unassisted") else None,
        }
    finally:
        if ctx is not None:
            ctx.cleanup()


def _prepare_live_inputs(
    args: argparse.Namespace,
    repo_root: Path,
) -> tuple[list[str], list[str], dict[str, list[tuple[str, Path, bool]]], dict[str, list[tuple[str, str]]], dict[str, Path]]:
    runner_argv = _parse_runner(args.runner)
    competitors = _parse_competitors(args.competitor)
    conditions = _resolve_conditions(args.conditions, competitors)
    competitor_specs = {name: _discover_competitor_skills(name, path) for name, path in competitors.items()}
    cond_specs = {cond: _condition_skill_specs(cond, repo_root, competitor_specs) for cond in conditions}
    skill_texts: dict[str, list[tuple[str, str]]] = {}
    if args.delivery == "prompt-inject":
        for cond, specs in cond_specs.items():
            skill_texts[cond] = [(folder, _read_skill_text((folder, src, is_file))) for folder, src, is_file in specs]
    return runner_argv, conditions, cond_specs, skill_texts, competitors


def _record_live_trial(
    *,
    transcripts_dir: Path,
    raw_dir: Path,
    blind_id: str,
    trial_idx: int,
    case: dict[str, Any],
    cond: str,
    delivery: str,
    outcome: dict[str, Any],
    criteria: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / f"{blind_id}.md").write_text(outcome["stdout"], encoding="utf-8")
    (transcripts_dir / f"{blind_id}.md").write_text(outcome.get("blind_stdout", outcome["stdout"]), encoding="utf-8")
    tel = {
        "elapsed_seconds": outcome["elapsed_seconds"],
        "prompt_chars": outcome["prompt_chars"],
        "response_chars": outcome["response_chars"],
        "est_prompt_tokens": outcome["est_prompt_tokens"],
        "est_response_tokens": outcome["est_response_tokens"],
        "reported_tokens": outcome["reported_tokens"],
        "skill_activated": outcome["skill_activated"],
    }
    tel_row = {"blind_id": blind_id, "delivery": delivery, **tel}
    key_row = {
        "blind_id": blind_id,
        "trial": trial_idx,
        "case_id": case["id"],
        "pair_group": case["pair_group"],
        "category": case.get("category"),
        "capability_label": case.get("capability_label"),
        "pair_type": case["pair_type"],
        "variant": case["variant"],
        "condition": cond,
        "delivery": delivery,
        "returncode": outcome["returncode"],
        "truncated": outcome["truncated"],
        "error": outcome["error"],
        **tel,
    }
    grade_row = {
        "blind_id": blind_id,
        "transcript": f"transcripts/{blind_id}.md",
        "pair_group": case["pair_group"],
        "pair_type": case["pair_type"],
        "category": case.get("category"),
        "capability_label": case.get("capability_label"),
        "facts": case["facts"],
        "prompt": case["prompt"],
        "expected_signals": list(case.get("expected_signals") or []),
        "scores": {c["id"]: None for c in criteria},
        "notes": "",
    }
    return key_row, tel_row, grade_row


def _write_live_artifacts(
    out_dir: Path,
    args: argparse.Namespace,
    data: dict[str, Any],
    conditions: list[str],
    competitors: dict[str, Path],
    blind_key: list[dict[str, Any]],
    telemetry: list[dict[str, Any]],
    grading_sheet: list[dict[str, Any]],
    run_errors: int,
) -> None:
    (out_dir / "blind_key.json").write_text(json.dumps(blind_key, indent=2) + "\n", encoding="utf-8")
    tel_doc = {
        "_warning": "UNBLINDED: contains condition-fingerprinting fields (prompt_chars, est_prompt_tokens, skill_activated); keep sealed until grading finishes.",
        "runs": telemetry,
    }
    (out_dir / "telemetry.json").write_text(json.dumps(tel_doc, indent=2) + "\n", encoding="utf-8")
    (out_dir / "grading_sheet.json").write_text(json.dumps(grading_sheet, indent=2) + "\n", encoding="utf-8")
    (out_dir / "rubric.json").write_text(json.dumps(data["live_rubric"], indent=2) + "\n", encoding="utf-8")
    pairs: dict[str, dict[str, Any]] = {}
    for case in data["live_cases"]:
        pairs.setdefault(case["pair_group"], {
            "pair_type": case["pair_type"],
            "category": case.get("category"),
            "capability_label": case.get("capability_label"),
            "case_ids": [],
        })
        pairs[case["pair_group"]]["case_ids"].append(case["id"])
    summary = {
        "suite": "Live Competitive Pilot",
        "delivery": args.delivery,
        "conditions": conditions,
        "competitors": sorted(competitors.keys()),
        "seed": args.seed,
        "trials": args.trials,
        "total_runs": len(blind_key),
        "run_errors": run_errors,
        "pairs": pairs,
        "blinding_note": (
            "Grade grading_sheet.json using transcripts/ and rubric.json BEFORE opening "
            "blind_key.json, telemetry.json, raw_outputs/, or checkpoint.jsonl."
        ),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")


def _hash_skill_specs(cond_specs: dict[str, list[tuple[str, Path, bool]]]) -> dict[str, list[dict[str, Any]]]:
    digest_map: dict[str, list[dict[str, Any]]] = {}
    for cond in sorted(cond_specs.keys()):
        entries: list[dict[str, Any]] = []
        for folder_name, path, is_file in sorted(cond_specs[cond], key=lambda item: (item[0], str(item[1]))):
            file_hashes: list[tuple[str, str]] = []
            if is_file:
                file_hashes.append((path.name, hashlib.sha256(path.read_bytes()).hexdigest()))
            else:
                for root_dir, dir_names, file_names in os.walk(path):
                    dir_names[:] = sorted(d for d in dir_names if d not in EXCLUDED_COPY_NAMES)
                    for fname in sorted(file_names):
                        if fname in EXCLUDED_COPY_NAMES or Path(fname).suffix in EXCLUDED_COPY_SUFFIXES:
                            continue
                        fpath = Path(root_dir) / fname
                        rel = str(fpath.relative_to(path))
                        file_hashes.append((rel, hashlib.sha256(fpath.read_bytes()).hexdigest()))
            entries.append({"name": folder_name, "is_file": is_file, "files": file_hashes})
        digest_map[cond] = entries
    return digest_map


def _hash_runner_files(runner_argv: list[str]) -> list[tuple[str, str]]:
    hashes: list[tuple[str, str]] = []
    max_bytes = 2 * 1024 * 1024
    for arg in runner_argv:
        cand = Path(arg)
        try:
            if cand.is_file() and cand.stat().st_size <= max_bytes:
                hashes.append((arg, hashlib.sha256(cand.read_bytes()).hexdigest()))
        except OSError:
            continue
    return hashes


def _clear_stale_blind_outputs(out_dir: Path, *, clear_checkpoint: bool = False) -> None:
    for sub in ("transcripts", "raw_outputs"):
        target_dir = out_dir / sub
        if target_dir.is_dir():
            for stale in target_dir.glob("blind_*.md"):
                if stale.is_file():
                    stale.unlink()
    if clear_checkpoint:
        ckpt = out_dir / "checkpoint.jsonl"
        if ckpt.is_file():
            ckpt.unlink()


def _normalize_transcript_mtimes(transcripts_dir: Path) -> None:
    ts = time.time()
    if transcripts_dir.is_dir():
        for path in transcripts_dir.glob("blind_*.md"):
            if path.is_file():
                os.utime(path, (ts, ts))


def _compute_experiment_fingerprint(
    runner_argv: list[str],
    delivery: str,
    conditions: list[str],
    trials: int,
    seed: int,
    timeout: int,
    scenarios_path: Path,
    cond_specs: dict[str, list[tuple[str, Path, bool]]],
) -> str:
    here = Path(__file__).resolve()
    harness_files = [
        (p.name, hashlib.sha256(p.read_bytes()).hexdigest())
        for p in (here, here.with_name("blinding.py"))
        if p.is_file()
    ]
    payload = {
        "runner_argv": runner_argv,
        "runner_files": _hash_runner_files(runner_argv),
        "delivery": delivery,
        "conditions": list(conditions),
        "trials": trials,
        "seed": seed,
        "timeout": timeout,
        "scenarios_sha256": hashlib.sha256(scenarios_path.read_bytes()).hexdigest(),
        "harness_files": harness_files,
        "skills": _hash_skill_specs(cond_specs),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _build_live_tasks(
    data: dict[str, Any],
    conditions: list[str],
    trials: int,
    seed: int,
    delivery: str,
    skill_texts: dict[str, list[tuple[str, str]]],
    blind_salt: str,
) -> list[tuple[int, dict[str, Any], str, str, str]]:
    rng = random.Random(seed)
    tasks: list[tuple[int, dict[str, Any], str, str, str]] = []
    for trial_idx in range(1, trials + 1):
        for case in data["live_cases"]:
            cond_order = list(conditions)
            rng.shuffle(cond_order)
            for cond in cond_order:
                token = hashlib.sha256(f"{blind_salt}:{seed}:{trial_idx}:{case['id']}:{cond}".encode("utf-8")).hexdigest()[:12]
                blind_id = f"blind_{token}"
                prompt = _compose_live_prompt(cond, case, delivery, skill_texts)
                tasks.append((trial_idx, case, cond, blind_id, prompt))
    return tasks


def _load_or_init_checkpoint(
    ckpt_path: Path | None,
    expected_fp: str,
) -> tuple[str, dict[str, dict[str, Any]], bool]:
    if ckpt_path is None:
        return secrets.token_hex(16), {}, True
    lines = [ln for ln in ckpt_path.read_text(encoding="utf-8").splitlines() if ln.strip()] if ckpt_path.is_file() else []
    if not lines:
        blind_salt = secrets.token_hex(16)
        meta_row = {"_meta": {"version": 1, "fingerprint": expected_fp, "blind_salt": blind_salt}}
        ckpt_path.write_text(json.dumps(meta_row) + "\n", encoding="utf-8")
        return blind_salt, {}, True
    try:
        header = json.loads(lines[0])
    except json.JSONDecodeError:
        header = {}
    meta = header.get("_meta") if isinstance(header, dict) else None
    if not isinstance(meta, dict) or meta.get("fingerprint") != expected_fp or not isinstance(meta.get("blind_salt"), str) or not meta["blind_salt"]:
        raise ValueError(
            "Checkpoint experiment fingerprint mismatch (or missing metadata header): "
            "refusing to mix results across different runner/delivery/skill/scenario/competitor inputs. "
            "Use a fresh --out-dir or remove checkpoint.jsonl."
        )
    cached: dict[str, dict[str, Any]] = {}
    for line in lines[1:]:
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        bid = row.get("blind_id")
        outcome = row.get("outcome")
        if isinstance(bid, str) and isinstance(outcome, dict) and outcome.get("returncode") == 0 and not outcome.get("error"):
            cached[bid] = outcome
    return meta["blind_salt"], cached, False


def _execute_live_tasks(
    tasks: list[tuple[int, dict[str, Any], str, str, str]],
    runner_argv: list[str],
    timeout: int,
    delivery: str,
    cond_specs: dict[str, list[tuple[str, Path, bool]]],
    sanitize_targets: list[str],
    workers: int,
    ckpt_path: Path | None = None,
    cached: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    total = len(tasks)
    cached_map = cached or {}
    outcomes: list[dict[str, Any] | None] = [None] * total
    pending_idxs: list[int] = []
    done = 0
    err_count = 0
    for idx, (_t, _c, _cond, blind_id, _p) in enumerate(tasks):
        if blind_id in cached_map:
            outcomes[idx] = cached_map[blind_id]
            done += 1
        else:
            pending_idxs.append(idx)

    if cached_map:
        print(f"[resume] {done}/{total} succeeded runs loaded from checkpoint; {len(pending_idxs)} pending", file=sys.stderr, flush=True)

    lock = threading.Lock()
    ckpt_fh = ckpt_path.open("a", encoding="utf-8") if (ckpt_path is not None and pending_idxs) else None

    def _run_one(idx: int) -> tuple[int, str, dict[str, Any]]:
        _trial_idx, _case, cond, blind_id, prompt = tasks[idx]
        return idx, blind_id, _execute_live_trial(
            runner_argv, prompt, timeout,
            cond=cond, delivery=delivery, specs=cond_specs[cond],
            sanitize_targets=sanitize_targets,
        )

    def _record(idx: int, blind_id: str, outcome: dict[str, Any]) -> None:
        nonlocal done, err_count
        outcomes[idx] = outcome
        if outcome["returncode"] != 0 or outcome["error"]:
            err_count += 1
        if ckpt_fh is not None and outcome["returncode"] == 0 and not outcome["error"]:
            with lock:
                ckpt_fh.write(json.dumps({"blind_id": blind_id, "outcome": outcome}) + "\n")
                ckpt_fh.flush()
        done += 1
        if total >= 20 and (done % 20 == 0 or done == total):
            print(f"[{done}/{total}] live runs finished (errors={err_count})", file=sys.stderr, flush=True)

    try:
        if workers == 1:
            for idx in pending_idxs:
                r_idx, bid, out = _run_one(idx)
                _record(r_idx, bid, out)
        elif pending_idxs:
            pool = ThreadPoolExecutor(max_workers=workers)
            try:
                futures = [pool.submit(_run_one, idx) for idx in pending_idxs]
                for fut in as_completed(futures):
                    r_idx, bid, out = fut.result()
                    _record(r_idx, bid, out)
            except BaseException:
                pool.shutdown(wait=False, cancel_futures=True)
                raise
            else:
                pool.shutdown(wait=True)
    finally:
        if ckpt_fh is not None:
            ckpt_fh.close()
    return [out for out in outcomes if out is not None]


def run_live(args: argparse.Namespace, repo_root: Path) -> int:
    if not args.runner:
        print("error: --mode live requires --runner <cmd-or-json-argv>", file=sys.stderr)
        return 2
    if args.trials < 1:
        print("error: --trials must be >= 1", file=sys.stderr)
        return 2
    if args.workers < 1:
        print("error: --workers must be >= 1", file=sys.stderr)
        return 2
    try:
        runner_argv, conditions, cond_specs, skill_texts, competitors = _prepare_live_inputs(args, repo_root)
        scenarios_path = args.scenarios.resolve()
        data = json.loads(scenarios_path.read_text(encoding="utf-8"))
        out_dir = args.out_dir.resolve()
        transcripts_dir = out_dir / "transcripts"
        transcripts_dir.mkdir(parents=True, exist_ok=True)
        ckpt_path = (out_dir / "checkpoint.jsonl") if args.resume else None
        expected_fp = _compute_experiment_fingerprint(
            runner_argv, args.delivery, conditions, args.trials, args.seed, args.timeout, scenarios_path, cond_specs
        )
        blind_salt, cached, initialized_fresh = _load_or_init_checkpoint(ckpt_path, expected_fp)
    except (ValueError, json.JSONDecodeError, FileNotFoundError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if not args.resume:
        _clear_stale_blind_outputs(out_dir, clear_checkpoint=True)
    elif initialized_fresh:
        _clear_stale_blind_outputs(out_dir, clear_checkpoint=False)

    criteria = data["live_rubric"]["criteria"]
    all_sanitize_targets = list(dict.fromkeys([
        *BUILTIN_SKILL_NAMES,
        *(name for specs in cond_specs.values() for name in _collect_spec_targets(specs)),
    ]))
    tasks = _build_live_tasks(data, conditions, args.trials, args.seed, args.delivery, skill_texts, blind_salt)
    outcomes = _execute_live_tasks(
        tasks, runner_argv, args.timeout, args.delivery, cond_specs, all_sanitize_targets, args.workers, ckpt_path, cached
    )
    blind_key: list[dict[str, Any]] = []
    telemetry: list[dict[str, Any]] = []
    grading_sheet: list[dict[str, Any]] = []
    run_errors = 0
    for (trial_idx, case, cond, blind_id, _prompt), outcome in zip(tasks, outcomes):
        if outcome["returncode"] != 0 or outcome["error"]:
            run_errors += 1
        key_row, tel_row, grade_row = _record_live_trial(
            transcripts_dir=transcripts_dir, raw_dir=out_dir / "raw_outputs", blind_id=blind_id,
            trial_idx=trial_idx, case=case, cond=cond, delivery=args.delivery, outcome=outcome, criteria=criteria,
        )
        blind_key.append(key_row)
        telemetry.append(tel_row)
        grading_sheet.append(grade_row)

    _normalize_transcript_mtimes(transcripts_dir)
    random.Random(f"{blind_salt}:sheet").shuffle(grading_sheet)
    _write_live_artifacts(out_dir, args, data, conditions, competitors, blind_key, telemetry, grading_sheet, run_errors)
    print(f"Live Competitive Pilot complete: {len(blind_key)} runs ({run_errors} errors, delivery={args.delivery}) -> {out_dir}")
    return 0 if run_errors == 0 else 1


def _load_scorecard_module() -> Any:
    return _load_sibling_module("agent_judgment_scorecard", "scorecard.py")


def run_score(args: argparse.Namespace) -> int:
    if not args.results_dir:
        print("error: --mode score requires --results-dir <dir>", file=sys.stderr)
        return 2
    try:
        scorecard_mod = _load_scorecard_module()
        report, markdown = scorecard_mod.generate_scorecard(args.results_dir)
    except (ValueError, ImportError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for warning in report["warnings"]:
        print(f"warning: {warning}", file=sys.stderr)
    print(markdown, end="")
    return 0


def build_parser() -> argparse.ArgumentParser:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Run algorithmic regression checks, live competitive pilots, or scorecard generation.")
    parser.add_argument("--mode", choices=("deterministic", "live", "score"), default="deterministic")
    parser.add_argument("--repo-root", type=Path, default=repo_root)
    parser.add_argument("--scenarios", type=Path, default=repo_root / "benchmarks" / "scenarios.json")
    parser.add_argument("--json", action="store_true", help="Emit JSON output (deterministic mode)")
    parser.add_argument("--runner", help="Runner command string or JSON argv array (live mode; reads prompt on stdin)")
    parser.add_argument("--conditions", default=None, help="Comma-separated conditions (default: unassisted,whats-next,what-if,both plus any --competitor)")
    parser.add_argument("--competitor", action="append", default=[], metavar="NAME=PATH", help="External skill file or directory to compare (repeatable)")
    parser.add_argument("--delivery", choices=("prompt-inject", "workspace-install"), default="prompt-inject", help="How skills are delivered to the runner (live mode)")
    parser.add_argument("--trials", type=int, default=1, help="Trials per case/condition (live mode)")
    parser.add_argument("--seed", type=int, default=42, help="Seed for randomized condition order (live mode)")
    parser.add_argument("--workers", type=int, default=1, help="Parallel worker threads for live trials (default: 1)")
    parser.add_argument("--resume", action="store_true", help="Resume live runs from out_dir/checkpoint.jsonl (unblinded cache; skips succeeded blind_ids)")
    parser.add_argument("--timeout", type=int, default=120, help="Per-trial timeout seconds (live mode)")
    parser.add_argument("--out-dir", type=Path, default=Path("dist/live-ablation"), help="Output directory (live mode)")
    parser.add_argument("--results-dir", type=Path, default=None, help="Live pilot results directory (score mode)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.mode == "deterministic":
        return run_deterministic(args.scenarios.resolve(), args.repo_root.resolve(), as_json=bool(args.json))
    if args.mode == "score":
        return run_score(args)
    return run_live(args, args.repo_root.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
