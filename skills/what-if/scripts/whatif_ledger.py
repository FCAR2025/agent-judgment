#!/usr/bin/env python3
"""what-if v2.3 helper: answer linter + alarm ledger that a daily job settles and scores.

A logged what-if is a bet: "this sign shows up by the due date", with private odds. `settle` runs daily,
reads each probe, scores the bet in code and tells a person when a sign appears. `log` refuses a bet that
nobody will check (no recent `settle` run here, unless --allow-manual-settle) or that is already decided.

Zero external dependencies (Python stdlib only). Works across Claude Code, Codex, Gemini/AGY, and Muse.
"""
# ruff: noqa: UP017 -- deployed /usr/bin/python3 is Python 3.10

from __future__ import annotations

import argparse
import datetime as dt
import json
import operator
import os
import re
import shlex
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
import whatif_checks  # noqa: E402

DEFAULT_LEDGER = Path(os.environ.get("WHATIF_LEDGER", "~/.local/state/what-if/ledger.jsonl")).expanduser()
UNSANDBOXED_ENV = "WHATIF_ALLOW_UNSANDBOXED_PROBES"
PROBE_MODES = ("sandbox", "unsandboxed")

TAG_RANK = {"ran": 6, "counted": 5, "read": 4, "user-stated": 3, "reasoned": 2, "guess": 1}
VALID_TAGS = tuple(TAG_RANK.keys())
PROBE_OPS = ("lt", "le", "gt", "ge", "eq", "ne", "contains", "exit_nonzero")
NUMERIC_OPS = {
    "lt": operator.lt,
    "le": operator.le,
    "gt": operator.gt,
    "ge": operator.ge,
    "eq": operator.eq,
    "ne": operator.ne,
}

HEARTBEAT_MAX_AGE_HOURS = 48
PLAIN_ANSWER_MAX_WORDS = 70
# Probes run unattended, so read-only is enforced here: no file writes, no network, no system sockets under /run.
# The 1 GiB cap is per probe: a greedy probe reports PROBE_ERROR instead of getting the whole daily job killed.
SANDBOX = (
    "bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/run",
    "--unshare-net", "--unshare-pid", "--new-session", "--die-with-parent",
    "prlimit", f"--as={2**30}", "sh", "-c",
)

TOP_LABELS = ("plain answer", "the number", "do now")
BOLD_LABEL_RE = re.compile(r"(?m)^\s*(?:-\s*)?\*\*([^*\n:]+?)\s*(?::\*\*|\*\*)")
TOP_MARKERS = (
    ("Plain answer", re.compile(r"(?im)^\s*\*\*Plain answer:?\*\*\s*:?")),
    ("The number", re.compile(r"(?im)^\s*\*\*The number:?\*\*\s*:?")),
    ("Do now", re.compile(r"(?im)^\s*\*\*Do now:?\*\*\s*:?")),
)

