"""Sync or audit the MIT DemoWriter native snapshot inside cs2-demo-upgrade (primary-fork)."""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import subprocess
import sys
import tomllib

REPO = Path(__file__).resolve().parents[1]
DEFAULT_FORK_DIR = REPO / ".scratch/demo-upgrader/primary-fork"
TEXT_EXTENSIONS = {".rs", ".toml", ".json", ".md"}
EMBEDDED_PROFILES = (
    "target-reference-14201.dem",
    "task_resource_indices_2000947.json",
    "aim_weapon_context_2000947_v1.json",
    "body_mask_map_2000950.json",
    "secondary_skeletons_2000950.json",
    "weapon_bodygroups_2000950.json",
    "nuke_windows_2000943.json",
    "agent_mesh_groups_14200.json",
    "vpk_asset_index_14200.json",
)
README_REV_RE = re.compile(
    r"\[demoparser at `([0-9a-f]{7,40})`\]\(https://github\.com/jhohen217/demoparser/commit/([0-9a-f]{7,40})\)"
)


@dataclass(frozen=True)
class SyncPair:
    src: Path
    dst_rel: Path


def ensure_safe_path(path: Path, root: Path) -> None:
    resolved_root = root.resolve()
    resolved_path = path.resolve()
    if not resolved_path.is_relative_to(resolved_root):
        raise ValueError(f"Path escapes root {root}: {path}")
    for part in [path, *path.parents]:
        if part == root:
            break
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
            raise ValueError(f"Symlink/junction is not allowed: {part}")


def is_text_path(path: Path) -> bool:
    return path.suffix.lower() in TEXT_EXTENSIONS


def read_normalized_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")


def files_equal(src: Path, dst: Path) -> bool:
    if is_text_path(src):
        return read_normalized_text(src) == read_normalized_text(dst)
    return src.read_bytes() == dst.read_bytes()


