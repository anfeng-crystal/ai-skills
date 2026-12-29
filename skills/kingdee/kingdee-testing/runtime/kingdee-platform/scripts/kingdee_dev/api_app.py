"""Verify or provision an enhanced AccessToken test application on the selected site."""
from pathlib import Path
import re

import environment
from runner import invoke


def add_api_app_command(commands):
    parser = commands.add_parser("api-app", help="在所选环境核对或新建增强型 Token 测试应用")
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode, help_text in (
        ("show", "按编码回读并核对已有测试应用"),
        ("preview", "预览创建和策略校验，不保存应用或密钥"),
        ("ensure", "缺失时创建，按上海时区设置约 24 小时有效期，已存在时只读核对"),
    ):
        op = modes.add_parser(mode, help=help_text, description=help_text)
        op.add_argument("code", help="第三方应用编码，最多 20 个字符")
        if mode == "ensure":
            op.add_argument("--name", required=True, help="目标应用名称")
        if mode != "preview":
            op.add_argument("--output", required=mode == "ensure", type=Path,
                            help="私有认证 JSON，首次创建时独占写入，已有应用仅比对配置身份")
        op.add_argument("--task-space", type=int, help="复用当前代理控制的 ego-browser 任务空间，另开临时页")
        op.add_argument("--timeout", type=int, default=75)
        op.set_defaults(verify_timeout=0, handler=run_api_app)


def run_api_app(args):
    if args.env not in {"dev", "prod"} or args.env != environment.selected:
        raise ValueError("第三方应用目标与当前平台环境不一致")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,20}", args.code):
        raise ValueError("应用编码须为 1 至 20 位字母、数字、下划线或短横线")
    if args.task_space is not None and args.task_space <= 0:
        raise ValueError("任务空间 ID 必须为正整数")
    context = {"entity": "third_app", "code": args.code, "operation": args.mode}
    if args.mode == "ensure":
        if not args.name.strip() or len(args.name) > 200:
            raise ValueError("应用名称不能为空或超过 200 个字符")
        context["name"] = args.name
    if getattr(args, "output", None):
        output = args.output.expanduser().absolute()
        if output.suffix.lower() != ".json":
            raise ValueError("请指定独立的私有 JSON 配置路径")
        context["output"] = str(output)
    events = invoke("api-app", args.timeout, context=context, taskSpaceId=args.task_space)
    results = [event for event in events if event.get("step") == "api-app-readback"]
    if len(results) != 1 or results[0].get("code") != args.code or results[0].get("passed") is not True:
        raise ValueError("未确认目标环境中的第三方应用，请按编码回读")
    return 0
