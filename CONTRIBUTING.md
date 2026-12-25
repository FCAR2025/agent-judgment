# Contributing to `agent-judgment`

Thanks for helping sharpen agent judgment with real, reproducible cases.

The highest-value contribution is turning an **anonymized real agent failure** into a paired benchmark scenario (plus a one-fact flip or no-flip control) so every claim stays testable.

## 1. Submit a Failure First (No PR Required)

Open an issue using [`.github/ISSUE_TEMPLATE/judgment-failure.yml`](.github/ISSUE_TEMPLATE/judgment-failure.yml) with:

- Anonymized failure summary
- Primary capability category (from the 10 benchmark categories)
- Exact verified facts
- Poor agent output (anonymized)
- One-fact flip control (change one fact or tone cue)
- Expected behavior (and concrete pass/kill criteria where relevant)
- Confirmation that no PII, secrets, or proprietary data appear anywhere in the report

## 2. Turn a Failure into a Paired Scenario

To open a PR adding a scenario directly to [`benchmarks/scenarios.json`](benchmarks/scenarios.json):

1. **Deterministic case (`deterministic_cases`):**
   - Add a clear `id`, `kind`, `description`, `input`, and **independently hand-computed** `expected` values.
   - Include a flip **and** no-flip control when testing thresholds, deadlines, or evidence sensitivity.
   - If you add a new `kind`, keep the handler in `benchmarks/run_benchmark.py` focused (`< 100` lines).
2. **Live ablation case (`live_cases`):**
   - Add paired entries sharing a `pair_group` with `category`, `capability_label`, `pair_type` (`flip` or `no_flip`), `variant` (`a` / `b`), `changed_fact`, `facts`, `prompt`, `expected_behavior`, and `expected_signals`.
   - Keep `facts` identical across `no_flip` tone-pressure pairs and vary only one fact across `flip` pairs.
   - Score outputs cleanly against `rubric.json`; report all Wins, Ties, and Losses without cherry-picking single runs.

## 3. Code & Zero-Leak Rules

- **Stdlib-only Python 3.10+:** Do not add required third-party packages.
- **Size limits:** Keep every source file under `1,000` lines and every function under `100` lines.
- **Zero-leak rule:** Never commit company names, internal status footers, custom CRM field names, personal emails (use `example.com` or `noreply` placeholders), local absolute home paths, API keys, tokens, or private model identifiers.
- **Offline playground:** Keep `playground/index.html` strictly self-contained with zero external URLs or CDN loads.
- **Never commit generated files:** Exclude `dist/`, `__pycache__/`, `.pytest_cache/`, and live benchmark transcripts.

## 4. Required Local Checks

Run these before opening a pull request:

```bash
python3 -m py_compile benchmarks/run_benchmark.py tools/build_release.py tools/sync_skills.py tests/test_release_packaging.py
pytest -q skills/whats-next/scripts skills/what-if/scripts tests/test_release_packaging.py
python3 benchmarks/run_benchmark.py --mode deterministic
python3 tools/build_release.py --out-dir dist
```
