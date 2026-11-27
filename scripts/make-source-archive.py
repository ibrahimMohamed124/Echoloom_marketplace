#!/usr/bin/env python3
"""Package current non-ignored repository files for source sharing."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OMIT_PARTS = {
    ".git",
    ".local",
    ".anchor",
    "target",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".next",
}
PRIVATE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore", ".seed"}
SOURCE_SUFFIXES = {
    ".c",
    ".css",
    ".go",
    ".html",
    ".js",
    ".jsx",
    ".md",
    ".py",
    ".rs",
    ".sh",
    ".toml",
    ".ts",
    ".tsx",
    ".txt",
    ".yml",
    ".yaml",
}
PRIVATE_MARKERS = (
    b"-----BEGIN PRIVATE KEY-----",
    b"-----BEGIN RSA PRIVATE KEY-----",
    b"-----BEGIN EC PRIVATE KEY-----",
    b"-----BEGIN OPENSSH PRIVATE KEY-----",
)


def excluded(relative: Path, content: bytes | None = None) -> bool:
    parts = relative.parts
    name = relative.name
    if any(part in OMIT_PARTS for part in parts):
        return True
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return True
    if relative.suffix.lower() in PRIVATE_SUFFIXES | {".db", ".sqlite", ".sqlite3", ".log"}:
        return True
    if name.lower().endswith("-keypair.json"):
        return True
    if content is not None:
        if relative.suffix.lower() not in SOURCE_SUFFIXES and any(
            marker in content for marker in PRIVATE_MARKERS
        ):
            return True
        if relative.suffix.lower() == ".json":
            try:
                value = json.loads(content)
            except (UnicodeDecodeError, json.JSONDecodeError):
                value = None
            if isinstance(value, list) and len(value) == 64 and all(
                isinstance(item, int) and 0 <= item <= 255 for item in value
            ):
                return True
    return False


def main() -> int:
    if len(sys.argv) != 2:
        print(f"usage: {Path(sys.argv[0]).name} OUTPUT.zip", file=sys.stderr)
        return 2

    output = Path(sys.argv[1]).expanduser().resolve()
    if output == ROOT or ROOT in output.parents:
        print("output archive must be outside the repository", file=sys.stderr)
        return 2
    if output.exists():
        print("output archive already exists; choose a new path", file=sys.stderr)
        return 2
    if not output.parent.is_dir():
        print("output directory does not exist", file=sys.stderr)
        return 2

    listed = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=ROOT,
    )
    paths = sorted({Path(os.fsdecode(item)) for item in listed.split(b"\0") if item})
    added = 0
    with zipfile.ZipFile(output, mode="x", compression=zipfile.ZIP_DEFLATED) as archive:
        for relative in paths:
            source = ROOT / relative
            if not source.exists() and not source.is_symlink():
                continue
            if source.is_symlink():
                target = os.readlink(source).encode()
                if excluded(relative, target):
                    continue
                info = zipfile.ZipInfo(f"Echoloom_marketplace/{relative.as_posix()}")
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(info, target)
            elif source.is_file():
                content = source.read_bytes()
                if excluded(relative, content):
                    continue
                archive.writestr(f"Echoloom_marketplace/{relative.as_posix()}", content)
            else:
                continue
            added += 1

    print(f"Created {output} with {added} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
