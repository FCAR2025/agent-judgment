import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parent / "whatif_ledger.py"
WORKED_EXAMPLES = Path(__file__).resolve().parent.parent / "references" / "worked-examples.md"

GOOD_OUTPUT = """### What If

**Plain answer:** The cache causes one wrong number every run and saves nine seconds nobody needs. Turn it off.
**The number:** 9 seconds slower, against a 300-second limit (`ops_log.txt`).
**Do now:** Turn the cache off for three runs. Turn it back on if a run passes 200 seconds.

**Fork:** Remove cache.json from the parcel worker.
**Versus doing nothing:** Saves 1 stale-amount bug per run at a cost of ~9s of unused overnight margin.
**Flip point:** Live upstream lookups rate-limit or push runtime past 200s under full volume.

**Evidence check:**
- Natural experiment: `ops_log.txt` shows 3 uncached days (`2026-11-12`..`14`): 50–52s, 0 errors, 0 stale bugs.
- Shadow run: Ran `python3 -m unittest` on the unmodified fixture; `test_no_cache_returns_live_values` passed (`[ran]`).

**Base world & pillars:**
- Daily runs with cache take 41–43s with 1 stale bug each (`ops_log.txt`).
- SLA ceiling is 300s (`worker.py:5`).
- Pillars:
  - * This worker needs `cache.json` to stay under the 300s SLA. (BROKEN)
  - Upstream live lookups survive 100% cache-miss volume. (HELD FIXED)

**Fork diff & chain:**
- Base: `cache_enabled=true` -> 42s, 1 stale bug/run.
- Fork: `cache_enabled=false` -> 51s, 0 stale bugs/run.
- Chain:
  1. [read] `ops_log.txt` recorded 3 uncached runs at 50–52s with 0 stale bugs and 0 errors.
  2. [ran] `test_no_cache_returns_live_values` returned live `12500` for `P-102` instead of stale `9800`.
  3. [reasoned] Removing the cache parameter breaks `test_worker.py` callers unless kept as a no-op default.
- Strongest competing reality: Nov 12–14 had small batches; check batch sizes vs. Nov 5/8/19 to tell apart.

**Next (Our Move — reversible test):**
- Action: Run a 3-day feature-flag toggle (`use_cache=False`) while keeping `use_cache` in signature.
- Cost: $0.00, 15 minutes.
- Pass signal: Runtime stays under 120s and `stale_amount_bugs=0` for 3 consecutive days.
- Kill rule: Flip `use_cache=True` immediately if runtime exceeds 200s or live errors > 0.
- Decision it changes: Delete `cache.json` and retire cache code permanently.

**Receipts:**
- Checked facts: `ops_log.txt:1-6`, `worker.py:5-15`, `test_worker.py:1-13`, `cache.json:1`.
- Locked premise: Remove cache.json from the parcel worker.
- Held fixed: Batch schedule, SLA (300s), upstream endpoint.
- Unknowns: Batch item counts on Nov 12–14 vs. cached days.
"""

BAD_FAKE_MATH = GOOD_OUTPUT.replace(
    "Flip point:** Live upstream lookups rate-limit or push runtime past 200s under full volume.",
    "Flip point:** There is a 75% chance this succeeds with an 8/10 confidence score.",
)

BAD_GUESS_CHAIN = GOOD_OUTPUT.replace(
    "  1. [read] `ops_log.txt` recorded 3 uncached runs at 50–52s with 0 stale bugs and 0 errors.\n"
    "  2. [ran] `test_no_cache_returns_live_values` returned live `12500` for `P-102` instead of stale `9800`.\n"
    "  3. [reasoned] Removing the cache parameter breaks `test_worker.py` callers unless kept as a no-op default.",
    "  1. [guess] Upstream probably stays fast.\n"
    "  2. [guess] Users probably like fresher data.\n"
    "  3. [guess] Competitors probably don't notice.",
)

BAD_SOFT_CLOSE = GOOD_OUTPUT.replace(
    "- Action: Run a 3-day feature-flag toggle (`use_cache=False`) while keeping `use_cache` in signature.\n"
    "- Cost: $0.00, 15 minutes.\n"
    "- Pass signal: Runtime stays under 120s and `stale_amount_bugs=0` for 3 consecutive days.\n"
    "- Kill rule: Flip `use_cache=True` immediately if runtime exceeds 200s or live errors > 0.\n"
    "- Decision it changes: Delete `cache.json` and retire cache code permanently.",
    "- Keep an eye on it and monitor closely over time.",
)

BAD_UNTAGGED = GOOD_OUTPUT.replace("[read] ", "").replace("[ran] ", "")


def run_cli(*args, stdin_text=None, env=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin_text,
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )


