#!/usr/bin/env python3
"""
Ensure the Python runtime needed by Kingdee metadata scripts.

The script creates a local virtual environment when the current interpreter is
missing required packages, installs the missing dependencies, then optionally
runs the requested metadata script with the prepared interpreter.
"""

import argparse
import os
import subprocess
import sys
import venv
from pathlib import Path
from typing import Iterable, List, Optional, Sequence


REQUIRED_PACKAGES = {
    "psycopg2": "psycopg2-binary",
}


DEFAULT_INDEX_URLS = [
    None,
    "https://pypi.tuna.tsinghua.edu.cn/simple",
    "https://mirrors.aliyun.com/pypi/simple",
]


def skill_root() -> Path:
    return Path(__file__).resolve().parents[1]


def default_venv_dir() -> Path:
    raw_path = os.environ.get("KINGDEE_METADATA_ANALYZER_VENV")
    if raw_path:
        return Path(raw_path).expanduser().resolve()
    # Existing local installs keep their interpreter. New environments survive upgrades.
    legacy = skill_root() / ".venv"
    if legacy.is_dir():
        return legacy
    return Path.home() / ".cache" / "kingdee-metadata" / "python-env"


def venv_python(venv_dir: Path) -> Path:
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def python_is_runnable(python: Path) -> bool:
    try:
        result = subprocess.run(
            [str(python), "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return False
    return result.returncode == 0


def importable(python: Path, modules: Iterable[str]) -> bool:
    if not python_is_runnable(python):
        return False
    code = "import " + ", ".join(modules)
    result = subprocess.run(
        [str(python), "-c", code],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def create_venv(venv_dir: Path) -> Path:
    # A configured directory can contain unrelated files or a broken interpreter.
    for root in (venv_dir, venv_dir / ".metadata-recovery"):
        python = venv_python(root)
        if (root / "pyvenv.cfg").is_file() and python_is_runnable(python):
            return python
        if not root.exists() or not any(root.iterdir()):
            # Standalone POSIX Python builds can locate libpython relative to the executable.
            venv.EnvBuilder(with_pip=True, symlinks=os.name != "nt").create(str(root))
            return python
    raise RuntimeError("No usable virtual environment. Set KINGDEE_METADATA_ANALYZER_VENV to an empty directory.")


def configured_index_urls() -> List[Optional[str]]:
    raw = os.environ.get("KINGDEE_METADATA_ANALYZER_PIP_INDEX_URLS") or os.environ.get(
        "KINGDEE_METADATA_ANALYZER_PIP_INDEX_URL"
    )
    if not raw:
        return DEFAULT_INDEX_URLS
    values = [item.strip() for item in raw.replace(";", ",").split(",")]
    urls = [item for item in values if item]
    return urls or DEFAULT_INDEX_URLS


def install_requirements(python: Path, packages: Sequence[str]) -> None:
    if not importable(python, ["pip"]):
        subprocess.run([str(python), "-m", "ensurepip", "--upgrade"], stdout=sys.stderr, check=True)
    last_error: subprocess.CalledProcessError | None = None
    for index_url in configured_index_urls():
        # A failed import can leave dist-info behind, which fools a normal pip install.
        command = [str(python), "-m", "pip", "install", "--disable-pip-version-check", "--force-reinstall"]
        if index_url:
            command.extend(["--index-url", index_url])
        command.extend(packages)
        result = subprocess.run(command, stdout=sys.stderr, check=False)
        if result.returncode == 0:
            return
        last_error = subprocess.CalledProcessError(result.returncode, command)
    if last_error:
        raise last_error
    raise RuntimeError("No pip index URLs are configured.")


def ensure_python() -> Path:
    modules = list(REQUIRED_PACKAGES)
    # A venv's Python may be a symlink. Its location selects the environment.
    current = Path(sys.executable)
    if importable(current, modules):
        return current

    prepared = create_venv(default_venv_dir())
    if not importable(prepared, modules):
        install_requirements(prepared, list(REQUIRED_PACKAGES.values()))
    if not importable(prepared, modules):
        raise RuntimeError("Python dependencies are still unavailable after installation.")
    return prepared


def run_with_python(python: Path, command: Sequence[str]) -> int:
    if not command:
        print(str(python))
        return 0
    return subprocess.run([str(python), *command], check=False).returncode


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(
        description="Create or reuse a local Python environment for Kingdee metadata scripts."
    )
    parser.add_argument(
        "command",
        nargs=argparse.REMAINDER,
        help="Optional command to run with the prepared Python, usually after --.",
    )
    args = parser.parse_args(argv)

    command = args.command
    if command and command[0] == "--":
        command = command[1:]

    try:
        python = ensure_python()
    except Exception as exc:
        print(f"[ERROR] Python environment bootstrap failed: {exc}", file=sys.stderr)
        return 1
    return run_with_python(python, command)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
