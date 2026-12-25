#!/usr/bin/env python3
"""Optional generic skill mirror tool (--dry-run default, --delete-stale opt-in)."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any

EXCLUDED_DIR_NAMES = frozenset({
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".omx",
    ".omc",
})
EXCLUDED_FILE_NAMES = frozenset({".DS_Store"})
EXCLUDED_SUFFIXES = frozenset({".pyc", ".pyo"})
PROVENANCE_FILE = ".sync-source"
SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
FRONTMATTER_NAME_RE = re.compile(r"^name:\s*['\"]?([^'\"\r\n#]+?)['\"]?(?:\s+#.*)?$")


def _should_skip_rel(rel_path: Path) -> bool:
    if any(part in EXCLUDED_DIR_NAMES for part in rel_path.parts):
        return True
    if rel_path.name in EXCLUDED_FILE_NAMES:
        return True
    return rel_path.suffix.lower() in EXCLUDED_SUFFIXES


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _validate_skill_name(name: str) -> str:
    if name != name.strip() or not SKILL_NAME_RE.fullmatch(name):
        raise ValueError(
            f"Invalid skill name {name!r}: must match {SKILL_NAME_RE.pattern} (lowercase alphanumeric hyphens)"
        )
    return name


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


def _parse_renames(raw_renames: list[str] | None) -> dict[str, str]:
    mapping: dict[str, str] = {}
    seen_dsts: set[str] = set()
    for raw in raw_renames or []:
        if raw.count("=") != 1:
            raise ValueError(f"Invalid --rename value (expected SRC=DST): {raw!r}")
        src_raw, dst_raw = raw.split("=", 1)
        src = _validate_skill_name(src_raw)
        dst = _validate_skill_name(dst_raw)
        if src in mapping:
            raise ValueError(f"Duplicate --rename source skill: {src!r}")
        if dst in seen_dsts:
            raise ValueError(f"Duplicate --rename destination skill: {dst!r}")
        mapping[src] = dst
        seen_dsts.add(dst)
    return mapping


def _validate_rename_map(renames: dict[str, str] | None) -> dict[str, str]:
    mapping: dict[str, str] = {}
    seen_dsts: set[str] = set()
    for src_raw, dst_raw in (renames or {}).items():
        src = _validate_skill_name(src_raw)
        dst = _validate_skill_name(dst_raw)
        if src in mapping:
            raise ValueError(f"Duplicate rename source skill: {src!r}")
        if dst in seen_dsts:
            raise ValueError(f"Duplicate rename destination skill: {dst!r}")
        mapping[src] = dst
        seen_dsts.add(dst)
    return mapping


def _render_renamed_skill_md(raw_bytes: bytes, src_name: str, dst_name: str) -> bytes:
    if src_name == dst_name:
        return raw_bytes
    text = raw_bytes.decode("utf-8")
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise ValueError(f"SKILL.md for '{src_name}' missing opening YAML frontmatter '---'")
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise ValueError(f"SKILL.md for '{src_name}' missing closing YAML frontmatter '---'")

    name_re = re.compile(r"^(name[ \t]*:[ \t]*)(['\"]?)" + re.escape(src_name) + r"\2([ \t]*)(\r?\n?)$")
    hits = 0
    for idx in range(1, end_idx):
        match = name_re.match(lines[idx])
        if match:
            prefix, quote, trailing_ws, eol = match.groups()
            lines[idx] = f"{prefix}{quote}{dst_name}{quote}{trailing_ws}{eol}"
            hits += 1
    if hits != 1:
        raise ValueError(
            f"SKILL.md for '{src_name}' must contain exactly one frontmatter 'name: {src_name}' line (found {hits})"
        )
    return "".join(lines).encode("utf-8")


def _rendered_bytes_for_rel(src_path: Path, rel: str, src_name: str, dst_name: str) -> bytes | None:
    if rel == "SKILL.md" and dst_name != src_name:
        return _render_renamed_skill_md(src_path.read_bytes(), src_name, dst_name)
    return None


def _resolve_skills(skills_root: Path, requested: list[str] | None) -> list[Path]:
    if not skills_root.is_dir():
        raise ValueError(f"Skills directory not found: {skills_root}")
    if not requested:
        found = sorted(p for p in skills_root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
        if not found:
            raise ValueError(f"No skills found in {skills_root}")
        return found

    resolved: list[Path] = []
    seen: set[str] = set()
    for raw in requested:
        name = _validate_skill_name(raw)
        if name in seen:
            continue
        seen.add(name)
        skill_dir = skills_root / name
        if not skill_dir.is_dir() or not (skill_dir / "SKILL.md").is_file():
            raise ValueError(f"Requested skill not found or missing SKILL.md: {name}")
        resolved.append(skill_dir)
    return resolved


def _collect_files(root: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    if not root.exists():
        return files
    for path in sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix()):
        rel = path.relative_to(root)
        if _should_skip_rel(rel):
            continue
        if path.is_symlink():
            raise ValueError(f"Refusing to mirror symlink: {path}")
        if path.is_file():
            files[rel.as_posix()] = path
    return files


def _plan_skill_sync(
    src_dir: Path,
    dst_dir: Path,
    delete_stale: bool,
    dst_name: str | None = None,
) -> dict[str, list[str]]:
    src_files = _collect_files(src_dir)
    dst_files = _collect_files(dst_dir) if dst_dir.exists() else {}
    src_name = src_dir.name
    target_name = dst_name or src_name

    create: list[str] = []
    update: list[str] = []
    unchanged: list[str] = []
    for rel, src_path in src_files.items():
        dst_path = dst_files.get(rel)
        rendered = _rendered_bytes_for_rel(src_path, rel, src_name, target_name)
        src_hash = _sha256_bytes(rendered) if rendered is not None else _sha256(src_path)
        if dst_path is None:
            create.append(rel)
        elif src_hash != _sha256(dst_path):
            update.append(rel)
        else:
            unchanged.append(rel)

    stale = sorted(set(dst_files.keys()) - set(src_files.keys()))
    if target_name != src_name:
        stale = [rel for rel in stale if rel != PROVENANCE_FILE]
    delete = stale if delete_stale else []
    preserved = [] if delete_stale else stale
    return {
        "create": create,
        "update": update,
        "unchanged": unchanged,
        "delete": delete,
        "preserved": preserved,
    }


def _apply_skill_sync(
    src_dir: Path,
    dst_dir: Path,
    plan: dict[str, list[str]],
    dst_name: str | None = None,
) -> None:
    dst_dir.mkdir(parents=True, exist_ok=True)
    src_name = src_dir.name
    target_name = dst_name or src_name
    for rel in plan["create"] + plan["update"]:
        src_path = src_dir / rel
        dst_path = dst_dir / rel
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        rendered = _rendered_bytes_for_rel(src_path, rel, src_name, target_name)
        if rendered is not None:
            dst_path.write_bytes(rendered)
            shutil.copystat(src_path, dst_path)
        else:
            shutil.copy2(src_path, dst_path)
    if target_name != src_name:
        (dst_dir / PROVENANCE_FILE).write_text(f"{src_name}\n", encoding="utf-8")

    for rel in plan["delete"]:
        target = dst_dir / rel
        if target.exists() and target.is_file():
            target.unlink()
            parent = target.parent
            while parent != dst_dir and parent.exists():
                try:
                    parent.rmdir()
                except OSError:
                    break
                parent = parent.parent


def sync_skills(
    repo_root: Path,
    dest_root: Path,
    skills: list[str] | None = None,
    apply: bool = False,
    delete_stale: bool = False,
    renames: dict[str, str] | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Plan or execute mirroring of selected skills into dest_root."""
    src_root = repo_root / "skills"
    skill_dirs = _resolve_skills(src_root, skills)
    rename_map = _validate_rename_map(renames)

    resolved_names = {d.name for d in skill_dirs}
    for src_name in rename_map:
        if src_name not in resolved_names:
            raise ValueError(f"Rename source skill is not in selected skills: {src_name!r}")

    all_repo_skills = {
        p.name for p in src_root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()
    }
    targets: list[tuple[Path, str]] = []
    seen_targets: dict[str, str] = {}
    for skill_dir in skill_dirs:
        dst_name = rename_map.get(skill_dir.name, skill_dir.name)
        if dst_name != skill_dir.name and dst_name in all_repo_skills:
            raise ValueError(
                f"Rename destination '{dst_name}' collides with existing repository skill '{dst_name}'"
            )
        if dst_name in seen_targets:
            raise ValueError(
                f"Destination collision: '{skill_dir.name}' and '{seen_targets[dst_name]}' both map to '{dst_name}'"
            )
        dst_dir = dest_root / dst_name
        if dst_name != skill_dir.name and dst_dir.exists():
            marker = dst_dir / PROVENANCE_FILE
            has_contents = any(dst_dir.iterdir()) if dst_dir.is_dir() else True
            recorded = marker.read_text(encoding="utf-8").strip() if marker.is_file() else None
            if has_contents and recorded != skill_dir.name and not force:
                raise ValueError(
                    f"Refusing to overwrite existing destination '{dst_dir}' without matching "
                    f"{PROVENANCE_FILE} ('{skill_dir.name}'). Pass --force to adopt it."
                )
        seen_targets[dst_name] = skill_dir.name
        targets.append((skill_dir, dst_name))

    if apply:
        dest_root.mkdir(parents=True, exist_ok=True)

    report: dict[str, Any] = {
        "mode": "apply" if apply else "dry-run",
        "dest": str(dest_root),
        "delete_stale": delete_stale,
        "renames": {dst: src for src, dst in rename_map.items() if src != dst},
        "skills": {},
    }
    for skill_dir, dst_name in targets:
        dst_dir = dest_root / dst_name
        plan = _plan_skill_sync(skill_dir, dst_dir, delete_stale=delete_stale, dst_name=dst_name)
        if apply:
            _apply_skill_sync(skill_dir, dst_dir, plan, dst_name=dst_name)
        report["skills"][dst_name] = plan
    return report