class TestWhatIfLedger(unittest.TestCase):
    def test_check_accepts_clean_output(self):
        res = run_cli("check", "--json", stdin_text=GOOD_OUTPUT)
        self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["errors"], [])
        self.assertEqual(data["weakest_link"], "reasoned")

    def test_check_rejects_fake_probability_and_composite_scores(self):
        res = run_cli("check", "--json", stdin_text=BAD_FAKE_MATH)
        self.assertNotEqual(res.returncode, 0)
        data = json.loads(res.stdout)
        self.assertFalse(data["ok"])
        joined = " ".join(data["errors"]).lower()
        self.assertIn("fake probability", joined)
        self.assertIn("composite score", joined)

    def test_check_enforces_two_guess_stop_rule(self):
        res = run_cli("check", "--json", stdin_text=BAD_GUESS_CHAIN)
        self.assertNotEqual(res.returncode, 0)
        data = json.loads(res.stdout)
        self.assertFalse(data["ok"])
        self.assertTrue(any("guess" in e.lower() for e in data["errors"]))

    def test_check_rejects_untagged_chain_links(self):
        res = run_cli("check", "--json", stdin_text=BAD_UNTAGGED)
        self.assertNotEqual(res.returncode, 0)
        data = json.loads(res.stdout)
        self.assertFalse(data["ok"])
        self.assertTrue(any("tag" in e.lower() for e in data["errors"]))

    def test_check_rejects_vague_close(self):
        res = run_cli("check", "--json", stdin_text=BAD_SOFT_CLOSE)
        self.assertNotEqual(res.returncode, 0)
        data = json.loads(res.stdout)
        self.assertFalse(data["ok"])
        self.assertTrue(any("vague" in e.lower() or "commit" in e.lower() for e in data["errors"]))

    def test_check_enforces_max_three_branches(self):
        many = "\n".join(
            [
                "### Branch 1\n**Fork:** A\n",
                "### Branch 2\n**Fork:** B\n",
                "### Branch 3\n**Fork:** C\n",
                "### Branch 4\n**Fork:** D\n",
            ]
        ) + GOOD_OUTPUT
        res = run_cli("check", "--json", stdin_text=many)
        self.assertNotEqual(res.returncode, 0)
        data = json.loads(res.stdout)
        self.assertTrue(any("branch" in e.lower() or "fork" in e.lower() for e in data["errors"]))

    def test_check_allows_three_branches_with_separate_guess_counters(self):
        branch = (
            "**Fork:** Flip pillar {n}\n"
            "**Versus doing nothing:** Saves time.\n"
            "**Flip point:** Condition {n}.\n"
            "**Evidence check:**\n- Natural experiment: None found.\n- Shadow run: Talk-only.\n"
            "**Chain:**\n"
            "  1. [read] Checked baseline fact.\n"
            "  2. [guess] First unverified step.\n"
            "  3. [guess] Second unverified step.\n"
            "**Next (Outside Shock):**\n- Sign: Metric drops | Due date: 2026-12-30 | Owner: ops | Move: Switch.\n"
        )
        three = (
            "**Plain answer:** Pick the top pillar and test it first.\n**The number:** 3 pillars.\n"
            "**Do now:** Test pillar 1 this week; drop it if nothing moves.\n\n"
            + "\n\n".join(branch.format(n=i) for i in (1, 2, 3))
            + "\n**Receipts:**\n- Checked facts: prompt.\n"
        )
        res = run_cli("check", "--json", stdin_text=three)
        self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["fork_count"], 3)
        self.assertEqual(data["weakest_link"], "guess")

    def test_check_accepts_colonless_bold_headers(self):
        variant = (
            GOOD_OUTPUT
            .replace("- Chain:", "**Chain**")
            .replace("**Next (Our Move — reversible test):**", "**Next (outside shock)**")
            .replace("Strongest competing reality:", "**Strongest competing story:**")
            .replace("**Receipts:**", "**Receipts**")
        )
        res = run_cli("check", "--json", stdin_text=variant)
        self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["warnings"], [])

    def test_log_due_and_score_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.jsonl"
            run_cli("settle", "--ledger", str(ledger))
            # Log two entries: one overdue, one future
            r1 = run_cli(
                "log",
                "--ledger", str(ledger),
                "--domain", "ops",
                "--kind", "shock",
                "--premise", "Main data vendor drops out for 7 days",
                "--verdict", "Lead flow drops to 20% on day 4 without backup",
                "--flip-point", "Backup vendor is live with warm volume",
                "--sign", "Vendor API error rate > 5% for 4h",
                "--due-date", "2026-12-10",
                "--owner", "ops-lead",
                "--move", "Switch to ration mode and start backup feed",
                "--weakest-link", "counted", "--odds", "20",
                "--json",
            )
            self.assertEqual(r1.returncode, 0, msg=r1.stderr)
            e1 = json.loads(r1.stdout)
            self.assertIn("id", e1)

            r2 = run_cli(
                "log",
                "--ledger", str(ledger),
                "--domain", "ops",
                "--kind", "move",
                "--premise", "Remove cache.json",
                "--verdict", "Zero stale bugs at +9s runtime",
                "--flip-point", "Runtime exceeds 200s",
                "--sign", "3-day toggle runtime < 120s",
                "--due-date", "2026-12-30",
                "--owner", "eng",
                "--move", "Delete cache.json",
                "--weakest-link", "ran", "--odds", "20",
                "--json",
            )
            self.assertEqual(r2.returncode, 0, msg=r2.stderr)
            e2 = json.loads(r2.stdout)

            # Check due as of 2026-12-14: e1 should be due, e2 should be open/future
            rd = run_cli("due", "--ledger", str(ledger), "--as-of", "2026-12-14", "--json")
            self.assertEqual(rd.returncode, 0, msg=rd.stderr)
            due_data = json.loads(rd.stdout)
            self.assertEqual(len(due_data["due"]), 1)
            self.assertEqual(due_data["due"][0]["id"], e1["id"])
            self.assertEqual(len(due_data["upcoming"]), 1)
            self.assertEqual(due_data["upcoming"][0]["id"], e2["id"])

            # Score e1 and two more entries to trigger domain calibration warning (<50%)
            for eid, outcome in [(e1["id"], "wrong"), (e2["id"], "wrong")]:
                rs = run_cli(
                    "score",
                    "--ledger", str(ledger),
                    "--id", eid,
                    "--outcome", outcome,
                    "--lesson", "Missed buffer assumption",
                    "--json",
                )
                self.assertEqual(rs.returncode, 0, msg=rs.stderr)

            r3 = run_cli(
                "log", "--ledger", str(ledger), "--domain", "ops", "--kind", "shock",
                "--premise", "County freezes payouts", "--verdict", "Cash tightens",
                "--flip-point", "Reserve > 6m", "--sign", "Clerk delay > 30d",
                "--due-date", "2026-12-12", "--owner", "finance", "--move", "Hold hiring",
                "--weakest-link", "reasoned", "--odds", "20", "--json",
            )
            e3 = json.loads(r3.stdout)
            run_cli(
                "score", "--ledger", str(ledger), "--id", e3["id"],
                "--outcome", "right", "--lesson", "Reserve rule worked", "--json",
            )

            # Verify calibration output: 1/3 right in ops -> 33% -> downgrade warning
            rc = run_cli("due", "--ledger", str(ledger), "--as-of", "2026-12-14", "--json")
            cal = json.loads(rc.stdout)["calibration"]["ops"]
            self.assertEqual(cal["right"], 1)
            self.assertEqual(cal["wrong"], 2)
            self.assertTrue(cal["downgrade_confidence"])

    def test_living_radar_probe_trips_clears_and_reports_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "ledger.jsonl"
            run_cli("settle", "--ledger", str(ledger))
            data_file = Path(tmp) / "metrics.txt"
            data_file.write_text("lead_count=60\n", encoding="utf-8")
            sensor = Path(tmp) / "sensor.txt"
            sensor.write_text("70\n", encoding="utf-8")

            # Entry 1: numeric probe that TRIPS (18 < 50)
            r_trip = run_cli(
                "log", "--ledger", str(ledger), "--domain", "ops", "--kind", "shock",
                "--premise", "Lead volume drops below 50",
                "--verdict", "Callers idle by day 4",
                "--flip-point", "Backup feed active",
                "--sign", "lead_count < 50",
                "--due-date", "2026-12-30",
                "--owner", "ops",
                "--move", "Switch to ration mode",
                "--weakest-link", "counted", "--odds", "20",
                "--probe-cmd", f"python3 -c \"print(open({str(data_file)!r}).read().split('=')[1].strip())\"",
                "--probe-op", "lt",
                "--probe-threshold", "50",
                "--json",
            )
            self.assertEqual(r_trip.returncode, 0, msg=r_trip.stderr)
            e_trip = json.loads(r_trip.stdout)

            # Entry 2: numeric probe that CLEARS (18 >= 10, so lt 10 is false)
            r_clear = run_cli(
                "log", "--ledger", str(ledger), "--domain", "ops", "--kind", "shock",
                "--premise", "Lead volume drops below 10",
                "--verdict", "Total stall",
                "--flip-point", "Backup feed active",
                "--sign", "lead_count < 10",
                "--due-date", "2026-12-30",
                "--owner", "ops",
                "--move", "Emergency pause",
                "--weakest-link", "counted", "--odds", "20",
                "--probe-cmd", f"python3 -c \"print(open({str(data_file)!r}).read().split('=')[1].strip())\"",
                "--probe-op", "lt",
                "--probe-threshold", "10",
                "--json",
            )
            self.assertEqual(r_clear.returncode, 0, msg=r_clear.stderr)
            e_clear = json.loads(r_clear.stdout)

            # Entry 3: failing probe reports PROBE_ERROR (never silently CLEAR)
            r_err = run_cli(
                "log", "--ledger", str(ledger), "--domain", "ops", "--kind", "shock",
                "--premise", "Broken probe check",
                "--verdict", "Unknown",
                "--flip-point", "Fix probe",
                "--sign", "numeric output",
                "--due-date", "2026-12-30",
                "--owner", "ops",
                "--move", "Inspect sensor",
                "--weakest-link", "read", "--odds", "20",
                "--probe-cmd", f"cat {sensor}",
                "--probe-op", "lt",
                "--probe-threshold", "50",
                "--json",
            )
            self.assertEqual(r_err.returncode, 0, msg=r_err.stderr)
            e_err = json.loads(r_err.stdout)

            data_file.write_text("lead_count=18\n", encoding="utf-8")
            sensor.write_text("not-a-number\n", encoding="utf-8")
            rp = run_cli("due", "--ledger", str(ledger), "--as-of", "2026-12-14", "--probe", "--json")
            self.assertEqual(rp.returncode, 0, msg=rp.stderr)
            out = json.loads(rp.stdout)
            statuses = {row["id"]: row["probe_status"] for row in out["probes"]}
            self.assertEqual(statuses[e_trip["id"]], "TRIPPED")
            self.assertEqual(statuses[e_clear["id"]], "CLEAR")
            self.assertEqual(statuses[e_err["id"]], "PROBE_ERROR")
            self.assertEqual(len(out["tripped"]), 1)
            self.assertEqual(out["tripped"][0]["id"], e_trip["id"])

    def test_check_supports_spark_gear(self):
        spark = """### What If (Spark)

**Plain answer:** Do not cut the fee everywhere yet. You lose half the margin and rivals can copy it.
**The number:** 30% to 15%: half the fee per file.
**Do now:** Test 15% in one county for 30 days; stop if signed volume does not double.

**Fork:** Drop contingency fee from 30% to 15%.
**Counter-move:** Rivals match 15% in two weeks or attack your quality on calls.
**Flip point:** Your automated stack stays profitable at 15% while rivals bleed cash.
**Play next:** `zoom` | `counter` | `stack <X>` | `backsolve <goal>` | `arm` | `arena`
"""
        res = run_cli("check", "--gear", "spark", "--json", stdin_text=spark)
        self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["ok"])
        self.assertEqual(data["gear"], "spark")

    def test_check_supports_backsolve_full_and_arena_gears(self):
        backsolve = """### What If (Backsolve)

**Plain answer:** New cold calls cannot pay inside 90 days. The cash has to come from claims already filed.
**The number:** 120 days: the fastest normal payout.
**Do now:** List every filed claim today; switch lanes if they total under 1x monthly cash.

**Goal:** 3x collected cash in 90 days without hiring anyone.
**Current gap:** Normal claims pay in 4 to 9 months, which is slower than the 90-day clock.
**Flip point:** Enough claims are already sitting past day 90 in clerk queues or stalled on one fixable defect.

**Evidence check:**
- Natural experiment: Not checked — prompt inputs only.
- Shadow run: Talk-only (90 days < 120-day minimum payout window).

**Base world & pillars:**
- 6-person team; normal payouts take 4 to 9 months.
- Required conditions:
  - * Condition 1: Enough pending claims can legally disburse inside 90 days. (TEST FIRST)
  - Condition 2: Zero new headcount added. (HELD FIXED)

**Chain:**
  1. [counted] New deals signed today pay in 120–270 days, producing $0 inside 90 days.
  2. [reasoned] Therefore 100% of 90-day cash must come from filed claims, fast lanes, or advances.
- Counter-move: Clerks push back on sloppy rush filings unless packets are 100% defect-free.
- Strongest competing reality: Existing pipeline lacks 3x cash. Sum expected filed fees today to tell apart.

**Next (Our Move):**
- Action: Audit filed claims today ($0, 2h); pass >= 3x monthly cash ready; kill rule switch lanes if < 1x.

**Play next:** `zoom` | `counter` | `stack <X>` | `arm` | `arena`

**Receipts:**
- Checked facts: prompt inputs only.
"""
        r_bs = run_cli("check", "--gear", "full", "--json", stdin_text=backsolve)
        self.assertEqual(r_bs.returncode, 0, msg=r_bs.stdout + r_bs.stderr)

        arena = """### What If (Arena)

**Plain answer:** Hold the fee. Rivals can match a cut, so prove it small first.
**The number:** 1.8x: the lift a cut needs to pay for itself.
**Do now:** Run a 30-day split test in one county; stop if the lift is under 1.8x.

**Fork:** Drop contingency fee from 30% to 15%.
**Pinned Base World:** 4 rival firms charge 30% on the same county list.
**Lane A (Breakthrough Bull):** If automation cuts cost per file by 60%, 15% doubles signings and starves manual rivals.
**Lane B (Ruthless Counter-Player):** Rivals match 15% inside 14 days and tell homeowners low fees mean weak lawyers.
**Collision Point:** Whether rivals can afford to match 15% for 6 months and whether homeowners pick price over trust.
**Distinguishing Test:** 30-day split test (15% vs 30%) tracking lift + rival response; kill if lift < 1.8x.

**Play next:** `zoom` | `stack <X>` | `backsolve <goal>` | `arm`

**Receipts:**
- Lanes: Bull (codex) vs. Adversary (claude), blind on identical pinned facts.
"""
        r_ar = run_cli("check", "--gear", "arena", "--json", stdin_text=arena)
        self.assertEqual(r_ar.returncode, 0, msg=r_ar.stdout + r_ar.stderr)
        self.assertTrue(json.loads(r_ar.stdout)["ok"])

    def test_check_rejects_a_buried_answer(self):
        head, rest = GOOD_OUTPUT.split("**Fork:**", 1)
        top = head.replace("### What If\n", "")
        buried = "### What If\n\n**Fork:**" + rest + top
        data = json.loads(run_cli("check", "--json", stdin_text=buried).stdout)
        self.assertIn("buried answer", " ".join(data["errors"]).lower())

    def test_check_rejects_long_answer_missing_number_and_vague_move(self):
        cases = {
            "maximum 70": GOOD_OUTPUT.replace("Turn it off.\n", "word " * 70 + "\n", 1),
            "no figure": re.sub(r"(?m)^\*\*The number:.*$", "**The number:** It is quite big.", GOOD_OUTPUT),
            "do now": re.sub(r"(?m)^\*\*Do now:.*$", "**Do now:** Keep an eye on it until some date.", GOOD_OUTPUT),
        }
        for needle, text in cases.items():
            with self.subTest(needle):
                self.assertNotEqual(text, GOOD_OUTPUT)
                data = json.loads(run_cli("check", "--json", stdin_text=text).stdout)
                self.assertIn(needle, " ".join(data["errors"]).lower())


