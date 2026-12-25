"""Regression tests for what-if ledger, checks, arena streaming, and SKILL.md."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
LEDGER_SCRIPT = SCRIPT_DIR / "whatif_ledger.py"
ARENA_SCRIPT = SCRIPT_DIR / "whatif_arena.py"
SKILL_MD = SCRIPT_DIR.parent / "SKILL.md"

BASE_FULL = """### What If

**Plain answer:** Run a bounded test before changing the default.
**The number:** 9 seconds slower inside a 300-second limit (`ops_log.txt`).
**Do now:** Run the toggle for three runs; revert if runtime exceeds 200 seconds.

**Fork:** Remove cache.json from the worker.
**Versus doing nothing:** Removes one stale bug per run for ~9s margin.
**Flip point:** Runtime crosses 200s on peak batches.

**Evidence check:**
- Natural experiment: None found.
- Shadow run: Talk-only.

**Base world & pillars:**
- Normal runs take 42s (`ops_log.txt`).
- * Cache is needed to stay under 300s. (TEST FIRST)

**Chain:**
  1. [read] `ops_log.txt` recorded uncached runs at 51s.
  2. [reasoned] Margin remains above 240s.
- Counter-move: Upstream throttles burst misses.
- Strongest competing reality: Peak batches were absent; compare item counts.

**Next (Our Move):**
- Pass signal: Runtime stays under 120s.
- Kill rule: Flip back if runtime exceeds 200s.
- Decision it changes: Delete cache.json.

**Receipts:**
- Checked facts: `ops_log.txt`.
"""

PASS_KILL_BLOCK = (
    "- Pass signal: Runtime stays under 120s.\n"
    "- Kill rule: Flip back if runtime exceeds 200s."
)

SPARK_TPL = """### What If (Spark)

**Plain answer:** Test one segment before changing prices everywhere.
**The number:** {num}
**Do now:** {do_now}

