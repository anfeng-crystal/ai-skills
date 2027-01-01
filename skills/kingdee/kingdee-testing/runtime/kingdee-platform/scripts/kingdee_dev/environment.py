"""Bind one CLI invocation to a project and its selected Cosmic environment."""
from functools import lru_cache
import json
import os
from pathlib import Path


def companion(name):
    """A platform embedded in testing already lives inside its private runtime."""
    root = Path(__file__).resolve().parents[2]
    runtime = root.parent if root.parent.name == "runtime" and (root / "guide.md").is_file() else root / "runtime"
    return runtime / name


def project_root():
    configured = os.environ.get("KINGDEE_PROJECT_ROOT")
    if configured:
        return Path(configured).expanduser().resolve()
    cwd = Path.cwd()
    for directory in (cwd, *cwd.parents):
        if any((directory / f"ok-cosmic.{label}.json").is_file() for label in ("dev", "prod")):
            return directory
    return cwd


PROJECT_ROOT = project_root()
selected = "dev"


def select(label):
    global selected
    if label not in {"dev", "prod"}:
        raise ValueError("环境须为 dev 或 prod")
    selected = label
    read_profile.cache_clear()


def setting_name(suffix, label=None):
    return f"KINGDEE_{(label or selected).upper()}_{suffix}"


def secret_env_name(explicit, suffix):
    name = setting_name(suffix) if explicit is None else explicit
    other = "prod" if selected == "dev" else "dev"
    if not isinstance(name, str) or not name.strip() or name.upper().startswith(setting_name("", other)):
        raise ValueError(f"请使用 {selected} 环境的凭据变量名")
    return name


def task_space(explicit=None):
    """Bind only to a space supplied by the caller for this environment and task."""
    key = setting_name("TASK_SPACE")
    if explicit is None:
        value = os.environ.get(key, "").strip()
        if not value:
            return None
        if not value.isascii() or not value.isdecimal():
            raise ValueError(f"{key} 须为本次任务的正整数空间编号")
        explicit = int(value)
    if explicit is not None and (type(explicit) is not int or not 0 < explicit <= 2**53 - 1):
        raise ValueError("--task-space 须为可精确表示的正整数")
    return explicit


def config_path(label):
    return PROJECT_ROOT / f"ok-cosmic.{label}.json"


def require_project_config():
    """Fail before importing optional database drivers when the project is missing."""
    path = config_path(selected)
    if not path.is_file():
        raise ValueError(f"当前工程缺少 {path.name}，请核对工程和环境")


@lru_cache(maxsize=2)
def read_profile(label):
    path = PROJECT_ROOT / "config" / f"kingdee-cli.{label}.json"
    if not path.exists():
        return {}
    profile = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(profile, dict) or not isinstance(profile.get("dbRoutes", {}), dict):
        raise ValueError(f"{path.name} 须为项目配置对象，dbRoutes 须为路由与库名映射")
    return profile


def profile():
    return read_profile(selected)


def check_operation(args):
    select(args.env)