class TestSettledBets(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.ledger = self.dir / "ledger.jsonl"
        self.metric = self.dir / "metric.txt"
        self.metric.write_text("60\n", encoding="utf-8")
        run_cli("settle", "--ledger", str(self.ledger))

    def log(self, **over):
        args = {
            "domain": "ops", "kind": "shock", "premise": "Volume falls under 50", "verdict": "Callers idle",
            "flip-point": "Backup feed on", "sign": "volume < 50", "due-date": "2030-01-10", "owner": "ops",
            "move": "Start the backup feed", "weakest-link": "counted", "odds": "20",
            "probe-cmd": f"cat {self.metric}", "probe-op": "lt", "probe-threshold": "50", **over,
        }
        flat = [x for k, v in args.items() if v is not None for x in (f"--{k}", v)]
        return run_cli("log", "--ledger", str(self.ledger), "--json", *flat)

    def settle(self, day, *extra):
        res = run_cli("settle", "--ledger", str(self.ledger), "--as-of", day, "--json", *extra)
        return res, {r["id"]: r for r in json.loads(res.stdout)["results"]}

    def calibration(self):
        out = run_cli("due", "--ledger", str(self.ledger), "--as-of", "2030-02-01", "--json").stdout
        return json.loads(out)["calibration"]

    def test_log_refuses_what_cannot_be_settled(self):
        bad = {
            "date": {"due-date": "next Friday"}, "no such day": {"due-date": "2030-02-31"},
            "no odds": {"odds": None}, "coin flip": {"odds": "50"}, "sure": {"odds": "100"},
            "already showing": {"probe-threshold": "70"}, "broken probe": {"probe-cmd": "echo none"},
        }
        for name, over in bad.items():
            with self.subTest(name):
                self.assertNotEqual(self.log(**over).returncode, 0)
        self.assertFalse(self.ledger.exists())
        self.assertEqual(self.log().returncode, 0)
        self.assertEqual(self.log(kind="past", odds=None).returncode, 0)

    def test_log_refuses_where_no_daily_check_runs(self):
        beat = Path(str(self.ledger) + ".last-settle.json")
        beat.write_text(json.dumps({"at": "2026-01-01T00:00:00Z"}), encoding="utf-8")
        self.assertIn("nobody would check", self.log().stderr)
        beat.unlink()
        self.assertEqual(self.log().returncode, 3)

    def test_code_scores_both_outcomes_and_the_odds(self):
        for odds in ("20", "90"):
            self.assertEqual(self.log(odds=odds).returncode, 0)
        _, early = self.settle("2030-01-09")
        self.assertTrue(all(r["happened"] is None and r["reason"] is None for r in early.values()))
        self.settle("2030-01-10")
        cal = self.calibration()["ops"]
        self.assertEqual((cal["right"], cal["wrong"]), (1, 1))
        self.assertAlmostEqual(cal["odds_miss"], (0.2**2 + 0.9**2) / 2, places=3)
        self.assertEqual(self.settle("2030-01-11")[1], {})

    def test_a_sign_before_the_due_date_scores_and_tells_a_person_once(self):
        fid = json.loads(self.log().stdout)["id"]
        self.metric.write_text("40\n", encoding="utf-8")
        sent = self.dir / "sent.txt"
        notifier = self.dir / "notify.py"
        notifier.write_text(f"import sys;open({str(sent)!r},'a').write('|'.join(sys.argv[1:])+chr(10))", encoding="utf-8")
        cmd = f"{sys.executable} {notifier}"
        _, rows = self.settle("2030-01-05", "--notify-cmd", cmd)
        self.assertTrue(rows[fid]["happened"])
        self.settle("2030-01-06", "--notify-cmd", cmd)
        lines = sent.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith(fid.replace("wf-", "whatif-") + "-sign|"))
        self.assertIn("Start the backup feed", lines[0])
        self.assertEqual(self.calibration()["ops"]["wrong"], 1)

    def test_an_open_alarm_tells_a_person_once_even_when_its_reading_changes(self):
        old = {
            "type": "fork", "id": "wf-old", "domain": "ops", "premise": "p", "sign": "s", "owner": "o", "move": "m",
            "due_date": "2030-01-20", "outcome": "open", "probe_cmd": f"cat {self.metric}", "probe_op": "gt",
            "probe_threshold": "0",
        }
        self.ledger.write_text(json.dumps(old) + "\n", encoding="utf-8")
        sent = self.dir / "sent"
        # Like the real inbox: the same key with different text is refused.
        notifier = self.dir / "inbox.py"
        notifier.write_text(
            f"import sys,pathlib\np=pathlib.Path({str(sent)!r}+sys.argv[1])\n"
            "if p.exists() and p.read_text()!=sys.argv[2]: sys.exit(3)\np.write_text(sys.argv[2])\n", encoding="utf-8",
        )
        for day, reading in (("2030-01-05", "84"), ("2030-01-06", "85")):
            self.metric.write_text(reading, encoding="utf-8")
            res, rows = self.settle(day, "--notify-cmd", f"{sys.executable} {notifier}")
            self.assertEqual((res.returncode, rows["wf-old"]["reason"]), (0, "sign"))

    def test_a_failed_notice_keeps_the_bet_open_and_fails_the_job(self):
        self.log()
        self.metric.write_text("40\n", encoding="utf-8")
        self.assertEqual(self.settle("2030-01-05", "--notify-cmd", "false")[0].returncode, 1)
        self.assertEqual(len(self.settle("2030-01-05")[1]), 1)

    def test_a_missed_due_date_or_dead_probe_goes_to_a_person_never_to_a_score(self):
        self.log()
        _, late = self.settle("2030-01-11")
        self.metric.unlink()
        _, broken = self.settle("2030-01-05")
        for rows, reason in ((late, "score"), (broken, "broken")):
            row = next(iter(rows.values()))
            self.assertEqual((row["happened"], row["reason"]), (None, reason))

    def test_old_entries_without_odds_alert_but_are_never_scored_by_code(self):
        old = {
            "type": "fork", "id": "wf-old", "domain": "ops", "premise": "p", "sign": "s", "owner": "o", "move": "m",
            "due_date": "2029-01-01", "outcome": "open", "probe_cmd": "echo 1", "probe_op": "ge", "probe_threshold": "1",
        }
        self.ledger.write_text(json.dumps(old) + "\n", encoding="utf-8")
        _, rows = self.settle("2030-01-05")
        self.assertEqual((rows["wf-old"]["happened"], rows["wf-old"]["reason"]), (None, "sign"))

    def test_a_memory_hungry_probe_breaks_alone_and_the_rest_still_run(self):
        switch = self.dir / "size.txt"
        switch.write_text("1", encoding="utf-8")
        hungry = f"python3 -c \"print(len(bytearray(int(open('{switch}').read()) * 2**30 // 8)) * 0 + 60)\""
        self.assertEqual(self.log(**{"probe-cmd": hungry}).returncode, 0)
        self.assertEqual(self.log().returncode, 0)
        switch.write_text("16", encoding="utf-8")
        _, rows = self.settle("2030-01-05")
        self.assertEqual([r["status"] for r in rows.values()], ["PROBE_ERROR", "CLEAR"])

    def test_probe_cannot_write_files_or_reach_system_sockets(self):
        target = self.dir / "written.txt"
        self.log(**{"probe-cmd": f"touch {target}; ls /run | wc -l", "probe-op": "gt", "probe-threshold": "0"})
        self.assertFalse(target.exists())
        self.assertEqual(len(self.settle("2030-01-05")[1]), 1)

    def test_due_hides_odds_miss_when_none_and_shows_when_present(self):
        past_id = json.loads(self.log(domain="ops", kind="past", odds=None).stdout)["id"]
        self.assertEqual(
            run_cli("score", "--ledger", str(self.ledger), "--id", past_id, "--outcome", "right").returncode,
            0,
        )
        bet_id = json.loads(self.log(domain="code", odds="20").stdout)["id"]
        self.assertEqual(
            run_cli("score", "--ledger", str(self.ledger), "--id", bet_id, "--outcome", "wrong").returncode,
            0,
        )
        out = run_cli("due", "--ledger", str(self.ledger), "--as-of", "2030-02-01").stdout
        self.assertIn("  Calibration [ops]: 1/1 right (100%)", out.splitlines())
        self.assertNotIn("odds miss None", out)
        self.assertIn("  Calibration [code]: 0/1 right (0%), odds miss 0.64 (0.25 = coin flip)", out.splitlines())

    def test_score_happened_flag_brier_and_validation(self):
        b_low_yes = json.loads(self.log(odds="20").stdout)["id"]
        b_low_no = json.loads(self.log(odds="20").stdout)["id"]
        b_high_yes = json.loads(self.log(odds="80").stdout)["id"]

        r1 = run_cli("score", "--ledger", str(self.ledger), "--id", b_low_yes, "--happened", "yes", "--json")
        self.assertEqual(r1.returncode, 0, msg=r1.stderr)
        d1 = json.loads(r1.stdout)
        self.assertIs(d1["happened"], True)
        self.assertEqual(d1["outcome"], "wrong")

        r2 = run_cli("score", "--ledger", str(self.ledger), "--id", b_low_no, "--happened", "no", "--json")
        self.assertEqual(r2.returncode, 0, msg=r2.stderr)
        d2 = json.loads(r2.stdout)
        self.assertIs(d2["happened"], False)
        self.assertEqual(d2["outcome"], "right")

        r3 = run_cli("score", "--ledger", str(self.ledger), "--id", b_high_yes, "--happened", "yes", "--json")
        self.assertEqual(r3.returncode, 0, msg=r3.stderr)
        d3 = json.loads(r3.stdout)
        self.assertIs(d3["happened"], True)
        self.assertEqual(d3["outcome"], "right")

        cal = self.calibration()["ops"]
        self.assertEqual((cal["right"], cal["wrong"]), (2, 1))
        self.assertAlmostEqual(cal["odds_miss"], round((0.64 + 0.04 + 0.04) / 3, 3), places=3)

        # Both --outcome and --happened, or neither, must exit 2
        both = run_cli(
            "score", "--ledger", str(self.ledger), "--id", b_low_yes, "--outcome", "right", "--happened", "yes"
        )
        self.assertEqual(both.returncode, 2)
        neither = run_cli("score", "--ledger", str(self.ledger), "--id", b_low_yes)
        self.assertEqual(neither.returncode, 2)

        # --happened requires odds on the entry
        no_odds_id = json.loads(self.log(domain="pastdom", kind="past", odds=None).stdout)["id"]
        no_odds = run_cli("score", "--ledger", str(self.ledger), "--id", no_odds_id, "--happened", "yes")
        self.assertEqual(no_odds.returncode, 2)

    def test_brier_prefers_explicit_happened_boolean(self):
        sys.path.insert(0, str(SCRIPT.parent))
        try:
            import whatif_ledger

            item = {"odds": 20, "outcome": "right", "happened": True}
            self.assertAlmostEqual(whatif_ledger._brier(item), 0.64, places=6)
            legacy = {"odds": 20, "outcome": "right"}
            self.assertAlmostEqual(whatif_ledger._brier(legacy), 0.04, places=6)
        finally:
            sys.path.pop(0)


