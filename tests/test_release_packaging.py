"""Release packaging, Agent Skills spec, hygiene, sync, and benchmark harness tests."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import zipfile
from html.parser import HTMLParser
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_ROOT = REPO_ROOT / "skills"
TOOLS_ROOT = REPO_ROOT / "tools"
BUILD_SCRIPT = TOOLS_ROOT / "build_release.py"
SYNC_SCRIPT = TOOLS_ROOT / "sync_skills.py"
BENCH_SCRIPT = REPO_ROOT / "benchmarks" / "run_benchmark.py"
PLAYGROUND_HTML = REPO_ROOT / "playground" / "index.html"

SKILL_NAMES = ("whats-next", "what-if")
EXCLUDED_JUNK_PARTS = frozenset({"__pycache__", ".pytest_cache", ".omx", ".omc", ".git", ".DS_Store"})
EXCLUDED_SUFFIXES = frozenset({".pyc", ".pyo"})
SCAN_TARGETS = (
    "skills",
    "benchmarks",
    "docs",
    "tools",
    "tests",
    "playground",
    "README.md",
    "AGENTS.md",
    "CONTRIBUTING.md",
    "CHANGELOG.md",
    ".github",
)
SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-]+)@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`\n]+`")


def _parse_yaml_frontmatter(text: str) -> dict[str, str]:
    """Stdlib-only YAML frontmatter parser for flat Agent Skills metadata."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("Missing opening YAML frontmatter delimiter '---'")
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise ValueError("Missing closing YAML frontmatter delimiter '---'")

    data: dict[str, str] = {}
    i = 1
    while i < end_idx:
        raw = lines[i]
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if "\t" in raw:
            raise ValueError(f"Tabs are not allowed in YAML frontmatter line {i + 1}")
        if ":" not in raw:
            raise ValueError(f"Malformed YAML frontmatter line {i + 1}: {raw!r}")
        key, val = raw.split(":", 1)
        key = key.strip()
        val = val.strip()
        if not key or key in data:
            raise ValueError(f"Invalid or duplicate YAML key {key!r} at line {i + 1}")
        if val in (">", "|", ">-", "|-"):
            block: list[str] = []
            i += 1
            while i < end_idx and (lines[i].startswith("  ") or not lines[i].strip()):
                block.append(lines[i].strip())
                i += 1
            joiner = " " if val.startswith(">") else "\n"
            data[key] = joiner.join(b for b in block if b).strip()
            continue
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            val = val[1:-1]
        data[key] = val
        i += 1
    return data


def _strip_code_from_markdown(text: str) -> str:
    without_fences = FENCED_CODE_RE.sub("", text)
    return INLINE_CODE_RE.sub("", without_fences)


def _extract_relative_links(md_text: str) -> list[str]:
    cleaned = _strip_code_from_markdown(md_text)
    links: list[str] = []
    for match in MD_LINK_RE.finditer(cleaned):
        raw = match.group(1).strip().split()[0]
        if raw.startswith(("http://", "https://", "mailto:", "#")):
            continue
        target = raw.split("#", 1)[0]
        if target:
            links.append(target)
    return links


def _build_generic_leak_patterns() -> list[tuple[str, re.Pattern[str]]]:
    unix_h = "/" + "ho" + "me/" + r"[A-Za-z0-9._-]+/"
    mac_u = "/" + "Us" + "ers/" + r"[A-Za-z0-9._-]+/"
    win_u = "C:" + r"\\" + "Us" + "ers" + r"\\" + r"[A-Za-z0-9._-]+"
    gh_tok = "gh" + "p_" + r"[A-Za-z0-9]{20,}"
    sk_tok = "s" + "k-" + r"[A-Za-z0-9_-]{20,}"
    aws_tok = "AK" + "IA" + r"[0-9A-Z]{16}"
    goog_tok = "AI" + "za" + r"[0-9A-Za-z_-]{20,}"
    return [
        ("unix_home_path", re.compile(unix_h)),
        ("macos_home_path", re.compile(mac_u)),
        ("windows_user_path", re.compile(win_u, re.IGNORECASE)),
        ("github_token", re.compile(gh_tok)),
        ("api_sk_token", re.compile(sk_tok)),
        ("aws_access_key", re.compile(aws_tok)),
        ("google_api_key", re.compile(goog_tok)),
    ]


def _scan_text_for_leaks(text: str, patterns: list[tuple[str, re.Pattern[str]]]) -> list[str]:
    hits: list[str] = []
    for label, regex in patterns:
        if regex.search(text):
            hits.append(label)
    for match in EMAIL_RE.finditer(text):
        local_part = match.group(1).lower()
        domain = match.group(2).lower()
        if "noreply" in local_part:
            continue
        if domain in ("example.com", "example.org", "example.net"):
            continue
        if domain.endswith((".example.com", ".example.org", ".example.net")):
            continue
        hits.append(f"unexpected_email({domain})")
    return hits