**Fork:** {fork}
**Counter-move:** Rivals match in two weeks.
**Flip point:** Lower delivery cost holds.
**Play next:** `zoom` | `counter` | `stack <X>` | `backsolve <goal>` | `arm` | `arena`
"""


def _run_ledger(*args: str, stdin_text: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(LEDGER_SCRIPT), *args],
        input=stdin_text,
        text=True,
        capture_output=True,
        check=False,
    )


def _run_arena(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ARENA_SCRIPT), *args],
        text=True,
        capture_output=True,
        check=False,
    )


class TestPreventedCensoringLock(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger = Path(self.tmp.name) / "ledger.jsonl"

    def _log_bet(self, odds: str = "90") -> str:
        res = _run_ledger(
            "log", "--ledger", str(self.ledger), "--allow-manual-settle", "--json",
            "--domain", "ops", "--kind", "shock", "--premise", "Risk event hits",
            "--verdict", "Prepare backup", "--flip-point", "No drop",
            "--sign", "metric > 5", "--due-date", "2030-01-10",
            "--owner", "ops", "--move", "Switch over",
            "--weakest-link", "counted", "--odds", odds,
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        return json.loads(res.stdout)["id"]

    def _ops_cal(self) -> dict:
        res = _run_ledger("due", "--ledger", str(self.ledger), "--as-of", "2030-02-01", "--json")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        return json.loads(res.stdout)["calibration"]["ops"]

    def test_rejects_rescoring_prevented_prediction(self) -> None:
        fid = self._log_bet("90")
        rs = _run_ledger(
            "score", "--ledger", str(self.ledger), "--id", fid,
            "--outcome", "prevented", "--intervention", "Mitigated early",
        )
        self.assertEqual(rs.returncode, 0, msg=rs.stderr)
        self.assertAlmostEqual(self._ops_cal()["worst_case_odds_miss"], 0.81, places=3)

        for bad_args in (
            ("--outcome", "right"),
            ("--outcome", "wrong"),
            ("--outcome", "too-early"),
            ("--happened", "yes"),
        ):
            with self.subTest(bad_args=bad_args):
                retry = _run_ledger("score", "--ledger", str(self.ledger), "--id", fid, *bad_args)
                self.assertEqual(retry.returncode, 2, msg=retry.stdout + retry.stderr)

        cal = self._ops_cal()
        self.assertEqual((cal["right"], cal["wrong"], cal["prevented"]), (0, 0, 1))
        self.assertAlmostEqual(cal["worst_case_odds_miss"], 0.81, places=3)

    def test_rejects_rescoring_intervened_prediction_and_preserves_replay_lock(self) -> None:
        fid = self._log_bet("90")
        ri = _run_ledger(
            "intervene", "--ledger", str(self.ledger), "--id", fid,
            "--intervention", "Added queue before outcome",
        )
        self.assertEqual(ri.returncode, 0, msg=ri.stderr)
        first = _run_ledger(
            "score", "--ledger", str(self.ledger), "--id", fid, "--outcome", "wrong", "--json",
        )
        self.assertEqual(first.returncode, 0, msg=first.stderr)
        self.assertIs(json.loads(first.stdout)["intervened_before_outcome"], True)

        second = _run_ledger(
            "score", "--ledger", str(self.ledger), "--id", fid, "--outcome", "right",
        )
        self.assertEqual(second.returncode, 2, msg=second.stdout + second.stderr)
        cal = self._ops_cal()
        self.assertEqual((cal["right"], cal["prevented"]), (0, 1))
        self.assertAlmostEqual(cal["worst_case_odds_miss"], 0.81, places=3)

        # Even direct JSONL replay cannot un-censor a prevented fork.
        fid2 = self._log_bet("90")
        _run_ledger(
            "score", "--ledger", str(self.ledger), "--id", fid2,
            "--outcome", "prevented", "--intervention", "Paused rollout",
        )
        with self.ledger.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({
                "type": "score", "fork_id": fid2, "outcome": "right",
                "scored_at": "2030-01-12T00:00:00Z", "scored_by": "hand",
            }) + "\n")
        cal2 = self._ops_cal()
        self.assertEqual((cal2["right"], cal2["prevented"]), (0, 2))
        self.assertAlmostEqual(cal2["worst_case_odds_miss"], 0.81, places=3)


class TestChecksRegressions(unittest.TestCase):
    def _check(self, text: str, gear: str = "auto") -> dict:
        res = _run_ledger("check", "--gear", gear, "--json", stdin_text=text)
        return json.loads(res.stdout)

    def test_labeled_json_and_kv_preserve_unit_costs(self) -> None:
        doc = SPARK_TPL.format(
            num="2.0x break-even volume.",
            do_now="Run split test.",
            fork="Drop our service fee from 30% to 15%.",
        ) + (
            '\npass_threshold: {"metric": "volume", "op": ">=", "value": 2.5, '
            '"unit": "x", "unit_cost_old": 5, "unit_cost_new": 5}\n'
            'kill_threshold: {"metric": "volume", "op": "<", "value": 2.0, "unit": "x"}\n'
        )
        data = self._check(doc, gear="spark")
        self.assertFalse(data["ok"])
        joined = " ".join(data["errors"]).lower()
        self.assertIn("break-even mismatch", joined)
        self.assertIn("2.50x", joined)
        self.assertIn("strictly below break-even", joined)

        kv_doc = SPARK_TPL.format(
            num="2.0x break-even volume.",
            do_now="Run split test.",
            fork="Drop our service fee from 30% to 15%.",
        ) + (
            "\n- Pass signal: metric=volume, op=>=, value=2.5, unit=x, unit_cost_old=5, unit_cost_new=5\n"
            "- Kill rule: metric=volume, op=<, value=2.0, unit=x\n"
        )
        kv_data = self._check(kv_doc, gear="spark")
        self.assertFalse(kv_data["ok"])
        self.assertIn("break-even mismatch", " ".join(kv_data["errors"]).lower())

    def test_malformed_structured_thresholds_error(self) -> None:
        cases = [
            "- Pass signal: metric=conversion, op=>=, value=oops, unit=%",
            'pass_threshold: {"metric": "conversion", "op": ">=", "value": "oops", "unit": "%"}',
            '{"pass_threshold": {"metric": "conversion", "op": ">=", "value": "oops", "unit": "%"}}',
            'pass_threshold: {"metric": "conversion", "op": "maybe", "value": 3, "unit": "%"}',
            'pass_threshold: {"metric": "conversion", "op": ">=", "value": true, "unit": "%"}',
            'pass_threshold: {bad json',
            '{"old_rate": 30, "new_rate": 15, "unit_cost_old": "oops"}',
        ]
        for line in cases:
            with self.subTest(line=line):
                doc = BASE_FULL + f"\n{line}\n"
                data = self._check(doc, gear="full")
                self.assertFalse(data["ok"], msg=f"Expected error for {line!r}, got {data}")

    def test_same_line_pass_and_kill_contradiction(self) -> None:
        for line in (
            "Pass >= 3%; Kill <= 3%",
            "Pass >= 3% | Kill <= 3%",
            "Pass >= 3%, Kill <= 3%",
            "Pass >= 3% Kill <= 3%",
            "- Pass signal: >= 3% | Kill rule: <= 3%",
            "Pass = 3%; Kill = 3%",
        ):
            with self.subTest(line=line):
                doc = BASE_FULL.replace(PASS_KILL_BLOCK, line)
                data = self._check(doc, gear="full")
                self.assertFalse(data["ok"], msg=f"Expected contradiction for {line!r}")
                self.assertTrue(any("contradictory" in e.lower() for e in data["errors"]), msg=data)

    def test_distinct_short_metrics_and_checkpoints_do_not_collide(self) -> None:
        no_collision_cases = [
            "Pass >= 3% on CS; Kill <= 3% on QA",
            "- Pass signal: CS >= 3%\n- Kill rule: QA <= 3%",
            "Pass >= 3% on day 14; Kill <= 3% on day 90",
            "- Pass signal: conversion >= 3% at week 2\n- Kill rule: conversion <= 3% at week 6",
            "- Pass signal: metric=conversion, op=>=, value=3, unit=%, checkpoint=day 14\n"
            "- Kill rule: metric=conversion, op=<=, value=3, unit=%, checkpoint=day 90",
            "- Pass signal: p95 <= 200ms\n- Kill rule: p99 >= 200ms",
        ]
        for block in no_collision_cases:
            with self.subTest(block=block):
                doc = BASE_FULL.replace(PASS_KILL_BLOCK, block)
                data = self._check(doc, gear="full")
                self.assertTrue(data["ok"], msg=f"False error for {block!r}: {data['errors']}")

        collision_cases = [
            "- Pass signal: CS >= 3%\n- Kill rule: CS <= 3%",
            "- Pass signal: conversion >= 3% at day 14\n- Kill rule: conversion <= 3% at 14d",
            "- Pass signal: metric=conversion, op=>=, value=3, unit=%, checkpoint=day 14\n"
            "- Kill rule: metric=conversion, op=<=, value=3, unit=%, checkpoint=14d",
        ]
        for block in collision_cases:
            with self.subTest(block=block):
                doc = BASE_FULL.replace(PASS_KILL_BLOCK, block)
                data = self._check(doc, gear="full")
                self.assertFalse(data["ok"], msg=f"Missed collision for {block!r}")
                self.assertTrue(any("contradictory" in e.lower() for e in data["errors"]), msg=data)

    def test_non_pricing_rates_and_non_volume_kill_rules_do_not_trigger_break_even(self) -> None:
        for label in (
            "Conversion rate",
            "Churn rate",
            "Error rate",
            "Bounce rate",
            "Click rate",
            "Retention rate",
            "Open rate",
        ):
            with self.subTest(label=label):
                doc = SPARK_TPL.format(
                    num="1.7x break-even volume.",
                    do_now="Run split test. Pass signal: >= 2.0x volume. Kill rule: < 1.5x volume.",
                    fork=f"{label} dropped from 30% to 15%.",
                )
                data = self._check(doc, gear="spark")
                self.assertTrue(data["ok"], msg=f"{label}: {data['errors']}")

        for kill_metric in ("retention", "customer retention", "support tickets", "latency"):
            with self.subTest(kill_metric=kill_metric):
                doc = SPARK_TPL.format(
                    num="2.0x break-even volume.",
                    do_now=f"Run split test. Pass signal: >= 2.2x volume. Kill rule: {kill_metric} < 1.5x.",
                    fork="Drop our service fee from 30% to 15% (zero variable cost).",
                )
                data = self._check(doc, gear="spark")
                self.assertTrue(data["ok"], msg=f"{kill_metric}: {data['errors']}")

        # Real fee drop after a non-pricing conversion-rate sentence still triggers validation.
        mixed = SPARK_TPL.format(
            num="1.7x break-even volume.",
            do_now="Run split test. Pass signal: >= 2.2x volume. Kill rule: < 1.5x volume.",
            fork="Conversion rate dropped from 30% to 15%. Drop our service fee from 30% to 15%.",
        )
        mdata = self._check(mixed, gear="spark")
        self.assertFalse(mdata["ok"])
        self.assertIn("break-even mismatch", " ".join(mdata["errors"]).lower())

        # Structured unrelated retention Kill rule does not trigger break-even error.
        struct_ret = SPARK_TPL.format(
            num="2.0x break-even volume.",
            do_now="Run split test.",
            fork="Drop our service fee from 30% to 15% (zero variable cost).",
        ) + '\nkill_threshold: {"metric": "retention", "op": "<", "value": 1.5, "unit": "x"}\n'
        self.assertTrue(self._check(struct_ret, gear="spark")["ok"])

    def test_same_line_structured_kv_and_json_contradiction_matches_newline(self) -> None:
        newline_kv = (
            "Pass signal: metric=conversion, op=>=, value=3, unit=%, checkpoint=30d\n"
            "Kill rule: metric=conversion, op=<=, value=3, unit=%, checkpoint=30d"
        )
        baseline = self._check(BASE_FULL.replace(PASS_KILL_BLOCK, newline_kv), gear="full")
        self.assertFalse(baseline["ok"], msg=baseline)
        self.assertTrue(any("contradictory" in e.lower() for e in baseline["errors"]), msg=baseline)

        same_line_cases = (
            "Pass signal: metric=conversion, op=>=, value=3, unit=%, checkpoint=30d; "
            "Kill rule: metric=conversion, op=<=, value=3, unit=%, checkpoint=30d",
            "Pass signal: metric=conversion, op=>=, value=3, unit=%, checkpoint=30d | "
            "Kill rule: metric=conversion, op=<=, value=3, unit=%, checkpoint=30d",
            'pass_threshold: {"metric": "conversion", "op": ">=", "value": 3, "unit": "%", "checkpoint": "30d"}; '
            'kill_threshold: {"metric": "conversion", "op": "<=", "value": 3, "unit": "%", "checkpoint": "30d"}',
            'pass_threshold: {"metric": "conversion", "op": ">=", "value": 3, "unit": "%", "checkpoint": "30d", "note": "stop if bad"}; '
            'kill_threshold: {"metric": "conversion", "op": "<=", "value": 3, "unit": "%", "checkpoint": "30d"}',
        )
        for line in same_line_cases:
            with self.subTest(line=line):
                data = self._check(BASE_FULL.replace(PASS_KILL_BLOCK, line), gear="full")
                self.assertFalse(data["ok"], msg=data)
                self.assertEqual(data["errors"], baseline["errors"], msg=data)

    def test_same_line_structured_kv_and_json_malformed_value(self) -> None:
        cases = (
            "Pass signal: metric=conversion, op=>=, value=oops, unit=%, checkpoint=30d; "
            "Kill rule: metric=conversion, op=<=, value=3, unit=%, checkpoint=30d",
            "Pass signal: metric=conversion, op=>=, value=3, unit=%, checkpoint=30d; "
            "Kill rule: metric=conversion, op=<=, value=oops, unit=%, checkpoint=30d",
            'pass_threshold: {"metric": "conversion", "op": ">=", "value": 3, "unit": "%"}; '
            'kill_threshold: {"metric": "conversion", "op": "<=", "value": "oops", "unit": "%"}',
            'pass_threshold: {"metric": "conversion", "op": ">=", "value": 3, "unit": "%"}; '
            "kill_threshold: {bad json",
        )
        for line in cases:
            with self.subTest(line=line):
                data = self._check(BASE_FULL.replace(PASS_KILL_BLOCK, line), gear="full")
                self.assertFalse(data["ok"], msg=f"Expected error for {line!r}, got {data}")
                joined = " ".join(data["errors"]).lower()
                self.assertTrue(
                    "invalid numeric value" in joined or "malformed labeled json" in joined,
                    msg=data,
                )

    def test_mixed_structured_and_prose_same_line_no_double_count_or_drop(self) -> None:
        line = (
            "Pass signal: metric=conversion, op=>=, value=3, unit=%, checkpoint=30d; "
            "Kill rule: conversion <= 3%"
        )
        sys.path.insert(0, str(SCRIPT_DIR))
        try:
            import whatif_checks
            errs: list[str] = []
            spans: dict[int, list[tuple[int, int]]] = {}
            structured, _, consumed = whatif_checks._parse_structured(line, errs, spans)
            prose_clauses, _ = whatif_checks._extract_prose_clauses(line.splitlines(), consumed, spans)
            self.assertEqual(errs, [])
            self.assertEqual(len(structured), 1)
            self.assertEqual(structured[0].kind, "pass")
            self.assertEqual(prose_clauses, [("kill", "conversion <= 3%")])
        finally:
            sys.path.pop(0)

        data = self._check(BASE_FULL.replace(PASS_KILL_BLOCK, line), gear="full")
        self.assertTrue(data["ok"], msg=data)

        mixed_malformed = (
            "Pass signal: metric=conversion, op=>=, value=oops, unit=%; "
            "Kill rule: conversion <= 3%"
        )
        mdata = self._check(BASE_FULL.replace(PASS_KILL_BLOCK, mixed_malformed), gear="full")
        self.assertFalse(mdata["ok"], msg=mdata)
        self.assertIn("invalid numeric value", " ".join(mdata["errors"]).lower())


class TestArenaStreamingCap(unittest.TestCase):
    def test_one_mib_per_stream_capped_within_65536_utf8_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            facts = Path(tmp) / "facts.md"
            facts.write_text("- 4 rivals charge 30%.\n", encoding="utf-8")
            flood_code = (
                "import sys; sys.stdin.read(); "
                "sys.stdout.write('O' * (1024 * 1024)); sys.stdout.flush(); "
                "sys.stderr.write('E' * (1024 * 1024)); sys.stderr.flush()"
            )
            argv = json.dumps([sys.executable, "-c", flood_code])
            res = _run_arena(
                "--facts-file", str(facts), "--premise", "Test cap",
                "--bull", "custom", "--bull-argv", argv,
                "--adversary", "custom", "--adversary-argv", argv,
                "--json",
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            data = json.loads(res.stdout)
            for side in ("bull", "adversary"):
                out = data[side]["output"]
                err = data[side]["stderr"]
                self.assertLessEqual(len(out.encode("utf-8")), 65_536)
                self.assertLessEqual(len(err.encode("utf-8")), 65_536)
                self.assertIn("[truncated at 64 KiB]", out)
                self.assertIn("[truncated at 64 KiB]", err)

    def test_multibyte_utf8_and_exact_limit_and_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            facts = Path(tmp) / "facts.md"
            facts.write_text("- Fact 1\n", encoding="utf-8")
            mb_argv = json.dumps([
                sys.executable, "-c",
                "import sys; sys.stdin.read(); sys.stdout.buffer.write('é'.encode('utf-8') * 50000)",
            ])
            exact_argv = json.dumps([
                sys.executable, "-c",
                "import sys; sys.stdin.read(); sys.stdout.write('X' * 65536)",
            ])
            res = _run_arena(
                "--facts-file", str(facts), "--premise", "Test utf8",
                "--bull", "custom", "--bull-argv", mb_argv,
                "--adversary", "custom", "--adversary-argv", exact_argv,
                "--json",
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            data = json.loads(res.stdout)
            bull_out = data["bull"]["output"]
            self.assertLessEqual(len(bull_out.encode("utf-8")), 65_536)
            self.assertIn("[truncated at 64 KiB]", bull_out)
            adv_out = data["adversary"]["output"]
            self.assertEqual(len(adv_out.encode("utf-8")), 65_536)
            self.assertNotIn("[truncated at 64 KiB]", adv_out)

            slow_argv = json.dumps([
                sys.executable, "-c", "import time; time.sleep(10)",
            ])
            to_res = _run_arena(
                "--facts-file", str(facts), "--premise", "Test timeout",
                "--bull", "custom", "--bull-argv", slow_argv,
                "--adversary", "custom", "--adversary-argv", exact_argv,
                "--timeout", "1", "--json",
            )
            self.assertEqual(to_res.returncode, 1)
            self.assertEqual(json.loads(to_res.stdout)["bull"]["exit_code"], 124)

    def test_truncate_helper_small_limit(self) -> None:
        sys.path.insert(0, str(SCRIPT_DIR))
        try:
            import whatif_arena
            out = whatif_arena._truncate_utf8("A" * 100, limit=10)
            self.assertLessEqual(len(out.encode("utf-8")), 10)
        finally:
            sys.path.pop(0)

    def test_join_with_grace_uses_shared_deadline(self) -> None:
        import threading
        release = threading.Event()
        threads = [
            threading.Thread(target=release.wait, args=(2.0,), daemon=True)
            for _ in range(3)
        ]
        for th in threads:
            th.start()
        sys.path.insert(0, str(SCRIPT_DIR))
        try:
            import whatif_arena
            t0 = time.monotonic()
            whatif_arena._join_with_grace(threads, 0.35)
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 0.9, msg=f"_join_with_grace took {elapsed:.2f}s (expected ~0.35s shared budget)")
        finally:
            release.set()
            sys.path.pop(0)
            for th in threads:
                th.join(timeout=0.5)

    def test_timeout_with_grandchild_holding_stdout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            facts = Path(tmp) / "facts.md"
            facts.write_text("- Fact 1\n", encoding="utf-8")
            spawn_argv = json.dumps([
                sys.executable, "-c",
                "import subprocess, sys; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(12)'])",
            ])
            ok_argv = json.dumps([sys.executable, "-c", "print('ok')"])
            t0 = time.monotonic()
            res = _run_arena(
                "--facts-file", str(facts), "--premise", "Test grandchild timeout",
                "--bull", "custom", "--bull-argv", spawn_argv,
                "--adversary", "custom", "--adversary-argv", ok_argv,
                "--timeout", "1", "--json",
            )
            elapsed = time.monotonic() - t0
            self.assertLess(elapsed, 4.0, msg=f"Arena took {elapsed:.2f}s instead of timing out near 1s")
            self.assertEqual(res.returncode, 1, msg=res.stdout + res.stderr)
            bull = json.loads(res.stdout)["bull"]
            self.assertEqual(bull["exit_code"], 124, msg=bull)
            self.assertIn("Timed out", bull["stderr"])

    def test_timeout_with_detached_setsid_grandchild_holding_stdout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            facts = Path(tmp) / "facts.md"
            pid_file = Path(tmp) / "grandchild.pid"
            facts.write_text("- Detached child holds stdout open.\n", encoding="utf-8")
            script = (
                "import pathlib, subprocess, sys; "
                "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(15)'], start_new_session=True); "
                f"pathlib.Path({str(pid_file)!r}).write_text(str(p.pid), encoding='utf-8')"
            )
            spawn_argv = json.dumps([sys.executable, "-c", script])
            ok_argv = json.dumps([sys.executable, "-c", "print('ok')"])
            t0 = time.monotonic()
            try:
                res = _run_arena(
                    "--facts-file", str(facts), "--premise", "Test detached timeout",
                    "--bull", "custom", "--bull-argv", spawn_argv,
                    "--adversary", "custom", "--adversary-argv", ok_argv,
                    "--timeout", "1", "--json",
                )
                elapsed = time.monotonic() - t0
                self.assertLess(elapsed, 4.0, msg=f"Arena blocked {elapsed:.2f}s on detached grandchild")
                self.assertEqual(res.returncode, 1, msg=res.stdout + res.stderr)
                bull = json.loads(res.stdout)["bull"]
                self.assertEqual(bull["exit_code"], 124, msg=bull)
                self.assertIn("Timed out", bull["stderr"])
            finally:
                if pid_file.exists():
                    import os, signal
                    try:
                        os.kill(int(pid_file.read_text(encoding="utf-8").strip()), signal.SIGKILL)
                    except (OSError, ValueError):
                        pass


class TestSkillAndUserStatedTag(unittest.TestCase):
    def test_user_stated_tag_accepted_and_ranked_between_read_and_reasoned(self) -> None:
        doc = BASE_FULL.replace(
            "  2. [reasoned] Margin remains above 240s.",
            "  2. [user-stated] User reports SLA ceiling is 300s.",
        )
        res = _run_ledger("check", "--gear", "full", "--json", stdin_text=doc)
        self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["weakest_link"], "user-stated")

        sys.path.insert(0, str(SCRIPT_DIR))
        try:
            import whatif_ledger
            r = whatif_ledger.TAG_RANK
            self.assertTrue(r["ran"] > r["counted"] > r["read"] > r["user-stated"] > r["reasoned"] > r["guess"])
        finally:
            sys.path.pop(0)

    def test_skill_md_polish_and_size_limit(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        self.assertLessEqual(len(text.encode("utf-8")), 11_264)
        self.assertIn("[ran]` > `[counted]` > `[read]` > `[user-stated]` > `[reasoned]` > `[guess]", text)
        self.assertIn("Ledger: <ID | Not logged | Not checked (no tools)>", text)
        self.assertIn("Not checked (no tools)", text)
        for skill_name in ("premortem-pack", "brainstorming", "ce-brainstorm"):
            self.assertIn(skill_name, text)
        self.assertIn("optional external skills", text.lower())
        self.assertIn("explicit user consent", text.lower())


if __name__ == "__main__":
    unittest.main()
