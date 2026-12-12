"""Resolve missing CLI imports from the skill's requirements without replaying commands."""
import hashlib
from importlib.machinery import PathFinder
import os
from pathlib import Path
import re
import subprocess
import sys
import sysconfig
import tempfile


PACKAGES = {
    "psycopg2": "psycopg2-binary",
    "openpyxl": "openpyxl",
    "requests": "requests",
    "dotenv": "python-dotenv",
    "Crypto": "pycryptodome",
    "tzdata": "tzdata",
}


def cache_root():
    configured = os.environ.get("KINGDEE_TESTING_CACHE_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        cache = Path(os.environ["LOCALAPPDATA"])
    elif sys.platform == "darwin":
        cache = Path.home() / "Library" / "Caches"
    else:
        cache = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return cache / "kingdee-testing"


def runnable(command, **kwargs):
    return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=180, **kwargs).returncode == 0


def usable(directory, module):
    if not directory.is_dir():
        return False
    # An interrupted install may leave a package directory without its extensions.
    check = "import sys; sys.path.insert(0, sys.argv[1]); sys.exit(not __import__(sys.argv[2]).__file__)"
    return runnable([sys.executable, "-I", "-S", "-c", check, str(directory), module])


def install(directory, requirement, module):
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as work:
        stage = Path(work) / "packages"
        python = Path(sys.executable)
        if not runnable([str(python), "-I", "-m", "pip", "--version"]):
            import venv
            root = Path(work) / "venv"
            # Relocating a standalone Python binary can break its libpython rpath.
            venv.EnvBuilder(with_pip=True, symlinks=os.name != "nt").create(root)
            python = root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        command = [str(python), "-I", "-m", "pip", "install", "--disable-pip-version-check",
                   "--no-input", "--target", str(stage), requirement]
        env = {k: v for k, v in os.environ.items() if k not in {
            "PIP_USER", "PIP_TARGET", "PIP_PREFIX", "PIP_ROOT", "PIP_PYTHON", "PIP_REQUIREMENT", "PIP_EDITABLE",
        }}
        if not runnable(command, env=env) or not usable(stage, module):
            raise ValueError("依赖安装或导入检查失败")
        if directory.exists():
            if usable(directory, module):
                return
            try:
                directory.rename(Path(work) / "incomplete")
            except FileNotFoundError:  # A concurrent repair moved the same directory.
                pass
        try:
            stage.rename(directory)
        except OSError:
            if not usable(directory, module):
                raise


class MissingCliDependency:
    @staticmethod
    def find_spec(fullname, path=None, target=None):
        package = PACKAGES.get(fullname)
        if not package or path is not None:
            return None
        try:
            lines = Path(__file__).with_name("requirements.txt").read_text(encoding="utf-8").splitlines()
            requirement, = (line.strip() for line in lines if re.match(rf"^\s*{re.escape(package)}\s*[<>=!~]", line))
            key = hashlib.sha256(requirement.encode()).hexdigest()[:12]
            directory = cache_root() / sys.implementation.cache_tag / sysconfig.get_platform() / f"{package}-{key}"
            if not usable(directory, fullname):
                install(directory, requirement, fullname)
            # Only make the requested package and its own dependencies visible.
            sys.path.append(str(directory))
            return PathFinder.find_spec(fullname, [str(directory)])
        except (ImportError, OSError, ValueError, subprocess.SubprocessError):
            raise ValueError(f"无法准备 {package}，请检查 Python、包源和 KINGDEE_TESTING_CACHE_DIR 写入权限") from None


def enable_cli_dependencies():
    # The standard finders take precedence. Lazy imports keep validation offline
    # and let an in-flight operation continue at the import without restarting.
    sys.meta_path.append(MissingCliDependency)