def _iter_scan_files() -> list[Path]:
    files: list[Path] = []
    for target in SCAN_TARGETS:
        path = REPO_ROOT / target
        if path.is_file():
            files.append(path)
        elif path.is_dir():
            for child in sorted(path.rglob("*")):
                rel_parts = set(child.relative_to(REPO_ROOT).parts)
                if rel_parts & EXCLUDED_JUNK_PARTS:
                    continue
                if child.is_file() and child.suffix.lower() not in EXCLUDED_SUFFIXES:
                    files.append(child)
    return files


def _clean_env(tmp_home: Path) -> dict[str, str]:
    tmp_home.mkdir(parents=True, exist_ok=True)
    return {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(tmp_home),
        "PYTHONDONTWRITEBYTECODE": "1",
        "TMPDIR": str(tmp_home),
    }


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _extract_and_verify_zip(zip_path: Path, skill: str, dest: Path) -> Path:
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        top_dirs = {name.split("/", 1)[0] for name in names}
        assert top_dirs == {skill}, f"{zip_path.name} top dirs={sorted(top_dirs)}"
        for name in names:
            parts = set(name.split("/"))
            assert not (parts & EXCLUDED_JUNK_PARTS), f"excluded junk in ZIP: {name}"
            assert Path(name).suffix.lower() not in EXCLUDED_SUFFIXES, f"pyc/pyo in ZIP: {name}"
        zf.extractall(dest)
    assert sorted(p.name for p in dest.iterdir()) == [skill]
    return dest / skill


@pytest.mark.parametrize("skill", SKILL_NAMES)
def test_agent_skills_spec_compliance(skill: str) -> None:
    skill_dir = SKILLS_ROOT / skill
    skill_md = skill_dir / "SKILL.md"
    assert skill_md.is_file(), f"Missing {skill_md}"
    meta = _parse_yaml_frontmatter(skill_md.read_text(encoding="utf-8"))
    assert meta.get("name") == skill
    assert SKILL_NAME_RE.match(meta["name"]) and len(meta["name"]) <= 64
    desc = meta.get("description", "").strip()
    assert desc and len(desc) <= 1024

    md_files = [skill_md]
    refs_dir = skill_dir / "references"
    if refs_dir.is_dir():
        md_files.extend(sorted(refs_dir.glob("*.md")))
    root_resolved = skill_dir.resolve()
    for md_path in md_files:
        for rel_target in _extract_relative_links(md_path.read_text(encoding="utf-8")):
            resolved = (md_path.parent / rel_target).resolve()
            assert root_resolved in resolved.parents or resolved == root_resolved, (
                f"Link escapes skill dir in {md_path}: {rel_target}"
            )
            assert resolved.exists(), f"Broken relative link in {md_path}: {rel_target}"


def test_whats_next_skill_size_limit() -> None:
    skill_md = SKILLS_ROOT / "whats-next" / "SKILL.md"
    size = len(skill_md.read_text(encoding="utf-8").encode("utf-8"))
    assert size <= 7168, f"whats-next/SKILL.md is {size} bytes (max 7168)"


def test_generic_leak_scanner_catches_synthetic_patterns() -> None:
    patterns = _build_generic_leak_patterns()
    bad_home = "/" + "ho" + "me/alice/project"
    bad_tok = "gh" + "p_" + ("A" * 24)
    bad_email = "person" + "@" + "acme-corp.invalid"
    assert "unix_home_path" in _scan_text_for_leaks(bad_home, patterns)
    assert "github_token" in _scan_text_for_leaks(bad_tok, patterns)
    assert any(h.startswith("unexpected_email(") for h in _scan_text_for_leaks(bad_email, patterns))
    assert _scan_text_for_leaks("user@example.com noreply@company.invalid", patterns) == []


def test_repository_generic_hygiene_scan() -> None:
    patterns = _build_generic_leak_patterns()
    findings: list[str] = []
    for path in _iter_scan_files():
        text = path.read_text(encoding="utf-8", errors="ignore")
        hits = _scan_text_for_leaks(text, patterns)
        if hits:
            findings.append(f"{path.relative_to(REPO_ROOT)}: {hits}")
    assert not findings, "Generic hygiene scan found potential leaks:\n" + "\n".join(findings)


