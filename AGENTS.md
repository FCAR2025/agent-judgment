# Contributor Guide (`AGENTS.md`)

Canonical instructions for contributors and coding agents working in `agent-judgment`.

## Repository Scope

This repository ships two standalone, Agent Skills-compatible packages plus a reproducible benchmark and offline playground:

- `skills/whats-next/` — Converge: prioritize remaining work, recommend Fast vs. Deep, and close out cleanly.
- `skills/what-if/` — Diverge: test counterfactuals, reverse-backsolve big goals, check assumptions, and run blind two-model debates.
- `benchmarks/` — Offline algorithmic regression suite (`--mode deterministic`) and live 4-condition ablation harness (`--mode live`, `--mode score`).
- `playground/` — Self-contained, zero-external-URL HTML/CSS/JS interactive simulator (`playground/index.html`).
- `.github/ISSUE_TEMPLATE/judgment-failure.yml` — Community failure-to-benchmark intake form.

Read [docs/DESIGN-SPEC.md](docs/DESIGN-SPEC.md) before changing scorer formulas, ledger rules, CLI contracts, or packaging behavior, and [CONTRIBUTING.md](CONTRIBUTING.md) before adding benchmark scenarios.

## Code & Size Limits

- Keep Python scripts stdlib-only (Python 3.10+). Do not add required third-party dependencies (`PyYAML`, etc.).
- Keep every source file under `1,000` lines and every function under `100` lines.
- Fail fast (`ValueError` / exit code `2`) on invalid inputs instead of guessing or silently dropping errors.
- Keep both skills independently installable; cross-skill handoffs must stay optional.
- Keep `playground/index.html` strictly self-contained with zero external URLs (`http://`, `https://`, CDNs, external fonts, images, or scripts).

## Agent Skills Spec Rules

- Each skill lives under `skills/<skill-name>/` with a root `SKILL.md`.
- YAML frontmatter must include `name` (matching the directory name) and a non-empty `description`.
- Keep all markdown links relative and resolving inside that skill directory.
- Keep `skills/whats-next/SKILL.md` at or below `7,168` bytes UTF-8.
- Keep `skills/what-if/SKILL.md` concise (`<= 11 KB`) by moving verbose detail into `references/`.

## Zero-Leak Policy

Never commit:

- Company names, internal status footers, custom CRM field names, or private operational notes.
- Personal email addresses (use `example.com` or `noreply` placeholders when needed).
- Local absolute home paths (Unix or Windows user directories) or machine-specific paths.
- API keys, tokens, credentials, or private model identifiers.

Public leak tests in `tests/test_release_packaging.py` check generic patterns only; keep any private blocklist outside this repository.

## Required Verification

Run before opening a pull request:

```bash
python3 -m py_compile benchmarks/run_benchmark.py tools/build_release.py tools/sync_skills.py tests/test_release_packaging.py
pytest -q skills/whats-next/scripts skills/what-if/scripts tests/test_release_packaging.py
python3 benchmarks/run_benchmark.py --mode deterministic
python3 tools/build_release.py --out-dir dist
```

## Safety Rules

- `whatif_ledger.py` probes default to `--probe-mode sandbox`; never document or automate silent sandbox bypasses.
- Never run `tools/sync_skills.py --delete-stale` without explicit user intent; `--dry-run` is the default.
- Never commit generated `dist/`, `__pycache__/`, `.pytest_cache/`, or live benchmark transcripts.
