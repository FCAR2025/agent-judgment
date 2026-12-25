import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parent / "whatif_arena.py"


def run_arena(*args, env=None):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )


class TestWhatIfArena(unittest.TestCase):
    def test_dry_run_builds_blind_isolated_prompts(self):
        with tempfile.TemporaryDirectory() as tmp:
            facts = Path(tmp) / "facts.md"
            facts.write_text("- 4 rivals charge 30%.\n- Same county list.\n", encoding="utf-8")
            res = run_arena(
                "--facts-file", str(facts),
                "--premise", "Drop contingency fee from 30% to 15%",
                "--bull", "codex",
                "--adversary", "claude",
                "--dry-run",
                "--json",
            )
            self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data["bull"]["lane"], "codex")
            self.assertEqual(data["adversary"]["lane"], "claude")
            self.assertIn("4 rivals charge 30%", data["bull"]["prompt"])
            self.assertIn("4 rivals charge 30%", data["adversary"]["prompt"])
            # Blindness check: neither prompt reveals the opponent's output or identity
            self.assertNotIn("claude", data["bull"]["prompt"].lower())
            self.assertNotIn("codex", data["adversary"]["prompt"].lower())
            self.assertIn("Breakthrough Bull", data["bull"]["prompt"])
            self.assertIn("Ruthless Counter-Player", data["adversary"]["prompt"])

    def test_mock_run_returns_both_blind_sides_and_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            facts = Path(tmp) / "facts.md"
            facts.write_text("- 4 rivals charge 30%.\n", encoding="utf-8")
            mocks = json.dumps({
                "bull": "Bull view: 15% doubles close rate if AI cuts cost per file by 60%.",
                "adversary": "Adversary view: Rivals match 15% in 14 days and attack credibility.",
            })
            res = run_arena(
                "--facts-file", str(facts),
                "--premise", "Drop fee from 30% to 15%",
                "--bull", "codex",
                "--adversary", "claude",
                "--mock-json", mocks,
                "--json",
            )
            self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data["bull"]["exit_code"], 0)
            self.assertEqual(data["adversary"]["exit_code"], 0)
            self.assertIn("AI cuts cost", data["bull"]["output"])
            self.assertIn("Rivals match 15%", data["adversary"]["output"])

    def test_rejects_unknown_lane(self):
        with tempfile.TemporaryDirectory() as tmp:
            facts = Path(tmp) / "facts.md"
            facts.write_text("- Fact 1\n", encoding="utf-8")
            res = run_arena(
                "--facts-file", str(facts),
                "--premise", "Test",
                "--bull", "nonexistent-lane",
                "--adversary", "claude",
                "--dry-run",
            )
            self.assertNotEqual(res.returncode, 0)

    def test_dry_run_prompts_require_v22_answer_first_top(self):
        with tempfile.TemporaryDirectory() as tmp:
            facts = Path(tmp) / "facts.md"
            facts.write_text("- 4 rivals operate on the same list.\n", encoding="utf-8")
            res = run_arena(
                "--facts-file", str(facts),
                "--premise", "Halve the service fee in one county",
                "--bull", "codex",
                "--adversary", "claude",
                "--dry-run",
                "--json",
            )
            self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
            data = json.loads(res.stdout)
            for side, other in (("bull", "claude"), ("adversary", "codex")):
                prompt = data[side]["prompt"]
                self.assertIn("v2.3", prompt)
                for header in ("**Plain answer:**", "**The number:**", "**Do now:**"):
                    self.assertIn(header, prompt)
                self.assertNotIn(other, prompt.lower())

    def test_mock_run_text_output_matches_v22_arena_contract(self):
        ledger_script = Path(__file__).parent / "whatif_ledger.py"
        with tempfile.TemporaryDirectory() as tmp:
            facts = Path(tmp) / "facts.md"
            facts.write_text("- 4 rivals operate on the same list.\n", encoding="utf-8")
            out_dir = Path(tmp) / "out"
            mocks = json.dumps({
                "bull": "Automation lowers unit effort so half fee expands volume.",
                "adversary": "Rivals match within 14 days and challenge quality.",
            })
            res = run_arena(
                "--facts-file", str(facts),
                "--premise", "Halve the service fee in one county",
                "--bull", "codex",
                "--adversary", "claude",
                "--mock-json", mocks,
                "--out-dir", str(out_dir),
            )
            self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
            expected_headers = (
                "### What If (Arena)",
                "**Plain answer:**",
                "**The number:**",
                "**Do now:**",
                "**Play next:**",
                "---",
                "**Receipts:**",
                "**Fork:**",
                "**Pinned Base World:**",
                "**Lane A (Breakthrough Bull):**",
                "**Lane B (Ruthless Counter-Player):**",
                "**Collision Point:**",
                "**Distinguishing Test:**",
                "**Lanes:**",
            )
            positions = [res.stdout.index(h) for h in expected_headers]
            self.assertEqual(positions, sorted(positions))
            check = subprocess.run(
                [sys.executable, str(ledger_script), "check", "--gear", "arena", "--json"],
                input=res.stdout,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(check.returncode, 0, msg=check.stdout + check.stderr)
            self.assertTrue(json.loads(check.stdout)["ok"])

            # Backsolve mode uses **Goal:** instead of **Fork:**
            bs = run_arena(
                "--facts-file", str(facts),
                "--premise", "Double filed claims in 90 days",
                "--mode", "backsolve",
                "--bull", "codex",
                "--adversary", "claude",
                "--mock-json", mocks,
            )
            self.assertEqual(bs.returncode, 0, msg=bs.stdout + bs.stderr)
            self.assertIn("**Goal:** Double filed claims in 90 days", bs.stdout)
            bs_check = subprocess.run(
                [sys.executable, str(ledger_script), "check", "--gear", "arena", "--json"],
                input=bs.stdout,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(bs_check.returncode, 0, msg=bs_check.stdout + bs_check.stderr)

    def test_portable_defaults_no_hardcoded_models_or_host_paths(self):
        import re

        src = SCRIPT.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"/(?:home|Users|opt)/", src))
        sys.path.insert(0, str(SCRIPT.parent))
        try:
            import whatif_arena

            for lane in ("codex", "claude", "gemini", "muse"):
                cmd, _, _ = whatif_arena._build_lane_command(
                    lane, None, None, Path("out.md"), Path("prompt.md"), "."
                )
                self.assertNotIn("--model", cmd, msg=lane)
                self.assertNotIn("-m", cmd, msg=lane)
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as tmp:
            facts = Path(tmp) / "facts.md"
            facts.write_text("- Fact A\n", encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if not k.startswith("WHATIF_")}
            res = run_arena(
                "--facts-file", str(facts),
                "--premise", "Test defaults",
                "--bull", "codex",
                "--adversary", "claude",
                "--dry-run",
                "--json",
                env=env,
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data["workspace"], str(Path.cwd()))
            self.assertIsNone(data["bull"]["model"])
            self.assertIsNone(data["adversary"]["model"])
            self.assertNotIn("Privacy notice:", res.stderr)

    def test_gemini_lane_dry_run_and_model_env_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            facts = Path(tmp) / "facts.md"
            facts.write_text("- 2 servers at peak load\n", encoding="utf-8")
            env = {**os.environ, "WHATIF_GEMINI_MODEL": "env-gem-model", "WHATIF_MUSE_MODEL": "env-muse-model"}
            res = run_arena(
                "--facts-file", str(facts),
                "--premise", "Remove warm standby",
                "--bull", "gemini",
                "--adversary", "muse",
                "--dry-run",
                "--json",
                env=env,
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data["bull"]["lane"], "gemini")
            self.assertEqual(data["bull"]["model"], "env-gem-model")
            self.assertEqual(data["adversary"]["model"], "env-muse-model")
            self.assertNotIn("muse", data["bull"]["prompt"].lower())
            self.assertNotIn("gemini", data["adversary"]["prompt"].lower())

            override = run_arena(
                "--facts-file", str(facts),
                "--premise", "Remove warm standby",
                "--bull", "gemini",
                "--bull-model", "cli-gem-model",
                "--adversary", "claude-sonnet",
                "--dry-run",
                "--json",
                env={k: v for k, v in env.items() if k != "WHATIF_CLAUDE_MODEL"},
            )
            self.assertEqual(override.returncode, 0, msg=override.stderr)
            odata = json.loads(override.stdout)
            self.assertEqual(odata["bull"]["model"], "cli-gem-model")
            self.assertEqual(odata["adversary"]["model"], "sonnet")

    def test_custom_argv_execution_truncation_and_privacy_notice(self):
        with tempfile.TemporaryDirectory() as tmp:
            facts = Path(tmp) / "facts.md"
            facts.write_text("- 4 rivals charge 30%.\n", encoding="utf-8")
            # Missing or malformed custom argv rejected with exit 2
            bad_missing = run_arena(
                "--facts-file", str(facts), "--premise", "Test",
                "--bull", "custom", "--adversary", "claude", "--dry-run",
            )
            self.assertEqual(bad_missing.returncode, 2)
            bad_json = run_arena(
                "--facts-file", str(facts), "--premise", "Test",
                "--bull", "custom", "--bull-argv", '"not-a-list"',
                "--adversary", "claude", "--dry-run",
            )
            self.assertEqual(bad_json.returncode, 2)

            bull_argv = json.dumps([sys.executable, "-c", "import sys; s=sys.stdin.read(); print('BULL:' + str(len(s)))"])
            adv_argv = json.dumps([sys.executable, "-c", "import sys; sys.stdin.read(); print('A' * 80000)"])
            res = run_arena(
                "--facts-file", str(facts),
                "--premise", "Drop fee from 30% to 15%",
                "--bull", "custom", "--bull-argv", bull_argv,
                "--adversary", "custom", "--adversary-argv", adv_argv,
                "--json",
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            self.assertIn("Privacy notice:", res.stderr)
            data = json.loads(res.stdout)
            self.assertEqual(data["bull"]["exit_code"], 0)
            self.assertTrue(data["bull"]["output"].startswith("BULL:"))
            self.assertIn("[truncated at 64 KiB]", data["adversary"]["output"])

            # Mock runs must NOT emit the vendor privacy notice
            mock = run_arena(
                "--facts-file", str(facts), "--premise", "Test",
                "--bull", "codex", "--adversary", "claude",
                "--mock-json", json.dumps({"bull": "ok", "adversary": "ok"}),
            )
            self.assertEqual(mock.returncode, 0, msg=mock.stderr)
            self.assertNotIn("Privacy notice:", mock.stderr)


if __name__ == "__main__":
    unittest.main()