def _print_report(report: dict[str, Any]) -> None:
    print(f"sync_skills [{report['mode']}] -> {report['dest']} (delete_stale={report['delete_stale']})")
    renamed_from = report.get("renames") or {}
    for name, plan in report["skills"].items():
        label = f"{renamed_from[name]}->{name}" if name in renamed_from else name
        print(
            f"  {label}: create={len(plan['create'])} update={len(plan['update'])} "
            f"unchanged={len(plan['unchanged'])} delete={len(plan['delete'])} preserved={len(plan['preserved'])}"
        )
        for rel in plan["create"]:
            print(f"    + {rel}")
        for rel in plan["update"]:
            print(f"    ~ {rel}")
        for rel in plan["delete"]:
            print(f"    - {rel}")
        for rel in plan["preserved"]:
            print(f"    = (preserved local) {rel}")


def build_parser() -> argparse.ArgumentParser:
    default_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Mirror selected skills into a destination directory.")
    parser.add_argument("--repo-root", type=Path, default=default_root, help="Repository root containing skills/")
    parser.add_argument(
        "--dest",
        type=Path,
        default=None,
        help="Destination skills directory (or set SKILL_DEST_DIR env var)",
    )
    parser.add_argument(
        "--skill",
        action="append",
        dest="skills",
        default=None,
        help="Skill name to mirror (repeatable; defaults to all skills under skills/)",
    )
    parser.add_argument(
        "--rename",
        action="append",
        dest="renames",
        default=None,
        metavar="SRC=DST",
        help="Mirror skill SRC into folder DST and rewrite frontmatter name in destination SKILL.md (repeatable)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Preview changes without writing (default)")
    mode.add_argument("--apply", action="store_true", help="Apply file copies/updates to destination")
    parser.add_argument(
        "--delete-stale",
        action="store_true",
        help="Opt-in: delete extra files inside managed skill folders not present in source",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Opt-in: allow --rename to overwrite an existing destination directory without provenance marker",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    dest_raw = str(args.dest) if args.dest is not None else os.environ.get("SKILL_DEST_DIR", "").strip()
    if not dest_raw:
        print("error: --dest or SKILL_DEST_DIR is required", file=sys.stderr)
        return 2
    dest_path = Path(dest_raw).expanduser().resolve()
    try:
        rename_map = _parse_renames(args.renames)
        report = sync_skills(
            repo_root=args.repo_root.resolve(),
            dest_root=dest_path,
            skills=args.skills,
            apply=bool(args.apply),
            delete_stale=bool(args.delete_stale),
            renames=rename_map,
            force=bool(args.force),
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    _print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
