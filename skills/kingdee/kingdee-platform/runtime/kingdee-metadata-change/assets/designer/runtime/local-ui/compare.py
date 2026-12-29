#!/usr/bin/env python3
"""Compare two local Cosmic layouts. Only rendered style differences leave the browser."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading


def arguments(argv=None):
    parser = argparse.ArgumentParser(description="在本机画布比较原包与候选包的可见样式。")
    parser.add_argument("before", type=Path, help="原包")
    parser.add_argument("after", type=Path, help="候选包")
    parser.add_argument("--parent", type=Path, action="append", default=[], help="两份布局共用的父包，可重复")
    parser.add_argument("--page", help="多页面包中要比较的表单编码")
    parser.add_argument("--layout", default="表单", help="表单、列表、移动表单或移动列表")
    parser.add_argument("--workbench", action="store_true", help="仅比较本地工作台，默认使用本机原厂画布")
    parser.add_argument("--task-space", type=int, required=True, help="本次任务正在使用的 ego-browser 空间编号")
    parser.add_argument("--limit", type=int, default=8, help="最多返回多少个元素的详细差异")
    args = parser.parse_args(argv)
    if args.task_space < 1 or args.limit < 0:
        parser.error("空间编号应为正整数，明细条数不能为负数。")
    paths = [args.before, args.after, *args.parent]
    if len(args.parent) > 31 or any(not path.is_file() for path in paths):
        parser.error("请选择存在的原包、候选包和最多 31 个父包。")
    return args


def compare(args, url):
    executable = shutil.which("ego-browser")
    if not executable:
        raise SystemExit("未找到 ego-browser。可用本地设计器的“样式对照”手动比较。")
    params = dict(vars(args), url=url)
    script = "const input = " + json.dumps(params, default=lambda p: str(p.resolve())) + ";\n"
    script += Path(__file__).with_suffix(".mjs").read_text(encoding="utf-8")
    result = subprocess.run([executable, "nodejs"], input=script, text=True, capture_output=True)
    # ego-browser writes the round's console output to stderr on some hosts.
    if result.returncode:
        raise SystemExit("本机测量未完成。请核对浏览器任务空间、控制状态和本机画布。")
    for line in (result.stdout + "\n" + result.stderr).splitlines():
        if line.startswith("LOCAL_STYLES="):
            return json.loads(line.split("=", 1)[1])
    raise SystemExit("未取得本机画布测量。请核对当前任务空间、浏览器控制状态和本机运行资源。")


def main():
    args = arguments()
    os.umask(0o077)
    sys.dont_write_bytecode = True
    import serve

    if not (serve.PUBLIC / "kd-libs/kdLibsRemoteEntry.js").is_file():
        raise SystemExit("请将 KINGDEE_DESIGNER_HOME 指向本机苍穹安装根目录。")
    with serve.LocalServer(("127.0.0.1", 0), serve.Handler) as server:
        server.address = "%s:%d" % server.server_address
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            report = compare(args, "http://" + server.address + "/")
        finally:
            server.shutdown()
            thread.join()
            for worker in (serve.NATIVE, serve.PREVIEW):
                with worker.lock:
                    worker.close()
    print(json.dumps(report, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