def copy_normalized(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if is_text_path(src):
        dst.write_text(read_normalized_text(src), encoding="utf-8", newline="\n")
    else:
        dst.write_bytes(src.read_bytes())


def resolve_git_rev(repo: Path, explicit_rev: str | None) -> str:
    if explicit_rev:
        rev = explicit_rev.strip().lower()
        if not re.fullmatch(r"[0-9a-f]{7,40}", rev):
            raise ValueError(f"Invalid --rev commit SHA: {explicit_rev!r}")
        return rev
    res = subprocess.run(
        ["git", "-c", f"safe.directory={repo.as_posix()}", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed to read git HEAD for {repo}: {res.stderr.strip()}")
    return res.stdout.strip().lower()


def collect_sync_pairs(repo: Path) -> list[SyncPair]:
    pairs: list[SyncPair] = []

    dw_src = repo / "DemoWriter/src"
    for path in sorted(dw_src.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(dw_src)
        if rel == Path("main.rs") or (rel.parts and rel.parts[0] == "bin"):
            continue
        pairs.append(SyncPair(path, Path("native/DemoWriter/src") / rel))

    pairs.append(SyncPair(repo / "DemoWriter/build.rs", Path("native/DemoWriter/build.rs")))

    profiles_dir = repo / "DemoWriter/tools/upgrader/profiles"
    for name in EMBEDDED_PROFILES:
        pairs.append(
            SyncPair(profiles_dir / name, Path("native/DemoWriter/tools/upgrader/profiles") / name)
        )

    for crate in ("parser", "csgoproto"):
        crate_dir = repo / "src" / crate
        for top_file in ("Cargo.toml", "build.rs"):
            candidate = crate_dir / top_file
            if candidate.is_file():
                pairs.append(SyncPair(candidate, Path("native/src") / crate / top_file))
        src_root = crate_dir / "src"
        for path in sorted(src_root.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(src_root)
            if (
                any(part in {".git", "target", "bin"} for part in rel.parts)
                or path.name == "test_demo.dem"
            ):
                continue
            pairs.append(SyncPair(path, Path("native/src") / crate / "src" / rel))

    for pair in pairs:
        if not pair.src.is_file():
            raise FileNotFoundError(f"Missing expected source file: {pair.src}")
        ensure_safe_path(pair.src, repo)

    return pairs


def collect_extra_files(fork_dir: Path, expected_dsts: set[Path]) -> list[Path]:
    managed_trees = (
        Path("native/DemoWriter/src"),
        Path("native/DemoWriter/tools/upgrader/profiles"),
        Path("native/src/parser/src"),
        Path("native/src/csgoproto/src"),
    )
    extras: list[Path] = []
    for tree in managed_trees:
        root = fork_dir / tree
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            ensure_safe_path(path, fork_dir)
            rel = path.relative_to(fork_dir)
            if rel not in expected_dsts:
                extras.append(rel)
    return extras


def check_manifest_dependencies(repo: Path, fork_dir: Path) -> list[str]:
    src_toml = tomllib.loads((repo / "DemoWriter/Cargo.toml").read_text(encoding="utf-8-sig"))
    dst_toml = tomllib.loads(
        (fork_dir / "native/DemoWriter/Cargo.toml").read_text(encoding="utf-8-sig")
    )
    issues: list[str] = []
    for section in ("dependencies", "build-dependencies", "target"):
        if src_toml.get(section) != dst_toml.get(section):
            issues.append(f"native/DemoWriter/Cargo.toml differs in [{section}]")
    if dst_toml.get("package", {}).get("autobins") is not False:
        issues.append("native/DemoWriter/Cargo.toml must set package.autobins = false")
    if dst_toml.get("package", {}).get("license") != "MIT":
        issues.append("native/DemoWriter/Cargo.toml must preserve MIT license")
    return issues


def sync_readme_revision(fork_dir: Path, rev: str, apply: bool) -> str | None:
    readme_path = fork_dir / "native/README.md"
    ensure_safe_path(readme_path, fork_dir)
    text = read_normalized_text(readme_path)
    match = README_REV_RE.search(text)
    if not match:
        raise ValueError(f"Could not locate demoparser revision link in {readme_path}")
    target_snippet = f"[demoparser at `{rev[:8]}`](https://github.com/jhohen217/demoparser/commit/{rev})"
    if match.group(0) == target_snippet:
        return None
    if apply:
        updated, count = README_REV_RE.subn(target_snippet, text, count=1)
        if count != 1:
            raise ValueError(f"Expected 1 revision match in {readme_path}, got {count}")
        readme_path.write_text(updated, encoding="utf-8", newline="\n")
        return f"UPDATED_REV: native/README.md -> {rev[:8]}"
    return f"DRIFT_REV: native/README.md ({match.group(2)[:8]} != {rev[:8]})"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Verify sync without writing (default)")
    mode.add_argument("--apply", action="store_true", help="Apply sync updates into --fork-dir")
    parser.add_argument(
        "--fork-dir",
        type=Path,
        default=DEFAULT_FORK_DIR,
        help=f"Path to cs2-demo-upgrade fork checkout (default: {DEFAULT_FORK_DIR})",
    )
    parser.add_argument("--rev", help="Commit SHA to record in native/README.md (default: HEAD)")
    parser.add_argument(
        "--ignore-rev",
        action="store_true",
        help="Skip native/README.md commit SHA comparison during --check",
    )
    args = parser.parse_args()

    apply_changes = args.apply
    fork_dir = args.fork_dir.resolve()
    if not (fork_dir / "Cargo.toml").is_file() or not (fork_dir / "native").is_dir():
        raise SystemExit(f"Invalid cs2-demo-upgrade fork directory: {fork_dir}")

    rev = resolve_git_rev(REPO, args.rev)
    pairs = collect_sync_pairs(REPO)
    expected_dsts = {pair.dst_rel for pair in pairs}

    changes: list[str] = []
    for pair in pairs:
        dst = fork_dir / pair.dst_rel
        if dst.exists():
            ensure_safe_path(dst, fork_dir)
        if not dst.is_file():
            if apply_changes:
                copy_normalized(pair.src, dst)
                changes.append(f"COPIED: {pair.dst_rel.as_posix()}")
            else:
                changes.append(f"MISSING: {pair.dst_rel.as_posix()}")
        elif not files_equal(pair.src, dst):
            if apply_changes:
                copy_normalized(pair.src, dst)
                changes.append(f"UPDATED: {pair.dst_rel.as_posix()}")
            else:
                changes.append(f"DRIFT: {pair.dst_rel.as_posix()}")

    for extra_rel in collect_extra_files(fork_dir, expected_dsts):
        extra_path = fork_dir / extra_rel
        ensure_safe_path(extra_path, fork_dir)
        if apply_changes:
            extra_path.unlink()
            changes.append(f"REMOVED: {extra_rel.as_posix()}")
        else:
            changes.append(f"EXTRA: {extra_rel.as_posix()}")

    manifest_issues = check_manifest_dependencies(REPO, fork_dir)
    changes.extend(f"MANIFEST: {issue}" for issue in manifest_issues)

    if apply_changes or not args.ignore_rev:
        rev_msg = sync_readme_revision(fork_dir, rev, apply=apply_changes)
        if rev_msg:
            changes.append(rev_msg)

    if not changes:
        print(f"OK: {len(pairs)} managed files synced with {fork_dir} (rev {rev[:8]})")
        return 0

    for line in changes:
        print(line)

    if not apply_changes or manifest_issues:
        return 1

    print(f"Synced {len(pairs)} managed files to {fork_dir} (rev {rev[:8]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
