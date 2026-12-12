"""Load only the requested DB-API driver, keeping pip out of the active environment."""
from importlib import import_module, invalidate_caches
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile
from types import ModuleType


PACKAGES = {
    "psycopg2": "psycopg2-binary",
    "pymysql": "pymysql",
    "pymssql": "pymssql",
    "oracledb": "oracledb",
}


def _cache_root() -> Path:
    configured = os.environ.get("KINGDEE_SQL_CACHE_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        base = Path(os.environ["LOCALAPPDATA"])
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "kingdee-sql-and-data"


def _run(command, **kwargs) -> bool:
    return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=180, **kwargs).returncode == 0


def _usable(directory: Path, module: str) -> bool:
    # Test native extensions in isolation so a broken cache cannot poison sys.modules.
    check = "import sys; sys.path.insert(0, sys.argv[1]); sys.exit(not callable(__import__(sys.argv[2]).connect))"
    return directory.is_dir() and _run([sys.executable, "-I", "-S", "-c", check, str(directory), module])


def _install(directory: Path, module: str, package: str) -> None:
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as work:
        stage = Path(work) / "packages"
        python = Path(sys.executable)
        if not _run([str(python), "-I", "-m", "pip", "--version"]):
            # A uv-created interpreter may lack pip. Seed only a disposable venv.
            root = Path(work) / "venv"
            if not _run([str(python), "-I", "-m", "venv", str(root)]):
                raise RuntimeError("无法准备临时 Python 环境")
            python = root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        env = {k: v for k, v in os.environ.items() if k not in {
            "PIP_USER", "PIP_TARGET", "PIP_PREFIX", "PIP_ROOT", "PIP_PYTHON", "PIP_REQUIREMENT", "PIP_EDITABLE",
        }}
        command = [str(python), "-I", "-m", "pip", "install", "--disable-pip-version-check",
                   "--no-input", "--no-cache-dir", "--target", str(stage), package]
        if not _run(command, env=env) or not _usable(stage, module):
            raise RuntimeError("驱动安装或导入检查失败")
        # Publish a verified directory in one rename. Another process may win the race.
        if directory.exists():
            if _usable(directory, module):
                return
            try:
                directory.rename(Path(work) / "incomplete")
            except FileNotFoundError:
                pass
        try:
            stage.rename(directory)
        except OSError:
            if not _usable(directory, module):
                raise


def load_driver(module: str) -> ModuleType:
    """Install only when the requested module itself is absent."""
    if module not in PACKAGES:
        raise RuntimeError("不支持的数据库驱动")
    package = PACKAGES[module]
    try:
        try:
            driver = import_module(module)
        except ModuleNotFoundError as exc:
            if exc.name != module:
                raise
            directory = _cache_root() / sys.implementation.cache_tag / sysconfig.get_platform() / package
            if not _usable(directory, module):
                _install(directory, module, package)
            if str(directory) not in sys.path:
                sys.path.append(str(directory))
            invalidate_caches()
            driver = import_module(module)
        if not callable(getattr(driver, "connect", None)):
            raise ImportError("驱动缺少 connect")
        return driver
    except Exception:
        raise RuntimeError(f"无法准备 {package}，请检查 Python、包源和 KINGDEE_SQL_CACHE_DIR 写入权限") from None
