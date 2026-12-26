"""Run tools from the DEV integration tools menu."""
import os
from pathlib import Path

from runner import invoke


def add_integration_tools_command(commands):
    command = commands.add_parser("integration-tool", help="使用 DEV 集成工具")
    tools = command.add_subparsers(dest="mode", required=True)
    converter = tools.add_parser("convert-code", help="使用原生代码转换工具转换 Curl 和集成云脚本")
    converter.add_argument("--from", dest="source_type", choices=("curl", "isc"), default="curl")
    converter.add_argument("--to", dest="target_type", choices=("curl", "isc"), default="isc")
    converter.add_argument("--input", type=Path, required=True, help="源代码 UTF-8 文件")
    result = converter.add_mutually_exclusive_group()
    result.add_argument("--output", type=Path, help="目标文件路径，省略时验证转换并丢弃文本")
    result.add_argument("--expect-error", help="断言原生拒绝提示包含指定文本")
    converter.add_argument("--prepare-test", action="store_true", help="打开原生测试工具并核对所载入脚本")
    converter.add_argument("--timeout", type=int, default=60)
    converter.set_defaults(verify_timeout=0, handler=convert_code)


def convert_code(args):
    source = args.input.read_text(encoding="utf-8-sig")
    if not source.strip() or "\x00" in source:
        raise ValueError("源代码文件需要包含有效的非空文本")
    if args.expect_error is not None and not args.expect_error.strip():
        raise ValueError("--expect-error 需要提供预期错误文本")
    if args.expect_error is not None and args.prepare_test:
        raise ValueError("预期转换失败时无法准备原生测试")
    output = args.output.absolute() if args.output else None
    if output and (not output.parent.is_dir() or os.path.lexists(output)):
        raise ValueError("请指定已存在目录下尚未被占用的目标文件")
    invoke("integration-tool-convert-code", args.timeout, context={"form": "isc_convert_code", "source": source,
           "sourceType": args.source_type, "targetType": args.target_type, "prepareTest": args.prepare_test,
           "expectedError": args.expect_error}, output=str(output) if output else None)
    return 0
