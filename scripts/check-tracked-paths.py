"""Reject literal backslashes in Git filenames, including names quoted by git ls-files."""
import os
from pathlib import Path
import subprocess
import sys


def invalid_paths(root):
    names = subprocess.check_output(["git", "-C", os.fspath(root), "ls-files", "-z"]).split(b"\0")
    return [os.fsdecode(name) for name in names if b"\\" in name]


if __name__ == "__main__":
    invalid = invalid_paths(Path(__file__).resolve().parents[1])
    for name in invalid:
        print(f"Nonportable tracked filename: {name!r}", file=sys.stderr)
    raise SystemExit(bool(invalid))
