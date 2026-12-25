#!/usr/bin/env python3
"""Build standalone deterministic ZIP archives for each skill plus SHA256SUMS."""

from __future__ import annotations

import argparse
import hashlib
import stat
import sys
import zipfile
from pathlib import Path

EXCLUDED_DIR_NAMES = frozenset({
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".omx",
    ".omc",
})
EXCLUDED_FILE_NAMES = frozenset({".DS_Store"})
EXCLUDED_SUFFIXES = frozenset({".pyc", ".pyo"})
ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)


def _should_skip_rel(rel_path: Path) -> bool:
    if any(part in EXCLUDED_DIR_NAMES for part in rel_path.parts):
        return True
    if rel_path.name in EXCLUDED_FILE_NAMES:
        return True
    return rel_path.suffix.lower() in EXCLUDED_SUFFIXES


def _is_executable(path: Path) -> bool:
    mode = path.stat().st_mode
    if mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH):
        return True
    if path.suffix == ".py":
        try:
            with path.open("rb") as fh:
                return fh.read(2) == b"#!"
        except OSError:
            return False
    return False


def _collect_skill_files(skill_dir: Path) -> list[tuple[Path, str]]:
    entries: list[tuple[Path, str]] = []
    skill_name = skill_dir.name
    for path in sorted(skill_dir.rglob("*"), key=lambda p: p.relative_to(skill_dir).as_posix()):
        rel = path.relative_to(skill_dir)
        if _should_skip_rel(rel):
            continue
        if path.is_symlink():
            raise ValueError(f"Refusing to package symlink inside skill '{skill_name}': {rel}")
        if path.is_file():
            arcname = f"{skill_name}/{rel.as_posix()}"
            entries.append((path, arcname))
    return entries


def _verify_single_top_dir(zip_path: Path, expected_dir: str) -> None:
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
    if not names:
        raise ValueError(f"Built ZIP is empty: {zip_path}")
    top_dirs = {name.split("/", 1)[0] for name in names}
    if top_dirs != {expected_dir}:
        raise ValueError(
            f"ZIP {zip_path.name} must have single top-level dir '{expected_dir}', found {sorted(top_dirs)}"
        )
    for name in names:
        if any(part in EXCLUDED_DIR_NAMES or part in EXCLUDED_FILE_NAMES for part in name.split("/")):
            raise ValueError(f"ZIP {zip_path.name} leaked excluded entry: {name}")
        if Path(name).suffix.lower() in EXCLUDED_SUFFIXES:
            raise ValueError(f"ZIP {zip_path.name} leaked compiled file: {name}")


def build_skill_zip(skill_dir: Path, out_dir: Path) -> Path:
    """Create a deterministic standalone ZIP for one skill directory."""
    if not skill_dir.is_dir():
        raise ValueError(f"Skill directory not found: {skill_dir}")
    if not (skill_dir / "SKILL.md").is_file():
        raise ValueError(f"Skill directory missing SKILL.md: {skill_dir}")

    files = _collect_skill_files(skill_dir)
    if not files:
        raise ValueError(f"No packagable files found in {skill_dir}")

    out_dir.mkdir(parents=True, exist_ok=True)
    zip_path = out_dir / f"{skill_dir.name}.zip"
    tmp_path = out_dir / f".{skill_dir.name}.zip.tmp"

    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for src, arcname in files:
                data = src.read_bytes()
                info = zipfile.ZipInfo(filename=arcname, date_time=ZIP_TIMESTAMP)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                perm = 0o755 if _is_executable(src) else 0o644
                info.external_attr = (stat.S_IFREG | perm) << 16
                zf.writestr(info, data)
        tmp_path.replace(zip_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise

    _verify_single_top_dir(zip_path, skill_dir.name)
    return zip_path


def sha256_file(path: Path) -> str:
    """Compute lowercase hexadecimal SHA-256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_release(repo_root: Path, out_dir: Path) -> tuple[list[Path], Path]:
    """Build all skill ZIPs under repo_root/skills and write SHA256SUMS."""
    skills_root = repo_root / "skills"
    if not skills_root.is_dir():
        raise ValueError(f"Skills directory not found: {skills_root}")

    skill_dirs = sorted(p for p in skills_root.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
    if not skill_dirs:
        raise ValueError(f"No skill directories with SKILL.md found in {skills_root}")

    built_zips = [build_skill_zip(skill_dir, out_dir) for skill_dir in skill_dirs]
    checksum_lines = [f"{sha256_file(z)}  {z.name}" for z in sorted(built_zips, key=lambda p: p.name)]
    sums_path = out_dir / "SHA256SUMS"
    sums_path.write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    return built_zips, sums_path


def build_parser() -> argparse.ArgumentParser:
    default_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Build standalone skill ZIP releases and SHA256SUMS.")
    parser.add_argument("--repo-root", type=Path, default=default_root, help="Repository root containing skills/")
    parser.add_argument("--out-dir", type=Path, default=Path("dist"), help="Output directory (default: dist)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        zips, sums_path = build_release(args.repo_root.resolve(), args.out_dir.resolve())
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for zpath in zips:
        print(f"built {zpath} ({zpath.stat().st_size} bytes)")
    print(f"wrote {sums_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