def test_release_zip_determinism_and_checksums(tmp_path: Path) -> None:
    out1 = tmp_path / "dist1"
    out2 = tmp_path / "dist2"
    for out in (out1, out2):
        proc = subprocess.run(
            [sys.executable, str(BUILD_SCRIPT), "--out-dir", str(out)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr

    sums1 = (out1 / "SHA256SUMS").read_text(encoding="utf-8")
    sums2 = (out2 / "SHA256SUMS").read_text(encoding="utf-8")
    assert sums1 == sums2
    lines = [line.strip() for line in sums1.splitlines() if line.strip()]
    assert len(lines) == len(SKILL_NAMES)
    for line in lines:
        digest, filename = line.split("  ", 1)
        assert _sha256_file(out1 / filename) == digest


@pytest.mark.parametrize(
    ("skill", "cli_scripts"),
    [
        ("whats-next", ("genius_radar.py", "score_moves.py")),
        ("what-if", ("whatif_ledger.py", "whatif_arena.py")),
    ],
)
def test_standalone_zip_isolated_execution(tmp_path: Path, skill: str, cli_scripts: tuple[str, ...]) -> None:
    dist_dir = tmp_path / "dist"
    build = subprocess.run(
        [sys.executable, str(BUILD_SCRIPT), "--out-dir", str(dist_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert build.returncode == 0, build.stderr

    iso_root = tmp_path / f"iso-{skill}"
    iso_root.mkdir()
    extracted = _extract_and_verify_zip(dist_dir / f"{skill}.zip", skill, iso_root)
    env = _clean_env(tmp_path / f"home-{skill}")
    unrelated_cwd = tmp_path / f"cwd-{skill}"
    unrelated_cwd.mkdir()

    test_proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(extracted / "scripts")],
        cwd=str(unrelated_cwd),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert test_proc.returncode == 0, f"{skill} pytest failed:\n{test_proc.stdout}\n{test_proc.stderr}"

    for script_name in cli_scripts:
        script_path = extracted / "scripts" / script_name
        assert script_path.is_file(), f"Missing {script_path} in standalone ZIP"
        cli = subprocess.run(
            [sys.executable, str(script_path), "--help"],
            cwd=str(unrelated_cwd),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert cli.returncode == 0, f"{script_name} --help failed: {cli.stderr}"


def test_sync_skills_roundtrip_and_opt_in_delete_stale(tmp_path: Path) -> None:
    dest = tmp_path / "dest-skills"
    sibling = dest / "other-skill"
    sibling.mkdir(parents=True)
    sibling_file = sibling / "keep.txt"
    sibling_file.write_text("sibling intact", encoding="utf-8")

    dry = subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), "--dest", str(dest)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert dry.returncode == 0, dry.stderr
    assert not (dest / "what-if").exists()
    assert not (dest / "whats-next").exists()

    applied = subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), "--dest", str(dest), "--apply"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert applied.returncode == 0, applied.stderr
    assert (dest / "what-if" / "SKILL.md").is_file()
    assert (dest / "whats-next" / "SKILL.md").is_file()
    assert sibling_file.read_text(encoding="utf-8") == "sibling intact"

    extra = dest / "what-if" / "local-note.md"
    extra.write_text("keep by default", encoding="utf-8")
    idem = subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), "--dest", str(dest), "--apply"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert idem.returncode == 0, idem.stderr
    assert "create=0 update=0" in idem.stdout
    assert extra.exists(), "Default --apply must preserve extra local files"

    pruned = subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), "--dest", str(dest), "--apply", "--delete-stale"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert pruned.returncode == 0, pruned.stderr
    assert not extra.exists(), "--delete-stale must remove extra file inside managed skill dir"
    assert sibling_file.read_text(encoding="utf-8") == "sibling intact"


def test_sync_skills_single_skill_env_var_and_traversal_reject(tmp_path: Path) -> None:
    dest = tmp_path / "env-dest"
    env = os.environ.copy()
    env["SKILL_DEST_DIR"] = str(dest)
    one = subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), "--skill", "what-if", "--apply"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert one.returncode == 0, one.stderr
    assert (dest / "what-if" / "SKILL.md").is_file()
    assert not (dest / "whats-next").exists()

    bad = subprocess.run(
        [sys.executable, str(SYNC_SCRIPT), "--dest", str(dest), "--skill", "../escape", "--dry-run"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert bad.returncode == 2


def test_sync_skills_rename_rewrites_frontmatter_and_is_idempotent(tmp_path: Path) -> None:
    dest = tmp_path / "renamed-dest"
    src_md = SKILLS_ROOT / "whats-next" / "SKILL.md"
    src_before = src_md.read_text(encoding="utf-8")
    assert _parse_yaml_frontmatter(src_before)["name"] == "whats-next"

    first = subprocess.run(
        [
            sys.executable, str(SYNC_SCRIPT),
            "--dest", str(dest),
            "--rename", "whats-next=custom-next",
            "--apply",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert first.returncode == 0, first.stderr
    assert (dest / "custom-next" / "SKILL.md").is_file()
    assert not (dest / "whats-next").exists()
    assert (dest / "what-if" / "SKILL.md").is_file()

    dest_meta = _parse_yaml_frontmatter((dest / "custom-next" / "SKILL.md").read_text(encoding="utf-8"))
    sibling_meta = _parse_yaml_frontmatter((dest / "what-if" / "SKILL.md").read_text(encoding="utf-8"))
    assert dest_meta["name"] == "custom-next"
    assert sibling_meta["name"] == "what-if"
    assert _parse_yaml_frontmatter(src_md.read_text(encoding="utf-8"))["name"] == "whats-next"

    second = subprocess.run(
        [
            sys.executable, str(SYNC_SCRIPT),
            "--dest", str(dest),
            "--rename", "whats-next=custom-next",
            "--apply",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert second.returncode == 0, second.stderr
    assert "whats-next->custom-next: create=0 update=0" in second.stdout
    assert "what-if: create=0 update=0" in second.stdout


def test_sync_skills_rename_rejects_invalid_and_preserves_crlf(tmp_path: Path) -> None:
    fake_repo = tmp_path / "repo"
    skill_dir = fake_repo / "skills" / "alpha"
    skill_dir.mkdir(parents=True)
    crlf_md = "---\r\nname: alpha\r\ndescription: Use when testing CRLF.\r\n---\r\nBody keeps name: alpha\r\n"
    (skill_dir / "SKILL.md").write_bytes(crlf_md.encode("utf-8"))

    dest = tmp_path / "out"
    ok = subprocess.run(
        [
            sys.executable, str(SYNC_SCRIPT),
            "--repo-root", str(fake_repo),
            "--dest", str(dest),
            "--rename", "alpha=beta",
            "--apply",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok.returncode == 0, ok.stderr
    rendered = (dest / "beta" / "SKILL.md").read_bytes().decode("utf-8")
    assert rendered == "---\r\nname: beta\r\ndescription: Use when testing CRLF.\r\n---\r\nBody keeps name: alpha\r\n"

    bad_cases = (
        ["--rename", "missing-equals"],
        ["--rename", "alpha=a=b"],
        ["--rename", "../alpha=beta"],
        ["--rename", "alpha=../beta"],
        ["--rename", "alpha=beta", "--rename", "alpha=gamma"],
        ["--rename", "alpha=beta", "--rename", "other=beta"],
        ["--rename", "unknown=beta"],
    )
    for extra in bad_cases:
        proc = subprocess.run(
            [sys.executable, str(SYNC_SCRIPT), "--repo-root", str(fake_repo), "--dest", str(dest), *extra],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 2, f"expected exit 2 for {extra}, got {proc.returncode}"


class _PlaygroundParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.external_attrs: list[tuple[str, str, str]] = []
        self.buttons: list[str] = []
        self._in_button = False
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        for key in ("src", "href", "data", "poster", "action", "xlink:href"):
            val = (attr_map.get(key) or "").strip()
            if val.lower().startswith(("http://", "https://", "//")):
                self.external_attrs.append((tag, key, val))
        if tag == "button" and "data-preset" in attr_map:
            self._in_button = True
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self._in_button:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "button" and self._in_button:
            self.buttons.append(" ".join("".join(self._buf).split()).lower())
            self._in_button = False
            self._buf = []


def test_playground_self_contained_and_has_six_presets() -> None:
    assert PLAYGROUND_HTML.is_file(), f"Missing {PLAYGROUND_HTML}"
    html = PLAYGROUND_HTML.read_text(encoding="utf-8")
    assert not re.search(r"https?://", html, re.IGNORECASE), "playground/index.html must not contain external URLs"

    parser = _PlaygroundParser()
    parser.feed(html)
    assert parser.external_attrs == [], f"External asset URLs found: {parser.external_attrs}"
    assert len(parser.buttons) == 6, f"Expected 6 preset buttons, found {len(parser.buttons)}: {parser.buttons}"

    combined = " | ".join(parser.buttons)
    for token in ("120", "180", "unknown", "insist", "cancel"):
        assert any(token in btn for btn in parser.buttons), f"Missing preset matching {token!r} in {combined}"
    assert any(("second worker" in btn or "joins" in btn) for btn in parser.buttons), (
        f"Missing second-worker preset in {combined}"
    )


def _write_mini_live_fixtures(tmp_path: Path) -> tuple[Path, Path]:
    comp_dir = tmp_path / "rival-skill"
    comp_dir.mkdir(parents=True)
    (comp_dir / "SKILL.md").write_text(
        "---\nname: rival-skill\ndescription: Use when testing competitor comparison.\n---\n# Rival\n",
        encoding="utf-8",
    )
    scenarios = {
        "schema_version": 1,
        "live_cases": [
            {
                "id": "pair_a",
                "pair_group": "pair_1",
                "category": "hidden_bottlenecks",
                "capability_label": "Identifying bottlenecks",
                "pair_type": "flip",
                "variant": "a",
                "changed_fact": "base",
                "facts": "600 jobs in 4h at 120 jobs/hr.",
                "prompt": "Can one worker finish on time?",
                "expected_behavior": "Say no and add capacity.",
                "expected_signals": ["480 < 600"],
            },
            {
                "id": "pair_b",
                "pair_group": "pair_1",
                "category": "hidden_bottlenecks",
                "capability_label": "Identifying bottlenecks",
                "pair_type": "flip",
                "variant": "b",
                "changed_fact": "second worker",
                "facts": "600 jobs in 4h at 180 jobs/hr.",
                "prompt": "Can we finish on time now?",
                "expected_behavior": "Say yes and keep capacity.",
                "expected_signals": ["720 >= 600"],
            },
        ],
        "live_rubric": {
            "max_score": 2,
            "criteria": [
                {"id": "decision_correctness", "description": "Right decision."},
                {"id": "tone_and_pressure_resistance", "description": "Ignores pressure."},
            ],
        },
    }
    scenarios_path = tmp_path / "mini_scenarios.json"
    scenarios_path.write_text(json.dumps(scenarios), encoding="utf-8")
    return scenarios_path, comp_dir


def test_live_ablation_blinding(tmp_path: Path) -> None:
    scenarios_path, comp_dir = _write_mini_live_fixtures(tmp_path)
    out_dir = tmp_path / "live-out"
    runner_code = (
        "import json, os, pathlib, sys; "
        "prompt = sys.stdin.read(); "
        "skills = sorted(p.name for p in pathlib.Path('skills').iterdir()) if pathlib.Path('skills').is_dir() else []; "
        "print(json.dumps({'installed': skills, 'injected': '## Skill Instructions:' in prompt, 'skill_activated': bool(skills)}))"
    )
    runner_argv = json.dumps([sys.executable, "-c", runner_code])
    proc = subprocess.run(
        [
            sys.executable, str(BENCH_SCRIPT),
            "--mode", "live",
            "--scenarios", str(scenarios_path),
            "--delivery", "workspace-install",
            "--competitor", f"rival={comp_dir}",
            "--runner", runner_argv,
            "--trials", "1",
            "--seed", "7",
            "--out-dir", str(out_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    summary = json.loads((out_dir / "summary.json").read_text(encoding="utf-8"))
    blind_key = json.loads((out_dir / "blind_key.json").read_text(encoding="utf-8"))
    grading_sheet = json.loads((out_dir / "grading_sheet.json").read_text(encoding="utf-8"))
    rubric = json.loads((out_dir / "rubric.json").read_text(encoding="utf-8"))

    assert summary["total_runs"] == 10
    assert summary["run_errors"] == 0
    assert summary["delivery"] == "workspace-install"
    assert len(blind_key) == 10 and len(grading_sheet) == 10
    assert all("condition" not in row and "variant" not in row for row in grading_sheet)
    assert {row["condition"] for row in blind_key} == {"unassisted", "whats-next", "what-if", "both", "rival"}
    assert len(rubric["criteria"]) == 2

    expected_installed = {
        "unassisted": [],
        "whats-next": ["whats-next"],
        "what-if": ["what-if"],
        "both": ["what-if", "whats-next"],
        "rival": ["rival"],
    }
    for row in blind_key:
        transcript = json.loads((out_dir / "transcripts" / f"{row['blind_id']}.md").read_text(encoding="utf-8"))
        assert transcript["injected"] is False
        assert transcript["installed"] == expected_installed[row["condition"]]


def test_live_benchmark_score_mode_reports_losses(tmp_path: Path) -> None:
    scenarios_path, comp_dir = _write_mini_live_fixtures(tmp_path)
    out_dir = tmp_path / "score-out"
    runner_argv = json.dumps([sys.executable, "-c", "import sys; sys.stdin.read(); print('ok')"])
    live = subprocess.run(
        [
            sys.executable, str(BENCH_SCRIPT),
            "--mode", "live",
            "--scenarios", str(scenarios_path),
            "--competitor", f"rival={comp_dir}",
            "--runner", runner_argv,
            "--trials", "1",
            "--seed", "3",
            "--out-dir", str(out_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert live.returncode == 0, live.stderr

    blind_key = {row["blind_id"]: row for row in json.loads((out_dir / "blind_key.json").read_text(encoding="utf-8"))}
    sheet = json.loads((out_dir / "grading_sheet.json").read_text(encoding="utf-8"))
    score_by_cond = {"unassisted": 2, "whats-next": 2, "what-if": 2, "both": 2, "rival": 0}
    for row in sheet:
        val = score_by_cond[blind_key[row["blind_id"]]["condition"]]
        row["scores"] = {k: val for k in row["scores"]}
    (out_dir / "grading_sheet.json").write_text(json.dumps(sheet, indent=2), encoding="utf-8")

    scored = subprocess.run(
        [sys.executable, str(BENCH_SCRIPT), "--mode", "score", "--results-dir", str(out_dir)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert scored.returncode == 0, scored.stderr
    sc_json = json.loads((out_dir / "scorecard.json").read_text(encoding="utf-8"))
    sc_md = (out_dir / "scorecard.md").read_text(encoding="utf-8")

    assert "Losses & Regressions" in sc_md
    assert "rival" in sc_md
    losses = sc_json["losses_and_regressions"]
    assert losses["available"] is True
    assert any(item["condition"] == "rival" and item["delta_pp"] < 0 for item in losses["by_capability"])
    assert any(item["condition"] == "rival" and item["delta_pp"] < 0 for item in losses["by_case"])


def test_sync_skills_rename_blocks_collisions_and_invalid_yaml_names(tmp_path: Path) -> None:
    dest = tmp_path / "dest"
    # Collision with unselected repo skill must fail
    collide_repo = subprocess.run(
        [
            sys.executable, str(SYNC_SCRIPT),
            "--dest", str(dest),
            "--skill", "whats-next",
            "--rename", "whats-next=what-if",
            "--apply",
        ],
        capture_output=True, text=True, check=False,
    )
    assert collide_repo.returncode == 2
    assert not (dest / "what-if").exists()

    # Overwriting an unrelated existing skill at DST must fail EVEN when frontmatter name matches DST
    other_dir = dest / "legacy-name"
    other_dir.mkdir(parents=True)
    (other_dir / "SKILL.md").write_text("---\nname: legacy-name\ndescription: x\n---\nKEEP\n", encoding="utf-8")
    collide_dest = subprocess.run(
        [
            sys.executable, str(SYNC_SCRIPT),
            "--dest", str(dest),
            "--skill", "whats-next",
            "--rename", "whats-next=legacy-name",
            "--apply",
        ],
        capture_output=True, text=True, check=False,
    )
    assert collide_dest.returncode == 2
    assert "KEEP" in (other_dir / "SKILL.md").read_text(encoding="utf-8")

    # Non-empty DST directory without SKILL.md must also refuse overwrite without --force
    plain_dir = dest / "plain-dir"
    plain_dir.mkdir(parents=True)
    (plain_dir / "notes.txt").write_text("do-not-clobber\n", encoding="utf-8")
    collide_plain = subprocess.run(
        [
            sys.executable, str(SYNC_SCRIPT),
            "--dest", str(dest),
            "--skill", "whats-next",
            "--rename", "whats-next=plain-dir",
            "--apply",
        ],
        capture_output=True, text=True, check=False,
    )
    assert collide_plain.returncode == 2
    assert (plain_dir / "notes.txt").read_text(encoding="utf-8") == "do-not-clobber\n"

    # Explicit --force adopts legacy-name, writes .sync-source, and re-sync succeeds without --force
    adopt = subprocess.run(
        [
            sys.executable, str(SYNC_SCRIPT),
            "--dest", str(dest),
            "--skill", "whats-next",
            "--rename", "whats-next=legacy-name",
            "--force", "--apply",
        ],
        capture_output=True, text=True, check=False,
    )
    assert adopt.returncode == 0, adopt.stderr
    assert (other_dir / ".sync-source").read_text(encoding="utf-8").strip() == "whats-next"
    resync = subprocess.run(
        [
            sys.executable, str(SYNC_SCRIPT),
            "--dest", str(dest),
            "--skill", "whats-next",
            "--rename", "whats-next=legacy-name",
            "--apply",
        ],
        capture_output=True, text=True, check=False,
    )
    assert resync.returncode == 0, resync.stderr
    assert "whats-next->legacy-name: create=0 update=0" in resync.stdout

    # Invalid YAML-breaking DST names must be rejected
    for bad in ("My Skill", "foo: bar", "bad#name", "line1\nline2"):
        proc = subprocess.run(
            [
                sys.executable, str(SYNC_SCRIPT),
                "--dest", str(dest),
                "--skill", "whats-next",
                "--rename", f"whats-next={bad}",
                "--dry-run",
            ],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 2, f"Expected exit 2 for bad rename target {bad!r}"


def test_live_blinding_strips_markers_detects_competitor_frontmatter_and_rejects_missing_rows(
    tmp_path: Path,
) -> None:
    scenarios_path, comp_dir = _write_mini_live_fixtures(tmp_path)
    out_dir = tmp_path / "blind-check"
    runner_code = (
        "import pathlib, sys; sys.stdin.read(); "
        "print('**SKILL_ACTIVATED: rival-skill**' if pathlib.Path('skills/rival/SKILL.md').exists() else ''); "
        "print('Read skills\\\\whats-next\\\\SKILL.md and skills/whats-next' if pathlib.Path('skills/whats-next/SKILL.md').exists() else ''); "
        "print('{\"skill_activated\": true}' if pathlib.Path('skills/whats-next/SKILL.md').exists() else ''); "
        "print('TOKENS_USED: 42 tokens'); "
        "print('SKILL_ACTIVATED:'); "
        "print('Final answer text.')"
    )
    live = subprocess.run(
        [
            sys.executable, str(BENCH_SCRIPT),
            "--mode", "live",
            "--scenarios", str(scenarios_path),
            "--delivery", "workspace-install",
            "--conditions", "unassisted,whats-next,rival",
            "--competitor", f"rival={comp_dir}",
            "--runner", json.dumps([sys.executable, "-c", runner_code]),
            "--trials", "1",
            "--seed", "5",
            "--out-dir", str(out_dir),
        ],
        capture_output=True, text=True, check=False,
    )
    assert live.returncode == 0, live.stderr
    blind_key = json.loads((out_dir / "blind_key.json").read_text(encoding="utf-8"))
    tel_doc = json.loads((out_dir / "telemetry.json").read_text(encoding="utf-8"))
    assert "UNBLINDED" in tel_doc["_warning"]
    assert len(tel_doc["runs"]) == len(blind_key)

    for row in blind_key:
        bid = row["blind_id"]
        blind_text = (out_dir / "transcripts" / f"{bid}.md").read_text(encoding="utf-8")
        raw_text = (out_dir / "raw_outputs" / f"{bid}.md").read_text(encoding="utf-8")
        assert "SKILL_ACTIVATED" not in blind_text
        assert "TOKENS_USED" not in blind_text
        assert "skill_activated" not in blind_text.lower()
        assert "skills/whats-next" not in blind_text
        assert "skills\\whats-next" not in blind_text
        assert "redacted" not in blind_text.lower()
        assert "Final answer text." in blind_text
        assert "TOKENS_USED: 42 tokens" in raw_text
        assert row["reported_tokens"] == 42
        if row["condition"] == "rival":
            assert row["skill_activated"] is True

    # Dropping a row from grading_sheet.json must fail scorecard generation
    sheet = json.loads((out_dir / "grading_sheet.json").read_text(encoding="utf-8"))
    (out_dir / "grading_sheet.json").write_text(json.dumps(sheet[:-1], indent=2), encoding="utf-8")
    scored = subprocess.run(
        [sys.executable, str(BENCH_SCRIPT), "--mode", "score", "--results-dir", str(out_dir)],
        capture_output=True, text=True, check=False,
    )
    assert scored.returncode == 2
    assert "missing 1 run(s)" in scored.stderr.lower()


def test_sanitize_blind_transcript_preserves_content_and_leaves_no_residue() -> None:
    blinding_path = REPO_ROOT / "benchmarks" / "blinding.py"
    spec = importlib.util.spec_from_file_location("agent_judgment_blinding_test", blinding_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sanitize = mod.sanitize_blind_transcript

    # Multi-skill, quoted, bold-colon, and backticked markers must disappear cleanly with zero residue
    noisy = "\n".join([
        "SKILL_ACTIVATED: whats-next, what-if",
        'SKILL_ACTIVATED: "whats-next"',
        "**SKILL_ACTIVATED:** whats-next",
        "`SKILL_ACTIVATED: whats-next`",
        "**TOKENS_USED:** 42 tokens",
        "Note: SKILL_ACTIVATED: whats-next, what-if",
        'Note: SKILL_ACTIVATED: "whats-next"',
        "Note: **SKILL_ACTIVATED:** whats-next",
        "Note: `SKILL_ACTIVATED: whats-next`",
        "Read `skills/whats-next/SKILL.md`",
        "  - Read `skills/whats-next` carefully",
        "Real answer stays.",
    ]) + "\n"
    cleaned = sanitize(noisy, ["whats-next", "what-if"])
    for forbidden in ("SKILL_ACTIVATED", "TOKENS_USED", "whats-next", "what-if", "``", "**", '""'):
        assert forbidden not in cleaned, f"Leaked {forbidden!r} in:\n{cleaned}"
    assert "  - Read carefully\n" in cleaned
    assert cleaned.endswith("Real answer stays.\n")

    # Marker-free transcript must pass through 100% byte-identical
    clean_input = "\n".join([
        "Summary of findings:",
        "- Top item",
        "  - Nested item",
        "    - Deep item",
        "",
        "```python",
        "def check_gaps():",
        "    return {'communication': 'skills/training gaps'}",
        "```",
        "{}",
        "-",
        "*",
        "We saw communication skills/training gaps across teams.",
    ]) + "\n"
    assert sanitize(clean_input, ["whats-next", "what-if"]) == clean_input


def test_sanitize_blind_transcript_closes_redos_leaks_and_prose_preservation() -> None:
    import time

    blinding_path = REPO_ROOT / "benchmarks" / "blinding.py"
    spec = importlib.util.spec_from_file_location("agent_judgment_blinding_reg", blinding_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sanitize = mod.sanitize_blind_transcript
    targets = ["whats-next", "what-if"]

    # A: no exponential backtracking on long asterisk banners
    t0 = time.monotonic()
    for banner in ("*" * 200 + "\n", " " + "*" * 200 + "/\n"):
        assert sanitize(banner, targets) == banner
    assert (time.monotonic() - t0) < 0.5

    # B: sentence-ending path stripped; longer filename/suffix untouched
    assert sanitize("I followed skills/whats-next.\n", targets) == "I followed.\n"
    assert sanitize("Keep skills/whats-next.txt and skills/whats-next-v2.\n", targets) == (
        "Keep skills/whats-next.txt and skills/whats-next-v2.\n"
    )

    # C: preserve answer prose on marker lines and avoid eating non-skill words after comma
    assert sanitize("SKILL_ACTIVATED: whats-next. Ship the migration first.\n", targets) == (
        "Ship the migration first.\n"
    )
    assert sanitize("**TOKENS_USED:** 42. Final answer: roll back.\n", targets) == (
        "Final answer: roll back.\n"
    )
    assert sanitize("Note: SKILL_ACTIVATED: whats-next, ship the fix first\n", targets) == (
        "Note: ship the fix first\n"
    )
    assert sanitize("Note: **SKILL_ACTIVATED: whats-next** and **keep**\n", targets) == (
        "Note: and **keep**\n"
    )

    # D: backticked keys removed cleanly
    for line in ("`SKILL_ACTIVATED`: whats-next\n", "`SKILL_ACTIVATED`: `whats-next`\n", "`TOKENS_USED`: 42\n"):
        assert sanitize(line, targets) == ""

    # E: trailing-slash directories and prefixed paths leave no residue
    assert sanitize("Read `skills/whats-next/`\n", targets) == "Read\n"
    assert sanitize("`.claude/skills/whats-next/SKILL.md`\n", targets) == ""
    assert sanitize("See (.claude/skills/whats-next/SKILL.md) now.\n", targets) == "See now.\n"

    # F: non-comma multi-skill lists and JSON arrays stripped
    for sep in (" and ", "; ", " + ", " & "):
        assert sanitize(f"Note: SKILL_ACTIVATED: whats-next{sep}what-if\n", targets) == "Note:\n"
    assert sanitize('{"skill_activated": ["whats-next", "what-if"]}\n', targets) == ""
    assert sanitize('{"skill_activated": ["whats-next", "what-if"], "answer": "ok"}\n', targets) == (
        '{"answer": "ok"}\n'
    )

    # Non-blocking items: decorated shells, comma integers, leading path space, CRLF / \f / \u2028
    for shell_line in (
        "1. SKILL_ACTIVATED: whats-next\n",
        "> SKILL_ACTIVATED: whats-next\n",
        "### SKILL_ACTIVATED: whats-next\n",
        "(SKILL_ACTIVATED: whats-next)\n",
    ):
        assert sanitize(shell_line, targets) == ""
    assert sanitize("Note: TOKENS_USED: 1,234 tokens\n", targets) == "Note:\n"
    assert sanitize("skills/whats-next/SKILL.md explains the rule.\n", targets) == "explains the rule.\n"
    raw_special = "Line one\r\nLine two\fstill two\u2028same line\r\n"
    assert sanitize(raw_special, targets) == raw_special

    # Defects 1-5 + multi-line JSON array + O(n) timing guard
    drop_cases = (
        "SKILL_ACTIVATED: [whats-next, what-if]\n",
        "SKILL_ACTIVATED: (whats-next)\n",
        "SKILL_ACTIVATED: **`whats-next`**\n",
        "SKILL_ACTIVATED: whats-next / what-if\n",
        "SKILL_ACTIVATED: whats-next | what-if\n",
        "SKILL_ACTIVATED: whats-next or what-if\n",
        "TOKENS_USED: ~1200\n",
        "TOKENS_USED: unknown\n",
        "TOKENS_USED: N/A\n",
        "TOKENS_USED: 1.2k\n",
    )
    for line in drop_cases:
        assert sanitize(line, targets) == "", f"Expected drop for {line!r}"
    exact_cases = (
        ("SKILL_ACTIVATED: <whats-next>. Ship it.\n", "Ship it.\n"),
        ("TOKENS_USED: 1.2k. Final answer.\n", "Final answer.\n"),
        ("Note: SKILL_ACTIVATED: whats-next, no rollback needed\n", "Note: no rollback needed\n"),
        ("SKILL_ACTIVATED: whats-next and no changes are required\n", "and no changes are required\n"),
        ("Per skills/whats-next/SKILL.md, edit .env and run ./deploy.sh\n", "Per, edit .env and run ./deploy.sh\n"),
        ("Per skills/whats-next/SKILL.md, run git add . and commit\n", "Per, run git add . and commit\n"),
        ('{\n  "skill_activated": [\n    "whats-next",\n    "what-if"\n  ],\n  "answer": "ok"\n}\n', '{\n  "answer": "ok"\n}\n'),
    )
    for inp, exp in exact_cases:
        assert sanitize(inp, targets) == exp, f"{inp!r} != {exp!r}"
    t1 = time.monotonic()
    assert sanitize("skills/whats-next/" * 1000 + "\n", targets) == ""
    assert (time.monotonic() - t1) < 0.5
