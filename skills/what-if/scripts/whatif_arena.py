#!/usr/bin/env python3
"""what-if v2.3 Blind Fork Arena runner.

Runs two independent model lanes blindly in parallel on the exact same pinned facts:
  - Lane A (Breakthrough Bull): strongest grounded world where the move/goal succeeds 10x.
  - Lane B (Ruthless Counter-Player): strongest grounded world where rivals/reality defeat or trap it.

Zero external dependencies (Python stdlib only). Never lets either lane see the other's model or output.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

SUPPORTED_LANES = ("codex", "claude", "claude-sonnet", "gemini", "muse", "custom")
MODEL_ENV_VARS = {
    "codex": "WHATIF_CODEX_MODEL",
    "claude": "WHATIF_CLAUDE_MODEL",
    "claude-sonnet": "WHATIF_CLAUDE_MODEL",
    "gemini": "WHATIF_GEMINI_MODEL",
    "muse": "WHATIF_MUSE_MODEL",
}
MAX_STREAM_BYTES = 64 * 1024
MAX_CAPTURE_BYTES = MAX_STREAM_BYTES


def _truncate_utf8(text: str, limit: int = MAX_STREAM_BYTES, force: bool = False) -> str:
    raw = text.encode("utf-8", errors="replace")
    if not force and len(raw) <= limit:
        return text
    marker = f"\n[truncated at {limit // 1024} KiB]"
    marker_bytes = marker.encode("utf-8")
    if limit <= len(marker_bytes):
        return marker_bytes[: max(0, limit)].decode("utf-8", errors="ignore")
    budget = limit - len(marker_bytes)
    clipped = raw[:budget].decode("utf-8", errors="ignore")
    return clipped + marker


def _drain_stream(stream: Any, limit: int, holder: dict[str, Any]) -> None:
    buf = bytearray()
    cap = limit + 1
    truncated = False
    try:
        while True:
            chunk = stream.read(8192)
            if not chunk:
                break
            if len(buf) < cap:
                need = cap - len(buf)
                buf.extend(chunk[:need])
                if len(chunk) > need:
                    truncated = True
            else:
                truncated = True
    except (OSError, ValueError):
        pass
    finally:
        try:
            stream.close()
        except (OSError, ValueError):
            pass
    holder["data"] = bytes(buf)
    holder["truncated"] = truncated


def _feed_stdin(stream: Any, data: bytes) -> None:
    try:
        if data:
            stream.write(data)
            stream.flush()
    except (OSError, ValueError):
        pass
    finally:
        try:
            stream.close()
        except (OSError, ValueError):
            pass


def _join_with_grace(threads: list[threading.Thread], grace_sec: float = 0.35) -> None:
    """Join daemon worker threads under one shared monotonic deadline."""
    grace_end = time.monotonic() + grace_sec
    for th in threads:
        if th.is_alive():
            th.join(timeout=max(0.0, grace_end - time.monotonic()))


def _kill_proc_tree(proc: subprocess.Popen[bytes]) -> None:
    if os.name != "nt":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except OSError:
                pass
    else:
        try:
            proc.kill()
        except OSError:
            pass
    # Do not call stream.close() from the main thread: BufferedReader.close()
    # blocks on the lock held by a daemon drain thread waiting on EOF from a
    # detached grandchild holding the pipe open. Daemon threads close streams
    # in their own finally blocks once EOF arrives or the process exits.


def _decode_bounded(data: bytes, truncated: bool, limit: int = MAX_STREAM_BYTES) -> str:
    text = data.decode("utf-8", errors="replace")
    if truncated:
        return _truncate_utf8(text.lstrip(), limit=limit, force=True)
    return _truncate_utf8(text.strip(), limit=limit)


def _resolve_model(lane: str, explicit: str | None) -> str | None:
    if explicit and explicit.strip():
        return explicit.strip()
    env_var = MODEL_ENV_VARS.get(lane)
    if env_var and os.environ.get(env_var, "").strip():
        return os.environ[env_var].strip()
    if lane == "claude-sonnet":
        return "sonnet"
    return None


def _parse_custom_argv(raw: str | None, side: str) -> list[str]:
    if not raw:
        raise ValueError(f"--{side}-argv is required when --{side} custom is selected (JSON array of strings)")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"--{side}-argv must be valid JSON array of strings: {exc}") from exc
    if not isinstance(parsed, list) or not parsed or not all(isinstance(x, str) and x for x in parsed):
        raise ValueError(f"--{side}-argv must be a non-empty JSON array of non-empty strings")
    return parsed


def build_bull_prompt(facts: str, premise: str, mode: str) -> str:
    subject_label = "Target Goal (Reverse Backsolve)" if mode == "backsolve" else "Locked Fork Premise"
    return f"""You are Lane A: **Breakthrough Bull** in a blind What-If v2.3 Arena.
