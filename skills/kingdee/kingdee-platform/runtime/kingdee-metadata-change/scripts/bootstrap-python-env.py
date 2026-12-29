#!/usr/bin/env python3
"""Prepare a local Python runtime for the metadata authoring skill."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import venv
from collections.abc import Iterable
from pathlib import Path


REQUIRED = {"psycopg2": "psycopg2-binary"}


def venv_dir() -> Path:
    configured = os.environ.get("KINGDEE_METADATA_CHANGE_VENV")
    if configured:
        return Path(configured).expanduser().resolve()
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        cache_root = Path(os.environ["LOCALAPPDATA"]) / "Codex"
    elif sys.platform == "darwin":
        cache_root = Path.home() / "Library" / "Caches" / "Codex"
    else:
        cache_root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "codex"
    return cache_root / "kingdee-metadata-change" / "python-env"


def python_path(root: Path) -> Path:
    return root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def usable(python: Path, modules: Iterable[str] = REQUIRED) -> bool:
    code = ";".join(f"import {name}" for name in modules)
    try:
        return subprocess.run(
            [str(python), "-c", code], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        ).returncode == 0
    except OSError:
        return False


def create_venv(directory: Path) -> Path:
    for root in (directory, directory / ".metadata-recovery"):
        python = python_path(root)
        if (root / "pyvenv.cfg").is_file() and usable(python, ["sys"]):
            return python
        if not root.exists() or not any(root.iterdir()):
            # Standalone POSIX interpreters may use a relative path to libpython.
            venv.EnvBuilder(with_pip=True, symlinks=os.name != "nt").create(root)
            return python
    raise RuntimeError("没有可用虚拟环境，请将 KINGDEE_METADATA_CHANGE_VENV 指向空目录")


def ensure_python() -> Path:
    # A venv's Python may be a symlink. Its location selects the environment.
    current = Path(sys.executable)
    if usable(current):
        return current
    python = create_venv(venv_dir())
    if not usable(python):
        if not usable(python, ["pip"]):
            subprocess.run([str(python), "-m", "ensurepip", "--upgrade"], stdout=sys.stderr, check=True)
        # A missing module may still have an installed dist-info record.
        command = [str(python), "-m", "pip", "install", "--disable-pip-version-check", "--force-reinstall"]
        index = os.environ.get("KINGDEE_METADATA_CHANGE_PIP_INDEX_URL")
        if index:
            command.extend(["--index-url", index])
        command.extend(REQUIRED.values())
        subprocess.run(command, stdout=sys.stderr, check=True)
    if not usable(python):
        raise RuntimeError("依赖安装后 psycopg2 仍不可用")
    return python


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    command = args.command[1:] if args.command and args.command[0] == "--" else args.command
    try:
        python = ensure_python()
    except Exception as exc:
        print(f"[ERROR] Python 环境准备失败: {exc}", file=sys.stderr)
        return 1
    if not command:
        print(python)
        return 0
    return subprocess.run([str(python), *command], check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
