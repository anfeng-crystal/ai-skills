"""Invoke the selected application's existing signed form transport."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from xml.etree import ElementTree

from environment import PROJECT_ROOT
from database import platform_settings, metadata_state
import environment
from operation_routes import METADATA_PORTAL_FORMS, read_operation_routes
from platform_auth import BROWSER_SESSION_SCRIPT, browser_session_cache, isolated_browser_session, known_browser_user
from packages import canonical
from contextlib import closing
from time import monotonic, sleep

NATIVE = Path(__file__).with_name("native.mjs")
NATIVE_PARTS = (BROWSER_SESSION_SCRIPT, NATIVE.with_name("operation_routes.mjs"), NATIVE.with_name("serviceflow_release.mjs"), NATIVE, NATIVE.with_name("printing.mjs"), NATIVE.with_name("features.mjs"),
                NATIVE.with_name("templates.mjs"), NATIVE.with_name("fixtures.mjs"),
                NATIVE.with_name("serviceflows.mjs"), NATIVE.with_name("valuerules.mjs"),
                NATIVE.with_name("integrationobjects.mjs"), NATIVE.with_name("dataintegration.mjs"),
                NATIVE.with_name("webapi.mjs"), NATIVE.with_name("webapi_category.mjs"), NATIVE.with_name("metadata_export.mjs"),
                NATIVE.with_name("filetransfer.mjs"), NATIVE.with_name("custom_api.mjs"), NATIVE.with_name("mservice_api.mjs"),
                NATIVE.with_name("external_api.mjs"), NATIVE.with_name("flow_api.mjs"), NATIVE.with_name("integration_tools.mjs"),
                NATIVE.with_name("api_app.mjs"), NATIVE.with_name("api_catalog.mjs"))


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
    isolated = data.get("isolatedBrowser", False)
    if not isolated:
        space = environment.task_space(data.get("taskSpaceId"))
        if space is not None:
            data["taskSpaceId"] = space
    if isolated and (mode != "service-flow-check" or data.get("context", {}).get("operation") != "show"):
        raise ValueError("隔离浏览器仅支持服务流程详情核对")
    context = data.get("context", {})
    if mode == "api-app" and (context.get("entity") != "third_app" or
                              context.get("operation") not in {"show", "preview", "ensure"}):
        raise ValueError("第三方应用动作不在指定范围内")
    if mode == "api-catalog" and (context.get("entity") != "third_app" or
                                  context.get("api", {}).get("code") != "queryOpenApi" or
                                  context.get("operation") not in {"import", "grant", "revoke", "disable", "delete"}):
        raise ValueError("清单核对仅支持对 queryOpenApi 执行指定的登记及恢复动作")
    _, origin, account = platform_settings()
    if isolated:
        executable = shutil.which("node")
        if not executable:
            raise ValueError("隔离浏览器需要 Node.js 和 Playwright Chromium")
    else:
        executable = browser_executable()
    routes = (read_operation_routes(context, owners=METADATA_PORTAL_FORMS)
              if mode.startswith("metadata-") else read_operation_routes(context))
    payload = {**data, "environment": environment.selected, "expectedUser": known_browser_user(origin, account),
               "origin": origin, "account": account, "mode": mode, "timeout": timeout,
               "operationRoutes": routes}
    native_script = "\n".join(part.read_text(encoding="utf-8") for part in NATIVE_PARTS)
    status, events = run_native_process(executable, payload, native_script)
    if status and [event.get("step") for event in events] == ["platform-session-required"]:
        if payload.get("taskSpaceId"):
            raise ValueError("指定任务空间未通过登录校验，未重登或接管其他会话。请核对当前空间和登录状态")
        if isolated:
            with isolated_browser_session(origin, account, payload["expectedUser"]) as private:
                payload["browserSession"] = private
                status, events = run_native_process(executable, payload, native_script)
        else:
            payload["browserSession"] = browser_session_cache(origin, account)
            status, events = run_native_process(executable, payload, native_script)
    if status and isolated and any(event.get("step") == "isolated-browser-restricted" for event in events):
        raise ValueError("当前沙箱无法启动桌面 Chrome，未登录或执行平台动作。请在支持隔离浏览器的环境复核。")
    if status and isolated and any(event.get("step") == "isolated-browser-unavailable" for event in events):
        raise ValueError("隔离浏览器启动失败，请检查 Playwright 依赖和 Chromium 无头组件")
    if status and payload.get("taskSpaceId") and not events:
        raise ValueError("未收到任务空间回执，请核对空间归属、是否正在执行及页面状态。未另开空间或重放操作")
    # 仅把已写入的单页 ZIP 交回导出器复核。浏览器进程失败仍须报告。
    if status and mode == "metadata-export" and payload.get("output") and not payload.get("discardAfterVerify"):
        downloads = [event for event in events if event.get("step") == "download-verified"]
        if (len(downloads) == 1 and downloads[0] is events[-1] and events[-1].get("retained") is True
                and not any("error" in event for event in events)):
            return [*events[:-1], {**events[-1], "browserExit": status}]
    if status:
        raise ValueError(f"{environment.selected.upper()} 平台动作未确认完成。请按已输出的步骤和 TraceId 核对状态，再决定是否重试")
    if not events:
        raise ValueError("目标平台未返回可验证的动作结果")
    return events


def run_native_process(executable, payload, native_script):
    script = "const input = " + json.dumps(payload, ensure_ascii=True) + ";\n" + native_script
    events = []
    isolated = payload.get("isolatedBrowser")
    command = [executable, "--input-type=module"] if isolated else [executable, "nodejs"]
    options = {} if not isolated else {"cwd": NATIVE.parent, "env": {
        k: v for k, v in os.environ.items() if not k.startswith(("KINGDEE_", "COSMIC_"))}}
    if isolated:
        # Accept only the browser paths here. Never forward project credentials.
        for key in ("KINGDEE_PLAYWRIGHT_ROOT", "KINGDEE_PLAYWRIGHT_CHANNEL"):
            if os.environ.get(key):
                options["env"][key] = os.environ[key]
        if (PROJECT_ROOT / "node_modules" / "playwright" / "package.json").is_file():
            options["env"].setdefault("KINGDEE_PLAYWRIGHT_ROOT", str(PROJECT_ROOT))
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, encoding="utf-8", **options) as process:
        with closing(process.stdin) as stdin:
            stdin.write(script)
        with closing(process.stdout) as stdout:
            for line in stdout:
                if not line.startswith("DEVCLI "):
                    continue
                event = json.loads(line.removeprefix("DEVCLI "))
                events.append(event)
                print(json.dumps(event, ensure_ascii=False), flush=True)
        return process.wait(), events


def monitor_logs(args):
    if not re.fullmatch(r"[0-9a-fA-F]{8,32}", args.trace_id):
        raise ValueError("无效的 TraceId")
    if args.env != environment.selected:
        raise ValueError("日志查询参数的环境与所选环境不一致")
    scope = (args.scope or "").strip()
    approval = (args.approval_ref or "").strip()
    if not scope or not approval:
        raise ValueError("日志查询和监听须指定 --scope 和 --approval-ref")
    skill = Path(os.environ.get("KINGDEE_OBSERVABILITY_SKILL") or environment.companion("kingdee-observability"))
    tool = skill.expanduser().resolve() / "scripts" / "monitor-logs.py"
    if not tool.is_file():
        raise ValueError("请将 KINGDEE_OBSERVABILITY_SKILL 指向已安装的 kingdee-observability 目录")
    command = [sys.executable, str(tool), args.mode, "--env", args.env, "--scope", scope, "--approval-ref", approval,
               "--trace-id", args.trace_id, "--limit", str(args.limit), "--max-total", str(args.limit)]
    if args.level:
        command.extend(["--level", args.level])
    if args.mode == "query":
        command.extend(["--start", args.start, "--end", args.end])
        if getattr(args, "brief", False):
            if not args.output:
                raise ValueError("--brief 需要新的 --output 路径")
            command.append("--brief")
        for flag, value in (("--output", getattr(args, "output", None)), ("--op-key", getattr(args, "op_key", None))):
            if value is not None:
                command.extend([flag, str(value)])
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


def design_matches(expected, rows):
    if len(rows) != 1:
        return False
    actual = rows[0]
    return (
        actual["fid"] == expected["id"]
        and str(actual["fversion"]) == expected["version"]
        and canonical(ElementTree.fromstring(actual["fdata"])) == expected["xml"]
    )


def runtime_readback(rows, number, required_type):
    """False for a missing/invalid primary row, None when candidate identity is unproven."""
    primary = [row for row in rows if row["ftype"] == required_type and row["fkey"] == number]
    if len(primary) != 1 or not (primary[0]["fdata"] or "").strip():
        return False
    # Ordinary page packages supply design XML, not a reference runtime payload.
    return None


def verify_page(page, timeout):
    deadline = monotonic() + timeout
    while True:
        current = metadata_state(page.code, page.entity["number"])
        checks = {
            "design_form": design_matches(page.design, current["form"]),
            "design_entity": design_matches(page.entity, current["entity"]),
            "runtime_form": runtime_readback(current["runtime_form"], page.code, 1),
            "runtime_entity": runtime_readback(current["runtime_entity"], page.entity["number"], 11),
        }
        mismatch = False in checks.values()
        if not mismatch or monotonic() >= deadline:
            status = "readback_mismatch" if mismatch else "needs_runtime_check"
            return {"form": page.code, **checks, "status": status}
        sleep(min(1, max(0, deadline - monotonic())))
