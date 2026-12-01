"""Invoke the DEV application's existing signed form transport."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from xml.etree import ElementTree

from environment import PROJECT_ROOT
from database import SKILL_ROOT, dev_settings, metadata_state
from operation_routes import read_operation_routes
from packages import canonical
from contextlib import closing
from time import monotonic, sleep

NATIVE = Path(__file__).with_name("native.mjs")
NATIVE_PARTS = (NATIVE.with_name("operation_routes.mjs"), NATIVE, NATIVE.with_name("printing.mjs"), NATIVE.with_name("features.mjs"),
                NATIVE.with_name("templates.mjs"), NATIVE.with_name("fixtures.mjs"),
                NATIVE.with_name("serviceflows.mjs"), NATIVE.with_name("valuerules.mjs"),
                NATIVE.with_name("integrationobjects.mjs"), NATIVE.with_name("dataintegration.mjs"),
                NATIVE.with_name("webapi.mjs"), NATIVE.with_name("webapi_category.mjs"), NATIVE.with_name("metadata_export.mjs"),
                NATIVE.with_name("filetransfer.mjs"), NATIVE.with_name("custom_api.mjs"), NATIVE.with_name("mservice_api.mjs"),
                NATIVE.with_name("external_api.mjs"), NATIVE.with_name("flow_api.mjs"), NATIVE.with_name("integration_tools.mjs"))


def browser_executable():
    configured = os.environ.get("KINGDEE_CLI_BROWSER")
    if configured:
        executable = shutil.which(str(Path(configured).expanduser()))
        if not executable:
            raise ValueError("KINGDEE_CLI_BROWSER 需要指向可执行的 ego-browser")
        return executable
    executable = shutil.which("ego-browser") or shutil.which(
        str(Path.home() / ".local" / "bin" / "ego-browser")
    )
    if not executable:
        raise ValueError("请安装 ego-browser 并加入 PATH，或设置 KINGDEE_CLI_BROWSER")
    return executable


def invoke(mode, timeout, **data):
    executable = browser_executable()
    _, origin, account = dev_settings()
    routes = read_operation_routes(data.get("context", {}))
    payload = {"origin": origin, "account": account, "mode": mode, "timeout": timeout,
               "operationRoutes": routes, **data}
    script = "const input = " + json.dumps(payload, ensure_ascii=True) + ";\n" + "\n".join(
        part.read_text(encoding="utf-8") for part in NATIVE_PARTS)
    events = []
    with subprocess.Popen([executable, "nodejs"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, encoding="utf-8") as process:
        with closing(process.stdin) as stdin:
            stdin.write(script)
        with closing(process.stdout) as stdout:
            for line in stdout:
                if not line.startswith("DEVCLI "):
                    continue
                event = json.loads(line.removeprefix("DEVCLI "))
                events.append(event)
                print(json.dumps(event, ensure_ascii=False), flush=True)
        if process.wait():
            raise ValueError("DEV 平台动作未确认完成。请按已输出的步骤和 TraceId 核对状态，再决定是否重试")
    if not events:
        raise ValueError("DEV 平台未返回可验证的动作结果")
    return events


def monitor_logs(args):
    if not re.fullmatch(r"[0-9a-fA-F]{8,32}", args.trace_id):
        raise ValueError("无效的 TraceId")
    skill = Path(os.environ.get("KINGDEE_OBSERVABILITY_SKILL") or SKILL_ROOT.parent / "kingdee-observability")
    tool = skill.expanduser().resolve() / "scripts" / "monitor-logs.py"
    if not tool.is_file():
        raise ValueError("请将 KINGDEE_OBSERVABILITY_SKILL 指向已安装的 kingdee-observability 目录")
    command = [sys.executable, str(tool), args.mode, "--env", args.env, "--scope", args.scope or "DEV CLI 验收",
               "--approval-ref", args.approval_ref or "DEV CLI 只读日志查询",
               "--trace-id", args.trace_id, "--limit", str(args.limit), "--max-total", str(args.limit)]
    if args.level:
        command.extend(["--level", args.level])
    if args.mode == "query":
        command.extend(["--start", args.start, "--end", args.end])
    else:
        command.extend(["--duration", str(args.duration), "--interval", str(args.interval)])
    return subprocess.run(command, check=False, env={**os.environ, "KINGDEE_PROJECT_ROOT": str(PROJECT_ROOT)}).returncode


def export_integration_resource(output, timeout, entity, record_id, code, *, discard_after_verify=False):
    path = output.absolute() if output else None
    if path and (path.suffix.lower() != ".dts" or not path.parent.is_dir() or os.path.lexists(path)):
        raise ValueError("请指定存在的目录和未被占用的 DTS 文件名")
    invoke("integration-export", timeout, context={"entity": entity, "id": record_id, "code": code},
           output=str(path) if path else None, discardAfterVerify=discard_after_verify)
    return 0


def version_present(version, rows):
    boundary = re.compile(rf"(?<![0-9]){re.escape(version)}(?![0-9])")
    return any(boundary.search(row["fdata"] or "") for row in rows if row["ftype"] in {3, 10, 11})


def design_matches(expected, rows):
    if len(rows) != 1:
        return False
    actual = rows[0]
    return (
        actual["fid"] == expected["id"]
        and str(actual["fversion"]) == expected["version"]
        and canonical(ElementTree.fromstring(actual["fdata"])) == expected["xml"]
    )


def match_runtime(rows, before, version, required_type):
    primary = [row for row in rows if row["ftype"] == required_type and row["fdata"]]
    if not primary:
        return False
    if version_present(version, rows):
        return True
    if before == rows:
        return False
    previous = {row["ftimestamp"] for row in before if row["ftype"] == required_type}
    return any(row["ftimestamp"] not in previous for row in primary)


def verify_page(page, previous, timeout):
    deadline = monotonic() + timeout
    while True:
        current = metadata_state(page.code, page.entity["number"])
        result = {
            "form": page.code,
            "design_form": design_matches(page.design, current["form"]),
            "design_entity": design_matches(page.entity, current["entity"]),
            "runtime_form": match_runtime(current["runtime_form"], previous["runtime_form"], page.design["version"], 1),
            "runtime_entity": match_runtime(current["runtime_entity"], previous["runtime_entity"], page.design["version"], 11),
        }
        if all(value for key, value in result.items() if key != "form") or monotonic() >= deadline:
            return result
        sleep(min(1, max(0, deadline - monotonic())))
