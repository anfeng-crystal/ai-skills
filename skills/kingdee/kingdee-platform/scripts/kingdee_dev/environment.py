"""Bind one CLI invocation to a project and its selected Cosmic environment."""
from functools import lru_cache
import json
import os
from pathlib import Path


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


def task_space(explicit=None):
    """Bind only to a space supplied by the caller for this environment and task."""
    if explicit is None and selected == "dev":
        value = os.environ.get("KINGDEE_DEV_TASK_SPACE", "").strip()
        if not value:
            return None
        if not value.isascii() or not value.isdecimal():
            raise ValueError("KINGDEE_DEV_TASK_SPACE 须为本次任务的正整数空间编号")
        explicit = int(value)
    if explicit is not None and (type(explicit) is not int or not 0 < explicit <= 2**53 - 1):
        raise ValueError("--task-space 须为可精确表示的正整数")
    return explicit


def config_path(label):
    return PROJECT_ROOT / f"ok-cosmic.{label}.json"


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
    if selected == "dev":
        return
    # Keep reads scoped to the selected project. Native writes have a separate, narrow allowlist.
    if args.command == "api-inspect":
        return
    if args.command == "api-app" and args.mode in {"show", "preview", "ensure"}:
        return
    if args.command == "api-catalog" and args.mode == "verify":
        return
    if args.command == "metadata" and args.mode in {"inspect", "export", "session", "import"}:
        return
    if args.command == "integration-object" and args.mode in {"show-entity", "show-table"}:
        return
    if args.command == "template":
        if args.mode == "show" or (args.mode == "list" and (args.code or args.form)):
            return
    if args.command in {"integration-menu", "platform-menu"} and not args.check_platform:
        return
    if args.command == "bill" and args.mode == "check":
        return
    if args.command == "resource" and args.where and not args.check_platform:
        return
    if args.command == "logs" and args.scope and args.approval_ref:
        return
    if args.command == "service-flow" and args.mode in {
        "show", "resources", "export", "import-dts", "import-results", "run", "release", "wait", "instances"
    }:
        return
    if args.command == "mservice-api" and args.mode == "export":
        return
    if args.command == "data-integration" and args.mode in {"show", "export"}:
        return
    raise ValueError("所选操作不在生产入口支持范围内")