Another independent analyst is arguing the opposite side on the EXACT same facts. You cannot see their work.

RULES:
- Use ONLY the Pinned Base World facts below. NEVER invent baseline salaries, prices, rates, `%` odds, or `X/10` scores.
- Tag every causal step with `[counted]`, `[read]`, `[reasoned]`, or `[guess]`. Stop after 2 `[guess]` links in a row.
- Write in plain, active English (under 250 words).
- Open with the answer-first 3-line top:
  **Plain answer:** <2-3 short everyday sentences.>
  **The number:** <One checked number and its source, or None checked yet: we need ...>
  **Do now:** <One move, who, and the result that kills it.>

PINNED BASE WORLD:
{facts.strip()}

{subject_label}:
{premise.strip()}

YOUR MISSION:
1. Build the strongest grounded world where this succeeds massively or unlocks an advantage rivals cannot easily copy.
2. Name the exact mechanism (why it works) and how it survives a smart competitor's Turn-2 counter-move.
3. State the **1–2 conditions** that MUST be true for your Bull case to win, plus the cheapest observation proving it.
"""


def build_adversary_prompt(facts: str, premise: str, mode: str) -> str:
    subject_label = "Target Goal (Reverse Backsolve)" if mode == "backsolve" else "Locked Fork Premise"
    return f"""You are Lane B: **Ruthless Counter-Player** in a blind What-If v2.3 Arena.
Another independent analyst is arguing the optimistic case on the EXACT same facts. You cannot see their work.

RULES:
- Use ONLY the Pinned Base World facts below. NEVER invent baseline salaries, prices, rates, `%` odds, or `X/10` scores.
- Tag every causal step with `[counted]`, `[read]`, `[reasoned]`, or `[guess]`. Stop after 2 `[guess]` links in a row.
- Write in plain, active English (under 250 words).
- Open with the answer-first 3-line top:
  **Plain answer:** <2-3 short everyday sentences.>
  **The number:** <One checked number and its source, or None checked yet: we need ...>
  **Do now:** <One move, who, and the result that kills it.>

PINNED BASE WORLD:
{facts.strip()}

{subject_label}:
{premise.strip()}