FULL_REQUIRED_MARKERS = (
    *TOP_MARKERS,
    ("Fork or Goal", re.compile(r"(?im)^\s*(?:\*\*)?(?:Fork|Goal):?(?:\*\*)?\s*:?")),
    (
        "Versus doing nothing or Current gap",
        re.compile(r"(?im)^\s*(?:\*\*)?(?:Versus doing nothing|Current gap):?(?:\*\*)?\s*:?"),
    ),
    ("Flip point", re.compile(r"(?im)^\s*(?:\*\*)?Flip point:?(?:\*\*)?\s*:?")),
    ("Evidence check", re.compile(r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*)?Evidence check:?(?:\*\*)?\s*:?")),
    (
        "Chain",
        re.compile(r"(?im)^\s*(?:-\s*)?(?:#{1,4}\s*)?(?:\*\*)?(?:Fork diff\s*(?:&|and)\s*)?Chain:?(?:\*\*)?\s*:?"),
    ),
    ("Next", re.compile(r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*)?Next(?:\s*\([^)]*\))?:?(?:\*\*)?\s*:?")),
    ("Receipts", re.compile(r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*)?Receipts:?(?:\*\*)?\s*:?")),
)

SPARK_REQUIRED_MARKERS = (
    *TOP_MARKERS,
    ("Fork or Goal", re.compile(r"(?im)^\s*(?:\*\*)?(?:Fork|Goal):?(?:\*\*)?\s*:?")),
    ("Flip point", re.compile(r"(?im)^\s*(?:\*\*)?Flip point:?(?:\*\*)?\s*:?")),
    ("Play next", re.compile(r"(?im)^\s*(?:\*\*)?Play next:?(?:\*\*)?\s*:?")),
)

ARENA_REQUIRED_MARKERS = (
    *TOP_MARKERS,
    ("Fork or Goal", re.compile(r"(?im)^\s*(?:\*\*)?(?:Fork|Goal):?(?:\*\*)?\s*:?")),
    ("Pinned Base World", re.compile(r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*)?Pinned Base World:?(?:\*\*)?\s*:?")),
    ("Lane A", re.compile(r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*)?Lane A(?:\s*\([^)]*\))?:?(?:\*\*)?\s*:?")),
    ("Lane B", re.compile(r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*)?Lane B(?:\s*\([^)]*\))?:?(?:\*\*)?\s*:?")),
    ("Collision Point", re.compile(r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*)?Collision Point:?(?:\*\*)?\s*:?")),
    ("Distinguishing Test", re.compile(r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*)?Distinguishing Test:?(?:\*\*)?\s*:?")),
    ("Receipts", re.compile(r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*)?Receipts:?(?:\*\*)?\s*:?")),
)

FAKE_PROB_RE = re.compile(
    r"(?i)\b\d{1,3}(?:\.\d+)?%\s*(?:chance|likely|likelihood|probability|odds|confidence|certainty)\b"
    r"|\b(?:chance|likelihood|probability|odds|confidence)\s*(?:of|is|at|:)?\s*\d{1,3}(?:\.\d+)?%\b"
)
COMPOSITE_SCORE_RE = re.compile(r"(?i)\b\d+(?:\.\d+)?\s*/\s*10\b")
VAGUE_CLOSE_RE = re.compile(
    r"(?i)\b(?:keep an eye on|monitor closely|watch closely|wait and see|revisit later|stay vigilant)\b"
)
CHAIN_ITEM_RE = re.compile(r"^\s*(?:\d+\.|-|\*)\s+(.*)$")
LINK_TAG_RE = re.compile(r"\[(ran|counted|read|user-stated|reasoned|guess)\]", re.IGNORECASE)
FORK_LINE_RE = re.compile(r"(?im)^\s*(?:\*\*)?(?:Fork|Goal):?(?:\*\*)?\s*:?\s*(.+)$")


def _detect_gear(text: str, requested: str) -> str:
    if requested != "auto":
        return requested
    if re.search(r"(?im)^#{1,4}\s*What If\s*\(Spark\)", text):
        return "spark"
    if re.search(r"(?im)^#{1,4}\s*What If\s*\(Arena\)", text):
        return "arena"
    return "full"


def _extract_section(text: str, start_re: re.Pattern[str], stop_res: list[re.Pattern[str]]) -> str:
    lines = text.splitlines()
    start_idx = None
    for idx, line in enumerate(lines):
        if start_re.search(line):
            start_idx = idx
            break
    if start_idx is None:
        return ""
    out = [lines[start_idx]]
    for line in lines[start_idx + 1 :]:
        if any(rx.search(line) for rx in stop_res):
            break
        out.append(line)
    return "\n".join(out)


def _extract_chain_groups(text: str) -> list[list[str]]:
    lines = text.splitlines()
    groups: list[list[str]] = []
    current: list[str] = []
    in_chain = False
    for line in lines:
        if re.match(r"(?i)^\s*(?:-\s*)?(?:#{1,4}\s*)?(?:\*\*)?Chain:?(?:\*\*)?:?\s*$", line):
            if current:
                groups.append(current)
                current = []
            in_chain = True
            continue
        if in_chain:
            if not line.strip():
                if current:
                    groups.append(current)
                    current = []
                    in_chain = False
                continue
            if re.match(
                r"(?i)^\s*(?:-\s*)?(?:\*\*)?(?:Strongest competing|"
                r"Competing (?:reality|story|explanation)|"
                r"Counter-move|Next|Play next|Receipts|Fork|Goal|Verdict|Base world|###)",
                line,
            ):
                if current:
                    groups.append(current)
                    current = []
                in_chain = False
                continue
            m = CHAIN_ITEM_RE.match(line)
            if m:
                current.append(m.group(1).strip())
            elif current and not line.startswith("  "):
                groups.append(current)
                current = []
                in_chain = False
    if current:
        groups.append(current)
    return groups


def _check_chain(text: str, errors: list[str], warnings: list[str]) -> tuple[list[str], list[str]]:
    groups = _extract_chain_groups(text)
    links = [item for grp in groups for item in grp]
    if not links:
        errors.append("No causal chain links found under Chain:")
    seen_tags: list[str] = []
    max_consecutive_guesses = 0
    untagged_count = 0
    for grp in groups:
        consecutive_guesses = 0
        for link in grp:
            m = LINK_TAG_RE.search(link)
            if not m:
                untagged_count += 1
                consecutive_guesses = 0
                continue
            tag = m.group(1).lower()
            seen_tags.append(tag)
            if tag == "guess":
                consecutive_guesses += 1
                max_consecutive_guesses = max(max_consecutive_guesses, consecutive_guesses)
            else:
                consecutive_guesses = 0
    if untagged_count > 0:
        errors.append(
            f"{untagged_count} causal chain link(s) missing epistemic tag "
            "([ran]|[counted]|[read]|[user-stated]|[reasoned]|[guess])"
        )
    if max_consecutive_guesses > 2:
        errors.append(
            f"Two-guess stop rule violated: {max_consecutive_guesses} consecutive [guess] links (stop after 2)"
        )
    if re.search(r"(?i)\bcompeting\s+(?:reality|story|explanation)\b", text) is None:
        warnings.append("No explicit 'Competing reality' noted")
    return links, seen_tags


def lint_output(text: str, expected_premise: str | None = None, gear: str = "auto") -> dict[str, Any]:
    resolved_gear = _detect_gear(text, gear)
    errors: list[str] = []
    warnings: list[str] = []

    markers = {
        "spark": SPARK_REQUIRED_MARKERS,
        "arena": ARENA_REQUIRED_MARKERS,
        "full": FULL_REQUIRED_MARKERS,
    }[resolved_gear]
    for label, pattern in markers:
        if not pattern.search(text):
            errors.append(f"Missing required section ({resolved_gear}): {label}")

    labels = [m.group(1).strip().lower() for m in BOLD_LABEL_RE.finditer(text)]
    if tuple(labels[:3]) != TOP_LABELS:
        errors.append(
            "Buried answer: the first three labels must be Plain answer, The number, Do now "
            f"(found: {', '.join(labels[:3]) or 'none'})"
        )
    top = {label: _extract_section(text, pattern, [BOLD_LABEL_RE]) for label, pattern in TOP_MARKERS}
    plain_words = len(top["Plain answer"].split()) - 2
    if plain_words > PLAIN_ANSWER_MAX_WORDS:
        errors.append(f"Plain answer is {plain_words} words (maximum {PLAIN_ANSWER_MAX_WORDS})")
    if top["The number"] and not re.search(r"(?i)\d|none checked", top["The number"]):
        errors.append('The number has no figure (give one checked number, or "None checked yet: we need ...")')
    if VAGUE_CLOSE_RE.search(top["Do now"]):
        errors.append("Vague no-commit close in Do now (name one move and the result that kills it)")

    forks = [m.group(1).strip() for m in FORK_LINE_RE.finditer(text)]
    if len(forks) > 3:
        errors.append(f"Branch cap exceeded: found {len(forks)} Fork/Goal lines (maximum 3)")
    if expected_premise:
        norm_expected = re.sub(r"\s+", " ", expected_premise.strip().lower())
        if not any(norm_expected in re.sub(r"\s+", " ", f.lower()) for f in forks):
            errors.append("Premise drift: locked premise not preserved verbatim in Fork/Goal line")
    if FAKE_PROB_RE.search(text):
        errors.append("Fake probability detected (use word scales and evidence tags, never invented % odds)")
    if COMPOSITE_SCORE_RE.search(text):
        errors.append("Fake composite score detected (e.g., X/10); use word scales instead")

    links, seen_tags = _check_chain(text, errors, warnings) if resolved_gear == "full" else ([], [])
    close_start = (
        re.compile(r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*)?Distinguishing Test:?(?:\*\*)?\s*:?")
        if resolved_gear == "arena"
        else re.compile(r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*)?Next(?:\s*\([^)]*\))?:?(?:\*\*)?\s*:?")
    )
    next_section = _extract_section(
        text,
        close_start,
        [
            re.compile(r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*)?Receipts:?(?:\*\*)?\s*:?"),
            re.compile(r"(?im)^\s*(?:\*\*)?Play next:?(?:\*\*)?\s*:?"),
        ],
    )
    if next_section and VAGUE_CLOSE_RE.search(next_section):
        has_concrete = bool(
            re.search(
                r"(?i)\b(?:kill rule|threshold|pass signal|date|owner|due|next time we see|kill if)\b",
                next_section,
            )
        )
        if not has_concrete:
            errors.append("Vague no-commit close in Next/Test section (missing concrete test, tripwire, or rule)")

    logic_errors, logic_warnings = whatif_checks.check_logic_consistency(text, top["The number"])
    errors.extend(logic_errors)
    warnings.extend(logic_warnings)
    weakest_link = min(seen_tags, key=lambda t: TAG_RANK[t]) if seen_tags else None
    return {
        "ok": len(errors) == 0,
        "gear": resolved_gear,
        "errors": errors,
        "warnings": warnings,
        "fork_count": len(forks),
        "chain_links": len(links),
        "weakest_link": weakest_link,
    }


def _read_entries(ledger_path: Path) -> list[dict[str, Any]]:
    if not ledger_path.exists():
        return []
    entries: list[dict[str, Any]] = []
    for raw in ledger_path.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if raw:
            entries.append(json.loads(raw))
    return entries


def _append_entry(ledger_path: Path, record: dict[str, Any]) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    with ledger_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")


def _materialize_state(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    forks: dict[str, dict[str, Any]] = {}
    for row in entries:
        rtype = row.get("type", "fork")
        if rtype == "fork":
            forks[row["id"]] = dict(row)
        elif rtype == "intervention" and row.get("fork_id") in forks:
            fid = row["fork_id"]
            forks[fid]["intervened_before_outcome"] = True
            forks[fid]["intervention"] = row.get("intervention", "")
            forks[fid]["intervened_at"] = row.get("at", "")
        elif rtype == "score":
            fid = row["fork_id"]
            if fid in forks:
                cur = forks[fid]
                # Preserve censoring immutably across replayed score records.
                if cur.get("outcome") == "prevented":
                    cur["testable"] = False
                    if row.get("intervention") and not cur.get("intervention"):
                        cur["intervention"] = row["intervention"]
                    continue
                prior_intervened = bool(cur.get("intervened_before_outcome"))
                cur["outcome"] = row["outcome"]
                cur["lesson"] = row.get("lesson", "")
                cur["scored_at"] = row.get("scored_at", "")
                cur["scored_by"] = row.get("scored_by", "hand")
                if "happened" in row:
                    cur["happened"] = row["happened"]
                else:
                    cur.pop("happened", None)
                if "testable" in row:
                    cur["testable"] = row["testable"]
                if row.get("intervention"):
                    cur["intervention"] = row["intervention"]
                if prior_intervened or row.get("intervened_before_outcome"):
                    cur["intervened_before_outcome"] = True
        elif rtype == "notice" and row["fork_id"] in forks:
            forks[row["fork_id"]].setdefault("notices", []).append(row["key"])
    return forks


def _require_probe_mode(probe_mode: str) -> str | None:
    if probe_mode == "unsandboxed" and os.environ.get(UNSANDBOXED_ENV) != "1":
        return (
            f"Refused: unsandboxed probe mode requires environment variable {UNSANDBOXED_ENV}=1 "
            "set explicitly by a human operator."
        )
    return None


def _check_sandbox_capabilities() -> tuple[bool, str]:
    for tool in ("bwrap", "prlimit", "sh"):
        if shutil.which(tool) is None:
            return False, f"sandbox unavailable: {tool} missing (read-only isolation required)"
    try:
        probe = subprocess.run([*SANDBOX, "true"], text=True, capture_output=True, timeout=5, check=False)
    except (subprocess.TimeoutExpired, OSError) as exc:
        return False, f"sandbox unavailable: isolation check failed ({exc})"
    if probe.returncode != 0 or probe.stderr.startswith("bwrap:"):
        detail = (probe.stderr.strip() or "namespace setup failed")[:160]
        return False, f"sandbox unavailable: {detail}"
    return True, ""


def _evaluate_probe(item: dict[str, Any], timeout_sec: int, probe_mode: str = "sandbox") -> dict[str, Any]:
    cmd = item.get("probe_cmd")
    op = item.get("probe_op")
    threshold = item.get("probe_threshold")
    base = {
        "id": item["id"],
        "domain": item.get("domain", "general"),
        "premise": item.get("premise", ""),
        "sign": item.get("sign", ""),
        "owner": item.get("owner", ""),
        "move": item.get("move", ""),
        "probe_op": op,
        "probe_threshold": threshold,
    }
    if probe_mode == "sandbox":
        ok, reason = _check_sandbox_capabilities()
        if not ok:
            return {**base, "probe_status": "SANDBOX_UNAVAILABLE", "observed": None, "detail": reason}
        argv = [*SANDBOX, cmd]
    else:
        deny = _require_probe_mode(probe_mode)
        if deny:
            return {**base, "probe_status": "SANDBOX_UNAVAILABLE", "observed": None, "detail": deny}
        print(
            f"WARNING: Running probe UNSANDBOXED for {item['id']} "
            "(no filesystem, network, or memory isolation).",
            file=sys.stderr,
        )
        argv = ["sh", "-c", cmd]
    try:
        proc = subprocess.run(argv, text=True, capture_output=True, timeout=timeout_sec, check=False)
    except subprocess.TimeoutExpired:
        return {**base, "probe_status": "PROBE_ERROR", "observed": None, "detail": f"Timed out after {timeout_sec}s"}
    except Exception as exc:  # noqa: BLE001
        return {**base, "probe_status": "PROBE_ERROR", "observed": None, "detail": str(exc)}

    stdout = proc.stdout.strip()
    if probe_mode == "sandbox" and proc.stderr.startswith("bwrap:"):
        return {**base, "probe_status": "SANDBOX_UNAVAILABLE", "observed": None, "detail": f"sandbox unavailable: {proc.stderr.strip()[:160]}"}
    if op == "exit_nonzero":
        tripped = proc.returncode != 0
        return {
            **base,
            "probe_status": "TRIPPED" if tripped else "CLEAR",
            "observed": proc.returncode,
            "detail": stdout[:200],
        }
    if proc.returncode != 0:
        return {
            **base,
            "probe_status": "PROBE_ERROR",
            "observed": None,
            "detail": f"exit={proc.returncode} stderr={proc.stderr.strip()[:160]}",
        }
    if op == "contains":
        needle = str(threshold or "")
        tripped = needle in stdout
        return {**base, "probe_status": "TRIPPED" if tripped else "CLEAR", "observed": stdout[:200], "detail": f"contains({needle!r})={tripped}"}
    if op in NUMERIC_OPS:
        matches = re.findall(r"-?\d+(?:\.\d+)?", stdout)
        if not matches:
            return {**base, "probe_status": "PROBE_ERROR", "observed": stdout[:120], "detail": "Probe stdout contained no parseable number"}
        try:
            obs_val = float(matches[-1])
            thr_val = float(threshold)
        except (TypeError, ValueError) as exc:
            return {**base, "probe_status": "PROBE_ERROR", "observed": stdout[:120], "detail": str(exc)}
        tripped = NUMERIC_OPS[op](obs_val, thr_val)
        return {**base, "probe_status": "TRIPPED" if tripped else "CLEAR", "observed": obs_val, "detail": f"{obs_val} {op} {thr_val} -> {tripped}"}
    return {**base, "probe_status": "PROBE_ERROR", "observed": stdout[:120], "detail": f"Unknown probe_op {op!r}"}


def _iso_date(value: str) -> str:
    try:
        return dt.date.fromisoformat(value.strip()).isoformat()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{value!r} is not a real YYYY-MM-DD date") from exc


def _odds(value: str) -> int:
    if not value.isdigit() or not 1 <= int(value) <= 99 or int(value) == 50:
        raise argparse.ArgumentTypeError("odds are a whole number from 1 to 99, and not 50 (pick a side)")
    return int(value)


def _heartbeat_path(ledger_path: Path) -> Path:
    return ledger_path.with_name(ledger_path.name + ".last-settle.json")


def _checker_is_live(ledger_path: Path) -> bool:
    path = _heartbeat_path(ledger_path)
    if not path.exists():
        return False
    at = dt.datetime.strptime(json.loads(path.read_text(encoding="utf-8"))["at"], "%Y-%m-%dT%H:%M:%SZ")
    age = dt.datetime.now(dt.timezone.utc) - at.replace(tzinfo=dt.timezone.utc)
    return age <= dt.timedelta(hours=HEARTBEAT_MAX_AGE_HOURS)


def cmd_check(args: argparse.Namespace) -> int:
    text = Path(args.file).read_text(encoding="utf-8") if args.file else sys.stdin.read()
    report = lint_output(text, expected_premise=args.premise, gear=args.gear)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        status = "PASS" if report["ok"] else "FAIL"
        print(
            f"what-if check [{report['gear']}]: {status} "
            f"(forks={report['fork_count']}, links={report['chain_links']}, weakest={report['weakest_link']})"
        )
        for err in report["errors"]:
            print(f"  ERROR: {err}")
        for warn in report["warnings"]:
            print(f"  WARN:  {warn}")
    return 0 if report["ok"] else 1


def cmd_log(args: argparse.Namespace) -> int:
    deny = _require_probe_mode(args.probe_mode)
    if deny:
        print(deny, file=sys.stderr)
        return 2
    if args.probe_cmd and not args.probe_op:
        print("Error: --probe-op is required when --probe-cmd is set", file=sys.stderr)
        return 2
    if args.probe_op and args.probe_op != "exit_nonzero" and args.probe_threshold is None:
        print(f"Error: --probe-threshold is required for --probe-op {args.probe_op}", file=sys.stderr)
        return 2
    if args.odds is None and args.kind != "past":
        print("Error: --odds is required (private chance, 1-99, that the sign shows up by the due date)", file=sys.stderr)
        return 2

    ledger_path = Path(args.ledger).expanduser()
    manual_settle = False
    if not _checker_is_live(ledger_path):
        if not args.allow_manual_settle:
            print(
                f"Refused: no `settle` run for {ledger_path} in {HEARTBEAT_MAX_AGE_HOURS}h, so nobody would check this. "
                "Put the sign, date and owner in the answer instead.",
                file=sys.stderr,
            )
            return 3
        manual_settle = True
        print(
            f"Note: manual settle mode enabled for {ledger_path} "
            "(no recent `settle` heartbeat; run `settle` or `due --probe` on a schedule or by hand).",
            file=sys.stderr,
        )
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fid = f"wf-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6]}"
    record: dict[str, Any] = {
        "type": "fork",
        "id": fid,
        "created_at": now,
        "domain": args.domain.strip().lower(),
        "kind": args.kind,
        "premise": args.premise.strip(),
        "verdict": args.verdict.strip(),
        "flip_point": args.flip_point.strip(),
        "sign": args.sign.strip(),
        "due_date": args.due_date.strip(),
        "owner": args.owner.strip(),
        "move": args.move.strip(),
        "weakest_link": args.weakest_link,
        "outcome": "open",
    }
    if manual_settle:
        record["manual_settle"] = True
    if args.probe_cmd:
        record["probe_cmd"] = args.probe_cmd
        record["probe_op"] = args.probe_op
        record["probe_threshold"] = args.probe_threshold
        baseline = _evaluate_probe(record, timeout_sec=args.probe_timeout, probe_mode=args.probe_mode)
        if baseline["probe_status"] == "TRIPPED":
            print(
                f"Refused: the sign is already showing ({baseline['detail']}). That is today's state, not a forecast. "
                "Act on it now, or log a change you expect.",
                file=sys.stderr,
            )
            return 3
        if baseline["probe_status"] != "CLEAR":
            print(f"Refused: the probe does not work ({baseline['detail']})", file=sys.stderr)
            return 3
        record["baseline"] = baseline["observed"]
    if args.odds is not None:
        record["odds"] = args.odds

    _append_entry(ledger_path, record)
    if args.json:
        print(json.dumps(record, indent=2))
    else:
        probe_note = f" + live probe ({args.probe_op} {args.probe_threshold})" if args.probe_cmd else ""
        print(f"Logged {fid} ({record['kind']}, due {record['due_date']}{probe_note}) -> {ledger_path}")
    return 0


def _settle_one(item: dict[str, Any], today: str, timeout_sec: int, probe_mode: str = "sandbox") -> dict[str, Any]:
    """Decide one open entry. `happened` is set only when code may score it; `reason` is set when a person must act."""
    probe = _evaluate_probe(item, timeout_sec, probe_mode=probe_mode) if item.get("probe_cmd") else None
    status = probe["probe_status"] if probe else "NO_PROBE"
    out = {
        "id": item["id"], "status": status, "detail": probe["detail"] if probe else "", "happened": None, "reason": None,
    }
    due = item["due_date"]
    try:
        dt.date.fromisoformat(due)
    except ValueError:
        return {**out, "reason": "score", "detail": f"due date {due!r} is not a date"}
    is_bet = "odds" in item
    if status == "TRIPPED":
        if is_bet and today > due:
            return {**out, "reason": "score"}
        return {**out, "reason": "sign", "happened": True if is_bet else None}
    if status == "CLEAR" and is_bet and today == due:
        return {**out, "happened": False}
    if today >= due:
        return {**out, "reason": "score"}
    if status in ("PROBE_ERROR", "SANDBOX_UNAVAILABLE"):
        return {**out, "reason": "broken"}
    return out


def _notice(item: dict[str, Any], res: dict[str, Any]) -> str:
    head = {
        "sign": "What-if alarm: the sign is showing.",
        "score": "What-if bet is due and code cannot score it. A person must.",
        "broken": "What-if alarm is broken: its probe gives no reading.",
    }[res["reason"]]
    text = (
        f"{head} About: {item['premise']}. Sign: {item['sign']}. Reading: {res['detail'] or 'none'}. "
        f"Due: {item['due_date']}. Named owner: {item['owner']}. Planned move: {item['move']}"
    )
    if res["reason"] == "score":
        text += f" Score it: whatif_ledger.py score --id {item['id']} --outcome right|wrong|too-early|prevented"
    return text[:1800]


def cmd_settle(args: argparse.Namespace) -> int:
    deny = _require_probe_mode(args.probe_mode)
    if deny:
        print(deny, file=sys.stderr)
        return 2
    ledger_path = Path(args.ledger).expanduser()
    today = args.as_of or dt.date.today().isoformat()
    results: list[dict[str, Any]] = []
    failed_notices = 0
    for item in _materialize_state(_read_entries(ledger_path)).values():
        if item.get("outcome", "open") != "open":
            continue
        res = _settle_one(item, today, args.probe_timeout, probe_mode=args.probe_mode)
        # Tell the person first: if that fails the bet stays open, and tomorrow's run tries again.
        key = f"{item['id'].replace('wf-', 'whatif-', 1)}-{res['reason']}"
        if res["reason"] and args.notify_cmd and key not in item.get("notices", []):
            sent = subprocess.run(
                [*shlex.split(args.notify_cmd), key, _notice(item, res)], text=True, capture_output=True, check=False,
            )
            res["notified"] = sent.returncode == 0
            if sent.returncode != 0:
                failed_notices += 1
                print(f"NOTICE FAILED {key}: {(sent.stderr or sent.stdout).strip()[:300]}", file=sys.stderr)
                results.append(res)
                continue
            stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            _append_entry(ledger_path, {"type": "notice", "fork_id": item["id"], "key": key, "sent_at": stamp})
        if res["happened"] is not None:
            _append_entry(ledger_path, {
                "type": "score", "fork_id": item["id"], "scored_by": "code",
                "outcome": "right" if (item["odds"] > 50) == res["happened"] else "wrong",
                "lesson": f"sign {'showed' if res['happened'] else 'did not show'} by {item['due_date']}: {res['detail']}",
                "scored_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            })
        results.append(res)

    heartbeat = _heartbeat_path(ledger_path)
    heartbeat.parent.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    heartbeat.write_text(json.dumps({"at": stamp, "open_checked": len(results)}) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps({"as_of": today, "results": results}, indent=2))
    else:
        scored = sum(r["happened"] is not None for r in results)
        people = sum(r["reason"] is not None for r in results)
        print(f"what-if settle {today}: {len(results)} open checked, {scored} scored by code, {people} need a person")
        for r in results:
            print(f"  {r['id']} {r['status']} reason={r['reason']} happened={r['happened']} {r['detail']}")
    return 1 if failed_notices else 0


def _brier(item: dict[str, Any]) -> float:
    """Squared miss of the private odds: 0 is perfect, 0.25 is a coin flip, 1 is sure and wrong."""
    if isinstance(item.get("happened"), bool):
        happened = item["happened"]
    else:
        happened = (item["outcome"] == "right") == (item["odds"] > 50)
    return (item["odds"] / 100 - happened) ** 2


def _build_calibration(forks: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    calibration: dict[str, dict[str, Any]] = {}
    for item in forks.values():
        outcome = item.get("outcome", "open")
        if outcome not in ("right", "wrong", "too-early", "prevented"):
            continue
        dom = item.get("domain", "general")
        bucket = calibration.setdefault(
            dom,
            {
                "right": 0, "wrong": 0, "too_early": 0, "prevented": 0,
                "resolved": 0, "prevented_rate": None, "hit_rate": None,
                "odds_miss": None, "worst_case_odds_miss": None,
                "downgrade_confidence": False, "misses": [], "worst_misses": [],
            },
        )
        if outcome == "prevented" or item.get("intervened_before_outcome"):
            bucket["prevented"] += 1
            if "odds" in item:
                bucket["worst_misses"].append(_brier({"odds": item["odds"], "outcome": "wrong"}))
            continue
        key = "too_early" if outcome == "too-early" else outcome
        bucket[key] += 1
        if "odds" in item and outcome != "too-early":
            miss = _brier(item)
            bucket["misses"].append(miss)
            bucket["worst_misses"].append(miss)

    for bucket in calibration.values():
        misses = bucket.pop("misses")
        worst_misses = bucket.pop("worst_misses")
        resolved = bucket["right"] + bucket["wrong"]
        bucket["resolved"] = resolved
        bucket["odds_miss"] = round(sum(misses) / len(misses), 3) if misses else None
        bucket["worst_case_odds_miss"] = round(sum(worst_misses) / len(worst_misses), 3) if worst_misses else None
        denom = resolved + bucket["prevented"]
        bucket["prevented_rate"] = round(bucket["prevented"] / denom, 3) if denom > 0 else None
        if resolved > 0:
            rate = round(bucket["right"] / resolved, 3)
            bucket["hit_rate"] = rate
            bucket["downgrade_confidence"] = resolved >= 3 and rate < 0.5
        else:
            bucket["hit_rate"] = None
            bucket["downgrade_confidence"] = False
    return calibration


def _format_calibration_line(dom: str, cal: dict[str, Any]) -> str | None:
    resolved = cal["resolved"]
    prevented = cal["prevented"]
    if not resolved and not prevented:
        return None
    flag = " [DOWNGRADE CONFIDENCE]" if cal["downgrade_confidence"] else ""
    miss = (
        f", odds miss {cal['odds_miss']} (0.25 = coin flip)"
        if cal["odds_miss"] is not None
        else ""
    )
    prev_note = ""
    if prevented > 0:
        prev_note = f", {prevented} prevented"
        if cal["worst_case_odds_miss"] is not None:
            prev_note += f", worst-case odds miss {cal['worst_case_odds_miss']}"
    if resolved:
        return f"  Calibration [{dom}]: {cal['right']}/{resolved} right ({int(cal['hit_rate']*100)}%){miss}{prev_note}{flag}"
    return f"  Calibration [{dom}]: 0/0 right (no testable resolved){prev_note}{flag}"


def cmd_due(args: argparse.Namespace) -> int:
    deny = _require_probe_mode(args.probe_mode)
    if deny:
        print(deny, file=sys.stderr)
        return 2
    ledger_path = Path(args.ledger).expanduser()
    as_of = args.as_of or dt.date.today().isoformat()
    forks = _materialize_state(_read_entries(ledger_path))

    due: list[dict[str, Any]] = []
    upcoming: list[dict[str, Any]] = []
    probes: list[dict[str, Any]] = []
    tripped: list[dict[str, Any]] = []
    for item in forks.values():
        if item.get("outcome", "open") != "open":
            continue
        if args.probe and item.get("probe_cmd"):
            res = _evaluate_probe(item, timeout_sec=args.probe_timeout, probe_mode=args.probe_mode)
            probes.append(res)
            if res["probe_status"] == "TRIPPED":
                tripped.append(res)
        if item.get("due_date", "9999-99-99") <= as_of:
            due.append(item)
        else:
            upcoming.append(item)

    calibration = _build_calibration(forks)
    due.sort(key=lambda x: x.get("due_date", ""))
    upcoming.sort(key=lambda x: x.get("due_date", ""))
    payload = {
        "as_of": as_of,
        "ledger": str(ledger_path),
        "due": due,
        "upcoming": upcoming,
        "probes": probes,
        "tripped": tripped,
        "calibration": calibration,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        probe_summary = f", {len(tripped)}/{len(probes)} live probes TRIPPED" if args.probe else ""
        print(f"What-If Radar Ledger (as of {as_of}): {len(due)} due, {len(upcoming)} upcoming{probe_summary}")
        for p in probes:
            print(f"  [{p['probe_status']}] {p['id']} ({p['domain']}): {p['premise']} | {p['detail']}")
            if p["probe_status"] == "TRIPPED":
                print(f"    PRE-WRITTEN MOVE (owner: {p['owner']}): {p['move']}")
        for item in due:
            print(f"  [DUE {item['due_date']}] {item['id']} ({item['domain']}/{item['kind']}): {item['premise']}")
            print(f"    Sign: {item['sign']} | Owner: {item['owner']} | Move: {item['move']}")
        for dom, cal in sorted(calibration.items()):
            line = _format_calibration_line(dom, cal)
            if line:
                print(line)
    return 0


def cmd_intervene(args: argparse.Namespace) -> int:
    intervention = args.intervention.strip()
    if not intervention:
        print("Error: --intervention must be non-empty text describing what materially changed", file=sys.stderr)
        return 2
    ledger_path = Path(args.ledger).expanduser()
    forks = _materialize_state(_read_entries(ledger_path))
    if args.id not in forks:
        print(f"Error: fork id '{args.id}' not found in {ledger_path}", file=sys.stderr)
        return 1
    if forks[args.id].get("outcome", "open") != "open":
        print(f"Error: fork '{args.id}' is already scored; log interventions before outcome is known", file=sys.stderr)
        return 2
    record = {
        "type": "intervention",
        "fork_id": args.id,
        "intervention": intervention,
        "at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    _append_entry(ledger_path, record)
    if args.json:
        print(json.dumps(record, indent=2))
    else:
        print(f"Logged intervention on {args.id}: {intervention}")
    return 0


def cmd_score(args: argparse.Namespace) -> int:
    ledger_path = Path(args.ledger).expanduser()
    forks = _materialize_state(_read_entries(ledger_path))
    if args.id not in forks:
        print(f"Error: fork id '{args.id}' not found in {ledger_path}", file=sys.stderr)
        return 1
    item = forks[args.id]
    if item.get("outcome") == "prevented":
        print(f"Error: fork '{args.id}' is censored as prevented and cannot be rescored", file=sys.stderr)
        return 2
    if item.get("intervened_before_outcome") and item.get("outcome", "open") != "open":
        print(f"Error: fork '{args.id}' was censored by intervention and already scored; cannot rescore", file=sys.stderr)
        return 2
    happened: bool | None = None
    if args.happened is not None:
        if "odds" not in item:
            print(
                f"Error: --happened requires odds on fork '{args.id}'; use --outcome right|wrong|too-early|prevented",
                file=sys.stderr,
            )
            return 2
        happened = args.happened == "yes"
        outcome = "right" if (item["odds"] > 50) == happened else "wrong"
    else:
        outcome = args.outcome

    intervention = (args.intervention or "").strip()
    if outcome == "prevented" and not intervention:
        print("Error: --outcome prevented requires non-empty --intervention", file=sys.stderr)
        return 2

    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    record: dict[str, Any] = {
        "type": "score",
        "fork_id": args.id,
        "outcome": outcome,
        "lesson": args.lesson.strip(),
        "scored_at": now,
        "scored_by": "hand",
    }
    if happened is not None:
        record["happened"] = happened
    prior_intervened = bool(item.get("intervened_before_outcome"))
    if outcome == "prevented":
        record["testable"] = False
        record["intervention"] = intervention
        record["intervened_before_outcome"] = prior_intervened
    elif prior_intervened:
        record["intervened_before_outcome"] = True
        record["intervention"] = intervention or item.get("intervention", "")
    _append_entry(ledger_path, record)
    if args.json:
        print(json.dumps(record, indent=2))
    else:
        note = f" (happened={args.happened})" if args.happened is not None else ""
        print(f"Scored {args.id} as {outcome}{note}: {record['lesson']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="what-if v2.3 answer linter and alarm ledger")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_check = sub.add_parser("check", help="Lint a what-if response for epistemic hygiene")
    p_check.add_argument("--file", help="Path to markdown response (defaults to stdin)")
    p_check.add_argument("--premise", help="Expected locked premise text")
    p_check.add_argument("--gear", default="auto", choices=("auto", "spark", "full", "arena"))
    p_check.add_argument("--json", action="store_true", help="Emit JSON output")
    p_check.set_defaults(func=cmd_check)

    p_log = sub.add_parser("log", help="Log an armed tripwire, test, or live radar probe")
    p_log.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    p_log.add_argument("--domain", required=True, help="Short domain label (e.g. ops, deals, code, finance)")
    p_log.add_argument("--kind", required=True, choices=("move", "shock", "past", "backsolve"))
    p_log.add_argument("--premise", required=True)
    p_log.add_argument("--verdict", required=True)
    p_log.add_argument("--flip-point", required=True)
    p_log.add_argument("--sign", required=True, help="Observable tripwire sign or test pass signal")
    p_log.add_argument("--due-date", required=True, type=_iso_date, help="YYYY-MM-DD check date")
    p_log.add_argument("--owner", required=True)
    p_log.add_argument("--move", required=True, help="Pre-written shield, test action, or future rule")
    p_log.add_argument("--weakest-link", required=True, choices=VALID_TAGS)
    p_log.add_argument("--probe-cmd", help="Optional read-only shell command returning live metric or status")
    p_log.add_argument("--probe-op", choices=PROBE_OPS, help="Comparison operator for --probe-cmd")
    p_log.add_argument("--probe-threshold", help="Threshold or substring for --probe-op")
    p_log.add_argument("--odds", type=_odds, help="Private chance (1-99, not 50) that the sign shows by the due date")
    p_log.add_argument("--probe-timeout", type=int, default=10)
    p_log.add_argument("--probe-mode", default="sandbox", choices=PROBE_MODES)
    p_log.add_argument("--allow-manual-settle", action="store_true", help="Allow logging without a recent settle heartbeat")
    p_log.add_argument("--json", action="store_true")
    p_log.set_defaults(func=cmd_log)

    p_due = sub.add_parser("due", help="Show due tripwires, run live probes, and show domain calibration")
    p_due.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    p_due.add_argument("--as-of", type=_iso_date, help="Override YYYY-MM-DD reference date")
    p_due.add_argument("--probe", action="store_true", help="Execute read-only probe commands on open entries")
    p_due.add_argument("--probe-timeout", type=int, default=10, help="Per-probe timeout seconds (default 10)")
    p_due.add_argument("--probe-mode", default="sandbox", choices=PROBE_MODES)
    p_due.add_argument("--json", action="store_true")
    p_due.set_defaults(func=cmd_due)

    p_settle = sub.add_parser("settle", help="Daily job: read probes, score due bets, tell a person when a sign shows")
    p_settle.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    p_settle.add_argument("--as-of", type=_iso_date, help="Override YYYY-MM-DD reference date")
    p_settle.add_argument("--probe-timeout", type=int, default=60, help="Seconds; a busy box can need over 10")
    p_settle.add_argument("--probe-mode", default="sandbox", choices=PROBE_MODES)
    p_settle.add_argument("--notify-cmd", help="Command that receives two extra arguments: a stable key and the text")
    p_settle.add_argument("--json", action="store_true")
    p_settle.set_defaults(func=cmd_settle)

    p_int = sub.add_parser("intervene", help="Log a material intervention before a fork outcome is known")
    p_int.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    p_int.add_argument("--id", required=True)
    p_int.add_argument("--intervention", required=True, help="What materially changed before outcome")
    p_int.add_argument("--json", action="store_true")
    p_int.set_defaults(func=cmd_intervene)

    p_score = sub.add_parser("score", help="Grade a logged fork prediction")
    p_score.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    p_score.add_argument("--id", required=True)
    score_choice = p_score.add_mutually_exclusive_group(required=True)
    score_choice.add_argument("--outcome", choices=("right", "wrong", "too-early", "prevented"))
    score_choice.add_argument(
        "--happened",
        choices=("yes", "no"),
        help="Whether the sign happened (yes|no); computes right/wrong from odds",
    )
    p_score.add_argument("--intervention", help="Required non-empty reason when --outcome prevented")
    p_score.add_argument("--lesson", default="")
    p_score.add_argument("--json", action="store_true")
    p_score.set_defaults(func=cmd_score)

    return parser


def main() -> int:
    args = build_parser().parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