class TestV23Upgrades(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.ledger = self.dir / "ledger.jsonl"

    def _log_manual(self, **over):
        args = {
            "domain": "ops", "kind": "shock", "premise": "Risk event happens",
            "verdict": "Act fast", "flip-point": "Signal clears", "sign": "metric > 5",
            "due-date": "2030-01-10", "owner": "ops", "move": "Apply shield",
            "weakest-link": "counted", "odds": "20", **over,
        }
        flat = [x for k, v in args.items() if v is not None for x in (f"--{k}", v)]
        return run_cli("log", "--ledger", str(self.ledger), "--allow-manual-settle", "--json", *flat)

    def test_all_worked_examples_pass_check_auto(self):
        doc = WORKED_EXAMPLES.read_text(encoding="utf-8")
        sections = re.split(r"(?m)^## Example \d+:.*$", doc)[1:]
        self.assertEqual(len(sections), 3)
        gears = []
        for idx, section in enumerate(sections, start=1):
            start = section.index("### What If")
            example = section[start:].strip()
            example = re.sub(r"\n---\s*$", "", example).strip()
            res = run_cli("check", "--gear", "auto", "--json", stdin_text=example)
            self.assertEqual(res.returncode, 0, msg=f"Example {idx}: {res.stdout}\n{res.stderr}")
            data = json.loads(res.stdout)
            self.assertTrue(data["ok"], msg=f"Example {idx}: {data}")
            self.assertEqual(data["errors"], [], msg=f"Example {idx}: {data['errors']}")
            gears.append(data["gear"])
        self.assertEqual(gears, ["spark", "full", "full"])

    def test_intervene_and_prevented_anti_gaming(self):
        ids = [json.loads(self._log_manual(odds="20").stdout)["id"] for _ in range(3)]
        # Blank --intervention rejected on both intervene and score
        self.assertEqual(
            run_cli("intervene", "--ledger", str(self.ledger), "--id", ids[0], "--intervention", "   ").returncode, 2
        )
        self.assertEqual(
            run_cli("score", "--ledger", str(self.ledger), "--id", ids[0], "--outcome", "prevented").returncode, 2
        )
        self.assertEqual(
            run_cli(
                "score", "--ledger", str(self.ledger), "--id", ids[0],
                "--outcome", "prevented", "--intervention", "  ",
            ).returncode,
            2,
        )
        # Missing fork rejected on intervene
        self.assertEqual(
            run_cli("intervene", "--ledger", str(self.ledger), "--id", "wf-missing", "--intervention", "Changed").returncode,
            1,
        )
        # Two scored directly as prevented, one intervened before outcome then scored wrong
        for fid in ids[:2]:
            rs = run_cli(
                "score", "--ledger", str(self.ledger), "--id", fid,
                "--outcome", "prevented", "--intervention", "Switched supplier before cutoff", "--json",
            )
            self.assertEqual(rs.returncode, 0, msg=rs.stderr)
            sdata = json.loads(rs.stdout)
            self.assertIs(sdata["testable"], False)
            self.assertIs(sdata["intervened_before_outcome"], False)

        ri = run_cli(
            "intervene", "--ledger", str(self.ledger), "--id", ids[2],
            "--intervention", "Added redundant queue prior to deadline", "--json",
        )
        self.assertEqual(ri.returncode, 0, msg=ri.stderr)
        rs3 = run_cli(
            "score", "--ledger", str(self.ledger), "--id", ids[2], "--outcome", "wrong", "--json",
        )
        self.assertEqual(rs3.returncode, 0, msg=rs3.stderr)
        self.assertIs(json.loads(rs3.stdout)["intervened_before_outcome"], True)
        # Intervening after scoring must exit 2
        self.assertEqual(
            run_cli("intervene", "--ledger", str(self.ledger), "--id", ids[2], "--intervention", "Too late").returncode, 2
        )

        # resolved == 0: no downgrade, null hit_rate/odds_miss, prevented_rate=1.0, worst_case_odds_miss=0.64
        d0 = json.loads(run_cli("due", "--ledger", str(self.ledger), "--as-of", "2030-02-01", "--json").stdout)
        cal0 = d0["calibration"]["ops"]
        self.assertEqual((cal0["right"], cal0["wrong"], cal0["resolved"], cal0["prevented"]), (0, 0, 0, 3))
        self.assertIsNone(cal0["hit_rate"])
        self.assertIsNone(cal0["odds_miss"])
        self.assertFalse(cal0["downgrade_confidence"])
        self.assertAlmostEqual(cal0["prevented_rate"], 1.0, places=3)
        self.assertAlmostEqual(cal0["worst_case_odds_miss"], 0.64, places=3)
        txt0 = run_cli("due", "--ledger", str(self.ledger), "--as-of", "2030-02-01").stdout
        self.assertIn("3 prevented", txt0)
        self.assertIn("worst-case", txt0)

        # Add 1 real testable right (odds=80 -> brier 0.04)
        real_id = json.loads(self._log_manual(odds="80").stdout)["id"]
        self.assertEqual(
            run_cli("score", "--ledger", str(self.ledger), "--id", real_id, "--outcome", "right").returncode, 0
        )
        cal1 = json.loads(run_cli("due", "--ledger", str(self.ledger), "--as-of", "2030-02-01", "--json").stdout)["calibration"]["ops"]
        self.assertEqual((cal1["right"], cal1["wrong"], cal1["resolved"], cal1["prevented"]), (1, 0, 1, 3))
        self.assertAlmostEqual(cal1["hit_rate"], 1.0, places=3)
        self.assertAlmostEqual(cal1["odds_miss"], 0.04, places=3)
        self.assertAlmostEqual(cal1["prevented_rate"], 0.75, places=3)
        self.assertAlmostEqual(cal1["worst_case_odds_miss"], round((0.64 * 3 + 0.04) / 4, 3), places=3)
        self.assertFalse(cal1["downgrade_confidence"])

    def test_structured_thresholds_contradiction_boundary_and_gap(self):
        overlap_json = (
            GOOD_OUTPUT
            + '\n{"pass_threshold": {"metric": "conversion", "op": ">=", "value": 3, "unit": "%", "checkpoint": "30d"}, '
            '"kill_threshold": {"metric": "conversion", "op": "<=", "value": 3, "unit": "%", "checkpoint": "30d"}}\n'
        )
        d1 = json.loads(run_cli("check", "--json", stdin_text=overlap_json).stdout)
        self.assertFalse(d1["ok"])
        self.assertTrue(any("contradictory" in e.lower() for e in d1["errors"]))

        kv_overlap = (
            GOOD_OUTPUT
            + "\n- Pass signal: metric=conversion, op=>=, value=3, unit=%, checkpoint=30d\n"
            + "- Kill rule: metric=conversion, op=<=, value=3, unit=%, checkpoint=30d\n"
        )
        d_kv = json.loads(run_cli("check", "--json", stdin_text=kv_overlap).stdout)
        self.assertFalse(d_kv["ok"])
        self.assertTrue(any("contradictory" in e.lower() for e in d_kv["errors"]))

        diff_cp = (
            GOOD_OUTPUT
            + "\n- Pass signal: metric=conversion, op=>=, value=3, unit=%, checkpoint=60d\n"
            + "- Kill rule: metric=conversion, op=<=, value=3, unit=%, checkpoint=30d\n"
        )
        d_cp = json.loads(run_cli("check", "--json", stdin_text=diff_cp).stdout)
        self.assertTrue(d_cp["ok"], msg=d_cp["errors"])

        gap_doc = (
            GOOD_OUTPUT
            + "\n- Pass signal: metric=lift, op=>=, value=2.2, unit=x, checkpoint=30d\n"
            + "- Kill rule: metric=lift, op=<, value=2.0, unit=x, checkpoint=30d\n"
        )
        d_gap = json.loads(run_cli("check", "--json", stdin_text=gap_doc).stdout)
        self.assertTrue(d_gap["ok"])
        self.assertTrue(any("inconclusive gap" in w.lower() for w in d_gap["warnings"]))

    def test_prose_contradiction_and_unrelated_percent_metrics(self):
        orig = (
            "- Pass signal: Runtime stays under 120s and `stale_amount_bugs=0` for 3 consecutive days.\n"
            "- Kill rule: Flip `use_cache=True` immediately if runtime exceeds 200s or live errors > 0."
        )
        self.assertIn(orig, GOOD_OUTPUT)

        bad_prose = GOOD_OUTPUT.replace(orig, "- Pass signal: lift > 3x\n- Kill rule: lift < 6x")
        d_bad = json.loads(run_cli("check", "--json", stdin_text=bad_prose).stdout)
        self.assertFalse(d_bad["ok"])
        self.assertTrue(any("contradictory" in e.lower() for e in d_bad["errors"]))

        unrelated = GOOD_OUTPUT.replace(
            orig, "- Pass signal: conversion >= 3% [= 1.5x target]\n- Kill rule: churn > 5%"
        )
        d_unrel = json.loads(run_cli("check", "--json", stdin_text=unrelated).stdout)
        self.assertTrue(d_unrel["ok"], msg=d_unrel["errors"])
        self.assertEqual(d_unrel["warnings"], [])

        ambiguous = GOOD_OUTPUT.replace(
            orig, "- Pass signal: signed revenue lift > 3x\n- Kill rule: total revenue < 6x"
        )
        d_amb = json.loads(run_cli("check", "--json", stdin_text=ambiguous).stdout)
        self.assertTrue(d_amb["ok"])
        self.assertTrue(any("overlapping" in w.lower() for w in d_amb["warnings"]))

    def test_break_even_validation(self):
        spark_tpl = """### What If (Spark)

**Plain answer:** Test one segment before changing prices everywhere.
**The number:** {num}
**Do now:** Run a split test. Pass signal: >= {p}x signed clients. Kill rule: < {k}x signed clients.{extra}

**Fork:** Drop our service fee from 30% to 15%{cost_note}.
**Counter-move:** Rivals match in two weeks.
**Flip point:** Lower delivery cost holds.
**Play next:** `zoom` | `counter` | `stack <X>` | `backsolve <goal>` | `arm` | `arena`
"""
        bad = spark_tpl.format(num="1.7x break-even volume.", p="2.5", k="2.0", extra="", cost_note=" (zero variable cost)")
        d_bad = json.loads(run_cli("check", "--gear", "spark", "--json", stdin_text=bad).stdout)
        self.assertFalse(d_bad["ok"])
        self.assertTrue(any("break-even mismatch" in e.lower() for e in d_bad["errors"]))

        profit_ok = spark_tpl.format(
            num="2.5x break-even volume.", p="2.8", k="2.5", extra="",
            cost_note="\nunit_cost_old=5, unit_cost_new=5",
        )
        # Put structured JSON cost line so unit_cost_old/unit_cost_new are explicitly parsed
        profit_ok = profit_ok.replace(
            "unit_cost_old=5, unit_cost_new=5",
            ' (with unit cost 5)',
        ) + '\n{"old_rate": 30, "new_rate": 15, "unit_cost_old": 5, "unit_cost_new": 5, "break_even": 2.5}\n'
        d_prof = json.loads(run_cli("check", "--gear", "spark", "--json", stdin_text=profit_ok).stdout)
        self.assertTrue(d_prof["ok"], msg=d_prof["errors"])

        kill_low = spark_tpl.format(num="2.0x break-even volume.", p="2.2", k="1.5", extra="", cost_note=" (zero variable cost)")
        d_low = json.loads(run_cli("check", "--gear", "spark", "--json", stdin_text=kill_low).stdout)
        self.assertFalse(d_low["ok"])
        self.assertTrue(any("strictly below break-even" in e.lower() for e in d_low["errors"]))

        kill_ramp = spark_tpl.format(
            num="2.0x break-even volume.", p="2.2", k="1.5",
            extra=" Early ramp checkpoint at day 7.", cost_note=" (zero variable cost)",
        )
        d_ramp = json.loads(run_cli("check", "--gear", "spark", "--json", stdin_text=kill_ramp).stdout)
        self.assertTrue(d_ramp["ok"], msg=d_ramp["errors"])
        self.assertTrue(any("below break-even" in w.lower() for w in d_ramp["warnings"]))

    def test_allow_manual_settle_flag(self):
        refused = run_cli(
            "log", "--ledger", str(self.ledger), "--domain", "ops", "--kind", "shock",
            "--premise", "P", "--verdict", "V", "--flip-point", "F", "--sign", "S",
            "--due-date", "2030-01-10", "--owner", "O", "--move", "M", "--weakest-link", "counted", "--odds", "20",
        )
        self.assertEqual(refused.returncode, 3)
        ok = self._log_manual()
        self.assertEqual(ok.returncode, 0, msg=ok.stderr)
        self.assertIn("manual settle mode", ok.stderr.lower())
        self.assertIs(json.loads(ok.stdout)["manual_settle"], True)

    def test_sandbox_unavailable_never_mentions_bypass(self):
        metric = self.dir / "m.txt"
        metric.write_text("60\n", encoding="utf-8")
        # Log valid probe entry while real bwrap is present
        r_log = self._log_manual(
            **{"probe-cmd": f"cat {metric}", "probe-op": "lt", "probe-threshold": "50"}
        )
        self.assertEqual(r_log.returncode, 0, msg=r_log.stderr)
        empty_bin = self.dir / "empty-bin"
        empty_bin.mkdir()
        env = {**os.environ, "PATH": str(empty_bin)}
        env.pop("WHATIF_ALLOW_UNSANDBOXED_PROBES", None)

        rd = run_cli("due", "--ledger", str(self.ledger), "--probe", "--json", env=env)
        self.assertEqual(rd.returncode, 0, msg=rd.stderr)
        data = json.loads(rd.stdout)
        self.assertEqual(data["probes"][0]["probe_status"], "SANDBOX_UNAVAILABLE")
        combined_due = (rd.stdout + rd.stderr).lower()
        for forbidden in ("unsandboxed", "--probe-mode", "whatif_allow_unsandboxed_probes"):
            self.assertNotIn(forbidden, combined_due)

        rl = run_cli(
            "log", "--ledger", str(self.ledger), "--allow-manual-settle",
            "--domain", "ops", "--kind", "shock", "--premise", "P", "--verdict", "V",
            "--flip-point", "F", "--sign", "S", "--due-date", "2030-01-10",
            "--owner", "O", "--move", "M", "--weakest-link", "counted", "--odds", "20",
            "--probe-cmd", f"cat {metric}", "--probe-op", "lt", "--probe-threshold", "50",
            env=env,
        )
        self.assertEqual(rl.returncode, 3)
        combined_log = (rl.stdout + rl.stderr).lower()
        self.assertIn("sandbox unavailable", combined_log)
        for forbidden in ("unsandboxed", "--probe-mode", "whatif_allow_unsandboxed_probes"):
            self.assertNotIn(forbidden, combined_log)

    def test_unsandboxed_requires_env_and_flag_and_warns(self):
        import shutil

        metric = self.dir / "m.txt"
        metric.write_text("60\n", encoding="utf-8")
        no_bwrap_bin = self.dir / "no-bwrap-bin"
        no_bwrap_bin.mkdir()
        for tool in ("sh", "cat"):
            src = shutil.which(tool)
            if src:
                (no_bwrap_bin / tool).symlink_to(src)
        base_env = {**os.environ, "PATH": str(no_bwrap_bin)}
        base_env.pop("WHATIF_ALLOW_UNSANDBOXED_PROBES", None)

        # Blocked without env var on log, due, settle
        for args in (
            ["log", "--ledger", str(self.ledger), "--allow-manual-settle", "--probe-mode", "unsandboxed",
             "--domain", "ops", "--kind", "shock", "--premise", "P", "--verdict", "V", "--flip-point", "F",
             "--sign", "S", "--due-date", "2030-01-10", "--owner", "O", "--move", "M",
             "--weakest-link", "counted", "--odds", "20", "--probe-cmd", "echo 60",
             "--probe-op", "lt", "--probe-threshold", "50"],
            ["due", "--ledger", str(self.ledger), "--probe", "--probe-mode", "unsandboxed"],
            ["settle", "--ledger", str(self.ledger), "--probe-mode", "unsandboxed"],
        ):
            r = run_cli(*args, env=base_env)
            self.assertEqual(r.returncode, 2, msg=f"{args[0]}: {r.stderr}")

        # Allowed only when env var=1 AND flag passed, with loud stderr warning
        allow_env = {**base_env, "WHATIF_ALLOW_UNSANDBOXED_PROBES": "1"}
        r_ok = run_cli(
            "log", "--ledger", str(self.ledger), "--allow-manual-settle", "--probe-mode", "unsandboxed",
            "--domain", "ops", "--kind", "shock", "--premise", "P", "--verdict", "V", "--flip-point", "F",
            "--sign", "S", "--due-date", "2030-01-10", "--owner", "O", "--move", "M",
            "--weakest-link", "counted", "--odds", "20", "--probe-cmd", f"cat {metric}",
            "--probe-op", "lt", "--probe-threshold", "50", "--json",
            env=allow_env,
        )
        self.assertEqual(r_ok.returncode, 0, msg=r_ok.stderr)
        self.assertIn("UNSANDBOXED", r_ok.stderr)

        r_due = run_cli(
            "due", "--ledger", str(self.ledger), "--probe", "--probe-mode", "unsandboxed", "--json",
            env=allow_env,
        )
        self.assertEqual(r_due.returncode, 0, msg=r_due.stderr)
        self.assertIn("UNSANDBOXED", r_due.stderr)
        self.assertEqual(json.loads(r_due.stdout)["probes"][0]["probe_status"], "CLEAR")


if __name__ == "__main__":
    unittest.main()