YOUR MISSION:
1. Play the smartest competitor, counterparty, regulator, clerk, or system bottleneck in this world.
2. Build the strongest grounded world where this fails, triggers a Turn-2 counter-move, or hits a fatal hidden trap.
3. State the **exact 1–2 observations** that would prove your Counter-Player case right and force a stop/pivot.
"""


def format_arena_output(
    premise: str,
    facts: str,
    mode: str,
    bull_res: dict[str, Any],
    adv_res: dict[str, Any],
    out_dir: str | None = None,
) -> str:
    subject_label = "Goal" if mode == "backsolve" else "Fork"
    lanes_note = (
        f"Bull ({bull_res['lane']}, exit={bull_res['exit_code']}) vs. "
        f"Adversary ({adv_res['lane']}, exit={adv_res['exit_code']}), blind on identical pinned facts."
    )
    if out_dir:
        lanes_note += f" Saved: {out_dir}/bull.md, {out_dir}/adversary.md."
    return "\n".join([
        "### What If (Arena)",
        "",
        "**Plain answer:** Synthesize the decision and what the two blind lanes could not agree on.",
        "**The number:** None checked yet: pick the one checked figure from the pinned facts.",
        "**Do now:** Run the distinguishing test below; stop if the kill result hits.",
        "**Play next:** `zoom` | `stack <X>` | `backsolve <goal>` | `arm`",
        "",
        "---",
        "",
        "**Receipts:**",
        "",
        f"**{subject_label}:** {premise.strip()}",
        f"**Pinned Base World:** {facts.strip()}",
        "**Lane A (Breakthrough Bull):**",
        bull_res["output"],
        "",
        "**Lane B (Ruthless Counter-Player):**",
        adv_res["output"],
        "",
        "**Collision Point:** Fill with the 1-2 exact factual disagreements between Lane A and Lane B.",
        "**Distinguishing Test:** Fill with smallest reversible test, Cost, Pass signal, and Kill rule.",
        f"**Lanes:** {lanes_note}",
    ])


def _build_lane_command(
    lane: str,
    model: str | None,
    custom_argv: list[str] | None,
    out_file: Path,
    prompt_file: Path,
    workdir: str,
) -> tuple[list[str], bool, bool]:
    """Return (argv, pass_stdin, read_out_file)."""
    if lane == "codex":
        cmd = [
            "codex", "exec",
            *(["--model", model] if model else []),
            "--sandbox", "read-only",
            "--skip-git-repo-check",
            "--ephemeral",
            "--output-last-message", str(out_file),
            "-",
        ]
        return cmd, True, True
    if lane in ("claude", "claude-sonnet"):
        cmd = [
            "claude", "-p",
            *(["--model", model] if model else []),
            "--disallowedTools", "Agent,mcp__*",
            "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--no-session-persistence",
            "--tools", "", "--allowedTools", "",
        ]
        return cmd, True, False
    if lane == "gemini":
        cmd = ["gemini", *(["-m", model] if model else [])]
        return cmd, True, False
    if lane == "muse":
        cmd = [
            "muse", "exec",
            *(["--model", model] if model else []),
            "--prompt-file", str(prompt_file),
            "--workspace", workdir,
            "--disable-write", "--disable-shell", "--disable-web-tools",
            "--disable-request-user-input", "--no-foreign-personal-context",
            "--disable-reminders", "--disable-sandbox", "--disable-approval",
            "--max-model-steps", "4",
        ]
        return cmd, False, False
    if lane == "custom" and custom_argv:
        return list(custom_argv), True, False
    raise ValueError(f"Unsupported lane: {lane}")


def _run_lane(
    lane: str,
    prompt: str,
    timeout_sec: int,
    workdir: str,
    model: str | None = None,
    custom_argv: list[str] | None = None,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix=f"whatif-arena-{lane}-") as tmp:
        tmp_path = Path(tmp)
        prompt_file = tmp_path / "prompt.md"
        out_file = tmp_path / "out.md"
        prompt_file.write_text(prompt, encoding="utf-8")
        cmd, use_stdin, read_out = _build_lane_command(lane, model, custom_argv, out_file, prompt_file, workdir)
        deadline = time.monotonic() + timeout_sec
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE if use_stdin else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=workdir,
                shell=False,
                start_new_session=(os.name != "nt"),
            )
        except FileNotFoundError as exc:
            return {
                "lane": lane,
                "exit_code": 127,
                "output": "",
                "stderr": _truncate_utf8(f"Executable not found: {exc}"),
            }
        out_holder: dict[str, Any] = {"data": b"", "truncated": False}
        err_holder: dict[str, Any] = {"data": b"", "truncated": False}
        threads = [
            threading.Thread(target=_drain_stream, args=(proc.stdout, MAX_STREAM_BYTES, out_holder), daemon=True),
            threading.Thread(target=_drain_stream, args=(proc.stderr, MAX_STREAM_BYTES, err_holder), daemon=True),
        ]
        if use_stdin and proc.stdin is not None:
            threads.append(
                threading.Thread(target=_feed_stdin, args=(proc.stdin, prompt.encode("utf-8")), daemon=True)
            )
        for th in threads:
            th.start()
        try:
            proc.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            _kill_proc_tree(proc)
            try:
                proc.wait(timeout=0.3)
            except subprocess.TimeoutExpired:
                pass
            _join_with_grace(threads, 0.35)
            return {
                "lane": lane,
                "exit_code": 124,
                "output": "",
                "stderr": _truncate_utf8(f"Timed out after {timeout_sec}s"),
            }
        for th in threads:
            th.join(timeout=max(0.0, deadline - time.monotonic()))
        if any(th.is_alive() for th in threads):
            _kill_proc_tree(proc)
            _join_with_grace(threads, 0.35)
            return {
                "lane": lane,
                "exit_code": 124,
                "output": "",
                "stderr": _truncate_utf8(f"Timed out after {timeout_sec}s"),
            }
        if read_out and out_file.exists():
            with out_file.open("rb") as fh:
                file_bytes = fh.read(MAX_STREAM_BYTES + 2)
            out_text = _decode_bounded(file_bytes[: MAX_STREAM_BYTES + 1], len(file_bytes) > MAX_STREAM_BYTES + 1)
        else:
            out_text = _decode_bounded(out_holder["data"], out_holder["truncated"])
        return {
            "lane": lane,
            "exit_code": proc.returncode,
            "output": out_text,
            "stderr": _decode_bounded(err_holder["data"], err_holder["truncated"]),
        }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="what-if v2.3: run a blind two-model What-If Arena on identical pinned facts"
    )
    parser.add_argument("--facts-file", required=True, help="Path to markdown/text file of pinned base facts")
    parser.add_argument("--premise", required=True, help="Locked fork premise or backsolve goal")
    parser.add_argument("--mode", default="forward", choices=("forward", "backsolve"))
    parser.add_argument("--bull", default="codex", help=f"Lane A model ({', '.join(SUPPORTED_LANES)})")
    parser.add_argument("--adversary", default="claude", help=f"Lane B model ({', '.join(SUPPORTED_LANES)})")
    parser.add_argument("--bull-model", help="Optional explicit model override for Lane A")
    parser.add_argument("--adversary-model", help="Optional explicit model override for Lane B")
    parser.add_argument("--bull-argv", help="JSON argv array for --bull custom (runs with caller privileges)")
    parser.add_argument("--adversary-argv", help="JSON argv array for --adversary custom (runs with caller privileges)")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--workspace", default=None, help="Working directory for lanes (defaults to current directory)")
    parser.add_argument("--out-dir", help="Optional directory to save blind bull.md and adversary.md receipts")
    parser.add_argument("--dry-run", action="store_true", help="Print blind prompts without invoking models")
    parser.add_argument("--mock-json", help='JSON with {"bull":"...","adversary":"..."} for offline testing')
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    workdir = args.workspace if args.workspace is not None else str(Path.cwd())
    custom_argvs: dict[str, list[str] | None] = {"bull": None, "adversary": None}
    for side, lane, raw_argv in (
        ("bull", args.bull, args.bull_argv),
        ("adversary", args.adversary, args.adversary_argv),
    ):
        if lane not in SUPPORTED_LANES:
            choices = ", ".join(SUPPORTED_LANES)
            print(f"Error: unsupported {side} lane {lane!r}. Choose from: {choices}", file=sys.stderr)
            return 2
        if lane == "custom":
            try:
                custom_argvs[side] = _parse_custom_argv(raw_argv, side)
            except ValueError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 2

    bull_model = _resolve_model(args.bull, args.bull_model)
    adv_model = _resolve_model(args.adversary, args.adversary_model)
    facts = Path(args.facts_file).read_text(encoding="utf-8")
    bull_prompt = build_bull_prompt(facts, args.premise, args.mode)
    adv_prompt = build_adversary_prompt(facts, args.premise, args.mode)

    if args.dry_run:
        payload = {
            "mode": args.mode,
            "premise": args.premise,
            "workspace": workdir,
            "bull": {"lane": args.bull, "model": bull_model, "prompt": bull_prompt},
            "adversary": {"lane": args.adversary, "model": adv_model, "prompt": adv_prompt},
        }
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(f"DRY RUN READY: bull={args.bull} vs adversary={args.adversary}")
        return 0

    if args.mock_json:
        mocks = json.loads(args.mock_json)
        bull_res = {"lane": args.bull, "exit_code": 0, "output": _truncate_utf8(mocks["bull"]), "stderr": ""}
        adv_res = {"lane": args.adversary, "exit_code": 0, "output": _truncate_utf8(mocks["adversary"]), "stderr": ""}
    else:
        print(
            f"Privacy notice: dispatching pinned facts to lanes ({args.bull}, {args.adversary}). "
            "External CLI vendors may send this prompt off-host; do not include secrets or unredacted sensitive data.",
            file=sys.stderr,
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_bull = pool.submit(_run_lane, args.bull, bull_prompt, args.timeout, workdir, bull_model, custom_argvs["bull"])
            f_adv = pool.submit(_run_lane, args.adversary, adv_prompt, args.timeout, workdir, adv_model, custom_argvs["adversary"])
            bull_res = f_bull.result()
            adv_res = f_adv.result()

    if args.out_dir:
        out_dir = Path(args.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "bull.md").write_text(bull_res["output"] + "\n", encoding="utf-8")
        (out_dir / "adversary.md").write_text(adv_res["output"] + "\n", encoding="utf-8")

    payload = {
        "mode": args.mode,
        "premise": args.premise,
        "bull": bull_res,
        "adversary": adv_res,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(format_arena_output(args.premise, facts, args.mode, bull_res, adv_res, out_dir=args.out_dir))

    return 0 if (bull_res["exit_code"] == 0 and adv_res["exit_code"] == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
