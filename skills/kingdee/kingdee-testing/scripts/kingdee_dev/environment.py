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
    # Only these handlers and options are implemented entirely as bounded reads.
    if args.command in {"integration-menu", "platform-menu"} and not args.check_platform:
        return
    if args.command == "bill" and args.mode == "check":
        return
    if args.command == "resource" and args.where and not args.check_platform:
        return
    if args.command == "logs" and args.scope and args.approval_ref:
        return
    if args.command == "service-flow" and args.mode in {"show", "resources", "export", "run", "release", "wait", "instances"}:
        return
    if args.command == "mservice-api" and args.mode == "export":
        return
    raise ValueError("生产入口仅支持限定查询、服务流程运行发布及指定资源导出")
