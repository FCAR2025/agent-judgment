"""Targeted regression tests for benchmarks/blinding.py."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_sanitize():
    blinding_path = REPO_ROOT / "benchmarks" / "blinding.py"
    spec = importlib.util.spec_from_file_location("agent_judgment_blinding_unit", blinding_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.sanitize_blind_transcript


def test_empty_json_values_and_object_tokens_preserve_answers() -> None:
    sanitize = _load_sanitize()
    targets = ["whats-next", "what-if"]
    cases = (
        ('{"skill_activated": [], "answer": "Do not deploy"}\n', '{"answer": "Do not deploy"}\n'),
        ('{"skill_activated": "", "answer": "Do not deploy"}\n', '{"answer": "Do not deploy"}\n'),
        (
            '{"tokens_used": {"input": 1200, "output": 300}, "answer": "Do not deploy"}\n',
            '{"answer": "Do not deploy"}\n',
        ),
        ("(TOKENS_USED: not reported) Do not deploy.\n", "Do not deploy.\n"),
        ("TOKENS_USED: not reported | Decision: do not deploy\n", "Decision: do not deploy\n"),
    )
    for inp, exp in cases:
        assert sanitize(inp, targets) == exp, f"{inp!r} != {exp!r}"


def test_wrapped_continuations_and_empty_non_json_values() -> None:
    sanitize = _load_sanitize()
    targets = ["whats-next", "what-if"]
    exact_cases = (
        ("**SKILL_ACTIVATED: whats-next, not safe to deploy**\n", "**not safe to deploy**\n"),
        ("**SKILL_ACTIVATED: whats-next and do not deploy**\n", "**and do not deploy**\n"),
        ("**SKILL_ACTIVATED: rival-a, rival-b**\n", ""),
        ("SKILL_ACTIVATED: []\n", ""),
        ("SKILL_ACTIVATED: ()\n", ""),
        ('SKILL_ACTIVATED: ""\n', ""),
        ("TOKENS_USED: 1200-1500\n", ""),
        ("TOKENS_USED: 1.2 million\n", ""),
    )
    for inp, exp in exact_cases:
        assert sanitize(inp, targets) == exp, f"{inp!r} != {exp!r}"


def test_multiline_json_array_closing_same_line_and_linear_timing() -> None:
    sanitize = _load_sanitize()
    targets = ["whats-next", "what-if"]
    ml_json = '{\n  "skill_activated": [\n    "whats-next",\n    "what-if"],\n  "answer": "ok"\n}\n'
    assert sanitize(ml_json, targets) == '{\n  "answer": "ok"\n}\n'

    t0 = time.monotonic()
    unclosed = '"skill_activated": [' * 500 + "\n"
    assert sanitize(unclosed, targets) == ""
    assert sanitize("- " * 5000 + "SKILL_ACTIVATED: whats-next\n", targets) == ""
    assert sanitize("TOKENS_USED: {, " * 500 + "\n", targets) == ""
    assert (time.monotonic() - t0) < 0.5


def test_comma_grouping_containers_ranges_dashes_and_multiline_objects() -> None:
    sanitize = _load_sanitize()
    targets = ["whats-next", "what-if"]
    exact_cases = (
        ("TOKENS_USED: approximately 1,200\n", ""),
        ("TOKENS_USED: around 1,200 tokens\n", ""),
        ("TOKENS_USED: input 1200, output 300\n", ""),
        ("SKILL_ACTIVATED: {whats-next, what-if}\n", ""),
        ("SKILL_ACTIVATED: [whats-next@1.0, what-if@1.0]\n", ""),
        ("TOKENS_USED: 1200 - 1500 tokens\n", ""),
        ("TOKENS_USED: 1200 - 3 blockers remain, do not deploy\n", "3 blockers remain, do not deploy\n"),
        ("TOKENS_USED: 1200 — 2 of 3 checks failed\n", "2 of 3 checks failed\n"),
        ("TOKENS_USED: not reported - Decision: do not deploy\n", "Decision: do not deploy\n"),
        ("TOKENS_USED: not reported — do not deploy\n", "do not deploy\n"),
        ("SKILL_ACTIVATED: ``whats-next``\n", ""),
        ("**SKILL_ACTIVATED: whats-next | NO-GO**\n", "**NO-GO**\n"),
        (
            '{\n  "tokens_used": {\n    "input": 1200,\n    "output": 300\n  },\n  "answer": "ok"\n}\n',
            '{\n  "answer": "ok"\n}\n',
        ),
        (
            '{\n  "skill_activated": [\n    "whats-next"], "answer": "ok"}\n',
            '{\n"answer": "ok"}\n',
        ),
    )
    for inp, exp in exact_cases:
        assert sanitize(inp, targets) == exp, f"{inp!r} != {exp!r}"


def test_json_remainder_container_fallback_ranges_labels_and_nested_objects() -> None:
    sanitize = _load_sanitize()
    targets = ["whats-next", "what-if"]
    exact_cases = (
        (
            '{\n  "tokens_used": {\n    "input": 1200\n  }, "skill_activated": ["whats-next"], "answer": "ok"}\n',
            '{\n"answer": "ok"}\n',
        ),
        (
            '{\n  "skill_activated": [\n    "whats-next"], "tokens_used": 1200, "answer": "ok"}\n',
            '{\n"answer": "ok"}\n',
        ),
        ("SKILL_ACTIVATED: [whats-next (v1.2)] Do not deploy\n", "Do not deploy\n"),
        ('SKILL_ACTIVATED: {"name": "whats-next"} Do not deploy\n', "Do not deploy\n"),
        ("SKILL_ACTIVATED: [whats-next. Decision: do not deploy.\n", "Decision: do not deploy.\n"),
        ("TOKENS_USED: not reported (hidden. Decision: do not deploy.\n", "Decision: do not deploy.\n"),
        ("TOKENS_USED: 1200 - 1500\n", ""),
        ("TOKENS_USED: input=1200 output=300\n", ""),
        ("TOKENS_USED: input 1200 and output 300\n", ""),
        (
            '{\n  "tokens_used": {\n    "details": {\n      "input": 1200, "output": 300\n    },\n    "total": 1500\n  }, "answer": "ok"\n}\n',
            '{\n"answer": "ok"\n}\n',
        ),
    )
    for inp, exp in exact_cases:
        assert sanitize(inp, targets) == exp, f"{inp!r} != {exp!r}"

    t0 = time.monotonic()
    assert sanitize("TOKENS_USED: input" + " " * 10000 + "x\n", targets) == ""
    assert (time.monotonic() - t0) < 0.5


def test_spaced_ranges_compare_bounds_and_mismatched_closer_preserves_answer() -> None:
    sanitize = _load_sanitize()
    targets = ["whats-next", "what-if"]
    exact_cases = (
        ("TOKENS_USED: 1200 - 1500 SKILL_ACTIVATED: whats-next\n", ""),
        ("TOKENS_USED: 1200 - 1500 (estimated)\n", "(estimated)\n"),
        ("TOKENS_USED: 1200 - 3, not 4, services fail.\n", "3, not 4, services fail.\n"),
        ("TOKENS_USED: 1200 - 1. Do not deploy\n", "1. Do not deploy\n"),
        ("TOKENS_USED: 1200 tokens - 1500 rows affected\n", "1500 rows affected\n"),
        ("TOKENS_USED: 900 - 1.2k\n", ""),
    )
    for inp, exp in exact_cases:
        assert sanitize(inp, targets) == exp, f"{inp!r} != {exp!r}"
    mismatched = sanitize("SKILL_ACTIVATED: [whats-next (v1.2] Do not deploy\n", targets)
    assert "Do not deploy" in mismatched and "whats-next" not in mismatched
